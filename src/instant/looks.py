"""Ready-made looks of our own, HDR and black and white (docs/own/looks.md). Each frame by itself, so nothing is carried from one to the next.
How bright the surroundings of a pixel are comes from the smooth copy of enhance, which keeps edges: no halos."""
from pathlib import Path

from . import enhance

KERNEL = Path(__file__).parent / "kernels" / "looks.cl"
LOOKS = {"hdr": dict(SHADOWS=1., HIGHLIGHTS=.8, DETAIL=2.2, CONTRAST=.15, COLOUR=.5, GREY=0),
         "bw": dict(SHADOWS=.2, HIGHLIGHTS=.4, DETAIL=1.6, CONTRAST=.6, COLOUR=0, GREY=1)}
FILM = "0.35f, 0.55f, 0.1f"                    # how black and white sees red, green and blue: as behind a light yellow filter, so a blue sky is darker and skin lighter
LONG = 512                                     # pixels of the small copy


def check(name, strength):
    if name not in LOOKS:
        raise ValueError(f"the look must be one of {', '.join(LOOKS)}")
    if isinstance(strength, bool) or not isinstance(strength, int) or not 0 <= strength <= 100:
        raise ValueError("the strength of the look must be a whole number from 0 to 100")


def source(name, strength=100, flat=False):
    text = f"#define FLAT {int(flat)}\n" + f"#define WEIGHTS {FILM}\n" * bool(LOOKS[name]["GREY"])
    return text + "".join(f"#define LOOK_{k} {float(v)}f\n" for k, v in LOOKS[name].items()) + f"#define LOOK_STRENGTH {strength / 100}f\n" + enhance.source() + KERNEL.read_text()


def passes(name, strength=100, flat=False):
    """For render.frames and render.video, none at strength 0. flat: the picture is a flat view and not the sphere"""
    check(name, strength)

    def look(size, ten):
        k = LONG / max(size)
        small = tuple(max(2, round(v * k)) for v in size)
        return source(name, strength, flat), [
            ("shrink", ("in",), "small8", small),
            (f"hwdownload,format={'rgba64le' if ten else 'rgba'},format=rgba64le,hwupload", ("small8",), "wide", small),           # 16 bits, as in enhance
            ("widen", ("wide", "small8"), "small", small),
            ("means_across", ("small",), "means", small),
            ("fit", ("means",), "fit", small),
            ("fits_across", ("fit",), "fits", small),
            ("fits_down", ("fits",), "smooth", small),
            ("look", ("in", "smooth", "small"), "out", size)]
    def own(size, ten):
        """The same as chip.Steps"""
        from . import chip
        text, steps = look(size, ten)
        return [*enhance.small(text, steps[0][3], ten), *(chip.Step(text, k, list(i), o, s) for k, i, o, s in steps[3:])]
    look.own = own
    return [look] if strength else []
