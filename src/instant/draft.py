"""A quick look at a clip: the camera's small copy (.lrv) next to it, or one made here, laid out by one table for the whole clip and one
rotation per frame. For the web page only: near enough to aim by, not the SDK's stitch. No seam search, no rolling shutter correction."""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import threading
from dataclasses import replace
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from . import accessory, flowstate, guess, gyro, meta, picture as pictures, probe, render, view

F = np.float32
THUMBS, THUMB = 6, (480, 270)                  # pictures along a clip and their size
REST, PLANET = 2, 400                          # the picture a card shows untouched, and the size of its small world
LENS = 832                                     # pixels of one lens in the copy made here, as in the X4's own


def folder(path):
    """Where things about this clip are kept, outside the clip's own folder"""
    p = Path(path).resolve()
    s = p.stat()
    small = beside(p)
    key = hashlib.sha256(repr((3, str(p), s.st_size, s.st_mtime_ns, small and small.stat().st_size)).encode()).hexdigest()[:20]
    return home() / key


def home():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant"


def used():
    """Bytes that all of it takes"""
    return sum(f.stat().st_size for f in home().glob("*/*") if f.is_file())


def trim(most=1e9):
    """Small copies and the voices found in clips are what takes room: the ones used longest ago go first"""
    over = used() - most
    for f in sorted([*home().glob("*/small.mp4"), *home().glob("*/voices-*.npy")], key=lambda f: f.stat().st_atime):
        if over <= 0:
            break
        over -= f.stat().st_size
        f.unlink(missing_ok=True)


def beside(path):
    """The camera's small copy: LRV_..._01_039.lrv for VID_..._00_039.insv"""
    for p in dict.fromkeys((Path(path), Path(path).resolve())):
        if m := re.fullmatch(r"VID_(\d+_\d+)_\d\d_(\d+)", p.stem):
            for q in (p.with_name(f"LRV_{m[1]}_01_{m[2]}.lrv"), p.with_name(f"LRV_{m[1]}_01_{m[2]}.LRV"), p.with_name(f"LRV_{m[1]}_11_{m[2]}.lrv")):
                if q.is_file():
                    return q


def small(clip):
    """The file with both lenses side by side, or None if one has to be made first"""
    if clip.photo:
        return clip.path
    p = beside(clip.path)
    if p:
        s = probe.video(p)
        if s.get("codec_name") == "h264" and s.get("width") == 2 * s["height"] and abs(float(s.get("duration", 0)) - float(clip.duration)) < .5:
            return p
    made = folder(clip.path) / "small.mp4"
    return made if made.is_file() else None


def make(clip, progress=None):
    """The small copy, for a clip that has none. progress(frames done)"""
    out = folder(clip.path) / "small.mp4"
    new = out.with_name(f"{os.getpid()}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", "3", "-i", str(clip.path), "-filter_complex_threads", "2", "-filter_complex",
           f"[0:v:1]scale={LENS}:{LENS}[l];[0:v:0]scale={LENS}:{LENS}[r];[l][r]hstack,format=yuv420p[o]", "-map", "[o]", "-map", "0:a:0?", "-c:v", "libx264", "-threads", "3", "-preset", "veryfast",
           "-crf", "24", "-g", "15", "-c:a", "aac", "-movflags", "+faststart", "-progress", "pipe:1", str(new)]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    try:
        for line in p.stdout:
            if progress and (m := re.fullmatch(r"frame=\s*(\d+)", line.strip())):
                progress(int(m[1]))
        if p.wait():
            raise ValueError("the small copy could not be made")
        new.replace(out)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        new.unlink(missing_ok=True)
    return out


def table(clip, front="auto"):
    """float32 (100, 200, 5): for directions seen from the camera, where they are in the two lenses side by side (u, v and u, v, 0 to 1)
    and how much the left one counts. front: what was on the lenses, as --accessory has it"""
    c = replace(clip, path=clip.path)
    c.accessory = guess.front(clip, front)
    t = render.Template(c, (320, 160), stabilise=False)
    _, maps = t.tables(*t.geometry(0))
    return np.stack(np.split(maps[:500], 5), -1).astype(F)


def turns(clip, steady="flowstate"):
    """float32 (frames, 3, 3): from a direction of the levelled picture to one seen from the camera; flowstate.rotation for all frames at once"""
    if steady == "unstabilised":
        return np.broadcast_to(np.eye(3, dtype=F), (clip.frames, 3, 3))
    track = gyro.Track(*gyro.orientation(gyro.samples(clip.path)))
    if clip.photo:
        times = np.array([clip.meta["first_frame_timestamp"] / 1e6])
    else:
        times = gyro.frame_times(clip.path, clip.meta)[0]
        times = times[np.minimum(np.arange(clip.frames), len(times) - 1)]
    heading = None
    if steady == "lock" and not clip.photo:
        from . import lens, lock
        l = lens.parse(accessory.convert(meta.offset(clip.meta), clip.camera, clip.accessory, clip.meta.get("offset_state", 0)))[0]
        heading = lock.Lock(l, track, times)
    q = track.at(times)
    out = np.empty((len(q), 3, 3), F)
    for i, a in enumerate(q):
        out[i] = flowstate.rotation(a, heading and heading.at(times[i]))[:3, :3].T
    return out


def rays(look, size):
    """(h, w, 3) directions a flat view looks at and which of them show anything, as kernels/view.cl"""
    v, (w, h) = view.numbers(look, size), size
    x, y = np.meshgrid(((2 * np.arange(w) + 1) / w - 1) * v[9], (1 - (2 * np.arange(h) + 1) / h) * v[10])
    d = v[11]
    if v[12]:
        k = x * x / (d + 1) ** 2
        r = 1 + k * (1 - d * d)
        co = (np.sqrt(np.maximum(r, 0)) - k * d) / (k + 1)
        t = (d + co) / (d + 1)
        ok, c = (r >= 0) & (t > 0), np.stack([x * t, y * t, -co], -1)
        c /= np.linalg.norm(c, axis=-1, keepdims=True)
    else:
        a = x * x + y * y + 1
        r = d * d - a * (d * d - 1)
        t = (d + np.sqrt(np.maximum(r, 0))) / a
        ok, c = r >= 0, np.stack([x * t, y * t, d - t], -1)
    return c @ np.reshape(v[:9], (3, 3)), ok


def picture(both, table, turn, look, size):
    """A flat view, uint8, out of a picture with both lenses side by side"""
    way, ok = rays(look, size)
    return (towards(both, table, turn, way) * ok[..., None] + F(.5)).astype(np.uint8)


def towards(both, table, turn, way):
    """float32 (h, w, channels): what is in these directions of the levelled picture, (h, w, 3)"""
    x, y, z = np.moveaxis(way @ np.asarray(turn, float).T, -1, 0)
    h, w = table.shape[:2]
    col, row = (np.arctan2(-x, z) / (2 * np.pi) % 1 * w).astype(F), (np.arccos(np.clip(y, -1, 1)) / np.pi * (h - 1)).astype(F)
    wide = np.concatenate([table, table[:, :1]], 1)
    at = np.dstack([cv2.remap(wide[..., i], col, row, cv2.INTER_LINEAR) for i in range(5)])
    H, W = both.shape[:2]
    left, right = (cv2.remap(both, at[..., i] * W - F(.5), at[..., i + 1] * H - F(.5), cv2.INTER_LINEAR).astype(F).reshape(*col.shape, -1) for i in (0, 2))
    k = at[..., 4:]
    return left * k + right * (1 - k)


def flat(sphere, look, size):
    """A flat view, uint8, out of a stitched sphere"""
    way, ok = rays(look, size)
    h, w = sphere.shape[:2]
    wide = np.concatenate([sphere[:, -1:], sphere, sphere[:, :1]], 1)
    x, y = (np.arctan2(way[..., 0], -way[..., 2]) / (2 * np.pi) + .5) * w + .5, (.5 - np.arcsin(np.clip(way[..., 1], -1, 1)) / np.pi) * h - .5
    return cv2.remap(wide, x.astype(F), y.astype(F), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) * ok[..., None].astype(np.uint8)


def frame(path, second=0., track=0):
    """One picture of a video, BGR"""
    s = [s for s in probe.streams(path) if s["codec_type"] == "video"][track]
    w, h = s["width"], s["height"]
    data = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-ss", f"{second:.5f}", "-i", str(path), "-map", f"0:v:{track}", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    if len(data) != w * h * 3:
        raise ValueError(f"no picture at {second:.2f} s")
    return np.frombuffer(data, np.uint8).reshape(h, w, 3)


def key_before(path, second):
    """When the last picture before that moment was that can be decoded by itself: a hundred times quicker to get from the camera's big files"""
    t = probe.key_before(path, second)
    return second if t is None else max(0., t)


def front(turn):
    """(yaw, pitch) in the levelled picture of where the front lens looks"""
    x, y, z = np.asarray(turn, float).T @ (0, 0, -1)
    return float(np.degrees(np.arctan2(x, -z))), float(np.degrees(np.arcsin(np.clip(y, -1, 1))))


def saved_turns(clip, steady="flowstate"):
    """`turns`, kept in the clip's folder: the file"""
    file = folder(clip.path) / f"turns-{steady}.npy"
    if not file.is_file():
        file.parent.mkdir(parents=True, exist_ok=True)
        new = file.with_name(f"{os.getpid()}.npy")
        np.save(new, turns(clip, steady))
        new.replace(file)
    return file


def about(clip):
    """What the clip's card says. The date is the one inside the file, as the camera's clock had it"""
    when, name = str(clip.meta.get("creation_time") or ""), re.search(r"_(\d{8})_(\d{6})_", clip.path.name)
    if not re.fullmatch(r"\d{14}", when):
        when = name[1] + name[2] if name else datetime.fromtimestamp(clip.path.stat().st_mtime).strftime("%Y%m%d%H%M%S")
    return {"camera": clip.camera, "photo": clip.photo, "seconds": 0 if clip.photo else round(float(clip.frames / Fraction(clip.rate)), 2),
            "date": f"{when[:4]}-{when[4:6]}-{when[6:8]}", "time": f"{when[8:10]}:{when[10:12]}:{when[12:]}"}


def moment(clip, n, source):
    """(both lenses side by side, the frame it is), at frame n or, without a small copy as `source`, a little before"""
    if clip.photo:
        return cv2.resize(cv2.imdecode(np.fromfile(clip.path, np.uint8), cv2.IMREAD_COLOR), (4 * LENS, 2 * LENS), interpolation=cv2.INTER_AREA), 0
    t = n / float(Fraction(clip.rate))
    if not source:
        t = key_before(clip.path, t)
        n = min(clip.frames - 1, round(t * Fraction(clip.rate)))
    t = max(0., t - .3 / float(Fraction(clip.rate)))      # ffmpeg gives the first picture from then on
    return frame(source, t) if source else np.hstack([cv2.resize(frame(clip.path, t, lens), (LENS, LENS), interpolation=cv2.INTER_AREA) for lens in (1, 0)]), n


def planet_file(clip):
    return folder(clip.path) / f"planet-{PLANET}.jpg"


def planet(clip, seen=None):
    """The clip as a small world, straight down with the horizon round it, in one JPEG. seen: what `moment` gave, when it is at hand.
    Fog and dusk leave little between dark and light; that is spread, so that one clip can be told from another"""
    file = planet_file(clip)
    if file.is_file():
        return file
    both, n = seen or moment(clip, 0 if clip.photo else int((REST + .5) / THUMBS * clip.frames), small(clip))
    turn = np.load(saved_turns(clip), mmap_mode="r")[n]
    out = picture(both, table(clip), turn, view.View(yaw=front(turn)[0], pitch=-90., fov=132., distance=1.), (PLANET, PLANET)).astype(np.float32)
    dark, light = np.percentile(out[::4, ::4].mean(-1), (2, 98))
    gain = min(2.2, 190 / max(1., light - dark))
    if gain > 1:
        middle = (dark + light) / 2
        out = (out - middle) * gain + middle + (128 - middle) * min(1., gain - 1) * .5
    _write(file, np.clip(out, 0, 255).astype(np.uint8), 85)
    return file


def around(clip):
    """All that the clip's card shows untouched, as a small whole sphere: the page takes its tint from it"""
    file = folder(clip.path) / "around-96.jpg"
    if not file.is_file():
        both, n = moment(clip, 0 if clip.photo else int((REST + .5) / THUMBS * clip.frames), small(clip))
        yaw, pitch = np.meshgrid((np.arange(192) + .5) / 192 * 2 * np.pi - np.pi, np.pi / 2 - (np.arange(96) + .5) / 96 * np.pi)
        way = np.dstack([np.sin(yaw) * np.cos(pitch), np.sin(pitch), -np.cos(yaw) * np.cos(pitch)])
        out = towards(both, table(clip), np.load(saved_turns(clip), mmap_mode="r")[n], way)
        _write(file, np.clip(out + .5, 0, 255).astype(np.uint8), 90)
    return file


def _write(file, image, quality):
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_name(f"{os.getpid()}.jpg")
    pictures.write(new, image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    new.replace(file)


def strip(clip):
    """The card's pictures side by side in one JPEG: along the clip, looking where the front lens looks, or round a photo"""
    file = folder(clip.path) / f"strip-{THUMB[0]}.jpg"
    if file.is_file():
        return file
    where, all_turns, source = table(clip), np.load(saved_turns(clip), mmap_mode="r"), small(clip)
    out = []
    for i in range(THUMBS):
        if not (clip.photo and out):
            both, n = moment(clip, 0 if clip.photo else int((i + .5) / THUMBS * clip.frames), source)
            if i == (0 if clip.photo else REST):
                planet(clip, (both, n))
        yaw, pitch = front(all_turns[n])
        look = view.View(yaw=yaw + (360 / THUMBS * i if clip.photo else 0), pitch=float(np.clip(pitch, -45, 45)) if abs(pitch) <= 60 else 0., fov=75.)
        out.append(picture(both, where, all_turns[n], look, THUMB))
    _write(file, np.hstack(out), 82)
    return file


def readable(path):
    """The clip, or ValueError in words for a person"""
    try:
        return render.Clip.open(path)
    except NotImplementedError as e:
        raise ValueError(f"{Path(path).name}: {e}") from None
    except (KeyError, IndexError, TypeError, struct.error, subprocess.CalledProcessError, ValueError, OSError) as e:
        raise ValueError(f"{Path(path).name} cannot be read. It is damaged, not complete, or not from an Insta360 camera ({e or type(e).__name__})") from None


def main(words):
    """For the web page, in a process of its own. cards PATH...: what the cards show, a line of JSON for each thing that is ready;
    clips that are wanted first may come on stdin, a JSON list of their places; turns STEADY PATH; small PATH: with a line for the frames done"""
    kind, *rest = words
    say = lambda **d: print(json.dumps(d), flush=True)
    cv2.setNumThreads(2)
    if kind == "turns":
        saved_turns(readable(rest[1]), rest[0])
    elif kind == "small":
        make(readable(rest[0]), lambda n: say(frames=n))
    elif kind == "cards":
        clips, later = {}, {}
        for i, path in enumerate(rest):
            try:
                clips[i] = readable(path)
                say(n=i, about=about(clips[i]))
            except ValueError as e:
                say(n=i, about={"error": str(e)})
        wanted = []

        def listen():
            for line in iter(open(0, "rb", 0).readline, b""):       # without a buffer, whose lock would be in the way at the end
                wanted[:] = json.loads(line)
        threading.Thread(target=listen, daemon=True).start()
        while clips:                                     # those that the page has in sight come first
            i = next((n for n in list(wanted) if n in clips), next(iter(clips)))
            clip = clips.pop(i)
            try:
                say(n=i, strip=str(strip(clip)))
            except Exception as e:                       # a card without pictures; the others go on
                say(n=i, bad=str(e))
                continue
            if planet_file(clip).is_file():
                say(n=i, planet=str(planet_file(clip)))
            else:                                        # its strip is from before there were planets: after all strips
                later[i] = clip
        while later:
            i = next((n for n in list(wanted) if n in later), next(iter(later)))
            try:
                say(n=i, planet=str(planet(later.pop(i))))
            except Exception:                            # the strip is shown instead
                say(n=i, planet="")


if __name__ == "__main__":
    main(sys.argv[1:])
