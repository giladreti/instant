"""instant: stitch Insta360 clips with the MediaSDK's own arithmetic."""
import argparse
import json
import os
import signal
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from . import accessory, adjust, blockdenoise, colorplus, deflicker, defringe, denoise, draft, enhance, export, finder, fog, lampflicker, looks, meta, objects, parallax, photodenoise, player, project, redate, render, sdkdeflicker, sdkdefringe, sdknet, sheet, sphere, suggest, track, view, watch, web


DEFRINGE = 50                                  # strength of our own defringe when none is given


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


def whole(low, high):
    def number(text):
        if not text.isdecimal() or not low <= int(text) <= high:
            raise argparse.ArgumentTypeError(f"a whole number from {low} to {high}, not {text!r}")
        return int(text)
    return number


def picture(a):
    """(size, view or None)"""
    look = view.chosen(a)
    w, h = a.size or ((1920, 1080) if look else (5760, 2880))
    if not look and w != 2 * h:
        raise ValueError("the width of the whole sphere must be twice the height")
    return (w, h), look


def info(a):
    c = render.Clip.open(a.clip)
    if c.photo:
        print(f"{c.path.name}: Insta360 {c.camera}, a photo, 2 x {c.size[0]}x{c.size[1]}")
    else:
        print(f"{c.path.name}: Insta360 {c.camera}, 2 x {c.size[0]}x{c.size[1]}, {c.rate} fps, {c.frames} frames, {10 if c.ten_bit else 8} bit")
    print(f"firmware {c.meta.get('fw_version', '?')}, rolling shutter {c.meta.get('rolling_shutter_time', 0):.3f} ms")
    print(f"lens offset {meta.offset(c.meta)}")
    if name := accessory.noted(c):
        print(f"on the lenses: {name}")


def opened(path, a):
    """The clip or photo with what was in front of its lenses"""
    return guard(render.Clip.open(path), a)


def guard(c, a):
    if a.accessory is None and not a.plain:
        name = accessory.noted(c)
        if name:
            say(a, f"{name}, as the clip notes; --accessory none leaves it out")
            c.accessory = accessory.TYPES[name]
    elif a.accessory not in (None, "none"):
        c.accessory = accessory.number(a.accessory, c.camera, c.meta.get("offset_state", 0))
    return c


def note(text):
    print(f"instant: {text}", file=sys.stderr)


def say(a, text):
    """To whoever asked: the terminal, unless the options bring a `note` of their own"""
    getattr(a, "note", note)(text)


def settle(a, c, start=0, count=0):
    """Fill in the options that were not given. What is on by default is left out where it cannot work; what was asked for by name is
    not, and gives an error there. count: of a video's frames, 0 for pictures"""
    on = not a.plain
    if a.deflicker:
        if a.sdk_deflicker:
            raise ValueError("--deflicker and --sdk-deflicker do the same thing: choose one")
        if c.photo:
            raise ValueError("--deflicker is not for photos: in a single moment bands cannot be told from the scene")
        a.sdk_deflicker = False
    if a.defog and c.photo:
        raise ValueError("--defog is not for photos: a single picture cannot tell a fogged lens from mist")
    c.fog = defog(a, c, start, count) if count else None
    if a.fusion is None:
        a.fusion = on
    if a.defringe is None:
        w, h = a.size
        a.defringe = DEFRINGE if on and not a.sdk_defringe and w % 4 == h % 4 == 0 else 0
    if a.denoise is None:
        a.denoise = on
        if on and c.photo and c.camera == "X4" and photodenoise.iso(c.path.read_bytes()) >= photodenoise.NETWORK_FROM and not has_sdk(a):
            a.denoise = False
            say(a, "no denoise: from ISO 400 on it needs the MediaSDK, see --sdk")
        elif on and count and (why := blockdenoise.lacks(c)):
            a.denoise = False
            say(a, f"no denoise: {why}")
    if a.sdk_deflicker is None:
        a.sdk_deflicker = False                                   # it smears what moves: a fan's five blades became ten pale ones
        if on and count and any(deflicker.frames(c, start, count)):
            say(a, "the camera noted lamps that flicker; if you see it, try --deflicker auto, or --sdk-deflicker, which smears moving things")


def lamp(a, c, start, count):
    """Our own deflicker for these frames, or None"""
    if not a.deflicker:
        return None
    found = lampflicker.find(c, start, count, None if a.deflicker == "auto" else int(a.deflicker))
    if not found:
        blind = [h // 2 for h in (100, 120) if h not in lampflicker.seen_by_itself(float(Fraction(c.rate)))]
        say(a, "deflicker: no flicker found, nothing is changed" + "".join(f"; at {float(Fraction(c.rate)):.4g} frames a second lamps on {m} Hz mains cannot be recognised: if you see bands, say --deflicker {m}" for m in blind))
    return found


def defog(a, c, start, count):
    """Our own fog removal for these frames, or None"""
    if not a.defog:
        return None
    found = fog.find(c, start, count, a.defog)
    if not found:
        say(a, f"defog: {fog.lacks(c) or 'both lenses are clear'}, nothing is changed")
    return found


def has_sdk(a):
    try:
        return bool(sdknet.folder(a.sdk))
    except (ValueError, OSError):
        return False


def frames(a):
    c = opened(a.clip, a)
    if c.frames and a.start >= c.frames:
        raise ValueError(f"the clip has {c.frames} frames")
    a.size, look = picture(a)
    a.out.mkdir(parents=True, exist_ok=True)
    settle(a, c)
    if c.photo:
        return save(c, a, look, a.out / "0.png")
    c.fog = defog(a, c, a.start, a.count)
    render.frames(c, a.size, a.out / "%d.png", a.start, a.count, ["-start_number", str(a.start)], a.flowstate, stitch=a.stitch, fusion=a.fusion, lock=a.lock, passes=passes(a, c, flat=bool(look))[0], look=look, shell=a.cooling_shell, lamp=lamp(a, c, a.start, a.count))


def photo(a):
    c = opened(a.photo, a)
    if not c.photo:
        raise ValueError("not a photo; use instant frames")
    a.size, look = picture(a)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    settle(a, c)
    save(c, a, look, a.out)


def save(c, a, look, out):
    if a.sdk_defringe:
        raise ValueError("the SDK has no defringe for photos")
    c.save(a.size, out, a.flowstate, a.stitch, passes(a, c, flat=bool(look))[0], look, a.fusion, a.denoise, a.cooling_shell, a.sdk)


def deep(a, c):
    """Whether the video has 10 bits, once the options are settled"""
    return bool((a.ten_bit or a.denoise or a.sdk_deflicker or a.sdk_defringe) and c.ten_bit)      # as the SDK does


def coder(a, c, ten):
    """ffmpeg's options for the encoder"""
    if a.crf is None and a.preset is None:
        return export.encoder(c, a.codec, a.bitrate, ten)
    if a.codec == export.GPU:
        raise ValueError(f"--crf and --preset are not for {export.GPU}; it goes by --bitrate")
    codec = "libx265" if ten else a.codec                               # hardly anything plays 10 bit H.264
    return ["-c:v", codec, *(["-b:v", a.bitrate] if a.bitrate else ["-crf", str(18 if a.crf is None else a.crf)]), "-preset", a.preset or "fast",
            *(["-tag:v", "hvc1", "-x265-params", "log-level=error"] if codec == "libx265" else [])]


def pictures(a, c, start, count, look, ten):
    """What render.video is told about the pictures"""
    before, last = passes(a, c, ten, True, bool(look))
    steady = sdkdeflicker.step(c, start, count, lambda: sdknet.Motion(sdknet.folder(a.sdk))) if a.sdk_deflicker else None
    return dict(stabilise=a.flowstate, stitch=a.stitch, fusion=a.fusion, ten=ten, passes=before, last=last, lock=a.lock, look=look, denoise=a.denoise, shell=a.cooling_shell, deflicker=steady, lamp=lamp(a, c, start, count))


def video(a):
    c = opened(a.clip, a)
    count = c.frames - a.start if a.count is None else min(a.count, c.frames - a.start)
    if count < 1:
        raise ValueError(f"the clip has {c.frames} frames")

    def progress(n):
        if a.progress:
            print("frame", n + 1, file=sys.stderr, flush=True)
        elif sys.stderr.isatty():
            print(f"\r{n + 1}/{count}", end="", file=sys.stderr, flush=True)
    a.size, look = picture(a)
    settle(a, c, a.start, count)
    ten = deep(a, c)
    if ten and not a.ten_bit:
        say(a, "10 bit H.265, as the clip has 10 bits and denoise or the like is on")
    if a.ten_bit and not ten:
        say(a, "the clip has 8 bits, and so will the video")
    with watch.awake(lambda text: say(a, text)):
        render.video(c, a.size, a.out, a.start, count, coder(a, c, ten), sound=a.sound, progress=progress, **pictures(a, c, a.start, count, look, ten))
    if sys.stderr.isatty():
        print(file=sys.stderr)


def edit(a):
    if a.out.exists():
        raise ValueError(f"{a.out} is there already")
    project.save(project.new(a.clip, a.out.parent), a.out)


def contact(a):
    sheet.save(sheet.make(render.Clip.open(a.clip), a.rows, a.columns, a.up, a.start, a.end, counted), a.out)


def suggestions(a):
    if a.out.exists():
        raise ValueError(f"{a.out} is there already")
    c = render.Clip.open(a.clip)
    data, times = suggest.make(c, a.out.parent, a.length, a.shots, lambda t: counted(round(t), round(float(c.frames / Fraction(c.rate)))))
    project.save(data, a.out)
    print(f"{a.out}: movement only, look at it before you render")
    for s, k in zip(data["shots"], times):
        print(f"{s['name']}: {s['start']:g} to {s['end']:g} s, {k:.1f} times the usual movement")


def counted(n, total):
    if sys.stderr.isatty():
        print(f"\r{n}/{total}", end="" if n < total else "\n", file=sys.stderr, flush=True)


def plan(a, **how):
    return project.check(project.load(a.plan), a.plan.parent, **how)


def check(a):
    film = plan(a)
    for s in film.shots:
        print(f"{s.name}: " + (f"a picture, {s.size[0]}x{s.size[1]}" if film.clip.photo else f"{s.seconds:.2f} s, {s.size[0]}x{s.size[1]}" + (f", {len(s.pieces)} pieces" if len(s.pieces) > 1 else "")))


def draw(a):
    for f in project.render(plan(a, size=a.size, preview=a.preview, only=a.shot), a.out, a.join, counted, note):
        print(f)


def looking(a, at):
    """(the networks, the clip to look at). Its directions are those of a stitch with the same options"""
    nets, c = finder.Networks(), opened(a.clip, a)
    if c.frames and not 0 <= at * Fraction(c.rate) < c.frames:
        raise ValueError(f"the clip has {float(c.frames / Fraction(c.rate)):.2f} seconds")
    return nets, sphere.Clip(c, a.flowstate, a.lock and not c.photo)


def looked(a):
    return {"flowstate": a.flowstate, "lock": a.lock, "accessory": a.accessory, "plain": a.plain}


def part(what):
    """progress for `what`, on a terminal"""
    return (lambda n, of: print(f"\r{what} {100 * n // max(of, 1)} %", end="\n" if n == of else "", file=sys.stderr, flush=True)) if sys.stderr.isatty() else None


def find(a):
    whole = a.first is not None or a.to is not None
    nets, c = looking(a, a.first or 0 if whole else a.at)
    if whole and c.clip.photo:
        raise ValueError("a photo has one moment only")
    if whole:
        found = track.throughout(nets, c, a.first or 0, a.to, a.shapes, progress=part("looking"))
    else:
        found = track.suggest(nets, c, a.at, a.shapes)
    if a.out:
        objects.save(a.out, found, a.clip.name, looked(a))
    if a.picture:
        times = [a.at]
        if whole:                                          # the moments with most of them in sight, one from each quarter
            end = max((t for o in found for t, _ in o.sights), default=a.first or 0)
            times = [max(q, key=lambda t: len(objects.at(found, t))) for q in np.array_split(np.linspace(a.first or 0, end, 40), 4)]
        rows = []
        for t in times:
            f = c.frame(int(t * float(c.rate)))
            rows.append(objects.drawn(f.panorama(a.width), [(o.name, x) for o in found if (x := o.at(t) if whole else o.sights[0][1])]))
        if not cv2.imwrite(a.picture, np.vstack(rows)[..., ::-1]):
            raise ValueError(f"could not write {a.picture}")
    if a.json:
        return print(json.dumps([o.told() for o in found]))
    print(f"{'':16} sure   yaw pitch   size in degrees" + "   in sight, seconds" * whole if found else "nothing found; instant track can follow other things, too, by --yaw and --pitch")
    for o in found:
        t = o.sights[0][1].told()
        print(f"{o.name:16} {o.score:4.2f} {t['yaw']:5.0f} {t['pitch']:5.0f}   {t['width']:3.0f} x {t['height']:3.0f}" + ("         " + ", ".join(f"{p:.1f}-{q:.1f}" for p, q in o.seen)) * whole)


def follow(a):
    nets, c = looking(a, a.at)
    if c.clip.photo:
        raise ValueError("a photo has nothing to follow")
    box = None
    if a.box:
        x, y = a.box[0] / 2, a.box[1] / 2
        box = np.stack(sphere.angles(sphere.direction(np.array([-x, x, x, -x]), np.array([y, y, -y, -y])) @ sphere.axes(sphere.direction(a.yaw, a.pitch)).T), -1)
    thing = track.outline(nets, c.frame(round(a.at * float(c.rate))), box=box) if a.box else None
    way = track.track(nets, c, a.at, a.yaw, a.pitch, a.first or 0, a.to, part("following"), thing=thing)
    [o] = objects.name([way.object(by="marked")])
    keys = o.keys(way.frames[0] / way.rate, way.frames[-1] / way.rate, calm=a.calm, within=a.within, fill=a.fill and a.fill / 100, aspect=a.size[0] / a.size[1])
    Path(a.out).write_text("[" + ",\n ".join(map(json.dumps, keys)) + "]\n")
    if a.track:
        objects.save(a.track, [o], a.clip.name, looked(a))
    note(f"{o.name}: seen in {sum(s is not None for s in way.sights)} of {len(way.sights)} frames looked at, {len(keys)} keyframes in {a.out}")
    for p, q in way.lost:
        note(f"lost from {p:.1f} to {q:.1f} s")


def around(a):
    page = player.make(a.video, a.out)
    print(page)
    if a.play:
        player.play(page, a.video)


def date(a):
    if a.write and not (a.set or a.undo):
        raise ValueError("--write goes with --set or --undo")
    if not (a.set or a.undo):
        for path in a.files:
            print(f"{path.name}: recorded {redate.places(path)[0].when}")
        return
    changes = [redate.plan_undo(p) if a.undo else redate.plan(p, a.set) for p in dict.fromkeys(p.resolve() for p in a.files)]      # all, before anything is written
    for c in changes:
        print(f"{c.path.name}: {c.old} -> {c.new}, {sum(len(old) for _, old, _ in c.places)} bytes in {len(c.places)} places" if c.places else f"{c.path.name}: {c.old} already")
        small = draft.beside(c.path)
        if small and small.resolve() not in [o.path for o in changes]:
            note(f"its small copy {small.name} is a file of its own and keeps its date, unless you name it too")
    if not a.write:
        return print("Nothing was written. To do it, add --write.")
    for c in changes:
        redate.write(c, note=not a.undo)
        if c.places:
            print(f"{c.path.name}: written; all other bytes are as before" + ("" if a.undo else ". --undo --write takes it back"))


def serve(a):
    if a.sdk:
        os.environ["INSTANT_SDK"] = str(sdknet.folder(a.sdk))          # the exports are programs of their own and get it from there
    if a.parallax_model:
        os.environ["INSTANT_PARALLAX"] = str(parallax.model(a.parallax_model))
    web.serve(a.path, a.out, a.port)


def passes(a, clip, ten=False, video=False, flat=False):
    """What the pictures go through after the stitch, in the SDK's order, and what the first YUV form of a video does. A video has a
    denoiser of its own, see render.video, and so has a photo"""
    out, last, rate = [], [], float(Fraction(clip.rate))
    if a.stitch.startswith("sdk"):
        os.environ["INSTANT_SDK"] = str(sdknet.folder(a.sdk))           # where the stitch looks for it
    if a.stitch == "parallax":
        os.environ["INSTANT_PARALLAX"] = str(parallax.model(a.parallax_model))
    if a.sdk_colorplus or a.sdk_defringe or a.sdk_deflicker and video:
        sdk = sdknet.folder(a.sdk)
        if a.sdk_colorplus:
            out += colorplus.passes(lambda: sdknet.Colorplus(sdk), rate)
        if a.sdk_defringe:
            network = lambda size: sdknet.Defringe(sdk, size, clip.camera == "X4 Air")
            if not ten:                                              # the SDK's filter has 8 bits only
                out += sdkdefringe.passes(network, rate)
            if sdkdefringe.again(clip):
                last = sdkdefringe.last(network, rate)
    if a.denoise and not video and not clip.photo:
        out += denoise.passes(a.size)
    return out + defringe.passes(a.defringe) + colours(a, flat), last            # defringe first: brightened things look like blown out light


def colours(a, flat=False):
    """The last of the passes: all that --enhance, --look and the sliders do. flat: on a flat view, not on the sphere"""
    return (enhance.passes(a.enhance, a.enhance_strength) if a.enhance else []) + (looks.passes(a.look, a.look_strength, flat) if a.look else []) \
        + adjust.passes({k: getattr(a, k) for k in adjust.SLIDERS})


def clip_options(q):
    q.add_argument("--start", type=int, default=0, help="first frame, from 0")
    stitch_options(q)
    q.add_argument("--direction-lock", dest="lock", action="store_true", help="FlowState that also follows the camera's heading, smoothly")


def stitch_options(q):
    q.add_argument("--plain", action="store_true", help="the SDK's own defaults: without the lens guard the clip notes, fusion, denoise, defringe and deflicker, unless asked for by name")
    q.add_argument("--size", type=size, help="default 5760x2880")
    q.add_argument("--stitch", choices=render.STITCH, default="optflow", help="optflow (default) moves the seam to where the lenses agree; auto, our own, is the same but stops where near things would pull both lenses past the end of their pictures, which shows as a dark line. dynamic uses block matching. All three build on the frames since --start. template is faster. sdk-ai asks the network of the MediaSDK, which has to be there, see --sdk. parallax is our own and experimental: it draws near things once, from a view between the lenses, but cuts what is nearer than about 9 cm, leaves jagged edges and can tear; see docs/own/aiflow.md")
    q.add_argument("--parallax-model", metavar="FILE", help="the network of --stitch parallax; default: the environment's INSTANT_PARALLAX")
    q.add_argument("--fusion", action=argparse.BooleanOptionalAction, help="even out the colours of the two lenses at the seam (the SDK's image fusion); on by default")
    q.add_argument("--no-flowstate", dest="flowstate", action="store_false", help="leave out the stabilisation and rolling shutter correction")
    q.add_argument("--accessory", choices=("auto", "none", *accessory.TYPES), help="what was in front of the lenses; not every camera has all of them. By default as the clip says, which only X4 does; auto insists on that")
    q.add_argument("--denoise", action=argparse.BooleanOptionalAction, help="on by default. The SDK's denoisers: one for single pictures, another over 7 frames for video. A 10 bit clip gives a 10 bit video. For photos it is a local contrast, and from ISO 400 on a network, which needs --sdk")
    q.add_argument("--cooling-shell", action="store_true", help="look for a cooling shell around an X4 or X5 and keep it out of the seam. Reads the SDK's models, from the folder INSTANT_SDK. A clip whose camera was told so needs no option")
    g = q.add_argument_group("colour", "0, the default, changes nothing")
    for k in adjust.SLIDERS:
        g.add_argument(f"--{k}", type=int, default=0, metavar="N", help="0 to 100, local contrast" if k == "definition" else "-100 to 100")
    g = q.add_argument_group("our own, not the SDK's", "see docs/own")
    g.add_argument("--defringe", type=percent, metavar="N", help=f"take away blue and violet rims next to blown out light, 0 to 100; {DEFRINGE} by default, 0 with --sdk-defringe")
    g.add_argument("--no-defringe", dest="defringe", action="store_const", const=0)
    g.add_argument("--deflicker", choices=lampflicker.CHOICES, help="off by default. Take away the bands of lamps that flicker, in place of the SDK's deflicker; not for photos. auto removes only what it recognises, 50 and 60 are the mains' Hz and remove without asking: 60 is needed at 30 or 60 frames a second, 50 at 25 or 50, and only where you see bands. Tested on simulated light only")
    g.add_argument("--defog", type=percent, default=0, metavar="N", help="off by default. Take off the grey veil that a fogged or smeared lens lays over the picture, 0 to 100: how much of it. Measures first where on each lens it sits, from half a minute or more of the clip, and changes nothing where the lenses are clear. Sharpness that the fog took does not come back. Not for photos")
    g.add_argument("--enhance", choices=tuple(enhance.STYLES), help="off by default. Set brightness, contrast and colour by what is in the picture, before the sliders: natural is restrained, vivid has more punch")
    g.add_argument("--enhance-strength", type=percent, default=100, metavar="N", help="0 to 100, the default")
    g.add_argument("--look", choices=tuple(looks.LOOKS), help="off by default. A ready-made look, after --enhance and before the sliders: hdr opens shadows, holds bright skies back and brings out detail; bw is black and white. For more local contrast alone use --definition")
    g.add_argument("--look-strength", type=percent, default=100, metavar="N", help="0 to 100, the default")
    g = q.add_argument_group("what needs the MediaSDK", "these and --stitch sdk-ai use networks that run in your own copy of it, see docs/sdk/defringe-colour-plus.md, deflicker.md and ai-stitch.md")
    g.add_argument("--sdk", metavar="FOLDER", help="the SDK's folder, the one with lib and bin/models; default: the environment's INSTANT_SDK")
    g.add_argument("--sdk-colorplus", action="store_true", help="the SDK's colour plus: colours set by what is in the picture, and local contrast")
    g.add_argument("--sdk-defringe", action="store_true", help="the SDK's defringe: takes away violet rims at bright places")
    g.add_argument("--sdk-deflicker", action=argparse.BooleanOptionalAction, help="the SDK's deflicker, which smears moving things: evens out lamps that flicker, over neighbouring frames. For video only, and only where the camera noted flicker; elsewhere it changes nothing")
    view.options(q)


def looking_options(q):
    g = q.add_argument_group("as for the video", "these change where things are in the stitched picture")
    g.add_argument("--no-flowstate", dest="flowstate", action="store_false")
    g.add_argument("--direction-lock", dest="lock", action="store_true")
    g.add_argument("--accessory", choices=("auto", "none", *accessory.TYPES))
    g.add_argument("--plain", action="store_true")


def parser():
    p = argparse.ArgumentParser(prog="instant", description=__doc__)
    s = p.add_subparsers(dest="command", required=True)
    q = s.add_parser("info", help="what a clip or photo says about itself")
    q.add_argument("clip", type=Path)
    q.set_defaults(run=info)
    q = s.add_parser("frames", help="stitch frames to PNG")
    q.add_argument("clip", type=Path)
    q.add_argument("out", type=Path, help="folder for N.png")
    q.add_argument("--count", type=int, default=1, help="how many frames")
    clip_options(q)
    q.set_defaults(run=frames)
    q = s.add_parser("photo", help="stitch a photo (.insp)")
    q.add_argument("photo", type=Path)
    q.add_argument("out", type=Path, help="such as out.jpg (quality 100, as the SDK writes) or out.png")
    stitch_options(q)
    q.set_defaults(run=photo)
    p.photo = q
    q = s.add_parser("video", help="stitch to a video; the same pictures and sound as the SDK's export")
    q.add_argument("clip", type=Path)
    q.add_argument("out", type=Path, help="such as out.mp4")
    q.add_argument("--count", type=int, help="how many frames; all by default")
    clip_options(q)
    q.add_argument("--codec", choices=("libx264", "libx265", export.GPU), default="libx264", help=f"{export.GPU}: H.265 made by the graphics chip, much faster for 10 bits; other pictures than the SDK's encoder gives")
    q.add_argument("--bitrate", help="such as 60M; default: that of the clip's first video track")
    q.add_argument("--10bit", dest="ten_bit", action="store_true", help="10 bit H.265, for a 10 bit clip")
    q.add_argument("--sound", choices=export.SOUND, default="sdk", help="sdk (default) encodes it as the SDK does, copy keeps the clip's")
    q.add_argument("--crf", type=int, help="quality, lower is better. With --crf or --preset the encoder's settings are no longer the SDK's")
    q.add_argument("--preset", help="encoder preset, fast when only --crf is given")
    q.add_argument("--progress", action="store_true", help="print a line for every frame")
    q.set_defaults(run=video)
    p.video = q
    q = s.add_parser("edit", help="write a project file for a clip or photo, to be changed and rendered; see docs/projects.md")
    q.add_argument("clip", type=Path)
    q.add_argument("-o", "--out", type=Path, required=True, metavar="FILE", help="such as plan.json")
    q.set_defaults(run=edit)
    q = s.add_parser("check", help="what is wrong with a project file, or its shots and how long they are")
    q.add_argument("plan", type=Path)
    q.set_defaults(run=check)
    q = s.add_parser("render", help="make the shots of a project file")
    q.add_argument("plan", type=Path)
    q.add_argument("-o", "--out", type=Path, default=Path("exports"), metavar="FOLDER", help="for NAME.mp4 of every shot, default ./exports")
    q.add_argument("--join", type=Path, metavar="FILE", help="all shots one after the other in this film, such as film.mp4, instead of a file each")
    q.add_argument("--shot", action="append", metavar="NAME", help="only this shot; may be given several times")
    q.add_argument("--size", type=size, help="in place of the project's")
    q.add_argument("--preview", action="store_true", help="small and quick: template stitch, without what is on by default")
    q.set_defaults(run=draw)
    q = s.add_parser("find", help="list the people, animals, vehicles and boats in a frame or a stretch, wherever they are")
    q.add_argument("clip", type=Path)
    q.add_argument("--at", type=float, default=0, metavar="S", help="second of the clip, for one frame")
    q.add_argument("--from", dest="first", type=float, metavar="S", help="first second of a stretch; each thing is followed all through it")
    q.add_argument("--to", type=float, metavar="S", help="its last second, default: the clip's end")
    q.add_argument("--no-shapes", dest="shapes", action="store_false", help="leave out what only stands apart from its surroundings, such as a rock in the sea")
    q.add_argument("--json", action="store_true", help="for programs, with outlines; docs/tracking.md has the format")
    q.add_argument("-o", "--out", metavar="FILE", help=f"keep them in a file, by custom NAME{objects.SUFFIX}")
    q.add_argument("--picture", metavar="FILE", help="a JPEG or PNG of the whole sphere with boxes, outlines and names; of a stretch, four moments")
    q.add_argument("--width", type=int, default=3840, help=argparse.SUPPRESS)
    looking_options(q)
    q.set_defaults(run=find)
    q = s.add_parser("track", help="follow a thing and write keyframes that keep a flat view on it")
    q.add_argument("clip", type=Path)
    q.add_argument("--at", type=float, required=True, metavar="S", help="second of the clip at which it is where --yaw and --pitch say; it is followed both ways from there")
    q.add_argument("--yaw", type=float, required=True, metavar="N", help="to the right, as instant find says")
    q.add_argument("--pitch", type=float, required=True, metavar="N", help="up")
    q.add_argument("--box", type=span, metavar="WxH", help="width and height in degrees of a box round it, for what a single point leaves unclear")
    q.add_argument("--from", dest="first", type=float, default=0, metavar="S", help="first second, default: the clip's start")
    q.add_argument("--to", type=float, metavar="S", help="last second, default: the clip's end")
    q.add_argument("-o", "--out", required=True, help="the keyframes, for instant video --view perspective --keys FILE")
    q.add_argument("--fill", type=percent, metavar="N", help="zoom, so that the thing takes this much of the picture's height, or of its width; percent")
    q.add_argument("--size", type=size, default=(1920, 1080), help="of the picture, for --fill")
    q.add_argument("--calm", type=seconds, default=1, metavar="S", help="seconds over which the camera's way is evened out, default 1")
    q.add_argument("--within", type=seconds, default=6, metavar="N", help="how far off the middle that may leave the thing, in degrees, default 6")
    q.add_argument("--track", metavar="FILE", help="also write where the thing was, with outlines, as instant find -o does")
    looking_options(q)
    q.set_defaults(run=follow)


    q = s.add_parser("sheet", help="a contact sheet: the whole clip in one picture, time down, directions across", description="Quick and rough, from the camera's small copy (.lrv) where there is one. "
                     "The seconds and yaws it names are those of project files. A photo gives one row")
    q.add_argument("clip", type=Path)
    q.add_argument("out", type=Path, help="such as sheet.jpg")
    q.add_argument("--rows", type=whole(1, 60), default=8, metavar="N", help="moments, 8 by default")
    q.add_argument("--columns", type=whole(3, 16), default=6, metavar="N", help="directions round the circle, 6 by default")
    q.add_argument("--up", type=float, default=0., metavar="DEGREES", help="look up, or with --up=-30 down")
    q.add_argument("--start", type=float, default=0., metavar="SECONDS")
    q.add_argument("--end", type=float, metavar="SECONDS")
    q.set_defaults(run=contact)
    q = s.add_parser("suggest", help="a project file with shots where something moves", description="Looks through the clip for directions in which more moves than elsewhere, and writes them as shots of a project "
                     "file. It finds movement, not what is interesting: a flag in the wind counts, a view or a person standing still does not, and beside a walking camera whatever is near seems to move. A start to change by hand")
    q.add_argument("clip", type=Path)
    q.add_argument("-o", "--out", type=Path, required=True, metavar="FILE", help="such as plan.json; see docs/projects.md")
    q.add_argument("--shots", type=whole(1, 100), default=6, metavar="N", help="at most this many, 6 by default")
    q.add_argument("--length", type=float, default=6., metavar="SECONDS", help="of a shot, about; 6 by default. Neighbours that look the same way become one")
    q.set_defaults(run=suggestions)
    q = s.add_parser("player", help="a web page beside a 360 video that plays it as a sphere", description="Writes NAME.html beside NAME.mp4: drag to look around, wheel to zoom out to a small world. It needs only the "
                     "video and a browser, and loads nothing from the internet. Opened by a double click, browsers want the video chosen once; --play shows it at once")
    q.add_argument("video", type=Path, help="the whole sphere, as instant video makes it")
    q.add_argument("-o", "--out", type=Path, metavar="FILE", help="another name, in the same folder")
    q.add_argument("--play", action="store_true", help="show it in the browser now, from a small server for this computer only")
    q.set_defaults(run=around)
    q = s.add_parser("date", help="when clips and photos were recorded; corrects it after a wrong camera clock. The only command that writes to camera files",
                     description="Without --set: says when a file was recorded. With it: shows what would change, and writes only with --write. Changed are the dates inside the file, in place; "
                                 "not the pictures, the name or the file's own time. See docs/date.md")
    q.add_argument("files", type=Path, nargs="+", metavar="FILE", help=".insv, .lrv or .insp")
    g = q.add_mutually_exclusive_group()
    g.add_argument("--set", metavar="WHEN", help='a year (2026: same day and time), a day (2026-10-06: same time), a day and time ("2026-10-06 22:31:38") or a shift (+3h; back with an equals sign: --set=-1d12h)')
    g.add_argument("--undo", action="store_true", help="the date as it was before the last --set")
    q.add_argument("--write", action="store_true", help="do it; without this nothing is written")
    q.set_defaults(run=date)
    q = s.add_parser("web", help="the web UI, on this computer only")
    q.add_argument("path", type=Path, nargs="?", default=Path("."), help="a clip or a folder of clips; default: this folder")
    q.add_argument("--out", type=Path, default=Path("exports"), help="folder for exports, default ./exports")
    q.add_argument("--port", type=int, default=8360)
    q.add_argument("--sdk", metavar="FOLDER", help="the MediaSDK's folder, for the filters that need it; default: the environment's INSTANT_SDK")
    q.add_argument("--parallax-model", metavar="FILE", help="the network of the parallax stitch; default: the environment's INSTANT_PARALLAX")
    q.set_defaults(run=serve)
    return p


def _move_in():
    """Favourites and small pictures from when this was called insv, until December 2026"""
    for name, usual in (("XDG_CONFIG_HOME", ".config"), ("XDG_CACHE_HOME", ".cache")):
        home = Path(os.environ.get(name) or Path.home() / usual)
        for old in (home / "insv").glob("*"):
            if not (new := home / "instant" / old.name).exists():
                new.parent.mkdir(exist_ok=True)
                old.rename(new)


def main(argv=None):
    a = parser().parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))          # so that temporary files go, as after Ctrl-C
    try:
        _move_in()
        a.run(a)
    except (ValueError, NotImplementedError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"instant: {e}")


if __name__ == "__main__":
    main()
