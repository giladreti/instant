"""The temporal denoiser of a video export (-enable_denoise, the SDK's BlockDenoise): every frame is averaged with up to three frames
before and after it, block by block along the motion. See docs/sdk/denoise.md."""
import collections
import itertools
import math
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
from numba import njit, prange

from . import blockflow, detour, meta, native
from .denoise import guided

F = np.float32
KERNEL = Path(__file__).parent / "kernels" / "average.cl"
RADIUS = 3
BLOCK = 16                                     # luma pixels a weight and a vector are for
NEAR = F(1.25)                                 # how much worse a neighbouring frame may match than a far one
OWN = 256
AAA = 9                                        # record of the metadata: time and exposure by frame
EXPOSURE = np.dtype([("ms", "<u4"), ("", "V14"), ("iso", "<u2"), ("", "V28")])
EXTRA_RADIUS = 10
_pool = ThreadPoolExecutor(6)


def curve(points):
    """A setting by brightness, 0 to 255, from evenly spread points"""
    p, n = np.asarray(points, F), len(points)
    at = np.arange(256, dtype=F) * (F(n - 1) / F(255))
    i = at.astype(int)
    part = at - i.astype(F)
    return p[np.minimum(i + 1, n - 1)] * part + (F(1) - part) * p[i]


# By ISO: weight, frames each way, largest change; in the SDK as JSON (`denoise_param_table`)
TABLES = {
    "common": "100 100 0 15, 200 120 0 15, 400 150 0 15, 401 200 1 15, 800 400 2 15, 1600 600 2 15, 2200 800 3 15, 5000 1200 3 15",
    "x4_common": "100 500 3 2, 200 500 3 2, 400 500 3 4, 800 700 3 6, 1600 900 3 8, 2200 1200 3 12, 5000 1500 3 15",
    "x4_sp": "100 700 3 2, 200 750 3 2, 400 850 3 4, 800 950 3 6, 1600 1000 3 8, 2200 1200 3 12, 5000 1500 3 15",
    "x5_sp": "100 600 3 4, 200 800 3 8, 400 900 3 10, 800 1000 3 12, 1600 1200 3 15, 2200 1400 3 15, 5000 1800 3 20",
    "x5_common": "100 500 3 4, 200 700 3 8, 400 800 3 10, 800 900 3 12, 1600 1000 3 15, 2200 1200 3 15, 5000 1600 3 20",
    "x5_low": "100 400 3 4, 200 600 3 8, 400 700 3 10, 800 800 3 12, 1600 900 3 15, 2200 1100 3 15, 5000 1500 3 20",
    "x5_pure": "100 400 1 4, 200 600 1 8, 400 700 1 10, 800 800 1 12, 1600 900 1 15, 2200 1100 1 15, 5000 1500 1 20",
    "x4a_sp": "100 700 3 10, 200 900 3 12, 400 900 3 14, 800 1200 3 16, 1600 1500 3 18, 2200 1700 3 22, 5000 2000 3 26",
    "x4a_common": "100 600 3 6, 200 800 3 8, 400 800 3 10, 800 1000 3 12, 1600 1300 3 16, 2200 1500 3 18, 5000 1800 3 22",
    "x6_high": "100 500 3 4, 200 700 3 8, 400 800 3 12, 800 900 3 14, 1600 1000 3 18, 2200 1000 3 18, 5000 1000 3 20",
    "x6_purevideo": "100 400 3 4, 200 450 3 8, 400 500 3 12, 800 700 3 14, 1600 900 3 18, 2200 900 3 18, 5000 900 3 20",
    "x6_low": "100 400 3 4, 200 500 3 8, 400 600 3 10, 800 700 3 12, 1600 800 3 15, 2200 1000 3 15, 5000 1400 3 20",
}
CURVES = np.array([curve([c] * 4) for c in (1, 2, 1, .5)])     # difference allowed in Y and in UV, largest change in Y and in UV
EXTRA = {800: (F(5e-4), 4), 1600: (F(6e-4), 5), 2200: (F(8e-4), 6), 5000: (F(1e-3), 8)}    # x4a_common: chroma filter, smoothness and limit


PURE, HDR, LAPSE, SHIFT = 20, 6, (2, 8), 9        # kinds of video: PureVideo, HDR, timelapses, timeshift


def table(clip):
    """The table for a clip's camera, size and kind (`GetBlockDenoiseMapKey`)"""
    group = clip.meta.get("file_group_info")
    kind = meta.message(group).get(1, [0])[-1] if group else None
    fine = clip.meta.get("resolution_type") == 1
    wide, slow = 2 * clip.size[0], Fraction(clip.rate) < 30.1
    if clip.camera == "X4":
        strong = fine or kind == HDR or wide == 7680 and kind != SHIFT or kind in LAPSE and wide in (10240, 11264)
        return "x4_sp" if strong else "x4_common"
    if clip.camera == "X5":
        if kind == PURE:
            return "x5_pure"
        if wide == 7680 or wide == 5760 and fine or wide == 11264 and kind in LAPSE:
            return "x5_sp"
        return "x5_common" if wide in (3840, 4000) or wide == 5760 and kind not in LAPSE else "x5_low"
    if clip.camera == "X4 Air":
        sizes = {None: (), 2: (7680,), 8: (7680,), 11: (3840, 4000), 18: (3840, 4000), 24: (6016, 6144)}
        strong = slow and wide in (sizes[kind] if kind in sizes else (3840, 4000, 6016, 6144, 7680) if kind in (0, HDR, 12, 23) else ())
        return "x4a_sp" if strong or kind in (11, 18) and wide == 2720 and Fraction(clip.rate) <= 60 else "x4a_common"
    if clip.camera == "X6":
        return {PURE: "x6_purevideo", 21: "common", SHIFT: "common"}.get(kind, "x6_low" if kind in (24, 1, *LAPSE) else "x6_high")
    raise NotImplementedError(f"video denoising for {clip.camera}")


def lacks(clip):
    """Why this clip cannot be denoised, or None"""
    try:
        table(clip)
    except NotImplementedError:
        return f"the SDK has none for videos of the {clip.camera}"
    if meta.records(clip.path).get(AAA, (0, 0))[1] <= 40 * EXPOSURE.itemsize:
        return "the clip does not say how sensitive the camera was set"


def settings(table, iso):
    """(weight, frames, change), curves, chroma filter or None"""
    rows = [[int(x) for x in r.split()] for r in TABLES[table].split(",")]
    extra = lambda i: EXTRA.get(rows[i][0]) if table == "x4a_common" else None
    if iso <= rows[0][0] or iso >= rows[-1][0]:
        i = 0 if iso <= rows[0][0] else -1
        return rows[i][1:], CURVES, extra(i)
    i = next(i for i in range(len(rows)) if rows[i + 1][0] >= iso)
    t = F(iso - rows[i][0]) / F(rows[i + 1][0] - rows[i][0])
    mix = lambda a, b: int(F(F(b) * t + F(a) * (F(1) - t)) + F(.5))
    more = extra(i)
    if more:
        (e, n), (f, m) = more, extra(i + 1)
        more = f * t + e * (F(1) - t), mix(n, m)
    return [mix(a, b) for a, b in zip(rows[i][1:], rows[i + 1][1:])], (F(1) - t) * CURVES + t * CURVES, more


def similarity(weight):
    """The weight of a pixel by its difference + 256"""
    reach = F(weight) * F(.015625)
    d = np.abs(np.arange(512) - 256).astype(F)
    fall = F(reach * F(3)) - d
    with np.errstate(divide="ignore", invalid="ignore"):
        w = np.where(fall >= 0, fall * F(256) / (d + d), 0)
    return np.where(reach > d, 256, np.nan_to_num(w, posinf=0)).astype(np.int32)


@njit(cache=True, nogil=True)
def _mix(m, y0, y1, x0, x1, ty, tx, k):
    """Between four entries of a table of vectors"""
    one = np.float32(1)
    return np.float32(m[y0, x0, k]) * ((one - tx) * (one - ty)) + np.float32(m[y0, x1, k]) * (tx * (one - ty)) + np.float32(m[y1, x0, k]) * ((one - tx) * ty) + np.float32(m[y1, x1, k]) * (tx * ty)


@njit(cache=True, nogil=True)
def _weights(flow, limits, bright, size):
    """Vectors and weights of the blocks: (rows, columns, 4: x, y, luma weight, chroma weight). limits: largest difference by brightness"""
    w, h = size
    rows, cols = bright.shape
    r, c = flow.shape[:2]
    down, right = np.float32(r) / np.float32(rows), np.float32(c) / np.float32(cols)
    out = np.empty((rows, cols, 4), np.int16)
    for y in range(rows):
        fy = np.float32(y) * down
        y0 = int(fy)
        y1, ty = min(y0 + 1, r - 1), fy - np.float32(y0)
        for x in range(cols):
            fx = np.float32(x) * right
            x0 = int(fx)
            x1, tx = min(x0 + 1, c - 1), fx - np.float32(x0)
            at = y0, y1, x0, x1, ty, tx
            px, py = x * BLOCK, y * BLOCK
            out[y, x, 0] = max(min(px + int(_mix(flow, *at, 0) / right), w - BLOCK), 0) - px
            out[y, x, 1] = max(min(py + int(_mix(flow, *at, 1) / down), h - BLOCK), 0) - py
            s = int(_mix(flow, *at, 2))
            for k in range(2):
                t = limits[k, bright[y, x]]
                out[y, x, 2 + k] = int((t * t - float(s) * s) * 256. / (t * t + float(s) * s)) if t > s else 0
    return out


def _quick_weights(flow, limits, bright, size):
    """_weights, by search.c if it is there"""
    c = native.library("search")
    if not c or max(flow.shape[1], bright.shape[1]) > 4096:
        return _weights(flow, limits, bright, size)
    out, bright = np.empty((*bright.shape, 4), np.int16), np.ascontiguousarray(bright)
    native.give(c.weights, flow, *flow.shape[:2], np.ascontiguousarray(limits, np.int64), bright, *bright.shape, *map(int, size), out)
    return out


@njit(cache=True, parallel=True)
def _stack(cur, refs, cells, which, half, alike, own, change, bright, deep):
    """Weighted mean of a plane and its matching places. cells: per reference the blocks of _weights; which: the weight to use; change: by brightness"""
    h, w = cur.shape
    out = np.empty_like(cur)
    rows, cols = bright.shape
    block = BLOCK >> half
    for y in prange(h):
        by = min(y // block, rows - 1)
        for x in range(w):
            bx = min(x // block, cols - 1)
            p = np.int32(cur[y, x])
            total, sum_ = own, p * own
            for n in range(len(cells)):
                c = cells[n, by, bx]
                v = np.int32(refs[n, min(max(y + (c[1] >> half), 0), h - 1), min(max(x + (c[0] >> half), 0), w - 1)])
                k = min(alike[255 * (v - p + 1024) // 1023 if deep else v - p + 256], c[which])
                total += k
                sum_ += k * v
            q, most = (sum_ + total // 2) // total, change[bright[by, bx]]
            out[y, x] = max(min(q, p + most), p - most)
    return out


class Frame:
    """What the motion search needs of a frame. half: its luma at half the size, 8 bits, full range"""

    def __init__(self, half, iso, planes=None):
        self.iso, self.planes = iso, planes
        self.pyramid = blockflow.pyramid(half)

    def brightness(self):
        """By block"""
        h, w = (2 * n for n in self.pyramid[0].shape)
        small = next(p for p in self.pyramid if p.shape[0] <= h >> 4)[:h >> 4, :w >> 4]
        return small if small.shape == (h // BLOCK, w // BLOCK) else cv2.resize(small, (w // BLOCK, h // BLOCK), interpolation=cv2.INTER_LINEAR)


def half(y):
    """The luma of a frame, 8 or 10 bits, as Frame wants it"""
    small = cv2.resize(y, (y.shape[1] >> 1, y.shape[0] >> 1), interpolation=cv2.INTER_LINEAR)
    return small if y.dtype == np.uint8 else (small.astype(np.int32) * 255 // 1023).astype(np.uint8)


Plan = collections.namedtuple("Plan", "others cells weight bright most extra")


def plan(frames, i, table, deep):
    """How to average frames[i] with the others, up to RADIUS before and after; None if it stays as it is.
    others: their distance; cells: what _weights gives for each; most: largest change of luma and chroma, by brightness; extra: see settings"""
    cur = frames[i]
    (weight, radius, change), curves, extra = settings(table, cur.iso)
    others = [n - i for n in range(len(frames)) if 0 < abs(n - i) <= radius]
    if not others:
        return None
    h, w = (2 * n for n in cur.pyramid[0].shape)
    bright = cur.brightness()
    far = max(map(abs, others))

    def cell(o):
        away = (1 - math.cos((abs(o) - 1) * math.pi / (far - 1))) * .5 if abs(o) > 1 else 0.
        near = F(float(NEAR) * (1 - away) + away)
        reach = F(int(F(BLOCK * BLOCK // 64 * weight) * near + F(.5)))
        return _quick_weights(blockflow.flow(cur.pyramid, frames[i + o].pyramid), (curves[:2] * reach).astype(np.int64), bright, (w, h))
    return Plan(others, np.array(list(_pool.map(cell, others))), weight, bright, (curves[2:] * F(change * (4 if deep else 1))).astype(np.int32), extra)


def packed(p, blocks):
    """A plan as a picture for kernels/average.cl. blocks: rows and columns"""
    out = np.zeros((2 * RADIUS + 1, *blocks, 4), "<i2")
    if p:
        out[[o + RADIUS - (o > 0) for o in p.others]] = p.cells
        out[-1, ..., 0], out[-1, ..., 1], out[-1, ..., 2] = p.most[0][p.bright], p.most[1][p.bright], p.weight
    return out


def denoise(frames, i, table):
    """Planes of frames[i], denoised. The same as kernels/average.cl, and the chroma filter of X4 Air at high ISO"""
    planes = frames[i].planes
    deep = planes[0].dtype != np.uint8
    p = plan(frames, i, table, deep)
    if not p:
        return planes
    out = [_stack(planes[k], np.array([frames[i + o].planes[k] for o in p.others]), p.cells, 2 + (k > 0), int(k > 0), similarity(p.weight), OWN,
                  p.most[int(k > 0)], p.bright, deep) for k in range(3)]
    if p.extra:
        out[1:] = [guided(k, p.extra[0] * F(65025), p.extra[1], EXTRA_RADIUS, cv2.INTER_NEAREST).astype(k.dtype) for k in out[1:]]
    return out


def isos(clip):
    """(ms, ISO) of the exposure record. Its first 40 entries are from before the clip"""
    a = np.frombuffer(meta.record(clip.path, AAA), EXPOSURE)[40:]
    ms = a["ms"].astype(float) - float(a["ms"][0])
    keep = ms <= clip.frames / Fraction(clip.rate) * 1000
    return ms[keep], (a["iso"][keep] >> 3) * 1.5625


def iso(pairs, ms):
    """At a time in the clip"""
    at, value = pairs
    v = float(np.interp(ms, at, value))
    if v < 100:                                 # not a real one
        good = value >= 100
        v = 100. if value[0] < 100 or not good.any() else float(value[good][np.argmin(np.abs(at[good] - ms))])
    return int(v)


def _windowed(frames, use):
    """use(window, index in it) for every frame, with up to RADIUS frames around it"""
    window, at = collections.deque(), 0
    for f in frames:
        window.append(f)
        if len(window) - at > RADIUS:
            yield use(window, at)
            at += 1
            if at > RADIUS:
                window.popleft()
                at -= 1
    while at < len(window):
        yield use(window, at)
        at += 1


def step(clip, size, start):
    """The denoiser as a step of a video export, see detour"""
    if why := lacks(clip):
        raise ValueError(f"no denoise: {why}")
    name, pairs, rate = table(clip), isos(clip), Fraction(clip.rate)
    when = lambda n: iso(pairs, float((start + n) / rate * 1000))
    shot = pairs[1][pairs[0] >= float(start / rate * 1000) - 1000]
    if name == "x4a_common" and shot.max(initial=0) > min(EXTRA):
        return detour.OnCpu(lambda pictures: _pictures(clip, size, name, map(when, itertools.count()), pictures))
    w, h = size
    blocks = h // BLOCK, w // BLOCK
    defines = f"#define DEEP {int(clip.ten_bit)}\n#define FULL {int(clip.full_range)}\n#define BLOCK {BLOCK}\n#define OWN {OWN}\n"

    def plans(halves):
        yield from [packed(None, blocks)] * RADIUS                 # the filter gives out something before the first frame too
        yield from _windowed((Frame(a, when(n)) for n, a in enumerate(halves)), lambda *f: packed(plan(*f, name, clip.ten_bit), blocks))
    return detour.OnGpu(defines + KERNEL.read_text(), 2 * RADIUS + 1, ((2 * RADIUS + 1) * blocks[0], 2 * blocks[1]), plans, defines)


def _pictures(clip, size, table, isos, pictures):
    """Takes and gives pictures in YUV as kernels/export.cl lays them out"""
    w, h = size
    lo, half_, most = (64, 512, 1023) if clip.ten_bit else (16, 128, 255)
    spans = [((219, 224)[k > 0] * (4 if clip.ten_bit else 1), (lo, half_)[k > 0]) for k in range(3)]

    def planes(a):
        a = a >> 6 if clip.ten_bit else a
        p = [a[:h], a[h:, :w // 2], a[h:, w // 2:]]
        return [x.copy() for x in p] if clip.full_range else [_scaled(x, most, s, o, 0 if k == 0 else half_, most) for k, (x, (s, o)) in enumerate(zip(p, spans))]

    def picture(p):
        if not clip.full_range:
            p = [_scaled(x, s, most, 0 if k == 0 else half_, o, most) for k, (x, (s, o)) in enumerate(zip(p, spans))]
        a = np.vstack([p[0], np.hstack(p[1:])])
        return (a << 6).astype("<u2") if clip.ten_bit else a

    def frame(a, iso):
        p = planes(a)
        return Frame(half(p[0]), iso, p)
    return _windowed(map(frame, pictures, isos), lambda f, i: picture(denoise(f, i, table)))


def _scaled(p, to, span, zero, new, most):
    """(p - zero) * to / span + new, rounded half away from zero"""
    d = (p.astype(np.int32) - zero) * to
    return np.clip(new + np.sign(d) * ((np.abs(d) + span // 2) // span), 0, most).astype(p.dtype)
