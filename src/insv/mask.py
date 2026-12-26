"""Fisheye masks: which part of each lens image is usable, `TemplateBlenderImpl::calcFisheyeMaskv`."""
import cv2
import numpy as np
from .alpha import _turn, acosf, atan2f, cosf, sinf
from .radial import COEFF
F = np.float32
SIZE = 800
FEATHER = float(F(1 / 4.1))

# (degrees around the lens edge, usable angle in degrees) per camera model, for the left and right lens.
EDGE = {
    "X6": (((0, 90.2), (13, 90.2), (18, 91.25), (24, 92.25), (28, 93.25), (37, 94.25), (45, 95.5), (53.5, 96.5), (57, 97.5), (61, 98.5), (70, 99.5)),
           ((0, 91), (10, 91), (13, 91), (18, 91.5), (40, 95.5), (57, 98.5), (61, 100))),
    "X4 Air": (((0, 91.3), (13, 91.3), (18, 93.25), (24, 94.5), (28, 95.5), (37, 96.5), (45, 96.5), (53.5, 96.5), (57, 97.5), (61, 98.5), (70, 99.5)),
               ((0, 91.5), (10, 91.5), (15, 92), (18, 93.5), (23, 95.25), (30, 97), (31, 97.5))),
    "X5": (((0, 90.5), (11, 90.5), (17, 92), (33, 95.7), (57, 97)),
           ((0, 91.5), (10, 91.5), (15, 92), (20, 93), (27, 94), (40, 97))),
}
EDGE["X4"] = EDGE["X4 Air"]
# The right lens with a cooling shell on the camera; the others do not change
SHELL = {
    "X4": ((0, 90.8), (14, 91), (19, 91.5), (24, 92.5), (28, 93.5), (37, 94.5), (45, 94.5), (53.5, 95.5), (57, 96.5), (61, 97.5), (70, 99.5)),
    "X5": ((0, 90.5), (11, 90.5), (17, 90.5), (20, 91.5), (24, 92), (28, 92.5), (37, 93), (45, 94.5), (53.5, 95.5), (57, 96.5), (61, 97)),
}
SHELL[115] = SHELL[156] = *SHELL["X5"][:7], (45, 94)      # X5 with a lens guard

# The same by lens type, for lenses with an accessory in front (see accessory.py) that have tables of their own
_CASE = ((0, 91), (13, 91), (18, 91), (24, 94.5), (28, 95.5), (37, 96.5), (45, 96.5), (53.5, 96.5), (57, 97.5), (61, 98.5), (70, 99.5)),
_WATER, _GUARD = (((0, 90.5), (10, 90.5), (20, 91.8), (60, 94)),), (((0, 90.5), (11, 90.5), (17, 92), (33, 94)), ((0, 91.5), (10, 91.5), (15, 92), (18, 93.5), (23, 94)))
_DEEP = ((0, 91), (10, 91), (32, 92.5), (55, 93.5)),
BEHIND = {**dict.fromkeys((86, 87, 147, 148, 149, 150), _CASE * 2), **dict.fromkeys((117, 118, 198, 199), _WATER * 2), **dict.fromkeys((119, 120), _DEEP * 2),
          **dict.fromkeys((115, 156, 197), _GUARD)}
LIMIT = {**dict.fromkeys((106, 107, 140, 141, 196), 96.), 198: 94., 199: 94.}      # degrees where the mask ends at most; else 2 less than half of what the lens sees


def radius(kind, deg):
    c, a = COEFF[kind], np.asarray(deg, F).astype(float)
    return (c[1] * a + c[0] + a * a * c[2] + c[3] * (a * (a * a)) + c[4] * (a * (a * (a * a)))).astype(F)


def edge_radius(lens, fov):
    """Radius in pixels of the image at half the field of view, `ins::Offset::setOffset`."""
    xi, k = float(F(lens.xi)), [float(F(v)) for v in lens.d[:5]]
    a = np.pi * fov / 360
    p2 = (np.sin(a) / (xi + np.cos(a))) ** 2
    p = np.sqrt(p2)
    p5 = p2 * p * p2
    s = k[1] * p5 + (k[0] * (p2 * p) + p) + k[2] * (p5 * p2)
    s = s + k[3] * (p5 * p2 * p2) + p2 * (p5 * p2 * p2) * k[4]
    return F(float(np.sqrt(F(lens.f[0]) * F(lens.f[1]))) * s)


def disc(lens, limit, fov, size=SIZE):
    """The lens circle at `limit` degrees, turned 90 degrees counterclockwise. Returns image, centre and scale."""
    full = F(lens.size[0])
    k = F(size) / full
    cx = F(np.trunc(F(lens.c[1])))
    cy = F(np.trunc(full - F(lens.c[0])))
    r = F(F(radius(lens.type, limit) * edge_radius(lens, fov)) / radius(lens.type, fov / 2)) * k
    img = np.zeros((size, size), np.uint8)
    cv2.circle(img, (int(k * cx), int(k * cy)), int(r), 255, -1, 8, 0)
    y, half = F(k * cy), F(F(0.9396926) * r)
    return img, (cx, cy, k), (max(0, int(y - half)), int(min(F(size), F(half + y))))


def _trim(img, cx, cy, limits, rows, squared=False):
    """Clear the right half (the lens's lower edge) from the outside in, up to the limit at each angle."""
    n = img.shape[1]
    y = np.arange(*rows).astype(F)[:, None] - cy
    x = np.arange(n // 2 + 1, n).astype(F)[None] - cx
    dist = x * x + y * y
    if not squared:
        dist = np.sqrt(dist)
    ay, ax = np.broadcast_arrays(np.abs(y), np.abs(x))
    ang = ((atan2f(ay, ax) * F(180)).astype(float) / np.pi).astype(F)
    outside = np.logical_and.accumulate((dist > limits(ang))[:, ::-1], 1)[:, ::-1]
    img[slice(*rows), n // 2 + 1:][outside] = 0


def _ramp(table, base, f=lambda v: v):
    """Piecewise linear lookup of the table, `base` past its end."""
    t = np.array(table, F)

    def limits(ang):
        lim = np.full(ang.shape, base, F)
        for (a0, v0), (a1, v1) in zip(t, t[1:]):
            s = (ang >= a0) & (a1 > ang)
            lim[s] = f((ang[s] - a0) * F(F(v1 - v0) / F(a1 - a0)) + v0)
        return lim
    return limits


def _polynomial_edge(lens, table, fov, size):
    """X4, X4 Air, X6: calcFisheyeMaskErodeCircleMethord2"""
    limit = LIMIT.get(lens.type, fov / 2 - 2)
    img, (cx, cy, k), rows = disc(lens, limit, fov, size)
    base = radius(lens.type, fov / 2)
    rad = lambda deg: F(radius(lens.type, deg) * edge_radius(lens, fov)) / base * k
    _trim(img, F(cx * k), F(cy * k), _ramp(table, rad(limit), rad), rows)
    return img


def _sample(m, x, y):
    """Bilinear sample of a lens map, wrapping around in x (0x5adf310)"""
    h, w = m.shape[:2]
    x = np.fmod(x, F(w)) + (F(w) if x < 0 else F(0))
    y = min(y, F(h) - F(1))
    x0, y0 = int(x), int(y) if y > 0 else 0
    x1, y1 = (x0 + 1) % w, min(y0 + 1, h - 1)
    wx, wy = F(x0) + (F(1) - x), (F(1) - y) + F(y0) if y > 0 else F(1)
    a = wx * wy
    return ((m[y0, x1] * (wy - a) + a * m[y0, x0]) + m[y1, x0] * (wx - a)) + (((F(1) - wx) - wy) + a) * m[y1, x1]


def _square_radius(lens, first, m, deg, around, size):
    """calcSquareRadiusFromFOV: squared mask radius `deg` off axis, looked up in the lens map (H, W, 2)"""
    a, b = F(float(F(deg)) * np.pi / 180), F(float(F(around)) * np.pi / 180)
    s, c = sinf(a), cosf(a)
    v = sinf(b) * s, s * cosf(b), c
    yaw, pitch, roll = lens.euler
    r = _turn(_turn(_turn(np.eye(3, dtype=F), "pitch", F(F(pitch) + F(90))), "yaw", yaw), "roll", roll)
    r = (_turn(r, "yaw", 180) if first else r).T
    x, y, z = (r[:, 0] * v[0] + r[:, 1] * v[1]) + r[:, 2] * v[2]
    n = np.sqrt((x * x + y * y) + z * z)
    lat, lon = acosf(z / n), atan2f(y / n, x / n)
    pi2 = F(6.2831855)
    h, w = m.shape[:2]
    q = _sample(m, F(w) * ((pi2 - np.fmod(lon + pi2, pi2)) / pi2), F(float(F(h) - F(1)) * (float(lat) / np.pi)))
    d = q * F(size) - np.array([F(size) / F(lens.size[k]) * F(lens.c[k]) for k in (0, 1)], F)
    return d[0] * d[0] + d[1] * d[1]


def _sampled_edge(lens, first, m, table, fov, size, last):
    """X5: calcFisheyeMaskErodeCircleMethord3, squared radii read from the lens map"""
    rad = lambda deg, around: _square_radius(lens, first, m, deg, around, size)
    r = np.sqrt(rad(min(fov / 2 - 2, last), 0))
    k = F(size) / F(lens.size[0])
    cx, cy = F(np.trunc(F(lens.c[1]))) * k, F(np.trunc(F(lens.size[0]) - F(lens.c[0]))) * k
    img = np.zeros((size, size), np.uint8)
    cv2.circle(img, (int(cx), int(cy)), int(r), 255, -1, 8, 0)
    half = r * F(0.9396926)
    _trim(img, cx, cy, _ramp([(a, rad(d, a)) for a, d in table], r * r), (max(0, int(cy - half)), int(min(F(size), half + cy))), True)
    return img


def masks(lenses, camera, maps=None, size=SIZE, shell=False):
    """One float32 mask per lens. maps: the lens maps, only needed for X5. shell: the camera is in its cooling shell"""
    out, kind = [], lenses[0].type
    left, right = BEHIND.get(kind, EDGE[camera])
    if shell and (kind in SHELL or kind not in BEHIND):      # behind a dive case it changes nothing
        right = SHELL.get(kind if kind in SHELL else camera, right)
    tables = left, right
    for i, (lens, table) in enumerate(zip(lenses, tables)):
        fov = lens.fov
        img = _sampled_edge(lens, i == 0, maps[i][..., :2], table, fov, size, tables[0][-1][1]) if camera == "X5" else _polynomial_edge(lens, table, fov, size)
        img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
        if lens.type not in (86, 87):                  # the dive case of X4 goes through the code for X3
            img[0] = img[:, 0] = img[:, -1] = 0
        d = cv2.distanceTransform(img, cv2.DIST_L2, 5, dstType=cv2.CV_32F)
        out.append(np.minimum(d * F(FEATHER), F(1)))
    return out
