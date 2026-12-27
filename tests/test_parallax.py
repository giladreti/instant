"""The stitch of our own (parallax.py) is tested on rules, not on pictures."""
from pathlib import Path
import numpy as np, pytest
import cv2
from instant import accessory, optflow, parallax as px, render

R, C = px.ROWS, px.COLS
MODEL = Path(__file__).resolve().parent.parent / ".oracle/own_aiflow/las2_s_2944x192.onnx"
ALL = np.ones((R, C), bool)
RAMP = np.repeat(np.clip(.5 - (np.arange(C) - px.MID) / 48, 0, 1)[None], R, 0).astype(np.float32)      # 6 degrees
COLUMN = np.repeat(np.arange(C, dtype=np.float32)[None], R, 0)
rng = np.random.default_rng(1)
NOISE = rng.integers(0, 90, (R, 3 * C)).astype(np.uint8)

def scene(near=40, far=4, rows=slice(1000, 1100), cols=(75, 125)):
    """Both strips of a textured wall with a bright post before it, and their true disparities. The post is at `cols` of the left strip."""
    left, right = NOISE[:, C:2 * C].copy(), NOISE[:, C + far:2 * C + far].copy()
    dl, dr = np.full((R, C), far, np.float32), np.full((R, C), far, np.float32)
    a, b = cols
    left[rows, a:b] = right[rows, a - near:b - near] = 200 + NOISE[rows, a:b] // 4
    dl[rows, a:b] = dr[rows, a - near:b - near] = near
    return left, right, dl, dr

def show(f, left, right):
    y = np.arange(R)[:, None]
    a, b = (p[y, np.clip(np.rint(x).astype(int), 0, C - 1)].astype(float) for p, x in ((left, f[..., 0]), (right, f[..., 1])))
    return a * f[..., 2] + b * (1 - f[..., 2])

def test_strip_is_the_sdk_strip():
    at = optflow.strip_to_sphere(False)
    ang = np.arange(optflow.ROWS) * 400 / (optflow.ROWS - 1) - 200
    row, col = np.meshgrid(np.mod(ang + 180, 360) * R / 360, px.MID + (np.arange(60) - 29.5) * px.K / optflow.SCALE, indexing="ij")
    x, y = px._grid(row, col, (200, 100))
    away = np.sin(np.pi * y / 99)                       # x means little next to the poles
    assert (np.abs(np.mod(x - at[..., 0] + 100, 200) - 100) * away).max() < 1e-3 and np.abs(y - at[..., 1]).max() < 1e-3

def test_grid_and_strip_are_inverse():
    k, row, col = px._strip((200, 100), 90)
    x, y = px._grid(row, col, (200, 100))
    yy, xx = np.nonzero(k)
    m = (yy > 0) & (yy < 99)
    assert np.abs(np.mod(x - xx + 100, 200) - 100)[m].max() < 1e-6 and np.abs(y - yy).max() < 1e-6

def test_far_away_changes_nothing():
    left, right, *_ = scene()
    f = px.field(np.zeros((R, C), np.float32), np.zeros((R, C), np.float32), (ALL, ALL), left, right, RAMP)
    assert np.abs(f[..., :2] - COLUMN[..., None]).max() < 1e-4 and np.abs(f[..., 2] - RAMP).max() < 1e-3

def test_finer_map_is_the_same_surface():
    table, weight = rng.random((100, 200, 4), np.float32), rng.random((100, 200), np.float32)
    f = np.dstack([COLUMN, COLUMN, px.look(weight, *px._grid(*np.mgrid[:R, :C], (200, 100)))[..., 0]])
    t, w = px.refine(table, weight, f)
    k = px._strip((200, 100), px.MID - 1)[0]
    assert t.shape == (99 * px.FINE + 1, 200 * px.FINE, 4) and np.abs(t[::px.FINE, ::px.FINE] - table)[1:-1].max() < 1e-5       # a pole is one point, whatever x
    assert np.abs(w[::px.FINE, ::px.FINE] - weight)[~k].max() < 1e-6

def test_near_thing_is_drawn_once():
    left, right, dl, dr = scene()
    f = px.field(dl, dr, (ALL, ALL), left, right, RAMP)
    row = show(f, left, right)[1050]
    post = np.flatnonzero(row > 150)
    assert len(post) and np.ptp(post) + 1 == len(post)                                     # one piece
    width = 50 / (1 + 40 / px.WIDE)                                                        # as wide as the view between the lenses makes it
    assert abs(len(post) - width) <= 4
    plain = left[1050] * RAMP[0] + right[1050] * (1. - RAMP[0])
    assert ((plain > 100) & (plain < 190)).sum() > 5 and ((row > 100) & (row < 190)).sum() <= 4     # half transparent only without us

def test_stick_stays_hidden():
    left, right, dl, dr = scene(near=110, rows=slice(0, 100), cols=(115, 160))
    f = px.field(dl, dr, (ALL, ALL), left, right, RAMP)
    assert np.abs(f[50, 130:150, 0] - np.arange(130, 150)).max() < 5

def test_sky_is_left_alone():
    flat = np.full((R, C), 180, np.uint8)
    d = np.full((R, C), 60, np.float32)
    f = px.field(d, d.copy(), (ALL, ALL), flat, flat + 5, RAMP)
    assert np.abs(f[..., :2] - COLUMN[..., None]).max() < 1e-3

def test_still_picture_steadies_and_change_is_followed():
    s, pic = px.Steady(), NOISE[:, :C]
    true = np.full((R, C), 10, np.float32)
    out = [s(pic, true + rng.normal(0, 1, (R, C)).astype(np.float32)) for _ in range(6)]
    assert out[-1].std() < .7 * out[0].std()
    moved = pic.copy(); moved[500:600] += 40
    new = true.copy(); new[500:600] = 30
    out = s(moved, new)
    assert np.abs(out[510:590] - 30).max() == 0 and np.abs(out[700:] - 10).max() < 3

def test_too_near_to_match_is_the_template_stitch():
    left, right, *_ = scene()
    d = np.full((R, C), 4, np.float32); d[1000:1600] = 172                                    # the network's answer where it is lost
    f = px.field(d, d.copy(), (ALL, ALL), left, right, RAMP)[1100:1500]
    assert np.abs(f[..., :2] - COLUMN[1100:1500, :, None]).max() < 1e-3 and np.abs(f[..., 2] - RAMP[1100:1500]).max() < 1e-2

@pytest.mark.skipif(not MODEL.exists(), reason="no model")
def test_network_finds_the_distance():
    pytest.importorskip("openvino")
    left, right, dl, dr = scene(rows=slice(1000, 1400))
    l, r = px.Network(MODEL)(left, right)
    assert np.abs(l - dl)[:, 40:160].mean() < 1.5 and np.abs(np.median(l[1100:1300, 85:115]) - 40) < 2 and np.abs(np.median(r[1100:1300, 45:75]) - 40) < 2

# --- connected: pictures of the user's clips

ROOT = Path(__file__).resolve().parent.parent
CLIPS = dict(l.split("\t") for l in (ROOT / ".oracle/clips.txt").read_text().splitlines()) if (ROOT / ".oracle/clips.txt").exists() else {}
PHOTO = next(Path(CLIPS["x4"]).parent.glob("*.insp"), None) if "x4" in CLIPS else None

class Far:
    """In place of the network: everything is far away"""
    def __init__(self, model): pass
    def __call__(self, left, right): return [np.zeros((R, C), np.float32)] * 2

@pytest.mark.parametrize("k,fusion", [("x4", True), ("x4", False), ("x5b", True), ("photo", True)])
def test_all_far_away_is_the_template_stitch(k, fusion, tmp_path, monkeypatch):
    path = PHOTO if k == "photo" else CLIPS.get(k)
    if not path or not Path(path).exists(): pytest.skip("no clip")
    monkeypatch.setattr(px, "Network", Far); monkeypatch.setattr(px, "model", lambda: None)
    c = render.Clip.open(path); name = accessory.noted(c); c.accessory = accessory.TYPES[name] if name else 0
    a, b = [], []
    for out, stitch in ((a, "template"), (b, "parallax")):
        render.frames(c, (1920, 960), tmp_path / f"{stitch}%d.png", 0, 2, ["-start_number", "0"], stitch=stitch, fusion=fusion, workers=2)
        out += [cv2.imread(str(p)).astype(int) for p in sorted(tmp_path.glob(f"{stitch}*.png"))]
    assert len(a) == len(b) == (1 if k == "photo" else 2)
    for x, y in zip(a, b): d = np.abs(x - y); assert (d.mean() < .15, (d > 8).mean() < 1e-3) == (True, True), (d.mean(), (d > 8).mean())

def test_what_is_missing_is_named(tmp_path, monkeypatch):
    monkeypatch.delenv("INSTANT_PARALLAX", raising=False)
    with pytest.raises(ValueError, match="INSTANT_PARALLAX"): px.model()
    with pytest.raises(ValueError, match="no network"): px.model(tmp_path / "x.onnx")
