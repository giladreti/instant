"""The grid of quads the SDK draws the panorama with, as the GPU's rasteriser evaluates it."""
import math

import numpy as np

F = np.float32
# Quad areas, in 1/256 pixels each way, whose reciprocal the GPU gets one step of 28 bits off: all of these among the
# sizes with a height of 256 to 4096 that divides by 16 (measured)
OFF = {1228 * 1229: -1, 7536 * 7537: -1, 9502 * 9503: -1, 17366 * 17367: -1, 18841 * 18842: -1,
       5940 * 5940: 1, 6841 * 6840: 1, 8479 * 8479: 1, 16958 * 16958: 1, 17859 * 17859: 1}


def _cut(v):
    """float32, towards 0"""
    v = np.asarray(v, float)
    f = v.astype(F)
    return np.where(abs(f) > abs(v), np.nextafter(f, F(0)), f)


def axis(size, n):
    """float32 (size, 4) table for one axis of n quads over `size` pixels: the quad's low and high vertex as mesh coordinates,
    the pixel centre's distance from the low vertex and the quad's width, both in pixels.
    A vertex is a float32 cut off, not rounded, then snaps to 1/256 pixel, halves to even."""
    u = np.arange(n + 1, dtype=F) * (F(1) / F(n))
    v = np.rint(_cut((u * F(2) - F(1)).astype(float) * (size / 2) + size / 2).astype(float) * 256) / 256
    x = np.arange(size) + .5
    i = np.clip(np.searchsorted(v, x, "right") - 1, 0, n - 1)
    return np.stack([u[i], u[i + 1], x - v[i], v[i + 1] - v[i]], 1).astype(F)


def slopes(x, y):
    """What the rasteriser multiplies distances with, 1 / width but reckoned from the area: (20,) the smallest quad width of x and
    of y, then 3x3 slopes along x and 3x3 along y, for quads 0, 1 and 2 steps of 1/256 pixel wider, x first.
    The area is cut off to a float32 and its reciprocal has 28 bits; measured on Intel's Xe with tests/gl.py."""
    low = [float(t[:, 3].min()) for t in (x, y)]
    if any(t[:, 3].max() - a > 2 / 256 for t, a in zip((x, y), low)):
        raise ValueError("quads of more than three widths")
    along = np.zeros((2, 3, 3), F)
    for i, j in np.ndindex(3, 3):
        w, h = low[0] + i / 256, low[1] + j / 256
        m, e = math.frexp(1 / float(_cut(w * h)))
        r = math.ldexp(round(m * 2 ** 28) + OFF.get(round(w * h * 65536), 0), e - 28)
        along[:, i, j] = h * r, w * r
    return np.concatenate([np.array(low, F), along.ravel()])
