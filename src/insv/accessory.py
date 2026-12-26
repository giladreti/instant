"""Lens guards, dive cases and filters: what is in front of the lens changes how it maps, so the SDK rewrites the lens offset
(ins::RenderModelCreator::ProtectionCaseOffset, 0x4fd6640, and ins::OffsetConvert::convertOffset, 0x5912f70)."""
import math

import numpy as np

from .lens import fov
from .radial import COEFF

TYPES = {                                      # ins::CameraAccessoryType, those that change a camera of ours
    "dive-case-air": 9, "dive-case-water": 10, "lens-guard-a": 11, "lens-guard-s": 12, "lens-guard-as": 13, "nd-filter": 14}
# (camera, type) -> lens type with the accessory. X4 Air has two lenses, 131 and 142, and types of its own for the case.
TARGET = {"X4": {9: 87, 10: 86, 11: 107, 12: 106, 13: 108}, "X5": {9: 118, 10: 117, 11: 115, 12: 115},
          "X6": {9: 199, 10: 198, 11: 197, 12: 197}, "X4 Air": {21: 196}}
AIR = {131: {9: 149, 10: 147, 11: 140, 12: 140, 19: 149, 20: 147}, 142: {9: 150, 10: 148, 11: 141, 12: 141, 19: 150, 20: 148}}
STATE = {9: 120, 10: 119}                      # for both cases when the clip's offset_state is 10 or 11

# ins::Lens::getV6distort (0x592a780): distance of the projection centre, focal length in mm, distortion
KNOWN = {106: (1.94817, 3.74310154, (.7377793719939669, -2.7700429891419356, 14.11492830084103, -28.163174893027904, 0.)),
         107: (1.94817, 3.722975, (.7473497562653975, -2.695390171029795, 13.804811192979784, -27.48301543810945, 0.)),
         108: (1.94817, 3.7320177, (.7445693636692373, -2.7578923238022948, 14.14045211835957, -28.195049183064445, 0.)),
         115: (2., 5.327691706, (.2701227043, 1.213889541, 1.572668844, -10.02050387, 0.)),
         140: (2.314935, 4.421110029437531, (1.1213350827564104, -4.049363617500001, 17.340993832564102, -35.07600902878205, 0.)),
         196: (2.314935, 4.43978343050571, (1.0378480951666667, -2.452682449833333, 7.962634787500002, -18.78608565116668, 0.)),
         197: (2.455428, 8.994672, (1.2522707627500003, 4.338202020899998, -85.27257251719995, 578.8499748226499, -1330.5107531735002)),
         198: (2.45543, 9.2635, (2.799666, -19.355603, 32.47295, 92.466926, 0.))}
# Here the image height has terms up to the 6th power for two lenses; radial.COEFF, which the masks use, ends at the 4th
FINE = {193: (0., .0446046592, -2.21051865e-05, 2.45643803e-06, -2.58126467e-08, 1.61274114e-10, -1.04220336e-12),
        199: (0., .0459657399, -.000404190186, 3.03215887e-05, -6.40814172e-07, 5.3997503e-09, -1.64037143e-11)}


def _height(kind, degrees):
    """Of the image in mm, a polynomial of the angle"""
    c = FINE.get(kind, COEFF[kind])
    y, p = c[0], 1.
    for k in c[1:]:
        p *= degrees
        y += k * p
    return y


def _radius(degrees, xi, k):
    """Distance from the optical axis, in focal lengths, on the unified sphere model with its distortion"""
    a = degrees / 180. * math.pi
    r = math.sin(a) / (math.cos(a) + xi)
    return r + sum(c * r ** (2 * i + 3) for i, c in enumerate(k))


def _fit(kind, xi):
    """getV6DistortAndFocalFromLens (0x590fb80): (focal length in mm, distortion) by least squares, every tenth of a degree"""
    n = int(fov(kind) * .5 / .1 + .5)
    a = np.arange(n) * .1 / 180. * math.pi
    r = np.sin(a) / (np.cos(a) + xi)
    rows = np.stack([r ** p for p in (1, 3, 5, 7, 9)], 1)
    x = np.linalg.lstsq(rows, np.array([_height(kind, i * .1) for i in range(n)]), rcond=None)[0]
    return x[0], (*(x[1:] / x[0]), 0.)


def _scale(kind, xi, k, focal, at90):
    """Pixels per mm on the sensor, from the bare lens: getPhysical2PixelScale (0x58fc1d0), or by its image at 90 degrees only (0x58fbe00)"""
    if at90:
        return _radius(90., xi, k) * focal / _height(kind, 90.)
    t = num = den = 0.
    while True:
        y = _height(kind, t)
        num, den, t = num + _radius(t, xi, k) * focal * y, den + y * y, t + .1
        if t >= fov(kind) * .5:
            return num / den


FOUND = {1: 11, 4: 11, 3: 10, 5: 12}           # offset_state -> type, GetMetaAccessoryType (0x4ffe760)


def number(name, camera, state=0):
    """The SDK's number for one of TYPES on this camera, or for "auto" what the clip's offset_state says"""
    if name == "auto":
        if camera != "X4" or state not in FOUND:
            raise ValueError("this clip does not say what was in front of the lenses; choose it")
        return FOUND[state]
    n = 21 if name == "nd-filter" and camera == "X4 Air" else TYPES[name]
    known = {**TARGET.get(camera, {}), **({14: 115} if camera == "X5" else AIR[131] if camera == "X4 Air" else {})}
    if n not in known:
        raise ValueError(f"the SDK knows no {name} for the {camera}")
    return n


def noted(clip):
    """One of TYPES, what the clip itself says was in front of the lenses, or None where it says nothing or leaves it open"""
    try:
        n = number("auto", clip.camera, clip.meta.get("offset_state", 0))
    except ValueError:
        return None
    return next(k for k, v in TYPES.items() if v == n)


def target(camera, lens, kind, state=0):
    """The lens type that `lens` becomes behind accessory `kind`, or None when the SDK changes nothing"""
    if kind in STATE and state in (10, 11) and camera != "X6":
        return STATE[kind]
    if kind in (14, 15, 16):                   # filters of X5; the SDK warns on other cameras and does the same
        return 115
    new = AIR.get(lens, {}).get(kind) if camera == "X4 Air" and kind != 21 else TARGET[camera].get(kind)
    return None if new == lens else new


def convert(offset, camera, kind, state=0):
    """The version 6 lens offset string with the accessory in front"""
    p = offset.split("_")
    n = int(p[0])
    step, num = (len(p) - 2) // n, lambda v: f"{float(np.float32(v)):.3f}"
    new = target(camera, int(p[step]), kind, state)
    if new is None:
        return offset
    for o in range(1, n * step, step):
        old, xi, k = int(p[o + step - 1]), float(np.float32(p[o])), [float(np.float32(v)) for v in p[o + 11:o + 16]]
        focal = float(np.sqrt(np.float32(p[o + 1]) * np.float32(p[o + 2])))
        centre, f, bend = KNOWN[new] if new in KNOWN else (xi, *_fit(new, xi))
        f *= _scale(old, xi, k, focal, new in (197, 198))
        if new in (106, 107, 108):
            f /= 1.002
        p[o], p[o + 1], p[o + 2], p[o + step - 1] = f"{centre:.6f}", num(f), num(f), str(new)
        p[o + 11:o + 16] = [f"{float(np.float32(v)):.8f}" for v in bend]
    return "_".join(p)
