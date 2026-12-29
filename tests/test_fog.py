"""Our own fog removal on made-up lenses: a veil laid over made-up pictures must come off, clear lenses stay, and a scene that is grey by itself is no fog"""
import functools
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

import synthetic
from instant import cli, fog, render

SIDE, FULL, MOMENTS = 360, 2880, 26
RATE = "30/1"



@functools.lru_cache
def noise(seed, size):
    a = np.random.default_rng((seed, size)).random((size, size), np.float32)
    return cv2.resize(cv2.GaussianBlur(a, (0, 0), 1), (2 * SIDE, 2 * SIDE), interpolation=cv2.INTER_CUBIC)


def scene(n, seed=1, still=False):
    """Linear RGB of a lens that moves over a dark, leafy ground under a bright sky, black outside its circle"""
    leaves = np.clip((noise(seed, 180) - .5) * 3 + (noise(seed, 20) - .5) * 2.5 + .15, 0, 1)
    x = 0 if still else n * 23 % (SIDE // 2)
    ground = leaves[x:x + SIDE, x // 2:x // 2 + SIDE, None] * np.array([.30, .36, .16], np.float32)
    y, z = np.mgrid[:SIDE, :SIDE]
    sky = np.clip((SIDE * .42 + 10 * np.sin(z / 30 + n) - y) / 3, 0, 1)[..., None]
    a = ground * (1 - sky) + sky * np.array([.95, .97, 1.], np.float32)
    return a.astype(np.float32) * (np.hypot(y - SIDE / 2, z - SIDE / 2) < .98 * SIDE / 2)[..., None]


def patch():
    """The share of the light that the fog adds: a smooth place on the lens"""
    y, x = np.mgrid[:SIDE, :SIDE] / SIDE
    return (.2 * np.exp(-(((x - .4) / .16) ** 2 + ((y - .62) / .14) ** 2) ** 2)).astype(np.float32)


def fogged(a, share):
    return np.clip(a + (share * cv2.GaussianBlur(fog._luma(a), (0, 0), .139 * SIDE, borderType=cv2.BORDER_CONSTANT))[..., None], 0, 1)


def measured(share=0., **how):
    small = lambda a: (cv2.resize(a, (fog.SMALL,) * 2, interpolation=cv2.INTER_AREA) ** (1 / 2.2) * 255).round().astype(np.uint8)
    return fog.share(np.stack([fog.look(small(fogged(scene(n, **how), share))) for n in range(MOMENTS)]))


def planes(a, ten, full):
    """[y, u, v] of twice the same lens"""
    top, low, ys, cs = (1023, 64, 876, 896) if ten else (255, 16, 219, 224)
    if full:
        low, ys, cs = 0, top, top
    a = cv2.resize(a.astype(np.float32), (FULL, FULL), interpolation=cv2.INTER_LINEAR)
    c = a ** (1 / 2.2)
    y = fog._luma(c)
    half = lambda p: cv2.resize(p, (FULL // 2,) * 2, interpolation=cv2.INTER_AREA)
    codes = y * ys + low, half((c[..., 2] - y) / 1.8556) * cs + (top + 1) // 2, half((c[..., 0] - y) / 1.5748) * cs + (top + 1) // 2
    return [np.stack([p.round().clip(0, top)] * 2).astype(np.uint16 if ten else np.uint8) for p in codes]


@pytest.fixture(scope="module")
def share():
    return measured(patch())


def made(share, ten=False, full=True, strength=100):
    clip = SimpleNamespace(rate=RATE, ten_bit=ten, full_range=full)
    return fog.Fog(clip, {(k, i): share if i == 0 else None for k in (0, 1) for i in (0, 1)}, strength)


def test_finds_the_place(share):
    got = cv2.resize(share, (SIDE, SIDE), interpolation=cv2.INTER_LINEAR)
    assert got[patch() > .16].min() > .045 and got[patch() < .001].max() < .02


@pytest.mark.parametrize("how", ({}, {"seed": 5}, {"still": True}))
def test_clear_lens_has_no_map(how):
    assert measured(**how) is None


def test_a_grey_scene_that_stays_is_no_fog():
    """Mist on a tripod's picture keeps its place on the lens as well, but nothing ever changes there"""
    assert measured(patch(), still=True) is None


@pytest.mark.parametrize("ten, full", ((False, True), (True, True), (True, False)))
def test_takes_the_veil_off(share, ten, full):
    clean, dim = scene(7), fogged(scene(7), patch())
    truth, before = planes(clean, ten, full), planes(dim, ten, full)
    after = made(share, ten, full).correct(before, 9)
    unit, place = 4 if ten else 1, cv2.GaussianBlur(patch(), (0, 0), 2.5) > .16
    level = lambda p: cv2.resize(p[0][0].astype(np.float32), (SIDE, SIDE), interpolation=cv2.INTER_AREA)[place] / unit
    assert abs(level(after) - level(truth)).mean() < .5 * abs(level(before) - level(truth)).mean()
    assert all((a[1] == b[1]).all() for a, b in zip(after, before))                  # the other lens is clear
    far = cv2.resize(cv2.dilate(patch(), np.ones((31, 31))), (FULL, FULL)) < .001
    assert abs(after[0][0].astype(int) - before[0][0])[far].max() <= 2 * unit
    assert after[0].dtype == before[0].dtype and not np.shares_memory(after[0], before[0])


def test_strength(share):
    before = planes(fogged(scene(3), patch()), False, True)
    mean = [made(share, strength=s).correct(before, 0)[0][0].mean() for s in (0, 30, 60, 100)]
    assert mean == sorted(mean, reverse=True) and mean[0] > mean[1] > mean[3]
    assert all((a == b).all() for a, b in zip(made(share, strength=0).correct(before, 0), before))


def test_maps_change_slowly(share):
    """Fog that dries: between two maps the veil fades from frame to frame, without a step"""
    f = fog.Fog(SimpleNamespace(rate=RATE, ten_bit=False, full_range=True), {(0, 0): share, (1, 0): None})
    peak = [0 if f.share(0, n) is None else f.share(0, n).max() for n in range(0, 330, 10)]
    assert max(abs(np.diff(peak))) < .05 * share.max() and peak[0] > 0 == peak[-1]


def test_the_seam_and_the_stitch_get_the_same(share, monkeypatch):
    pics = [planes(fogged(scene(n), patch()), False, True) for n in range(3)]
    monkeypatch.setattr(render, "_from_file", lambda clip, start, count, room=None: (p for p in pics[:count]))
    f = made(share)
    got = list(render._decoded(SimpleNamespace(fog=f), 40, 3))
    assert all((a == b).all() for n, (g, p) in enumerate(zip(got, pics)) for a, b in zip(g, f.correct(p, 40 + n))) and len(got) == 3
    assert [p is q for p, q in zip(render._decoded(SimpleNamespace(fog=None), 0, 3), pics)] == [True] * 3


def test_short_clips_and_photos():
    clip = lambda photo, n: SimpleNamespace(photo=photo, frames=n, rate=RATE)
    assert fog.find(clip(False, 300), 0, 10) is None and "24 seconds" in fog.lacks(clip(False, 300))
    with pytest.raises(ValueError, match="mist"):
        fog.find(clip(True, 1), 0, 1)


@pytest.fixture(scope="module")
def small_clip(tmp_path_factory):
    return synthetic.make(tmp_path_factory.mktemp("fog") / "made.insv", False)


@pytest.mark.parametrize("stitch, fusion", (("optflow", True), ("dynamic", False)))
def test_through_a_stitch(tmp_path, small_clip, stitch, fusion):
    """A made-up clip: the correction reaches the picture where the map says, whatever the stitch, and nowhere else"""
    clip = render.Clip.open(small_clip)
    draw = lambda name: (render.frames(clip, (512, 256), tmp_path / f"{name}%d.png", 3, 1, stitch=stitch, fusion=fusion), cv2.imread(str(tmp_path / f"{name}1.png")).astype(int))[1]
    before = draw("a")
    y, x = np.mgrid[:60, :60]
    spot = np.where(np.hypot(y - 30, x - 30) < 12, .15, 0).astype(np.float32)
    clip.fog = fog.Fog(clip, {(k, 0): spot for k in (0, 1)})
    change = draw("b") - before
    middle = change[108:148, 236:276]                                                # the left lens looks at the middle, or at the back
    back = np.roll(change, 256, 1)[108:148, 236:276]
    hit, other = sorted((middle, back), key=lambda a: a.mean())
    assert hit.mean() < -3 and abs(other).max() <= 1


def test_command_line(tmp_path, monkeypatch, capsys):
    """Off unless asked for; what was measured reaches the clip, and a clear lens is said to be one"""
    asked, given = [], []
    monkeypatch.setattr(fog, "find", lambda clip, start, count, strength: asked.append((start, count, strength)) or (None if strength == 1 else "found"))
    monkeypatch.setattr(fog, "lacks", lambda clip: None)
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, path: SimpleNamespace(photo=str(path).endswith("p"), frames=900, camera="X4", meta={}, ten_bit=False, rate=RATE, fog=None)))
    monkeypatch.setattr(render, "frames", lambda c, *a, **k: given.append(c.fog))
    for more in ([], ["--defog", "60"], ["--defog", "1"]):
        cli.main(["frames", "a.insv", str(tmp_path), "--plain", "--accessory", "none", "--start", "7", "--count", "3", *more])
    assert asked == [(7, 3, 60), (7, 3, 1)] and given == [None, "found", None] and "both lenses are clear" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="mist"):
        cli.main(["photo", "a.insp", str(tmp_path / "a.jpg"), "--defog", "50"])
