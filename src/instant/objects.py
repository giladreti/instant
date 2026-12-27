"""Things in a clip with their ways and outlines, as plain data that can be kept beside a project. docs/tracking.md has the format.

What finds and follows them is track.py; nothing here needs a network."""
import json
import math
import os
import re
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from . import steer, view
from .sphere import Look, angles, apart, axes, between, direction, unit

VERSION, SUFFIX = 1, ".objects.json"
HOLDER = "Camera holder"


@dataclass
class Thing:
    """Something seen in one frame. outline: directions (n, 3) round its largest piece, more: round the others"""
    name: str
    score: float
    outline: np.ndarray
    shape: bool = True                   # whether the outline is the thing's own, or only a box
    cut: bool = field(default=False, repr=False)         # by the edge of the view
    more: list = field(default_factory=list, repr=False)
    holder: bool = False
    hand: bool = field(default=False, repr=False)        # drawn by hand, so to be believed as it is

    def __post_init__(self):
        self.aim, self.width, self.height = extent(np.concatenate([self.outline, *self.more]))

    @property
    def size(self):
        """The longer side in degrees"""
        return max(self.width, self.height)

    def told(self):
        """For JSON"""
        yaw, pitch = angles(self.aim)
        line = lambda v: np.round(np.stack(angles(v), -1), 2).tolist()
        return {"yaw": round(float(yaw), 2), "pitch": round(float(pitch), 2), "width": round(self.width, 2), "height": round(self.height, 2),
                "outline": line(self.outline), **({"more": [line(v) for v in self.more]} if self.more else {}), **({} if self.shape else {"rough": True})}


def extent(outline):
    """(the direction of its middle, width, height in degrees), upright as a view towards it would show it"""
    aim = unit(outline.sum(0))
    for _ in range(3):
        c = outline @ axes(aim)
        x, y = np.degrees(np.arctan2(c[:, 0], -c[:, 2])), np.degrees(np.arctan2(c[:, 1], np.hypot(c[:, 0], c[:, 2])))
        mx, my = (x.min() + x.max()) / 2, (y.min() + y.max()) / 2
        aim = unit(axes(aim) @ direction(mx, my))
    return aim, float(np.ptp(x)), float(np.ptp(y))


def inside(thing, look, n):
    """The thing filled in, in a picture of n x n of the view"""
    out = np.zeros((n, n), np.uint8)
    for line in (thing.outline, *thing.more):
        x, y, front = look.places(line)
        if front.all():
            cv2.fillPoly(out, [np.round((np.stack([x, y], -1) * n / look.size - .5) * 16).astype(np.int32)], 1, shift=4)
    return out > 0


def common(a, b, n=64):
    """How much of a and of b lies in the other: two shares"""
    if apart(a.aim, b.aim) > (a.size + b.size) * .75:
        return 0., 0.
    look = Look(axes(a.aim), min(150., 2.2 * max(a.size, b.size) + 1), n)
    p, q = inside(a, look, n), inside(b, look, n)
    both = (p & q).sum()
    return both / max(p.sum(), 1), both / max(q.sum(), 1)


def same(a, b):
    """Whether two finds of one frame are one thing: much of each in the other, or nearly all of the smaller, of about the same size"""
    p, q = common(a, b)
    return p * q > .4 * (p + q - p * q) or max(p, q) > .8 and min(p, q) > .3


def carry(v, a, b, grow):
    """An outline round a, taken to b by the shortest way and made `grow` times as large"""
    c, d = np.cross(a, b), float(np.dot(a, b))
    if d > -.999:
        v = d * v + np.cross(c, v) + np.outer(v @ c, c) / (1 + d)
    s = apart(b, v)[:, None]
    w = np.maximum(np.radians(s), 1e-6)
    return np.where(s < 1e-4, v, (np.sin((1 - grow) * w) * b + np.sin(grow * w) * v) / np.sin(w))


@dataclass
class Object:
    """A thing with its whole path. sights: [(second, Thing), ...]; seen: the stretches [(from, to), ...] in which it is in sight"""
    kind: str
    sights: list
    seen: list
    name: str = ""
    by: str = "found"
    holder: bool = False
    score: float = 1.
    id: str = field(default_factory=lambda: secrets.token_hex(4))

    def at(self, time):
        """The Thing at that time as the page draws it, or None while it is out of sight"""
        stretch = next((s for s in self.seen if s[0] - 1e-3 <= time <= s[1] + 1e-3), None)              # a file has thousandths
        there = [s for s in self.sights if stretch and stretch[0] <= s[0] <= stretch[1]]
        if not there:
            return None
        i = sum(t <= time for t, _ in there)
        (t0, p), (t1, q) = there[max(i - 1, 0)], there[min(i, len(there) - 1)]
        if t0 == t1:
            return p
        k = (time - t0) / (t1 - t0)
        n, middle = p if k < .5 else q, between(p.aim, q.aim, k)
        grow = p.size ** (1 - k) * q.size ** k / n.size
        return replace(n, outline=carry(n.outline, n.aim, middle, grow), more=[carry(v, n.aim, middle, grow) for v in n.more])

    def thinned(self, enough=.93):
        """Without the sights that the ones beside them already tell"""
        kept = list(self.sights)
        for s in self.sights[1:-1]:
            t = replace(self, sights=[k for k in kept if k is not s])
            stretch = next(r for r in self.seen if r[0] <= s[0] <= r[1])
            if sum(stretch[0] <= k[0] <= stretch[1] for k in t.sights) < 2:
                continue
            near = [k for k in self.sights if abs(k[0] - s[0]) < 2.1]                                # those left out before must stay right, too
            if all((now := t.at(k[0])) and apart(now.aim, k[1].aim) < .05 * k[1].size and min(common(now, k[1])) > enough for k in near):
                kept = t.sights
        return replace(self, sights=kept)

    def spot(self, thing):
        """What a camera should look at: the middle, and for whoever holds it the head, which is on top"""
        return unit(axes(thing.aim) @ direction(0., .36 * thing.height)) if self.holder else thing.aim

    def _kept(self, keep):
        """(second, View): where the thing is in that view then"""
        thing = self.at(keep[0])
        if thing is None:
            raise ValueError(f"{self.name} is out of sight at {keep[0]:.2f} s")
        return self.spot(thing) @ view.rotation(replace(keep[1], roll=0.))

    def aim(self, time):
        """One keyframe that brings it to the middle"""
        thing = self.at(time)
        if thing is None:
            raise ValueError(f"{self.name} is out of sight at {time:.2f} s")
        yaw, pitch = angles(self.spot(thing))
        return {"time": round(float(time), 3), "yaw": round(float(yaw), 2), "pitch": round(float(pitch), 2)}

    def keys(self, start=None, end=None, keep=None, **how):
        """Keyframes for view.path that keep it in the picture. keep: (second, View) leaves it where it is in that view then, instead of in the middle.
        The rest as in steer.keys"""
        a, b = self.sights[0][0] if start is None else start, self.sights[-1][0] if end is None else end
        near = [(t, x) for t, x in self.sights if a - 1 <= t <= b + 1] or self.sights
        if keep:
            how["spot"] = self._kept(keep)
        return steer.keys([t for t, _ in near], np.array([self.spot(x) for _, x in near]), [(x.width, x.height) for _, x in near], a, b, **how)

    def told(self):
        """For JSON"""
        return {"id": self.id, "name": self.name, "kind": self.kind, **({"holder": True} if self.holder else {}), "by": self.by, "score": round(float(self.score), 3),
                "seen": [[round(a, 3), round(b, 3)] for a, b in self.seen], "sights": [{"time": round(t, 3), **x.told()} for t, x in self.sights]}

    @classmethod
    def of(cls, told):
        """From `told`, or ValueError: the file may come from anywhere"""
        def line(v):
            v = np.array(v, float)
            if v.ndim != 2 or v.shape[1] != 2 or not 3 <= len(v) <= 1000 or not np.isfinite(v).all():
                raise ValueError
            return direction(v[:, 0], v[:, 1])

        try:
            sights = [(float(s["time"]), Thing(str(told["kind"]), float(told.get("score", 1)), line(s["outline"]), not s.get("rough"), more=[line(v) for v in s.get("more", [])],
                                               holder=bool(told.get("holder")), hand=told.get("by") == "marked" and len(told["sights"]) == 1)) for s in told["sights"]]
            seen = [(float(a), float(b)) for a, b in told["seen"]]
            if not sights or not seen or not all(math.isfinite(v) for v in (*sum(seen, ()), *(t for t, _ in sights))):
                raise ValueError
            return cls(str(told["kind"]), sorted(sights, key=lambda s: s[0]), seen, str(told["name"])[:80], "marked" if told.get("by") == "marked" else "found", bool(told.get("holder")),
                       float(told.get("score", 1)), str(told["id"])[:40])
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError("this is not an object as docs/tracking.md describes it") from None


def of_looks(kind, looks, rate, thin=True, **about):
    """An Object from {frame looked at: Thing or None}"""
    order = sorted(looks)
    seen = []
    for i, n in enumerate(order):
        if not looks[n]:
            continue
        if i and looks[order[i - 1]]:
            seen[-1][1] = n / rate
        else:
            seen.append([max(n - (n - order[i - 1]) / 2, n - .35 * rate) / rate if i else n / rate, n / rate])
        if i + 1 < len(order) and not looks[order[i + 1]]:                 # it went at some time before the next look
            seen[-1][1] = min(n + (order[i + 1] - n) / 2, n + .35 * rate) / rate
    if not seen:
        raise ValueError("the thing is in none of the frames")
    o = Object(kind, [(n / rate, looks[n]) for n in order if looks[n]], [tuple(s) for s in seen], **about)
    return o.thinned() if thin else o


def name(things, taken=()):
    """Give each Object a name like "Person 2" that none in `taken` has; those that are in `taken` themselves keep theirs"""
    ids, taken = {o.id for o in taken}, {o.name for o in taken}
    for o in things:
        if o.id in ids:
            continue
        first, n = "Shape" if o.kind in ("shape", "thing") else o.kind.capitalize(), 1
        if o.holder and HOLDER not in taken:
            o.name = HOLDER
        else:
            while f"{first} {n}" in taken:
                n += 1
            o.name = f"{first} {n}"
        taken.add(o.name)
    return things


def one(a, b):
    """Whether two Objects are the same thing: in most of the moments one of them was looked at and the other is in sight, too"""
    def on(a, b):
        both = [(x, y) for t, x in a.sights if (y := b.at(t))]
        return sum(same(x, y) for x, y in both) > len(both) / 2
    return on(a, b) or on(b, a)


def called(o):
    """Whether somebody gave the Object its name"""
    return o.name != HOLDER and not re.fullmatch(rf"({re.escape(o.kind.capitalize())}|Shape) \d+", o.name)


def joined(old, new):
    """Two Objects that are one thing: the old one's id and name, unless only the new one was given a name; the longer path, and the other's where that has none"""
    long, other = sorted((old, new), key=lambda o: (sum(b - a for a, b in o.seen), len(o.sights)), reverse=True)
    if other.by == "marked" and len(other.sights) == 1 and long.at(other.sights[0][0]):                  # somebody drew that outline
        t = other.sights[0][0]
        sights, seen = [s for s in long.sights if abs(s[0] - t) > .01] + other.sights, list(long.seen)
    else:
        sights, seen = list(long.sights), list(long.seen)
        for a, b in other.seen:
            for p, q in zip([-math.inf, *(s[1] for s in long.seen)], [*(s[0] for s in long.seen), math.inf]):          # the gaps of the longer one
                x, y = max(a, p), min(b, q)
                more = [s for s in other.sights if x <= s[0] <= y and p < s[0] < q]
                if more:
                    sights, seen = sights + more, [*seen, (x, y)]
    seen, sights = sorted(seen), sorted(sights, key=lambda s: s[0])
    for i in range(len(seen) - 1, 0, -1):
        if seen[i][0] <= seen[i - 1][1]:
            seen[i - 1:i + 1] = [(seen[i - 1][0], max(seen[i - 1][1], seen[i][1]))]
    who = new if called(new) and not called(old) else old
    return replace(who, kind=long.kind if long.kind != "thing" else other.kind, sights=sights, seen=seen, holder=old.holder or new.holder, score=max(old.score, new.score))


def fresh(things, known):
    """What is new in these Objects: those that none of the known ones is, and known ones that got a longer path"""
    out = []
    for o in things:
        k = next((k for k in known if one(o, k)), None)
        if k is None:
            out.append(o)
        elif len((more := joined(k, o)).sights) > len(k.sights):
            out.append(more)
    return out


def put(things, new):
    """A list of Objects with new ones in it, and {the id of a new one: the id it has there}. What has an id of the list takes that place; what is the same thing
    as another one of the list becomes one with it, unless somebody gave names to both"""
    things, ids = list(things), {}
    for o in new:
        i = next((i for i, k in enumerate(things) if k.id == o.id), None)
        if i is not None:
            k = things.pop(i)
            o = joined(k, replace(o, by="marked")) if len(o.sights) == 1 < len(k.sights) else replace(o, name=k.name)            # an outline drawn anew leaves the path
        else:
            i = len(things)
        was = o.id
        for k in [k for k in things if one(o, k) and not (called(o) and called(k))]:
            i = min(i, things.index(k))
            things.remove(k)
            o = joined(k, o)
        things.insert(i, o)
        ids[was] = o.id
    return things, ids


def at(objects, time):
    """What to draw at one time: [{"id", "name", "yaw", "pitch", "width", "height", "outline"[, "more", "rough"]}, ...]"""
    return [{"id": o.id, "name": o.name, **thing.told()} for o in objects if (thing := o.at(time))]


def box(v, size, thing):
    """The box round a Thing in a flat view (view.View) of size (width, height): x0, y0, x1, y1 in pixels, cut to the picture, or None"""
    p = np.concatenate([thing.outline, *thing.more])
    p = np.concatenate([unit(p + (np.roll(p, -1, 0) - p) * k) for k in (0, .25, .5, .75)]) @ view.rotation(v)
    panini, half_x, half_y = view.scale(v, size)
    d = v.distance
    if panini:
        turn = np.arctan2(p[:, 0], -p[:, 2])
        s = (d + 1) / np.maximum(d + np.cos(turn), 1e-6)
        x, y, front = s * np.sin(turn), s * p[:, 1] / np.maximum(np.hypot(p[:, 0], p[:, 2]), 1e-6), d + np.cos(turn) > .02
    else:
        z = d - p[:, 2]
        x, y, front = p[:, 0] / np.maximum(z, 1e-6), p[:, 1] / np.maximum(z, 1e-6), (z > .02) & (d <= 1 or p[:, 2] < 1 / d)
    if front.sum() < 2:
        return None
    x, y = (x[front] / half_x + 1) * size[0] / 2, (1 - y[front] / half_y) * size[1] / 2
    x0, x1 = np.clip([x.min(), x.max()], 0, size[0])
    y0, y1 = np.clip([y.min(), y.max()], 0, size[1])
    return (float(x0), float(y0), float(x1), float(y1)) if x1 - x0 > .5 and y1 - y0 > .5 else None


# --- the file

def save(path, objects, clip, looked):
    """looked: the options its directions belong to, {"flowstate", "lock", "accessory", "plain"}"""
    path = Path(path)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps({"version": VERSION, "clip": str(clip), "looked": looked, "objects": [o.told() for o in objects]}, separators=(",", ":")))
    os.replace(part, path)


def load(path):
    """(the Objects, the clip's name, the options they were found with)"""
    try:
        told = json.loads(Path(path).read_text())
        if told["version"] != VERSION:
            raise ValueError(f"{path} was written by another version of instant")
        return [Object.of(o) for o in told["objects"]], str(told["clip"]), dict(told["looked"])
    except (KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(f"{path} is not a file of objects") from None


# --- pictures

def picture(frame, thing, size=160, room=1.5):
    """A small JPEG of a Thing in a sphere.Frame"""
    see = frame.see(Look(axes(thing.aim), float(np.clip(room * thing.size, 6, 120)), size))
    return cv2.imencode(".jpg", see[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def drawn(panorama, things):
    """A panorama, RGB, with boxes, outlines and names. things: [(name, Thing), ...]"""
    out = np.ascontiguousarray(panorama)
    h, w = out.shape[:2]
    thick = max(1, w // 1500)

    def line(v, colour):                               # along great circles, and torn where it leaves the picture at the side
        v = np.concatenate([unit(v + (np.roll(v, -1, 0) - v) * k)[:, None] for k in np.arange(0, 1, .1)], 1).reshape(-1, 3)
        yaw, pitch = angles(np.concatenate([v, v[:1]]))
        p = np.stack([(yaw / 360 + .5) * w, (.5 - pitch / 180) * h], -1)
        for part in np.split(p, np.nonzero(np.abs(np.diff(p[:, 0])) > w / 2)[0] + 1):
            cv2.polylines(out, [np.round(part * 16).astype(np.int32)], False, colour, thick, cv2.LINE_AA, 4)

    for i, (label, t) in enumerate(things):
        colour = tuple(int(c) for c in cv2.cvtColor(np.uint8([[[(i * 67 + 25) % 180, 190, 255]]]), cv2.COLOR_HSV2RGB)[0, 0])
        x, y = t.width / 2, t.height / 2
        line(direction(np.array([-x, x, x, -x]), np.array([y, y, -y, -y])) @ axes(t.aim).T, colour)
        for v in (t.outline, *t.more):
            line(v, (255, 255, 255))
        yaw, pitch = angles(t.aim)
        scale = w / 3200
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        at_ = int(np.clip((yaw / 360 + .5) * w - tw / 2, 0, w - tw)), int(np.clip((.5 - (pitch + y) / 180) * h - 6, th + 4, h - 6))
        cv2.rectangle(out, (at_[0] - 3, at_[1] - th - 4), (at_[0] + tw + 3, at_[1] + 5), (0, 0, 0), -1)
        cv2.putText(out, label, at_, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick, cv2.LINE_AA)
    return out
