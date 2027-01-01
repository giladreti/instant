"""Finding things in a clip and following them. What comes out is an objects.Object, or several. See docs/tracking.md.

Nothing here prints. What takes long takes `progress(done, of)` and `stop()`, which ends it with Stopped when it gives True."""
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from . import objects
from .finder import EYE, POINTERS, SIDE, SLOTS, pieces, trace
from .objects import Object, Thing, common, extent, inside, same
from .sphere import Look, apart, axes, between, direction, unit

F = np.float32
# What counts as a name. The network is asked for sea stacks, islands and peaks too, only so that it does not take them for people: those are "shape"
KNOWN = "person", "bicycle", "car", "motorcycle", "bus", "truck", "boat", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", \
    "dolphin", "whale", "airplane", "kite"
SURE = .4                                # a person found with this score counts; anything else needs more
DOUBTFUL = "elephant", "bear", "zebra", "giraffe", "dolphin", "whale"          # what rocks, waves and jackets are taken for
ANIMALS = "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "dolphin", "whale", "kite"
HUGE = 100                               # degrees. Only whoever holds the camera is so near
LIKE = 3.5                                # how much more like a shadow than like a person. The marked people who are dark enough to be asked about have 2.6 at most
ALONE = 2.8                              # how much a shape stands apart from what is around it to be offered: look360's measure and number


class Stopped(Exception):
    """stop() gave True"""


# --- finding

def named(t, floor=SURE):
    """Whether the finder is sure enough of its name for it"""
    return t.name in KNOWN and t.score >= floor + (.3 if t.name in DOUBTFUL else .1 * (t.name != "person"))


def _things(nets, picture, look, floor, edge=3, shapes=False):
    """shapes: also give what the network is hardly sure of, down to .05, where it stands apart from its surroundings; its `alone` says how much"""
    out, small = [], None
    for name, score, box, line in nets.find(picture, .05 if shapes else min(floor, .1)):
        cut = bool(box[0] < edge or box[1] < edge or box[2] > look.size - edge or box[3] > look.size - edge)
        x0, y0, x1, y1 = np.clip(box, 0, look.size)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        own = line is not None
        if not own:
            k = np.linspace(0, 1, 5)[:-1]
            line = np.concatenate([np.stack(p, -1) for p in ((x0 + (x1 - x0) * k, y0 + 0 * k), (x1 + 0 * k, y0 + (y1 - y0) * k), (x1 - (x1 - x0) * k, y1 + 0 * k), (x0 + 0 * k, y1 - (y1 - y0) * k))])
        t = Thing(name, score, look.rays(line[:, 0], line[:, 1]), own, cut)
        t.alone = 0.
        if shapes and own and not cut and 4.5 <= t.size <= 30 and cv2.contourArea(line.astype(F)) > .45 * (x1 - x0) * (y1 - y0):
            if small is None:
                small = cv2.cvtColor(cv2.resize(picture, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2LAB).astype(F)
            t.alone = alone(small, inside(t, look, len(small)))
        out.append(t)
    ground = [t for t in out if t.name not in KNOWN and t.shape]
    for t in out:                                      # a rock is a whale to the network, and nearly as much a rock
        if t.name in KNOWN and any(g.score > .3 * t.score and same(g, t) for g in ground):
            t.name = "shape"
    return [t for t in out if t.score >= floor or t.alone >= ALONE]


def alone(lab, own):
    """How a thing stands apart: its mean colour against that of a ring round it, over how much the ring varies. A rock in the sea has 3 and more,
    a rock among rocks 1 to 2. As in look360"""
    grown = lambda r: cv2.dilate(own.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))) > 0
    ring = grown(max(2, round(.3 * math.sqrt(own.sum())))) & ~grown(1)
    if own.sum() < 6 or ring.sum() < 8:
        return 0.
    a, b = lab[own], lab[ring]
    return float(np.linalg.norm(a.mean(0) - b.mean(0)) / (b.std(0).mean() + 2))


def ring(fine=True):
    """Views that cover the whole sphere, and closer ones round the horizon for what is small"""
    views = [(y, 0, 60) for y in range(0, 360, 45)] + [(y + 30, p, 60) for p in (-45, 45) for y in range(0, 360, 60)] + [(0, 90, 60), (0, -90, 70), (90, -60, 90), (-90, -60, 90)]
    return views + [(y, p, 32) for p in (-11, 11) for y in range(0, 360, 24)] * fine


def find(nets, frame, floor=SURE, fine=True, shapes=False, stop=None, known=()):
    """What there is in a sphere.Frame: Things, surest first. floor: the least score. fine: also look closer round the horizon.
    shapes: also what stands apart from its surroundings, whatever it is. known: Things that need no closer look, and are not given again"""
    seen, looks = [], [(Look(axes(direction(yaw, pitch)), fov, SIDE), shapes and fov == 60 and abs(pitch) < 50) for yaw, pitch, fov in ring(fine)]
    with ThreadPoolExecutor(3) as pool:
        for (look, apart_), picture in zip(looks, pool.map(lambda v: frame.see(v[0]), looks)):
            if stop and stop():
                pool.shutdown(cancel_futures=True)
                raise Stopped
            seen += _things(nets, picture, look, floor / 2, shapes=apart_)
    seen.sort(key=lambda t: (t.cut, -t.score))
    whole, known = [], list(known)
    for t in seen:                                     # what a view cut, or was unsure about, gets a view of its own
        if t.score < floor / 2 or any(same(t, w) or t.cut and common(t, w)[0] > .5 for w in known + whole):
            continue
        if t.cut or t.name != "person" or t.score < floor + .2:
            again = closer(nets, frame, t, floor / 2)
            if again and again.name == t.name == "person" and not t.cut:
                again.score = max(again.score, t.score)                                         # small people are often clearer from farther off
            t = again if again and (again.name == t.name or again.name == "person") else None
        if t and named(t, floor) and not any(same(t, w) for w in known + whole):
            whole.append(t)
    dark = [t for t in whole if t.name == "person" and shadow(frame, t, nets)]
    whole = [t for t in whole if not any(t is d for d in dark)]
    if shapes:
        whole += _shapes(nets, frame, [t for t in seen if t.alone >= ALONE], known + dark + whole)
    for t in whole:
        if t.name in ANIMALS and holds(frame, t, 4):                                            # heads and helmets from above
            t.name = "person"
    people = [t for t in known + whole if t.name == "person"]
    held = max((t for t in people if holds(frame, t)), key=lambda t: t.score, default=None) or max((t for t in people if t.size > HUGE), key=lambda t: t.size, default=None)
    if held:
        held.holder = True
        large = [t for t in known + whole if t is held or t.size > HUGE]                        # their hands and pack, and the parts of their clothes that fill a view
        whole = [t for t in whole if t is held or t.size <= HUGE and all(common(t, o)[0] < .6 for o in large)]
    whole = [t for t in whole if t.name not in ANIMALS or t.size < 60 or t.name in ("dog", "cat", "horse")]          # no whale is so near: it is a jacket
    return sorted(whole, key=lambda t: (t.name not in KNOWN, -t.score))


def shadow(frame, t, nets=None):
    """Whether what looks like a person is a shadow on the ground. It is much darker than the lighter half of what is beside it. Then colours tell: even inside, and of
    the ground's own colour or, with a low sun, bluish, as only the sky lights it. Black clothes are without colour, and faces, hands and packs have others. That takes
    ground with a warm colour, such as earth, sand or dry grass. Where they do not tell, the network that knows pictures and words is asked, if there is one"""
    if t.size < 5:                                       # too few pixels, and their edges take colour from the ground
        return False
    look = Look(axes(t.aim), float(np.clip(2.2 * t.size, 8, 130)), 320)
    own = inside(t, look, 160)
    r, disc = math.sqrt(own.sum()), lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * round(r) + 1, 2 * round(r) + 1))
    mask = own.astype(np.uint8)
    core = cv2.erode(mask, disc(max(1, .05 * r))) > 0
    beside = (cv2.dilate(mask, disc(.6 * r)) > 0) & ~(cv2.dilate(mask, disc(max(2, .12 * r))) > 0)
    if core.sum() < 30 or beside.sum() < 30:
        return False
    light = np.log((cv2.resize(frame.see(look), (160, 160), interpolation=cv2.INTER_AREA).astype(F) / 255) ** 2.2 + .003)      # so a factor is a difference
    level, colour = light.mean(-1), light[..., ::2] - light[..., 1:2]                                                          # red and blue against green
    beside &= level >= np.median(level[beside])                      # its lighter half: other shadows and people are there as well
    sunlit, ground = np.median(level[beside]), np.median(colour[beside], 0)
    low, middle, high = np.percentile(level[core], (10, 50, 90))
    if middle - sunlit >= -1.8:
        return False
    tint = np.median(colour[core], 0)
    mixed = np.percentile(np.linalg.norm(colour[core] - tint, axis=1), 85)
    same_colour, sky = np.linalg.norm(tint - ground) < .5 * np.linalg.norm(tint), tint[0] > -.02 and tint[1] > .1
    if sunlit >= -1.75 and ground[0] >= .45 and ground[1] <= -.5 and high - low < 2.5 and mixed < .5 and (same_colour or sky):
        return True
    like = getattr(nets, "like_shadow", lambda _: None)(_near(frame, t))
    return like is not None and like > LIKE


def _near(frame, t, size=640):
    """A square picture of t and a little round it, grey where the view ends"""
    look = Look(axes(t.aim), float(np.clip(2.2 * t.size, 8, 130)), size)
    u, v, ahead = look.places(t.outline)
    line = np.clip(np.stack([u, v], -1)[ahead], 0, size)               # what fills a view goes past its border
    low, high = line.min(0), line.max(0)
    half = (high - low).max() * 1.25 / 2
    (x0, y0), (x1, y1) = np.floor((low + high) / 2 - half).astype(int), np.ceil((low + high) / 2 + half).astype(int)
    out = max(0, -x0, -y0, x1 - size, y1 - size)
    return cv2.copyMakeBorder(frame.see(look), *[out] * 4, cv2.BORDER_CONSTANT, value=(127,) * 3)[y0 + out:y1 + out, x0 + out:x1 + out]


def _shapes(nets, frame, seen, others):
    out = []
    for t in sorted(seen, key=lambda t: -t.alone):
        if len(out) == 5 or abs(t.aim[1]) > .7 or any(max(common(t, o)) > .5 for o in others + out):
            continue
        look = Look(axes(t.aim), float(np.clip(5 * t.size, 20, 64)), SIDE)               # it has to stand apart in a view of its own, too
        again = [a for a in _things(nets, frame.see(look), look, .05, shapes=True) if a.alone >= ALONE and same(a, t)]
        if again:
            a = max(again, key=lambda a: a.alone)
            a.name = "shape"                                                     # the network's names for them are guesses
            out.append(a)
    return out


def handle(frame):
    """Where the stick is that holds the camera: the bottom of its body"""
    return frame.turn.T @ (0., -1., 0.)


def holds(frame, t, off=12):
    """Whether somebody is at the camera's handle, by which look360 knew who holds it: from two clips, the holder within 8 degrees of it, others 28 and more"""
    h = handle(frame)
    return t.size > 20 and (apart(h, t.aim) - t.size / 2 < off)


def closer(nets, frame, t, floor, room=2.2, times=3):
    """The thing again in a view made for it, or None"""
    for _ in range(times):
        look = Look(axes(t.aim), min(130., max(8., room * t.size)), SIDE)
        near = [(max(common(t, o)), o) for o in _things(nets, frame.see(look), look, floor)]
        near = [(o.score * k, o) for k, o in near if k > .5 and o.size > .5 * t.size]
        if not near:
            return None
        t = max(near, key=lambda p: p[0])[1]
        if not t.cut or look.fov >= 130:
            return t
    return t


# --- following

ROOM = .3                                # share of the follower's view that the thing fills
GOOD, FAIR = .7, .45                     # how good a mask has to be to be remembered, and to be believed where the thing was expected


class Memory:
    """What the follower knows of the thing: how it looked when it was marked and at moments since when that was sure, and in the last pictures"""

    def __init__(self):
        self.first, self.sure, self.last = None, [], []

    def add(self, n, seen, note, picture=None):
        item = n, seen, note
        if self.first is None:
            self.first = item
            return
        self.last = (self.last + [item])[-4:]
        if picture:
            self.sure = (self.sure + [item])[-2:]

    def inputs(self):
        """For Networks.follow: memory, when, have, pointers, ago, known"""
        fixed = [self.first, *self.sure]
        items = [(m, 6) for m in fixed] + [(m, i) for i, m in enumerate(reversed(self.last))]
        items = items[:SLOTS]
        shape = self.first[1].shape
        memory, when, have = np.zeros((SLOTS, *shape), F), np.zeros(SLOTS, np.int64), np.zeros(SLOTS, F)
        notes, ago, known = np.zeros((POINTERS, 256), F), np.zeros(POINTERS, F), np.zeros(POINTERS, F)
        for i, ((_, seen, note), t) in enumerate(items):
            memory[i], when[i], have[i], notes[i], ago[i], known[i] = seen, t, 1, note, POINTERS - 1 if t == 6 else t + 1, 1
        return memory, when, have, notes, ago, known


def colours(picture, own):
    """How a thing is coloured, for `alike`: shares of its pixels, with little weight on brightness"""
    lab = cv2.cvtColor(picture, cv2.COLOR_RGB2LAB)[own].astype(F)
    lab[:, 1:] = np.clip(lab[:, 1:], 73, 183)                    # hardly anything is more colourful
    h = np.histogramdd(lab, bins=(4, 14, 14), range=((0, 256), (72, 184), (72, 184)))[0].astype(F)
    h = np.stack([cv2.GaussianBlur(a, (3, 3), .7) for a in h])
    return h / max(h.sum(), 1e-6)


def alike(a, b):
    """0 to 1"""
    return float(np.sqrt(a * b).sum())


@dataclass
class Sight:
    """The thing in one frame. good: 0 to 1"""
    n: int
    thing: Thing
    good: float
    look: float = 1.                     # how much its colours are those it was marked with
    there: float = 10.                   # how sure the follower is that it is there at all, above 0


def pick(nets, frame, yaw, pitch):
    """The thing in this direction: what the finder has a name for, else whatever stands apart there"""
    aim, best = direction(yaw, pitch), None
    for fov in (100, 55, 28, 14):
        look = Look(axes(aim), fov, SIDE)
        for t in _things(nets, frame.see(look), look, .25):
            if t.cut or not named(t):
                continue
            x, y, _ = look.places(t.outline)
            off = -cv2.pointPolygonTest(np.stack([x, y], -1).astype(F), (SIDE / 2, SIDE / 2), True) / max(np.ptp(x), np.ptp(y))
            worth = t.score - 2 * max(0, off)                                # beside it counts for less
            if off < .25 and worth > .25 and (best is None or worth > best[0]):
                best = worth, t
    if best:
        return best[1]
    for fov in (80, 40, 20, 10):
        look = Look(axes(aim), fov, EYE)
        masks, good, there, _ = nets.mark(nets.encode(frame.see(look)), [(EYE / 2, EYE / 2, True)])
        for m, g in zip(masks, good):
            t = _drawn(m, look, "thing", g)
            if t and not t.cut and t.size < fov * .7 and (best is None or g > best[0] + .03):       # the wider view, unless a closer one is clearly surer
                best = g, t
    if not best or best[0] < .5:
        raise ValueError("nothing stands out there: point at the middle of the thing, or choose another moment")
    return best[1]


def _drawn(mask, look, name, good, clicks=None):
    """A Thing from the follower's mask, or None. clicks: (x, y) that are on it: pieces they are in count, and so do large ones; else only the largest"""
    lines = pieces(mask, 2)
    if not lines:
        return None
    k, areas = look.size / mask.shape[0], [cv2.contourArea(v.astype(F)) for v in lines]
    held = lambda v: any(cv2.pointPolygonTest(v.astype(F), (float(x / k), float(y / k)), False) >= 0 for x, y in clicks)
    kept = [v for i, v in enumerate(lines) if not i or clicks is not None and (areas[i] > .15 * areas[0] or held(v))][:6]
    cut = any(bool((v < 1).any() or (v > mask.shape[0] - 1).any()) for v in kept)
    first, *more = [look.rays(v[:, 0] * k, v[:, 1] * k) for v in kept]
    return Thing(name, float(good), first, True, cut, more)


def _raster(thing, look):
    """The thing as a mask of the follower, above 0 inside"""
    return inside(thing, look, EYE // 4).astype(F) * 20 - 10


def outline(nets, frame, clicks=(), box=None, was=None):
    """The Thing somebody points at. clicks: all of them so far, [(yaw, pitch, whether that place belongs to it), ...]. box: the corners of one drawn
    round it, [(yaw, pitch), ...]. was: what came of the clicks before the last"""
    on = [direction(y, p) for y, p, yes in clicks if yes]
    if was is None and box is None:
        if not on:
            raise ValueError("the first click has to be on the thing")
        was = pick(nets, frame, *clicks[0][:2])
    if box is not None and was is None:
        corners = direction(*np.array(box, float).T)
        aim, w, h = extent(corners)
        look = Look(axes(aim), float(np.clip(1.5 * max(w, h), 5, 130)), EYE)
        x, y, _ = look.places(corners)
        frame_ = (x.min(), y.min(), x.max(), y.max())
    else:
        aim, w, h = extent(np.concatenate([was.outline, *was.more, *(v[None] for v in on)]))
        look, frame_ = Look(axes(aim), float(np.clip(2 * max(w, h), 5, 130)), EYE), None
    places = [(float(x), float(y), bool(yes)) for (x, y, _), (_, _, yes) in zip((look.places(direction(y, p)) for y, p, _ in clicks), clicks)]
    masks, good, there, _ = nets.mark(nets.encode(frame.see(look)), places, frame_, None if was is None else _raster(was, look))
    best = None
    for m, g in zip(masks, good):
        t = _drawn(m, look, "thing", g, [(x, y) for x, y, yes in places if yes])
        if t:
            filled = inside(t, look, EYE)
            kept = sum(filled[int(np.clip(y, 0, EYE - 1)), int(np.clip(x, 0, EYE - 1))] == yes for x, y, yes in places)
            if best is None or (kept, g) > best[0]:
                best = (kept, g), t
    if not best:
        raise ValueError("nothing of it is left" if was else "nothing stands out in there")
    t = best[1]
    if len(clicks) == 1 and was and min(common(t, was)) < .4:      # a closer look at what was picked may take a part for the whole
        t = was
    if was:
        t.name = was.name
    else:                                                          # has the finder a name for it?
        big = Look(look.axes, look.fov, SIDE)
        t.name = max((n for n in _things(nets, frame.see(big), big, SURE) if named(n) and same(n, t)), key=lambda n: n.score, default=Thing("thing", 0, t.outline)).name
    t.hand = True
    return t


class Follower:
    """Follows one thing from frame to frame, in either direction of time"""

    def __init__(self, nets, frame, thing, rate):
        """thing: what to follow, as seen in `frame`. rate: frames per second"""
        self.nets, self.rate, self.name, self.memory, self.up = nets, rate, thing.name, Memory(), None
        for _ in range(2):                             # the second time in a view that fits
            look = self._look(thing.aim, thing.size)
            picture = frame.see(look)
            seen = nets.encode(picture)
            x, y, _ = look.places(np.concatenate([thing.outline, *thing.more]))
            masks, good, there, notes = nets.mark(seen, box=(x.min(), y.min(), x.max(), y.max()))
            i = int(np.argmax(good))
            own = _drawn(masks[i], look, self.name, good[i])
            if own is None or thing.hand or min(common(own, thing)) < .3:              # it sees something else there, or somebody drew it: believe that outline
                masks[i] = _raster(thing, look)
                own = thing
                break
            thing = own
        self.memory.add(frame.n, nets.remember(seen, masks[i], 10., True), notes[i])
        self.colours = [colours(picture, _full(masks[i]))]
        self.start = self.last = Sight(frame.n, own, float(good[i]))
        self.before, self.sure, self.lost = None, frame.n, 0

    def _look(self, aim, size, room=ROOM):
        steep = abs(np.asarray(aim)[1]) > .87                  # beyond 60 degrees up or down
        a = axes(aim, self.up if steep else None)
        self.up = a[:, 1]
        return Look(a, float(np.clip(size / room, 5, 125)), EYE)

    def expected(self, n):
        """(direction, size) of the thing in frame n, had it kept moving"""
        a, b = self.before, self.last
        if a is None or a.n == b.n or self.lost:
            return b.thing.aim, b.thing.size
        k = float(np.clip((n - b.n) / (b.n - a.n), 0, 1.5)) * .8
        return between(a.thing.aim, b.thing.aim, 1 + k), b.thing.size

    def _see(self, frame, aim, size, room=ROOM):
        """The best guess in a view there: (Sight, what it takes to remember it) or None"""
        look = self._look(aim, size, room)
        return self._judge(frame.n, look, frame.see(look), size)

    def _judge(self, n, look, picture, size):
        seen = self.nets.encode(picture)
        masks, good, there, notes = self.nets.follow(seen, self.memory.inputs())
        best = None
        for m, g, note in zip(masks, good, notes):
            t = _drawn(m, look, self.name, g)
            if t is None:
                continue
            fit = min(t.size / size, size / t.size)
            if best is None or g + .15 * fit > best[0]:
                best = g + .15 * fit, t, m, note
        if best is None or there[0] <= 0:
            return None
        _, t, m, note = best
        c = colours(picture, _full(m))
        return Sight(n, t, t.score, self.alike(c), float(there[0])), (seen, m, float(there[0]), note, c)

    def step(self, frame, search=True, places=None):
        """The thing in this frame, a Sight, or None while it is lost. search: look for it where it is. places: Things that may be it, instead of looking"""
        aim, size = self.expected(frame.n)
        found = None
        if not self.lost:
            found = self._see(frame, aim, size)
            for _ in range(2):                         # out of the view, or larger than thought: once more with all of it in view
                if not found or not (found[0].thing.cut or found[0].thing.size > 2 * size):
                    break
                size = min(max(size, found[0].thing.size) * 1.6, 100)
                found = self._see(frame, found[0].thing.aim, size)
            if found:                                  # the farther from where it should be, the surer it has to be: somebody else may stand there
                leap = apart(found[0].thing.aim, self.expected(frame.n)[0]) / max(self.last.thing.size, found[0].thing.size)
                if not self._fits(found[0], FAIR, .5) or found[0].there < min(6 * leap - 1, 5):
                    found = None
        if not found:
            found = self._search(frame, places=places) if search or places else None
        if not found:
            self.lost += 1
            return None
        sight, (seen, mask, there, note, c) = found
        if self.lost or apart(sight.thing.aim, self.last.thing.aim) > 0:
            self.before = None if self.lost else self.last
        self.last, self.lost = sight, 0
        if sight.good >= GOOD and sight.look > .6 and not sight.thing.cut:
            sure = sight.good > .8 and sight.look > .75 and abs(frame.n - self.sure) >= 3 * self.rate
            self.memory.add(frame.n, self.nets.remember(seen, mask, there), note, sure)
            if sure:
                self.sure, self.colours = frame.n, [self.colours[0], *self.colours[1:][-3:], c]
        return sight

    def _fits(self, s, good, look):
        gone = abs(s.n - self.last.n) / self.rate
        ratio = max(s.thing.size / self.last.thing.size, self.last.thing.size / s.thing.size)
        return s.good >= good and s.look >= look and ratio < 1.9 + .3 * min(gone, 5) \
            and min(apart(s.thing.aim, a) for a in (self.last.thing.aim, self.expected(s.n)[0])) <= self.reach(s.n)

    def reach(self, n):
        """How far the thing can have got, in degrees: what is near, and so looks large, can go farther"""
        size = self.last.thing.size
        return size + max(8., 1.5 * size) * (abs(n - self.last.n) / self.rate + .3)

    def _search(self, frame, most=9, places=None):
        """Look for it round where it was last seen"""
        if places is not None:
            size, reach = self.last.thing.size, self.reach(frame.n)
            return self._chosen(frame, [t for t in places if .4 < t.size / size < 2.5 and apart(t.aim, self.last.thing.aim) <= reach])
        aim, size, reach = self.last.thing.aim, self.last.thing.size, self.reach(frame.n)
        known = self.name in KNOWN
        fov = float(np.clip(size * 4, 20, 90) if known else np.clip(size / ROOM, 5, 125))
        looks = [Look(axes(a), fov, SIDE if known else EYE) for a in around(aim, reach, fov * .75, most)]
        places = []
        with ThreadPoolExecutor(3) as pool:
            for look, picture in zip(looks, pool.map(frame.see, looks)):
                if known:
                    for t in _things(self.nets, picture, look, .25):
                        if .4 < t.size / size < 2.5 and apart(t.aim, aim) <= reach and not any(same(t, o) for o in places):
                            t.look = self.alike(colours(picture, inside(t, look, SIDE)))
                            places.append(t)
                else:
                    found = self._judge(frame.n, look, picture, size)
                    if found and found[0].good >= FAIR and found[0].look > .6:
                        found[0].thing.look = found[0].look
                        places.append(found[0].thing)
        return self._chosen(frame, places)

    def _chosen(self, frame, places):
        """The one of these Things that is it, or None"""
        aim, size, fits = self.last.thing.aim, self.last.thing.size, []
        for t in places:
            if not hasattr(t, "look"):
                look = Look(axes(t.aim), float(np.clip(1.5 * t.size, 5, 125)), 256)
                t.look = self.alike(colours(frame.see(look), inside(t, look, 256)))
        for t in sorted((t for t in places if t.look > .55), key=lambda t: -t.look - t.score)[:3]:        # each in a view of its own
            found = self._see(frame, t.aim, t.size)
            if found and found[0].there > 4 and self._fits(found[0], GOOD, .6 if found[0].there > 5 else .68) and not found[0].thing.cut and max(common(found[0].thing, t)) > .5:
                fits.append(found)
        fits.sort(key=lambda f: -f[0].good - f[0].look)
        if len(fits) > 1 and not same(fits[0][0].thing, fits[1][0].thing) and sum((f.good + f.look) * k for f, k in ((fits[0][0], 1), (fits[1][0], -1))) < .06:
            near = sorted(fits[:2], key=lambda f: apart(f[0].thing.aim, aim))                          # two alike: only if one is where it was
            return near[0] if apart(near[0][0].thing.aim, aim) < size < apart(near[1][0].thing.aim, aim) else None
        return fits[0] if fits else None

    def alike(self, c):
        return max(alike(c, k) for k in self.colours)


def _full(mask):
    return cv2.resize(mask.astype(F), (EYE, EYE), interpolation=cv2.INTER_LINEAR) > 0


def around(aim, reach, step, most):
    """Directions that cover the circle of `reach` degrees round `aim`, nearest first"""
    a, out = axes(aim), [np.asarray(aim)]
    for r in np.arange(step, min(reach, 180) + step * .5, step):
        n = max(1, int(np.ceil(360 * math.sin(math.radians(min(r, 180))) / step)))
        for k in range(n):
            t = 2 * math.pi * k / n
            s = math.sin(math.radians(r))
            out.append(a @ np.array([s * math.cos(t), s * math.sin(t), -math.cos(math.radians(r))]))
        if len(out) >= most:
            break
    return out[:most]


# --- a whole stretch

@dataclass
class Track:
    """What came of following a thing. frames, sights: one per frame looked at, in order of time; None where it was lost"""
    name: str
    rate: float
    frames: list
    sights: list
    holder: bool = False
    score: float = 1.

    @property
    def lost(self):
        """Stretches in seconds, from the first frame without the thing to the first with it again, or the last one"""
        out = []
        for i, s in enumerate(self.sights):
            if s is None and (not i or self.sights[i - 1] is not None):
                out.append([self.frames[i], self.frames[i]])
            if s is not None and i and self.sights[i - 1] is None or s is None and i == len(self.sights) - 1:
                out[-1][1] = self.frames[i]
        return [(round(a / self.rate, 2), round(b / self.rate, 2)) for a, b in out]

    def object(self, thin=True, **about):
        """The objects.Object, with name, id or by as given"""
        return objects.of_looks(self.name, {n: s and s.thing for n, s in zip(self.frames, self.sights)}, self.rate, thin,
                                **{"holder": self.holder, "score": self.score, **about})


FINE = 5                                 # frames between two looks where the thing moves fast or is lost


def looks(clip, start=0., end=None, at=None):
    """(the frames to look at, how far apart they are at most). The keyframes are quick to decode, and enough for whoever walks; cameras with
    a keyframe every few seconds need more"""
    rate, last = float(clip.rate), clip.clip.frames - 1
    a, b = max(0, round(start * rate)), last if end is None else min(last, round(end * rate))
    if at is not None and not a <= round(at * rate) <= b:
        raise ValueError(f"the moment to start from, {at:g} s, is not between {a / rate:.2f} and {b / rate:.2f} s")
    if a > b:
        raise ValueError("the stretch ends before it begins")
    most = max(1, round(.7 * rate))
    out = sorted({n for n in clip.keys if a <= n <= b} | {a, b})
    return sorted({n for p, q in zip(out, out[1:]) for n in np.linspace(p, q, max(1, math.ceil((q - p) / most)) + 1).round().astype(int).tolist()} | {a, b}), most


class Holder:
    """Finds whoever holds the camera in one frame after the other: the person at its handle"""

    def __init__(self, nets, rate, thing=None):
        self.nets, self.rate, self.last, self.lost = nets, rate, thing, 0

    def step(self, frame):
        h, best = handle(frame), None
        looks_ = [Look(axes(h if abs(h[1]) < .98 else between(h, (0., 0., -1.), .1)), 130, SIDE)]
        if self.last:
            looks_.insert(0, Look(axes(self.last.aim), float(np.clip(1.7 * self.last.size, 70, 130)), SIDE))
        for look in looks_:
            for t in _things(self.nets, frame.see(look), look, .25):
                if (t.name == "person" and (holds(frame, t) or t.size > HUGE) or t.name in ANIMALS and holds(frame, t, 4)) and (best is None or t.score > best.score):
                    best = t
            if best and best.score > .5:
                break
        if best and best.cut:
            whole = closer(self.nets, frame, best, .25)
            best = whole if whole and whole.name in ("person", *ANIMALS) and holds(frame, whole) else best
        if not best:
            self.lost += 1
            return None
        best.name = "person"
        best.holder, self.last, self.lost = True, best, 0
        return Sight(frame.n, best, best.score)


def track(nets, clip, at, yaw=None, pitch=None, start=0., end=None, progress=None, stop=None, seen=None, thing=None):
    """Follow a Thing seen at the second `at`, or what is in the direction (yaw, pitch) then, from `start` to `end`. clip: a sphere.Clip.
    seen(second, Sight or None) is called for every frame looked at, first forwards from `at`, then backwards"""
    rate, n0 = float(clip.rate), round(at * float(clip.rate))
    looks_, most = looks(clip, start, end, at)
    first = clip.frame(n0)
    if thing is None:
        thing = pick(nets, first, yaw, pitch)
    if thing.name == "person" and holds(first, thing):
        thing.holder = True
    found, done, of = {}, 0, len(looks_)

    def look(follower, n, frame):
        nonlocal done
        if stop and stop():
            raise Stopped
        found[n] = follower.step(frame)
        if seen:
            seen(n / rate, found[n])
        return found[n]

    for way in (1, -1):
        if thing.holder:
            follower = Holder(nets, rate, thing)
            found[n0] = Sight(n0, thing, thing.score)
        else:
            follower = Follower(nets, first, thing, rate)
            found[n0], thing = follower.start, follower.start.thing
        if way == 1 and seen:
            seen(n0 / rate, found[n0])
        ahead = [n for n in looks_ if n > n0] if way == 1 else [n for n in looks_ if n < n0][::-1]
        before = n0
        for frame in clip.frames(ahead):
            held = not thing.holder and (follower.last, follower.before)
            if not look(follower, frame.n, frame) and follower.lost == 1 and held:          # it may only have been too quick: go there in small steps
                between_ = list(range(before + way * FINE, frame.n, way * FINE))
                follower.last, follower.before, follower.lost = *held, 0
                for f in clip.frames(between_):
                    if not look(follower, f.n, f) and follower.lost > 1:
                        break
                look(follower, frame.n, frame)
            before = frame.n
            done += 1
            if progress:
                progress(done, of)
    if len(found) > 3 and not thing.holder:                                        # where it turned or sped up in between
        order = sorted(n for n, s in found.items() if s)
        more = []
        for p, q, r, s in zip(order, order[1:], order[2:], order[3:]):
            if r - q >= 2 * FINE and s - p < 6 * most:
                v = [found[n].thing.aim for n in (p, q, r, s)]
                bend = max(apart(between(v[0], v[1], (r - p) / (q - p)), v[2]), apart(between(v[3], v[2], (s - q) / (s - r)), v[1]))
                if bend > max(3., .5 * found[q].thing.size):
                    more.append((q, (q + r) // 2, r))
        for (q, n, r), frame in zip(more, clip.frames([n for _, n, _ in more])):
            if stop and stop():
                raise Stopped
            got = _halfway(follower, frame, found[q], found[r])
            if got:
                found[n] = got
    order = sorted(found)
    return Track(thing.name, rate, order, [found[n] for n in order], thing.holder, thing.score)


def _halfway(follower, frame, before, after):
    """The thing in a frame between two Sights, or None"""
    follower.last, follower.before, follower.lost = before, None, 0
    k = (frame.n - before.n) / (after.n - before.n)
    got = follower._see(frame, between(before.thing.aim, after.thing.aim, k), before.thing.size ** (1 - k) * after.thing.size ** k)
    return got[0] if got and follower._fits(got[0], GOOD, .6) else None


# --- everybody

RING = 4.                                # seconds between two looks at the whole sphere
MOST = 12                                # things followed at a time


class _Way:
    """One thing of `everyone`"""

    def __init__(self, nets, frame, thing, rate):
        self.holder, self.kind, self.score, self.rings, self.doubts = thing.holder, thing.name, thing.score, 1, 0
        if self.holder:
            self.f, first = Holder(nets, rate, thing), Sight(frame.n, thing, thing.score)
        else:
            self.f = Follower(nets, frame, thing, rate)
            first = self.f.start
        self.first, self.sights, self.held = first, {frame.n: first}, (None, None)
        self.confirmed = frame.n
        self.back = [(frame.n, thing)]                 # from where to go back later, to see since when it is there

    def step(self, frame, **how):
        self.held = None if self.holder else (self.f.last, self.f.before)
        s = self.sights[frame.n] = self.f.step(frame, **({} if self.holder else how))
        return s

    def unsee(self, n):
        """That was not it"""
        self.sights[n] = None
        if not self.holder and self.held[0]:
            (self.f.last, self.f.before), self.f.lost = self.held, max(self.f.lost, 1)


def everyone(nets, clip, start=0., end=None, shapes=True, progress=None, stop=None):
    """Everybody and everything in a stretch, each with its whole path: Tracks, the clearest first"""
    rate = float(clip.rate)
    order, most = looks(clip, start, end)
    ways, last_ring = [], -1e9

    def check():
        if stop and stop():
            raise Stopped

    def settle(n, some):
        """Two that are on the same thing in a frame: the less sure one is wrong"""
        there = [w for w in some if w.sights.get(n)]
        for i, a in enumerate(there):
            for b in there[i + 1:]:
                x, y = a.sights[n], b.sights[n]
                if x and y and (same(x.thing, y.thing) or (a.holder or b.holder) and max(common(x.thing, y.thing)) > .7):
                    worth = lambda w: (w.holder, w.sights[n].good + w.sights[n].look + min(w.sights[n].there, 10) / 10)
                    (a if worth(a) < worth(b) else b).unsee(n)

    def mistakable(w, n):
        """Lost for long, and there are others who look like it: whoever turns up now may be any of them"""
        return n - w.f.last.n > 7.5 * rate and any(v is not w and not v.holder and v.kind == w.kind and alike(v.f.colours[0], w.f.colours[0]) > .8 for v in ways)

    for i, frame in enumerate(clip.frames(order)):
        check()
        whole = frame.n - last_ring >= RING * rate - 1 or i == len(order) - 1
        for w in ways:
            w.step(frame, **({} if w.holder else {"search": w.f.lost < 3 and not whole}))
        settle(frame.n, ways)
        if whole:
            last_ring = frame.n
            here = [w for w in ways if w.sights[frame.n]]
            new = find(nets, frame, shapes=shapes, stop=stop, known=[w.sights[frame.n].thing for w in here])
            for w in here:                             # does the finder see it there, too?
                if w.holder or w.kind not in KNOWN:
                    w.rings += 1
                    continue
                again = closer(nets, frame, w.sights[frame.n].thing, .15)
                s = w.sights[frame.n]
                if again and again.name in KNOWN:
                    w.rings, w.score, w.confirmed, w.doubts = w.rings + 1, max(w.score, again.score), frame.n, 0
                elif s.good >= GOOD and s.look >= .75 and s.there >= 5:                             # small, but the follower sees it well
                    w.confirmed, w.doubts = frame.n, 0
                else:
                    w.doubts += 1
                    if w.doubts > 1:                   # twice not: it went over to something else
                        for n in [n for n in w.sights if n > w.confirmed]:
                            w.sights[n] = None
                        w.f.last, w.f.before, w.f.lost, w.doubts = next((s for _, s in sorted(w.sights.items(), reverse=True) if s), w.first), None, 9, 0
            for w in [w for w in ways if not w.sights[frame.n] and not w.holder and not mistakable(w, frame.n)]:           # those that are lost first
                near = [t for t in new if not t.holder and (t.name in KNOWN) == (w.kind in KNOWN)]
                s = near and w.step(frame, places=near)
                if s:
                    w.rings += 1
                    w.back.append((frame.n, s.thing))
                    new = [t for t in new if not same(t, s.thing)]
            holder = next((w for w in ways if w.holder), None)
            for t in new:
                if t.holder and holder:
                    if not holder.sights[frame.n]:
                        holder.sights[frame.n], holder.f.last = Sight(frame.n, t, t.score), t
                elif t.holder or sum(not w.f.lost for w in ways) < MOST:
                    ways.append(_Way(nets, frame, t, rate))
            settle(frame.n, ways)
            ways = [w for w in ways if any(w.sights.values())]                                 # a new one that is on somebody known
        if progress:
            progress(5 * (i + 1), 6 * len(order))

    # Backwards, from the first look at each and from those that found it again
    legs = [[w, n, t, max((k for k, s in w.sights.items() if s and k < n), default=-1), None] for w in ways for n, t in w.back if n > order[0]]
    needed = sorted({n for n in order for _, last, _, first, _ in legs if first < n < last and last - n <= 2 * RING * rate} | {n for _, n, *_ in legs}, reverse=True)
    for i, frame in enumerate(clip.frames(needed)):
        check()
        n = frame.n
        for leg in list(legs):
            w, last, thing, first, f = leg
            if last == n:
                leg[4] = Holder(nets, rate, thing) if w.holder else Follower(nets, frame, thing, rate)
            elif first < n < last:
                s = f.step(frame) if w.holder else f.step(frame, search=f.lost < 3)
                taken = s and any((o := v.sights.get(n)) and same(o.thing, s.thing) for v in ways if v is not w)          # that one is followed already
                if s and not taken:
                    w.sights[n] = s
                if taken or not w.holder and f.lost > 3:
                    legs.remove(leg)
            elif n <= first:
                legs.remove(leg)
        if progress:
            progress(5 * len(order) + len(order) * (i + 1) // len(needed), 6 * len(order))
    if progress:
        progress(6 * len(order), 6 * len(order))
    out = []
    for w in ways:
        for n in order:
            w.sights.setdefault(n, None)
        times = sum(s is not None for s in w.sights.values())
        if w.holder or len(order) < 4 or times >= 3 and (w.rings > 1 or w.score > .7 and w.kind in KNOWN):          # a glimpse of something doubtful is not worth listing
            n = sorted(w.sights)
            out.append((w, times, Track(w.kind, rate, n, [w.sights[k] for k in n], w.holder, w.score)))
    return [t for w, times, t in sorted(out, key=lambda o: (o[0].kind not in KNOWN, not o[0].holder, -o[1] * o[0].score))]


# --- for the page and the command line: Objects in, Objects out

def suggest(nets, clip, at, shapes=True, known=(), stop=None):
    """What there is in one frame that is not among the known Objects"""
    n = round(at * float(clip.rate))
    things = find(nets, clip.frame(n), shapes=shapes, stop=stop)
    t = n / float(clip.rate)
    out = [Object(x.name, [(t, x)], [(t, t)], holder=x.holder, score=x.score) for x in things]
    return objects.name(objects.fresh(out, known), known)


def throughout(nets, clip, start=0., end=None, shapes=True, known=(), progress=None, stop=None):
    """What there is in a stretch, each with its whole path. What is one of the known Objects is only given if its path is longer now, under its own id and name"""
    return objects.name(objects.fresh([t.object() for t in everyone(nets, clip, start, end, shapes, progress, stop)], known), known)


def mark(nets, clip, at, clicks=(), box=None, was=None, known=()):
    """The Object somebody points at in one frame. clicks: all so far, [(yaw, pitch, whether that place belongs to it), ...]; box: the corners of one
    drawn round it, [(yaw, pitch), ...]; was: the Object from the clicks before this one, whose name and id stay"""
    frame = clip.frame(round(at * float(clip.rate)))
    t, time = outline(nets, frame, clicks, box, was and was.at(at)), round(at * float(clip.rate)) / float(clip.rate)
    t.holder = t.name == "person" and holds(frame, t)
    if was:
        return replace(was, sights=[(time, t)], seen=[(time, time)])
    return objects.name([Object(t.name, [(time, t)], [(time, time)], by="marked", holder=t.holder, score=t.score)], known)[0]


def follow(nets, clip, thing, at, start=0., end=None, progress=None, stop=None, seen=None):
    """An Object with its path from start to end, followed from where it is at the second `at`"""
    now = thing.at(at)
    if now is None:
        raise ValueError(f"{thing.name} is out of sight at {at:.2f} s")
    now = replace(now, name=thing.kind, holder=thing.holder)
    way = track(nets, clip, at, start=start, end=end, progress=progress, stop=stop, seen=seen, thing=now)
    return way.object(id=thing.id, name=thing.name, by=thing.by)


def finer(nets, clip, thing, start, end, every=4, progress=None, stop=None):
    """An Object with outlines every few frames from start to end, for a video that plays with them drawn in"""
    rate = float(clip.rate)
    have = {round(t * rate): x for t, x in thing.sights}
    wanted = [n for n in range(math.ceil(start * rate), math.floor(end * rate) + 1, every) if n not in have and any(a <= n / rate <= b for a, b in thing.seen)]
    order, more, follower = sorted(have), {}, None
    for i, frame in enumerate(clip.frames(wanted)):
        if stop and stop():
            raise Stopped
        p, q = max((n for n in order if n < frame.n), default=None), min((n for n in order if n > frame.n), default=None)
        if p is not None and q is not None and any(a <= p / rate and q / rate <= b for a, b in thing.seen):
            if thing.holder:
                s = Holder(nets, rate, have[p]).step(frame)
            else:
                follower = follower or Follower(nets, clip.frame(p), replace(have[p], name=thing.kind), rate)
                s = _halfway(follower, frame, Sight(p, have[p], 1.), Sight(q, have[q], 1.))
            if s:
                more[frame.n] = s.thing
        if progress:
            progress(i + 1, len(wanted))
    return replace(thing, sights=sorted([*thing.sights, *((n / rate, t) for n, t in more.items())], key=lambda s: s[0]))


def picture(clip, thing, at=None, size=160):
    """A small JPEG of an Object, by default from when it looks largest"""
    t, x = max(thing.sights, key=lambda s: s[1].size) if at is None else (at, thing.at(at))
    if x is None:
        raise ValueError(f"{thing.name} is out of sight at {at:.2f} s")
    return objects.picture(clip.frame(round(t * float(clip.rate))), x, size)
