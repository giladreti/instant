"""The commands and options of `instant`. Nothing heavy is imported here: `--help` and Tab have to be quick.

The first line of a help text is what --help and Tab show; the lines after it are for `instant help COMMAND OPTION`."""
import argparse
import difflib
import json
import os
import re
import sys
import textwrap
from functools import partial
from pathlib import Path

from . import enhance, helping, looks, terminal
from .helping import Formatter
from .names import ACCESSORIES, DEFRINGE, FARTHEST, FLICKER, GPU, SLIDERS, SONGS, SOUND, STITCH, VIEWS

COMMANDS = {"Clips and photos": ("info", "frames", "photo", "video"), "Projects of several shots": ("edit", "check", "render", "suggest"),
            "Finding and following": ("find", "track"), "Small tools": ("sheet", "player", "date"), "The program": ("web", "doctor", "help", "completion")}


# ---- what a value may be

def size(text):
    try:
        w, h = (int(v) for v in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"a size is WIDTHxHEIGHT, not {text!r}") from None
    if min(w, h) < 16 or w % 2 or h % 2 or max(w, h) > 16384:
        raise argparse.ArgumentTypeError("width and height must be even, from 16 to 16384")
    return w, h


def percent(text):
    if not text.isdecimal() or int(text) > 100:
        raise argparse.ArgumentTypeError(f"a whole number from 0 to 100, not {text!r}")
    return int(text)


def seconds(text):
    try:
        v = float(text)
    except ValueError:
        v = -1
    if not 0 <= v < 1e6:
        raise argparse.ArgumentTypeError(f"a number from 0 on, not {text!r}")
    return v


def span(text):
    try:
        w, h = (seconds(v) for v in text.lower().split("x"))
    except ValueError:
        w = 0
    if not (w and h and max(w, h) <= 120):
        raise argparse.ArgumentTypeError(f"WIDTHxHEIGHT in degrees, up to 120, not {text!r}")
    return w, h


def fades(text):
    """IN,OUT in seconds, or one number for both"""
    v = [seconds(x) for x in text.split(",")]
    if len(v) > 2:
        raise argparse.ArgumentTypeError(f"seconds, or IN,OUT, not {text!r}")
    return [v[0], v[-1]]


def whole(low, high):
    def number(text):
        if not text.isdecimal() or not low <= int(text) <= high:
            raise argparse.ArgumentTypeError(f"a whole number from {low} to {high}, not {text!r}")
        return int(text)
    return number


# ---- what Tab offers for a value; an option without any of these has choices, or a value nobody can guess

def files(*endings):
    """Folders, and the files with these endings"""
    def offered(prefix, **_):
        folder, start = os.path.split(prefix)
        try:
            found = sorted(os.scandir(os.path.expanduser(folder) or "."), key=lambda e: e.name)
        except OSError:
            return []
        return [os.path.join(folder, e.name) + "/" * e.is_dir() for e in found
                if e.name.startswith(start) and (start or e.name[0] != ".") and (e.is_dir() or e.name.lower().endswith(endings))]
    return offered


def words(*given):
    return lambda **_: given


def shots(parsed_args, **_):
    try:
        return [s["name"] for s in json.loads(parsed_args.plan.read_text())["shots"]]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


CLIPS, PHOTOS, VIDEOS, PICTURES, JSON, FOLDERS, ANY = files(".insv", ".insp"), files(".insp"), files(".mp4"), files(".jpg", ".jpeg", ".png"), files(".json"), files(), files("")


def add(q, *names, tab=None, **how):
    q.add_argument(*names, **how).completer = tab


# ---- options that several commands have

def clip_options(q):
    add(q, "--start", type=int, default=0, metavar="N", help="first frame, from 0")
    stitch_options(q, moving=True)


def stitch_options(q, moving=False):
    add(q, "--size", type=size, metavar="WxH", tab=words("5760x2880", "3840x1920", "1920x1080", "3840x2160"), help="default 5760x2880, or 1920x1080 for a flat view")
    q.add_argument("--plain", action="store_true", help="the SDK's own defaults, without our additions\nThat is without the lens guard the clip notes, fusion, denoise, defringe and deflicker, unless asked for by name")

    g = q.add_argument_group("stitch")
    g.add_argument("--stitch", choices=STITCH, default="optflow", metavar="HOW", help="what moves the seam: %(choices)s; default optflow\n"
                   "optflow moves the seam to where the lenses agree. auto, our own, is the same but stops where near things would pull both lenses past the end of their pictures, which shows as a dark line. "
                   "dynamic uses block matching. All three build on the frames since --start. template is faster. sdk-ai asks the network of the MediaSDK, which has to be there, see --sdk. "
                   "parallax is our own and experimental: it draws near things once, from a view between the lenses, but cuts what is nearer than about 9 cm, leaves jagged edges and can tear; see docs/own/aiflow.md")
    g.add_argument("--accessory", choices=("auto", "none", *ACCESSORIES), metavar="NAME", help="what was in front of the lenses: %(choices)s\n"
                   "Not every camera has all of them. auto, the default, finds out on X4, X4 Air, X5 and X6: from the clip's notes, a sensor in the camera or pictures of the clip, and says what it found. "
                   "Telling a dive case in pictures takes a file of the MediaSDK, see --sdk; without it that is left out")
    g.add_argument("--fusion", action=argparse.BooleanOptionalAction, help="even out the lenses' colours at the seam; on by default\nThis is the SDK's image fusion")
    g.add_argument("--no-flowstate", dest="flowstate", action="store_false", help="without stabilisation and rolling shutter correction")
    if moving:
        g.add_argument("--direction-lock", dest="lock", action="store_true", help="FlowState that also follows the camera's heading, smoothly")
    g.add_argument("--cooling-shell", action="store_true", help="keep a cooling shell round an X4 or X5 out of the seam\n"
                   "It is looked for in the picture. Reads the SDK's models, from the folder INSTANT_SDK. A clip whose camera was told so needs no option")
    add(g, "--parallax-model", metavar="FILE", tab=ANY, help="the network of --stitch parallax\nDefault: the environment's INSTANT_PARALLAX")

    g = q.add_argument_group("corrections", "defringe, deflicker and defog are our own, not the SDK's; see docs/own")
    g.add_argument("--denoise", action=argparse.BooleanOptionalAction, help="the SDK's denoisers; on by default\n"
                   "There is one for single pictures, another over 7 frames for video. A 10 bit clip gives a 10 bit video. For photos it is a local contrast, and from ISO 400 on a network, which needs --sdk")
    add(g, "--defringe", type=percent, metavar="N", help=f"less blue and violet at bright edges, 0 to 100; default {DEFRINGE}\nThese are the rims next to blown out light. At any strength above 0 it also corrects a colour shift of the lenses, where the clip shows one. The default is 0 with --sdk-defringe")
    g.add_argument("--no-defringe", dest="defringe", action="store_const", const=0, help="as --defringe 0")
    g.add_argument("--deflicker", choices=FLICKER, metavar="HOW", help="take away the bands of flickering lamps: %(choices)s\n"
                   "Off by default. In place of the SDK's deflicker; not for photos. auto removes only what it recognises, 50 and 60 are the mains' Hz and remove without asking: "
                   "60 is needed at 30 or 60 frames a second, 50 at 25 or 50, and only where you see bands. Tested on simulated light only")
    add(g, "--defog", type=percent, default=0, metavar="N", help="take off the veil of a fogged or smeared lens, 0 to 100\n"
        "Off by default. The number says how much of the grey veil goes. Measures first where on each lens it sits, from half a minute or more of the clip, and changes nothing where the lenses are clear. "
        "Sharpness that the fog took does not come back. Not for photos")

    g = q.add_argument_group("colour", "0 changes nothing, and is the default of the sliders")
    g.add_argument("--enhance", choices=tuple(enhance.STYLES), metavar="STYLE", help="set light and colour by what is in the picture: %(choices)s\n"
                   "Off by default; our own. Brightness, contrast and colour, before the sliders: natural is restrained, vivid has more punch")
    add(g, "--enhance-strength", type=percent, default=100, metavar="N", help="0 to 100, the default")
    g.add_argument("--look", choices=tuple(looks.LOOKS), metavar="NAME", help="a ready-made look: %(choices)s\n"
                   "Off by default; our own. After --enhance and before the sliders: hdr opens shadows, holds bright skies back and brings out detail; bw is black and white. For more local contrast alone use --definition")
    add(g, "--look-strength", type=percent, default=100, metavar="N", help="0 to 100, the default")
    for k in SLIDERS:
        add(g, f"--{k}", type=int, default=0, metavar="N", help="0 to 100, local contrast" if k == "definition" else "-100 to 100")

    g = q.add_argument_group("flat view", "an ordinary picture out of the sphere; angles in degrees")
    g.add_argument("--view", choices=VIEWS, metavar="NAME", help="projection: %(choices)s\nEach has its own fov, distance and pitch to start from; the other options here choose perspective")
    add(g, "--yaw", type=float, metavar="N", help="to the right")
    add(g, "--pitch", type=float, metavar="N", help="up")
    add(g, "--roll", type=float, metavar="N", help="the camera turned to the left")
    add(g, "--fov", type=float, metavar="N", help="from top to bottom, 1 to 179")
    add(g, "--distance", type=float, metavar="N", help=f"of the camera behind the centre, 0 to {FARTHEST}: more squeezes more in")
    add(g, "--keys", metavar="FILE", tab=JSON, help='keyframes, JSON; instant track writes them\nSuch as [{"time": 0, "yaw": 0}, {"time": 4, "yaw": 90, "fov": 60}]; seconds of the clip. The text itself may stand here, too')

    g = q.add_argument_group("what needs the MediaSDK", "networks that run in your own copy of it, as --stitch sdk-ai does")
    add(g, "--sdk", metavar="FOLDER", tab=FOLDERS, help="the SDK's folder, the one with lib and bin/models\nDefault: the environment's INSTANT_SDK. See docs/sdk/defringe-colour-plus.md, deflicker.md and ai-stitch.md")
    g.add_argument("--sdk-colorplus", action="store_true", help="colours by what is in the picture, and local contrast\nThis is the SDK's colour plus")
    g.add_argument("--sdk-defringe", action="store_true", help="the SDK's way to take away violet rims at bright places")
    g.add_argument("--sdk-deflicker", action=argparse.BooleanOptionalAction, help="the SDK's deflicker, which smears moving things\n"
                   "Evens out lamps that flicker, over neighbouring frames. For video only, and only where the camera noted flicker; elsewhere it changes nothing")


def looking_options(q):
    g = q.add_argument_group("as for the video", "these change where things are in the stitched picture")
    g.add_argument("--no-flowstate", dest="flowstate", action="store_false", help="without stabilisation")
    g.add_argument("--direction-lock", dest="lock", action="store_true", help="follow the camera's heading")
    g.add_argument("--accessory", choices=("auto", "none", *ACCESSORIES), metavar="NAME", help="what was in front of the lenses: %(choices)s\nauto, the default, finds out by itself; the environment's INSTANT_SDK names the MediaSDK's folder, where telling a dive case needs it")
    g.add_argument("--plain", action="store_true", help="the SDK's own defaults")


# ---- the commands

class Parser(argparse.ArgumentParser):
    """argparse, with short usage lines, commands in groups, and a guess at what was meant"""
    def __init__(self, **how):
        super().__init__(formatter_class=Formatter, **how)
        self.commands, self._positionals.title = {}, "arguments"

    def parse_args(self, args=None, namespace=None):
        a, rest = self.parse_known_args(args, namespace)
        if rest:
            self.commands.get(getattr(a, "command", None), self).error("unrecognized arguments: " + " ".join(rest))
        return a

    def format_usage(self):
        if self.commands:
            return f"usage: {self.prog} COMMAND ...\n"
        needed = [f"{a.option_strings[0]} {a.metavar or a.dest.upper()}" for a in self._actions if a.option_strings and a.required]
        given = [f"[{n}]" if a.nargs == "?" else f"{n} ..." if a.nargs == "+" else n for a in self._actions if not a.option_strings for n in [a.metavar or a.dest]]
        return " ".join(["usage:", self.prog, *given, *needed, "[options]"]) + "\n"

    def format_help(self):
        f = self._get_formatter()
        f.add_usage(self.format_usage().removeprefix("usage: ").strip(), [], [])
        f.add_text(textwrap.fill(self.description, f._width))
        if self.commands:
            told = {a.dest: a for a in self._subparsers._group_actions[0]._choices_actions}
            groups = [(title, None, [told[n] for n in names]) for title, names in COMMANDS.items()]
        else:
            groups = [(g.title, g.description, g._group_actions) for g in self._action_groups]
        for title, text, actions in groups:
            f.start_section(title)
            f.add_text(text)
            f.add_arguments(actions)
            f.end_section()
        if self.commands:
            f.add_text(self.epilog)
        else:
            f.start_section("examples")
            f.add_text(self.epilog)
            f.end_section()
        return f.format_help()

    def error(self, text):
        terminal.wrong(self.format_usage().strip(), f"{self.prog}: error: ", text + self._meant(text), f"{self.prog} --help says more")
        sys.exit(2)

    def _meant(self, text):
        if m := re.search(r"invalid choice: '(.*?)' \(choose from (.*)\)", text):
            word, known = m[1], m[2].replace("'", "").split(", ")
        elif m := re.search(r"unrecognized arguments:.*? (--[^\s=]+)", text):
            word, known = m[1], [*self._option_string_actions]
        else:
            return ""
        near = difflib.get_close_matches(word, known, 1)
        return f"; did you mean {near[0]}?" if near else ""


def _run(name, a):
    """What a command does is in cli.py, which is imported only now, with all that it needs"""
    from . import cli
    return getattr(cli, name)(a)


def parser():
    p = Parser(prog="instant", description="Stitches and edits Insta360 clips and photos, with the MediaSDK's own arithmetic.", epilog="instant COMMAND --help lists the options of a command\n"
               "instant help COMMAND OPTION says more about one of them\ninstant completion turns on Tab")
    s = p.add_subparsers(prog="instant", dest="command", required=True, parser_class=Parser, metavar="COMMAND")

    def command(name, does, help, *examples, more=None):
        q = s.add_parser(name, help=help, description=more or help[0].upper() + help[1:] + ".", epilog="\n".join(f"instant {name} {e}" for e in examples))
        q.set_defaults(run=partial(_run, does))               # partial: options are sent to other processes
        return q
    q = command("info", "info", "what a clip or photo says about itself", "clip.insv")
    add(q, "clip", type=Path, tab=CLIPS, help="an .insv or .insp file")

    q = command("frames", "frames", "stitch frames to PNG", "clip.insv folder --start 100 --count 5", "clip.insv folder --view fisheye --yaw 90")
    add(q, "clip", type=Path, tab=CLIPS, help="an .insv or .insp file")
    add(q, "out", type=Path, tab=FOLDERS, help="folder for N.png")
    add(q, "--count", type=int, default=1, metavar="N", help="how many frames, default 1")
    clip_options(q)

    q = p.photo = command("photo", "photo", "stitch a photo (.insp)", "picture.insp out.jpg", "picture.insp world.jpg --view small-world --size 2160x2160 --exposure 20")
    add(q, "photo", type=Path, tab=PHOTOS, help="an .insp file")
    add(q, "out", type=Path, tab=PICTURES, help="such as out.jpg (quality 100, as the SDK writes) or out.png")
    stitch_options(q)

    q = p.video = command("video", "video", "stitch to a video", "clip.insv out.mp4", "clip.insv out.mp4 --size 3840x1920 --codec libx265 --bitrate 60M", "clip.insv flat.mp4 --view perspective --yaw 90 --enhance natural",
                          more="Stitch to a video. With --plain the pictures and the sound are those of the SDK's export.")
    add(q, "clip", type=Path, tab=files(".insv"), help="an .insv file")
    add(q, "out", type=Path, tab=VIDEOS, help="such as out.mp4")
    add(q, "--count", type=int, metavar="N", help="how many frames; all by default")
    g = q.add_argument_group("video file")
    g.add_argument("--codec", choices=("libx264", "libx265", GPU), default="libx264", metavar="NAME", help="%(choices)s; default libx264\n"
                   f"{GPU}: H.265 made by the graphics chip, much faster for 10 bits; other pictures than the SDK's encoder gives")
    g.add_argument("--fast", action="store_true", help="have the graphics chip encode, as H.265\nThe picture before that is the same. Without such a chip: H.264 with less care")
    add(g, "--bitrate", metavar="RATE", help="such as 60M; default: that of the clip's first video track")
    add(g, "--crf", type=int, metavar="N", help="quality, lower is better\nWith --crf or --preset the encoder's settings are no longer the SDK's")
    add(g, "--preset", metavar="NAME", tab=words("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"), help="of the encoder; fast when only --crf is given")
    g.add_argument("--10bit", dest="ten_bit", action="store_true", help="10 bit H.265, for a 10 bit clip")
    g.add_argument("--sound", choices=SOUND, default="sdk", metavar="HOW", help="%(choices)s; default sdk\nsdk encodes it as the SDK does, copy keeps the clip's")
    g.add_argument("--progress", action="store_true", help="for programs: print a line for every frame")
    g = q.add_argument_group("sound and music", "our own, not the SDK's; a project file can have several pieces of music")
    add(g, "--sound-level", type=percent, default=100, metavar="N", help="of the clip's own sound, 0 to 100, the default\nA part of the amplitude: 50 is clearly quieter, 10 is faint")
    add(g, "--sound-voices", type=whole(0, 200), default=100, metavar="N", help="voices in the clip's own sound, 0 to 200\n100 is as recorded. This and the next two take the sound apart, which takes a while and needs a network: docs/own/sound.md")
    add(g, "--sound-wind", type=whole(0, 200), default=100, metavar="N", help="its wind, and other rumble such as motors, 0 to 200")
    add(g, "--sound-rest", type=whole(0, 200), default=100, metavar="N", help="everything else in it: water, steps, music, 0 to 200")
    add(g, "--music", type=Path, metavar="FILE", tab=files(*SONGS), help="a song to go with it, such as song.mp3\nAnything that ffmpeg can read: mp3, m4a, flac, wav, ogg and more. It ends with the video. A limiter keeps the two together from clipping")
    add(g, "--music-level", type=percent, metavar="N", help="0 to 100, the default")
    add(g, "--music-at", type=seconds, metavar="S", help="second of the video at which it begins, default 0")
    add(g, "--music-from", type=seconds, metavar="S", help="second of the song to begin with, default 0")
    add(g, "--music-fade", type=fades, metavar="IN,OUT", tab=words("2", "0,3", "1,3"), help="seconds to come and to go, such as 1,3\nOne number stands for both; default 0")
    add(g, "--music-duck", type=percent, metavar="N", help="percent that it goes down while people talk; default 0\n70 is a good start. It listens for voices in the clip's own sound; other things with a pitch, such as a dog, count too")
    g.add_argument("--music-repeat", action="store_true", help="play it again when it is over before the video")
    clip_options(q)

    q = command("edit", "edit", "write a project file for a clip or photo", "clip.insv -o plan.json", more="Write a project file for a clip or photo, to be changed and rendered; see docs/projects.md.")
    add(q, "clip", type=Path, tab=CLIPS, help="an .insv or .insp file")
    add(q, "-o", "--out", type=Path, required=True, metavar="FILE", tab=JSON, help="such as plan.json")

    q = command("check", "check", "what is wrong with a project file, or its shots", "plan.json", more="Says what is wrong with a project file, or its shots and how long they are.")
    add(q, "plan", type=Path, tab=JSON, help="a project file")

    q = command("render", "draw", "make the shots of a project file", "plan.json --preview", "plan.json --join film.mp4")
    add(q, "plan", type=Path, tab=JSON, help="a project file")
    add(q, "-o", "--out", type=Path, default=Path("exports"), metavar="FOLDER", tab=FOLDERS, help="for NAME.mp4 of every shot, default ./exports")
    add(q, "--join", type=Path, metavar="FILE", tab=VIDEOS, help="all shots one after the other in this film\nSuch as film.mp4, instead of a file each")
    add(q, "--shot", action="append", metavar="NAME", tab=shots, help="only this shot; may be given several times")
    add(q, "--size", type=size, metavar="WxH", tab=words("5760x2880", "3840x1920", "1920x1080", "3840x2160"), help="in place of the project's")
    q.add_argument("--fast", action="store_true", help="have the graphics chip encode\nIn place of the project's codec")
    q.add_argument("--preview", action="store_true", help="small and quick\nTemplate stitch, without what is on by default")

    q = command("find", "find", "list the people, animals, vehicles and boats in a clip", "clip.insv --at 12.5", "clip.insv --from 10 --to 20 --picture found.jpg",
                more="Lists the people, animals, vehicles and boats in a frame or a stretch, wherever they are.")
    add(q, "clip", type=Path, tab=CLIPS, help="an .insv or .insp file")
    add(q, "--at", type=float, default=0, metavar="S", help="second of the clip, for one frame")
    add(q, "--from", dest="first", type=float, metavar="S", help="first second of a stretch\nEach thing is followed all through it")
    add(q, "--to", type=float, metavar="S", help="its last second, default: the clip's end")
    q.add_argument("--no-shapes", dest="shapes", action="store_false", help="leave out what only stands apart from its surroundings\nSuch as a rock in the sea")
    q.add_argument("--json", action="store_true", help="for programs, with outlines\ndocs/tracking.md has the format")
    add(q, "-o", "--out", metavar="FILE", tab=JSON, help="keep them in a file, by custom NAME.objects.json")
    add(q, "--picture", metavar="FILE", tab=PICTURES, help="draw them on the whole sphere, as JPEG or PNG\nWith boxes, outlines and names; of a stretch, four moments")
    add(q, "--width", type=int, default=3840, help=argparse.SUPPRESS)
    looking_options(q)

    q = command("track", "follow", "follow a thing, for a flat view that stays on it", "clip.insv --at 12.5 --yaw -58 --pitch -8 -o keys.json", more="Follows a thing and writes keyframes that keep a flat view on it.")
    add(q, "clip", type=Path, tab=files(".insv"), help="an .insv file")
    add(q, "--at", type=float, required=True, metavar="S", help="second at which it is at --yaw and --pitch\nIt is followed both ways from there")
    add(q, "--yaw", type=float, required=True, metavar="N", help="to the right, as instant find says")
    add(q, "--pitch", type=float, required=True, metavar="N", help="up")
    add(q, "-o", "--out", required=True, metavar="FILE", tab=JSON, help="the keyframes\nFor instant video --view perspective --keys FILE")
    add(q, "--box", type=span, metavar="WxH", help="degrees of a box round it, where a point leaves it unclear")
    add(q, "--from", dest="first", type=float, default=0, metavar="S", help="first second, default: the clip's start")
    add(q, "--to", type=float, metavar="S", help="last second, default: the clip's end")
    add(q, "--track", metavar="FILE", tab=JSON, help="also write where the thing was, with outlines\nAs instant find -o does")
    g = q.add_argument_group("the picture")
    add(g, "--fill", type=percent, metavar="N", help="zoom: percent of the picture that the thing takes\nOf its height, or of its width")
    add(g, "--size", type=size, default=(1920, 1080), metavar="WxH", tab=words("1920x1080", "3840x2160", "1080x1920"), help="of the picture, for --fill")
    add(g, "--calm", type=seconds, default=1, metavar="S", help="seconds over which the camera's way is evened out, default 1")
    add(g, "--within", type=seconds, default=6, metavar="N", help="degrees off the middle that this may cost, default 6\nHow far off the middle evening out may leave the thing")
    looking_options(q)

    q = command("sheet", "contact", "the whole clip in one picture", "clip.insv sheet.jpg", "clip.insv sheet.jpg --rows 12 --columns 8",
                more="A contact sheet: the whole clip in one picture, time down, directions across. Quick and rough, from the camera's small copy (.lrv) where there is one. "
                     "The seconds and yaws it names are those of project files. A photo gives one row.")
    add(q, "clip", type=Path, tab=CLIPS, help="an .insv or .insp file")
    add(q, "out", type=Path, tab=PICTURES, help="such as sheet.jpg")
    add(q, "--rows", type=whole(1, 60), default=8, metavar="N", help="moments, 8 by default")
    add(q, "--columns", type=whole(3, 16), default=6, metavar="N", help="directions round the circle, 6 by default")
    add(q, "--up", type=float, default=0., metavar="DEGREES", help="look up, or with --up=-30 down")
    add(q, "--start", type=float, default=0., metavar="SECONDS", help="from here, default: the clip's start")
    add(q, "--end", type=float, metavar="SECONDS", help="to here, default: the clip's end")

    q = command("suggest", "suggestions", "a project file with shots where something moves", "clip.insv -o plan.json", "clip.insv -o plan.json --shots 3 --length 10",
                more="Looks through the clip for directions in which more moves than elsewhere, and writes them as shots of a project "
                     "file. It finds movement, not what is interesting: a flag in the wind counts, a view or a person standing still does not, and beside a walking camera whatever is near seems to move. A start to change by hand.")
    add(q, "clip", type=Path, tab=files(".insv"), help="an .insv file")
    add(q, "-o", "--out", type=Path, required=True, metavar="FILE", tab=JSON, help="such as plan.json; see docs/projects.md")
    add(q, "--shots", type=whole(1, 100), default=6, metavar="N", help="at most this many, 6 by default")
    add(q, "--length", type=float, default=6., metavar="SECONDS", help="of a shot, about; 6 by default\nNeighbours that look the same way become one")

    q = command("player", "around", "a web page that plays a 360 video as a sphere", "film.mp4 --play",
                more="Writes NAME.html beside NAME.mp4: drag to look around, wheel to zoom out to a small world. It needs only the "
                     "video and a browser, and loads nothing from the internet. Opened by a double click, browsers want the video chosen once; --play shows it at once.")
    add(q, "video", type=Path, tab=VIDEOS, help="the whole sphere, as instant video makes it")
    add(q, "-o", "--out", type=Path, metavar="FILE", tab=files(".html"), help="another name, in the same folder")
    q.add_argument("--play", action="store_true", help="show it in the browser now\nFrom a small server for this computer only")

    q = command("date", "date", "when clips were recorded; corrects a wrong clock", "clip.insv", "clip.insv --set 2026", "clip.insv --set=-1h --write",
                more="Without --set: says when a file was recorded. With it: shows what would change, and writes only with --write. Changed are the dates inside the file, in place; "
                     "not the pictures, the name or the file's own time. The only command that writes to camera files. See docs/date.md.")
    add(q, "files", type=Path, nargs="+", metavar="FILE", tab=files(".insv", ".lrv", ".insp"), help=".insv, .lrv or .insp")
    g = q.add_mutually_exclusive_group()
    add(g, "--set", metavar="WHEN", help='a year, a day, a day and time, or a shift\n2026: same day and time. 2026-10-06: same time. "2026-10-06 22:31:38". A shift is +3h; back with an equals sign: --set=-1d12h')
    g.add_argument("--undo", action="store_true", help="the date as it was before the last --set")
    q.add_argument("--write", action="store_true", help="do it; without this nothing is written")

    q = command("web", "serve", "the web UI, on this computer only", "", "~/Videos --out ~/Videos/exports")
    add(q, "path", type=Path, nargs="?", default=Path("."), tab=CLIPS, help="a clip or a folder of clips; default: this folder")
    add(q, "--out", type=Path, default=Path("exports"), metavar="FOLDER", tab=FOLDERS, help="folder for exports, default ./exports")
    add(q, "--port", type=int, default=8360, metavar="N", help="default 8360")
    add(q, "--open", action="store_true", help="show the page in the browser")
    add(q, "--choose", action="store_true", help="ask for the folder in a window, and show the page\nFor people who start instant with a double-click. Exports then go to a folder instant in your videos, unless --out names another.")
    add(q, "--sdk", metavar="FOLDER", tab=FOLDERS, help="the MediaSDK's folder, for the filters that need it\nDefault: the environment's INSTANT_SDK")
    add(q, "--parallax-model", metavar="FILE", tab=ANY, help="the network of the parallax stitch\nDefault: the environment's INSTANT_PARALLAX")

    q = command("doctor", "doctor", "what of instant works on this computer, and what is missing", "", "--quick", more="Looks at the processor, the graphics chip, ffmpeg and the rest, and says what works, what is slower and what repairs it. Then stitches a small made-up clip, as proof. Installs nothing.")
    add(q, "--quick", action="store_true", help="without the made-up clip")
    add(q, "--save", type=Path, metavar="FILE", tab=ANY, help="write what it says to a text file, too, to send to somebody")

    q = command("help", None, "all about a command, or about one of its options", "video", "video stitch")
    add(q, "about", nargs="?", metavar="COMMAND", tab=lambda **_: {a.dest: a.help for a in s._choices_actions}, help="such as video")
    add(q, "option", nargs="?", metavar="OPTION", tab=lambda parsed_args, **_: helping.names(p, parsed_args.about), help="such as stitch")
    q.set_defaults(run=lambda a: helping.explain(p, a.about, a.option))
    q = command("completion", None, "make Tab complete commands, options and files", "fish", "fish > ~/.config/fish/conf.d/instant.fish", more="Prints what a shell needs to complete commands, options and files with Tab.")
    q.add_argument("shell", nargs="?", choices=("fish", "bash", "zsh"), metavar="SHELL", help="%(choices)s; default: yours")
    q.set_defaults(run=lambda a: helping.completion(a.shell))
    p.commands = s.choices
    return p
