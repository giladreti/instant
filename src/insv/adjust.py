"""The colour sliders (`bcv::ColorAdjustmentCpu`). All but definition make one table, worked out once per run:
a lattice of 9x9x9 colours, 32 levels apart, on which the sliders act one after the other in whole numbers (128 apart in a 10 bit export). The picture then
goes through the table (kernels/adjust.cl). Colours are in the order blue, green, red, as in the SDK."""
import ctypes
import ctypes.util
import math
from pathlib import Path

import cv2
import numpy as np

F = np.float32
SLIDERS = "exposure", "highlights", "shadows", "contrast", "brightness", "blackpoint", "saturation", "vibrance", "warmth", "tint", "definition"
KERNEL = Path(__file__).parent / "kernels" / "adjust.cl"
_m = ctypes.CDLL(ctypes.util.find_library("m"))


def _single(name, n):
    f = getattr(_m, name)
    f.argtypes, f.restype = [ctypes.c_float] * n, ctypes.c_float
    return lambda *a: F(f(*a))


powf, expf, logf = _single("powf", 2), _single("expf", 1), _single("logf", 1)
ZERO, HALF, ONE, THREE = F(0), F(.5), F(1), F(3)


def check(values):
    """The sliders that are not at 0, or ValueError"""
    out = {}
    for k, v in values.items():
        if k not in SLIDERS:
            raise ValueError(f"no slider {k}")
        low = 0 if k == "definition" else -100
        if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= 100:
            raise ValueError(f"{k} must be a whole number from {low} to 100")
        if v:
            out[k] = v
    return out


def _luma(b, g, r, top):
    return (F(.299) * F(r) + F(.587) * F(g) + F(.114) * F(b)) / top


def _add(c, d, top):
    """The colour c with d added to its channels; the top is held before rounding, the bottom after"""
    return [max(round(float(min(top, F(v) + e))), 0) for v, e in zip(c, d)]


def _shares(b, g, r, low):
    """How a change of brightness is divided between the channels, dark ones getting more than their part by `low`"""
    n = 3 * low + r + g + b
    sb, sg = F(b + low) * THREE / F(n), F(g + low) * THREE / F(n)
    return sb, sg, F(3. - float(sb) - float(sg))


def _shares_down(b, g, r, low):
    high = max(b, g, r)
    n = 3 * low + 3 * high - b - g - r
    sb, sg = F(low + high - b) * THREE / F(n), F(low + high - g) * THREE / F(n)
    return sb, sg, F(3. - float(sb) - float(sg))


def _brightness(v, top):
    up, down = F(1. + float(v) * .5), F(1. - float(v) * .5)

    def f(b, g, r):
        y = min(ONE, max(ZERO, _luma(b, g, r, top)))
        sb, sg, sr = _shares(b, g, r, int(top))
        if v > 0:
            d = (ONE - powf(ONE - y, up) - y) * top
            return _add((b, g, r), (sb * d, sg * d, sr * d), top)
        d = HALF * ((powf(y, down) - y) * top)
        return _add((b, g, r), ((sg + sr) * d, (sr + sb) * d, (sb + sg) * d), top)
    return f


def _exposure(v, top):
    k = powf(F(1.86), v)
    return lambda *c: [round(float(min(top, F(x) * k))) for x in c]


def _highlights_shadows(high, low, top):
    h = float(high) * .5
    h = F(1. / (1. - h) if high <= 0 else h + 1.)
    s = float(low) * .5
    s = F(1. - s if low < 0 else 1. / (s + 1.))

    def f(b, g, r):
        y = min(ONE, max(ZERO, _luma(b, g, r, top)))
        if float(y) > 2 / 3:
            v = high
            d = (-powf((ONE - y) * THREE, h) / THREE + ONE - y) * top
        else:
            v = low
            d = F((math.pow(float(y) * 1.5, float(s)) / 1.5 - float(y)) * float(top))
        if v == 0:
            return b, g, r
        return _add((b, g, r), [k * d for k in (_shares if v > 0 else _shares_down)(b, g, r, int(.2 * float(top)))], top)
    return f


def _blackpoint(v, top):
    v = F(v * HALF)

    def f(b, g, r):
        y = min(ONE, max(ZERO, _luma(b, g, r, top)))
        if v < 0:
            k = -v * (y + ONE) * (y + ONE) * F(.25) + (v + ONE) * y - y
        else:
            k = (np.sqrt(F(4) * y) - ONE) * v + (ONE - v) * y - y
        return _add((b, g, r), [k * top] * 3, top)
    return f


def _contrast(v, top):
    def f(b, g, r):
        y = min(ONE, max(ZERO, _luma(b, g, r, top)))
        x = float(y)
        if v >= 0:
            k = (1.2 / (math.exp((x - .5) * -6.5) + 1.) - .1) * float(v) + float(y * (ONE - v)) - x
        else:
            low = x <= .5
            s = float(ONE / (expf(y * F(-10) if low else (y - ONE) * F(-10)) + ONE))
            k = (s - .5 if low else s + .5) * float(-v) + float((v + ONE) * y) - x
        return _add((b, g, r), [F(k) * top] * 3, top)
    return f


def _warmth_tint(warm, tint, top):
    """A shift along the I and Q axes of YIQ; none of the channels may fall below 0"""
    i = float(F(float(warm) * (float(top) * (.1 if warm > 0 else .05))))
    q = float(F(float(top) * .03 * float(tint)))
    shift = F(i * -1.105 + q * 1.702), F(-.272 * i - .647 * q), F(.956 * i + .621 * q)

    def f(*c):
        k = ONE
        for x, s in zip(c, shift):
            if s < 0:
                k = min(-F(x) / s, k)
        return _add(c, [s * k for s in shift], top)
    return f


def _vibrance(v, top):
    """Saturation in HSL, raised to a power; less so where it is high already and for the hues of skin"""
    a = F(float(v) * .2)
    power = logf(F(float(a) * .5 + .5)) / logf(F(.5 - float(a)))

    def f(*c):
        b, g, r = (F(x) / top for x in c)
        low, high = min(b, g, r), max(b, g, r)
        span, light = high - low, (low + high) * HALF
        sat, hue = ZERO, ZERO
        if span:
            sat = span / (ONE - abs(light + light - ONE))
            if r == high:
                hue = F(math.fmod(float((g - b) / span), 6.) * 60.)
            elif g == high:
                hue = F((float((b - r) / span) + 2.) * 60.)
            else:
                hue = F((float((r - g) / span) + 4.) * 60.)
            if hue < 0:
                hue = hue + F(360)
        half = HALF * hue
        if v <= 0:
            k = ONE if span else HALF
        elif float(sat) <= .2:
            k = F(5) * sat
        else:
            k = ONE if float(sat) <= .4 else F((.8 - float(sat)) * 2.5) if float(sat) <= .8 else ZERO
        if v > 0 or span:
            if 10 <= half <= 30:
                k = k * F(float(half - F(10)) * .05)
            elif half < 10:
                k = k * F(float(F(10) - half) * .05)
            elif half >= 170:
                k = k * F(float(F(190) - half) * .05)
        sat = min(ONE, max(ZERO, (ONE - k) * sat + powf(sat, power) * k))
        chroma = (ONE - abs(light + light - ONE)) * sat
        second = F((1. - abs(math.fmod(float(hue) / 60., 2.) - 1.)) * float(chroma))
        base = F(float(light) - float(chroma) * .5)
        o, x = chroma, second
        red, green, blue = ((o, x, ZERO), (x, o, ZERO), (ZERO, o, x), (ZERO, x, o), (x, ZERO, o), (o, ZERO, x))[min(int(hue // 60), 5)]
        return [round(float(min(ONE, k + base) * top)) for k in (blue, green, red)]
    return f


def _saturation(v, top):
    v = v * HALF if v > 0 else v

    def f(*c):
        low, high = min(c), max(c)
        if low == high:
            return c
        mid = int(float(HALF * F(low + high)) + .5)
        s = F(high - low) / F(2 * int(top) - low - high if mid >= float(top) / 2 else low + high)
        k = ONE / max(ONE - v, s) - ONE if v > 0 else v
        return [max(round(float(min(top, F(x - mid) * k + F(x)))), 0) for x in c]
    return f


def table(values, ten=False):
    """The lattice, uint8 or uint16 (9, 9, 9, 3): blue, green and red by blue, green and red. `values` as `check` gives them."""
    v = {k: F(values.get(k, 0)) * F(.01) for k in SLIDERS}
    top = F(1023 if ten else 255)
    groups = ((_brightness, "brightness"), (_exposure, "exposure"), (_highlights_shadows, "highlights", "shadows"), (_blackpoint, "blackpoint"),
              (_contrast, "contrast"), (_warmth_tint, "warmth", "tint"), (_vibrance, "vibrance"), (_saturation, "saturation"))
    steps = [f(*(v[n] for n in names), top) for f, *names in groups if any(v[n] for n in names)]
    axis = [min(i * (128 if ten else 32), int(top)) for i in range(9)]
    out = np.empty((9, 9, 9, 3), np.uint16 if ten else np.uint8)
    for at in np.ndindex(9, 9, 9):
        c = [axis[i] for i in at]
        for f in steps:
            c = [int(x) for x in f(*c)]
        out[at] = c
    return out


def blur(radius, bits):
    """cv::GaussianBlur's weights for whole numbers: with `bits` bits, each rounding error passed on to the next"""
    k = cv2.getGaussianKernel(2 * radius + 1, 0, cv2.CV_64F)[:, 0] * (1 << bits)
    side, error = [], 0.
    for v in k[:radius]:
        side.append(round(v + error))
        error = v + error - side[-1]
    return [*side, (1 << bits) - 2 * sum(side), *side[::-1]]


def source(values, size, ten=False):
    """The program for these sliders"""
    array = lambda kind, name, a: f"constant {kind} {name}[] = {{{', '.join(map(str, a))}}};\n"
    text = f"#define TEN {int(ten)}\n" + array("ushort", "TABLE", table(values, ten).ravel())
    if d := values.get("definition"):
        radius = min(size) // 80
        up, down = (float(F(d) * F(.01) * F(f)).hex() for f in (.3, .6))
        text += f"#define UP {up}f\n#define DOWN {down}f\n#define RADIUS {radius}\n" + array("uint", "BLUR", blur(radius, 16 if ten else 8))
    return text + KERNEL.read_text()


def passes(values):
    """For render.frames and render.video: the sliders as passes after the stitch, none if all are at 0"""
    values = check(values)

    def adjust(size, ten):
        small = size[0] // 8, size[1] // 8
        if "definition" not in values:
            steps = [("adjust", ("in",), "out", size)]
        elif size[0] % 8 or size[1] % 8:
            raise ValueError("definition needs a width and height that divide by 8")
        else:
            steps = [("shrink", ("in",), "small", small), ("blur_across", ("small",), "across", small), ("blur_down", ("across",), "smooth", small),
                     ("adjust_definition", ("in", "smooth"), "out", size)]
        return source(values, size, ten), steps
    return [adjust] if values else []
