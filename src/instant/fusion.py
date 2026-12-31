"""Image fusion, `bcv::FisheyeImageFusionCpu` with the "mgp" algorithm: gains on a coarse sphere that make the two lenses agree
in colour at the seam and fade out away from it. float32 in the SDK's order of operations."""
import cv2
import numpy as np

from . import native
from .alpha import F, acosf, cosf, sinf

W, H = 200, 100                          # the gain maps
PAD = 6                                  # columns repeated at both ends while solving
WIDE = W + 2 * PAD
BAND = slice(48, 52)                     # rows of the sphere, turned so that the seam is its equator, that are compared
FINE = 800, 16                           # the size at which the band is read from the pictures
TOP, ROWS = 40, 20                       # the rows that are corrected
LIMIT = {"X4": np.inf}                   # mean square difference of colours that are judged to be the same; 6400 for the others
OWN = (0, 12), (8, 20)                   # of these, the rows of each lens; both have rows 8 to 11
# Factors of red from v, blue from u, green from v, green from u, in 1/16384; per matrix for full range, 8 bit and 10 bit video range
COLOURS = {"bt709": ((25802, 30402, 7670, 3069), (29372, 34610, 8731, 3494), (29459, 34711, 8757, 3504)),
           "bt601": ((22970, 29032, 11700, 5638), (26149, 33050, 13320, 6419), (26226, 33148, 13359, 6438)),
           "bt2020": ((24160, 30825, 9361, 2696), (27503, 35091, 10657, 3069), (27584, 35194, 10688, 3078))}
LUMA = (1 << 14, 0), (19077, 16), (19133, 4096)                                     # factor and black for the same three


# --- geometry

def turned(sign):
    """Where each point of the sphere is after a quarter turn; x counts from 1, for a picture with a column added at both ends"""
    c, s = np.array([-1287930578], np.int32).view(F)[0], F(sign)
    pi, pi2 = F(3.1415927), F(6.2831855)
    a, b = (np.arange(H).astype(F) * pi / F(H))[:, None], (np.arange(W).astype(F) * pi2 / F(W))[None]
    p, q, z = cosf(b) * sinf(a), sinf(a) * sinf(b), cosf(a)
    x, y, z = (p * c + q * F(0)) + z * s, (p * F(0) + q) + z * F(0), (p * -s + q * F(0)) + z * c
    lat, lon = acosf(z), acosf(x / np.sqrt((x * x + y * y) + F(1e-10)))
    lon = np.where(y < 0, pi2 - lon, lon)
    return np.minimum(F(W - 1), lon * F(W) / pi * F(.5)) + F(1), np.minimum(F(H - 1), lat * F(H - 1) / pi)


def lenses(table):
    """The two lens maps, in units of a lens's picture, from the merged one"""
    return np.stack([table[..., 0] * F(2), table[..., 1]], -1), np.stack([(table[..., 2] - F(.5)) * F(2), table[..., 3]], -1)


def _around(m):
    return np.concatenate([m[:, -1:], m, m[:, :1]], 1)


def band(m, grid):
    """The lens map along the seam (0x64f1d40)"""
    return cv2.remap(_around(m), grid[0][BAND], grid[1][BAND], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def _finer(m):
    """The band's map for every point that is read (0x64f5500)"""
    h, w = m.shape[:2]
    x = np.arange(FINE[0]).astype(F) * F((w - 1.) / (FINE[0] - 1.))
    y = np.minimum(np.arange(FINE[1]).astype(F) * F((h - 1.) / (FINE[1] - 1.)), F(h - 1))
    i, j, one = x.astype(int), y.astype(int), F(1)
    a, b = (i.astype(F) + (one - x))[None], np.where(y > 0, (one - y) + j.astype(F), one).astype(F)[:, None]
    ab = a * b
    m = np.stack([m[j][:, (i + 1) % w], m[j][:, i], m[np.minimum(j + 1, h - 1)][:, i], m[np.minimum(j + 1, h - 1)][:, (i + 1) % w]])
    k = [k[..., None] for k in (b - ab, ab, a - ab, ((one - a) - b) + ab)]
    return ((m[0] * k[0] + k[1] * m[1]) + m[2] * k[2]) + k[3] * m[3]


def _read(plane, at):
    """Bilinear, position 0 the first pixel's; cut off to a whole number (SlerpNorm00OnPtr)"""
    h, w = plane.shape
    one = F(1)
    x, y = np.minimum(at[..., 0] * F(w), F(w) - one), np.minimum(at[..., 1] * F(h), F(h) - one)
    i, j = np.maximum(x, 0).astype(int), np.maximum(y, 0).astype(int)
    a, b = np.where(x > 0, x - i.astype(F), F(0)), np.where(y > 0, y - j.astype(F), F(0))
    i1, j1 = np.minimum(i + 1, w - 1), np.minimum(j + 1, h - 1)
    p = lambda y, x: plane[y, x].astype(F)                        # only the points: the plane is large
    return (((p(j, i1) * a + p(j, i) * (one - a)) * (one - b)) + (p(j1, i1) * a + p(j1, i) * (one - a)) * b).astype(np.int32)


def _read_photo(picture, at):
    """The same from a picture of several channels: every product is rounded to 8 bits, half to even (0x6514680)"""
    h, w = picture.shape[:2]
    one = F(1)
    x, y = np.maximum(np.minimum(at[..., 0] * F(w), F(w) - one), F(0)), np.maximum(np.minimum(at[..., 1] * F(h), F(h) - one), F(0))
    i, j = x.astype(int), y.astype(int)
    a, b = (x - i.astype(F))[..., None], (y - j.astype(F))[..., None]
    i1, j1 = np.minimum(i + 1, w - 1), np.minimum(j + 1, h - 1)
    mix = lambda p, q, k: np.minimum(np.rint(p.astype(F) * (one - k)) + np.rint(q.astype(F) * k), F(255))
    return mix(mix(picture[j, i], picture[j, i1], a), mix(picture[j1, i], picture[j1, i1], a), b).astype(np.uint8)


# --- the correction

def _ycc(p):
    """Luma and chroma of blue, green, red (fillAAndB)"""
    b, g, r = (p[..., i].astype(F) for i in range(3))
    return np.stack([(g * F(.587) + r * F(.299)) + b * F(.114),
                     ((r * F(-.168736) + g * F(-.331264)) + b * F(.5)) + F(128),
                     ((r * F(.5) + g * F(-.418688)) + b * F(-.081312)) + F(128)], -1)


def alike(a, b, camera):
    """GetMaskNcc: where 3x3 pixels of both lenses look the same"""
    s = lambda v: cv2.boxFilter(v.astype(float).sum(2), -1, (3, 3), normalize=False)[1:-1, 1:-1]
    a, b, out = a.astype(int), b.astype(int), np.zeros(a.shape[:2], bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        same = np.maximum(s(a * b), 0).astype(F) / np.sqrt(np.maximum(s(a * a).astype(F), F(1e-8)) * np.maximum(s(b * b).astype(F), F(1e-8))) > F(.96)
    off = s((a - b) ** 2).astype(F) / F(27)
    close = same & (off < LIMIT.get(camera, 6400))
    if camera in ("X4 Air", "X5") and close.sum() / (same.sum() + 1e-6) <= .5:
        close = same
    out[1:-1, 1:-1] = close
    return out


def _dot(a, b):
    """Eigen's sum of products with SSE; the length is a multiple of 8"""
    p = (a * b).reshape(-1, 8)
    s = np.add.accumulate(p, 0, dtype=F)[-1]
    s = s[:4] + s[4:]
    s = s[:2] + s[2:]
    return s[0] + s[1]


class Solver:
    """The least squares system of globalSeamLeveling: neighbours in one lens get similar corrections, the same place in both lenses
    gets corrections that differ by the measured difference. Three right hand sides, conjugate gradients from the last solution."""

    def __init__(self):
        own = np.zeros((2, ROWS, WIDE), bool)
        for i, (a, b) in enumerate(OWN):
            own[i, a:b] = True
        order = np.moveaxis(own, 0, -1)                              # unknowns count along a row, both lenses at a time
        ids = np.full(order.shape, -1)
        ids[order] = np.arange(order.sum())
        self.ids = ids = np.moveaxis(ids, -1, 0)
        n = self.n = int(order.sum())
        near = np.full((n, 6), n)                                    # up, left, other lens (if before); other lens (if after), right, down
        pad = np.full((2, ROWS + 2, WIDE + 2), n)
        pad[:, 1:-1, 1:-1] = np.where(ids < 0, n, ids)
        at = ids[own]
        for k, (dy, dx) in ((0, (-1, 0)), (1, (0, -1)), (4, (0, 1)), (5, (1, 0))):
            near[at, k] = pad[:, 1 + dy:ROWS + 1 + dy, 1 + dx:WIDE + 1 + dx][own]
        self.both = both = slice(OWN[1][0], OWN[0][1])
        self.pair = ids[0, both].ravel(), ids[1, both].ravel()
        near[self.pair[1], 2], near[self.pair[0], 3] = self.pair
        self.near = near
        edges = (near[:, [0, 1, 4, 5]] < n).sum(1)
        one = F(.1) * F(.1)
        self.edge, self.diagonal = one, np.add.accumulate(np.full(4, one), dtype=F)[edges - 1]
        self.x = None

    def _times(self, v, a, diagonal, scale=F(1), start=None):
        """start + scale * matrix * v, one column of the lower half after the other"""
        v = np.append(v * scale, F(0))
        p = a * v[self.near]
        r = np.zeros(self.n, F) if start is None else start
        r = ((r + p[:, 0]) + p[:, 1]) + p[:, 2]
        return (r + diagonal * v[:-1]) + ((p[:, 3] + p[:, 4]) + p[:, 5])

    def __call__(self, weight, target, rounds):
        """weight: per pixel both lenses have, 0 for none"""
        k = weight > 0
        w = np.zeros(self.n, F)
        i, j = (p[k.ravel()] for p in self.pair)
        w[i] = w[j] = weight[k]
        square = w * w
        diagonal = np.where(square > 0, square + self.diagonal, self.diagonal)
        a = np.where(self.near < self.n, -self.edge, F(0)).astype(F)
        a[:, 2:4] = np.where(self.near[:, 2:4] < self.n, -square[:, None], F(0))
        inverse = F(1) / diagonal
        out = np.zeros((self.n, 3), F)
        for c in range(3):
            b = np.zeros(self.n, F)
            b[i], b[j] = weight[k] * target[k][:, c], -weight[k] * target[k][:, c]
            x = self._gradients(b, a, diagonal, inverse, self.x[:, c] if self.x is not None else np.zeros(self.n, F), 100 if self.x is None else rounds)
            s = np.add.accumulate(x.reshape(-1, 8), 0, dtype=F)[-1]
            s = s[:4] + s[4:]
            s = s[:2] + s[2:]
            out[:, c] = x - (s[0] + s[1]) / F(self.n)
        self.x = out
        return out

    def _gradients(self, b, a, diagonal, inverse, x, rounds):
        r = self._times(x, a, diagonal, F(-1), b)
        size = _dot(b, b)
        if size == 0:
            return np.zeros(self.n, F)
        limit = max(F(1e-4) * F(1e-4) * size, F(1.1754944e-38))
        if _dot(r, r) < limit:
            return x
        p = r * inverse
        now = _dot(r, p)
        for _ in range(rounds):
            t = self._times(p, a, diagonal)
            step = now / _dot(p, t)
            x, r = x + step * p, r - step * t
            if _dot(r, r) < limit:
                break
            z = inverse * r
            before, now = now, _dot(r, z)
            p = z + (now / before) * p
        return x


def _add_sides(a, width):
    return np.concatenate([a[:, -width:], a, a[:, :width]], 1)


def _join_sides(a):
    """FuseLeftAndRightSide: the repeated columns are mixed into the ends they repeat"""
    out = a[:, PAD:-PAD].copy()
    w = (np.arange(PAD).astype(F) / F(2 * PAD))[:, None]
    mix = lambda own, other, k: (other.astype(F) * (F(1) - k) + own.astype(F) * k).astype(np.uint8)
    out[:, :PAD], out[:, -PAD:] = mix(out[:, :PAD], a[:, -PAD:], w + F(.5)), mix(out[:, -PAD:], a[:, :PAD], F(1) - w)
    return out


def _blur(a):
    """myBlur: 3 across, 11 down, round the sphere"""
    return cv2.blur(_add_sides(a, 1), (3, 11))[:, 1:-1]


class Gains:
    """ImageFusionMGPCpu: from both lenses' colours at the seam to a map of gains for each lens"""

    def __init__(self, camera):
        self.camera, self.solver, self.tolerance = camera, Solver(), None
        self.back = turned(-1)
        self.gain = np.ones((2, H, W, 3), F)              # keeps row 40 of the left lens from one time to the next, as the SDK does

    def _weights(self, a, b, common):
        """Weight of each pixel both lenses have, and the number of rounds. `common`: what the colour difference is judged by"""
        d = (a.astype(int) - b)
        side = PAD + 12                                                        # lrint(H / 8)
        picked = np.sort(d[:, side:-side][common[:, side:-side]], 0)
        n = len(picked)
        if n == 0:
            return None, 0
        k = int(F(n) * F(.2))
        low, high = picked[k], picked[n - 1 - k]
        most = max(np.abs(low).max(), np.abs(high).max())
        low, high = low - 10, high + 10
        if (low + high).sum() < 0:
            high = np.maximum(high, 0)
        else:
            low = np.minimum(low, 0)
        clipped = int(np.clip(most, 20, 100))
        self.tolerance = clipped if self.tolerance is None else int(np.rint(float(F(self.tolerance)) * .98 + float(F(clipped)) * .02))
        off = np.maximum(np.maximum(low - d, d - high).max(-1), 0)
        w = (np.maximum(off, 1).astype(F) - F(1)) * (F(4) / F(self.tolerance)) + F(1)
        return np.where(off > self.tolerance, F(0), w), 25 if most > 120 else max(most - 20, 0) // 5 + 5

    def _correct(self, a, b, hole):
        """generateColorConsistencyImage on the 20 rows around the seam"""
        both = self.solver.both
        common = alike(a[both], b[both], self.camera) & ~hole
        weight, rounds = self._weights(a[both], b[both], common)
        if weight is not None:
            self.weight = weight, rounds
        elif not hasattr(self, "weight"):
            return a, b
        weight, rounds = self.weight
        x = self.solver(weight, _ycc(b[both]) - _ycc(a[both]), rounds)
        out = []
        for p, ids in zip((a, b), self.solver.ids):
            k, q = ids >= 0, p.copy()
            blue, green, red = (p[k][:, i].astype(F) for i in range(3))
            move = x[ids[k]]
            y = ((red * F(.299) + green * F(.587)) + blue * F(.114)) + move[:, 0]
            c = [(((green * f[0] + red * f[1]) + blue * f[2]) + F(128)) + move[:, i] + F(-128)
                 for i, f in ((1, (F(-.331264), F(-.168736), F(.5))), (2, (F(-.418688), F(.5), F(-.081312))))]
            q[k] = np.clip(np.rint(np.stack([F(1.772) * c[0] + y, F(-.71414) * c[1] + (F(-.34414) * c[0] + y), c[1] * F(1.402) + y], -1)), 0, 255)
            out.append(q)
        return out

    def __call__(self, left, right, hole):
        """left, right: the band, 4 rows of uint8 blue, green, red. hole: where a lens has no picture"""
        full = [np.zeros((H, W, 3), np.uint8) for _ in range(2)]
        for f, p in zip(full, (left, right)):
            f[39:61] = p[np.clip(np.arange(39, 61) - BAND.start, 0, 3)]         # ExtendPixelValue
        wide = [_add_sides(p, PAD) for p in full]
        rows = slice(TOP, TOP + ROWS)
        fixed = [w.copy() for w in wide]
        for f, c in zip(fixed, self._correct(*(w[rows] for w in wide), _add_sides(hole, PAD))):
            f[rows] = c
        fixed = [_join_sides(f) for f in fixed]
        gain = [(c.astype(F) + F(255)) / (p.astype(F) + F(255)) for c, p in zip(fixed, full)]
        g, half = self.gain, H // 2
        g[0, half - 9:half + 1], g[1, half:half + 10] = gain[0][half - 9:half + 1], gain[1][half:half + 10]
        g[0, half:half + 10], g[1, half - 10:half] = g[0, half - 1], g[1, half]
        g[0, 35:40], g[1, 60:66] = 1, 1
        g[0, 35:55], g[1, 45:65] = _blur(g[0, 35:55]), _blur(g[1, 45:65])
        return [self._turn_back(m, a, b) for m, a, b in zip(g, (35, 45), (55, 65))]

    def _turn_back(self, m, first, last):
        """InverseRemap"""
        x, y = self.back
        i, j = x.astype(int), y.astype(int)
        a, b = (x - i.astype(F))[..., None], (y - j.astype(F))[..., None]
        m, one = _around(m), F(1)
        i1, j1 = np.minimum(i + 1, W + 1), np.minimum(j + 1, H - 1)
        r = ((m[j, i] * ((one - a) * (one - b)) + m[j1, i] * ((one - a) * b)) + m[j, i1] * ((one - b) * a)) + m[j1, i1] * (b * a)
        return np.where(((y < first) | (y > last))[..., None], one, r).astype(F)


class Fusion:
    """The gains of one clip, frame by frame. They are only worked out again when the mean colour of a part of the seam has changed."""

    def __init__(self, camera, ten_bit, full_range, space="bt709"):
        self.ten_bit = ten_bit
        kind = 0 if full_range else 1 + ten_bit
        self.colour = *LUMA[kind], *COLOURS[space][kind]
        self.gains, self.grid = Gains(camera), turned(1)
        self.fine = [np.zeros((FINE[1], FINE[0], 3), np.uint16 if ten_bit else np.uint8) for _ in range(2)]
        self.means = self.maps = None

    def _picture(self, planes, at, out):
        """InterpRemapToBGR: points without a picture keep the previous frame's colour. planes: y, u and v, or a photo in RGB"""
        ok = (at > 0).all(-1)
        if isinstance(planes, np.ndarray):
            out[ok] = _read_photo(planes, at[ok])[:, ::-1]
            return
        y, u, v = (_read(p, at) << (6 if self.ten_bit else 0) for p in planes)         # int32, which may overflow as in the SDK
        one, black, rv, bu, gv, gu = self.colour
        zero = 128 << (8 if self.ten_bit else 0)
        y, u, v = (y - black) * one, u - zero, v - zero
        c = np.stack([y + bu * u + 0x2000, y - gv * v - gu * u + 0x2000, y + rv * v + 0x2000], -1) >> 14
        out[ok] = np.clip(c[ok], 0, 65535 if self.ten_bit else 255)

    def frame(self, uv, planes):
        """uv: the two lens maps, in units of a lens's picture. planes: per lens the decoded y, u and v, or the photo in RGB with uv in units of all of it. Returns the two maps of gains, blue first"""
        bands = [band(m, self.grid) for m in uv]
        hole = ~np.all([(b >= 0) & (b <= 1) for b in bands], (0, -1))
        fast = native.library("maps")
        for b, p, f in zip(bands, planes, self.fine):
            if fast and not isinstance(p, np.ndarray) and all(a.dtype == f.dtype and a.strides[1] == a.itemsize for a in p):
                native.give(fast.band, np.ascontiguousarray(b, F), *b.shape[1::-1], *p, np.array([(*a.shape[::-1], a.strides[0] // a.itemsize) for a in p], np.int64),
                            self.ten_bit, np.array(self.colour, np.int64), *FINE, f)
            else:
                self._picture(p, _finer(b), f)
        third = W // 3                                           # of 200 columns, though the pictures have 800: the SDK watches only a quarter
        means = np.array([[cv2.mean(f[:, i * third:(i + 1) * third])[:3] for i in range(3)] for f in self.fine])
        if self.means is None or (np.abs(means - self.means) > (771 if self.ten_bit else 3)).any():
            self.means = means
            small = [cv2.convertScaleAbs(f, alpha=0.0038910505836575876) if self.ten_bit else f for f in self.fine]
            small = [cv2.resize(f, (W, 4), interpolation=cv2.INTER_AREA) for f in small]
            self.maps = self.gains(*small, hole)
            self.last = dict(bands=bands, hole=hole, small=small)                # for the tests
        return self.maps
