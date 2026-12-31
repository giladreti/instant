"""Defringe, methods of our own (docs/own/defringe.md): not what the SDK does. Two causes, two parts that work alone or together:
passes()   blue and violet rims on dark things next to blown out light: a pass after the stitch
lateral()  red and blue that a lens puts further in or out than green: measured in the clip, corrected in its lens pictures"""
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from . import chip, jpeg, lens, meta, programs

F = np.float32
KERNELS = Path(__file__).parent / "kernels"
BINS, CELL = 8, 32                             # as in defringe.cl: steps of brightness, pixels to a side of a cell
RADII = np.linspace(0, 1, 26)                  # of half the lens picture's width
LEAST = .3                                     # pixels of the colour planes. Of 371 pictures from good lenses none gave more than 0.22, those of the one bad camera 0.44 and more
ENOUGH = 100                                   # tiles with edges near the rim; fewer gave up to 1.3 with good lenses
GOOD = "X4",                                   # cameras that correct it themselves, in 50 clips and 38 photos, so nobody has to wait for it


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
    def quick(size, ten, form, small=False, pack=None):
        """The same as chip.Steps, from `in` to `out`. form: of the pictures. small: there is a picture `small` already. pack: goes on to the pictures `luma` and `chroma` in place of `out`:
        (render.pack_kernels, the form of each). Names with / in front are not the pass's own, see render._more"""
        (w, h), text = size, source(strength / 100, size, ten) + (KERNELS / "defringe_own.cl").read_text()
        (_, _, _, low), *_, (_, _, _, grid), (_, _, _, _) = defringe(size, ten)[1]
        cells, reach = (grid[0] // 2, grid[1]), 6              # stretch() is 6 at most
        fades = max(int(np.ceil(2.5 * w / 960 * reach)), 16 * reach) + 2, low[1] + grid[1] // BINS
        step = lambda kernel, inputs, name, form, size: chip.Step(text, kernel, inputs, ((name, form, size),), size)
        little, steps = "/small" if small else "small", [] if small else [chip.Step(text, "small", ["in"], "small", low)]
        steps += [step("fades", [little], "fades", "grayf32le", fades), step("light_across_near", [little, "fades"], "across", form, low),
                  chip.Step(text, "light_down", ["across"], "light", low), step("open_light", ["light"], "light1", "grayf32le", low),
                  chip.Step(text, "gather", [little, "light"], "cells", grid), step("open_cells", ["cells"], "cells1", "rgbaf32le", cells), step("grid_across_near", ["cells1", "fades"], "wide", form, grid),
                  step("open_cells", ["wide"], "wide1", "rgbaf32le", cells), step("grid_down_near", ["wide1"], "grid", form, grid), step("open_cells", ["grid"], "grid1", "rgbaf32le", cells)]
        if not pack:
            return [*steps, step("defringe_near", ["in", "light1", "grid1"], "out", form, size)]
        more, luma, chroma = pack
        text += f"#define DEEP {int(ten)}\n" + more + (KERNELS / "defringe_pack.cl").read_text()
        return [*steps, chip.Step(text, "defringe_pack", ["in", "light1", "grid1"], (("/luma", luma, size), ("/chroma", chroma, (w // 2, h // 2))), (w // 2, h // 2))]
    defringe.quick = quick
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


def verdict(rows):
    """Whether a picture shows that its lens has an error worth correcting; None if there are too few edges towards the rim to tell"""
    if (np.isfinite(rows[:, 1:3]).all(1) & (rows[:, 0] > .7) & (rows[:, 0] < .95)).sum() < ENOUGH:
        return None
    return bool(abs(table(rows)).max() >= LEAST)


def fit(pictures, centre, rounds=2, least=1):
    """The table of a lens from planes (y, u, v), all 0 if one of them shows it to be good, or fewer than `least` different ones show it to be bad. One round finds too little where
    a shift is as wide as an edge, so what is left after correcting is measured again."""
    rows, used = [], []
    for n, p in enumerate(pictures):
        r = shifts(*p, centre)
        bad = verdict(r)
        if bad is False:
            return np.zeros((2, len(RADII)))
        if bad and len(used) < 3 and not any(np.array_equal(r, o) for o in rows):
            rows.append(r)
            used.append(p)
        if n == 2 and not used:                                # a clip without edges: more pictures would only take time
            break
    if len(used) < least:
        return np.zeros((2, len(RADII)))
    shift = table(np.concatenate(rows))
    for _ in range(rounds - 1):
        shift += table(np.concatenate([shifts(*corrected(*p, centre, shift), centre) for p in used]))
    return shift


def _planes(clip, track, second):
    """A keyframe near this second of one lens, as `shifts` wants it, or the first of the clip where ffmpeg finds none. Other frames take seconds"""
    w, h = clip.size
    kind, top = (np.dtype("<u2"), 4) if clip.ten_bit else (np.dtype("u1"), 1)
    for at in (second, 0):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-noaccurate_seek", "-ss", f"{at:.3f}", "-i", str(clip.path), "-map", f"0:v:{track}",
                              "-frames:v", "1", "-pix_fmt", "yuv420p10le" if clip.ten_bit else clip.pix_fmt, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        if raw:
            break
    a = np.frombuffer(raw, kind).astype(np.float32) / top
    if len(a) != w * h * 3 // 2:
        raise ValueError(f"no picture at second {second:.1f}")
    y = a[:w * h].reshape(h // 2, 2, w // 2, 2).mean((1, 3))
    u, v = a[w * h:].reshape(2, h // 2, w // 2) - 128
    return (y, u, v) if clip.full_range else ((y - 16) * (255 / 219), u * (255 / 224), v * (255 / 224))


def _halves(picture):
    """The same of both lenses of a photo, from its RGB"""
    h, w = picture.shape[0], picture.shape[1] // 2
    for a in (picture[:, :w], picture[:, w:]):
        r, g, b = cv2.split(cv2.resize(a[:h // 2 * 2, :w // 2 * 2], (w // 2, h // 2), interpolation=cv2.INTER_AREA).astype(np.float32))
        y = .2126 * r + .7152 * g + .0722 * b
        yield y, (b - y) / 1.8556, (r - y) / 1.5748


def measure(clip, times=(.4, .1, .7, .02, .25, .55, .85, .97)):
    """The tables of the left and the right lens, float (2, 2, 26), from pictures at these parts of the clip. A lens has its error always: a single
    picture without it, mostly the first, ends the search. Water on the lens guard shifts colours just so, but comes and goes"""
    photo = list(_halves(jpeg.decode(clip.path.read_bytes()))) if clip.photo else None

    def one(track, l):
        pictures = [photo[1 - track]] if photo else (_planes(clip, track, t * float(clip.frames / Fraction(clip.rate))) for t in times)
        return fit(pictures, [c / 2 for c in l.resized(*clip.size).c], least=1 if photo else 2)
    with ThreadPoolExecutor(2) as pool:
        return np.stack(list(pool.map(one, (1, 0), lens.parse(meta.offset(clip.meta)))))


def in_photo(clip, picture, tables):
    """What lateral.cl does, for the RGB picture of a photo"""
    w, out = clip.size[0], picture.copy()
    for i, (l, shift) in enumerate(zip(lens.parse(meta.offset(clip.meta)), tables)):
        if np.any(shift):
            a, c = picture[:, i * w:(i + 1) * w], l.resized(*clip.size).c
            dx, dy = np.meshgrid(np.arange(w, dtype=np.float32) + .5 - F(c[0]), np.arange(len(a), dtype=np.float32) + .5 - F(c[1]))
            r = np.hypot(dx, dy) + F(1e-3)
            more = []
            for k, s in zip((0, 2), shift):
                s = np.interp(r / (w / 2), RADII, 2 * s).astype(F) / r
                x, y = (np.arange(n, dtype=F) for n in (w, len(a)))
                more.append(cv2.remap(a[..., k], x - s * dx, y[:, None] - s * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(F) - a[..., k])
            light = F(.2126) * more[0] + F(.0722) * more[1]
            out[:, i * w:(i + 1) * w] = np.rint(a + np.dstack([more[0] - light, -light, more[1] - light])).clip(0, 255)
    return out


def lateral_source(clip, l, shift):
    """The program that corrects the lens `l` by its table"""
    w, h = clip.size
    stored = 65535 / 1023 if clip.ten_bit else 1.              # 10 bit samples lie as they are in 16
    luma, chroma = (1, 1) if clip.full_range else (255 / 219, 255 / 224)
    c = l.resized(w, h).c
    return (f"#define W {w}\n#define H {h}\n#define CX {float(c[0])}f\n#define CY {float(c[1])}f\n#define LUMA {float(luma * stored)}f\n#define CHROMA {float(chroma * stored)}f\n"
            f"#define BINS {len(RADII)}\nconstant float SHIFT[] = {{{', '.join(f'{float(x):.6f}f' for x in np.ravel(shift))}}};\n" + (KERNELS / "lateral.cl").read_text())


def lateral(clip, folder, tables, made=""):
    """For the filter graph: the lines that take the planes [ly] [lu] [lv] [ry] ... to [lyx] [lux] [lvx] ..., corrected. made: what the names end in before"""
    w, h = clip.size
    g = []
    for n, l, t in zip("lr", lens.parse(meta.offset(clip.meta)), tables):
        if not np.any(t):
            g += [f"[{n}{p}{made}]null[{n}{p}x]" for p in "yuv"]
            continue
        path = programs.file(folder, f"lateral{n}", lateral_source(clip, l, t))
        cl = lambda k: f"program_opencl=source={path}:kernel=lateral_{k}:inputs=3:size={w // 2}x{h // 2}"
        g += [f"[{n}y{made}]split=3[{n}yx][{n}y1][{n}y2]", *(f"[{n}{p}{made}]split=2[{n}{p}1][{n}{p}2]" for p in "uv"),
              f"[{n}u1][{n}y1][{n}v1]{cl('u')}[{n}ux]", f"[{n}v2][{n}y2][{n}u2]{cl('v')}[{n}vx]"]
    return g


def lateral_steps(clip, tables, made=""):
    """The same for chip.Run: the steps, and the names of the planes after them"""
    w, h = clip.size
    steps, planes = [], []
    for n, l, t in zip("lr", lens.parse(meta.offset(clip.meta)), tables):
        some = bool(np.any(t))
        planes += [f"{n}y{made}", *(f"{n}{p}{'x' if some else made}" for p in "uv")]
        if some:
            text = lateral_source(clip, l, t)
            steps += [chip.Step(text, f"lateral_{p}", [f"{n}{p}{made}", f"{n}y{made}", f"{n}{q}{made}"], f"{n}{p}x", (w // 2, h // 2)) for p, q in ("uv", "vu")]
    return steps, planes
