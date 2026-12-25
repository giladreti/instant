"""The grid of quads the SDK draws the panorama with, as the GPU's rasteriser evaluates it."""
import numpy as np

F = np.float32


def _fma(a, b, c):
    return (a.astype(float) * b + c).astype(F)


def axis(size, n):
    """float32 (size, 4) table for one axis of n quads over `size` pixels: the mesh coordinate at each pixel centre reckoned
    from the quad's low vertex, the same from its high vertex, the distance from the low vertex and the quad's width.

    Vertices snap to 1/256 pixel. A weight is float(distance) * float(1 / width), so the two reckonings can differ in the
    last bit. Each quad is two triangles: the one where the y fraction exceeds the x fraction takes (x low, y high), the
    other (x high, y low)."""
    u = np.arange(n + 1, dtype=F) * (F(1) / F(n))
    v = np.rint((u * F(2) - F(1)).astype(float) * size / 2 * 256 + size / 2 * 256) / 256
    x = np.arange(size) + .5
    i = np.clip(np.searchsorted(v, x, "right") - 1, 0, n - 1)
    e, w, r = x - v[i], v[i + 1] - v[i], (1 / (v[i + 1] - v[i])).astype(F)
    d = u[i + 1] - u[i]
    return np.stack([_fma(e.astype(F) * r, d, u[i]), _fma((w - e).astype(F) * r, -d, u[i + 1]), e.astype(F), w.astype(F)], 1)
