"""The loops in C against those in Python: the same to the last bit"""
import numpy as np, pytest
from instant import blockdenoise, blockflow, fdsflow, gyro, native, optflow
F = np.float32
pytestmark = pytest.mark.skipif(not (native.library("seam") and native.library("search")), reason="needs a C compiler")

def noise(shape, seed=0, soft=3, top=255):
    import cv2; a = cv2.GaussianBlur(np.random.default_rng(seed).random(shape, F), (0, 0), soft) if soft else np.random.default_rng(seed).random(shape, F)
    return ((a - a.min()) / (a.max() - a.min()) * top)

@pytest.mark.parametrize("bad", [40000, 3000, 300])
@pytest.mark.parametrize("soft", [0, 2, 8])
def test_motion_search(bad, soft):
    a = noise((720, 1440), 1, soft).astype(np.uint8); b = np.roll(a, (7, -11), (0, 1)).copy(); b[200:400] = noise((200, 1440), 2, soft); p, q = blockflow.pyramid(a), blockflow.pyramid(b)
    for x, y in ((p, q), (q, p), (p, p)):
        rng = np.random.default_rng(3)
        for i in range(len(x)):
            rows, cols = (n // 16 for n in x[i].shape); start = rng.integers(-40, 40, (rows, cols, 3)); start[..., 2] = 0; top = i == len(x) - 1
            args = blockflow._tiles(rows, cols), top, i == 0, (5, -9, 0), bad; u, v = start.copy(), start.copy()
            blockflow._search(x[i], y[i], u, *args); blockflow._in_c(x[i], y[i], v, *args); assert (u == v).all()

def test_weights():
    r = np.random.default_rng(8); flow = np.dstack([r.integers(-200, 200, (90, 180, 2)), r.integers(0, 9000, (90, 180))]); bright = r.integers(0, 256, (180, 360)).astype(np.uint8)
    for limits in (r.integers(0, 9000, (2, 256)), np.zeros((2, 256), np.int64)):
        a, b = (f(flow, limits, bright, (5760, 2880)) for f in (blockdenoise._weights, blockdenoise._quick_weights)); assert (a == b).all()
    for s, t in ((0, 0), (0, 5), (5, 5)): flow[..., 2] = s; limits = np.full((2, 256), t); assert (blockdenoise._weights(flow, limits, bright, (5760, 2880)) == blockdenoise._quick_weights(flow, limits, bright, (5760, 2880))).all()

@pytest.mark.parametrize("ten", [False, True])
@pytest.mark.parametrize("fine", [False, True])
def test_strip(ten, fine):
    luma = noise((900, 800), 4, 1, 1023 if ten else 255).astype(np.uint16 if ten else np.uint8); r = np.random.default_rng(5)
    y, x = np.mgrid[-.1:1.1:300j, -.1:1.1:60j]; line = np.dstack([x, y]).astype(F) + r.normal(0, .001, (300, 60, 2)).astype(F); line[40:50] = -1; line[60, 3:9] = 0
    a = optflow._read(luma, line, ten, fine); b = optflow.picture_strip(luma, line, fine); assert a.shape == b.shape and (a == b).all() and a.std() > 9

@pytest.mark.parametrize("full", [False, True])
def test_patches(full):
    import cv2; h, w = 270, 30; r = np.random.default_rng(6); a, b = noise((h, w), 7, 2).astype(np.uint8), noise((h, w), 7, 2.1).astype(np.uint8); b = np.roll(b, 2, 1)
    pad = lambda im: cv2.copyMakeBorder(im, *[fdsflow.BORDER] * 4, cv2.BORDER_REPLICATE); ka, kb = (np.where(r.random((h, w)) < p, 255, 0).astype(np.uint8) for p in (.9, .8)); ka[:60] = kb[:60] = 255; ka[100:130] = 0
    gx, gy = cv2.spatialGradient(a, ksize=3, borderType=cv2.BORDER_REFLECT_101); W = cv2.GaussianBlur(np.abs(gx).astype(F) + np.abs(gy).astype(F), (3, 3), 1.); T = fdsflow._tensor(gx, gy, W)
    U, V, HU, HV = (r.normal(0, 3, (h, w)).astype(F) for _ in range(4)); hs, ws = T.shape[1:]; heavy, whole = r.random(hs) < .5, np.full(hs, full); lo, hi = np.array([-1, -2], F), np.array([15, 2], F); out = []
    for f in fdsflow._search, fdsflow._quick:
        S = np.zeros((2, hs, ws), F); f(a, pad(b), ka, pad(kb), W, gx, gy, T, U, V, HU, HV, heavy, whole, lo, hi, *S); out.append(S)
    assert (out[0] == out[1]).all() and out[0].std() > .5

@pytest.mark.parametrize("kind", ["held", "at rest", "wild", "spikes"])
@pytest.mark.parametrize("n", [3, 9, 700, 12000])
def test_orientation(monkeypatch, kind, n):
    """Long enough for the average of gravity, and not"""
    r = np.random.default_rng(n); s = np.zeros((n, 7)); s[:, 6] = 5 + np.arange(n) * .001
    if kind != "at rest": s[:, 2] = 1; s[:, :6] += r.normal(0, 8 if kind == "wild" else .01, (n, 6))
    if kind == "spikes": s[::97, 3:6] += 20
    a = gyro.orientation(s); monkeypatch.setattr(native, "library", lambda *k: None); b = gyro.orientation(s); assert [x.tobytes() for x in a] == [x.tobytes() for x in b] and a[1].shape == (max(n - 2, 1), 4)
