"""Finding and following, without footage: a ball with a known way over a painted sphere, and networks that know it by its colour.
At the end the real networks, where they are."""
import dataclasses
import json
import math
from dataclasses import replace
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

import synthetic
from instant import between, cli, finder, objects, render, sphere, steer, track, view

F = np.float32
RATE, RED, PINK = 30., (220, 40, 40), (220, 40, 160)


class Frame:
    def __init__(self, n, balls):
        self.n, self.balls, self.turn = n, balls, np.eye(3)          # [(direction, radius in degrees, colour)]

    def see(self, look):
        y, x = np.mgrid[:look.size, :look.size] + .5
        rays = look.rays(x, y)
        out = np.repeat((95 + 40 * rays[..., :1]).astype(np.uint8), 3, -1)
        for v, r, colour in self.balls:
            out[rays @ v > math.cos(math.radians(r))] = colour
        return out


class World:
    """What track.track needs of a sphere.Clip. balls: from the second to the balls in sight"""

    def __init__(self, balls, seconds=10., every=20):
        self.balls, self.rate, self.clip = balls, RATE, SimpleNamespace(frames=round(seconds * RATE) + 1)
        self.keys, self.asked = list(range(0, self.clip.frames, every)), []

    def frames(self, numbers):
        for n in numbers:
            self.asked.append(n)
            yield Frame(n, self.balls(n / RATE))

    def frame(self, n):
        return next(self.frames([n]))


class Nets:
    """Reddish is a thing. named: whether the finder has a name for it. The follower takes what is nearest to the middle of the view"""

    def __init__(self, named=True):
        self.named = named

    @staticmethod
    def pieces(picture):
        a = picture.astype(int)
        n, label = cv2.connectedComponents((a[..., 0] - a[..., 1] > 100).astype(np.uint8))
        return [label == i for i in range(1, n) if (label == i).sum() > 12]

    def find(self, picture, floor=.1):
        out = []
        for m in self.pieces(picture) if self.named else ():
            y, x = np.nonzero(m)
            out.append(("boat", .9, np.array([x.min(), y.min(), x.max() + 1, y.max() + 1], F), finder.trace(m * 2. - 1, 1)))
        return out

    def encode(self, picture):
        return [picture]

    def mark(self, seen, points=(), box=None, before=None):
        found = self.pieces(seen[0])
        off = lambda m: np.hypot(*(np.mean(np.nonzero(m), 1) - finder.EYE / 2))
        if before is not None:                                      # what it was, with and without what the clicks say
            keep = [cv2.resize(m.astype(F), (128, 128), interpolation=cv2.INTER_AREA) > .5 for m in found]
            on = [any(m[int(y / 4), int(x / 4)] for x, y, yes in points if yes) or (m & (before > 0)).sum() > .5 * m.sum() for m in keep]
            no = [any(m[int(y / 4), int(x / 4)] for x, y, yes in points if not yes) for m in keep]
            mask = np.any([m for m, a, b in zip(keep, on, no) if a and not b] or [np.zeros((128, 128), bool)], 0) * 18. - 9
            return np.stack([mask] * 3), np.array([.9, .1, .1], F), np.array([5.], F), np.zeros((3, 256), F)
        m = min(found, key=off, default=None)
        mask = np.full((128, 128), -9, F) if m is None else cv2.resize(m.astype(F), (128, 128), interpolation=cv2.INTER_AREA) * 18 - 9
        return np.stack([mask] * 3), np.array([.9, .1, .1], F), np.array([-5. if m is None else 5.], F), np.zeros((3, 256), F)

    def follow(self, seen, memory):
        return self.mark(seen)

    def remember(self, seen, mask, there, marked=False):
        return np.zeros((4, 64), F)


def followed(way, named=True, seconds=10., at=5., radius=3., more=lambda t: [], **k):
    """The Track of a ball that is in the direction way(t), or out of sight when that is None"""
    def balls(t):
        w = way(t)
        return ([] if w is None else [(sphere.direction(*w), radius, RED)]) + more(t)
    world = World(balls, seconds)
    got = track.track(Nets(named), world, at, *way(at), **k)
    for n, s in zip(got.frames, got.sights):
        if s:
            assert way(n / RATE) is not None, f"seen at {n / RATE:.2f} s, where there is nothing"
            assert sphere.apart(s.thing.aim, sphere.direction(*way(n / RATE))) < .5, f"beside it at {n / RATE:.2f} s"
            assert abs(s.thing.size - 2 * radius) < .15 * 2 * radius
    return got, world


# --- directions

def test_directions_are_the_view_s():
    for yaw, pitch in ((0, 0), (90, 0), (-58, -8), (179, 60), (10, 90)):
        middle = view.rotation(view.View(yaw, pitch)) @ (0, 0, -1)
        np.testing.assert_allclose(sphere.direction(yaw, pitch), middle, atol=1e-9)
        look = sphere.Look(sphere.axes(middle), 70, 100)
        np.testing.assert_allclose(look.axes @ (0, 0, -1), middle, atol=1e-9)
        if pitch < 90:
            np.testing.assert_allclose(look.axes, view.rotation(view.View(yaw, pitch)), atol=1e-9)
            assert sphere.angles(middle) == pytest.approx((yaw, pitch))
    x, y = np.array([3., 80, 50]), np.array([9., 40, 99])
    np.testing.assert_allclose(look.places(look.rays(x, y))[:2], (x, y), atol=1e-9)


def test_apart_and_between():
    assert sphere.apart(sphere.direction(179, 0), sphere.direction(-179, 0)) == pytest.approx(2)
    assert sphere.apart(sphere.direction(0, 80), sphere.direction(180, 80)) == pytest.approx(20)
    np.testing.assert_allclose(sphere.between(sphere.direction(170, 0), sphere.direction(-170, 0), 1.5), sphere.direction(-160, 0), atol=1e-9)


@pytest.mark.parametrize("yaw, pitch", [(0, 0), (180, 0), (30, 88), (-100, -80)])
def test_extent(yaw, pitch):
    a = np.linspace(0, 2 * math.pi, 40, endpoint=False)
    r = math.tan(math.radians(5))
    line = sphere.unit(np.stack([r * np.cos(a), r * np.sin(a), -np.ones(40)], -1) @ sphere.axes(sphere.direction(yaw, pitch)).T)
    aim, w, h = objects.extent(line)
    assert sphere.apart(aim, sphere.direction(yaw, pitch)) < .1
    assert (w, h) == pytest.approx((10, 10), abs=.1)


def test_views_leave_no_gap():
    looks = [sphere.Look(sphere.axes(sphere.direction(y, p)), f, 640) for y, p, f in track.ring(False)]
    v = sphere.unit(np.random.default_rng(0).normal(size=(4000, 3)))
    inside = np.zeros(len(v), bool)
    for l in looks:
        x, y, front = l.places(v)
        inside |= front & (x > 0) & (x < 640) & (y > 0) & (y < 640)
    assert inside.all()


# --- finding

def test_find_everywhere():
    where = [(0, 0), (180, 0), (-22, 3), (50, 88), (-120, -86), (100, -40), (157.5, 30)]
    found = track.find(Nets(), Frame(0, [(sphere.direction(*w), 4, RED) for w in where]))
    assert len(found) == len(where)                                  # each once, though several views show it
    for w in where:
        t = min(found, key=lambda t: sphere.apart(t.aim, sphere.direction(*w)))
        assert sphere.apart(t.aim, sphere.direction(*w)) < .3 and t.width == pytest.approx(8, abs=.6)


def test_find_can_be_stopped():
    with pytest.raises(track.Stopped):
        track.find(Nets(), Frame(0, []), stop=lambda: True)


EARTH = (200, 140, 90)


@pytest.mark.parametrize("ground, inside, head, answer", [
    (EARTH, (70, 49, 32), None, True),                               # the ground, darker by one factor
    (EARTH, (60, 50, 58), None, True),                               # what only the blue sky lights
    (EARTH, (32, 32, 32), None, False),                              # black clothes
    (EARTH, (70, 49, 32), (190, 150, 130), False),                   # brown ones, and a face
    (EARTH, (150, 105, 68), None, False),                            # hardly darker
    ((60, 42, 27), (21, 15, 9), None, False),                        # that ground is in the shade itself
    ((150, 150, 150), (52, 52, 52), None, False)],                   # on grey nobody can tell
    ids=["shadow", "blue shadow", "black", "face", "pale", "shade", "grey"])
def test_shadow_or_person(ground, inside, head, answer):
    assert track.shadow(*on(ground, inside, head)) is answer


@pytest.mark.parametrize("ground, inside, like, answer, asked", [
    ((150, 150, 150), (52, 52, 52), 9., True, 1),
    ((150, 150, 150), (52, 52, 52), -9., False, 1),
    ((150, 150, 150), (52, 52, 52), None, False, 1),                 # the network is not there
    (EARTH, (70, 49, 32), -9., True, 0),                             # the colours have told already
    (EARTH, (150, 105, 68), 9., False, 0)],                          # hardly darker: no shadow, whatever it looks like
    ids=["like one", "unlike", "no network", "by colour", "pale"])
def test_where_colours_do_not_tell_the_network_is_asked(ground, inside, like, answer, asked):
    seen = []
    nets = SimpleNamespace(like_shadow=lambda picture: seen.append(picture) or like)
    assert track.shadow(*on(ground, inside), nets) is answer
    assert len(seen) == asked
    for picture in seen:
        h, w, _ = picture.shape
        assert h == w and (picture[h // 2, w // 2] == inside).all() and (picture[2, 2] == ground).all()
        assert .75 < (picture[h // 2] == inside).all(-1).mean() < .85              # it fills four fifths


@pytest.mark.parametrize("size", [5, 40, 110, 200])
def test_the_picture_for_that_network_stays_small(size):
    """also of what fills a view and goes round behind it"""
    a, r = np.linspace(0, 2 * math.pi, 40, endpoint=False), math.radians(size / 2)
    line = np.stack([math.sin(r) * np.cos(a), math.sin(r) * np.sin(a), np.full(40, -math.cos(r))], -1) @ sphere.axes(sphere.direction(20, -30)).T
    thing = objects.Thing("person", .8, line)
    h, w, _ = track._near(Frame(0, []), thing).shape
    assert h == w and 100 < h <= 802


def on(ground, inside, head=None):
    """A frame with a round thing of 10 degrees on ground of one colour, and that thing"""
    aim, above = sphere.direction(20, -30), sphere.direction(20, -26.5)

    class Ground(Frame):
        def see(self, look):
            y, x = np.mgrid[:look.size, :look.size] + .5
            rays = look.rays(x, y)
            out = np.full((look.size, look.size, 3), ground, np.uint8)
            out[rays @ aim > math.cos(math.radians(5))] = inside
            if head:
                out[rays @ above > math.cos(math.radians(2.2))] = head
            return out
    a = np.linspace(0, 2 * math.pi, 40, endpoint=False)
    r = math.tan(math.radians(5))
    line = sphere.unit(np.stack([r * np.cos(a), r * np.sin(a), -np.ones(40)], -1) @ sphere.axes(aim).T)
    return Ground(0, []), objects.Thing("person", .8, line)


def test_shadows_are_not_found(monkeypatch):
    where = [(0, -30), (90, -30)]
    frame = Frame(0, [(sphere.direction(*w), 4, RED) for w in where])
    find = Nets().find
    nets = SimpleNamespace(find=lambda *a: [("person", *f[1:]) for f in find(*a)])
    assert len(track.find(nets, frame)) == 2
    monkeypatch.setattr(track, "shadow", lambda frame, t, nets: sphere.apart(t.aim, sphere.direction(*where[1])) < 5)
    left, = track.find(nets, frame)
    assert sphere.apart(left.aim, sphere.direction(*where[0])) < 1


# --- following

@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("way", [lambda t: (8 * t, 4 * math.sin(t)), lambda t: (150 + 9 * t, -10), lambda t: (20, 60 + 5.9 * t) if t < 5 else (200, 120 - 5.9 * t), lambda t: (40 * t, -80)],
                         ids=["ahead", "back seam", "over the pole", "round the pole"])
def test_followed(way, named):
    got, _ = followed(way, named)
    assert not got.lost and got.frames[0] == 0 and got.frames[-1] == 300


def test_lost_and_found_again():
    hidden = lambda t: None if 4 < t < 7 else (10 * t, 0)            # comes out 30 degrees farther
    got, _ = followed(hidden, at=2)
    assert len(got.lost) == 1 and 4 <= got.lost[0][0] <= 4.7 and 7 <= got.lost[0][1] <= 7.7


def test_gone_for_good():
    got, _ = followed(lambda t: (0, 0) if t < 6 else None, at=1)
    assert got.lost == [(pytest.approx(6., abs=.7), 10.)]


def test_not_another_one():
    """When it is gone, what is like it but of another colour does not count"""
    got, _ = followed(lambda t: (5 * t, 0) if t < 5 else None, at=1, more=lambda t: [(sphere.direction(40, 0), 3, PINK)])
    assert got.lost == [(pytest.approx(5., abs=.7), 10.)]


def test_too_quick_for_keyframes():
    """40 degrees a second: at the next keyframe it is out of the view, at every fifth frame it is not"""
    got, world = followed(lambda t: (40 * max(0, t - 5), 0), at=4, seconds=8)
    assert sum(s is not None for s in got.sights) > .8 * len(got.sights)
    assert any(n % 20 for n in world.asked)


def test_stretch_progress_and_stop():
    seen, told = [], []
    got, world = followed(lambda t: (3 * t, 0), start=2, end=6, progress=lambda n, of: told.append((n, of)), seen=lambda t, s: seen.append(t))
    assert got.frames[0] == 60 and got.frames[-1] == 180 and min(world.asked) >= 60 and max(world.asked) <= 180
    assert told[-1][0] == told[-1][1] and sorted(seen) == [n / RATE for n in got.frames]
    with pytest.raises(track.Stopped):
        followed(lambda t: (0, 0), stop=lambda: True)
    with pytest.raises(ValueError, match="not between"):
        followed(lambda t: (0, 0), at=9, end=6)


def test_nothing_there():
    with pytest.raises(ValueError, match="nothing stands out"):
        track.track(Nets(), World(lambda t: []), 1, 0, 0)


# --- keyframes

T = np.arange(0, 20.01, 2 / 3)


def path(yaw, pitch, noise=.4, **k):
    """(the keys, the camera's yaw and pitch 30 times a second, how far off the thing is)"""
    r = np.random.default_rng(3)
    aims = sphere.direction(yaw(T) + r.normal(0, noise, len(T)), pitch(T) + r.normal(0, noise, len(T)))
    keys = steer.keys(T, aims, [(4, 12)] * len(T), 0, 20, **k)
    move, t = view.path(json.loads(json.dumps(keys))), np.arange(0, 20, 1 / 30)
    y, p = np.array([(move.at(x).yaw, move.at(x).pitch) for x in t]).T
    return keys, y, p, sphere.apart(sphere.direction(y, p), sphere.direction(yaw(t), pitch(t)))


def test_keys_are_few_and_calm():
    keys, y, _, off = path(lambda t: 20 * np.sin(t / 5), lambda t: 0 * t)
    assert len(keys) < 9 and off.max() < 3
    assert abs(np.diff(y, 2)).max() * 900 < 60                       # degrees a second, a second: the noise alone would be 1000


def test_keys_cross_the_seam():
    _, y, _, off = path(lambda t: 100 + 10 * t, lambda t: 0 * t)
    assert off.max() < 4 and np.diff(y).min() > -.05 and y[-1] > 290


def test_keys_over_the_pole():
    _, y, p, off = path(lambda t: np.where(t < 10, 20, 200), lambda t: -90 + 4 * abs(t - 10))
    assert off.max() < 8 and abs(np.diff(y)).max() * 30 < 90 and p.min() >= -90


def test_keys_stay_within():
    way = lambda t: np.where(t < 10, 0, np.minimum((t - 10) * 60, 90)), lambda t: 0 * t
    assert path(*way, noise=0, calm=3, within=5, near=1)[3].max() < path(*way, noise=0, calm=3, within=90, near=1)[3].max()


def test_keys_fill():
    keys = path(lambda t: 0 * t, lambda t: 0 * t, fill=.3)[0]
    half = math.degrees(math.atan(math.tan(math.radians(6)) / .3))
    assert keys[0]["fov"] == pytest.approx(2 * half, abs=.2)


def test_one_moment():
    assert steer.keys([1.], sphere.direction(10, 5)[None], [(3, 3)], 1, 1) == [{"time": 1., "yaw": 10., "pitch": 5., "move": "smooth"}]


# --- objects

def test_marking():
    """A click finds the thing, a second adds what is missing, one that says no takes it away again, a box does the same as a click"""
    world = World(lambda t: [(sphere.direction(178, 5), 4, RED), (sphere.direction(-168, 5), 3, RED)])
    one = track.mark(Nets(False), world, 1, [(178, 5, True)])
    assert one.name == "Shape 1" and one.by == "marked" and one.sights[0][1].size == pytest.approx(8, abs=.5) and not one.sights[0][1].more
    two = track.mark(Nets(False), world, 1, [(178, 5, True), (-168, 5, True)], was=one)
    assert two.id == one.id and len(two.sights[0][1].more) == 1 and two.sights[0][1].width == pytest.approx(21, abs=1)
    back = track.mark(Nets(False), world, 1, [(178, 5, True), (-168, 5, True), (-168, 5, False)], was=two)
    assert not back.sights[0][1].more and back.sights[0][1].size == pytest.approx(8, abs=.5)
    box = track.mark(Nets(), world, 1, box=[(172, 11), (-176, 11), (-176, -1), (172, -1)])
    assert box.kind == "boat" and box.name == "Boat 1" and sphere.apart(box.sights[0][1].aim, sphere.direction(178, 5)) < .3
    with pytest.raises(ValueError, match="nothing"):
        track.mark(Nets(False), world, 1, [(60, 5, True)])


def test_suggest_leaves_out_what_is_known():
    world = World(lambda t: [(sphere.direction(178, 5), 4, RED), (sphere.direction(50, -80), 5, RED)])
    found = track.suggest(Nets(), world, 1)
    assert sorted(o.name for o in found) == ["Boat 1", "Boat 2"]
    left = track.suggest(Nets(), world, 1, known=found[:1])
    assert len(left) == 1 and left[0].name not in (found[0].name,) and sphere.apart(left[0].sights[0][1].aim, found[1].sights[0][1].aim) < 1


def ways(t):
    """Three: one walks round the back and over the seam; one is hidden from 3 to 6 s and comes out elsewhere; one comes at 5.3 s"""
    out = [(sphere.direction(150 + 8 * t, -5), 4, RED)]
    if not 3 < t < 6:
        out.append((sphere.direction(0 if t < 4 else 25, 0), 5, RED))
    if t > 5.3:
        out.append((sphere.direction(-60, 30 + 2 * t), 3, PINK))
    return out


@pytest.fixture(scope="module")
def everyone():
    done = []
    return track.throughout(Nets(), World(ways, 14), progress=lambda i, of: done.append(i / of)), done


def test_everyone(everyone):
    found, done = everyone
    assert len(found) == 3 and done == sorted(done) and done[-1] == 1
    for t in np.arange(0, 14.01, .5):
        want, got = ways(t), objects.at(found, t)
        if min(abs(t - e) for e in (3, 6, 5.3)) > .7:
            assert len(want) == len(got), t
        for g in got:
            assert min(sphere.apart(sphere.direction(g["yaw"], g["pitch"]), w[0]) for w in want) < 1 or min(abs(t - e) for e in (3, 6, 5.3)) < .7
    hidden = next(o for o in found if len(o.seen) == 2)
    assert hidden.seen[0][1] < 3.4 and hidden.seen[1][0] > 5.6
    late = next(o for o in found if o.seen[0][0] > 4)
    assert late.seen[0][0] < 6                                      # seen at the look round at 8 s, and followed back
    with pytest.raises(track.Stopped):
        track.throughout(Nets(), World(ways, 14), stop=lambda: True)


def test_the_file(tmp_path, everyone):
    found = everyone[0]
    looked = {"flowstate": True, "lock": False, "accessory": None, "plain": False}
    objects.save(tmp_path / "a.objects.json", found, "a.insv", looked)
    again, clip, how = objects.load(tmp_path / "a.objects.json")
    assert clip == "a.insv" and how == looked
    for t in (0, 2.9, 4.5, 6.1, 9.77, 14):
        a, b = objects.at(found, t), objects.at(again, t)
        assert [x["id"] for x in a] == [x["id"] for x in b]
        for x, y in zip(a, b):
            assert sphere.apart(sphere.direction(x["yaw"], x["pitch"]), sphere.direction(y["yaw"], y["pitch"])) < .05
    assert (tmp_path / "a.objects.json").stat().st_size < 60000
    for bad in ("", "[]", '{"version": 1, "clip": "a", "looked": {}, "objects": [{"id": 1}]}', '{"version": 9}'):
        (tmp_path / "bad").write_text(bad)
        with pytest.raises(ValueError):
            objects.load(tmp_path / "bad")


def disc(yaw, pitch, r, n=24):
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    k = math.tan(math.radians(r))
    return sphere.unit(np.stack([k * np.cos(a), k * np.sin(a), -np.ones(n)], -1) @ sphere.axes(sphere.direction(yaw, pitch)).T)


def test_between_two_sights():
    o = objects.Object("boat", [(1., objects.Thing("boat", 1, disc(170, 0, 2))), (2., objects.Thing("boat", 1, disc(-170, 0, 4))), (5., objects.Thing("boat", 1, disc(0, 85, 3)))], [(.8, 2.2), (4.9, 5.)])
    half = o.at(1.5)
    assert sphere.apart(half.aim, sphere.direction(180, 0)) < .01 and half.size == pytest.approx(math.sqrt(32), rel=.01)
    assert o.at(.9).size == pytest.approx(4, rel=.01) and o.at(.7) is None and o.at(3) is None and o.at(4.95) is not None
    over = objects.Object("boat", [(0., objects.Thing("boat", 1, disc(0, 80, 2))), (1., objects.Thing("boat", 1, disc(180, 80, 2)))], [(0, 1)]).at(.5)
    assert over.aim[1] > .9999 and np.allclose(sphere.apart(over.outline, (0, 1, 0)), 2, atol=.02)


@pytest.mark.parametrize("v", [view.View(20, -10, 0, 70), view.View(150, 30, 25, 100), view.View(20, -10, 0, 60, 1.), view.View(10, 0, 0, 80, .6, True)])
def test_box_in_a_view(v):
    """Where the picture of kernels/view.cl has the thing"""
    size, aim = (640, 360), view.rotation(v) @ sphere.direction(12, 6)
    thing = objects.Thing("boat", 1, disc(*sphere.angles(aim), 4, 90))
    x0, y0, x1, y1 = objects.box(v, size, thing)
    panini, hx, hy = view.scale(v, size)
    x, y = np.meshgrid(((np.arange(size[0]) + .5) / size[0] * 2 - 1) * hx, (1 - (np.arange(size[1]) + .5) / size[1] * 2) * hy)
    d = v.distance
    if panini:
        k = x * x / (d + 1) ** 2
        co = (np.sqrt(1 + k * (1 - d * d)) - k * d) / (k + 1)
        t = (d + co) / (d + 1)
        rays = np.stack([x * t, y * t, -co], -1)
    else:
        a = x * x + y * y + 1
        t = (d + np.sqrt(np.maximum(d * d - a * (d * d - 1), 0))) / a
        rays = np.stack([x * t, y * t, d - t], -1)
    on = sphere.apart(sphere.unit(rays @ view.rotation(v).T), aim) < 4
    rows, columns = np.nonzero(on.any(1))[0], np.nonzero(on.any(0))[0]
    np.testing.assert_allclose((x0, y0, x1, y1), (columns[0], rows[0], columns[-1] + 1, rows[-1] + 1), atol=1.6)
    assert objects.box(replace(v, yaw=v.yaw + 180, pitch=-v.pitch, distance=0., panini=False), size, thing) is None


def test_keep_it_where_it_is():
    """The thing stays at its place in the picture, or comes to the middle"""
    o = objects.Object("boat", [(t, objects.Thing("boat", 1, disc(170 + 4 * t, 10, 2))) for t in np.arange(0, 10.1, .5)], [(0, 10)])
    v = view.View(150, 0, 0, 90)
    where = lambda view_, t: (o.at(t).aim @ view.rotation(view_))
    kept, middle = view.path(o.keys(keep=(0., v))), view.path(o.keys())
    for t in (0, 3.3, 10):
        assert sphere.apart(where(kept.at(t), t), where(v, 0)) < 2
        assert sphere.apart(where(middle.at(t), t), (0, 0, -1)) < 2
    aim = o.aim(2.5)
    assert aim["yaw"] % 360 == pytest.approx(180, abs=.1) and aim["pitch"] == pytest.approx(10, abs=.1)


def test_drawn():
    """A box over the seam is on both sides of the panorama"""
    out = objects.drawn(np.zeros((256, 512, 3), np.uint8), [("Boat 1", objects.Thing("boat", 1, disc(179, 0, 8)))])
    assert out[:, :12].any() and out[:, -12:].any() and not out[:, 200:300].any()


# --- a real decoder, and the real networks

@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    return render.Clip.open(synthetic.make(tmp_path_factory.mktemp("clip") / "a.insv"))


def test_directions_of_a_clip(clip):
    """The marks of a shaking camera are where they belong, in any order of frames"""
    c = sphere.Clip(clip)
    for f in c.frames([15, 3, 4]):
        for name in ("red", "magenta", "yellow", "blue", "white"):
            lon, lat, colour = synthetic.MARKS[name]
            look = sphere.Look(sphere.axes(sphere.direction(lon, lat)), 20, 200)
            y, x = np.nonzero(np.linalg.norm(f.see(look).astype(float) - colour, axis=-1) < 60)
            assert len(x) > 100, name
            assert sphere.apart(look.rays(x.mean() + .5, y.mean() + .5), sphere.direction(lon, lat)) < .5, name


def test_messages(clip, monkeypatch, tmp_path):
    monkeypatch.setenv("INSTANT_MODELS", str(tmp_path))
    with pytest.raises(SystemExit, match="tools/track/models.py|--extra track"):
        cli.main(["find", str(clip.path)])


@pytest.mark.skipif(bool(finder.missing()), reason=finder.missing())
def test_networks(clip, tmp_path, capsys):
    out = tmp_path / "keys.json"
    cli.main(["track", str(clip.path), "--at", ".3", "--yaw", "170", "--pitch", "20", "-o", str(out)])         # a disc the finder has no name for, behind
    for k in json.loads(out.read_text()):
        assert sphere.apart(sphere.direction(k["yaw"], k["pitch"]), sphere.direction(170, 20)) < 1.5
    assert "lost" not in capsys.readouterr().err


def test_what_is_believed_of_the_names():
    class Says(Nets):
        def __init__(self, *said):
            super().__init__()
            self.said = said

        def find(self, picture, floor=.1):
            return [(n, s, b, o) for _, _, b, o in super().find(picture) for n, s in self.said]

    ball = lambda pitch, r: Frame(0, [(sphere.direction(20, pitch), r, (240, 40, 40))])
    assert [t.name for t in track.find(Says(("person", .8)), ball(0, 4))] == ["person"]
    assert not track.find(Says(("whale", .55), ("rock in the sea", .27)), ball(0, 4))                      # nearly as much a rock
    assert not track.find(Says(("car", .45)), ball(0, 4))                                                  # not sure enough for what is no person
    from_above, = track.find(Says(("kite", .85)), Frame(0, [((0, -1, 0), 20, (240, 40, 40))]))             # a helmet over the camera's handle
    assert from_above.name == "person" and from_above.holder


def moving(start, end, speed=5., by="found", name="Person 6", step=.5, **about):
    """Somebody who walks round, 10 degrees tall"""
    at = lambda t: objects.Thing("person", .8, sphere.unit(sphere.direction(speed * t + np.array([-2, 2, 2, -2]), np.array([5, 5, -5, -5]))))
    times = np.arange(start, end + 1e-6, step)
    return objects.Object("person", [(float(t), at(t)) for t in times], [(float(start), float(end))], name=name, by=by, **about)


def test_one_thing_is_in_the_list_once():
    alone, red = moving(5.7, 5.7), moving(3, 14, name="Red helmet", by="marked")
    (o,), ids = objects.put([alone], [red])                              # found in one frame, then marked and followed
    assert (o.name, o.id, o.seen) == ("Red helmet", red.id, [(3, 14)]) and ids == {red.id: red.id}
    (o,), ids = objects.put([red], [alone])                              # the other way round
    assert (o.name, o.id, len(o.sights)) == ("Red helmet", red.id, len(red.sights)) and ids == {alone.id: red.id}
    assert not objects.fresh([alone], [red]) and not objects.fresh([moving(4, 9)], [red])

    longer, = objects.name(objects.fresh([moving(0, 20)], [red]), [red])                    # the longer path, the name somebody gave
    assert (longer.name, longer.id, longer.seen) == ("Red helmet", red.id, [(0, 20)])
    (o,), _ = objects.put([red], [longer])
    assert o.seen == [(0, 20)] and o.name == "Red helmet"
    o = objects.joined(red, moving(10, 18, name="Person 1"))                                # each has a part
    assert o.seen == [(3, 18)] and [t for t, _ in o.sights] == sorted({t for t, _ in o.sights}) and o.sights[-1][0] == 18

    others = [moving(3, 14, speed=-5, name="Person 1"), moving(3, 14, name="Somebody")]
    assert len(objects.put([red], others)[0]) == 3                       # elsewhere, and two that were both given a name


def test_an_outline_drawn_anew_leaves_the_path():
    red = moving(3, 14, name="Red helmet")
    again = dataclasses.replace(moving(7, 7, by="marked"), id=red.id)
    again.sights[0][1].score = .33
    (o,), _ = objects.put([red], [again])
    assert o.seen == [(3, 14)] and len(o.sights) == len(red.sights) and dict(o.sights)[7].score == .33 and o.name == "Red helmet"


class Painted:
    """What between.fill needs of the small copy: a disc that speeds up and grows over a speckled sphere, from the back over the seam"""
    way = staticmethod(lambda n: (sphere.direction(172 + 14 * (n / 20) ** 2, 5 + 3 * math.sin(n / 5)), 3 + 2 * n / 20))

    def __init__(self):
        self.speckles = np.random.default_rng(1).integers(40, 160, (180, 360)).astype(F)

    def load(self, a, b):
        return b <= 20

    def see(self, n, look):
        y, x = np.mgrid[:look.size, :look.size] + .5
        rays, (aim, r) = look.rays(x, y), self.way(n)
        yaw, pitch = sphere.angles(rays)
        ground = cv2.remap(self.speckles, ((yaw + 180) % 360).astype(F), (pitch + 90).astype(F), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        own = rays @ sphere.axes(aim)
        return np.where(sphere.apart(rays, aim) < r, 190 + 50 * np.sin(60 * own[..., 0]) * np.sin(60 * own[..., 1]), ground).astype(np.uint8)


def overlap(a, b):
    look = sphere.Look(sphere.axes(b.aim), 2 * b.size, 128)
    p, q = objects.inside(a, look, 128), objects.inside(b, look, 128)
    return (p & q).sum() / (p | q).sum()


def test_outlines_between_two_looks():
    """They stay on a thing that moves unevenly, better than what is carried along; a gap in which it is out of sight stays empty"""
    truth = lambda n: objects.Thing("boat", 1, disc(*sphere.angles(Painted.way(n)[0]), Painted.way(n)[1], 40))
    made = between.fill(Painted(), 0, truth(0), 20, truth(20))
    assert sorted(made) == list(range(1, 20))
    carried = objects.Object("boat", [(0., truth(0)), (20 / RATE, truth(20))], [(0., 20 / RATE)])
    ours, before = ([overlap(at(n), truth(n)) for n in range(1, 20)] for at in (made.get, lambda n: carried.at(n / RATE)))
    assert min(ours) > .85 and np.median(ours) > .9 and min(before) < .7
    assert between.fill(Painted(), 5, truth(5), 25, truth(25)) == {}                                                         # the small copy ends before
    with pytest.raises(InterruptedError):
        between.fill(Painted(), 0, truth(0), 20, truth(20), stop=lambda: True)
    o = objects.Object("boat", [(n / RATE, truth(n)) for n in (0, 20, 40, 60, 80)], [(0., 40 / RATE), (60 / RATE, 80 / RATE)])
    assert [(a, b) for _, a, _, b, _ in between.gaps([o], RATE, 0, 3, 1)] == [(20, 40), (60, 80), (0, 20)]                 # none from 40 to 60, and the playhead's first
    told = between.told({1: truth(1)}, 0, 3)
    assert told["to"] == 3 and told["frames"][1] is None and np.allclose(np.reshape(told["frames"][0][0], (-1, 2)) / 100, np.stack(sphere.angles(truth(1).outline), -1), atol=.006)
