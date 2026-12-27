"""Direction lock: the view turns with a smoothed heading of the camera. `FootageRotation3dFilter_FIR`, type kZDirectional."""
from math import acos, atan2, cos, pi, sin, sqrt

import numpy as np

from . import gyro
from .flowstate import conj, mount, mul, quat

STEEP = .8660254037844387         # an axis within 30 degrees of the vertical has no heading of its own
ROUNDS = 300
NUDGE = 1e-6
_acos = np.frompyfunc(acos, 1, 1)        # numpy's own is not libm's
AXES = np.array([1., 0, 0]), np.array([0, 0, 1.])


def turn(q, v):
    """Eigen's quaternion times vector, for (..., 4) quaternions"""
    x, y, z, w = np.moveaxis(np.asarray(q, float), -1, 0)
    a, b, c = v
    tx, ty, tz = c * y - b * z, a * z - c * x, b * x - a * y
    tx, ty, tz = tx + tx, ty + ty, tz + tz
    return np.stack([(tz * y - ty * z) + (w * tx + a), (tx * z - tz * x) + (w * ty + b), c + w * tz + (ty * x - tx * y)], -1)


def _undistort(d, x0, y0):
    """RadtanDistortPro, undone by Gauss-Newton (0x62b9b60)"""
    k1, k2, k3, k4, k5, p1, p2, p3, p4, s1, s2, s3, s4 = d
    x, y = x0, y0
    for _ in range(20):
        xx, yy, xy = x * x, y * y, y * x
        r = xx + yy
        r2, r3 = r * r, r * (r * r)
        r4 = r * r3
        r5 = r * r4
        a, m, b, n = p3 * r + p1, xx + xx + r, p4 * r + p2, yy + yy + r
        k = k1 * r + 1. + k2 * r2 + k3 * r3 + k4 * r4 + r5 * k5
        u = a * m + k * x + xy * (b + b) + s1 * r + s3 * r2
        v = b * n + k * y + (a + a) * xy + s2 * r + s4 * r2
        cross = 4. * xy * r * k2 + (xy + xy) * k1 + xy * 6. * r2 * k3 + 8. * xy * r3 * k4 + xy * (10. * k5) * r4
        ux = (p3 + p3) * x * m + x * 6. * a + 4. * p4 * xx * y + (b + b) * y \
            + ((3. * xx + yy) * k1 + 1. + (4. * xx * r + r2) * k2 + (xx * 6. * r2 + r3) * k3 + k4 * (8. * xx * r3 + r4)
               + (10. * xx * r4 + r5) * k5) + (s1 + s1) * x + 4. * s3 * x * r
        uy = (y + y) * a + m * ((p3 + p3) * y) + 4. * p4 * yy * x + (b + b) * x + cross + (s1 + s1) * y + 4. * s3 * y * r
        vx = (p4 + p4) * x * n + b * (x + x) + 4. * p3 * xx * y + (a + a) * y + cross + (s2 + s2) * x + 4. * s4 * x * r
        vy = (10. * yy * r4 + r5) * k5 + ((xx + 3. * yy) * k1 + 1. + (4. * yy * r + r2) * k2 + (yy * 6. * r2 + r3) * k3 + (r3 * (8. * yy) + r4) * k4) \
            + (n * ((p4 + p4) * y) + b * (y * 6.) + yy * (4. * p3) * x + (a + a) * x) + (s2 + s2) * y + y * (4. * s4) * r
        eu, ev = x0 - u, y0 - v
        # (J^T J)^-1 J^T e
        A, B, C = ux * ux + vx * vx, ux * uy + vx * vy, uy * uy + vy * vy
        i = 1. / (A * C - B * B)
        i00, i01, i11 = C * i, -B * i, A * i
        x, y = ((ux * i00 + uy * i01) * eu + (vx * i00 + vy * i01) * ev) + x, ((ux * i01 + uy * i11) * eu + (vx * i01 + vy * i11) * ev) + y
        if eu * eu + ev * ev < 1e-15:
            break
    return x, y


def _unit(x, y, z):
    n = (x * x + y * y) + z * z
    if n > 0:
        n = sqrt(n)
        return x / n, y / n, z / n
    return x, y, z


def look(x, y, z):
    """`ins::lookAt` from (x, y, z) to the origin with z up: the columns ahead, side and top"""
    f = _unit(-x, -y, -z)
    s = f[2] * 0. - f[1] * 1., f[0] * 1. - f[2] * 0., 0. * f[1] - 0. * f[0]
    if sqrt((s[0] * s[0] + s[1] * s[1]) + s[2] * s[2]) <= 2.220446049250313e-16:      # vertical: up leans a little towards x
        s = -(f[1] * 1. - f[2] * 0.), -(f[2] * NUDGE - f[0] * 1.), -(0. * f[0] - NUDGE * f[1])
    s = _unit(*s)
    return f, s, _unit(f[1] * s[2] - f[2] * s[1], s[0] * f[2] - s[2] * f[0], s[1] * f[0] - f[1] * s[0])


def axes(lens):
    """From the camera's front, straight and level, to the IMU: `getQuaternionToRenderCenter` of the left lens, a quarter turn on"""
    (w, h), xi = lens.size, lens.xi
    x, y = _undistort(lens.d, (.5 * w - .5 - lens.c[0]) * (1. / lens.f[0]), (.5 * h - .5 - lens.c[1]) * (1. / lens.f[1]))
    r = x * x + y * y
    z = 1. - (r + 1.) * xi * (1. / (sqrt(1. - (xi * xi - 1.) * r) + xi))
    k = 1. / sqrt(z * z + r)
    q = quat(list(zip(*look(*turn(conj(mount(lens, False)), (k * x, k * y, z * k)).tolist()))))
    return np.array([q[1], -q[0], q[3], -q[2]])


def _wrap(a):
    return a - 2 * pi if a > pi else a + 2 * pi if a < -pi else a


def _headings(q, window):
    """`ZDirectionalPathPlan`: one heading per frame. Where the main axis points up or down the other one leads, offset so that
    the heading runs on; the offset is worked off afterwards, at most three quarters of a turn per window."""
    main, other = AXES if int((np.abs(turn(q, AXES[0])[:, 2]) >= STEEP).sum()) < len(q) * .7 else AXES[::-1]
    v = turn(q, main)
    steep = np.abs(v[:, 2]) >= STEEP
    angle = lambda p: [atan2(y, x) for x, y, _ in p.tolist()]
    a, b, out = angle(v), angle(turn(q, other)), []
    step = 4.71238898038469 / window
    h = off = 0.
    k = 0
    if steep[0]:                    # starts steep: count back from the first frame that is not
        k = int(np.argmin(steep))
        h = a[k]
        d = _wrap(h - b[k - 1])
        out = [_wrap(v + d) for v in b[:k]]
        if main is AXES[1]:         # the SDK then goes over the same frames again, now upright
            b[:k], out, k = [atan2(2. * (sin(v * .5) * cos(v * .5)), 1. - 2. * sin(v * .5) ** 2) for v in out], [], 0
    was = False
    for i in range(k, len(q)):
        now, t = bool(steep[i]), b[i] if steep[i] else a[i]
        if now != was:
            off, was = _wrap(h - t), now
        elif not now:
            off = off - step if off > step else off + step if off < -step else 0.
        h = _wrap(t + off)
        out.append(h)
    return out


def _box(q, window):
    """`QuaternionBoxFilter`: the average orientation over the window, which shrinks at the ends to stay centred"""
    n = len(q)
    half = min(n // 2 - 1, window // 2)
    full = 2 * half + 1
    if full + 1 >= n or full <= 3:
        return q
    p = [np.outer(v, v) for v in q]
    m, out = np.zeros((4, 4)), np.empty((n, 4))
    for i in range(n):
        m = p[i] + m
        if i >= full:
            m = m - p[i - full]
        if i >= full - 1:
            out[i - half] = gyro.principal(m.tolist())
        elif i % 2 == 0:
            out[i // 2] = gyro.principal(m.tolist())
    for i in range(2 * half, 0, -1):
        m = m - p[n - i - 1]
        if i % 2:
            out[n - i // 2 - 1] = gyro.principal(m.tolist())
    return out


def _slerp(a, t, b):
    d = (a[:, 2] * b[:, 2] + b[:, 0] * a[:, 0]) + (a[:, 3] * b[:, 3] + b[:, 1] * a[:, 1])
    near = np.abs(d) >= .9999999999999998
    th = _acos(np.where(near, 0., np.abs(d))).astype(float)
    s = np.where(near, 1., np.sin(th))
    u, v = np.where(near, 1. - t, np.sin((1. - t) * th) / s), np.where(near, t, np.sin(t * th) / s)
    return b * np.where(d < 0, -v, v)[:, None] + a * u[:, None]


def _smooth(q):
    """`QuaternionIteratorWindowFilterNoBoundry`: every inner frame moves between its neighbours, over and over"""
    if len(q) > 2:
        for _ in range(ROUNDS):
            q = np.concatenate([q[:1], _slerp(_slerp(q[:-2], 1 / 3, q[1:-1]), .5, _slerp(q[1:-1], 2 / 3, q[2:])), q[-1:]])
    return q


class Lock:
    """The direction of every frame. It comes from the whole clip, so it does not depend on the frames exported."""

    def __init__(self, lens, track, times):
        """times: gyro time in seconds of the clip's frames, left lens"""
        times = times[(times >= track.times[0]) & (times <= track.times[-1])]      # frames without gyro data do not count
        self.times, self.axes = times, axes(lens)
        if not len(times):
            return
        step = (times[-1] - times[0]) / (len(times) - 1) if len(times) > 1 else .033
        window = max(35, int(3. / (step if step >= 0 else .033)))
        q = mul(track.at(times) * [-1, -1, -1, 1], self.axes)
        h = _headings(q, window)
        q = np.array([[0., 0., sin(v * .5), cos(v * .5)] for v in h])
        self.quats = mul(_smooth(_box(q, window)), conj(self.axes))

    def at(self, t):
        """`GyroFilter::GetOrient`"""
        if not len(self.times):
            return np.array([0., 0., 1., 0.])                        # the SDK's error leaves the identity, turned as below
        i = int(np.searchsorted(self.times, t, "right")) - 1
        if t <= self.times[0]:
            q = self.quats[0]
        elif t >= self.times[-1]:
            q = self.quats[-1]
        else:
            a, b = float(self.times[i]), float(self.times[i + 1])
            q = np.array(gyro._slerp(self.quats[i].tolist(), (float(t) - a) / (b - a), self.quats[i + 1].tolist()))
        x, y, z, w = mul(q, self.axes)
        return np.array([y, -x, w, -z])
