"""Lens model and lens maps, as the SDK's flowstate code computes them.

Offset string  -> parse()     Insta360Lens::OffsetParser::Parse, version 6
Lens -> map    -> lens_map()  flowstate::FlowstateRender2::FlowMapCpu over an equirect grid,
                              OmniProjection<RadtanDistortPro>::Project
Both lenses    -> merge()     arvrender::MergeUVMap
Everything is double precision until the last step, which rounds to float32.
"""
from dataclasses import dataclass, replace
import numpy as np

# degrees per lens type where it is not 190 (table at 0x49704E0)
_FOV = {1: 220, 2: 210, 3: 170, 4: 236, 6: 211, 8: 220, 9: 210, 10: 200.3, 11: 214, 12: 200, 13: 210, 14: 210, 15: 203, 16: 210,
        17: 210, 18: 191, 19: 200, 22: 208, 23: 205, 24: 196, 25: 200, 26: 210, 28: 203, 29: 196, 31: 200, 32: 210, 33: 200, 34: 151,
        35: 156.6, 37: 133.774, 38: 200, 40: 200, 41: 200, 44: 200, 45: 200, 50: 150, 58: 150, 62: 200, 63: 82, 64: 200, 68: 151,
        70: 200, 71: 200, 74: 150, 75: 150, 80: 150, 81: 150, 82: 150, 85: 200, 89: 150, 102: 158, 103: 155, 111: 147.1, 112: 200,
        113: 200, 121: 150, 122: 110.8, 126: 157.3, 131: 200, 132: 156, 140: 195, 141: 195, 142: 200, 144: 91.74627778172767,
        145: 39.682267222317165, 149: 200, 150: 200, 151: 150, 152: 150, 154: 200, 155: 200, 156: 195, 176: 90.6, 177: 110.4, 178: 121,
        179: 126.4, 190: 98, 191: 106.6, 193: 200, 194: 145, 195: 189}


# ins::Offset and the offset conversion have a table of their own (0x479F7E0), with other values for these
_MASK_FOV = {56: 210, 114: 158, 115: 195, 118: 200, 120: 200, 151: 190, 152: 190, 196: 195}


def fov(kind):
    """What a lens type sees, in degrees, as masks and offsets have it"""
    return _MASK_FOV.get(kind, _FOV.get(kind, 190))


@dataclass(frozen=True)
class Lens:
    xi: float
    f: tuple          # fx, fy
    c: tuple          # centre, relative to this lens's own image
    euler: tuple      # yaw, pitch, roll in degrees
    t: tuple
    d: tuple          # k1..k5, p1..p4, s1..s4
    size: tuple
    type: int

    @property
    def fov(self):
        """In degrees"""
        return fov(self.type)

    def resized(self, w, h):
        """GeometryWrapper::resetResolution"""
        s = (w - 1) / (self.size[0] - 1), (h - 1) / (self.size[1] - 1)
        return replace(self, f=(self.f[0] * s[0], self.f[1] * s[1]), c=(self.c[0] * s[0], self.c[1] * s[1]), size=(w, h))


def crop(offset, src, dst):
    """The offset string of a version 6 lens after the camera cropped its `src` (w, h) image to `dst` around the centre"""
    p = offset.strip().split("_")
    n = int(p[0])
    step = (len(p) - 2) // n
    num = lambda v: f"{v:.3f}"
    for i in range(n):
        o = 1 + i * step
        cx, cy = float(p[o + 3]), float(p[o + 4])
        p[o + 3] = num(cx - i * src[0] - (src[0] - dst[0]) / 2 + i * dst[0])
        p[o + 4] = num(cy - (src[1] - dst[1]) / 2)
        p[o + step - 3], p[o + step - 2] = str(n * dst[0]), str(dst[1])
    return "_".join(p)


def parse(offset):
    """A version 6 lens offset string to its lenses."""
    p = offset.strip().split("_")
    n, version = int(p[0]), int(p[-1])
    if version >> 16 != 6:
        raise ValueError(f"lens offset version {version >> 16} is not supported yet")
    if (len(p) - 2) % n:
        raise ValueError("malformed lens offset")
    k, out = (len(p) - 2) // n, []
    for i in range(n):
        v = [float(x) for x in p[1 + i * k:1 + (i + 1) * k]]
        w, h, kind = int(v[-3]), int(v[-2]), int(v[-1])
        if n == 2:
            w //= 2
        out.append(Lens(v[0], (v[1], v[2]), (v[3] - (i * w if n == 2 else 0), v[4]), tuple(v[5:8]), tuple(v[8:11]), tuple(v[11:-3]), (w, h), kind))
    return out


def qmul(a, b):
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return np.array([w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                     w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])


def _qaxis(axis, angle):
    q = np.zeros(4)
    q[axis], q[3] = np.sin(angle / 2), np.cos(angle / 2)
    return q


def lens_rotation(lens, first_of_two):
    """Quaternion (x,y,z,w) from the sphere to the lens. Lens 0 of a pair is turned round by 180 degrees."""
    yaw, pitch, roll = (np.pi * a / 180 for a in lens.euler)
    q = qmul(qmul(_qaxis(1, pitch + np.pi / 2), _qaxis(2, yaw)), _qaxis(0, roll))
    return qmul(q, np.array([0, 0, 1., 0])) if first_of_two else q


def project(lens, x, y, z, max_fov):
    """OmniProjection<RadtanDistortPro>::Project: pixel coordinates and which rays are inside the lens."""
    r = np.sqrt(x * x + y * y + z * z)
    ok = z / r >= np.cos(max_fov * .5) - .01
    k = 1 / (r * lens.xi + z)
    x, y = x * k, y * k
    r2 = x * x + y * y
    k1, k2, k3, k4, k5, p1, p2, p3, p4, s1, s2, s3, s4 = lens.d
    d = k1 * r2 + 1 + k2 * (r2 * r2) + r2 * (r2 * r2) * k3 + k4 * (r2 * (r2 * (r2 * r2))) + r2 * (r2 * (r2 * r2)) * r2 * k5
    a, b = p3 * r2 + p1, p4 * r2 + p2
    u = a * (x * x + x * x + r2) + x * d + (b + b) * (y * x) + s1 * r2 + s3 * (r2 * r2)
    v = b * (y * y + y * y + r2) + y * d + (a + a) * (y * x) + r2 * s2 + r2 * r2 * s4
    return u * lens.f[0] + lens.c[0], v * lens.f[1] + lens.c[1], ok


def lens_map(lens, first_of_two, size, src):
    """float32 (H, W, 3): u, v of an equirect grid, and 1 inside the lens. Outside, u and v are -1/(n-1)."""
    w, h = size
    x, y = np.meshgrid(np.arange(w), np.arange(h))
    el, az = np.pi / 2 - (np.pi / (h - 1)) * y, 2 * np.pi - x * (2 * np.pi / w)
    vx, vy, vz = np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)
    qx, qy, qz, qw = lens_rotation(lens, first_of_two)
    tx, ty, tz = 2 * (qy * vz - qz * vy), 2 * (qz * vx - qx * vz), 2 * (qx * vy - qy * vx)
    vx, vy, vz = vx + qw * tx + (qy * tz - qz * ty), vy + qw * ty + (qz * tx - qx * tz), vz + qw * tz + (qx * ty - qy * tx)
    u, v, ok = project(lens.resized(*src), vx, vy, vz, np.pi * _FOV.get(lens.type, 190) / 180 * 1.05)
    uv = np.stack([np.where(ok, u, -1) * (1 / (src[0] - 1)), np.where(ok, v, -1) * (1 / (src[1] - 1)), ok], -1)
    return uv.astype(np.float32)


def merge(left, right, src_width, moved=False):
    """The lookup texture: the left lens in the first half of a side by side frame, the right in the second.
    Outside a lens u is -1 normalised by the width of both halves together; once a stitch has moved the seam it is halved and
    offset like any other."""
    h, none = np.float32(.5), np.float32(-1 / (2 * src_width - 1))
    outside = (none * h, none * h + h) if moved else (none, none)
    return np.stack([np.where(left[..., 2] > 0, left[..., 0] * h, outside[0]), left[..., 1],
                     np.where(right[..., 2] > 0, right[..., 0] * h + h, outside[1]), right[..., 1]], -1).astype(np.float32)
