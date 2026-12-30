"""Automatic enhancement of our own (docs/own/enhance.md). It is NOT the SDK's colour plus: the results differ.
Brightness, contrast, shadows and highlights are set from the picture itself, over the last second, and applied without halos."""
from pathlib import Path

KERNEL = Path(__file__).parent / "kernels" / "enhance.cl"
NATURAL = dict(CONTRAST=.15, DETAIL=.35, VIBRANCE=.3,
               AIM=.4, LEAST=.75, SHADOWS=.8, GREYS=.8,       # brightness: how far to the middle, a limit for that, dark places, grey snow and rooms
               BLACK=.6, TOE=0,                               # how much of the darkest level goes to black, and how much of that dark things are spared
               SMOOTH=0, GENTLE=0, SKY=0, PALE=.02)           # 1: noise is told from detail in the small copy; less detail in skies, faces and outlines; less colour in blue; what is too pale for more colour
STYLES = {"natural": NATURAL, "vivid": dict(CONTRAST=.35, DETAIL=2.6, VIBRANCE=.9, AIM=.6, LEAST=.65, SHADOWS=1.2, GREYS=.5, BLACK=.4, TOE=.8,
                                            SMOOTH=1, GENTLE=.9, SKY=.2, PALE=.06)}
SMALL, LEVELS = (512, 256), (256, 1)
MEMORY = 30                                                              # frames


def check(style, strength):
    if style not in STYLES:
        raise ValueError(f"style must be one of {', '.join(STYLES)}")
    if isinstance(strength, bool) or not isinstance(strength, int) or not 0 <= strength <= 100:
        raise ValueError("the strength must be a whole number from 0 to 100")


def source(style="natural", strength=100):
    values = STYLES[style] | dict(STRENGTH=strength / 100)
    return "".join(f"#define {k} {float(v)}f\n" for k, v in values.items()) + KERNEL.read_text()


def small(text, size, ten):
    """chip.Steps from `in` to `small`, the small copy with 16 bits"""
    from . import chip                                                       # heavy, and --help reads STYLES here
    return [chip.Step(text, "shrink", ["in"], "small", size)] if ten else [
        chip.Step(text, "shrink", ["in"], "small8", size), chip.Step(text, "widen", ["small8", "small8"], "small", size, "rgba64le")]


def passes(style="natural", strength=100):
    """For render.frames and render.video, none at strength 0"""
    check(style, strength)

    def enhance(size, ten):
        cpu = f"hwdownload,format={'rgba64le' if ten else 'rgba'},format=rgba64le,"
        return source(style, strength), [
            ("shrink", ("in",), "small8", SMALL),
            (cpu + "hwupload", ("small8",), "wide", SMALL),               # a kernel's output has the format of its first input;
            ("widen", ("wide", "small8"), "small", SMALL),                # ffmpeg's own conversion to 16 bits is not exact
            ("shares", ("small",), "shares", LEVELS),
            ("greys", ("small",), "greys", LEVELS),
            ("curve", ("shares", "greys"), "now", LEVELS),
            (f"hwdownload,format=rgba64le,format=gbrap16le,tmix=frames={MEMORY},format=rgba64le,hwupload", ("now",), "curve", LEVELS),
            ("means_across", ("small",), "means", SMALL),
            ("fit", ("means",), "fit", SMALL),
            ("fits_across", ("fit",), "fits", SMALL),
            ("fits_down", ("fits",), "smooth", SMALL),
            ("enhance", ("in", "curve", "smooth", "small"), "out", size)]
    def own(size, ten):
        """The same as chip.Steps"""
        from . import chip
        text, step = source(style, strength), lambda *a: chip.Step(text, *a)
        names = [f"i{k}" for k in range(MEMORY)]
        mean = (f"#define MEMORY {MEMORY}\n#define PICTURES {', '.join(f'read_only image2d_t {n}' for n in names)}\n"
                f"#define SUM {' + '.join(f'CODES({n})' for n in names)}\n") + KERNEL.with_name("mean.cl").read_text()
        return [*small(text, SMALL, ten), *(step(k, list(i), o, s) for k, i, o, s in enhance(size, ten)[1][3:6]),
                chip.Step(mean, "mean", [("now", -k) for k in range(MEMORY)], (("curve", "rgba64le", LEVELS),), LEVELS),
                *(step(k, list(i), o, s) for k, i, o, s in enhance(size, ten)[1][7:])]
    enhance.own = own
    return [enhance] if strength else []
