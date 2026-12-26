"""Defringe, methods of our own (docs/own/defringe.md): not what the SDK does. Two causes, two parts that work alone or together:
passes()   blue and violet rims on dark things next to blown out light: a pass after the stitch
lateral()  red and blue that a lens puts further in or out than green: measured in the clip, corrected in its lens pictures"""
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import lens, meta

KERNELS = Path(__file__).parent / "kernels"
BINS, CELL = 8, 32                             # as in defringe.cl: steps of brightness, pixels to a side of a cell
RADII = np.linspace(0, 1, 26)                  # of half the lens picture's width


def source(strength, size, ten=False):
    return f"#define TEN {int(ten)}\n#define STRENGTH {float(strength)}f\n#define W {size[0]}\n" + (KERNELS / "defringe.cl").read_text()


def passes(strength):
    """For render.frames and render.video: a pass after the stitch, none at 0. strength: 0 to 100, 50 is meant for most clips"""
    if not 0 <= strength <= 100:
        raise ValueError("own defringe goes from 0 to 100")

    def defringe(size, ten):
        w, h = size
        if w % 4 or h % 4:
            raise ValueError("own defringe needs a width and height that divide by 4")
        small, grid = (w // 4, h // 4), (2 * -(-w // CELL), BINS * -(-h // CELL))
        return source(strength / 100, size, ten), [
            ("small", ("in",), "small", small), ("light_across", ("small",), "across", small), ("light_down", ("across",), "light", small),
            ("gather", ("small", "light"), "cells", grid), ("grid_across", ("cells",), "wide", grid), ("grid_down", ("wide",), "grid", grid),
            ("defringe", ("in", "light", "grid"), "out", size)]
    return [defringe] if strength else []


def rgb(y, u, v):
    return y + 1.5748 * v, y - .1873 * u - .4681 * v, y + 1.8556 * u


def shifts(y, u, v, centre, tile=24):
    """How far red and blue lie from green along the radius, tile by tile: rows of radius, red, blue, strength of edges. y, u and v have the size of
    the colour planes and 0 to 255 (u and v around 0). In a tile, red = a green + b + a shift d(green)/d(radius), by least squares."""
    red, green, blue = rgb(y, u, v)
    h, w = y.shape
    dx, dy = np.meshgrid(np.arange(w, dtype=np.float32) - centre[0], np.arange(h, dtype=np.float32) - centre[1])
    r = np.hypot(dx, dy) + 1e-6
    gy, gx = np.gradient(green)
    slope = (gx * dx + gy * dy) / r
    top, low = np.maximum(np.maximum(red, green), blue), np.minimum(np.minimum(red, green), blue)
    good = cv2.erode(((top < 235) & (low > 8)).astype(np.uint8), np.ones((9, 9))) > 0        # next to clipped light other things happen
    rows, columns = h // tile, w // tile
    tiles = lambda a: a[:rows * tile, :columns * tile].reshape(rows, tile, columns, tile).swapaxes(1, 2).reshape(rows * columns, -1)
    m, at = tiles(good), r[tile // 2::tile, tile // 2::tile][:rows, :columns].ravel() / (w / 2)
    n = np.maximum(m.sum(1), 1)
    use = np.flatnonzero((at <= 1) & (m.mean(1) >= .8) & ((tiles(slope) ** 2 * m).sum(1) / n >= 9))
    m, n = m[use], n[use, None]
    centred = lambda a: (lambda t: (t - (t * m).sum(1, keepdims=True) / n) * m)(tiles(a)[use].astype(np.float64))
    g, d = centred(green), centred(slope)
    gg, gd, dd = (g * g).sum(1), (g * d).sum(1), (d * d).sum(1)
    out = [at[use]]
    for colour in (red, blue):
        c = centred(colour)
        cg, cd, cc = (c * g).sum(1), (c * d).sum(1), (c * c).sum(1)
        det = np.maximum(gg * dd - gd * gd, 1e-9)
        scale, moved = (cg * dd - cd * gd) / det, (cd * gg - cg * gd) / det
        fits = (scale > .3) & (cc - scale * cg - moved * cd < .2 * cc)
        out.append(np.where(fits, moved / np.where(fits, scale, 1), np.nan))
    return np.stack([*out, dd], 1)


def table(rows):
    """The shifts of a lens at RADII, float (2, 26), for red and blue, 0 where they are not certain. The median, but strong
    edges count more: there the error shows, and cameras hide it in faint ones."""
    out = np.zeros((2, len(RADII)))
    for k in range(2):
        v = rows[np.isfinite(rows[:, k + 1])]
        for i, r in enumerate(RADII[RADII < .95]):              # further out is the rim of the lens
            near, weight = v[abs(v[:, 0] - r) < .03][:, (k + 1, 3)].T
            if len(near) > 15:
                order = np.argsort(near)
                total = np.cumsum(weight[order])
                middle = near[order[np.searchsorted(total, total[-1] / 2)]]
                if abs(middle) > 3 * np.median(abs(near - middle)) / len(near) ** .5:
                    out[k, i] = middle
    return out


def corrected(y, u, v, centre, shift):
    """The colour planes as lateral.cl makes them"""
    h, w = y.shape
    x, z = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    dx, dy = x - centre[0], z - centre[1]
    r = np.hypot(dx, dy) + 1e-6
    red, _, blue = rgb(y, u, v)
    more = []
    for c, s in zip((red, blue), shift):
        s = np.interp(r / (w / 2), RADII, s).astype(np.float32) / r
        more.append(cv2.remap(c, x - s * dx, z - s * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) - c)
    light = .2126 * more[0] + .0722 * more[1]
    return y, u + (more[1] - light) / 1.8556, v + (more[0] - light) / 1.5748


def fit(pictures, centre, least=.15, rounds=2):
    """The table of a lens from planes (y, u, v), all 0 if it has no error worth correcting. One round finds too little where a shift
    is as wide as an edge, so what is left after correcting is measured again."""
    shift = table(np.concatenate([shifts(*p, centre) for p in pictures]))
    if abs(shift).max() < least:
        return np.zeros_like(shift)
    for _ in range(rounds - 1):
        shift += table(np.concatenate([shifts(*corrected(*p, centre, shift), centre) for p in pictures]))
    return shift


def measure(clip, times=(.1, .4, .7)):
    """The table of the left and the right lens, from pictures at these parts of the clip"""
    w, h = clip.size
    kind, top = (np.dtype("<u2"), 4) if clip.ten_bit else (np.dtype("u1"), 1)
    out = []
    for track, l in zip((1, 0), lens.parse(meta.offset(clip.meta))):
        centre, pictures = [c / 2 for c in l.resized(w, h).c], []
        for t in times:
            second = t * clip.frames * int(clip.rate.split("/")[1]) / int(clip.rate.split("/")[0])
            for only in (["-skip_frame", "nokey"], []):        # keyframes alone are quick, but after the last one there is none
                raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *only, "-noaccurate_seek", "-ss", f"{second:.3f}", "-i", str(clip.path), "-map", f"0:v:{track}",
                                      "-frames:v", "1", "-pix_fmt", "yuv420p10le" if clip.ten_bit else clip.pix_fmt, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
                if raw:
                    break
            a = np.frombuffer(raw, kind).astype(np.float32) / top
            y = a[:w * h].reshape(h // 2, 2, w // 2, 2).mean((1, 3))
            u, v = a[w * h:].reshape(2, h // 2, w // 2) - 128
            if not clip.full_range:
                y, u, v = (y - 16) * (255 / 219), u * (255 / 224), v * (255 / 224)
            pictures.append((y, u, v))
        out.append(fit(pictures, centre))
    return out


def lateral_source(clip, l, shift):
    """The program that corrects the lens `l` by its table"""
    w, h = clip.size
    stored = 65535 / 1023 if clip.ten_bit else 1.              # 10 bit samples lie as they are in 16
    luma, chroma = (1, 1) if clip.full_range else (255 / 219, 255 / 224)
    c = l.resized(w, h).c
    return (f"#define W {w}\n#define H {h}\n#define CX {float(c[0])}f\n#define CY {float(c[1])}f\n#define LUMA {float(luma * stored)}f\n#define CHROMA {float(chroma * stored)}f\n"
            f"#define BINS {len(RADII)}\nconstant float SHIFT[] = {{{', '.join(f'{float(x):.6f}f' for x in np.ravel(shift))}}};\n" + (KERNELS / "lateral.cl").read_text())


def lateral(clip, folder, tables):
    """For the filter graph: the lines that take the planes [ly] [lu] [lv] [ry] ... to [lyc] [luc] [lvc] ..., corrected"""
    w, h = clip.size
    g = []
    for n, l, t in zip("lr", lens.parse(meta.offset(clip.meta)), tables):
        path = Path(folder) / f"lateral_{n}.cl"
        path.write_text(lateral_source(clip, l, t))
        cl = lambda k: f"program_opencl=source={path}:kernel=lateral_{k}:inputs=3:size={w // 2}x{h // 2}"
        g += [f"[{n}{p}]split=3[{n}{p}0][{n}{p}1][{n}{p}2]" for p in "y"] + [f"[{n}{p}]split=2[{n}{p}1][{n}{p}2]" for p in "uv"]
        g += [f"[{n}y0]null[{n}yc]", f"[{n}u1][{n}y1][{n}v1]{cl('u')}[{n}uc]", f"[{n}v2][{n}y2][{n}u2]{cl('v')}[{n}vc]"]
    return g
