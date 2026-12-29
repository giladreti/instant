"""Outlines for every frame between two looks at a thing, for the page that plays them. track.py looks every 0.67 s; in between the picture itself tells where
each part of the thing went: optical flow in small views that follow it, from the look before and backwards from the look after. No network, and only the
small copy of the clip that the page plays, laid out as the page does it (draft.py). See docs/tracking.md.

As a process of its own: a task as JSON on stdin, a line of JSON for each stretch that is ready. What was made is kept beside the clip's other caches."""
import hashlib
import json
import os
import sys
from dataclasses import replace
from fractions import Fraction

import cv2
import numpy as np

from . import draft, objects, sphere
from .finder import pieces
from .objects import Thing, inside
from .sphere import Look, axes, between

F = np.float32
SIDE, ROOM = 160, 2.                     # pixels of a small view, and how many times the thing's size it shows
VERSION = 1                              # of what is kept


# --- the small copy

class Small:
    """Brightness of the small copy of a clip, to be looked at in the page's directions"""

    def __init__(self, clip, front="auto", steady="flowstate"):
        self.rate, self.file = Fraction(clip.rate), draft.small(clip)
        if clip.photo or not self.file:
            raise ValueError("there is no small copy to play")
        self.table, self.turns, self.kept = draft.table(clip, front), np.load(draft.saved_turns(clip, steady), mmap_mode="r"), {}

    def load(self, a, b):
        """Frames a to b, and forgets others. Whether they are all there: the camera's copy may end a little before the clip"""
        import av
        self.kept = {n: v for n, v in self.kept.items() if a <= n <= b}
        first = next((n for n in range(a, b + 1) if n not in self.kept), None)
        if first is None:
            return True
        with av.open(str(self.file)) as f:
            s = f.streams.video[0]
            s.thread_type, s.codec_context.thread_count = "SLICE", 2
            begin = s.start_time or 0
            f.seek(begin + round(first / self.rate / s.time_base), stream=s, backward=True)
            for frame in f.decode(s):
                n = round((frame.pts - begin) * s.time_base * self.rate)
                if first <= n <= b and n not in self.kept:
                    p = frame.planes[0]
                    whole = np.frombuffer(p, np.uint8).reshape(p.height, -1)[:, :p.width].copy()
                    self.kept[n] = whole, cv2.resize(whole, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
                if n >= b:
                    break
        return all(n in self.kept for n in range(a, b + 1))

    def see(self, n, look):
        """uint8 (size, size)"""
        whole, half = self.kept[n]
        p = half if whole.shape[0] / 200 * look.fov / look.size > 1.5 else whole           # a lens sees about 200 degrees
        m = sphere._map(look.size, np.asarray(self.turns[min(n, len(self.turns) - 1)], float) @ look.axes, look.half, self.table)
        a, b = (cv2.remap(p, m[i] * p.shape[1] - F(.5), m[i + 1] * p.shape[0] - F(.5), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for i in (0, 2))
        return cv2.blendLinear(a, b, m[4], 1 - m[4])


# --- from one look to the next

def _depth(mask):
    """How far inside each pixel is, below 0 outside"""
    m = mask.astype(np.uint8)
    return cv2.distanceTransform(m, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)


def _thing(depth, look, like):
    lines = pieces(depth, 1)
    if not lines:
        return None
    k, area = look.size / depth.shape[0], [cv2.contourArea(v.astype(F)) for v in lines]
    first, *more = [look.rays(v[:, 0] * k, v[:, 1] * k) for v, a in zip(lines, area) if a > .04 * area[0]][:6]
    return replace(like, outline=first, more=more)


def fill(small, a, p, b, q, stop=None):
    """{frame: Thing} for the frames between a, where the thing is p, and b, where it is q"""
    looks, up = {}, None
    for n in range(a, b + 1):                                                 # views that go evenly from one to the other, so that little moves in them
        k = (n - a) / (b - a)
        aim, size = between(p.aim, q.aim, k), p.size ** (1 - k) * q.size ** k
        turned = axes(aim, up if abs(aim[1]) > .8 else None)
        looks[n], up = Look(turned, float(np.clip(ROOM * size, 4, 120)), SIDE), turned[:, 1]
    if not small.load(a, b):
        return {}
    see = {n: small.see(n, v) for n, v in looks.items()}
    flow, (y, x) = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST), np.mgrid[:SIDE, :SIDE].astype(F)
    flow.setFinestScale(1)                                                    # as good as the medium preset on 192 pixels, for two thirds of the time

    def carried(order, thing):
        """The thing of the first frame in all others"""
        start, from_, out = _depth(inside(thing, looks[order[0]], SIDE)).astype(F), np.dstack([x, y]), {}
        for before, n in zip(order, order[1:]):
            if stop and stop():
                raise InterruptedError
            f = flow.calc(see[n], see[before], None)
            from_ = cv2.remap(from_, x + f[..., 0], y + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)        # where each pixel was in the first
            out[n] = cv2.remap(start, from_[..., 0], from_[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return out

    on, back, out = carried(range(a, b + 1), p), carried(range(b, a - 1, -1), q), {}
    for n in range(a + 1, b):
        k = (n - a) / (b - a)
        t = _thing(on[n] * (1 - k) + back[n] * k, looks[n], p)
        if t:
            out[n] = t
    return out


# --- all of them, for the page

def gaps(things, rate, start, end, at):
    """[(Object, frame, Thing, frame, Thing), ...] of neighbouring looks while the thing is in sight, from the second `at` on first and then back from there"""
    out = []
    for o in things:
        s = [(round(t * rate), t, x) for t, x in o.sights]
        out += [(o, a, p, b, q) for (a, t, p), (b, u, q) in zip(s, s[1:]) if 1 < b - a <= 3 * rate and u >= start and t <= end and any(c - 1e-3 <= t and u <= d + 1e-3 for c, d in o.seen)]
    return sorted(out, key=lambda g: (g[3] < at * rate, g[1] if g[3] >= at * rate else -g[3]))


def kept(folder, how, p, q, frames):
    """The file for what lies between these two looks. how: what else it depends on"""
    return folder / f"between-{hashlib.sha256(json.dumps([VERSION, how, frames, p.told(), q.told()]).encode()).hexdigest()[:20]}.json"


def told(found, a, b):
    """For JSON: from the frame after a on, the pieces of each as yaw, pitch, yaw, pitch ... in hundredths of a degree, or null"""
    line = lambda v: np.round(np.stack(sphere.angles(v), -1) * 100).astype(int).ravel().tolist()
    return {"from": a, "to": b, "frames": [[line(v) for v in (t.outline, *t.more)] if (t := found.get(n)) else None for n in range(a + 1, b)]}


def main():
    o = json.loads(sys.stdin.readline())
    os.nice(10)
    cv2.setNumThreads(2)
    clip = draft.readable(o["clip"])
    rate, folder, how, small = float(Fraction(clip.rate)), draft.folder(clip.path), [o["steady"], o["accessory"]], None
    work = gaps([objects.Object.of(d) for d in o["objects"]], rate, o["start"], o["end"], o["at"])
    files = [kept(folder, how, p, q, (a, b)) for _, a, p, b, q in work]
    say = lambda **d: print(json.dumps(d), flush=True)
    say(of=len(work))
    ready = [f.is_file() for f in files]
    for there in (True, False):                                               # what was made before is there at once
        for (thing, a, p, b, q), file, r in zip(work, files, ready):
            if r != there:
                continue
            if not r:
                small = small or Small(clip, o["accessory"], o["steady"])
                part = file.with_suffix(".part")
                part.write_text(json.dumps(told(fill(small, a, p, b, q), a, b), separators=(",", ":")))
                part.replace(file)
            say(id=thing.id, file=str(file))


if __name__ == "__main__":
    main()
