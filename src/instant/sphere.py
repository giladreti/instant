"""Looking around in a clip without stitching it: flat views straight from the decoded lens pictures, in the directions of the stitched
picture, and the arithmetic of directions. For what looks at pictures but makes none, see track.py.

A direction is a unit vector (right, up, back); yaw and pitch are view.View's, so (0, 0) is the middle of the panorama."""
import functools
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import cv2
import numba
import numpy as np

from . import alpha, color, jpeg, render

F = np.float32


# --- directions

def direction(yaw, pitch):
    y, p = np.radians(yaw), np.radians(pitch)
    return np.stack([np.sin(y) * np.cos(p), np.sin(p) * np.ones_like(y), -np.cos(y) * np.cos(p)], -1)


def angles(v):
    """(yaw, pitch) in degrees"""
    v = np.asarray(v, float)
    return np.degrees(np.arctan2(v[..., 0], -v[..., 2])), np.degrees(np.arctan2(v[..., 1], np.hypot(v[..., 0], v[..., 2])))


def apart(a, b):
    """Degrees between directions"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a * b).sum(-1)))


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def between(a, b, k):
    """The part k of the way from a to b, and beyond it for k > 1"""
    angle = math.radians(float(apart(a, b)))
    if angle < 1e-6 or angle > 3.1:
        return np.asarray(a, float)
    return unit((np.sin((1 - k) * angle) * np.asarray(a) + np.sin(k * angle) * np.asarray(b)) / math.sin(angle))


def axes(v, up=None):
    """A camera's axes (right, up, back) as columns, looking at v. up: what it should have up, by default the sky. Straight up or down
    any direction would do; one from the view before keeps the picture from spinning there"""
    back = -unit(v)
    right = np.cross((0., 1., 0.) if up is None else up, back)
    if np.linalg.norm(right) < 1e-6:
        right = np.cross((0., 0., -1.) if abs(back[1]) > .9 else (0., 1., 0.), back)
    right = unit(right)
    return np.stack([right, np.cross(back, right), back], -1)


class Look:
    """A square flat view: its axes, field of view in degrees and pixels"""

    def __init__(self, axes, fov, size):
        self.axes, self.fov, self.size, self.half = axes, fov, size, math.tan(math.radians(fov) / 2)

    def rays(self, x, y):
        """Directions of places in the picture, in pixels from its upper left corner"""
        x, y = (2 * np.asarray(x, float) / self.size - 1) * self.half, (1 - 2 * np.asarray(y, float) / self.size) * self.half
        return unit(np.stack([x, y, -np.ones_like(x)], -1) @ self.axes.T)

    def places(self, v):
        """Where directions are in the picture: x, y, and whether they are in front of the camera"""
        c = np.asarray(v, float) @ self.axes
        d = np.maximum(-c[..., 2], 1e-6)
        return (c[..., 0] / d / self.half + 1) * self.size / 2, (1 - c[..., 1] / d / self.half) * self.size / 2, c[..., 2] < -.01


# --- pictures

STEP = 8                                 # pixels between the places that are worked out in full


@numba.njit(cache=True, fastmath=True, nogil=True)
def _where(t, a, b, m, table):
    """What the table, (h, w, 5), has for the place (a, b) of the view: u, v of both lenses and the left one's weight"""
    h, w = table.shape[:2]
    x, y, z = m[0, 0] * a + m[0, 1] * b - m[0, 2], m[1, 0] * a + m[1, 1] * b - m[1, 2], m[2, 0] * a + m[2, 1] * b - m[2, 2]
    lon, lat = np.arctan2(-x, z) / (2 * np.pi), np.arccos(y / np.sqrt(x * x + y * y + z * z)) / np.pi
    fx, fy = (lon % 1.) * w, min(max(lat * (h - 1), 0.), h - 1.001)
    x0, y0 = int(fx), int(fy)
    fx, fy, x0 = fx - x0, fy - y0, x0 % w
    x1 = (x0 + 1) % w
    for k in range(5):
        t[k] = (table[y0, x0, k] * (1 - fx) + table[y0, x1, k] * fx) * (1 - fy) + (table[y0 + 1, x0, k] * (1 - fx) + table[y0 + 1, x1, k] * fx) * fy


@numba.njit(cache=True, fastmath=True, nogil=True)
def _map(n, m, half, table):
    """_where for every pixel of a view, (5, n, n). m: from the view's axes to the lens maps' sphere"""
    out, cells = np.empty((5, n, n), np.float32), (n + STEP - 1) // STEP
    t, place = np.empty(5, np.float32), lambda i: ((2 * i + 1) / n - 1) * half
    grid = np.empty((cells + 1, cells + 1, 5), np.float32)
    for i in range(cells + 1):
        for j in range(cells + 1):
            _where(grid[i, j], place(j * STEP), -place(i * STEP), m, table)
    for i0 in range(cells):
        for j0 in range(cells):
            p, q, r, s = grid[i0, j0], grid[i0, j0 + 1], grid[i0 + 1, j0], grid[i0 + 1, j0 + 1]
            even, i1, j1 = True, min(i0 * STEP + STEP, n), min(j0 * STEP + STEP, n)
            for k in range(5):                         # in between it is a plane, but for the edges of what a lens sees, the poles and where the lenses meet
                even &= abs(p[k] + s[k] - q[k] - r[k]) < (.0004 if k < 4 else .02) and abs(p[k] - s[k]) + abs(q[k] - r[k]) < .2
            for i in range(i0 * STEP, i1):
                if even:
                    f = np.float32((i - i0 * STEP) / STEP)
                    for k in range(5):
                        first, last = p[k] * (1 - f) + r[k] * f, q[k] * (1 - f) + s[k] * f
                        for j in range(j0 * STEP, j1):
                            out[k, i, j] = first + (last - first) * np.float32((j - j0 * STEP) / STEP)
                else:
                    for j in range(j0 * STEP, j1):
                        _where(t, place(j), -place(i), m, table)
                        out[:, i, j] = t
    return out


def _view(n, m, half, table, planes, colour):
    """uint8 (n, n, 3)"""
    maps, seen = _map(n, m, half, table), []
    for lens, weight in ((0, maps[4]), (1, 1 - maps[4])):
        if weight.max() > .001:
            at = lambda p: cv2.remap(p, maps[2 * lens] * p.shape[1] - .5, maps[2 * lens + 1] * p.shape[0] - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            seen.append((cv2.merge([at(p) for p in planes[lens]]), weight))
    mixed = seen[0][0] if len(seen) == 1 else cv2.blendLinear(seen[0][0], seen[1][0], seen[0][1], seen[1][1])
    return cv2.transform(mixed, colour)


class Frame:
    """One moment of a clip, ready to be looked at from its middle"""

    def __init__(self, n, planes, table, turn, colour, sharp):
        """planes: per lens three uint8 pictures. table: (h, w, 5), see _where. turn: from the stitched picture's sphere to the lens maps'. sharp: pixels per degree"""
        self.n, self.levels, self.table, self.turn, self.colour, self.sharp = n, [planes], table, turn, colour, sharp
        self.lock = threading.Lock()

    def see(self, look):
        """The picture, uint8 (size, size, 3), RGB"""
        k = 0                                          # as small a lens picture as the view needs, so that nothing flickers
        while k < 3 and self.sharp * look.fov / look.size > 1.5 * 2 ** k:
            k += 1
        with self.lock:
            while len(self.levels) <= k:
                self.levels.append([tuple(cv2.resize(p, (p.shape[1] // 2, p.shape[0] // 2), interpolation=cv2.INTER_AREA) for p in lens) for lens in self.levels[-1]])
        return _view(look.size, self.turn @ look.axes, look.half, self.table, self.levels[k], self.colour)

    def panorama(self, width):
        """The whole sphere, uint8 (width / 2, width, 3), RGB: a picture to draw on, not a stitch"""
        out = np.empty((width // 2 * width, 3), np.uint8)
        for look, here, x, y in _faces(width):
            out[here] = cv2.remap(self.see(look), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).reshape(-1, 3)[:len(here)]
        return out.reshape(width // 2, width, 3)


@functools.lru_cache(1)
def _faces(width):
    """The six flat views a panorama is made of: each with the pixels it gives and where those are in it"""
    yaw, pitch = np.meshgrid(((np.arange(width) + .5) / width - .5) * 360, (.5 - (np.arange(width // 2) + .5) * 2 / width) * 180)
    v = direction(yaw, pitch).reshape(-1, 3)
    looks = [Look(axes(a), 92, max(16, width * 2 // 5)) for a in ((0, 0, -1), (1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 1, 0), (0, -1, 0))]
    nearest, out = np.stack([v @ -k.axes[:, 2] for k in looks]).argmax(0), []
    for i, k in enumerate(looks):
        here = np.nonzero(nearest == i)[0]
        n = -(-len(here) // 1024) * 1024                                       # in rows, as OpenCV takes no picture that is wider than 32767
        out.append((k, here, *(np.resize(a - .5, n).astype(F).reshape(-1, 1024) for a in k.places(v[here])[:2])))
    return out


class Clip:
    """The frames of a clip or photo, to be looked at in any order. The directions are those of a stitch with the same options."""

    def __init__(self, clip, stabilise=True, lock=False):
        self.clip, self.rate = clip, Fraction(clip.rate)
        self.template = t = render.Template(clip, (3840, 1920), stabilise, lock)
        self.weight = alpha.weights(t.lenses, t.uv, t.masks, render.MAP, bottom=t.bottom)
        self.sharp = clip.size[1] / t.lenses[0].fov
        m = color.matrix(clip.full_range, False, clip.space[0])
        r = m[:16].reshape(4, 4).T[:3].astype(float)                          # of values from 0 to 1
        self.colour = np.eye(3, 4, dtype=F) if clip.photo else np.column_stack([r[:, :3], (r[:, 3] - (r[:, 1] + r[:, 2]) * m[16]) * 255]).astype(F)
        self._keys = self._one = None

    @property
    def keys(self):
        """The frames that can be decoded by themselves"""
        if self._keys is None:
            self._keys = [0] if self.clip.photo else _keys(self.clip)
        return self._keys

    def frame(self, n):
        if not (self._one and self._one.n == n):       # one after the other is asked of the frame on the screen
            self._one = next(self.frames([n]))
        return self._one

    def frames(self, numbers):
        """Frames in the order of `numbers`, which may run backwards. The next ones are decoded while one is looked at"""
        parts, numbers = [], list(numbers)
        for n in numbers:                              # what lies between two keyframes is decoded in one go
            home = np.searchsorted(self.keys, n, "right")
            if parts and parts[-1][0] == home:
                parts[-1][1].append(n)
            else:
                parts.append((home, [n]))
        with ThreadPoolExecutor(1) as ahead:
            jobs = []
            try:
                for i, (_, part) in enumerate(parts):
                    jobs = jobs or [ahead.submit(self._read, part)]
                    if i + 1 < len(parts):
                        jobs.append(ahead.submit(self._read, parts[i + 1][1]))
                    got = jobs.pop(0).result()
                    for n in part:
                        yield self._ready(n, got[n])
                        del got[n]
            finally:
                for j in jobs:
                    j.cancel()

    def _read(self, numbers):
        if self.clip.photo:
            p, w = jpeg.decode(self.clip.path.read_bytes()), self.clip.size[0]
            return {n: [tuple(np.ascontiguousarray(p[:, i * w:(i + 1) * w, k]) for k in range(3)) for i in (0, 1)] for n in numbers}
        with ThreadPoolExecutor(2) as pool:            # the left lens is the second track
            a, b = pool.map(lambda track: _decode(self.clip, track, sorted(set(numbers)), self.keys), (1, 0))
        return {n: [a[n], b[n]] for n in numbers}

    def _ready(self, n, planes):
        uv, rotation = self.template.geometry(n)
        table = np.dstack([uv[0][..., :2], uv[1][..., :2], self.weight]).astype(F)
        return Frame(n, planes, table, np.asarray(rotation, float).reshape(4, 4)[:3, :3].T, self.colour, self.sharp)


def _keys(clip):
    """Numbers of the keyframes, from the file's index"""
    import av
    out, rate = [], Fraction(clip.rate)
    with av.open(str(clip.path)) as f:
        s = f.streams.video[0]
        first, at = s.start_time or 0, 0
        while at < clip.frames:
            try:
                f.seek(first + round(at / rate / s.time_base), stream=s, backward=False)
            except av.error.FFmpegError:               # there is none any more
                break
            p = next(f.demux(s), None)
            if p is None or p.pts is None or not p.is_keyframe:
                break
            n = round((p.pts - first) * s.time_base * rate)
            if out and n <= out[-1]:
                break
            out.append(n)
            at = n + 1
    return out or [0]


def _decode(clip, track, numbers, keys):
    """{number: (y, u, v)} of one lens, 8 bits"""
    import av
    rate, out = Fraction(clip.rate), {}
    with av.open(str(clip.path)) as f:
        s = f.streams.video[track]
        s.thread_type, s.codec_context.thread_count = "SLICE", 2
        if set(numbers) <= set(keys):
            s.codec_context.skip_frame = "NONKEY"
        first = s.start_time or 0
        f.seek(first + round(numbers[0] / rate / s.time_base), stream=s, backward=True)
        for frame in f.decode(s):
            n = round((frame.pts - first) * s.time_base * rate)
            if n in numbers:
                planes = []
                for p in frame.planes[:3]:
                    a = np.frombuffer(p, np.dtype("<u2") if clip.ten_bit else np.uint8).reshape(p.height, -1)[:, :p.width]
                    planes.append((a >> 2).astype(np.uint8) if clip.ten_bit else a.copy())
                out[n] = tuple(planes)
            if n >= numbers[-1]:
                break
    if len(out) < len(numbers):
        raise ValueError(f"could not decode frame {min(set(numbers) - set(out))}")
    return out
