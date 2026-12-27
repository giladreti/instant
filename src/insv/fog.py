"""Our own fog removal, not the SDK's (docs/own/fog.md). A fogged or smeared lens scatters the light around over whatever that part of it looks at:
a grey veil that keeps its place on the lens while the scene moves behind it. So the veil's share of the light is measured over tens of seconds,
from the darkest things each part of a lens has seen, and subtracted from the decoded pictures, before the seam search and the stitch."""
import contextlib
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import cv2
import numpy as np
from numba import njit

from . import render

F = np.float32
SMALL, CELL = 360, 6                 # side of the pictures it is measured in, and of a cell of the map
WIDE = .139                          # sigma of the light around a place, in widths of the lens
STEP, NODE, AROUND = 2., 10., 25.    # seconds: between two pictures, between two maps, and how far from its map a picture may be
FEWEST, SHORTEST = 12, 20.           # pictures, and seconds between the first and the last, or nothing is said about a lens
DARK = 13                            # the darkest of so many pixels: the scene has something dark in a patch that wide, a veil has not
USUAL = .04                          # share of the light that dark things of a clean lens may have
MOST = .25                           # above it the place saw nothing dark: sky, white cloth
DIM = .5, .7                         # share of the light a whole place may have when it is said to be dark; at the horizon some sky is always near
CHANGE = .12                         # how much the brightness of a place must have varied
FLAT = .28, .36                      # the darkest thing over the mean of its place: a veil fills the dark, leaves and rocks do not
FAINT = .07, .12                     # where the strongest place of a map is weaker than the first, it is no fog; from the second on it counts in full
FULL = 1.8                           # the darkest thing seen was not black, so the veil is more than what lies above USUAL; at strength 100
BLOCK = 8                            # pixels to a value of the veil
BLACK, OMEGA = .0025, .92            # what black is to the camera (linear), and the most to take of the darkest thing near
FADE = .18, .45                      # linear brightness between which the correction ends: a veil does not show on white
DETAIL, COLOUR = 1.25, 1.8           # the most that contrast of fine texture and colour may gain; under fog they are mostly the encoder's noise
THREADS = 4
_pool = ThreadPoolExecutor(THREADS)     # not numba's own threads: those must not be running when render forks its workers


def _luma(rgb):
    return rgb @ np.array([.2126, .7152, .0722], F)


def _light(a):
    """The light around every place; none comes from outside the picture"""
    return cv2.GaussianBlur(a, (0, 0), WIDE * a.shape[1], borderType=cv2.BORDER_CONSTANT)


def _moment(clip, t):
    """Both lenses, left first, at the keyframe near second t: (2, SMALL, SMALL, 3) of 8 bit RGB; None behind the last one"""
    g = ";".join(f"[0:v:{k}]scale={SMALL}:{SMALL}:flags=area:in_color_matrix=bt709:in_range={'pc' if clip.full_range else 'tv'}:out_range=pc,format=rgb24[{n}]" for n, k in (("l", 1), ("r", 0)))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-skip_frame", "nokey", "-noaccurate_seek", "-ss", f"{t:.3f}", "-i", str(clip.path), "-filter_complex",
                          g + ";[l][r]vstack[o]", "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(2, SMALL, SMALL, 3) if len(raw) == 6 * SMALL ** 2 else None


def look(pic):
    """What the map needs of one lens's picture, per cell: the share of the light around that the darkest thing has, its strongest colour, and the mean"""
    p = (pic.astype(F) / 255) ** F(2.2)
    light = np.maximum(_light(_luma(p)), F(1e-3))
    cells = lambda a: cv2.resize(a, (SMALL // CELL,) * 2, interpolation=cv2.INTER_AREA)
    dark = lambda a: cells(cv2.erode(a, np.ones((DARK, DARK), np.uint8)) / light)
    return np.stack([dark(p.min(-1)), dark(p.max(-1)), cells(_luma(p) / light)])


def share(looks):
    """The map of one lens from what `look` gave for many pictures, (n, 3, cells, cells): the veil's share of the light around, or None for a clean lens"""
    n, side = len(looks), looks.shape[-1]
    k = max(1, round(.05 * (n - 1)))                                     # the second darkest or so: a strap may cover a place for a moment
    order = np.argsort(looks[:, 0], 0)
    low, strong = (np.median(np.take_along_axis(looks[:, i], order[k - 1:k + 2], 0), 0) for i in (0, 1))
    around = np.sort(np.take_along_axis(looks[:, 2], order[:k + 4], 0), 0)[1]
    mean = looks[:, 2]
    away = np.hypot(*(np.mgrid[:side, :side] + .5 - side / 2)) / (side / 2)
    step = lambda a, lo, hi: np.clip((a - lo) / (hi - lo), 0, 1)
    sure = (1 - step(low, .8 * MOST, MOST)) * (1 - step(around, *DIM)) * (1 - step(strong / np.maximum(low, .02), 2., 3.)) * step(mean.std(0) / mean.mean(0).clip(1e-3), CHANGE / 2, CHANGE) * (away < .93)
    if sure.mean() < .05:
        return None
    blur = lambda a, s: cv2.GaussianBlur(a.astype(F), (0, 0), s)
    known = blur(sure, 1.5), blur(sure, 4.)
    # places that saw nothing dark take what is near them, or else nothing
    fill = lambda v: (blur(v * sure, 1.5) + .05 * blur(v * sure, 4.)) / (known[0] + .05 * known[1] + 1e-3)
    a = np.maximum(fill(low) - USUAL, 0) * step(fill(low / np.maximum(around, 1e-3)), *FLAT) * step(known[1], .15, .4) * (1 - step(away, .955, 1.))
    a *= step(a.max(), *FAINT)
    return a.astype(F) if a.any() else None


class Fog:
    """The veil of a clip's lenses. maps: {(node, lens): map or None}, a node for every NODE seconds"""

    def __init__(self, clip, maps, strength=100):
        self.maps, self.rate, self.strength = maps, float(Fraction(clip.rate)), strength / 100
        self.ten, self.full_range = clip.ten_bit, clip.full_range

    def share(self, i, n):
        """The map of lens i for frame n, or None"""
        t = n / self.rate / NODE
        lo = int(t)
        a, b = (self.maps.get((k, i)) for k in (lo, lo + 1))
        if a is None and b is None:
            return None
        zero = np.zeros((SMALL // CELL,) * 2, F)
        return (zero if a is None else a) * F(1 - (t - lo)) + (zero if b is None else b) * F(t - lo)

    def correct(self, planes, n):
        """[y, u, v] of both lenses, (2, h, w) each, for frame n, without the veil"""
        out = None
        for i in (0, 1):
            a = self.share(i, n)
            if a is not None:
                out = out or [p.copy() for p in planes]
                self._lens([p[i] for p in planes], [o[i] for o in out], a)
        return out or planes

    def pictures(self, source, start):
        """The decoded pictures from frame `start` on, without the veil; one is corrected while the next is decoded"""
        waiting = None
        with ThreadPoolExecutor(1) as beside, contextlib.closing(source):
            for n, planes in enumerate(source, start):
                if waiting:
                    yield waiting.result()
                waiting = beside.submit(self.correct, planes, n)
            if waiting:
                yield waiting.result()

    def _lens(self, planes, out, a):
        y, u, v = planes
        top = 1023 if self.ten else 255
        low, span = (0, top) if self.full_range else (64, 876) if self.ten else (16, 219)
        linear = (np.clip((np.arange(top + 1, dtype=F) - low) / span, 0, 1) ** F(2.2)).astype(F)
        mean, floor = (np.empty((y.shape[0] // BLOCK, y.shape[1] // BLOCK), F) for _ in range(2))
        parts = np.linspace(0, len(mean), THREADS + 1).astype(int)
        list(_pool.map(lambda a, b: _blocks(y, linear, mean, floor, a, b), parts[:-1], parts[1:]))
        light = cv2.resize(_light(cv2.resize(mean, (SMALL // CELL,) * 2, interpolation=cv2.INTER_AREA)), mean.shape[::-1], interpolation=cv2.INTER_LINEAR)
        k = np.ones((7, 7), np.uint8)
        floor = cv2.blur(cv2.erode(floor, k), (7, 7))                    # smooth, and nowhere above the darkest thing
        veil = cv2.resize(a, mean.shape[::-1], interpolation=cv2.INTER_LINEAR) * F(FULL * self.strength) * light
        veil = np.clip(np.minimum(veil, OMEGA * floor - BLACK), 0, .9)
        t = np.clip((mean - FADE[0]) / (FADE[1] - FADE[0]), 0, 1)
        veil *= 1 - t * t * (3 - 2 * t)
        left = np.maximum((mean - veil) / (1 - veil), 0)
        amp = (np.maximum(mean, 1e-5) / np.maximum(left, 1e-5)) ** .545               # how much more contrast the code gives the darker light
        gain = np.minimum(1, DETAIL / amp) / (1 - veil)
        colour = np.clip(amp / (1 - veil), 1, COLOUR)
        fields = np.stack([gain, left - gain * mean, colour], -1).astype(F)
        fields[veil < 1e-6] = 1, 0, 1
        code = np.rint(np.linspace(0, 1, 4097) ** (2 / 2.2) * span * 16).astype(np.int32)          # sixteenths of a level
        parts[0] = -1
        list(_pool.map(lambda a, b: _apply(y, u, v, *out, fields, linear, code, low, top, a, b), parts[:-1], parts[1:]))


@njit(cache=True, nogil=True)
def _blocks(y, linear, mean, floor, first, last):
    """Per block the mean light and the darkest mean of 2x2 pixels, for some rows of blocks"""
    for r in range(first, last):
        for c in range(mean.shape[1]):
            total, least = np.float32(0), np.float32(1)
            for j in range(r * BLOCK, (r + 1) * BLOCK, 2):
                for i in range(c * BLOCK, (c + 1) * BLOCK, 2):
                    m = (linear[y[j, i]] + linear[y[j, i + 1]] + linear[y[j + 1, i]] + linear[y[j + 1, i + 1]]) * np.float32(.25)
                    total += m
                    least = min(least, m)
            mean[r, c], floor[r, c] = total * np.float32(4 / BLOCK ** 2), least


@njit(cache=True, nogil=True)
def _apply(y, u, v, oy, ou, ov, fields, linear, code, low, top, first, last):
    """Light * gain + offset for the luma, and the colour's distance from grey times its gain; the three interpolated between blocks"""
    rows, cols = fields.shape[:2]
    middle, half = (top + 1) // 2, BLOCK // 2
    w = y.shape[1]
    zero, one, eighth, steps, least = np.float32(0), np.float32(1), np.float32(1 / BLOCK), np.float32(4096), np.float32(.3 * BLACK)
    for r in range(first, last):                                         # squares between the middles of four blocks
        r0, r1 = max(r, 0), min(r + 1, rows - 1)
        for c in range(-1, cols):
            c0, c1 = max(c, 0), min(c + 1, cols - 1)
            a, b, d, e = fields[r0, c0], fields[r0, c1], fields[r1, c0], fields[r1, c1]
            if a[0] == b[0] == d[0] == e[0] == 1 and a[1] == b[1] == d[1] == e[1] == 0:
                continue
            for j in range(max(r * BLOCK + half, 0), min((r + 1) * BLOCK + half, y.shape[0])):
                ty = np.float32((j - r * BLOCK - half + .5) / BLOCK)
                gain, more, tint = (a[0] + (d[0] - a[0]) * ty, a[1] + (d[1] - a[1]) * ty, a[2] + (d[2] - a[2]) * ty)
                gains, mores, tints = ((b[0] + (e[0] - b[0]) * ty - gain) * eighth, (b[1] + (e[1] - b[1]) * ty - more) * eighth, (b[2] + (e[2] - b[2]) * ty - tint) * eighth)
                for i in range(max(c * BLOCK + half, 0), min((c + 1) * BLOCK + half, w)):
                    x = np.float32(i - c * BLOCK - half) + np.float32(.5)
                    now = linear[y[j, i]]
                    new = max(now * (gain + gains * x) + more + mores * x, min(now, least))
                    at = np.sqrt(min(max(new, zero), one)) * steps                    # the table is by the square root: finer in the dark
                    n = min(int(at), 4095)
                    oy[j, i] = min(top, low + (int(code[n] + np.float32(code[n + 1] - code[n]) * (at - np.float32(n))) + 8 >> 4))
                    if not j & 1 and not i & 1:
                        g, p, q = tint + tints * x, j >> 1, i >> 1
                        ou[p, q] = min(max(int(np.floor(middle + np.float32(np.int32(u[p, q]) - middle) * g + np.float32(.5))), 0), top)
                        ov[p, q] = min(max(int(np.floor(middle + np.float32(np.int32(v[p, q]) - middle) * g + np.float32(.5))), 0), top)


def measure(clip, nodes, progress=None):
    """{(node, lens): map or None}"""
    seconds = clip.frames / float(Fraction(clip.rate))
    total, wide = int(seconds / STEP), int(2 * AROUND / STEP) + 1
    first = {k: max(0, min(round((k * NODE - AROUND) / STEP), total - wide)) for k in nodes}
    spots = {k: range(m, min(m + wide, total)) for k, m in first.items()}
    want = sorted({m for near in spots.values() for m in near})
    seen = {}
    for m, pic in zip(want, _pool.map(lambda m: _moment(clip, m * STEP), want)):
        if pic is not None:
            seen[m] = [look(p) for p in pic]
        if progress:
            progress(len(seen), len(want))
    out = {}
    for k, near in spots.items():
        near = [m for m in near if m in seen]
        enough = len(near) >= FEWEST and (near[-1] - near[0]) * STEP >= SHORTEST
        for i in (0, 1):
            out[k, i] = share(np.stack([seen[m][i] for m in near])) if enough else None
    return out


def lacks(clip):
    """Why nothing can be said about this clip's lenses, or None"""
    return None if clip.frames / float(Fraction(clip.rate)) >= SHORTEST + 2 * STEP else f"it takes a clip of {SHORTEST + 2 * STEP:.0f} seconds to tell a fogged lens from the scene"


def find(clip, start, count, strength=100, progress=None):
    """The Fog of these frames, or None where both lenses are clean and nothing must be changed"""
    if clip.photo:
        raise ValueError("a single picture cannot tell a fogged lens from mist")
    if lacks(clip):
        return None
    rate = float(Fraction(clip.rate)) * NODE
    maps = measure(clip, range(int(start / rate), int((start + max(count, 1) - 1) / rate) + 2), progress)
    return Fog(clip, maps, strength) if any(m is not None for m in maps.values()) else None
