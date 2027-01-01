"""Project files: shots of a clip or photo, each with a view, cuts, speed and fades, see docs/projects.md.
Nothing here prints; whoever calls gets the notes and the progress through functions."""
import argparse
import contextlib
import copy
import difflib
import functools
import json
import math
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import adjust, export, music, render as stitcher, sdknet, soundclean, system, view, watch

VERSION = 1
SPEEDS = .5, 20
LOUD = 4                                       # faster than this the sound is silent
SOFT = 240                                     # samples in which the sound goes down and up again where two pieces meet: no click
FILM = "codec", "bitrate", "10bit", "crf", "preset"                                            # one choice for all shots, as they can become one film
MUSIC = "music", "music-at", "music-from", "music-level", "music-fade", "music-duck", "music-repeat"
PLACED = *MUSIC, "clip", "size", "start", "count", "keys", "view", *view.TURNS, "progress", "help"   # options of the command line that have a place of their own here


# ---- which frames are shown

@dataclass(frozen=True)
class Stretch:
    """`many` frames of the clip from `first` on, at one speed"""
    first: int
    many: int
    speed: Fraction = Fraction(1)
    again: int = 0                             # how often the last one is shown once more

    @property
    def shown(self):
        """The clip's frame for every frame of the film: a slow stretch repeats, a fast one skips"""
        n = math.ceil(self.many / self.speed)
        return [self.first + int(i * self.speed) for i in range(n)] + [self.first + self.many - 1] * self.again


def pieces(first, last, cuts=(), speeds=()):
    """The frames first..last-1 without the cuts [(from, to), ...]: pieces, each a list of stretches. Between pieces the clip jumps, between
    stretches only the speed changes. speeds: [(frame from which it holds, speed), ...] in order"""
    spans, at = [], first
    for a, b in sorted(cuts):
        if a > at:
            spans.append((at, min(a, last)))
        at = max(at, b)
        if at >= last:
            break
    if at < last:
        spans.append((at, last))
    changes = [(first, Fraction(1)), *speeds]
    out = []
    for a, b in spans:
        piece = []
        for (start, speed), (end, _) in zip(changes, [*changes[1:], (last, None)]):
            if min(b, end) > max(a, start):
                a0, b0 = max(a, start), min(b, end)
                if piece and piece[-1].speed == speed:
                    piece[-1] = Stretch(piece[-1].first, piece[-1].many + b0 - a0, speed)
                else:
                    piece.append(Stretch(a0, b0 - a0, speed))
        out.append(piece)
    return out


def loudness(t, length, fade):
    """How much of picture and sound is left t seconds after a shot of this length began, 0 to 1"""
    k = np.ones_like(t)
    if fade[0]:
        k = np.minimum(k, t / fade[0])
    if fade[1]:
        k = np.minimum(k, (length - t) / fade[1])
    return np.clip(k, 0, 1)


# ---- the file

@dataclass
class Shot:
    name: str
    size: tuple
    look: object                               # view.Move, or None for the whole sphere
    pieces: list
    fade: tuple
    options: argparse.Namespace
    rate: Fraction
    before: int = 0                            # frames of the film before it
    heard: object = None                       # the clip with the sound this shot wants, if that is not its own

    @property
    def frames(self):
        return sum(len(s.shown) for p in self.pieces for s in p)

    @property
    def seconds(self):
        return float(self.frames / self.rate)


@dataclass
class Plan:
    clip: object
    shots: list
    music: list = ()                           # of music.Piece
    frames: int = 0                            # of the film of all shots, also of those left out


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except ValueError as e:
        raise ValueError(f"{path} is not JSON: {e}") from None


def save(data, path):
    """Readable: a list or object with nothing nested in it stays on one line"""
    text = json.dumps(data, indent=2, ensure_ascii=False)
    text = re.sub(r"[\[{][^\[\]{}]*[\]}]", lambda m: re.sub(r"\n\s*", " ", re.sub(r"(?<=[\[{])\n\s*|\n\s*(?=[\]}])", "", m[0])), text)
    path = Path(path)
    new = path.with_name(path.name + ".new")
    new.write_text(text + "\n")
    new.replace(path)


def new(clip, folder="."):
    """A project with one shot of all there is; folder: where its file will be"""
    c, path = stitcher.Clip.open(clip), Path(clip).resolve()
    with contextlib.suppress(ValueError):
        path = path.relative_to(Path(folder).resolve())
    times = {} if c.photo else {"start": 0, "end": round(float(c.frames / Fraction(c.rate)), 3)}
    return {"instant": VERSION, "clip": str(path), "options": {}, "shots": [{"name": "all", **times, "view": None}]}


class _Faults(list):
    @contextlib.contextmanager
    def at(self, where):
        try:
            yield
        except (ValueError, argparse.ArgumentTypeError) as e:
            self.append(f"{where}: {e}")

    def names(self, where, d, allowed):
        """Whether d is an object; names it must not have are faults"""
        if not isinstance(d, dict):
            self.append(f"{where}: must be an object, {{...}}")
            return False
        for k in d:
            if k not in allowed:
                near = difflib.get_close_matches(k, allowed, 1)
                self.append(f"{where}: unknown name {k!r}, " + (f"did you mean {near[0]!r}?" if near else f"possible are {', '.join(allowed)}"))
        return True


def _number(v, low=-math.inf, high=math.inf):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"must be a number, not {json.dumps(v)}")
    if not low <= v <= high:
        raise ValueError(f"{v:g} is not from {low:g} to {high:g}")
    return v


def _pair(v, what):
    if not isinstance(v, list) or len(v) != 2:
        raise ValueError(f"must be {what}, not {json.dumps(v)}")
    return tuple(_number(x, 0) for x in v)


def _parser(photo):
    from . import cli                          # which has the commands of this module
    p = cli.parser()
    q = p.photo if photo else p.video

    def error(text):
        raise ValueError(text)
    q.error = error
    return q


def _words(q, name, value):
    """An option as the command line has it"""
    known = {k[2:]: a for k, a in q._option_string_actions.items() if k.startswith("--") and k[2:] not in PLACED}
    names = sorted({*known, *(k[3:] for k in known if k.startswith("no-"))})
    if name in MUSIC:
        raise ValueError("is not an option here: music stands beside clip")
    if name in PLACED:
        raise ValueError("is not an option here: size stands beside clip; start, end, view and keys stand in the shot")
    if name not in names:
        near = difflib.get_close_matches(name, names, 1)
        raise ValueError("unknown option" + (f", did you mean {near[0]!r}?" if near else f", possible are {', '.join(names)}"))
    switch = name not in known or known[name].nargs == 0
    if isinstance(value, bool) and (switch or value is False and f"no-{name}" in known):
        if value:
            return [f"--{name}"] if name in known else []
        return [f"--no-{name}"] if f"no-{name}" in known else []
    if switch or isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"must be {'true or false' if switch else 'text or a number'}, not {json.dumps(value)}")
    return [f"--{name}={value}"]


def _options(faults, where, q, given, allow):
    """The words of those options that are right"""
    out = {}
    if not isinstance(given, dict):
        faults.append(f"{where}: must be an object, {{...}}")
        return out
    for k, v in given.items():
        with faults.at(f"{where}.{k}"):
            if k in FILM and not allow:
                raise ValueError("holds for the whole project: put it into the options beside clip")
            words = _words(q, k, v)
            if k == "bitrate" and not re.fullmatch(r"[1-9]\d*(\.\d+)?[kKmM]?", str(v)):
                raise ValueError(f"must be bits a second, such as 60M, not {json.dumps(v)}")
            a = q.parse_args(["clip", "out", *words])
            adjust.check({s: getattr(a, s) for s in adjust.SLIDERS})
            if getattr(a, "sound", None) == "copy":
                raise ValueError("sdk or none: copied sound cannot be cut")
            out[k] = words
    return out


def _path(faults, where, keys, mode, photo):
    """(view.Move or None, [(second, speed), ...])"""
    if not isinstance(keys, list):
        faults.append(f"{where}: must be a list of keyframes")
        return None, []
    look = view.MODES[mode] if mode else None
    allowed = [*([] if photo else ["time", "speed"]), *(view.TURNS if look else []), *(["move"] if look and not photo else [])]
    good, speeds, before = [], [], -math.inf
    for i, k in enumerate(keys):
        here = f"{where}[{i}]"
        if not look and isinstance(k, dict) and (angles := set(k) & {*view.TURNS, "move"}):
            faults.append(f"{here}: {' and '.join(sorted(angles))} {'have' if len(angles) > 1 else 'has'} no use without a view, and view is null here (the whole sphere)")
            k = {n: v for n, v in k.items() if n not in angles}
        if not faults.names(here, k, allowed):
            continue
        k = {n: v for n, v in k.items() if n in allowed}
        if photo:
            k["time"] = i
        with faults.at(f"{here}.time"):
            if "time" not in k:
                raise ValueError("is missing: seconds of the clip")
            if _number(k["time"]) <= before:
                raise ValueError(f"{k['time']:g} must come after the key before it, {before:g}")
            before = k["time"]
            with faults.at(f"{here}.speed"):
                speeds.append((before, Fraction(str(_number(k.pop("speed", 1), *SPEEDS)))))
            if look:
                with faults.at(here):
                    look = view.path([k], look).keys[0][1]
                    good.append(k)
    if photo and len(keys) > 1:
        faults.append(f"{where}: a photo has one key; make a shot for every picture")
    if not mode:
        return None, speeds
    return view.path(good, view.MODES[mode]) if good else view.still(view.MODES[mode]), speeds


def pieces_of_music(faults, given, folder, film=None):
    """music.Piece for each of the objects in the list `given`. film: its seconds, if they are known"""
    out = []
    if not isinstance(given, list):
        faults.append('music: must be a list, [{"file": "song.mp3"}, ...]')
        return out
    for i, d in enumerate(given):
        where = f"music[{i}]"
        if not faults.names(where, d, ["file", "at", "from", "length", "level", "fade", "repeat", "duck"]):
            continue
        found, song, path = len(faults), None, None
        with faults.at(f"{where}.file"):
            if not isinstance(d.get("file"), str) or not d["file"]:
                raise ValueError("must be the path of a song")
            path = Path(folder, d["file"])
            if not path.is_file():
                raise ValueError(f"there is no file {path}")
            song = music.song(path)
        at, start, length, fade, whole = 0, 0, None, (0, 0), {"level": 100, "duck": 0}
        with faults.at(f"{where}.at"):
            at = _number(d.get("at", 0), 0)
            if film is not None and at >= film:
                raise ValueError(f"{at:g} is not before the end of the film, {film:.2f} s")
        left = song and song.samples / export.RATE
        with faults.at(f"{where}.from"):
            start = _number(d.get("from", 0), 0)
            if song and start > left - .1:
                raise ValueError(f"{start:g} is not before the end of the song, {left:.2f} s")
            left = song and left - start
        repeat = d.get("repeat", False)
        if not isinstance(repeat, bool):
            faults.append(f"{where}.repeat: must be true or false, not {json.dumps(repeat)}")
        with faults.at(f"{where}.length"):
            if d.get("length") is not None:
                length = _number(d["length"], .1)
                if film is not None and at < film < at + length - .05:
                    raise ValueError(f"the music would go on to {at + length:.2f} s, and the film ends at {film:.2f} s. Leave length out, and it ends with the film")
                if song and left < length - .05 and not repeat:
                    raise ValueError(f'the song has only {left:.2f} s from there. "repeat": true plays it again')
        with faults.at(f"{where}.fade"):
            fade = _pair(d.get("fade", [0, 0]), "[in, out] in seconds")
            lasts = min([x for x in (length, left if not repeat else None) if x is not None], default=math.inf)
            if sum(fade) > lasts + .05:
                raise ValueError(f"{fade[0]:g} and {fade[1]:g} are longer than the music, {lasts:.2f} s")
        for k in whole:
            with faults.at(f"{where}.{k}"):
                whole[k] = _number(d.get(k, whole[k]), 0, 100)
        if len(faults) == found:
            out.append(music.Piece(path, song, at, start, length, whole["level"], fade, repeat, whole["duck"]))
    return out


def _small(size):
    k = min(1, 960 / max(size))
    w, h = (max(4, round(v * k / 4)) * 4 for v in size)
    return (2 * h if size[0] == 2 * size[1] else w), h


def _shot(faults, i, d, clip, q, common, size, preview, fast=False):
    where, photo = f"shots[{i}]", clip.photo
    times = [] if photo else ["start", "end", "cuts", "fade"]
    if not faults.names(where, d, ["name", *times, "view", "keys", "options"]):
        return None
    found = len(faults)
    name = d.get("name", f"shot{i + 1}")
    if not isinstance(name, str) or not name.strip() or name.startswith(".") or set(name) & set('/\\\0\n'):
        faults.append(f"{where}.name: must be text that can name a file, not {json.dumps(name)}")
    keys = d.get("keys", [])
    turned = isinstance(keys, list) and any(isinstance(k, dict) and set(k) & set(view.TURNS) for k in keys)
    mode = d.get("view", "perspective" if turned else None)
    if mode is not None and (not isinstance(mode, str) or mode not in view.MODES):
        faults.append(f"{where}.view: must be null (the whole sphere) or one of {', '.join(view.MODES)}, not {json.dumps(mode)}")
        mode = "perspective"
    look, speeds = _path(faults, f"{where}.keys", keys, mode, photo)
    fade, rate, stretches = (0, 0), Fraction(clip.rate), [[Stretch(0, 1)]]
    if not photo:
        whole = float(clip.frames / rate)
        frame = lambda t: min(clip.frames, round(Fraction(t) * rate))
        start, end = 0, whole
        with faults.at(f"{where}.start"):
            start = _number(d.get("start", 0), 0, whole)
        with faults.at(f"{where}.end"):
            end = _number(d.get("end", whole))
            if end > whole + .5 / rate:
                raise ValueError(f"{end:g} is after the end of the clip, {whole:.3f}")
            if frame(end) <= frame(start):
                raise ValueError(f"{end:g} is not after the start, {start:g}")
        cuts = d.get("cuts", [])
        if not isinstance(cuts, list):
            faults.append(f"{where}.cuts: must be a list of [from, to]")
            cuts = []
        spans = []
        for n, c in enumerate(cuts):
            with faults.at(f"{where}.cuts[{n}]"):
                a, b = _pair(c, "[from, to] in seconds of the clip")
                if b <= a:
                    raise ValueError(f"ends at {b:g}, not after its beginning at {a:g}")
                spans.append((frame(a), frame(b)))
        changes = [(frame(max(0, t)), s) for t, s in speeds]
        stretches = pieces(frame(start), frame(end), spans, changes)
        if not stretches and len(faults) == found:
            faults.append(f"{where}.cuts: leave nothing of the shot")
        with faults.at(f"{where}.fade"):
            fade = _pair(d.get("fade", [0, 0]), "[in, out] in seconds")
            length = float(sum(len(s.shown) for p in stretches for s in p) / rate)
            if sum(fade) > length and len(faults) == found:
                raise ValueError(f"{fade[0]:g} and {fade[1]:g} are longer than the shot, {length:.2f} s")
    size = size or ((1920, 1080) if mode else (5760, 2880))
    if not mode and size[0] != 2 * size[1]:
        faults.append(f"{where}.view: the whole sphere needs a size twice as wide as high, not {size[0]}x{size[1]}")
    words = {**common, **_options(faults, f"{where}.options", q, d.get("options", {}), False)}
    try:
        a = q.parse_args(["clip", "out", *(w for v in words.values() for w in v)])
    except ValueError as e:
        faults.append(f"{where}.options: {e}")
        return None
    if not preview and (needs := ["stitch"] * a.stitch.startswith("sdk") + [k for k in ("sdk-colorplus", "sdk-defringe", "sdk-deflicker") if getattr(a, k.replace("-", "_"))]):
        place = f"{where}.options" if needs[0] in d.get("options", {}) else "options"
        if not any(f.startswith(f"{place}.{needs[0]}:") for f in faults):           # the project's own options come by once per shot
            with faults.at(f"{place}.{needs[0]}"):
                sdknet.folder(a.sdk)
    if fast:
        a.fast, a.crf, a.preset = True, None, None
    if preview:
        a.fast = False
        a.plain, a.stitch, a.sdk_colorplus, a.sdk_defringe = True, "template", False, False
        a.fusion = a.denoise = a.sdk_deflicker = a.deflicker = None                              # as --plain settles them
        a.defringe, a.ten_bit, a.codec, a.bitrate, a.crf, a.preset = 0, False, "libx264", None, 26, "veryfast"
        size = _small(size)
    return Shot(name, size, look, stretches, fade, a, rate)


def check(data, folder=".", size=None, preview=False, only=None, fast=False):
    """The Plan of what `load` gave, or ValueError with a line for everything that is wrong and where.
    folder: that of the file. size: in place of the project's, for the shots in `only` if given. preview: small and quick. only: names of shots. fast: the graphics chip encodes"""
    from . import cli
    faults, songs, film, own = _Faults(), [], 0, None
    if faults.names("project", data, ["instant", "clip", "size", "options", "shots", "music"]):
        if data.get("instant") != VERSION:
            faults.append(f"instant: must be {VERSION}, the version of the format")
        with faults.at("size"):
            if (given := data.get("size")) is not None:
                if not isinstance(given, str):
                    raise ValueError(f'must be text such as "3840x2160", not {json.dumps(given)}')
                own = cli.size(given)
        clip = None
        with faults.at("clip"):
            if not isinstance(data.get("clip"), str):
                raise ValueError("must be the path of a clip or photo")
            path = Path(folder, data["clip"])
            if not path.is_file():
                raise ValueError(f"there is no file {path}")
            try:
                clip = stitcher.Clip.open(path)
            except (ValueError, KeyError, IndexError, NotImplementedError, OSError, subprocess.CalledProcessError) as e:
                raise ValueError(f"cannot open {path}: {e}") from None
        shots, chosen = data.get("shots"), lambda i, d: not only or isinstance(d, dict) and d.get("name", f"shot{i + 1}") in only
        if not isinstance(shots, list) or not shots:
            faults.append("shots: must be a list with at least one shot")
        elif clip:
            q = _parser(clip.photo)
            common = _options(faults, "options", q, data.get("options", {}), True)
            shots = [_shot(faults, i, d, clip, q, common, size if size and chosen(i, d) else own, preview, fast) for i, d in enumerate(shots)]
            seen, film = {}, 0
            for i, s in enumerate(shots):
                if s and isinstance(s.name, str) and seen.setdefault(s.name, i) != i:
                    faults.append(f"shots[{i}].name: {s.name!r} is the name of shots[{seen[s.name]}] too")
            for s in shots if all(shots) else ():
                s.before, film = film, film + s.frames
        if data.get("music") and clip:
            if clip.photo:
                faults.append("music: a photo makes pictures, and those have no sound")
            else:
                songs = pieces_of_music(faults, data["music"], folder, float(film / Fraction(clip.rate)) if film and not faults else None)
    if faults:
        raise ValueError("\n".join(faults))
    for name in only or ():
        if name not in seen:
            raise ValueError(f"no shot is called {name!r}; there are {', '.join(seen)}")
    return Plan(clip, [s for s in shots if not only or s.name in only], songs, film)


# ---- the film

def render(plan, out, join=None, progress=None, note=None):
    """Make the shots, NAME.mp4 each in the folder `out` (NAME.jpg from a photo), or one film `join` of them all; gives the paths.
    progress(n, total): frames drawn. note(text): what the options could not do"""
    from . import cli
    said, tell = set(), note or (lambda text: None)

    def once(text):
        if text not in said:
            said.add(text)
            tell(text)
    if join and plan.clip.photo:
        raise ValueError("pictures of a photo cannot be joined to a film")
    if join and len(sizes := {s.size for s in plan.shots}) > 1:
        raise ValueError(f"a film has one size, but its shots have {' and '.join(sorted('%dx%d' % s for s in sizes))}: give one, beside clip or with --size")
    if join and Path(join).suffix.lower() != ".mp4":
        raise ValueError(f"the film's name has to end in .mp4, not {Path(join).name}")
    Path(join).parent.mkdir(parents=True, exist_ok=True) if join else Path(out).mkdir(parents=True, exist_ok=True)
    films = [(Path(join), plan.shots)] if join else [(Path(out, s.name + (".jpg" if plan.clip.photo else ".mp4")), [s]) for s in plan.shots]
    if any(path.exists() and path.samefile(plan.clip.path) for path, _ in films):
        raise ValueError("this would overwrite the clip itself")
    total, done = sum(t.many for s in plan.shots for p in s.pieces for t in p), 0

    def step():
        nonlocal done
        done += 1
        if progress:
            progress(done, total)
    for path, shots in films:
        if plan.clip.photo:
            a, c = _settled(cli, shots[0], plan.clip, once)
            cli.save(c, a, shots[0].look, path)
            step()
        else:
            with watch.awake(lambda text: once(f"{path.name}: {text}")):
                _film(cli, plan, shots, path, step, once, alone=not join)
    return [path for path, _ in films]


def _settled(cli, shot, clip, note, start=0, count=0):
    """(options, clip) for some frames of a shot, with what is on by default filled in"""
    a = copy.copy(shot.options)
    a.size, a.note = shot.size, note
    c = cli.guard(copy.copy(clip), a)
    clip.__dict__.update({k: v for k, v in c.__dict__.items() if k == "_front"})          # looked for once, not for every shot
    cli.settle(a, c, start, count)
    return a, c


def _film(cli, plan, shots, path, step, note, alone):
    clip, place = plan.clip, lambda frame: round(frame * export.RATE / Fraction(plan.clip.rate))
    if alone and len(shots[0].pieces) == 1 and len(only := shots[0].pieces[0]) == 1 and only[0].speed == 1 and only[0].first + only[0].many == clip.frames and not any(shots[0].fade):
        shots = [copy.copy(shots[0])]          # as `instant video` and the SDK end a clip
        shots[0].pieces = [[Stretch(only[0].first, only[0].many, again=max(0, export.length(clip) - clip.frames))]]
    jobs = []
    for s in shots:
        at, times = 0, (np.arange(s.frames) + .5) / float(s.rate)
        gains = loudness(times, s.seconds, s.fade)
        for p in s.pieces:
            start, count = p[0].first, sum(t.many for t in p)
            shown = [n - start for t in p for n in t.shown]
            jobs.append((s, start, count, list(zip(shown, gains[at:at + len(shown)])), *_settled(cli, s, clip, note, start, count)))
            at += len(shown)
    ten = any(cli.deep(a, c) for *_, a, c in jobs)
    first = jobs[0][4]                         # the encoder's options are the same in all
    if ten and not first.ten_bit:
        note("10 bit H.265, as the clip has 10 bits and denoise or the like is on")
    if first.ten_bit and not ten:
        note("the clip has 8 bits, and so will the video")
    size, new = shots[0].size, path.with_name(f".{path.stem}.part.mp4")
    with tempfile.TemporaryDirectory(prefix="instant-") as d:
        fifo, voice = Path(d, "pictures"), Path(d, "sound.m4a")
        if system.FIFOS:
            os.mkfifo(fifo)
        loud = plan.music or any(s.options.sound != "none" for s in shots)
        if loud:                               # a shot by itself has the music of its place in the film
            before = shots[0].before if alone else 0
            shots = _cleaned(clip, shots, d, note)
            export.apart(_sound, clip, shots, voice, plan.music, place(before), place(max(plan.frames * alone, before + sum(s.frames for s in shots))))
        try:
            with export.film([*stitcher.tags(clip), *cli.coder(first, clip, ten, size)], clip, size, ten, loud and voice, new) as (give, writer):
                for s, start, count, shown, a, c in jobs:
                    part = export.Part(functools.partial(_edited, give, shown, lambda p, k: _dimmed(p, k, size, ten, clip.full_range), start), writer, fifo, size[0] * size[1] * 3 // 2 * (1 + ten))
                    stitcher.video(c, size, part, start, count, ["-f", "rawvideo"], sound="none", progress=lambda _: step(), **cli.pictures(a, c, start, count, s.look, ten))
            new.replace(path)
        finally:
            new.unlink(missing_ok=True)


def _edited(give, shown, dimmed, start, pictures):
    """Gives those of the pictures that are shown, [(which, how bright), ...], to the encoder"""
    pictures, at, a = iter(pictures), -1, None
    for n, k in shown:
        while at < n:
            a, at = next(pictures, None), at + 1
            if a is None:
                raise ValueError(f"frame {start + at} was not drawn")
        give(a if k == 1 else dimmed(a, k))
    for a in pictures:                         # after the last one that is shown
        pass


def _dimmed(data, k, size, ten, full_range):
    """A yuv420p picture with only the part k of its light"""
    top, luma = 1024 if ten else 256, size[0] * size[1]
    v, kind = np.arange(top), "<u2" if ten else "u1"
    black, grey = 0 if full_range else top // 16, top // 2
    table = [np.floor((v - zero) * k + zero + .5).astype(kind) for zero in (black, grey)]
    a = np.frombuffer(data, kind)
    return np.concatenate([table[0][a[:luma]], table[1][a[luma:]]])


def _sound(clip, shots, out, pieces=(), first=0, film=0):
    """The sound of these shots, one after the other, to an .m4a. pieces: of music, for a film of so many samples of which these are those from `first` on"""
    n = export.samples(clip, sum(s.frames for s in shots))
    blocks = _blocks(_played(clip, shots), n)
    if pieces:
        talking = _talking(clip, shots, n) if any(p.duck for p in pieces) else None
        blocks = music.mixed(blocks, [_blocks(p.played(first, n, film, talking), n) for p in pieces], out.with_suffix(".raw"))
    export.encode_sound(blocks, out)


def _cleaned(clip, shots, folder, note):
    """The shots, each with the clip as its levels for voices, wind and the rest make it sound. Before the sound gets a process of its own, so that notes and faults are told here"""
    spans = lambda s: [(t.first, t.many) for p in s.pieces for t in p if not _quiet(s, t)]
    return [replace(s, heard=soundclean.heard(clip, s.options, spans(s), folder, note)) if spans(s) else s for s in shots]


def over(a, start, pieces, heard=None):
    """For `instant video`: what makes the sound of its frames from `start` on, with these options and this music. heard: as in Shot"""
    return functools.partial(_over, argparse.Namespace(sound=a.sound, sound_level=a.sound_level, sound_voices=a.sound_voices), heard, start, pieces)


def _over(a, heard, start, pieces, clip, _, total, out):
    _sound(clip, [Shot("all", None, None, [[Stretch(start, total)]], (0, 0), a, Fraction(clip.rate), heard=heard)], out, pieces, 0, round(total * export.RATE / Fraction(clip.rate)))


def _quiet(s, t):
    return t.speed > LOUD or s.options.sound == "none"


def _talking(clip, shots, n):
    """How much people talk, 0 to 1, at every FRAMEth of the n samples. Where the clip is not heard nobody does"""
    talk, out, at = music.talk(clip), np.zeros(n // export.FRAME + 1, bool), 0
    for s, t in ((s, t) for s in shots for p in s.pieces for t in p):
        a, b = (round(f * export.RATE / Fraction(clip.rate)) for f in (at, at + len(t.shown)))
        at += len(t.shown)
        if not _quiet(s, t) and s.options.sound_level and s.options.sound_voices:
            i = np.arange(-(-a // export.FRAME), min(-(-b // export.FRAME), len(out)))
            k = ((i * export.FRAME - a) * float(t.speed) + t.first * export.RATE / float(Fraction(clip.rate))) / export.FRAME
            out[i] = talk[np.minimum(k.astype(int), len(talk) - 1)]
    return music.eased(out)


def _played(clip, shots):
    """The samples that belong to the shown frames, in arrays of any length. Each stretch gets exactly the time its pictures take."""
    place, at = lambda frame: round(frame * export.RATE / Fraction(clip.rate)), 0
    parts = [(s, t) for s in shots for p in s.pieces for t in p]
    begun = {id(s): place(sum(o.frames for o in shots[:i])) for i, s in enumerate(shots)}
    for i, (s, t) in enumerate(parts):
        first, at = place(at), at + len(t.shown)
        n, done = place(at) - first, 0
        silent = _quiet(s, t)
        whole = -(-n // export.FRAME) * export.FRAME
        source = (np.zeros((export.FRAME, 2), "<f4") for _ in range(0, whole, export.FRAME)) if silent else export.raw_sound(s.heard or clip, t.first, whole, float(t.speed))
        for a in source:
            a = a[:n - done]
            x = done + np.arange(len(a)) + .5
            k = loudness((first - begun[id(s)] + x) / export.RATE, s.seconds, s.fade)
            if i:
                k = np.minimum(k, x / SOFT)
            if i < len(parts) - 1:
                k = np.minimum(k, (n - x) / SOFT)
            yield a * (k * (s.options.sound_level / 100))[:, None].astype("<f4")
            done += len(a)


def _blocks(arrays, n):
    """The first n samples in blocks as export.encode_sound wants them, silence if there are too few"""
    rest, given = np.zeros((0, 2), "<f4"), 0
    for a in arrays:
        rest = np.concatenate([rest, a])
        while len(rest) >= export.FRAME and given < n:
            yield rest[:export.FRAME]
            rest, given = rest[export.FRAME:], given + export.FRAME
    while given < n:
        yield np.concatenate([rest, np.zeros((export.FRAME - len(rest), 2), "<f4")])
        rest, given = rest[:0], given + export.FRAME
