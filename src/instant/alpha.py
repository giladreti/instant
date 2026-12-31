"""Blend weights of the left lens on the equirect grid (TemplateBlenderImpl::getAlpha and RefineAlphaWithFishmask).
The SDK computes these in float32 with glibc's float functions, so the same functions are called here."""
import functools

import numba
import numpy as np

from . import native

F = np.float32


ONE, TWO = numba.float32(numba.float32), numba.float32(numba.float32, numba.float32)
c_sinf, c_cosf, c_acosf, c_atanf = (numba.types.ExternalFunction(n, ONE) for n in ("sinf", "cosf", "acosf", "atanf"))          # for compiled code
c_atan2f, c_fmodf = (numba.types.ExternalFunction(n, TWO) for n in ("atan2f", "fmodf"))


@numba.njit(cache=True)
def _each(which, out, x, y):
    for i in range(len(out)):
        a, b = x[i], y[i]
        out[i] = c_sinf(a) if which == 0 else c_cosf(a) if which == 1 else c_acosf(a) if which == 2 else c_atan2f(a, b) if which == 3 else c_fmodf(a, b)


def _whole(which):
    """One of them for arrays"""
    def f(x, y=0):
        x, y = np.broadcast_arrays(np.asarray(x, F), np.asarray(y, F))
        out = np.empty(x.size, F)
        _each(which, out, x.ravel(), y.ravel())
        return out.reshape(x.shape)
    return f


sinf, cosf, acosf, atan2f, fmodf = map(_whole, range(5))


def sphere(w, h):
    """TemplateBlenderImpl::getSphereMap"""
    t = (np.arange(h) * np.pi / (h - 1)).astype(F)
    p = F(6.2831855) - np.arange(w, dtype=F) * F(6.2831855) / F(w)
    st, ct = sinf(t)[:, None], cosf(t)[:, None]
    return cosf(p)[None] * st, sinf(p)[None] * st, np.broadcast_to(ct, (h, w))


def seam(size, rot, widths, turn=180.):
    """getLeftSphereAlpha: 1 on the left lens's side, 0 on the other, a linear ramp in between.
    widths: ((z, half width in degrees), ...) for falling z; the ramp's half width is interpolated in z."""
    w, h = size
    s = sphere(w, h)
    x, y, z = (rot[k, 0] * s[0] + rot[k, 1] * s[1] + rot[k, 2] * s[2] for k in range(3))
    lon = np.fmod((atan2f(y, x) * F(180)).astype(float) / np.pi + 360. + turn, 360.).astype(F)
    a = F(np.fmod(F(turn), F(360))) * F(0.017453292)
    d = (x * cosf(a) + y * -sinf(a)) + z * F(0)
    ang = ((acosf(-d) * F(180)).astype(float) / np.pi).astype(F)
    v = np.asarray(widths, F)
    half = np.full(z.shape, F(3))
    done = np.zeros(z.shape, bool)
    for (z0, w0), (z1, w1) in zip(v[:-1], v[1:]):
        m = ~done & (z0 >= z) & (z >= z1)
        half[m] = ((z[m] - z0) / (z1 - z0)) * (w1 - w0) + w0
        done |= m
    r = F(1) - (ang - (F(90) - half)) / (half + half)
    r = np.where(F(90) - half < ang, r, F(1))
    r = np.where((ang >= 0) & (half + F(90) >= ang) & (lon >= 0) & (lon <= 360), r, F(0)).astype(F)
    r[0], r[-1] = r[1], r[-2]
    return r


def _bilinear(m, u, v):
    """sub_5ADE750"""
    h, w = m.shape
    x, y = np.minimum(u * F(w), F(w) - F(1)), np.minimum(v * F(h), F(h) - F(1))
    x, y = np.maximum(x, F(0)), np.maximum(y, F(0))
    xi, yi = x.astype(int), y.astype(int)
    ax, ay = (F(1) - x) + xi.astype(F), (F(1) - y) + yi.astype(F)
    bx = F(1) - ax
    a00 = ax * ay
    a01, a10, a11 = ay - a00, ax - a00, (bx - ay) + a00
    x1, y1 = np.minimum(xi + 1, w - 1), np.minimum(yi + 1, h - 1)
    return ((m[yi, xi] * a00 + a01 * m[yi, x1]) + a10 * m[y1, xi]) + a11 * m[y1, x1]


def _straighten(r):
    """Bottom rows: one 0-run, ones outside, and a straight ramp between them."""
    n = len(r)
    zeros = np.flatnonzero(r == 0)
    first = zeros[0] if len(zeros) else n
    last = next((i for i in range(n - 1, 0, -1) if r[i] == 0), 1 if n > 1 else 0)
    if last > first:
        r[first:last] = 0
    lo = next((i for i in range(n // 2, 0, -1) if r[i] == 1), n)
    hi = next((i for i in range(n // 2, n) if r[i] == 1), 0)
    if hi > lo:
        r[:lo] = 1
        r[hi:] = 1
    start = end = -1
    for i in range(n - 1):
        flat, flat1 = r[i] in (0, 1), r[i + 1] in (0, 1)
        if flat and not flat1:
            start = i
        elif not flat and flat1:
            end = i + 1
        if r[0] != 1:
            if start == -1 and end != -1:
                start = 0
            elif start != -1 and end == -1 and i == n - 2:
                end = n - 1
        if start != -1 and end != -1:
            k = (r[end] - r[start]) / F(end - start)
            if k != 0 and end > start + 1:
                v = np.arange(1, end - start, dtype=F) * k + r[start]
                r[start + 1:end] = np.minimum(np.maximum(v, F(0)), F(1))
            start = end = -1


def refine(alphas, maps, masks, index):
    """RefineAlphaWithFishmask. alphas, maps, masks: one per lens; index: bit i set where lens i may be used."""
    h, w = alphas[0].shape
    nx, ny = np.roll(np.arange(w), -1), np.minimum(np.arange(h) + 1, h - 1)
    idx = index | index[:, nx] | index[ny] | index[ny][:, nx]
    use = np.stack([idx & 1, idx >> 1 & 1]).astype(np.uint8)
    if c := native.library("maps"):
        whole = lambda x: np.ascontiguousarray(x, F)
        native.give(c.refine, w, h, whole(alphas), whole(maps[0]), whole(maps[1]), maps[0].shape[2], whole(masks[0]), whole(masks[1]), *masks[0].shape[::-1], use, out := np.empty((h, w), F))
        return out
    a, m = [], []
    for i in range(2):
        on = use[i].astype(bool)
        ai = np.where(on, alphas[i], F(0))
        a.append(ai)
        m.append(np.where(ai > 0, _bilinear(masks[i], maps[i][..., 0], maps[i][..., 1]), F(0)))
    p = [a[i] * m[i] for i in range(2)]
    use = (p[0] > 0) | (p[1] > 0)
    a = [np.where(use, p[i], a[i]) for i in range(2)]
    s = a[0] + a[1]
    out = np.where(s > 0, a[0] / np.where(s > 0, s, F(1)), a[0]).astype(F)
    for y in range(h):
        if y > h * .8:
            _straighten(out[y])
    return out


# Lens types for which the seam follows the lenses' own tilt (needCalcRotationFromIMUToBody); for the others it stays level.
_TILTED = {71, 77} | {76 + b for b in range(56) if 0x801EA0C0000D0D >> b & 1} | {140 + b for b in range(60) if 0xD20000000010787 >> b & 1}


def _turn(m, axis, deg):
    """ins::Transform::rotPitch, rotYaw and rotRoll: m = m * R in float32"""
    a = F(np.fmod(F(deg), F(360))) * F(0.017453292)
    s, c = sinf(a), cosf(a)
    r = {"pitch": [[c, 0, s], [0, 1, 0], [-s, 0, c]], "yaw": [[c, -s, 0], [s, c, 0], [0, 0, 1]], "roll": [[1, 0, 0], [0, c, -s], [0, s, c]]}[axis]
    r = np.array(r, F)
    return (m[:, :1] * r[:1] + m[:, 1:2] * r[1:2]) + m[:, 2:] * r[2:]


def _inv(m):
    """cv::invert of a 3x3 float matrix: closed form in double"""
    m = m.astype(float)
    c = lambda a, b, e, f: m[a] * m[b] - m[e] * m[f]
    det = m[0, 0] * c((1, 1), (2, 2), (1, 2), (2, 1)) - m[0, 1] * c((1, 0), (2, 2), (1, 2), (2, 0)) + m[0, 2] * c((1, 0), (2, 1), (1, 1), (2, 0))
    d = 1. / det
    return np.array([[c((1, 1), (2, 2), (1, 2), (2, 1)) * d, c((0, 2), (2, 1), (0, 1), (2, 2)) * d, c((0, 1), (1, 2), (0, 2), (1, 1)) * d],
                     [c((1, 2), (2, 0), (1, 0), (2, 2)) * d, c((0, 0), (2, 2), (0, 2), (2, 0)) * d, c((0, 2), (1, 0), (0, 0), (1, 2)) * d],
                     [c((1, 0), (2, 1), (1, 1), (2, 0)) * d, c((0, 1), (2, 0), (0, 0), (2, 1)) * d, c((0, 0), (1, 1), (0, 1), (1, 0)) * d]]).astype(F)


def _unit(v):
    n = np.sqrt((v.astype(float) ** 2).sum())
    return v * F(1. / n)


def rotation(lenses):
    """getRotationFromIMUToBody: the plane of the seam, midway between the two lenses' own planes"""
    if lenses[0].type not in _TILTED:
        return np.eye(3, dtype=F)
    m = []
    for i, l in enumerate(lenses):
        yaw, pitch, roll = l.euler
        r = _turn(_turn(_turn(np.eye(3, dtype=F), "pitch", F(F(pitch) + F(90))), "yaw", yaw), "roll", roll)
        m.append(_inv(_turn(r, "yaw", 180) if i == 0 else r))
    ax = [_unit(k[:, 2]) for k in m]
    cross = lambda a, b: np.array([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], F)
    if 1. - abs(float(ax[0].astype(float) @ ax[1].astype(float))) >= F(0.0001):        # more than 0.8 degrees out of line
        middle = _unit(cross(_unit(cross(*ax)), _unit(ax[0] + ax[1])))
        z = cross(middle, cross(middle, np.array([0, 0, 1], F)))
        z = -z if z[2] < 0 else z
        y = cross(middle, z)
        z, y = _unit(z), _unit(-y if y[1] < 0 else y)
    else:
        z, y = _unit(-m[0][:, 1]), _unit(-m[0][:, 0])
    x = _unit(cross(y, z))
    return _inv(np.stack([x, y, z], 1))


def index_map(alphas):
    """getAlphaIndex: bit i set where lens i has weight"""
    return sum(((a > 0).astype(np.uint8) << i for i, a in enumerate(alphas)), np.zeros(alphas[0].shape, np.uint8))


@functools.lru_cache(4)
def _sides(lenses, size, blend, bottom):
    """What `weights` begins with, the same for all frames: both lenses' weights and their index_map"""
    if bottom > 0:
        wide = max(blend, bottom) / 2
        widths = (1.1, blend / 2), (-0.9063077569007874, blend / 2), (-0.9848077297210693, wide), (-1.1, wide)
    else:
        widths = (1.1, blend / 2), (-1.1, blend / 2)
    a = seam(size, rotation(lenses), widths)
    a = a, 1 - a
    return a, index_map(a)


def weights(lenses, maps, masks, size=(200, 100), blend=6., bottom=0.):
    """The left lens's weight texture. blend: band width in degrees, bottom: width near the nadir when positive."""
    a, index = _sides(tuple(lenses), tuple(size), blend, bottom)
    return refine(a, maps, masks, index)
