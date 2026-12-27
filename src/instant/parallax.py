"""A stitch of our own, not the SDK's: both lenses are drawn from one view between them, by the distance of what is at the seam.

The strip round the seam is a stereo pair whose rows run along the baseline, so distance is a move sideways (the disparity).
A stereo network finds it for both lenses; everything else here is geometry. See docs/own/aiflow.md."""
import os
from pathlib import Path

import cv2
import numba
import numpy as np

from . import alpha

F = np.float32
ROWS, COLS = 2880, 200                   # the strip: round the seam and across it, an eighth of a degree each
K = ROWS / (2 * np.pi)                   # columns per unit of tan(angle from the seam)
MID = (COLS - 1) / 2
WIDE = 128                               # columns over which the view moves from the left lens to the right one, 16 degrees
FINE = 8                                 # the lens map gets this many times more points
SHAPE, PAD, SHIFT = (2944, 192), 32, 8   # the network's input, the ring's overlap in it, and the disparity below 0 it can find
APART = 156                              # the lenses' pictures overlap by about 120 columns: a larger disparity (nearer than 10 cm) is a wrong one
STEP = 2.5                               # a larger difference in disparity is a step in depth


# --- where the strip is

def _grid(row, col, size):
    """Points of the strip as coordinates of the equirect grid; the SDK's strip has the same directions"""
    a = row * (2 * np.pi / ROWS) - np.pi
    x, y, z = (MID - col) / K, -np.sin(a), np.cos(a)
    lon = np.arctan2(y, x)
    return np.mod(-lon, 2 * np.pi) * size[0] / (2 * np.pi), (size[1] - 1) * np.arccos(z / np.sqrt(x * x + y * y + z * z)) / np.pi


def _strip(size, reach):
    """Which points of an equirect grid are on the strip, and their (row, column)"""
    w, h = size
    lon, lat = np.meshgrid(-2 * np.pi * np.arange(w) / w, np.pi * np.arange(h) / (h - 1))
    x, y, z = np.sin(lat) * np.cos(lon), np.sin(lat) * np.sin(lon), np.cos(lat)
    k = np.abs(x) < np.sin(np.arctan(reach / K))
    x, y, z = x[k], y[k], z[k]
    return k, np.mod((np.arctan2(-y, z) + np.pi) * ROWS / (2 * np.pi), ROWS), MID - K * x / np.sqrt(y * y + z * z)


@numba.njit(cache=True)
def _look(m, x, y):
    """Bilinear, wrapping in x; cv2.remap would round the position to a 32nd"""
    h, w, n = m.shape
    out = np.empty((len(x), n), np.float32)
    for i in range(len(x)):
        fx, fy = np.floor(x[i]), min(max(np.floor(y[i]), 0), h - 2)
        a, b, r, c = x[i] - fx, y[i] - fy, int(fy), int(fx) % w
        d = (c + 1) % w
        for k in range(n):
            out[i, k] = (m[r, c, k] * (1 - a) + m[r, d, k] * a) * (1 - b) + (m[r + 1, c, k] * (1 - a) + m[r + 1, d, k] * a) * b
    return out


def look(m, x, y):
    m = np.ascontiguousarray(m if m.ndim == 3 else m[..., None], F)
    return _look(m, np.ravel(x).astype(float), np.ravel(y).astype(float)).reshape(*np.shape(x), m.shape[2])


# --- what is where

def sky(a, b, size=17, texture=2.5, apart=16):
    """1 where neither lens shows anything to match and both show the same, as sky does. There the network guesses."""
    a, b = a.astype(F), b.astype(F)
    box = lambda v: cv2.blur(v, (size, size))
    ma, mb = box(a), box(b)
    k = (np.maximum(box(a * a) - ma * ma, box(b * b) - mb * mb) < texture ** 2) & (np.abs(ma - mb) < apart)
    k = cv2.morphologyEx(k.astype(np.uint8), cv2.MORPH_OPEN, np.ones((size, size), np.uint8))
    return cv2.blur(k.astype(F), (9, 9))


def mount(near=90., full=25, none=45):
    """The camera's stick is at +-180 degrees. What is nearer than `near` there stays hidden, as in the template stitch: (near, share per row)"""
    away = 180 - np.abs(np.arange(ROWS) * 360 / ROWS - 180)
    return near, np.clip((none - away) / (none - full), 0, 1).astype(F)[:, None]


def lost(d):
    """1 where the disparity is beyond what both lenses can see, fading out along the ring. The template stitch is kept there."""
    k = (d > APART).astype(np.uint8)
    k = cv2.morphologyEx(k, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    k = cv2.dilate(cv2.morphologyEx(k, cv2.MORPH_CLOSE, np.ones((41, 41), np.uint8)), np.ones((61, 31), np.uint8))
    return cv2.blur(k.astype(F), (15, 61))


class Steady:
    """Median over the last frames, at most five, for as long as the picture there did not change"""

    def __init__(self):
        self.last, self.still, self.past = None, None, []

    def __call__(self, picture, d):
        if self.last is None:
            self.still = np.ones(d.shape, np.uint8)
        else:
            same = cv2.blur(cv2.absdiff(picture, self.last), (9, 9)) < 4
            self.still = np.where(same, np.minimum(self.still + 1, 5), 1).astype(np.uint8)
        self.last, self.past = picture, (self.past + [d])[-5:]
        out = d.copy()
        for n in (3, 5):
            if len(self.past) >= n:
                k = self.still >= n
                out[k] = np.median(np.stack([p[k] for p in self.past[-n:]]), 0)
        return out


@numba.njit(cache=True)
def _splat(d, valid, left):
    """Take every point of a lens to its place in the view between the lenses. nan: nothing lands there. The nearest wins."""
    h, w = d.shape
    out = np.full((h, w), np.float32(np.nan), np.float32)
    half = WIDE / 2
    for y in range(h):
        pu, pd, have = 0., 0., False
        for x in range(w):
            if not valid[y, x]:
                have = False
                continue
            v, u = float(d[y, x]), x - MID
            o = (u - v / 2 if left else u + v / 2) / (1 + v / WIDE)
            if o < -half:
                o = u if left else u + v
            elif o > half:
                o = u - v if left else u
            o += MID
            if have and abs(v - pd) <= STEP and o >= pu:
                for i in range(max(int(np.ceil(pu)), 0), min(int(np.floor(o)), w - 1) + 1):
                    z = pd + (v - pd) * ((i - pu) / (o - pu) if o > pu else 0.)
                    if not out[y, i] >= z:
                        out[y, i] = z
            else:
                i = int(round(o))
                if 0 <= i < w and not out[y, i] >= v:
                    out[y, i] = v
            pu, pd, have = o, v, True
    return out


@numba.njit(cache=True)
def _fill(d):
    """What no lens sees is background: the farther of its neighbours in the row"""
    h, w = d.shape
    for y in range(h):
        x = 0
        while x < w:
            if d[y, x] == d[y, x]:
                x += 1
                continue
            e = x
            while e < w and d[y, e] != d[y, e]:
                e += 1
            v = min(d[y, x - 1] if x else np.float32(np.inf), d[y, e] if e < w else np.float32(np.inf))
            d[y, x:e] = v if v < 1e9 else 0
            x = e
    return d


def field(dl, dr, usable, left, right, ramp, stick=mount(), gone=None):
    """For every place of the strip the column to read in each lens, and the left lens's weight: (ROWS, COLS, 3)
    dl, dr: disparity of each lens's points (a point at column x of the left strip is at x - d of the right one)
    gone: `lost` of both, or its mean over time
    usable: where each lens has a picture; left, right: the strips, uint8; ramp: the left lens's weight in the template stitch"""
    none = np.maximum(sky(left, right), np.maximum(lost(dl), lost(dr)) if gone is None else gone)
    dl, dr = (np.where(d > APART, 0, d) for d in (dl, dr))
    for d in (dl, dr):
        close = cv2.morphologyEx((d > stick[0]).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((41, 41), np.uint8))
        none = np.maximum(none, cv2.blur(close.astype(F), (15, 15)) * stick[1])
    dl, dr = dl * (1 - none), dr * (1 - none)
    three = np.ones((3, 3), np.uint8)                              # at a step in depth the disparity is a mixture: leave it out
    vl, vr = (v & (cv2.dilate(d, three) - cv2.erode(d, three) <= 4) for v, d in zip(usable, (dl, dr)))
    a, b = _splat(dl, vl, True), _splat(dr, vr, False)
    both = np.abs(a - b) <= STEP
    d = cv2.medianBlur(_fill(np.where(both, (a + b) / 2, np.fmax(a, b)).astype(F)), 5)
    x = np.arange(COLS, dtype=F)
    t = np.clip(.5 + (x - F(MID)) / WIDE, 0, 1)
    xl, xr = x + t * d, x - (1 - t) * d
    # a lens is shown where it sees what is at that depth, not something in front of it
    y = np.repeat(np.arange(ROWS, dtype=F)[:, None], COLS, 1)
    at = lambda m, x: cv2.remap(m.astype(F), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    sl, sr = (cv2.blur(at(v, x) * np.clip(1.5 - np.abs(at(m, x) - d) / (2 * STEP), 0, 1), (5, 5)) for v, m, x in ((vl, dl, xl), (vr, dr, xr)))
    p = np.where(ramp > .999, 1, ramp * (sl + 1e-3) + .05 * sl * (sr < .5))
    q = np.where(ramp < .001, 1, (1 - ramp) * (sr + 1e-3) + .05 * sr * (sl < .5))
    return np.stack([xl, xr, p / (p + q)], -1).astype(F)


# --- the network

def model(path=None):
    """The network's file: `path`, or else the environment's INSTANT_PARALLAX"""
    path = path or os.environ.get("INSTANT_PARALLAX")
    if not path:
        raise ValueError("the parallax stitch needs a network: name its file with --parallax-model or INSTANT_PARALLAX, see docs/own/aiflow.md")
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"there is no network at {path}")
    try:
        import openvino  # noqa: F401
    except ImportError:
        raise ValueError("the parallax stitch needs OpenVINO: install instant with its extra, as in uv sync --extra parallax") from None
    return path


class Network:
    """Lite Any Stereo V2 as ONNX, on the GPU where there is one. Loaded when it is first used: its threads would not survive the fork of the workers"""

    def __init__(self, model, device=None):
        self.model, self.device, self.net = model, device, None

    def _load(self):
        import openvino
        core = openvino.Core()
        device = self.device or ("GPU" if any(d.startswith("GPU") for d in core.available_devices) else "CPU")
        self.net = core.compile_model(str(self.model), device, {"PERFORMANCE_HINT": "LATENCY", "CACHE_DIR": str(Path(self.model).parent / "cache")})
        self.run = self.net.create_infer_request()

    def _one(self, a, b):
        put = lambda v: np.repeat(v[None, None].astype(F), 3, 1)
        return self.run.infer([put(a), put(b)])[self.net.output(0)][0, 0].copy()

    def __call__(self, left, right):
        """Disparity of the left strip's points and of the right one's, in columns"""
        if not self.net:
            self._load()
        side = (COLS - SHAPE[1]) // 2
        ring = lambda v: np.concatenate([v[-PAD:], v, v[:PAD]])[:, side:COLS - side]
        a, b = ring(left), ring(np.roll(right, -SHIFT, 1))
        back = lambda d: np.pad(d[PAD:-PAD] - SHIFT, ((0, 0), (side, side)), mode="edge")
        return back(self._one(a, b)), np.roll(back(self._one(b[:, ::-1], a[:, ::-1])[:, ::-1]), SHIFT, 1)


# --- a clip

class Seam:
    """The stitch of one clip; frames must come in order."""

    def __init__(self, maps, masks, weight, match):
        """maps, masks, weight: the clip's unstabilised lens maps, its lens masks and the template's weight of the left lens
        match(left, right): the disparities, a Network"""
        self.match, self.steady, self.gone = match, (Steady(), Steady()), None
        h, w = weight.shape
        y, x = np.mgrid[:ROWS, :COLS]
        self.at = _grid(y, x, (w, h))
        y, x = np.mgrid[:2 * ROWS, :2 * COLS]
        self.at2 = _grid(y / 2 - .25, x / 2 - .25, (w, h))         # twice as fine, averaged down
        self.ramp = look(weight, *self.at)[..., 0]
        self.usable = []
        for m, k in zip(maps, masks):
            u, v = np.moveaxis(look(m[..., :2], *self.at), -1, 0)
            k = cv2.remap(k.astype(F), u * (k.shape[1] - 1), v * (k.shape[0] - 1), cv2.INTER_LINEAR, borderValue=0) > .99
            self.usable.append(cv2.dilate(k.astype(np.uint8), np.ones((1, 27), np.uint8)) > 0)      # and 1.6 degrees more

    def strip(self, m, luma):
        h, w = luma.shape
        uv = look(m[..., :2], *self.at2)
        a = cv2.remap(luma, uv[..., 0] * w - F(.5), uv[..., 1] * h - F(.5), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        a = cv2.resize(a, (COLS, ROWS), interpolation=cv2.INTER_AREA)
        return a if a.dtype == np.uint8 else np.minimum((a + 2) >> 2, 255).astype(np.uint8)         # 10 bits

    def frame(self, maps, lumas):
        """The strip's `field` for one frame. maps, lumas: left lens first"""
        strips = [self.strip(m, a) for m, a in zip(maps, lumas)]
        d = [s(a, b) for s, a, b in zip(self.steady, strips, self.match(*strips))]
        gone = np.maximum(*map(lost, d))
        self.gone = gone if self.gone is None else np.maximum(gone, self.gone - F(.1))     # back within ten frames, there at once
        return field(*d, self.usable, *strips, self.ramp, gone=self.gone)


def of(t):
    """The Seam of a render.Template"""
    return Seam(t.uv, t.masks, alpha.weights(t.lenses, t.uv, t.masks, (t.uv[0].shape[1], t.uv[0].shape[0]), bottom=t.bottom), Network(model()))


_places = {}


def fine(size, times=FINE):
    """(width, height) of a lens map with `times` more points"""
    return size[0] * times, (size[1] - 1) * times + 1


def refine(table, weight, f, times=FINE):
    """The merged lens map (h, w, 4) and the left lens's weight with `times` more points; round the seam they follow the field.
    Elsewhere the finer map is the same surface, so nothing changes there."""
    h, w = weight.shape
    size = fine((w, h), times)
    if size not in _places:
        x, y = np.meshgrid(np.arange(size[0]) / times, np.arange(size[1]) / times)
        _places[size] = x, y, *_strip(size, MID - 1)
    x, y, k, row, col = _places[size]
    out = look(np.dstack([table, weight]), x, y)
    ring = np.concatenate([f, f[:1]])                              # rows wrap, columns are far from the edge
    v = _look(np.ascontiguousarray(ring.swapaxes(0, 1)), row, col)                       # so rows take the place of x
    for i, c in enumerate((v[:, 0], v[:, 1])):
        out[k, 2 * i:2 * i + 2] = look(table[..., 2 * i:2 * i + 2], *_grid(row, c.astype(float), (w, h)))
    out[k, 4] = v[:, 2]
    return out[..., :4], out[..., 4]


def coarse(table, f):
    """The merged lens map as the field moves it, with the points it had: for the colours at the seam"""
    return refine(table, np.zeros(table.shape[:2], F), f, 1)[0]
