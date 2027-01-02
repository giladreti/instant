"""The web UI: a page with the clips of a folder, and an editor for each.

Every stitched picture and every export is made by an `instant` process of its own, so the page can do only what the command line does.
What the page plays, and shows until a stitched picture is there, is the draft of draft.py.
The server listens on 127.0.0.1, checks the Host header, and wants a custom header on every POST, which other sites cannot send.
Clips are named by their number in the list, never by a path from the page. So are songs: the page sends a song that the person chose in the browser, or takes one that a
project in the folder of exports names already, and the server gives out its samples, never the file.
"""
import argparse
import collections
import contextlib
import dataclasses
import filecmp
import functools
import hashlib
import http.server
import itertools
import json
import os
import re
import signal
import subprocess
import sys
import shutil
import tempfile
import threading
import time
import urllib.parse
import wave
import zipfile
from fractions import Fraction
from pathlib import Path
import cv2
import numpy as np

from . import accessory, adjust, chip, color, draft, finder, finding, fog, guess, keeper, music, objects, parallax, photodenoise, picture as pictures, player, project, redate, render, sdknet, soundclean, system, view
from .names import PARTS
from .options import size as output_size

PAGE = Path(__file__).with_name("page")
FILES = {"/": ("index.html", "text/html"), **{f"/{n}": (n, k) for n, k in (("style.css", "text/css"), ("icons.js", "text/javascript"), ("common.js", "text/javascript"), ("clips.js", "text/javascript"), ("viewer.js", "text/javascript"), ("tint.js", "text/javascript"), ("sound.js", "text/javascript"), ("parts.js", "text/javascript"), ("objects.js", "text/javascript"), ("editor.js", "text/javascript"))}}
LOCAL = "127.0.0.1", "localhost"
SIZES = 1024, 1920, 2880, 3840, 5760, 7680
PRESETS = "ultrafast", "veryfast", "fast", "medium", "slow"
COLOURS = *adjust.SLIDERS, "enhance", "enhance-strength", "look", "look-strength"          # what comes after everything else, but for a photo's denoiser
STEADY = "flowstate", "lock", "unstabilised"
FILM = *project.FILM, "sound", "sound-level", *(f"sound-{k}" for k in PARTS), "deflicker"           # options without a meaning for one picture; our deflicker first has to read seconds of the clip
OBJECTS = objects.SUFFIX                           # what was found in a clip, beside its project
LONGEST = 1 << 30                                # bytes of a song
KEPT = 600e6                                     # bytes of preview pictures on disk


def find(target):
    target = Path(target).expanduser().resolve()
    clips = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.suffix.lower() in (".insv", ".insp") and p.is_file())
    if not clips:
        raise ValueError(f"no .insv clip or .insp photo in {target}")
    return clips


def _flat(o):
    if o is not None and not (isinstance(o, dict) and set(o) == {"size", "view", "key"} and isinstance(o["key"], dict) and set(o["key"]) <= set(view.TURNS) and o["view"] in view.MODES):
        raise ValueError("flat needs size, view and key")
    return o


def _spawn(args, module="instant", stdin=subprocess.DEVNULL, **env):
    return system.spawn([sys.executable, "-m", module, *args], stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", env={**os.environ, **env})


def _fog_file(path, node):
    """Where the map of a clip's fogged lenses near second node * fog.NODE is kept; another way of measuring has other files"""
    return draft.folder(path) / f"fog-{hashlib.sha256(Path(fog.__file__).read_bytes()).hexdigest()[:8]}-{node}.npz"


def _keep_fog():
    """Lets this process take fog.py's maps from the cache, and put new ones there: a map depends on the clip and the time only"""
    measure = fog.measure

    def kept(clip, nodes, progress=None):
        nodes, out = list(nodes), {}
        for k in nodes:
            with contextlib.suppress(OSError, ValueError, KeyError, zipfile.BadZipFile), np.load(_fog_file(clip.path, k)) as f:
                out.update({(k, i): f[str(i)] if str(i) in f else None for i in (0, 1)})
        new = measure(clip, [k for k in nodes if (k, 0) not in out], progress) if any((k, 0) not in out for k in nodes) else {}
        for k in {k for k, _ in new}:
            file = _fog_file(clip.path, k)
            file.parent.mkdir(parents=True, exist_ok=True)
            part = file.with_name(f"{os.getpid()}.npz")
            np.savez(part, **{str(i): new[k, i] for i in (0, 1) if new[k, i] is not None})
            part.replace(file)
        return {**out, **new}
    fog.measure = kept


def _fog_nodes(clip, frame):
    """The maps that fog.find wants for one frame"""
    k = int(frame / (float(Fraction(clip.rate)) * fog.NODE))
    return [k, k + 1]


def _program(options):
    """The program that makes a picture or film with these options"""
    return "instant.web" if options.get("defog") else "instant"


def _helper(args, stdin=subprocess.DEVNULL, module="instant.draft"):
    """draft.py, or another part, in a process of its own, with less claim to the processor than what the user waits for"""
    return system.spawn([sys.executable, "-m", module, *args], True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, stdin=stdin)


def _number(o, key, low, high, default=None):
    v = o.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise ValueError(f"{key} must be a whole number from {low} to {high}")
    return v


def _choice(o, key, values, default):
    v = o.get(key, default)
    if v not in values:
        raise ValueError(f"{key} must be one of {', '.join(map(str, values))}")
    return v


def _words(options):
    """Options of a project file, as the command line has them"""
    return [f"--{'no-' * (v is False)}{k}" if isinstance(v, bool) else f"--{k}={v}" for k, v in options.items()]


def _fits(name, camera):
    try:
        return bool(accessory.number(name, camera))
    except ValueError:
        return False


def _has(find):
    try:
        return bool(find())
    except ValueError:
        return False


def _steady(looked):
    """The stabilisation that directions belong to, from the options of docs/tracking.md"""
    looked = looked or {}
    return "unstabilised" if looked.get("flowstate") is False else "lock" if looked.get("lock") else "flowstate"


def _second(o, key, last):
    v = o.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= last + 1:
        raise ValueError(f"{key} must be a second of the clip")
    return min(float(v), last)


def _places(v):
    """Clicks and corners: directions in degrees, a click with whether it belongs to the thing"""
    if v is not None and not (isinstance(v, list) and len(v) <= 200 and all(isinstance(c, list) and 2 <= len(c) <= 3 and all(isinstance(x, (int, float)) and abs(x) <= 1e6 for x in c) for c in v)):
        raise ValueError("expected directions")
    return v


def _marks():
    """The user's favourites: not a cache, and never in the clips' folder"""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "instant" / "favourites.json"


def _favourites():
    try:
        return set(json.loads(_marks().read_text()))
    except FileNotFoundError:
        return set()


def _mark(path):
    """A clip keeps its star when it is moved: the camera's names have the time in them"""
    return f"{path.name} {path.stat().st_size}"


def render_size(text):
    try:
        return output_size(str(text))
    except argparse.ArgumentTypeError as e:
        raise ValueError(f"size: {e}") from None


class Stopped(Exception):
    """The user has stopped a search"""


class App:
    def __init__(self, target, out):
        self.clips, self.out = find(target), Path(out).expanduser().resolve()
        self.one = Path(target).expanduser().is_file()
        self.cards, self.helpers, self.closing, self.carding = {}, set(), False, None
        self.copies = {}                                   # clip -> {"state", "done", "error"} of a small copy that is made here
        self.fogs = {}                                     # (clip, first map) -> how far its measuring is
        self.opened, self.lock = {}, threading.Lock()
        self.jobs, self.ids, self.wake = collections.OrderedDict(), itertools.count(1), threading.Condition()
        self.batch = []                                    # what the last "render projects" was about, in its order
        self.cache = tempfile.TemporaryDirectory(prefix="instant-web-")
        self.keeper = keeper.Keeper(Path(self.cache.name) / "networks", sdknet.Network)
        self.finder, self.finding, self.found, self.keeping = None, threading.Lock(), None, threading.Lock()
        self.filling, self.fill = threading.Lock(), None   # the outlines between two looks that are being made: {"sig", "run", "process", "of", "ready", "state", "asked"}
        self.sheeting, self.proposing, self.proposer = threading.Lock(), threading.Lock(), None
        self.writing, self.dating = threading.Lock(), None              # the camera file whose date is being changed
        self.songs, self.listening = [], threading.Lock()               # the files that the page may name
        self.parting = None                                # whose sound is being taken apart: {"clip", "want": [pieces], "asked"}, and {"error"} when that failed
        self.showing, self.spare, self.measuring = None, None, threading.Lock()
        threading.Thread(target=self._work, daemon=True).start()

    def prepare(self):
        """Dates, lengths and pictures of the cards, in the background; what was made before is there at once"""
        threading.Thread(target=self._prepare, daemon=True).start()

    # --- clips -------------------------------------------------------------------------------------------------------
    def clip(self, n):
        with self.lock:
            if n not in self.opened:
                self.opened[n] = draft.readable(self.clips[n])
            return self.opened[n]

    def about(self, n):
        c = self.clip(n)
        return {"name": c.path.name, "camera": c.camera, "lens": list(c.size), "rate": c.rate, "frames": c.frames, "bits": 10 if c.ten_bit else 8, "photo": c.photo,
                "firmware": c.meta.get("fw_version", ""), "path": str(c.path), "mb": round(c.path.stat().st_size / 1e6), "date": draft.about(c)["date"], "time": draft.about(c)["time"], "cache": draft.used(), "cached": str(draft.home()), "small": "the camera's, .lrv" if not c.photo and draft.beside(c.path) else "made here" if draft.small(c) else "", "sound": bool(getattr(c, "channels", 0)), "projects": [self._summary(p, d) for p, d in self.projects(n)], "noted": {k: getattr(guess.found(c), k) for k in ("name", "how", "lacks")}, "undo": self._undoable(n), "fog": None if c.photo else fog.lacks(c), "accessories": [k for k in accessory.TYPES if _fits(k, c.camera)]}

    def listing(self):
        projects, stars = self.projects(), _favourites()
        by = collections.defaultdict(list)
        for f, d in projects:
            by[self._about(f, d)].append(self._summary(f, d))
        return {"clips": [{"id": i, "path": str(p), "name": p.name, "folder": p.parent.name, "mb": round(p.stat().st_size / 1e6), "photo": p.suffix.lower() == ".insp", **{k: bool(v) if k in ("strip", "planet") else v for k, v in self.cards.get(i, {}).items()},
                           "favourite": _mark(p) in stars, "projects": by.get(p.resolve(), [])} for i, p in enumerate(self.clips)],
                "out": str(self.out), "folder": str(os.path.commonpath([p.parent for p in self.clips])), "one": self.one, "sizes": SIZES, "presets": PRESETS, "modes": {k: dataclasses.asdict(v) for k, v in view.MODES.items()}, "farthest": view.FARTHEST, "sliders": adjust.SLIDERS, "thumbs": draft.THUMBS,
                "sdk": _has(sdknet.folder), "parallax": _has(parallax.model)}

    def favourite(self, n, on):
        with self.lock:
            stars = _favourites()
            (stars.add if on else stars.discard)(_mark(self.clips[n]))
            _marks().parent.mkdir(parents=True, exist_ok=True)
            new = _marks().with_suffix(f".{os.getpid()}")
            new.write_text(json.dumps(sorted(stars), indent=1, ensure_ascii=False))
            new.replace(_marks())

    def _prepare(self):
        p = self.carding = self._help(["cards", *map(str, self.clips)], subprocess.PIPE)
        for line in p.stdout if p else ():
            d = json.loads(line)
            n = d.pop("n")
            with self.lock:
                self.cards[n] = {**self.cards.get(n, {}), **d.pop("about", {}), **d}
        if error := self._done(p):
            with self.lock:
                for n in range(len(self.clips)):
                    if "strip" not in self.cards.get(n, {}) and not self.closing:
                        self.cards[n] = {"bad": error, **self.cards.get(n, {})}
                    elif not self.closing:
                        self.cards[n].setdefault("planet", "")
        draft.trim()

    def want(self, clips):
        """These cards are in sight: their pictures first"""
        if not isinstance(clips, list) or not all(type(n) is int for n in clips):
            raise ValueError("expected a list of numbers")
        with self.lock, contextlib.suppress(OSError, ValueError):            # it may have ended
            if self.carding:
                self.carding.stdin.write(json.dumps(clips) + "\n")
                self.carding.stdin.flush()

    def _help(self, args, stdin=subprocess.DEVNULL, module="instant.draft"):
        with self.lock:
            if self.closing:
                return None
            p = _helper(args, stdin, module)
            self.helpers.add(p)
            return p

    def _done(self, p):
        """What it said when it failed, or None"""
        if not p:
            return "the server ends"
        said = p.communicate()[1]
        with self.lock:
            self.helpers.discard(p)
        return (said.strip().split("\n")[-1][-300:] or "it was stopped") if p.returncode else None

    # --- the draft that is played ------------------------------------------------------------------------------------
    def turns(self, n, steady):
        c = self.clip(n)
        file = draft.folder(c.path) / f"turns-{steady}.npy"
        if not file.is_file() and (error := self._done(self._help(["turns", steady, str(c.path)]))):
            raise ValueError(error)
        return draft.np.load(file).astype("<f4").tobytes()

    def copy(self, n, make=False):
        """How far the small copy of a clip is; make: begin it"""
        c = self.clip(n)
        if draft.small(c):
            return {"state": "ready"}
        with self.lock:
            j = self.copies.get(n)
            if make and (not j or j["state"] == "failed"):
                j = self.copies[n] = {"state": "running", "done": 0, "count": c.frames}
                threading.Thread(target=self._copy, args=(c, j), daemon=True).start()
            return dict(j or {"state": "none"})

    def _copy(self, c, j):
        p = self._help(["small", str(c.path)])
        for line in p.stdout if p else ():
            j["done"] = json.loads(line)["frames"]
        error = self._done(p)
        j.update(state="failed", error=error) if error else j.update(state="ready")

    def fog(self, n, frame):
        """Whether the lenses have been measured round this frame: begins it. {"state", "done", "count"}, or when it is ready whether both are "clear" """
        c = self.clip(n)
        if c.photo or fog.lacks(c):
            raise ValueError("a photo cannot tell a fogged lens from mist" if c.photo else fog.lacks(c))
        nodes = _fog_nodes(c, frame)
        files = [_fog_file(c.path, k) for k in nodes]
        with self.lock:
            j = self.fogs.get((n, nodes[0]))
            if not (j and j["state"] == "running") and all(f.is_file() for f in files):
                self.fogs.pop((n, nodes[0]), None)
                return {"state": "ready", "clear": not any(np.load(f).files for f in files)}
            if not j or j["state"] != "running":
                j = self.fogs[n, nodes[0]] = {"state": "running", "done": 0, "count": 0}
                threading.Thread(target=self._fog, args=(c, nodes, j), daemon=True).start()
            return dict(j)

    def _fog(self, c, nodes, j):
        with self.measuring:                               # one after the other: it decodes with all it can get
            p = self._help(["fog", str(c.path), *map(str, nodes)], module="instant.web")
            for line in p.stdout if p else ():
                j["done"], j["count"] = json.loads(line)
            error = self._done(p)
        j.update(state="failed", error=error) if error else j.update(state="ready", clear=False)

    def _command(self, *args):
        """One of instant's own commands in a process of its own: what is wrong, or None"""
        error = self._done(self._help([*map(str, args)], module="instant"))
        return error and error.removeprefix("instant: ")

    def sheet(self, n):
        """The contact sheet of a clip"""
        c = self.clip(n)
        file = draft.folder(c.path) / "sheet.jpg"
        with self.sheeting:
            if not file.is_file():
                new = file.with_name("new-sheet.jpg")
                if error := self._command("sheet", c.path, new):
                    raise ValueError(error)
                new.replace(file)
        return file

    def propose(self, n):
        """A new project with shots where something moves; one that is there is never touched"""
        c = self.clip(n)
        if c.photo:
            raise ValueError("a photo has no movement")
        if not self.proposing.acquire(blocking=False):
            raise ValueError("another clip is being looked through: wait for it, or stop it")
        try:
            folder = self.out / "projects"
            folder.mkdir(parents=True, exist_ok=True)
            names = (f"{c.path.stem} movement{f' {i}' if i > 1 else ''}" for i in itertools.count(1))
            name = next(x for x in names if not (folder / f"{x}.json").exists())
            p = self.proposer = self._help(["suggest", str(c.path), "-o", str(folder / f"{name}.json")], module="instant")
            error = self._done(p)
            if p and system.stopped(p):
                raise Stopped
            if error:
                raise ValueError(error.removeprefix("instant: "))
            return self._summary(folder / f"{name}.json", project.load(folder / f"{name}.json"))
        finally:
            self.proposer = None
            self.proposing.release()

    # --- the recording date, the only thing here that writes to camera files; redate.py does it --------------------------
    def _changes(self, n, o):
        """What redate would write for {"set": text} or {"undo": true}. small: the camera's small copy, too"""
        path, undo = self.clips[n], o.get("undo") is True
        if undo == isinstance(o.get("set"), str):
            raise ValueError("either set or undo")
        plan = redate.plan_undo if undo else lambda p: redate.plan(p, o["set"])
        out = [plan(path)]
        if o.get("small") is True and (small := draft.beside(path)):
            if undo:                                   # only where the same change was made to it
                with contextlib.suppress(ValueError):
                    c = plan(small)
                    out += [c] * ((c.old, c.new) == (out[0].old, out[0].new))
            else:
                out.append(plan(small))
        return out

    def date(self, n, o):
        """What would change; writes nothing. confirm: stands for exactly these bytes in exactly these places"""
        changes, small = self._changes(n, o), draft.beside(self.clips[n])
        return {"files": [{"name": c.path.name, "old": str(c.old), "new": str(c.new), "places": len(c.places), "bytes": sum(len(old) for _, old, _ in c.places)} for c in changes],
                "small": small.name if small else None, "confirm": hashlib.sha256(repr(changes).encode()).hexdigest()}

    def redate(self, n, o):
        """Writes the change that `date` has shown, and no other. Not while a render uses the clip"""
        path = self.clips[n].resolve()
        if not self.writing.acquire(blocking=False):
            raise ValueError("the date of another file is being written: one at a time")
        about = {}
        try:
            with self.wake:
                if any(j["state"] in ("waiting", "running") and j["source"] == path for j in self.jobs.values()):
                    raise ValueError("a render uses this file: wait until it is done, or cancel it. Nothing was written")
                self.dating = path
            changes = self._changes(n, o)
            if o.get("confirm") != hashlib.sha256(repr(changes).encode()).hexdigest():
                raise ValueError("this is not the change that was shown. Nothing was written; look at it again")
            done = []
            for c in changes:
                try:
                    redate.write(c, note=o.get("undo") is not True)
                except (ValueError, OSError) as e:
                    raise ValueError(f"{e}." + (f" {', '.join(done)} was written before that, and can be taken back" if done else "")) from None
                done.append(c.path.name)
        finally:
            with self.wake:
                self.dating = None
            with self.lock:
                self.opened.pop(n, None)
            with contextlib.suppress(ValueError, OSError):
                about = draft.about(self.clip(n))
                with self.lock:
                    self.cards[n] = {**self.cards.get(n, {}), **about}
            self.writing.release()
        return {**{k: about.get(k, "") for k in ("date", "time")}, "written": done, "undo": self._undoable(n)}

    def _undoable(self, n):
        with contextlib.suppress(ValueError, OSError):
            return bool(redate.plan_undo(self.clips[n]))
        return False

    # --- sound and music ---------------------------------------------------------------------------------------------
    def _song_path(self, text):
        return (self.out / "projects" / text).resolve()

    def _allow_songs(self):
        """Learns the songs that were sent here, and those that the projects on the disk name"""
        found = [p for p in sorted((self.out / "projects" / "music").glob("*")) if p.is_file() and not p.name.startswith(".")]
        for _, d in self.projects():
            found += [self._song_path(m["file"]) for m in (d.get("music") if isinstance(d.get("music"), list) else []) if isinstance(m, dict) and isinstance(m.get("file"), str)]
        with self.lock:
            self.songs += [p for p in dict.fromkeys(p.resolve() for p in found) if p not in self.songs]

    def _song_name(self, path):
        """What a project file calls it"""
        home = (self.out / "projects").resolve()
        return path.relative_to(home).as_posix() if path.is_relative_to(home) else str(path)

    def list_songs(self):
        self._allow_songs()
        return [{"id": i, "file": self._song_name(p), "name": p.name} for i, p in enumerate(self.songs)]

    def song(self, n):
        """Length, and waveform (0 to 255 for every hundredth of a second)"""
        with self.listening:
            s = music.song(self.songs[n])
            return {"seconds": s.samples / music.RATE, "peaks": (s.peaks * 255).round().astype(int).tolist()}

    def samples(self, n):
        """Its sound as a render has it, for the page to play: in such a file every browser finds every moment"""
        file = Path(self.cache.name) / "songs" / str(n)
        with self.listening:
            if not file.exists():
                file.parent.mkdir(exist_ok=True)
                new = file.with_name("new")
                with wave.open(str(new), "wb") as f:
                    f.setparams((2, 2, music.RATE, 0, "NONE", ""))
                    for a in music.decoded(self.songs[n]):
                        f.writeframes((a.clip(-1, 1) * 32767).round().astype("<i2").tobytes())
                new.replace(file)
                for old in sorted(file.parent.iterdir(), key=lambda p: p.stat().st_mtime)[:-4]:
                    with contextlib.suppress(OSError):     # Windows keeps one that is being played
                        old.unlink()
        return file

    def add_song(self, name, source, size):
        """Keeps a song that the page sends, beside the projects, if there is sound in it. source: a file to read `size` bytes from"""
        name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", name).strip(" .")[-120:] or "song"
        folder = self.out / "projects" / "music"
        folder.mkdir(parents=True, exist_ok=True)
        number, new = tempfile.mkstemp(prefix=".new-", suffix=Path(name).suffix, dir=folder)
        new = Path(new)
        try:
            with open(number, "wb") as f:
                while size and (data := source.read(min(1 << 20, size))):
                    f.write(data)
                    size -= len(data)
            if size:
                raise ValueError("the song did not arrive whole")
            try:
                music.song(new)
            except ValueError:
                raise ValueError(f"{name} has no sound that can be read") from None
            for i in itertools.count(1):
                to = folder / (name if i == 1 else f"{Path(name).stem} {i}{Path(name).suffix}")
                if not to.exists():
                    new.replace(to)
                    break
                if to.is_file() and filecmp.cmp(to, new, shallow=False):
                    break
        finally:
            new.unlink(missing_ok=True)
        self._allow_songs()
        return next(s for s in self.list_songs() if self.songs[s["id"]] == to.resolve())

    def take_apart(self, n, pieces):
        """Has the sound in these pieces of 5 s taken apart, the first ones first, for as long as the page goes on asking. {"ready": [pieces], "left", "of": pieces whose voices are looked for, "error"}"""
        c = self.clip(n)
        end = soundclean.last(c)
        if not isinstance(pieces, list) or not all(type(k) is int and 0 <= k <= end for k in pieces):
            raise ValueError("pieces must be a list of numbers of the clip")
        if why := "this clip has no sound" if not c.channels else soundclean.missing():
            raise ValueError(why)
        lacks = {k: soundclean.lacks(c, k) for k in dict.fromkeys(pieces)}
        want, every = list(dict.fromkeys(j for v in lacks.values() for j in v)), {j for k in lacks for j in range(max(0, k - 2), k + 2)}
        with self.lock:
            p, error = self.parting, None
            if p and "error" in p:
                error, self.parting = p["error"], None
            elif p:
                p.update(clip=c, want=want, asked=time.time())
            elif want:
                self.parting = {"clip": c, "want": want, "asked": time.time()}
                threading.Thread(target=self._take_apart, daemon=True).start()
        return {"ready": [k for k, v in lacks.items() if not v], "left": len(want), "of": len(every), **({"error": error} if error else {})}

    def _take_apart(self):
        helper, error = self._help(["voices"], subprocess.PIPE, "instant.web"), None
        while helper:
            with self.lock:
                p = self.parting
                if self.closing or not p["want"] or time.time() - p["asked"] > 20:             # done, or the page has gone
                    self.parting = None
                    break
                clip, k = p["clip"], p["want"][0]
            with contextlib.suppress(OSError):
                helper.stdin.write(json.dumps([str(clip.path), k]) + "\n")
                helper.stdin.flush()
            if not helper.stdout.readline():
                error = self._done(helper) or "it ended"
                break
            with self.lock:
                if p["clip"] is clip and k in p["want"]:
                    p["want"].remove(k)
        else:
            error = "the server ends"
        if error:
            with self.lock:
                self.parting = {"error": error}
        else:
            self._done(helper)

    def parts(self, n, k):
        """Piece k of the clip's sound, taken apart: soundclean.parts as 32 bit numbers"""
        c = self.clip(n)
        if not 0 <= k <= soundclean.last(c) or soundclean.lacks(c, k):
            raise KeyError
        return soundclean.parts(c, k).astype("<f4").tobytes()

    def talk(self, n):
        """A byte for every music.FRAME samples of the clip: whether somebody talks there"""
        c = self.clip(n)
        file = draft.folder(c.path) / f"talk-{hashlib.sha256(Path(music.__file__).read_bytes()).hexdigest()[:8]}"
        if not file.is_file() and (error := self._done(self._help(["talk", str(c.path), str(file)], module="instant.web"))):
            raise ValueError(error)
        return file.read_bytes()

    # --- projects ----------------------------------------------------------------------------------------------------
    def projects(self, n=None):
        """[(file, what is in it), ...], the newest first; n: of that clip"""
        out = []
        for f in (self.out / "projects").glob("*.json"):
            if f.name.endswith(OBJECTS):
                continue
            try:
                out.append((f.stat().st_mtime, f, json.loads(f.read_text())))
            except (OSError, ValueError):
                continue
        return [(f, d) for _, f, d in sorted(out, key=lambda x: -x[0]) if isinstance(d, dict) and (n is None or self._about(f, d) == self.clips[n].resolve())]

    @staticmethod
    def _about(file, data):
        return (file.parent / str(data.get("clip", ""))).resolve()

    @staticmethod
    def _summary(file, data):
        shots = data.get("shots")
        return {"name": file.stem, "shots": len(shots) if isinstance(shots, list) else 0}

    def project(self, n, name):
        d = next(d for f, d in self.projects(n) if f.stem == name)
        for m in d.get("music") if isinstance(d.get("music"), list) else ():
            if isinstance(m, dict) and isinstance(m.get("file"), str):
                m["file"] = self._song_name(self._song_path(m["file"]))              # as the list of songs has it
        return d

    def _things_file(self, n, name):
        """The file of what was found in the clip: beside this project, else beside the newest other one of the clip, else None"""
        self.title(name)
        for f in sorted((self.out / "projects").glob("*" + OBJECTS), key=lambda f: (f.name != name + OBJECTS, -f.stat().st_mtime)):
            d = json.loads(f.read_text())
            if isinstance(d, dict) and Path(str(d.get("clip"))).name == self.clips[n].name:
                if d.get("version") != objects.VERSION or not isinstance(d.get("objects"), list):
                    raise ValueError(f"{f.name} is from another version of instant")
                return f, d
        return None, {"objects": []}

    def objects(self, n, name):
        """What was found in the clip, as docs/tracking.md has it. suggested: found, and neither renamed nor used since"""
        f, d = self._things_file(n, name)
        if not f:
            return d
        about = self._about_things(n)
        new = lambda o: o.get("by") == "found" and not about.get(o["id"], {}).get("used")
        return {"file": f.name, "looked": d.get("looked"), "objects": [{**o, "suggested": True} if new(o) else o for o in d["objects"]]}

    def _about_things(self, n, **more):
        """What the format has no place for, by id: the stretch in which a thing was looked for, and whether it was used. Only a cache"""
        file = draft.folder(self.clip(n).path) / "things.json"
        about = {}
        with contextlib.suppress(OSError, ValueError):
            about = json.loads(file.read_text())
        if more:
            for i, d in more.items():
                about[i] = {**about.get(i, {}), **d}
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(about))
        return about

    def _things(self, n, name, steady=None):
        """(the Objects, the options they were found with), as the stabilisation `steady` shows them"""
        _, d = self._things_file(n, name)
        things, was = [objects.Object.of(o) for o in d["objects"]], _steady(d.get("looked"))
        if things and steady and steady != was:
            a, b = (np.frombuffer(self.turns(n, k), "<f4").reshape(-1, 3, 3) for k in (was, steady))
            things = finding.turned(things, a, b, float(Fraction(self.clip(n).rate)))
        return things, d.get("looked")

    def _keep_things(self, n, name, things, looked):
        file = self.out / "projects" / (name + OBJECTS)
        if file.exists() and self._things_file(n, name)[0] != file:
            raise ValueError(f"{name} is the name of another clip's project: save this one under a name of its own first")
        file.parent.mkdir(parents=True, exist_ok=True)
        objects.save(file, things, self.clips[n].name, looked)

    def change_things(self, n, name, o):
        """{"rename": id, "name"}, {"remove": [id, ...]} or {"add": what was removed}"""
        with self.keeping:
            things, looked = self._things(n, name)
            if "rename" in o:
                new = str(o.get("name")).strip()[:80]
                thing = next(t for t in things if t.id == o["rename"])
                if new and new != thing.name:
                    thing.name = new
                    self._about_things(n, **{thing.id: {"used": True}})
            if isinstance(o.get("remove"), list):
                things = [t for t in things if t.id not in o["remove"]]
            if isinstance(o.get("add"), list):
                things += [t for d in o["add"] if (t := objects.Object.of(d)).id not in {t.id for t in things}]
            self._keep_things(n, name, things, looked)
        return self.objects(n, name)

    def find(self, n, name, o):
        """One press of a button of the Objects tab; the answer comes when it is done, and the file is written then. {"objects": ids, "keys": keyframes}"""
        c = self.clip(n)
        rate = float(Fraction(c.rate)) if not c.photo else 1.
        last = 0. if c.photo else (c.frames - 1) / rate
        do, steady = _choice(o, "do", ("suggest", "shot", "mark", "follow", "track"), None), _choice(o, "steady", STEADY, "flowstate")
        front, at = _choice(o, "accessory", ("auto", "none", *accessory.TYPES), "auto"), _second(o, "at", last)
        start, end = (_second(o, k, last) if do in ("shot", "follow", "track") else 0. for k in ("start", "end"))
        if c.photo and do in ("shot", "follow", "track"):
            raise ValueError("a photo has one moment only")
        keep = o.get("keep") and view.check(view.View(**o["keep"]))
        task = {"clip": str(c.path), "steady": steady, "accessory": front, "at": at, "start": start, "end": end, "id": o.get("id"), "clicks": _places(o.get("clicks") or []), "box": _places(o.get("box")),
                "keep": dataclasses.asdict(keep) if keep else None}
        if self.found or not self.finding.acquire(timeout=30):
            raise ValueError("something is being looked for already: wait for it, or stop it")
        try:
            with self.filling:
                self._stop_filling()
            self.found = {"clip": n, "do": do, "id": o.get("id"), "done": 0, "of": 0}
            known = lambda: self._things(n, name, steady)[0]
            if do in ("suggest", "shot", "mark"):
                new = self._ask({**task, "do": do, "objects": [t.told() for t in known()]})
                ids = self._merge(n, name, steady, new, o.get("id"))
                if do == "shot":
                    self._about_things(n, **{i: {"range": [start, end]} for i in ids})
                return {"objects": ids}
            thing = next((t for t in known() if t.id == o.get("id")), None)
            if not thing:
                raise ValueError("that object is no longer there")
            had = self._about_things(n).get(thing.id, {}).get("range")
            if not (had[0] <= start + .05 and had[1] >= end - .05 if had else len(thing.sights) > 1):          # its path through this shot is not known yet
                since = at if thing.at(at) else min((t for t, _ in thing.sights), key=lambda t: abs(t - at))
                a, b = min(start, since, *had[:1] if had else ()), max(end, since, *had[1:] if had else ())
                i, = self._merge(n, name, steady, self._ask({**task, "do": "follow", "at": since, "start": a, "end": b, "objects": [thing.told()]}), thing.id)
                self._about_things(n, **{i: {"range": [a, b]}})
                thing = next(t for t in known() if t.id == i)
            if do == "follow" or keep:
                if not (stretch := next((s for s in thing.seen if s[0] - .5 / rate <= at <= s[1] + .5 / rate), None)):
                    raise ValueError(f"{thing.name} is out of sight at {at:.2f} s: press go, or move the playhead to where it is seen")
                task["at"] = at = min(max(at, stretch[0]), stretch[1])
                if do == "follow":
                    task["start"], task["end"] = at, max(at, min(end, stretch[1]))
            keys = self._ask({**task, "do": "keys", "objects": [thing.told()]})["keys"]
            self._about_things(n, **{thing.id: {"used": True}})
            return {"objects": [thing.id], "keys": keys, "start": task["start"], "end": task["end"], "seen": thing.seen}
        finally:
            self.found = None
            self.finding.release()

    def _merge(self, n, name, steady, new, was=None):
        """Puts what was found into the file; meanwhile somebody may have renamed or removed things there"""
        with self.keeping:
            things = self._things(n, name, steady)[0]
            there = {t.id for t in things}
            things, ids = objects.put(things, [t for t in map(objects.Object.of, new["objects"]) if t.id in there or t.id != was])
            self._keep_things(n, name, things, new["looked"])
        return [ids.get(d["id"], d["id"]) for d in new["objects"]]

    def _ask(self, task):
        """The answer of finding.py, which stays for the next question; InterruptedError if it was stopped"""
        for again in (True, False):
            if not self.finder or self.finder.poll() is not None:
                self.finder = self._help([], subprocess.PIPE, "instant.finding")
            if not (p := self.finder):
                raise ValueError("the server ends")
            with contextlib.suppress(OSError):
                p.stdin.write(json.dumps(task) + "\n")
                p.stdin.flush()
                for line in p.stdout:
                    d = json.loads(line)
                    if "done" in d:
                        if self.found:
                            self.found.update(d)
                    elif "error" in d:
                        raise ValueError(d["error"])
                    elif "stopped" in d:
                        raise Stopped
                    else:
                        return d
            self._done(p)
            self.finder = None
            if p.returncode:                               # else it had just gone because nobody asked
                break
        raise RuntimeError("the search ended unexpectedly; the computer may be short of memory")

    def stop_finding(self):
        if self.found and (p := self.finder):
            with contextlib.suppress(OSError, ValueError):
                p.stdin.write('{"do":"stop"}\n')
                p.stdin.flush()

    def between(self, n, name, o):
        """Outlines for every frame between two looks, made quietly while nobody waits for anything else. {"at", "start", "end", "run", "since"} begins it or asks
        for more: {"state", "run", "done", "of", "gaps": those of this run after the first `since`, "next"}. {"stop": true} ends it"""
        with self.filling:
            if o.get("stop") is True:
                self._stop_filling()
                return {"state": "stopped"}
            c = self.clip(n)
            if c.photo or not draft.small(c):
                return {"state": "none"}
            last = (c.frames - 1) / float(Fraction(c.rate))
            at, start, end, (_, d) = _second(o, "at", last), _second(o, "start", last), _second(o, "end", last), self._things_file(n, name)
            looked = d.get("looked") or {}
            task = {"clip": str(c.path), "steady": _steady(looked), "accessory": looked.get("accessory") or "auto", "start": start, "end": end,
                    "objects": [objects.Object.of(t).told() for t in d["objects"] if len(t["sights"]) > 1]}
            sig = hashlib.sha256(json.dumps([task, [t["sights"] for t in task["objects"]]]).encode()).hexdigest()[:16]
            if self.found or any(j["state"] in ("waiting", "running") for j in list(self.jobs.values())):
                self._stop_filling()
                return {"state": "waiting"}
            f = self.fill
            if not f or f["sig"] != sig or f["state"] == "stopped":
                self._stop_filling()
                f = self.fill = {"sig": sig, "run": f"{sig}-{next(self.ids)}", "process": None, "of": 0, "ready": [], "state": "running", "asked": time.time()}
                if task["objects"]:
                    f["process"] = p = self._help([], subprocess.PIPE, "instant.between")
                    if p:
                        p.stdin.write(json.dumps({**task, "at": at}) + "\n")
                        p.stdin.flush()
                        threading.Thread(target=self._fill, args=(f, p), daemon=True).start()
                else:
                    f["state"] = "done"
            f["asked"] = time.time()
            since = _number(o, "since", 0, 1 << 30, 0) if o.get("run") == f["run"] else 0
            state, ready = f["state"], f["ready"][since:since + 60]            # what was made before the end is in the answer that tells of it
            return {"state": "running" if state == "done" and since + 60 < len(f["ready"]) else state, "run": f["run"], "done": len(f["ready"]), "of": f["of"], "next": since + len(ready),
                    "gaps": [{"id": i, **json.loads(Path(file).read_text())} for i, file in ready], **({"error": f["error"]} if "error" in f else {})}

    def _fill(self, f, p):
        for line in p.stdout:
            d = json.loads(line)
            if "of" in d:
                f["of"] = d["of"]
            else:
                f["ready"].append((d["id"], d["file"]))
            if time.time() - f["asked"] > 20 and f["state"] == "running":            # the page has gone
                f["state"] = "stopped"
                system.stop(p)
        error = self._done(p)
        if f["state"] == "running":
            f.update(state="failed", error=error) if error else f.update(state="done")

    def _stop_filling(self):
        if self.fill and self.fill["state"] == "running":
            self.fill["state"] = "stopped"
            if self.fill["process"]:
                system.stop(self.fill["process"])

    def thing_picture(self, n, name, i):
        """A small picture of an object, from the camera's file"""
        c, (_, d) = self.clip(n), self._things_file(n, name)
        thing = next(o for o in d["objects"] if o["id"] == i)
        key = hashlib.sha256(json.dumps([thing["sights"], d.get("looked")]).encode()).hexdigest()[:16]
        file = draft.folder(c.path) / f"thing-{key}.jpg"
        if not file.is_file():
            if self.found or not self.finding.acquire(timeout=20):
                raise InterruptedError
            try:
                file.parent.mkdir(parents=True, exist_ok=True)
                self._ask({"do": "picture", "clip": str(c.path), "steady": _steady(d.get("looked")), "accessory": (d.get("looked") or {}).get("accessory") or "auto", "objects": [thing], "id": i, "file": str(file)})
            finally:
                self.finding.release()
        return file

    def save(self, n, name, data):
        """Writes the project file; a name that belongs to another clip is refused"""
        self.title(name)
        if not isinstance(data, dict):
            raise ValueError("a project must be an object")
        self.check(n, data)
        file = self.out / "projects" / f"{name}.json"
        if file.exists() and not any(f == file for f, _ in self.projects(n)):
            raise ValueError(f"{name} is the project of another clip: choose another name")
        file.parent.mkdir(parents=True, exist_ok=True)
        data = {"instant": 1, **data, "clip": str(self.clips[n])}
        project.save(data, file)
        return {"name": name, "file": str(file)}

    # --- preview ----------------------------------------------------------------------------------------------------
    def check(self, n, data, **how):
        """The project of a clip, checked by project.py: ValueError with a line for each mistake"""
        given = data["music"] if isinstance(data.get("music"), list) else ()
        if given:
            self._allow_songs()
        for i, m in enumerate(given):
            if isinstance(m, dict) and isinstance(m.get("file"), str) and self._song_path(m["file"]) not in self.songs:
                raise ValueError(f"music[{i}].file: this song was not chosen here: add it under Sound")
        return project.check({"instant": 1, **data, "clip": str(self.clip(n).path)}, self.out / "projects", **how)

    def picture(self, n, frame, width, options, flat=None):
        """Path of the stitched sphere as PNG or BMP, with these options of a project. A newer request ends the one before. flat: {"size", "view", "key"}:
        that view of the sphere instead, coloured as a render of it is, for looks that depend on what is in the picture"""
        c = self.clip(n)
        if not 0 <= frame < c.frames:
            raise ValueError(f"the clip has {c.frames} frames")
        if not isinstance(options, dict):
            raise ValueError("options must be an object")
        options = {k: v for k, v in options.items() if k not in FILM}
        self.check(n, {"options": options, "shots": [{}]} if flat is None else {"options": options, "size": flat["size"], "shots": [{"view": flat["view"], "keys": [{"time": 0, **flat["key"]} if not c.photo else flat["key"]]}]})
        rest = {k: v for k, v in options.items() if k not in COLOURS}
        plain = len(rest) == len(options) and flat is None
        if color.passes(c.space[1]) if not c.photo else plain and options.get("denoise") is False:      # the conversion of such a clip comes after the colours
            return self._stitched(n, frame, width, options)
        file = self._place(n, frame, width, options, flat)
        if plain and not c.photo:
            return self._stitched(n, frame, width, options)
        if file.exists():
            os.utime(file)
            return file
        base = self._stitched(n, frame, width, {**rest, "denoise": False} if c.photo else rest)
        file.parent.mkdir(exist_ok=True)
        return self._show(file, ["colour", str(base), str(c.path), str(file), "--size", flat["size"] if flat else f"{width}x{width // 2}", *_words(options), *(["--view", flat["view"], *(f"--{k}={v}" for k, v in flat["key"].items())] if flat else [])])

    def _place(self, n, frame, width, options, flat=None):
        return Path(self.cache.name) / hashlib.sha256(repr((n, width, sorted(options.items()), flat)).encode()).hexdigest()[:16] / f"{frame}.bmp"

    def _stitched(self, n, frame, width, options):
        file = self._place(n, frame, width, options)
        if file.exists():
            os.utime(file)
            return file
        return self._show(file, ["still", str(self.clip(n).path), str(file.parent), "--size", f"{width}x{width // 2}", "--start", str(frame), *_words(options)])

    def _wait(self):
        """Has a process ready for the next picture: to load the program takes as long as to make one"""
        with self.lock:
            if not self.closing and not self.spare:
                self.spare = _spawn(["wait"], "instant.web", subprocess.PIPE, **{keeper.SOCKET: self.keeper.path})

    def _show(self, file, args):
        self._wait()
        with self.lock:
            if self.showing:
                system.stop(self.showing)
            p, self.spare = self.spare, None
            if not p:                                      # the page is closing, or another request was quicker
                p = _spawn(["wait"], "instant.web", subprocess.PIPE, **{keeper.SOCKET: self.keeper.path})
            self.showing = p
            with contextlib.suppress(BrokenPipeError):
                p.stdin.write(json.dumps(args) + "\n")
                p.stdin.close()
        errors = p.stderr.read()
        code = p.wait()
        with self.lock:
            if self.showing is p:
                self.showing = None
        self._wait()
        if code:
            file.unlink(missing_ok=True)
            if system.stopped(p):
                raise InterruptedError
            raise RuntimeError(errors.strip()[-400:] or "ffmpeg failed")
        room = KEPT
        for p in sorted(Path(self.cache.name).glob("*/*.*"), key=lambda p: -p.stat().st_mtime):
            room -= p.stat().st_size
            if room < 0 and p != file:
                p.unlink(missing_ok=True)
        return file

    # --- exports ----------------------------------------------------------------------------------------------------
    def add(self, o):
        """Queue a render. make: film (all shots in one), shots (a file for each), picture (one frame as it will look), frames (PNG). shots: their
        names, all without it. copy: keep the clip's own sound, which only a shot without cuts, speeds and fades can"""
        n = _number(o, "clip", 0, len(self.clips) - 1)
        c, data, make, names = self.clip(n), o.get("project"), _choice(o, "make", ("film", "shots", "picture", "frames"), "shots"), o.get("shots")
        if not isinstance(data, dict) or names is not None and not isinstance(names, list):
            raise ValueError("a render needs a project, and shots is a list of names")
        title = self.title(o.get("name") or c.path.stem)
        size = render_size(o["size"]) if o.get("size") else None              # for the chosen shots, in place of the project's
        plan = self.check(n, data, only=names, size=size)
        data = {"instant": 1, **data, "clip": str(c.path)}
        if plan.music:                                     # the file for the render lies elsewhere
            data["music"] = [{**m, "file": str(p.path.resolve())} for m, p in zip(data["music"], plan.music)]
        plain = make in ("picture", "frames") or o.get("copy") is True and not c.photo
        if make not in ("picture", "frames") and plain and (plan.music or any(s.options.sound_level != 100 or soundclean.levels(s.options) for s in plan.shots)):
            raise ValueError("copied sound cannot be mixed, cleaned or made quieter: choose another sound under Codec, bit depth, sound")
        jobs = [{"shot": s} for s in plan.shots] if plain or make == "shots" else [{}]
        if make == "picture":
            jobs = jobs[:1]
        with self.wake:
            if self.dating == c.path.resolve():
                raise ValueError("the recording date of this file is being written: try again in a moment")
            out = []
            for j in jobs:
                s, first = j.get("shot"), 0
                if s:
                    count, first = sum(t.many for p in s.pieces for t in p), s.pieces[0][0].first
                else:
                    count = sum(t.many for s in plan.shots for p in s.pieces for t in p)
                if make == "picture" and not c.photo:
                    first, count = _number(o, "frame", 0, c.frames - 1), 1
                elif plain and (len(s.pieces) > 1 or len(s.pieces[0]) > 1 or s.pieces[0][0].speed != 1 or any(s.fade)):
                    raise ValueError(f"{s.name} has cuts, speeds or fades: PNG frames and copied sound are for shots without")
                job = {"id": next(self.ids), "make": make, "source": c.path.resolve(), "sphere": not c.photo and all(not x.look for x in ([s] if s else plan.shots)), "folder": self.out / title, "state": "waiting", "done": 0, "count": count, "error": "", "notes": [], "files": [], "process": None,
                       "name": f"{title}: {s.name if s else ', '.join(s.name for s in plan.shots)}" + (f", frame {first}" if make == "picture" and not c.photo else "")}
                if c.photo or not plain:
                    job["plan"], job["words"] = data, ["film" if make == "film" and not c.photo else "shots", *([s.name] if s else names or []), *(["--size=%dx%d" % size] if size else [])]
                else:
                    raw = next(x for i, x in enumerate(data["shots"]) if x.get("name", f"shot{i + 1}") == s.name)
                    options = {**data.get("options", {}), **raw.get("options", {})}
                    options = {k: v for k, v in options.items() if make == "shots" and k != "sound" or k not in FILM}
                    flat = ["--view", raw.get("view") or "perspective", "--keys", json.dumps([{k: v for k, v in x.items() if k != "speed"} for x in raw.get("keys", [])] or [{"time": 0}])] if s.look else []
                    job["program"] = _program(options)
                    job["words"] = ["video" if make == "shots" else "frames", str(c.path), s.name + (f"_{first}" if make == "picture" else "") + (".mp4" if make == "shots" else ""),
                                    "--size", "%dx%d" % s.size, "--start", str(first), "--count", str(count), *_words(options), *flat, *(["--sound", "copy", "--progress"] if make == "shots" else [])]
                self.jobs[job["id"]] = job
                out.append(job)
            self.wake.notify()
        with self.filling:
            self._stop_filling()
        return [self.show(j) for j in out]

    def add_all(self, clips, join=True, earlier=None):
        """Queue every saved project of these clips, one after another. join: the shots of a project as one film. Nothing is replaced, but a project
        that was rendered before is asked about: gives {"ask": [names]} and does nothing, unless earlier says "again" (beside the old ones) or "leave" """
        if not isinstance(clips, list) or not clips or earlier not in (None, "again", "leave"):
            raise ValueError("clips must be a list of numbers, and earlier again or leave")
        rows, old = [], []
        for n in dict.fromkeys(_number({"clip": n}, "clip", 0, len(self.clips) - 1) for n in clips):
            row = {"clip": self.clips[n].name, "id": n}
            found = self.projects(n)
            if not found:
                rows.append({**row, "skipped": "no project"})
            for f, d in found:
                rows.append({**row, "project": f.stem, "data": d})
                try:
                    shots = self.check(n, d).shots
                except (ValueError, NotImplementedError, OSError, subprocess.SubprocessError) as e:
                    rows[-1]["failed"] = str(e)
                    continue
                photo, one = self.clip(n).photo, join and len(shots) > 1 and len({s.size for s in shots}) == 1
                rows[-1]["make"] = "film" if one and not photo else "shots"
                if join and len({s.size for s in shots}) > 1 and not photo:
                    rows[-1]["note"] = "a file for each shot: their sizes differ, so they cannot be one film"
                if any((self.out / f.stem / (x + (".jpg" if photo else ".mp4"))).exists() for x in (["film"] if rows[-1]["make"] == "film" else [s.name for s in shots])):
                    old.append(rows[-1])
        if old and earlier is None:
            return {"ask": [r["project"] for r in old]}
        for r in rows:
            data = r.pop("data", None)
            if earlier == "leave" and any(r is x for x in old):
                r["skipped"] = "rendered before"
            elif "make" in r:
                try:
                    r["jobs"] = [j["id"] for j in self.add({"clip": r["id"], "project": {k: v for k, v in data.items() if k not in ("instant", "clip")}, "name": r["project"], "make": r["make"]})]
                except (ValueError, NotImplementedError, OSError, subprocess.SubprocessError) as e:
                    r["failed"] = str(e)
        self.batch = rows
        return self.rows()

    def rows(self):
        """The last batch with where its renders are"""
        return [{**{k: v for k, v in r.items() if k not in ("jobs", "make")}, "jobs": [self.show(self.jobs[i]) for i in r.get("jobs", [])]} for r in self.batch]

    @staticmethod
    def title(name):
        if not isinstance(name, str) or not name.strip() or name.startswith(".") or name.endswith(".objects") or len(name) > 120 or set(name) & set('/\\\0\n'):
            raise ValueError("a project's name must be able to name a file")
        return name

    def show(self, j):
        done = j["done"]
        if j["state"] == "running" and j["words"][0] == "frames" and "temporary" in j:
            done = sum(1 for _ in j["temporary"].glob("*/*.png"))
        return {**{k: j[k] for k in ("id", "make", "name", "state", "count", "error", "notes")}, "done": done, "seconds": round(j.get("end", time.time()) - j["begun"]) if "begun" in j else 0,
                "files": [f.name for f in j["files"]], "sphere": j["sphere"], "folder": str(j["folder"])}

    def _begin(self, j):
        """Everything is made in a folder of its own and moved when it is finished"""
        self.out.mkdir(parents=True, exist_ok=True)
        j["temporary"], j["begun"] = Path(tempfile.mkdtemp(prefix=".instant-", dir=self.out)), time.time()
        if "plan" in j:
            file = j["temporary"] / "plan.json"
            file.write_text(json.dumps(j["plan"]))
            return _spawn(["render", str(file), *j["words"]], "instant.web")
        kind, clip, out, *more = j["words"]
        return _spawn([kind, clip, str(j["temporary"] / out), *more], j["program"])

    def _keep(self, j):
        """Moves what was made to a name that is free"""
        d = j["temporary"]
        (d / "plan.json").unlink(missing_ok=True)
        if j["make"] == "picture":
            for f in d.glob("*/*.png"):
                f.replace(d / f"{f.parent.name}.png")
        j["folder"].mkdir(parents=True, exist_ok=True)
        for f in sorted(p for p in d.iterdir() if p.is_file() or any(p.iterdir())):
            to, i = j["folder"] / f.name, 1
            while to.exists():
                i += 1
                to = j["folder"] / (f"{f.stem}_{i}{f.suffix}" if f.is_file() else f"{f.name}_{i}")
            f.replace(to)
            j["files"].append(to)

    def cancel(self, n):
        with self.wake:
            j = self.jobs[n]
            if j["state"] == "waiting":
                j["state"] = "cancelled"
            elif j["state"] == "running":
                j["state"] = "cancelled"
                if j["process"]:
                    system.stop(j["process"])

    def _work(self):
        while True:
            with self.wake:
                while not (j := next((j for j in self.jobs.values() if j["state"] == "waiting"), None)):
                    self.wake.wait()
                j["state"] = "running"
                try:
                    p = j["process"] = self._begin(j)
                except OSError as e:
                    j.update(state="failed", error=str(e))
                    continue
            tail = collections.deque(maxlen=12)
            for line in p.stderr:
                line = line.strip()
                if m := re.fullmatch(r"frame (\d+)", line):
                    j["done"] = int(m[1])
                elif line:
                    tail.append(line)
            code = p.wait()
            with self.wake:
                j["process"], j["end"] = None, time.time()
                if j["state"] == "running":
                    if code == 0:
                        try:
                            self._keep(j)
                            j.update(state="done", done=j["count"], notes=[x.removeprefix("instant: ") for x in tail if x.startswith("instant: ")])
                        except OSError as e:
                            j.update(state="failed", error=str(e))
                    else:
                        j.update(state="failed", error="\n".join(tail)[-600:] or f"stopped with status {code}")
                shutil.rmtree(j["temporary"], ignore_errors=True)

    def close(self):
        self.writing.acquire()                             # a camera file is never left half written
        with self.lock:
            self.closing = True
            helpers = list(self.helpers)
        for p in helpers:
            system.stop(p)
        with self.wake:
            for j in self.jobs.values():
                if j["process"]:
                    j["state"] = "cancelled"
                    system.stop(j["process"])
                    shutil.rmtree(j["temporary"], ignore_errors=True)
        with self.lock:
            for p in self.showing, self.spare:
                if p:
                    system.stop(p)
        self.keeper.close()
        self.cache.cleanup()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    app: App

    def log_message(self, *a):
        pass

    def reply(self, body, kind="application/json", code=200, policy="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", policy)      # nothing from the internet
        self.end_headers()
        self.wfile.write(body)

    def file(self, path, kind):
        """The export, with byte ranges so that a browser can seek in it"""
        size = path.stat().st_size
        a, b, code = 0, size - 1, 200
        if m := re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")):
            a, b, code = int(m[1]), min(int(m[2] or size - 1), size - 1), 206
            if a > b:
                return self.reply({"error": "no such range"}, code=416)
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left and (data := f.read(min(1 << 20, left))):
                self.wfile.write(data)
                left -= len(data)

    def handle_one(self, act):
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL:
            self.close_connection = True
            return self.reply({"error": "wrong host"}, code=403)
        try:
            act()
        except ConnectionError:
            self.close_connection = True
        except Exception as e:
            with contextlib.suppress(ConnectionError):          # the page may have left meanwhile
                self.fault(e)

    def fault(self, e):
        try:
            raise e
        except InterruptedError:
            self.reply({"error": "replaced by a newer request"}, code=409)
        except (KeyError, IndexError, StopIteration, FileNotFoundError):
            self.reply({"error": "not found"}, code=404)
        except (ValueError, NotImplementedError) as e:
            self.reply({"error": str(e)}, code=400)
        except Exception as e:                             # the page shows it; the server goes on
            self.reply({"error": f"{type(e).__name__}: {e}"}, code=500)

    def do_GET(self):
        self.handle_one(self.get)

    def do_POST(self):
        self.handle_one(self.post)

    def get(self):
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        parts = url.path.strip("/").split("/")
        app = self.app
        if url.path in FILES:
            name, kind = FILES[url.path]
            return self.reply((PAGE / name).read_bytes(), f"{kind}; charset=utf-8")
        if parts == ["api", "clips"]:
            return self.reply(app.listing())
        if parts[:2] == ["api", "clip"] and len(parts) == 3:
            return self.reply(app.about(self.index(parts[2])))
        if len(parts) == 3 and parts[0] == "api" and parts[1] in ("strip", "planet"):
            if not (made := app.cards.get(self.index(parts[2]), {}).get(parts[1])):
                raise KeyError(parts[1])
            return self.file(Path(made), "image/jpeg")
        if len(parts) == 3 and parts[:2] == ["api", "around"]:
            return self.file(draft.around(app.clip(self.index(parts[2]))), "image/jpeg")
        if len(parts) == 3 and parts[:2] == ["api", "small"]:
            c = app.clip(self.index(parts[2]))
            return self.file(draft.small(c) or Path("/nowhere"), "image/jpeg" if c.photo else "video/mp4")
        if len(parts) == 3 and parts[:2] == ["api", "copy"]:
            return self.reply(app.copy(self.index(parts[2])))
        if len(parts) == 3 and parts[:2] == ["api", "fog"]:
            return self.reply(app.fog(self.index(parts[2]), int(q.get("n", 0))))
        if len(parts) == 3 and parts[:2] == ["api", "table"]:
            c = app.clip(self.index(parts[2]))
            return self.reply(draft.table(c, q.get("accessory", "auto")).astype("<f4").tobytes(), "application/octet-stream")
        if len(parts) == 3 and parts[:2] == ["api", "turns"]:
            return self.reply(app.turns(self.index(parts[2]), _choice(q, "steady", tuple(STEADY), "flowstate")), "application/octet-stream")
        if len(parts) == 4 and parts[:2] == ["api", "project"]:
            return self.reply(app.project(self.index(parts[2]), urllib.parse.unquote(parts[3])))
        if len(parts) == 4 and parts[:2] == ["api", "objects"]:
            return self.reply(app.objects(self.index(parts[2]), urllib.parse.unquote(parts[3])))
        if len(parts) == 5 and parts[:2] == ["api", "thing"]:
            return self.reply(app.thing_picture(self.index(parts[2]), urllib.parse.unquote(parts[3]), urllib.parse.unquote(parts[4])).read_bytes(), "image/jpeg")
        if parts == ["api", "songs"]:
            return self.reply(app.list_songs())
        if len(parts) == 3 and parts[:2] in (["api", "song"], ["api", "samples"]):
            n = self.index(parts[2], app.songs)
            return self.reply(app.song(n)) if parts[1] == "song" else self.file(app.samples(n), "audio/wav")
        if len(parts) == 4 and parts[:2] == ["api", "parts"]:
            return self.reply(app.parts(self.index(parts[2]), int(parts[3])), "application/octet-stream")
        if len(parts) == 3 and parts[:2] == ["api", "talk"]:
            return self.reply(app.talk(self.index(parts[2])), "application/octet-stream")
        if parts == ["api", "clean"]:
            return self.reply({"missing": soundclean.missing()})
        if parts == ["api", "find"]:
            return self.reply({"finding": app.found, "missing": finder.missing()})
        if len(parts) == 3 and parts[:2] == ["api", "frame"]:
            f = app.picture(self.index(parts[2]), int(q.get("n", 0)), _choice({"width": int(q.get("width", 1920))}, "width", SIZES, 1920), json.loads(q.get("options", "{}")), _flat(json.loads(q.get("flat", "null"))))
            return self.reply(f.read_bytes(), f"image/{f.suffix[1:]}")
        if len(parts) == 3 and parts[:2] == ["api", "blur"]:
            return self.reply(adjust.blur(min(int(parts[2]), 200), 8))
        if parts == ["api", "look"]:
            values = json.loads(q.get("values", "{}"))
            return self.reply(adjust.table(adjust.check(values if isinstance(values, dict) else {"?": 0})).tobytes(), "application/octet-stream")
        if parts == ["api", "batch"]:
            return self.reply(app.rows())
        if parts == ["api", "jobs"]:
            return self.reply([app.show(j) for j in list(app.jobs.values())])
        if len(parts) == 3 and parts[:2] == ["api", "sheet"]:
            return self.file(app.sheet(self.index(parts[2])), "image/jpeg")
        if len(parts) == 3 and parts[:2] == ["api", "date"]:
            return self.reply(app.date(self.index(parts[2]), {**({"set": q["set"]} if "set" in q else {}), "undo": q.get("undo") == "1", "small": q.get("small") == "1"}))
        if len(parts) in (3, 4) and parts[0] == "sphere" and app.jobs[int(parts[1])]["sphere"]:        # instant player's page, and the video beside it
            f = app.jobs[int(parts[1])]["files"][int(parts[2])]
            if len(parts) == 4:
                return self.file(f, "video/mp4") if urllib.parse.unquote(parts[3]) == f.name else self.reply({"error": "not found"}, code=404)
            if f.suffix == ".mp4" and url.path.endswith("/"):
                return self.reply(player.page(f.name).encode(), "text/html; charset=utf-8", policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src 'self' blob:; img-src data:")
        if len(parts) == 4 and parts[:2] == ["api", "file"]:
            f = app.jobs[int(parts[2])]["files"][int(parts[3])]
            return self.file(f, {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png"}[f.suffix])
        raise KeyError

    def index(self, text, known=None):
        n = int(text)
        if not 0 <= n < len(self.app.clips if known is None else known):
            raise KeyError
        return n

    def post(self):
        n = int(self.headers.get("Content-Length") or 0)
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/api/song" and self.headers.get("X-Insv") == "1" and 0 < n <= LONGEST:
            self.close_connection = True                   # something may be left unread
            return self.reply(self.app.add_song(dict(urllib.parse.parse_qsl(url.query)).get("name", ""), self.rfile, n))
        if self.headers.get("X-Insv") != "1" or n > 4 << 20:
            self.close_connection = True
            return self.reply({"error": "refused"}, code=403)
        o = json.loads(self.rfile.read(n) or "{}")
        if not isinstance(o, dict):
            raise ValueError("expected an object")
        if self.path == "/api/jobs":
            return self.reply(self.app.add(o))
        if self.path == "/api/batch":
            return self.reply(self.app.add_all(o.get("clips"), o.get("join") is not False, o.get("earlier")))
        if self.path == "/api/batch/cancel":
            for i in [i for r in self.app.batch for i in r.get("jobs", [])][::-1]:             # the waiting ones first, or the next would begin
                self.app.cancel(i)
            return self.reply({})
        if self.path == "/api/want":
            self.app.want(o.get("clips"))
            return self.reply({})
        if m := re.fullmatch(r"/api/favourite/(\d+)", self.path):
            self.app.favourite(self.index(m[1]), o.get("on") is True)
            return self.reply({})
        if m := re.fullmatch(r"/api/project/(\d+)", self.path):
            return self.reply(self.app.save(self.index(m[1]), o.get("name"), o.get("project")))
        if self.path == "/api/find/stop":
            self.app.stop_finding()
            return self.reply({})
        if m := re.fullmatch(r"/api/(find|objects)/(\d+)/([^/]+)", self.path):
            n, name = self.index(m[2]), urllib.parse.unquote(m[3])
            try:
                return self.reply(self.app.find(n, name, o) if m[1] == "find" else self.app.change_things(n, name, o))
            except Stopped:
                return self.reply({"stopped": True})
        if m := re.fullmatch(r"/api/between/(\d+)/([^/]+)", self.path):
            return self.reply(self.app.between(self.index(m[1]), urllib.parse.unquote(m[2]), o))
        if m := re.fullmatch(r"/api/date/(\d+)", self.path):
            return self.reply(self.app.redate(self.index(m[1]), o))
        if self.path == "/api/suggest/stop":
            if p := self.app.proposer:
                system.stop(p)
            return self.reply({})
        if m := re.fullmatch(r"/api/suggest/(\d+)", self.path):
            try:
                return self.reply(self.app.propose(self.index(m[1])))
            except Stopped:
                return self.reply({"stopped": True})
        if m := re.fullmatch(r"/api/parts/(\d+)", self.path):
            return self.reply(self.app.take_apart(self.index(m[1]), o.get("pieces")))
        if m := re.fullmatch(r"/api/copy/(\d+)", self.path):
            return self.reply(self.app.copy(self.index(m[1]), True))
        if m := re.fullmatch(r"/api/jobs/(\d+)/cancel", self.path):
            self.app.cancel(int(m[1]))
            return self.reply({})
        raise KeyError


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, who):
        if not isinstance(sys.exc_info()[1], ConnectionError):             # the page has left
            super().handle_error(request, who)


def server(target, out, port=8360):
    app = App(target, out)
    s = Server(("127.0.0.1", port), type("Handler", (Handler,), {"app": app}))
    return s, app


def serve(target, out, port=8360, show=False):
    s, app = server(target, out, port)
    app.prepare()
    print(f"http://127.0.0.1:{s.server_address[1]}/  ({len(app.clips)} clips, exports go to {app.out}; Ctrl-C ends it)", flush=True)
    if show:
        import webbrowser
        threading.Timer(.3, webbrowser.open, [f"http://127.0.0.1:{s.server_address[1]}/"]).start()
    signal.signal(signal.SIGTERM, signal.default_int_handler)          # `kill` ends exports too, like Ctrl-C
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        s.server_close()
        app.close()


def draw(words):
    """`render PLAN film|shots NAME...` in a process of its own: next to the plan, with a line for every frame"""
    file, make, *names = Path(words[1]), *words[2:]
    size = render_size(names.pop().removeprefix("--size=")) if names and names[-1].startswith("--size=") else None
    plan = project.check(project.load(file), file.parent, size, only=names or None)
    project.render(plan, file.parent, file.parent / f"{_title(plan)}.mp4" if make == "film" else None, lambda n, total: print("frame", n, file=sys.stderr, flush=True), lambda text: print("instant:", text, file=sys.stderr))


def colour(words):
    """`colour STITCHED CLIP OUT OPTIONS...`: the last steps of `instant frames` on a picture that has had all before them"""
    from . import cli
    base, clip, out, *options = words[1:]
    a = cli.parser().parse_args(["frames", clip, out, *options])
    c = cli.opened(a.clip, a)
    cli.settle(a, c)
    a.size, look = cli.picture(a)
    picture = pictures.read(base)
    if look:
        picture = draft.flat(picture, look, a.size)
    picture = cv2.cvtColor(render.through(cv2.cvtColor(picture, cv2.COLOR_BGR2RGBA), cli.colours(a, bool(look))), cv2.COLOR_RGBA2BGR)
    if c.photo and a.denoise:
        picture = photodenoise.denoise(picture[..., ::-1], c.camera, c.path.read_bytes(), a.sdk)[..., ::-1]
    _write(Path(out), picture)


def still(words):
    """`still CLIP FOLDER OPTIONS...`: `instant frames`, but as BMP: a PNG takes longer to write than the picture to make"""
    from . import cli
    cli.frames(cli.parser().parse_args(["frames", *words[1:]]), "bmp")


def wait(words):
    """Loads what a picture needs, and does what is then asked for on a line"""
    from . import cli  # noqa: F401
    chip.load()
    if line := sys.stdin.readline():
        main(json.loads(line))


def measure(words):
    """`fog CLIP NODE...`: only fills the cache, with a line [done, of] for every picture"""
    fog.measure(render.Clip.open(words[1]), [int(k) for k in words[2:]], lambda *done: print(json.dumps(done), flush=True))


def voices(words):
    """`voices`: looks for the voices in the pieces that stdin names, [clip, number] on each line, and says when one is done"""
    net, opened = soundclean.Network(), functools.lru_cache(4)(render.Clip.open)
    for line in sys.stdin:
        path, k = json.loads(line)
        soundclean.find(opened(path), k, net)
        print(k, flush=True)
    draft.trim()


def talk(words):
    """`talk CLIP FILE`"""
    file, found = Path(words[2]), music.talk(render.Clip.open(words[1]))
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_name(f"{os.getpid()}.talk")
    new.write_bytes(found.astype("u1").tobytes())
    new.replace(file)


def _write(path, picture):
    new = path.with_name(f".{os.getpid()}{path.suffix}")
    pictures.write(new, picture)
    new.replace(path)


def _title(plan):
    return plan.shots[0].name if len(plan.shots) == 1 else "film"


def main(words):
    if words[0] in ("frames", "video"):
        from . import cli
        sys.exit(cli.main(words))
    {"colour": colour, "still": still, "wait": wait, "fog": measure, "talk": talk, "voices": voices, "render": draw}[words[0]](words)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    _keep_fog()
    try:
        main(sys.argv[1:])
    except (ValueError, NotImplementedError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"instant: {e}")
