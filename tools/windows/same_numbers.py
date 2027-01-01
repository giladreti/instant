"""What each C calculation gives for the same made-up inputs, as a digest and the processor time: run it with different builds, or on different computers, and compare the lines.
    python tools/windows/same_numbers.py [FOLDER of the ready-made ones, or "own" for what native.py compiles here] [--save FILE.npz]
Lines that differ: with --save on both sides, tools/windows/same_numbers.py --compare A.npz B.npz says by how much."""
import hashlib, os, sys, time
from pathlib import Path
import numpy as np

F = np.float32


def runs():
    """name -> (function, times)"""
    from instant import alpha, blockdenoise, blockflow, fdsflow, flowstate, fusion, gyro, lens, optflow
    import cv2

    def noise(shape, seed=0, soft=3, top=255):
        a = np.random.default_rng(seed).integers(0, 1 << 16, shape).astype(F)
        a = cv2.blur(a, (soft, soft)) if soft else a                          # sums of whole numbers: the same on every computer
        return np.floor((a - a.min()) / (a.max() - a.min()) * top)
    r = np.random.default_rng(5)
    a = noise((1440, 2880), 1, 5).astype(np.uint8); b = np.roll(a, (7, -11), (0, 1)).copy(); b[400:800] = noise((400, 2880), 2, 5); p, q = blockflow.pyramid(a), blockflow.pyramid(b)

    def search():
        out = []
        for i in range(len(p)):
            rows, cols = (n // 16 for n in p[i].shape); v = np.random.default_rng(3).integers(-40, 40, (rows, cols, 3)); v[..., 2] = 0
            blockflow._in_c(p[i], q[i], v, blockflow._tiles(rows, cols), i == len(p) - 1, i == 0, (5, -9, 0), 300); out.append(v.ravel())
        return np.concatenate(out)
    flow = np.dstack([r.integers(-200, 200, (90, 180, 2)), r.integers(0, 9000, (90, 180))]); bright, limits = r.integers(0, 256, (180, 360)).astype(np.uint8), r.integers(0, 9000, (2, 256))
    y, x = np.mgrid[-.1:1.1:900j, -.1:1.1:60j]; line = np.dstack([x, y]).astype(F); ten = noise((1900, 1800), 4, 3, 1023).astype(np.uint16)
    h, w = 1080, 64; ia, ib = noise((h, w), 7, 3).astype(np.uint8), np.roll(noise((h, w), 7, 5).astype(np.uint8), 2, 1)
    pad = lambda im: cv2.copyMakeBorder(im, *[fdsflow.BORDER] * 4, cv2.BORDER_REPLICATE); ka, kb = (np.where(r.integers(0, 10, (h, w)) < n, 255, 0).astype(np.uint8) for n in (9, 8))
    gx, gy = cv2.spatialGradient(ia, ksize=3, borderType=cv2.BORDER_REFLECT_101); W = np.abs(gx).astype(F) + np.abs(gy).astype(F); T = fdsflow._tensor(gx, gy, W)
    U, V, HU, HV = (r.integers(-300, 300, (h, w)).astype(F) / 64 for _ in range(4)); hs, ws = T.shape[1:]; heavy = r.integers(0, 2, hs) > 0

    def patches():
        S = np.zeros((2, hs, ws), F); fdsflow._quick(ia, pad(ib), ka, pad(kb), W, gx, gy, T, U, V, HU, HV, heavy, np.full(hs, True), np.array([-1, -2], F), np.array([15, 2], F), *S); return S
    L = lens.parse("2_1.95_846.72_846.72_479.5_479.5_0_0_90_0_0_0_.01_.002_.003_.001_.0005_.0002_.0003_.0001_.0002_.0001_.0002_.0003_.0001_1920_960_71_1.95_846.72_846.72_1439.5_479.5_0_0_90_0_0_0_.01_.002_.003_.001_.0005_.0002_.0003_.0001_.0002_.0001_.0002_.0003_.0001_1920_960_71_394240")
    k = np.arange(51) - 25.; rows = np.stack([k * .002, k * .001, k * -.0015, np.ones(51)], 1); rows /= np.sqrt((rows * rows).sum(1))[:, None]
    lens_map = lambda: flowstate.lens_map(L[0], np.array([0., 0, 0, 1]), np.array([.1, .2, .3, np.sqrt(1 - .14)]), rows[25], rows, (200, 100), (960, 960))
    uv = r.integers(0, 4096, (2, 100, 200, 3)).astype(F) / 4096; al, ma = r.integers(0, 65, (2, 100, 200)).astype(F) / 64, r.integers(0, 65, (2, 200, 200)).astype(F) / 64; use = r.integers(0, 4, (100, 200))
    planes = [noise((n, n), n, 3, 1023).astype(np.uint16) for n in (1920, 960, 960)]; f = fusion.Fusion("X4", True, True, "bt709")

    def band():
        f.fine = [np.zeros_like(x) for x in f.fine]; f.means = None; f.frame(uv[..., :2], [planes, planes]); return np.stack(f.fine)
    s = np.zeros((120000, 7)); s[:, 6] = 5 + np.arange(len(s)) * .001; s[:, 2] = 1; s[:, :6] += r.integers(-1000, 1000, (len(s), 6)) / 1e5
    return {"search": (search, 5), "weights": (lambda: blockdenoise._quick_weights(flow, limits, bright, (5760, 2880)), 50), "strip": (lambda: optflow.picture_strip(ten, line, False), 20), "patches": (patches, 5),
            "refine": (lambda: alpha.refine(al, uv, ma, use), 100), "band": (band, 5), "lens map": (lens_map, 50), "gyro": (lambda: gyro.orientation(s)[1], 3)}


def main(where, save=None):
    from instant import native
    native.READY = Path(where) if where != "own" else Path("/nowhere")
    kept = {}
    for name, (run, times) in runs().items():
        run(); t = time.process_time()
        for _ in range(times): out = run()
        t = (time.process_time() - t) / times; kept[name] = out
        print(f"{name:9} {hashlib.sha256(np.ascontiguousarray(out).tobytes()).hexdigest()[:16]} {1000 * t:8.2f} ms", flush=True)
    if save: np.savez_compressed(save, **{k.replace(" ", "_"): v for k, v in kept.items()})


def compare(a, b):
    a, b = np.load(a), np.load(b)
    for k in a.files:
        x, y = a[k].astype(float), b[k].astype(float); d = np.abs(x - y); print(f"{k:9} {(x != y).sum()} of {x.size} differ, most {d.max():.3g} where values reach {np.abs(x).max():.3g}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--compare"]: compare(*a[1:])
    else: main(a[0] if a and a[0] != "--save" else "own", a[a.index("--save") + 1] if "--save" in a else None)
