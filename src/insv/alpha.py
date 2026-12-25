"""Blend weights of the left lens on the equirect grid (TemplateBlenderImpl::getAlpha and RefineAlphaWithFishmask).
The SDK computes these in float32 with glibc's float functions, so the same functions are called here."""
import ctypes, ctypes.util
import numpy as np

_m = ctypes.CDLL(ctypes.util.find_library("m") or "libm.so.6")
F = np.float32


def _libm(name, n):
    f = getattr(_m, name)
    f.restype, f.argtypes = ctypes.c_float, [ctypes.c_float] * n
    v = np.frompyfunc(f, n, 1)
    return lambda *a: np.asarray(v(*a), F)


sinf, cosf, acosf, atan2f = _libm("sinf", 1), _libm("cosf", 1), _libm("acosf", 1), _libm("atan2f", 2)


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
    a, m = [], []
    for i in range(2):
        on = (idx >> i & 1).astype(bool)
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
