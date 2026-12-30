"""Our own deflicker, not the SDK's (docs/own/deflicker.md). Lamps on 50 or 60 Hz mains pulse at 100 or 120 Hz; a rolling shutter turns that into
bands. The clip says when every row was exposed and for how long, and how the camera turned, so the phase of the light is known for every
row up to a constant, and a direction of the room can be followed through the frames while bands pass over it. What is left to find is how strongly
and with what offset each direction pulses: a least squares fit over a second or more, per colour channel."""
import collections
import contextlib
import os
import subprocess
import tempfile
import weakref
from fractions import Fraction
from typing import NamedTuple

import cv2
import numpy as np

from . import accessory, chip, flowstate, gyro, lens, meta, programs, render
from .names import FLICKER as CHOICES

GRID = 64, 32                   # directions of the world, equirectangular
SMALL = 96, 192                 # one lens's picture for the fit: columns, rows
TABLE = 48, 192                 # one lens's gains: columns, rows
HARMONICS = 5
STEP = .4                       # seconds between two fits
DARK, BRIGHT = .06, .93         # outside, the picture says little about the light
MIN_FRAMES = 30
JUMP = 3.                       # Hz; bands that repeat more slowly look like the scene
APART = 4.                      # seconds between two places where it is tested
RATIO = 1.                      # how much better than its neighbours a light must explain the clip


class Light(NamedTuple):
    """What the fit found. at: frame of each fit; wave: complex (fits, H, W, harmonics, RGB), the logarithm of the light's swing"""
    hertz: float
    score: float
    at: np.ndarray
    wave: np.ndarray


def exposures(clip):
    """Seconds, one row per lens (left, right), for the frames of gyro.frame_times"""
    have, times, out = meta.records(clip.path), gyro.frame_times(clip.path, clip.meta), []
    for i, kind in enumerate((meta.EXPOSURE, meta.EXPOSURE2 if meta.EXPOSURE2 in have else meta.EXPOSURE)):
        b = meta.record(clip.path, kind)
        e = np.frombuffer(b[:len(b) // 16 * 16], gyro._EXPOSURE)
        middle = (e["t"] / 1000. - e["s"] * 500. + clip.meta["gyro_timestamp"]) * .001
        out.append(e["s"][np.clip(np.searchsorted(middle, times[i] - .001), 0, len(e) - 1)])
    return np.stack(out)


class Geometry:
    """Where the directions of the world are in both lenses, and back, for every frame"""

    def __init__(self, clip):
        self.lenses, self.src = lens.parse(accessory.convert(meta.offset(clip.meta), clip.camera, clip.accessory, clip.meta.get("offset_state", 0))), clip.size
        self.stabiliser = flowstate.Stabiliser(clip.path, clip.meta, self.lenses, clip.size, GRID)
        self.times, self.sweep = self.stabiliser.times, self.stabiliser.sweep
        self.exposure = exposures(clip)
        self.prepare()

    def prepare(self):
        az, el = 2 * np.pi * (1 - np.arange(GRID[0]) / GRID[0]), np.pi * (.5 - np.arange(GRID[1])[:, None] / (GRID[1] - 1))
        self.directions = np.stack(np.broadcast_arrays(np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)), -1)
        self.rays = [self._rays(l) for l in self.lenses]

    def _rays(self, l):
        """Unit vectors in the lens's axes for the pixels of TABLE, by Newton's method"""
        l = l.resized(*self.src)
        u, v = np.meshgrid(*(np.linspace(0, n - 1, k) for n, k in zip(self.src, TABLE)))
        x, y = (u - l.c[0]) / l.f[0], (v - l.c[1]) / l.f[1]
        limit = np.tan(np.radians(100) / 2) * 2 / (1 + l.xi)                       # keeps the corners, which no light reaches, finite
        at = lambda a, b: lens.project(l, *self._ray(a, b), np.pi)[:2]
        s = np.maximum(1, np.hypot(x, y) / limit)
        a, b = x / s, y / s
        for _ in range(12):
            (p, q), (pa, qa), (pb, qb) = at(a, b), at(a + 1e-5, b), at(a, b + 1e-5)
            A, B, C, D = (pa - p) / 1e-5, (pb - p) / 1e-5, (qa - q) / 1e-5, (qb - q) / 1e-5
            det = A * D - B * C
            det = np.where(abs(det) < 1e-9, 1e-9, det)
            du, dv = u - p, v - q
            a, b = a + np.clip((D * du - B * dv) / det, -.2, .2), b + np.clip((A * dv - C * du) / det, -.2, .2)
            s = np.maximum(1, np.hypot(a, b) / 3)
            a, b = a / s, b / s
        return np.stack(self._ray(a, b), -1)

    @staticmethod
    def _ray(a, b):
        """The direction whose stereographic image is (a, b)"""
        r2 = (a * a + b * b) / 4
        return a / (1 + r2), b / (1 + r2), (1 - r2) / (1 + r2)

    def _attitude(self, i, n):
        return self.stabiliser.track.at(flowstate.row_times(self.times[i, n], self.sweep))

    def world(self, i, n):
        """(H, W, 3) of GRID for lens i: u and v from 0 to 1, and 1 inside the lens"""
        q, l, d = self._rows(i, n), self.lenses[i].resized(*self.src), self.directions
        at = np.full(GRID[::-1], .5)
        for _ in range(3):                                                 # the row decides the attitude, and the attitude the row
            p = q[np.clip(np.rint(at * (len(q) - 1)), 0, len(q) - 1).astype(int)]
            t = 2 * np.cross(p[..., :3], d)
            u, v, ok = lens.project(l, *np.moveaxis(d + p[..., 3:] * t + np.cross(p[..., :3], t), -1, 0), np.radians(196))
            at = np.where(ok, v / (self.src[1] - 1), .5)
        u = u / (self.src[0] - 1)
        ok &= (u > 0) & (u < 1) & (at > 0) & (at < 1)
        return np.stack([np.where(ok, u, 0), np.where(ok, at, 0), ok], -1).astype(np.float32)

    def _rows(self, i, n):
        """Quaternions that turn the world into lens i, for the rows of TABLE"""
        q = flowstate.mul(self.stabiliser.mounts[i], self._attitude(i, n))
        k = np.linspace(0, len(q) - 1, TABLE[1])
        lo = np.minimum(k.astype(int), len(q) - 2)
        q = q[lo] + (k - lo)[:, None] * (q[lo + 1] - q[lo])
        return q / np.linalg.norm(q, axis=1, keepdims=True)

    def table(self, i, n):
        """Coordinates in GRID of the pixels of TABLE"""
        q, r = self._rows(i, n), self.rays[i]
        t = 2 * np.cross(r, q[:, None, :3])                                # the inverse of the rotation in flowstate.lens_map
        x, y, z = np.moveaxis(r + q[:, None, 3:] * t + np.cross(t, q[:, None, :3]), -1, 0)
        return ((2 * np.pi - np.arctan2(y, x)) / (2 * np.pi) * GRID[0]) % GRID[0], (.5 - np.arcsin(np.clip(z, -1, 1)) / np.pi) * (GRID[1] - 1)

    def basis(self, i, n, v, hertz):
        """complex (harmonics, ...): the pulse a row at height v (0 to 1) saw, averaged over its exposure"""
        k = np.arange(1, HARMONICS + 1).reshape(-1, *(1,) * np.ndim(v))
        return np.sinc(k * hertz * self.exposure[i, n]) * np.exp(2j * np.pi * k * hertz * (self.times[i, n] + (v - .5) * self.sweep))


def pictures(clip, start, count):
    """(2, SMALL, RGB) pictures of both lenses, left first, 0 to 1"""
    done = 0
    if gpu := render._on_gpu(clip):
        with render._alone() as alone, contextlib.suppress(ValueError):                     # the same pictures; if it fails, the processor goes on
            for pic in _pictures(clip, start, count, gpu) if alone else ():
                yield pic
                done += 1
    if done < count:
        yield from _pictures(clip, start + done, count - done)


def _pictures(clip, start, count, gpu=()):
    w, h = SMALL
    g = ";".join(f"[0:v:{t}]trim=end_frame={count},format={clip.pix_fmt},scale={w}:{h}:flags=area:in_color_matrix=bt709:in_range={'pc' if clip.full_range else 'tv'}:out_range=pc,format=rgb48le[{n}]"
                 for n, t in (("l", 1), ("r", 0)))
    said = tempfile.TemporaryFile()
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", *gpu, *render._seek(clip, start), "-i", str(clip.path), "-filter_complex", g + ";[l][r]vstack=shortest=1[o]",
                          "-map", "[o]", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"], stdout=subprocess.PIPE, stderr=said if gpu else None)
    try:
        for i in range(count):
            data = p.stdout.read(2 * w * h * 6)
            if len(data) < 2 * w * h * 6 or os.fstat(said.fileno()).st_size:               # ffmpeg only leaves out what the chip could not decode
                raise ValueError(f"could not decode frame {start + i}")
            yield np.frombuffer(data, "<u2").reshape(2, h, w, 3) / np.float32(65535)
    finally:
        p.kill()
        p.wait()
        said.close()


def follow(geometry, pics, start, count):
    """The brightness of every direction of the world: log values (n, 2, H, W, RGB), row heights (n, 2, H, W), and which are usable"""
    shape = count, 2, GRID[1], GRID[0]
    values, rows, good = np.empty((*shape, 3), np.float16), np.empty(shape, np.float16), np.empty(shape, bool)          # half floats: a long clip has many
    for n, pic in enumerate(pics):
        maps = np.stack([geometry.world(i, start + n) for i in (0, 1)])
        v = np.stack([cv2.remap(p, m[..., 0] * (SMALL[0] - 1), m[..., 1] * (SMALL[1] - 1), cv2.INTER_LINEAR) for p, m in zip(pic, maps)])
        values[n], rows[n] = np.log(np.maximum(v, DARK / 2)), maps[..., 1]
        good[n] = (maps[..., 2] > 0) & (v.min(-1) > DARK) & (v.max(-1) < BRIGHT)
    return values, rows, good


def beat(hertz, fps):
    """How often per second the same row sees the same phase again: near 0 the bands stand still"""
    return abs(hertz - round(hertz / fps) * fps)


def _smooth(a, sigma=1.7):
    """Over neighbouring directions; (H, W, ...)"""
    r = int(3 * sigma)
    b = np.concatenate([a[:, -r:], a, a[:, :r]], 1).reshape(a.shape[0], a.shape[1] + 2 * r, -1)
    b = np.dstack([cv2.GaussianBlur(b[..., i:i + 4], (0, 0), sigma, borderType=cv2.BORDER_REPLICATE).reshape(*b.shape[:2], -1) for i in range(0, b.shape[2], 4)])
    return b[:, r:-r].reshape(a.shape)


def fit(geometry, start, seen, middle, half, hertz, one=False):
    """The light around frame `middle` (counted from start): complex (H, W, harmonics, RGB), and how much of the picture's changes it explains.
    one: for one light of the same phase and colour everywhere"""
    values, rows, good = seen
    lo, hi = max(0, middle - half), min(len(values), middle + half + 1)
    t, k, slow = np.arange(lo, hi), 2 * HARMONICS, 3
    ok = good[lo:hi].reshape(hi - lo, -1).T
    seen_enough = np.flatnonzero(ok.sum(1) > .6 * len(t))
    g, r = np.zeros((ok.shape[0], k, k), np.float32), np.zeros((ok.shape[0], k, 3), np.float32)
    if len(seen_enough):
        ok, y = ok[seen_enough], values[lo:hi].reshape(hi - lo, -1, 3)[:, seen_enough].transpose(1, 0, 2).astype(float)          # directions, frames, RGB
        z = np.stack([np.stack([geometry.basis(i, start + n, rows[n, i].astype(float), hertz) for i in (0, 1)], 1) for n in t]).reshape(hi - lo, HARMONICS, -1)
        z = z[..., seen_enough].transpose(2, 0, 1)
        s = np.broadcast_to((t - (lo + hi - 1) / 2) / max(1, (hi - lo) / 2), ok.shape)[..., None]
        X = np.concatenate([s * 0 + 1, s, s * s, z.real, z.imag], 2)
        window = (np.cos((t - middle) / (half + 1) * np.pi / 2) ** 2 * ok)
        w = window
        for turn in range(3):
            W = (X * w[..., None]).transpose(0, 2, 1)
            G, b = W @ X, W @ y
            G[:, range(slow), range(slow)] += 1e-6
            P = np.linalg.solve(G[:, :slow, :slow], np.concatenate([G[:, :slow, slow:], b[:, :slow]], 2))      # takes the slow changes out
            g1, r1 = G[:, slow:, slow:] - G[:, slow:, :slow] @ P[..., :k], b[:, slow:] - G[:, slow:, :slow] @ P[..., k:]
            if turn == 2:
                break
            a = np.linalg.solve(g1 + np.eye(k) * .3, r1)          # this direction alone, to see what does not fit
            e = np.sqrt(((y - X @ np.concatenate([P[..., k:] - P[..., :k] @ a, a], 1)) ** 2).mean(-1))
            size = np.maximum((w * e).sum(1) / np.maximum(w.sum(1), 1e-6), .004)[:, None]
            w = window / (1 + (e / (2 * size)) ** 2)
        trust = 1 / (size[..., None] ** 2 * 8)                                    # neighbouring frames err alike, so they count as fewer
        g[seen_enough], r[seen_enough] = g1 * trust, r1 * trust
    prior = np.diag(np.tile((np.arange(1, HARMONICS + 1) / .4) ** 2, 2)).astype(np.float32)
    g, r = (m.reshape(2, GRID[1], GRID[0], k, -1).sum(0) for m in (g, r))
    if one:
        a, e = _one_lamp(g, r, prior)
    else:
        g, r = _smooth(g) * 6, _smooth(r) * 6
        a = np.linalg.solve(g + prior, r)
        e = float((a * r).sum())
    return a[..., :HARMONICS, :] - 1j * a[..., HARMONICS:, :], e


def _one_lamp(g, r, prior):
    """The solution when the light has one phase and colour everywhere and only its share varies. Far fewer unknowns, for bands
    that hardly move, where the scene itself passes for light"""
    wide = [_smooth(m, 4.) * 6 for m in (g, r)]
    share = np.ones(g.shape[:2], np.float32)
    for _ in range(4):
        s = share[..., None, None]
        G, R = (s * s * g).sum((0, 1)) / 20 + prior, (s * r).sum((0, 1)) / 20
        a = np.linalg.solve(G, R)
        share = np.clip(((wide[1] * a).sum((2, 3)) + 4) / (np.einsum("ic,hwij,jc->hw", a, wide[0], a, optimize=True) + 4), 0, 3)
    return share[..., None, None] * a, float((a * R).sum())


def _half(hertz, fps):
    """Frames on each side of a fit: a second, or enough for the bands to pass once, 5 seconds at most"""
    return int(round(fps * min(5., max(1., 1.2 / max(beat(hertz, fps), 1e-3)))))


def fit_all(geometry, start, seen, hertz, fps, limit=None):
    """fit at every STEP of the frames. limit: only near places where score is above it, for bands that jump; None when there are none"""
    n, half = len(seen[0]), _half(hertz, fps)
    at = np.unique(np.linspace(0, n - 1, max(2, int(np.ceil(n / fps / STEP)) + 1)).round().astype(int))
    places, use, best = [], np.ones(len(at), bool), 0.
    if limit is not None:
        few = max(1, round((n - 1) / fps / APART))
        places = np.unique(np.linspace(min(half, n // 2), max(n - 1 - half, n // 2), few + 1).round().astype(int))
        scores = np.array([score(geometry, start, seen, hertz, fps, m) for m in places])
        best, use = scores.max(), scores[abs(at[:, None] - places).argmin(1)] > limit
        if not use.any():
            return None
    none = np.zeros((GRID[1], GRID[0], HARMONICS, 3), np.complex64)
    return Light(hertz, best, start + at, np.stack([fit(geometry, start, seen, m, half, hertz, one=beat(hertz, fps) < JUMP)[0] if u else none for m, u in zip(at, use)]))


def gains(geometry, light, n):
    """(2, TABLE, RGB): what to multiply both lenses' pictures of frame n with"""
    k = np.interp(n, light.at, np.arange(len(light.at)))
    lo = min(int(k), max(0, len(light.at) - 2))
    wave = light.wave[lo] + (k - lo) * (light.wave[min(lo + 1, len(light.at) - 1)] - light.wave[lo])
    a = np.concatenate([wave.real, wave.imag], 2).reshape(*wave.shape[:2], -1).astype(np.float32)
    a, out = np.concatenate([a, a[:, :1]], 1), []
    v = np.linspace(0, 1, TABLE[1])
    for i in (0, 1):
        x, y = (c.astype(np.float32) for c in geometry.table(i, n))
        got = np.dstack([cv2.remap(a[..., j:j + 3], x, y, cv2.INTER_LINEAR) for j in range(0, a.shape[2], 3)]).reshape(TABLE[1], TABLE[0], 2, HARMONICS, 3)
        z = geometry.basis(i, n, v, light.hertz).T[:, None, :, None]                                       # rows, 1, harmonics, 1
        change = (got[:, :, 0] * z.real - got[:, :, 1] * z.imag).sum(2)
        level = ((got ** 2).sum(2) * abs(z) ** 2).sum(2) / 4                                            # keeps the mean of the light, not of its logarithm
        out.append(np.exp(level - change))
    return np.stack(out).astype(np.float32)


def score(geometry, start, seen, hertz, fps, at):
    """How much more of the changes around frame `at` (counted from start) the light explains than frequencies near it, which no lamp has. Only for bands that
    jump from frame to frame: few things in a scene do (a fan can), and not row by row with the mains, but any can stand or crawl like the others."""
    explained = lambda f: fit(geometry, start, seen, at, _half(hertz, fps), f)[1]
    return explained(hertz) / max(max(explained(hertz + d) for d in (-6, -4.5, -3, 3, 4.5, 6) if beat(hertz + d, fps) >= JUMP), 10)                  # 10: a picture that stands still has nothing to explain


def seen_by_itself(fps):
    """The lights that can be told from the scene at this frame rate, in Hz"""
    return [h for h in (100, 120) if beat(h, fps) >= JUMP]


class Lamp:
    """What render takes: the gains of each frame"""

    def __init__(self, clip, geometry, light):
        self.clip, self.geometry, self.light = clip, geometry, light
        self.free, self.scratch = collections.defaultdict(list), {}

    def _room(self, like):
        """An array like this one in memory that nobody holds any more: fresh pages for every picture take as long as the arithmetic"""
        memory = self.free[like.nbytes].pop() if self.free[like.nbytes] else bytearray(like.nbytes)
        a = np.frombuffer(memory, np.uint8)
        weakref.finalize(a, self.free[like.nbytes].append, memory).atexit = False
        return a.view(like.dtype).reshape(like.shape)

    def texture(self, n):
        """The kernels' `gains` image, float32 (6 * rows, columns)"""
        return gains(self.geometry, self.light, n).transpose(0, 3, 1, 2).reshape(-1, TABLE[0])

    def filters(self, folder):
        return filters(folder, self.clip)

    def steps(self):
        return steps(self.clip)

    def correct(self, planes, n):
        """Nearly what the kernels do, for the stitches that look at the pictures: [y] or [y, u, v] of both lenses (2, h, w). The change is reckoned at a quarter of the size"""
        top, low, ys, cs, middle = _codes(self.clip)
        table, out = gains(self.geometry, self.light, n), [self._room(p) for p in planes]
        h, w = planes[0].shape[1:]
        size = w // 4, h // 4
        place = np.array([[(TABLE[0] - 1) / size[0], 0, (TABLE[0] - 1) / size[0] / 2], [0, (TABLE[1] - 1) / size[1], (TABLE[1] - 1) / size[1] / 2]])          # as gain_at has it
        for i in (0, 1):
            small = [cv2.resize(p[i], size, interpolation=cv2.INTER_AREA).astype(np.float32) for p in planes]
            l, b, r = (small[0] - low) / ys, *((q - middle) / cs for q in small[1:] or [np.float32(middle)] * 2)
            c = np.clip(np.dstack([l + 1.5748 * r, l - .1873 * b - .4681 * r, l + 1.8556 * b]), 0, 1)
            t = np.clip((np.maximum(np.maximum(c[..., 0], c[..., 1]), c[..., 2]) - .9) / .1, 0, 1)[..., None]
            c *= (cv2.warpAffine(table[i], place, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE) - 1) * (1 - t * t * (3 - 2 * t))
            y = c @ np.array([.2126, .7152, .0722], np.float32)
            for q, o, d in zip(planes, out, [y * ys, (c[..., 2] - y) * (cs / 1.8556), (c[..., 0] - y) * (cs / 1.5748)]):
                d = self.scratch[q.shape] = cv2.resize(np.rint(d).astype(np.int16), q.shape[:0:-1], self.scratch.get(q.shape), interpolation=cv2.INTER_LINEAR)
                cv2.add(q[i], d, dst=o[i], dtype=cv2.CV_16U if top > 255 else cv2.CV_8U)
                if top > 255:
                    cv2.min(o[i], top, dst=o[i])
        return out


def find(clip, start=0, count=None, mains=None):
    """The Lamp for frames of a clip, or None when no flicker shows, and then nothing must be changed. Bands of 120 Hz at 30 frames a second, or of
    100 at 25, look like the scene and are not looked for: say mains (50 or 60) to have them removed; then nothing is tested."""
    if clip.photo:
        raise ValueError("a photo is a single moment, in which bands cannot be told from the scene")
    geometry, fps = Geometry(clip), float(Fraction(clip.rate))
    total = min(clip.frames, geometry.times.shape[1])
    candidates = [2 * mains] if mains else seen_by_itself(fps)
    if not candidates:
        return None
    around = max(_half(h, fps) for h in candidates)                                          # one frame alone says nothing
    first, last = max(0, start - around), min(total, (total if count is None else start + count) + around)
    if last - first < MIN_FRAMES:
        return None
    seen = follow(geometry, pictures(clip, first, last - first), first, last - first)
    lights = [fit_all(geometry, first, seen, h, fps, None if mains else RATIO) for h in candidates]
    light = max((l for l in lights if l), key=lambda l: l.score, default=None)
    return light and Lamp(clip, geometry, light)


def _codes(clip):
    """The largest code, black, the spans of brightness and colour, and colour's middle"""
    top = 1023 if clip.ten_bit else 255
    return (top, *((0, top, top) if clip.full_range else (v * (top + 1) // 256 for v in (16, 219, 224))), (top + 1) // 2)


def kernels(clip, i):
    """The program for lens i (0 left, 1 right)"""
    top, low, ys, cs, middle = _codes(clip)
    numbers = dict(TOP=top, UNIT=65535 if clip.ten_bit else 255, LOW=low, YS=ys, CS=cs, MIDDLE=middle)
    return f"#define LENS {i}\n" + "".join(f"#define {k} {v}.0f\n" for k, v in numbers.items()) + (render.KERNELS / "lampflicker.cl").read_text()


def steps(clip):
    """`filters` as chip.Steps, and the names of the planes after them"""
    w, h = clip.size
    return [chip.Step(kernels(clip, i), f"flicker_{p}", [*(f"{l}{q}" for q in (p, *rest)), "gains"], f"{l}{p}c", (w, h) if p == "y" else (w // 2, h // 2))
            for i, l in enumerate("lr") for p, rest in (("y", "uv"), ("u", "yv"), ("v", "yu"))], [f"{l}{p}c" for l in "lr" for p in "yuv"]


def filters(folder, clip, suffix="c"):
    """ffmpeg filters that take [ly] [lu] [lv] [ry] [ru] [rv] and [gains], all on the GPU, to the same names with `suffix`"""
    out = ["[gains]split=6" + "".join(f"[gains{l}{p}]" for l in "lr" for p in "yuv")]
    for i, l in enumerate("lr"):
        file = programs.file(folder, f"lampflicker{l}", kernels(clip, i))
        out += [f"[{l}{p}]split=3" + "".join(f"[{l}{p}_{q}]" for q in "yuv") for p in "yuv"]
        for p, rest in (("y", "uv"), ("u", "yv"), ("v", "yu")):
            out.append("".join(f"[{l}{a}_{p}]" for a in (p, *rest)) + f"[gains{l}{p}]program_opencl=source={file}:kernel=flicker_{p}:inputs=4[{l}{p}{suffix}]")
    return out
