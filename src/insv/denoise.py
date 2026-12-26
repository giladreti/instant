"""Denoising of a stitched picture (-enable_denoise in a picture export): a guided filter on each of Y, U and V.
See docs/sdk/denoise.md."""
from pathlib import Path

import cv2
import numpy as np

F = np.float32
KERNEL = Path(__file__).parent / "kernels" / "denoise.cl"
SCALE, RADIUS = 10, 30
PLANES = (F(1.5e-4) * F(65025), 6), (F(1e-4) * F(65025), 2), (F(1e-4) * F(65025), 2)       # smoothness, largest change


def guided(p, eps, limit, radius=RADIUS, shrink=cv2.INTER_AREA):
    """Guided filter of a plane by itself, its coefficients computed at a tenth of the size"""
    h, w = p.shape
    top = np.iinfo(p.dtype).max
    box = lambda m: cv2.blur(m, (2 * radius // SCALE + 1,) * 2)
    small = cv2.resize(p, (w // SCALE, h // SCALE), interpolation=shrink).astype(F)
    mean = box(small)
    var = box(small * small) - mean * mean
    a = var / (var + eps)
    a, b = box(a), box(mean - a * mean)
    a = cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)
    b = cv2.resize(np.clip(np.rint(b), 0, top).astype(p.dtype), (w, h), interpolation=cv2.INTER_LINEAR)
    new = np.clip(np.rint(p.astype(F) * a + b.astype(F)), 0, top).astype(np.int32)
    return np.where(np.abs(new - p) <= limit, new, p)


def picture(rgba):
    """One frame, (h, w, 4) bytes. The same as `passes`, to check it by"""
    h, w = rgba.shape[:2]
    if min(h, w) <= 16:
        return rgba
    pad = [-n % SCALE for n in (h, w)]
    # The SDK works on OpenGL's picture, whose first row is the bottom one, and pads after its last.
    big = np.pad(rgba[::-1, :, :3], ((0, pad[0]), (0, pad[1]), (0, 0)), "symmetric").astype(np.int32)
    r, g, b = np.moveaxis(big, -1, 0)
    y = (9617 * g + 4899 * r + 1868 * b + 8192) >> 14
    u = np.clip(((9246 * (b - y) + 8192) >> 14) + 128, 0, 255)
    v = np.clip(((11686 * (r - y) + 8192) >> 14) + 128, 0, 255)
    y, u, v = (guided(p.astype(np.uint8), *s).astype(np.int32)[:h, :w] for p, s in zip((y, u, v), PLANES))
    u, v = u - 128, v - 128
    out = np.dstack([(y << 14) + 22970 * v, (y << 14) - 11700 * v - 5638 * u, (y << 14) + 29032 * u]) + 8192 >> 14
    return np.dstack([np.clip(out, 0, 255).astype(np.uint8), np.full((h, w), 255, np.uint8)])[::-1]


def passes(size):
    """`picture` on the GPU, for render.frames"""
    w, h = size
    small = -(-w // SCALE), -(-h // SCALE)
    both = 3 * small[0], 2 * small[1]
    table = lambda kind, name, v: f"constant {kind} {name}[] = {{{', '.join(v)}}};\n"
    source = table("float", "EPS", (float(e).hex() + "f" for e, _ in PLANES)) + table("int", "LIMIT", (str(n) for _, n in PLANES)) + KERNEL.read_text()
    steps = [("shrink", ("in",), "small", small), ("coefficients", ("small",), "ab", both), ("smooth", ("ab",), "smoothed", both), ("finish", ("in", "smoothed"), "out", size)]
    return [lambda *_: (source, steps)] if min(size) > 16 else []
