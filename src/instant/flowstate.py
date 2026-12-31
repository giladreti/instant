"""FlowState with rolling shutter: `MultiFlowstateSystem::getEquirectangleFlowMap`, `FlowstateRender2::FlowMapCpu`."""
import functools
from math import acos

import numpy as np

from . import gyro, native
from .lens import _FOV, lens_rotation, project, qmul

STEPS = 50                # the frame's rows are covered by 51 orientations


def mul(d, q):
    """d * q for (..., 4) quaternions (x, y, z, w), added up in the SDK's order"""
    dx, dy, dz, dw = np.moveaxis(np.asarray(d, float), -1, 0)
    qx, qy, qz, qw = np.moveaxis(np.asarray(q, float), -1, 0)
    return np.stack([(qz * dy + qx * dw) - (qy * dz - qw * dx), (qw * dy + qy * dw) + (qx * dz - qz * dx),
                     (dw * qz - dy * qx) + (qy * dx + qw * dz), (dw * qw - dy * qy) - (qx * dx + qz * dz)], -1)


def conj(q):
    return np.array([-q[0], -q[1], -q[2], q[3]])


def row_times(t, sweep):
    """When the 51 rows were exposed: `t` is the middle of the frame, `sweep` the seconds from first to last row"""
    f = t - sweep * .5
    return np.array([k * .02 * sweep + f for k in range(STEPS)] + [f + sweep])


class _Segments:
    """slerp between neighbours of a list of quaternions, for many points at once"""

    def __init__(self, q):
        self.q = q
        a, b = q[:-1], q[1:]
        d = (a[:, 2] * b[:, 2] + b[:, 0] * a[:, 0]) + (a[:, 3] * b[:, 3] + b[:, 1] * a[:, 1])
        self.linear, self.sign = np.abs(d) >= .9999999999999998, np.where(d < 0, -1., 1.)
        self.th = np.array([acos(min(1., abs(v))) for v in d.tolist()])        # numpy's arccos is not libm's
        self.s = np.where(self.linear, 1., np.sin(self.th))

    def at(self, p):
        i = np.floor(p).astype(np.int64)
        k = np.clip(i, 0, STEPS - 1)
        t = p - i
        lin, th = self.linear[k], self.th[k]
        u = np.where(lin, 1. - t, np.sin((1. - t) * th) / self.s[k])
        v = np.where(lin, t, np.sin(t * th) / self.s[k]) * self.sign[k]
        r = self.q[k] * u[..., None] + self.q[k + 1] * v[..., None]
        r[i < 0], r[i >= STEPS] = self.q[0], self.q[-1]
        return r


@functools.cache
def _directions(w, h):
    """Of the points of an equirectangular grid"""
    x, y = np.meshgrid(np.arange(w, dtype=float), np.arange(h, dtype=float))
    el, az = np.pi / 2 - (np.pi / float(h - 1)) * y, 2 * np.pi - 0. - x * (2 * np.pi / w)
    return np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)


@functools.cache
def _way(w, h):
    """_directions as one array"""
    return np.stack(_directions(w, h))


def lens_map(lens, mount, view, middle, rows, size, src):
    """float32 (H, W, 3): u, v in one lens's image and 1 inside the lens, for a stabilised equirectangular grid.
    mount: from the body to the lens; view: from the output to the world, both quaternions; middle, rows: the body's
    orientation at the middle of the frame and at its 51 rows."""
    (w, h), (vx, vy, vz) = size, _directions(*size)
    lens = lens.resized(*src)
    fov = np.pi * _FOV.get(lens.type, 190) / 180. * 1.2
    seg = _Segments(np.asarray(rows))
    if c := native.library("maps"):
        d = lambda *a: np.ascontiguousarray(np.concatenate([np.ravel(x) for x in a]), float)
        native.give(c.lens_map, w, h, _way(w, h), d(lens.xi, lens.f, lens.c, lens.d), d(mount), d(view), d(middle), d(seg.q), d(np.where(seg.linear, 0., seg.th)), d(seg.s), d(seg.sign),
                    d(np.cos(fov * .5) - .01), d(src), out := np.empty((h, w, 3), np.float32))
        return out
    nu, nv = 1. / (src[0] - 1), 1. / (src[1] - 1)

    def at(q, k):
        qx, qy, qz, qw = np.moveaxis(np.broadcast_to(q, (k.sum(), 4)), -1, 0)
        a, b, c = vx[k], vy[k], vz[k]
        tx, ty, tz = c * qy - qz * b, a * qz - c * qx, b * qx - a * qy
        tx, ty, tz = tx + tx, ty + ty, tz + tz
        u, v, ok = project(lens, (tz * qy - ty * qz) + (a + qw * tx), (tx * qz - tz * qx) + (b + qw * ty), ty * qx - tx * qy + (tz * qw + c), fov)
        return np.where(ok, u, -1.) * nu, np.where(ok, v, -1.) * nv, ok

    every = np.ones((h, w), bool)
    pu, pv, inside = (a.reshape(h, w) for a in at(mul(mul(mount, middle), view), every))
    ok = inside.copy()
    todo = inside.copy()
    for _ in range(4):
        nu_, nv_, o = at(mul(mul(mount, seg.at(pv[todo] * 1. * STEPS)), view), todo)
        moved = np.sqrt((src[0] * (nu_ - pu[todo])) ** 2 + (src[1] * (nv_ - pv[todo])) ** 2)
        pu[todo], pv[todo] = nu_, nv_
        more = todo.copy()
        more[todo] = moved >= 4.
        todo = more
        if not todo.any():
            break
    fu, fv, o = at(mul(mul(mount, seg.at(pv[inside] * 1. * STEPS)), view), inside)
    out = np.full((h, w, 3), -1, np.float32)
    ok[inside] = o
    out[..., 2] = ok
    out[inside, 0], out[inside, 1] = np.where(o, fu, -1), np.where(o, fv, -1)
    return out


# --- the shader's view matrix: float32 throughout, in the SDK's order of operations -------------------------------
_F = np.float32
_S = _F(-8.742277657347586e-08)                               # sin of a float32 half turn
_HALF = _F(.4999999701976776)
_A, _B = (-_HALF, _HALF, _HALF, _HALF), (_F(.5), _F(-.5), _F(-.5), _F(.5))


def _swap(q):
    """StabilizerUtil::QuatFromGyrostablib: A * q * B, gyro axes to render axes."""
    q0, q1, q2, q3 = q
    (A0, A1, A2, A3), (B0, B1, B2, B3) = _A, _B
    z = (q2 * A3 + q1 * A0) + (A2 * q3 - q0 * A1)
    x = (q0 * A3 + q2 * A1) + (A0 * q3 - q1 * A2)
    y = (q1 * A3 + q0 * A2) + (A1 * q3 - q2 * A0)
    w = (q3 * A3 - q2 * A2) - (q0 * A0 + A1 * q1)
    return ((B3 * x + B2 * y) + B0 * w) - B1 * z, ((B3 * y + B0 * z) + B1 * w) - B2 * x, \
           ((z * B3 + B1 * x) + B2 * w) - B0 * y, (B3 * w - (B0 * x + B1 * y)) - B2 * z


def _inverse_quat(q):
    x, y, z, w = q
    n = (w * w + z * z) + (y * y + x * x)
    r = _F(1.000244140625) if n < 1 else _F(.999755859375)    # rcpps of a value next to one (Intel)
    k = (r + r) - (n * r) * r
    return -x * k, -y * k, -z * k, w * k


def _cast(q):
    """The object's quaternion as a column-major 4x4."""
    x, y, z, w = q
    xx, yy, zz, xy, xz, yz, xw, yw, zw = x * x, y * y, z * z, x * y, x * z, y * z, x * w, y * w, z * w
    d = lambda v: v + v
    m = np.eye(4, dtype=_F)
    m[0, :3] = _F(1) - d(yy + zz), d(xy + zw), d(xz - yw)
    m[1, :3] = d(xy - zw), _F(1) - d(xx + zz), d(yz + xw)
    m[2, :3] = d(xz + yw), d(yz - xw), _F(1) - d(xx + yy)
    return m


def _inverse(m):
    """glm::detail::compute_inverse for float; m[column][row]."""
    c = lambda a, b, i, j: m[a, i] * m[b, j] - m[b, i] * m[a, j]
    c00, c02, c03 = c(2, 3, 2, 3), c(1, 3, 2, 3), c(1, 2, 2, 3)
    c04, c06, c07 = c(2, 3, 1, 3), c(1, 3, 1, 3), c(1, 2, 1, 3)
    c08, c10, c11 = c(2, 3, 1, 2), c(1, 3, 1, 2), c(1, 2, 1, 2)
    c12, c14, c15 = c(2, 3, 0, 3), c(1, 3, 0, 3), c(1, 2, 0, 3)
    c16, c18, c19 = c(2, 3, 0, 2), c(1, 3, 0, 2), c(1, 2, 0, 2)
    c20, c22, c23 = c(2, 3, 0, 1), c(1, 3, 0, 1), c(1, 2, 0, 1)
    f = [(c00, c00, c02, c03), (c04, c04, c06, c07), (c08, c08, c10, c11), (c12, c12, c14, c15), (c16, c16, c18, c19), (c20, c20, c22, c23)]
    v = [(m[1, i], m[0, i], m[0, i], m[0, i]) for i in range(4)]
    s = (1, -1, 1, -1)
    inv = np.zeros((4, 4), _F)
    for col, (a, b, d, fa, fb, fd) in enumerate(((1, 2, 3, 0, 1, 2), (0, 2, 3, 0, 3, 4), (0, 1, 3, 1, 3, 5), (0, 1, 2, 2, 4, 5))):
        for i in range(4):
            t = (v[a][i] * f[fa][i] + v[d][i] * f[fd][i]) - v[b][i] * f[fb][i]
            inv[col, i] = t if s[(col + i) % 2] == 1 else -t
    det = (m[0, 1] * inv[1, 0] + m[0, 3] * inv[3, 0]) + (m[0, 0] * inv[0, 0] + inv[2, 0] * m[0, 2])
    return inv * (_F(1) / det)


_SPHERE = np.array([[-1, 0, -_S, 0], [0, 1, 0, 0], [_S, 0, -1, 0], [0, 0, 0, 1]], _F)


def rotation(average, heading=None):
    """FSParam's 4x4 for the frame's average orientation (x, y, z, w). heading: what direction lock turns the view by"""
    matrix = lambda q: _cast(_inverse_quat(_swap([_F(v) for v in q])))
    m, s = matrix(average), _SPHERE
    if heading is not None:
        d = matrix(heading)
        m = np.stack([np.append((c[0] * d[0] + c[1] * d[1] + c[2] * d[2])[:3], c[3]) for c in m])
    p = np.stack([(s[2] * c[2] + s[3] * c[3]) + (s[0] * c[0] + s[1] * c[1]) for c in m])
    i = _inverse(p)
    return np.stack([_S * i[:, 2] - i[:, 0], i[:, 1], -_S * i[:, 0] - i[:, 2], i[:, 3]], 1)


def quat(m):
    """Eigen's quaternion of a rotation matrix, m[row][column]"""
    t = m[0][0] + m[1][1] + m[2][2]
    q = np.zeros(4)
    if t > 0:
        t = np.sqrt(t + 1)
        q[3] = .5 * t
        t = .5 / t
        q[:3] = (m[2][1] - m[1][2]) * t, (m[0][2] - m[2][0]) * t, (m[1][0] - m[0][1]) * t
    else:
        i = 1 if m[1][1] > m[0][0] else 0
        i = 2 if m[2][2] > m[i][i] else i
        j, k = (i + 1) % 3, (i + 2) % 3
        t = np.sqrt(m[i][i] - m[j][j] - m[k][k] + 1)
        q[i] = .5 * t
        t = .5 / t
        q[3], q[j], q[k] = (m[k][j] - m[j][k]) * t, (m[j][i] + m[i][j]) * t, (m[k][i] + m[i][k]) * t
    return q


def mount(lens, first_of_two):
    """IMU to lens. The SDK keeps the lens's rotation as a matrix and goes back to a quaternion (Eigen), which costs a few ulps."""
    x, y, z, w = (float(v) for v in lens_rotation(lens, False))
    tx, ty, tz = 2 * x, 2 * y, 2 * z
    wx, wy, wz, xx, xy, xz, yy, yz, zz = tx * w, ty * w, tz * w, tx * x, ty * x, tz * x, ty * y, tz * y, tz * z
    q = quat([[1 - (yy + zz), xy - wz, xz + wy], [xy + wz, 1 - (xx + zz), yz - wx], [xz - wy, yz + wx, 1 - (xx + yy)]])
    return qmul(q, np.array([0, 0, 1., 0])) if first_of_two else q


class Stabiliser:
    """FlowState of one clip: the two lens maps and the view matrix of any frame."""

    def __init__(self, path, m, lenses, src, size=(200, 100), lock=None, photo=False):
        """lock: for direction lock, how many frames the clip has. photo: one moment for all rows, given by the metadata"""
        self.lenses, self.src, self.size = lenses, src, size
        self.track = gyro.Track(*gyro.orientation(gyro.samples(path)) if gyro.usable(path) else (np.zeros(1), np.array([[0., 0., 0., 1.]])))
        self.times = np.full((2, 1), m["first_frame_timestamp"] / 1e6) if photo else gyro.frame_times(path, m)
        self.sweep = 0. if photo else m["rolling_shutter_time"] / 1000.
        self.mounts = [mount(l, i == 0) for i, l in enumerate(lenses)]
        if len(self.track.times) > 1:                            # `PrecomputeStabilization::Trim` loses the last one
            self.track = gyro.Track(self.track.times[:-1], self.track.quats[:-1])
        self.heading = None
        if lock:
            from .lock import Lock
            self.heading = Lock(lenses[0], self.track, self.times[0, :lock])

    def attitude(self, n):
        """The camera's quaternion in the middle of the frame"""
        return gyro.average(self.track.at(self.times[:, n]).tolist())

    def frame(self, n):
        """(left map, right map), 4x4"""
        if n >= self.times.shape[1]:
            raise ValueError(f"the clip has gyro times for {self.times.shape[1]} frames only")
        t = self.times[:, n]
        middle = self.track.at(t)
        mean = gyro.average(middle.tolist())
        view = conj(mean)
        return [lens_map(l, self.mounts[i], view, middle[i], self.track.at(row_times(t[i], self.sweep)), self.size, self.src)
                for i, l in enumerate(self.lenses)], rotation(mean, self.heading and self.heading.at(t[0]))


def merge(left, right, moved=False):
    """The lookup texture. Unlike the unstabilised one, u and v are -1 outside a lens. moved: see lens.merge"""
    h = np.float32(.5)
    a, b = (-h, 0) if moved else (-1, -1)
    return np.stack([np.where(left[..., 2] > 0, left[..., 0] * h, a), left[..., 1],
                     np.where(right[..., 2] > 0, right[..., 0] * h + h, b), right[..., 1]], -1).astype(np.float32)
