"""Orientation of the camera from the gyro record: `GyroProcessImpl::inputGyroDataBatchWithBoxGravityFilter`.

Quaternions are (x, y, z, w). Sums are written in the order the SDK's vector code adds them, so the doubles come out equal."""
import struct
from math import acos, cos, floor, pi, sin, sqrt

import cv2
import numpy as np

from . import meta, native

F = np.float32
WINDOW = 10.                      # seconds of the gravity average
STILL_LENGTH, STILL_HALF, STILL_VAR, STILL_MEAN = 501, 50, 5e-6, .03
JITTER = 25.
CUTOFF = .02                      # Hz


def samples(path):
    """(n, 7) float64: acceleration in g, angular velocity in rad/s, seconds; as the camera's chip gives them"""
    r = np.frombuffer(meta.record(path, meta.GYRO), np.dtype([("t", "<u8"), ("v", "<u2", 6)]))
    v = r["v"].astype(np.float64) - 32768.
    out = np.empty((len(r), 7))
    out[:, :3] = v[:, :3] / 1024.
    out[:, 3:6] = v[:, 3:] / 32768. * (2000. * (pi / 180.))
    out[:, 6] = r["t"] * 1e-6
    return out


def usable(path):
    """Whether there is anything to stabilise with: at least three samples, and time passing between them"""
    if meta.GYRO not in meta.records(path):
        return False
    s = samples(path)
    return len(s) > 2 and s[-1, 6] > s[0, 6]


def cycling(path):
    """`CalcBikeFrequency`: the SDK takes it for a bicycle ride when the acceleration along any axis is strongest between 10 and 250 Hz"""
    a = samples(path)[:, :3]
    if len(a) > 200000:
        a = a[len(a) // 2 - 100000:len(a) // 2 + 100000]
    n = cv2.getOptimalDFTSize(len(a))
    power = np.abs(np.fft.fft(a, n, 0)[1:n // 2]) ** 2
    return bool(len(power)) and any(10 < (k + 1) * 1000 / n < 250 for k in power.argmax(0))


def _jitter(s):
    """The middle one of every three samples, or the mean of its neighbours when it is a spike"""
    a, m, b = s[:-2], s[1:-1].copy(), s[2:]
    p = (m[:, 3:6] - b[:, 3:6]) * (m[:, 3:6] - a[:, 3:6])
    k = p[:, 0] + p[:, 1] + p[:, 2] > JITTER + JITTER
    m[k, :6] = (b[k, :6] + a[k, :6]) * .5
    return m


def _align(s):
    """`AlignAxes` for the X4 family (type 145)"""
    a0, a1, a2, g0, g1, g2, t = s.T
    return np.stack([a1, -a2, a0, -g1, g2, -g0, t], 1)


class _Still:
    """`InertialStatistic`: the mean angular velocity while the camera last lay still, which is the gyro's bias"""

    def __init__(self):
        self.a, self.b, self.mean = [], [], (0., 0., 0.)
        self.ia = self.ib = 0

    def add(self, x, y, z):
        a, b = self.a, self.b
        if a:
            p = a[-1]
            x, y, z = p[0] + x, p[1] + y, p[2] + z
        a.append((x, y, z))
        n = len(a) - self.ia
        if n > 2 * STILL_HALF:
            m, f, d = a[-1 - STILL_HALF], a[-1 - 2 * STILL_HALF], float(STILL_HALF + 1)
            u = ((f[0] + x) - (m[0] + m[0])) / d, ((f[1] + y) - (m[1] + m[1])) / d, ((z + f[2]) - (m[2] + m[2])) / d
            v = u[0] * u[0], u[1] * u[1], u[2] * u[2]
            if b:
                p = b[-1]
                v = v[0] + p[0], v[1] + p[1], v[2] + p[2]
            b.append(v)
        var = mean = None
        k = len(b) - self.ib
        if k > STILL_LENGTH - 2 * STILL_HALF:
            p, v, d = b[self.ib], b[-1], float(k - 1)
            var = (v[0] - p[0]) / d, (v[1] - p[1]) / d, (v[2] - p[2]) / d
            self.ib += 1
        if n > STILL_LENGTH:
            p, d = a[self.ia], float(n - 1)
            mean = (x - p[0]) / d, (y - p[1]) / d, (z - p[2]) / d
            self.ia += 1
        if mean and var and all(abs(q) < STILL_MEAN for q in mean) and all(abs(q) < STILL_VAR for q in var):
            self.mean = mean


def unit(q):
    x, y, z, w = q
    n = (z * z + x * x) + (w * w + y * y)
    if n > 0:
        n = sqrt(n)
        return x / n, y / n, z / n, w / n
    return q


def _integrate(raw):
    """(times, quaternions, running sum of the acceleration turned into the first frame)"""
    f, before = _align(_jitter(raw)), _align(raw[:2000])
    if fast := native.library("gyro"):
        ts, qs, acc = np.empty(len(f)), np.empty((len(f), 4)), np.empty((len(f), 3))
        if native.give(fast.integrate, np.ascontiguousarray(f), len(f), np.ascontiguousarray(before), len(before), ts, qs, acc):
            return ts, qs, acc
    f, still = f.tolist(), _Still()
    for s in before.tolist():
        still.add(*s[3:6])
    a0, a1, a2, px, py, pz, pt = f[0]
    q = (0., 0., 0., 1.)
    ts, qs, acc = [pt], [q], [(a0, a1, a2)]
    sx, sy, sz = a0, a1, a2
    for a0, a1, a2, gx, gy, gz, t in f[1:]:
        still.add(gx, gy, gz)
        bx, by, bz = still.mean
        gx, gy, gz = gx - bx, gy - by, gz - bz
        dt = t - pt
        x, y, z = -(gx + px) * .5 * dt, -(gy + py) * .5 * dt, -(gz + pz) * .5 * dt
        n = sqrt(x * x + y * y + z * z)
        if n > 1e-5:
            s = sin(.5 * n)
            d = unit((x * s / n, y * s / n, s * z / n, cos(.5 * n)))
        else:
            d = unit((x * .5, y * .5, z * .5, 1.))
        # d * q
        qx, qy, qz, qw = q
        dx, dy, dz, dw = d
        q = unit(((qz * dy + qx * dw) - (qy * dz - qw * dx), (qw * dy + qy * dw) + (qx * dz - qz * dx),
                  (dw * qz - dy * qx) + (qy * dx + qw * dz), (dw * qw - dy * qy) - (qx * dx + qz * dz)))
        ts.append((pt + t) * .5 + .001)
        qs.append(q)
        px, py, pz, pt = gx, gy, gz, t
        ux, uy, uz, w = -q[0], -q[1], -q[2], q[3]
        tx, ty, tz = uy * a2 - a1 * uz, uz * a0 - a2 * ux, a1 * ux - a0 * uy
        tx, ty, tz = tx + tx, ty + ty, tz + tz
        sx = ((tx * w + a0) + (tz * uy - ty * uz)) + sx
        sy = ((ty * w + a1) + (uz * tx - tz * ux)) + sy
        sz = ((w * tz + a2) + (ty * ux - tx * uy)) + sz
        acc.append((sx, sy, sz))
    return ts, qs, acc


def _butter(fcf):
    """Second order Butterworth low pass, (b, a): `getButterCoeff`; `fcf` is the cutoff over half the sample rate"""
    w = pi * fcf
    st, ct = sin(w), cos(w)
    r = []
    for k in range(2):
        g = pi * float(2 * k + 1) / 4.
        s = 1. + st * sin(g)
        r += [-ct / s, -st * cos(g) / s]
    a = [0.] * 4
    for i in range(2):
        for j in range(i, 0, -1):
            a[2 * j] += r[2 * i] * a[2 * j - 2] - r[2 * i + 1] * a[2 * j - 1]
            a[2 * j + 1] += r[2 * i] * a[2 * j - 1] + r[2 * i + 1] * a[2 * j - 2]
        a[0] += r[2 * i]
        a[1] += r[2 * i + 1]
    f = sin(w / 2.)
    g = f ** 2 / (1. + st * sin(pi / 4.))
    return (g, g * 2., g), (1., a[0], a[2])


def _filter(b, a, x, z0, z1):
    """`iirf::filter` on one channel, second order"""
    if fast := native.library("gyro"):
        x = np.ascontiguousarray(x, np.float64)
        native.give(fast.filter, np.array([*b, *a[1:], z0, z1]), x, len(x), y := np.empty(len(x)))
        return y
    (b0, b1, b2), (_, a1, a2) = b, a
    y, p = [b0 * x[0] + z0], x[0]
    q = y[0]
    pp = qq = None
    for v in x[1:]:
        if pp is not None:
            z1 = b2 * pp - a2 * qq
        z0 = b1 * p - a1 * q + z1
        pp, qq = p, q
        p, q = v, b0 * v + z0
        y.append(q)
    return y


def _filtfilt(b, a, x):
    """`iirf::filtFilt`: forwards and backwards over one channel, the ends mirrored through their points by 6 samples"""
    n = 6
    if len(x) <= n:
        return x
    x = [-(v - (x[0] + x[0])) for v in x[n:0:-1]] + x + [-(v - (x[-1] + x[-1])) for v in x[-2:-n - 2:-1]]
    # the state of a constant input: [[1 + a1, -1], [a2, 1]] inverted by LU with the larger pivot first, the diagonal applied as reciprocals
    p, q = 1. + a[1], a[2]
    r0, r1 = b[1] - b[0] * a[1], b[2] - b[0] * a[2]
    if abs(p) >= abs(q):
        l = q / p
        u = 1. - l * -1.
        u, p = 1. / u, 1. / p
        c1, d1 = -l * u, u
        c0, d0 = (1. - -1. * c1) * p, (0. - -1. * d1) * p
    else:
        l = p / q
        u = -1. - l * 1.
        u, q = 1. / u, 1. / q
        c1, d1 = u, -l * u
        c0, d0 = (0. - c1) * q, (1. - d1) * q
    z0, z1 = c0 * r0 + d0 * r1, c1 * r0 + d1 * r1
    for _ in range(2):
        x = _filter(b, a, x, z0 * x[0], z1 * x[0])[::-1]
    return x[n:-n]


def _times(a, b):
    """The product of two quaternions"""
    (ax, ay, az, aw), (bx, by, bz, bw) = a, b
    return ((az * by + ax * bw) - (ay * bz - aw * bx), (aw * by + ay * bw) + (ax * bz - az * bx),
            (az * bw - ax * by) + (ay * bx + aw * bz), (aw * bw - ay * by) - (ax * bx + az * bz))


def _reflect(x, y, z=None):
    """Eigen's Householder vector for a column: (1, y, z), tau. A single number is multiplied by the reciprocal instead of divided"""
    t = y * y if z is None else y * y + z * z
    if t <= 2.2250738585072014e-308:
        return 0., 0., 0.
    b = sqrt(x * x + t)
    b = -b if x >= 0 else b
    return (y * (1. / (x - b)), 0., (b - x) / b) if z is None else (y / (x - b), z / (x - b), (b - x) / b)


def _aside(x, y, z):
    """A direction at right angles to both -z and (x, y, z), which is as good as +z: the last column of V in Eigen's SVD of the two"""
    a, b = (0., 0., -1.), (x, y, z)
    if sqrt((x * x + y * y) + z * z) > 1.:
        a, b = b, a
    u, v, t = _reflect(*a)
    k = t * ((u * b[1] + v * b[2]) + b[0])
    p, _, q = _reflect(b[1] - u * k, b[2] - v * k)
    y, z = -(q * p), 1. - q * p * p
    k = t * (u * y + v * z)
    return -k, y - u * k, z - v * k


def _from_down(x, y, z):
    """`Quaterniond::FromTwoVectors`: the smallest turn from -z to a direction"""
    d = 0. * x + 0. * y + z * -1.
    if d < -.999999999999:
        w = (max(d, -1.) + 1.) * .5
        s = sqrt(1. - w)
        ax, ay, az = _aside(x, y, z)
        return ax * s, ay * s, az * s, sqrt(w)
    s = sqrt(d + 1. + (d + 1.))
    i = 1. / s
    return i * (0. * z - y * -1.), i * (-1. * x - z * 0.), i * (0. * y - 0. * x), s * .5


def _one_turn(gravity):
    """Where the summed acceleration has been next to nothing, one turn for the whole clip: its mean gravity goes to -z,
    and what lies ahead comes from the gravity at the start"""
    g = gravity.astype(np.float64)
    x, y, z = g[0].tolist()
    k = (z * z + y * y) + x * x
    if k > 0:
        k = sqrt(k)
        x, y, z = x / k, y / k, z / k
    qx, qy, qz, w = _from_down(x, y, z)
    tx, ty, tz = 0. * qy - 0. * qz, qz - 0. * qx, 0. * qx - qy
    tx, ty, tz = tx + tx, ty + ty, tz + tz
    fx, fy, fz = (qy * tz - ty * qz) + (w * tx + 1.), (qz * tx - qx * tz) + (w * ty + 0.), (qx * ty - qy * tx) + (tz * w + 0.)
    x, y, z = (-(float(v) / float(len(g))) for v in np.add.accumulate(g)[-1])
    k = z * z + (x * x + y * y)
    if k > 0:
        k = sqrt(k)
        x, y, z = x / k, y / k, z / k
    cross = lambda a, b: (a[1] * b[2] - b[1] * a[2], b[0] * a[2] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    s = cross((x, y, z), (fx, fy, fz))
    if sqrt((s[0] * s[0] + s[1] * s[1]) + s[2] * s[2]) < 1e-8:
        s = cross((x, y, z), (fx + 0., fy + 0., fz + 1e-5))
    k = s[2] * s[2] + (s[0] * s[0] + s[1] * s[1])
    if k > 0:
        k = sqrt(k)
        s = s[0] / k, s[1] / k, s[2] / k
    t = s[1] * z - s[2] * y, s[2] * x - s[0] * z, y * s[0] - x * s[1]
    m = [[t[i], s[i], (x, y, z)[i]] for i in range(3)]
    k = s[1] + z + t[0]
    if k > 0:
        k = sqrt(k + 1.)
        h = .5 / k
        return (m[2][1] - m[1][2]) * h, (m[0][2] - m[2][0]) * h, (m[1][0] - m[0][1]) * h, k * .5
    i = 1 if m[1][1] > m[0][0] else 0
    i = 2 if m[2][2] > m[i][i] else i
    j, l = (i + 1) % 3, (i + 2) % 3
    k = sqrt(m[i][i] - m[j][j] - m[l][l] + 1.)
    h, q = .5 / k, [0.] * 4
    q[i], q[j], q[l], q[3] = k * .5, (m[j][i] + m[i][j]) * h, (m[l][i] + m[i][l]) * h, (m[l][j] - m[j][l]) * h
    return tuple(q)


def _gravity(acc, dt):
    """Direction of gravity for every sample, float32: the mean over the window, then the low pass"""
    n, h = len(acc), floor(WINDOW * .5 / dt)
    c = np.array(acc)
    v = (c[2 * h:] - c[:n - 2 * h]).astype(F) / F(2 * h + 1)
    k = np.sqrt((v[:, 2] * v[:, 2] + v[:, 1] * v[:, 1]) + v[:, 0] * v[:, 0])
    v[k > 0] /= k[k > 0, None]
    out = np.empty((n, 3), F)
    out[h:n - h] = v
    out[:h], out[n - h:] = v[0], v[-1]
    b, a = _butter((CUTOFF + CUTOFF) / (1. / dt))
    return np.stack([_filtfilt(b, a, u) for u in out.astype(np.float64).T.tolist()], 1).astype(F)


def orientation(raw):
    """(times, quaternions) of the camera against gravity: `raw` as from `samples`"""
    ts, qs, acc = _integrate(raw)
    n = len(acc)
    dt = (raw[-1, 6] - raw[0, 6]) / float(len(raw) - 1)
    if WINDOW / dt + 3. > n:
        x, y, z = (v / float(n) for v in acc[-1])
        k = x * x + y * y + z * z
        if k > 0:
            k = sqrt(k)
            x, y, z = x / k, y / k, z / k
        rx, ry, rz, rw = _from_down(x, y, z)
        out = []
        for qx, qy, qz, qw in np.array(qs).tolist():
            out.append(unit(((rz * qy + qw * rx) - (qz * ry - rw * qx), (rw * qy + qw * ry) + (qz * rx - rz * qx),
                             (qw * rz - qy * rx) + (qx * ry + qz * rw), (qw * rw - qy * ry) - (qx * rx + qz * rz))))
        return np.array(ts), np.array(out)
    gravity = _gravity(acc, dt)
    x, y, z = np.array(acc).T
    if (np.sqrt((x * x + y * y) + z * z) < .01).any():
        turn = _one_turn(gravity)
        return np.array(ts), np.array([unit(_times(turn, q)) for q in np.array(qs).tolist()])
    if isinstance(qs, np.ndarray):
        native.give(native.library("gyro").upright, qs, gravity.astype(np.float64), n, out := np.empty((n, 4)))
        return ts, out
    rx, ry, rz, rw = 0., 0., 0., 1.
    out = []
    for (qx, qy, qz, qw), (gx, gy, gz) in zip(qs, gravity.astype(np.float64).tolist()):
        # turn gravity by the correction so far, and add the smallest turn that brings it back to -z
        tx, ty, tz = -gz * ry - -gy * rz, -gx * rz - -gz * rx, -gy * rx - -gx * ry
        tx, ty, tz = tx + tx, ty + ty, tz + tz
        x = (tz * ry - ty * rz) + (rw * tx - gx)
        y = (tx * rz - tz * rx) + (rw * ty - gy)
        z = (ty * rx - tx * ry) + (tz * rw - gz)
        k = z * z + (x * x + y * y)
        if k > 0:
            k = sqrt(k)
            x, y, z = x / k, y / k, z / k
        w = sqrt((z + 1.) * .5)
        dx, dy, dw = (1., 0., 0.) if w <= 1e-6 else (.5 * y / w, -.5 * x / w, w)
        rx, ry, rz, rw = unit(((dy * rz + dw * rx) - (ry * 0. - dx * rw), (dy * rw + dw * ry) + (rx * 0. - dx * rz),
                               (dw * rz - dy * rx) + (dx * ry + rw * 0.), (dw * rw - dy * ry) - (dx * rx + rz * 0.)))
        cx, cy, cz, cw = -rx, -ry, -rz, rw
        out.append(((cz * qy + cx * qw) - (cy * qz - cw * qx), (cw * qy + cy * qw) + (cx * qz - cz * qx),
                    (qw * cz - qy * cx) + (cy * qx + cw * qz), (qw * cw - qy * cy) - (cx * qx + cz * qz)))
    return np.array(ts), np.array(out)


def _slerp(a, t, b):
    d = (a[2] * b[2] + b[0] * a[0]) + (a[3] * b[3] + b[1] * a[1])
    if abs(d) < .9999999999999998:
        th = acos(abs(d))
        s = sin(th)
        u, v = sin((1. - t) * th) / s, sin(t * th) / s
    else:
        u, v = 1. - t, t
    if d < 0:
        v = -v
    return tuple(p * u + q * v for p, q in zip(a, b))


class Track:
    """The filtered orientation over time; `at` is `getMultipleQuaternions`"""

    def __init__(self, times, quats):
        self.times, self.quats = times, quats

    def at(self, times):
        n, out, before = len(self.times), [], None
        for t, i in zip(times, (np.searchsorted(self.times, times, "right") - 1).tolist()):
            before = i if before is None else before
            if i >= n - 1 or before >= n - 2:       # nothing is interpolated any more once a time lay in the last interval
                out.append(self.quats[-1])
            elif i < 0:
                out.append(unit(self.quats[0].tolist()))
            else:
                a, b = float(self.times[i]), float(self.times[i + 1])
                k = b - a
                k = min(1., max(0., (float(t) - a) / (k if k > 0 else k + 2.2250738585072014e-308)))
                out.append(unit(_slerp(self.quats[i].tolist(), k, self.quats[i + 1].tolist())))
            before = max(before, i)
        return np.array(out)


def _jacobi2(a, b, c, d):
    """Eigen's `real_2x2_jacobi_svd` of [[a, b], [c, d]]: (left c, s, right c, s)"""
    t, e = a + d, c - b
    if abs(e) < 2.2250738585072014e-308:
        c1, s1 = 1., 0.
    else:
        u = t / e
        k = sqrt(1. + u * u)
        c1, s1 = u / k, 1. / k
    a, b, d = c1 * a + s1 * c, c1 * b + s1 * d, -s1 * b + c1 * d
    n = 2. * abs(b)
    if n < 2.2250738585072014e-308:
        c2, s2 = 1., 0.
    else:
        tau = (a - d) / n
        w = sqrt(tau * tau + 1.)
        t = 1. / (tau + w) if tau > 0 else 1. / (tau - w)
        c2 = 1. / sqrt(t * t + 1.)
        s2 = -(1. if t > 0 else -1.) * (b / abs(b)) * abs(t) * c2
    return c1 * c2 + s1 * s2, s1 * c2 - c1 * s2, c2, s2


def average(quats):
    """`averageQuaternions`"""
    m = [[0.] * 4 for _ in range(4)]
    for q in quats:
        for i in range(4):
            for j in range(4):
                m[i][j] += q[i] * q[j]
    return principal(m)


def principal(m):
    """The first left singular vector of a sum of q q^T, by Eigen's JacobiSVD"""
    k = max(abs(v) for r in m for v in r) or 1.
    m = [[v / k for v in r] for r in m]
    U = [[float(i == j) for j in range(4)] for i in range(4)]
    big = max(abs(m[i][i]) for i in range(4))
    done = False
    while not done:
        done = True
        for p in range(1, 4):
            for q in range(p):
                least = max(4.440892098500626e-16 * big, 2.2250738585072014e-308)
                if abs(m[p][q]) > least or abs(m[q][p]) > least:
                    done = False
                    lc, ls, rc, rs = _jacobi2(m[p][p], m[p][q], m[q][p], m[q][q])
                    for j in range(4):
                        x, y = m[p][j], m[q][j]
                        m[p][j], m[q][j] = lc * x + ls * y, -ls * x + lc * y
                    for r in U:
                        r[p], r[q] = lc * r[p] + ls * r[q], -ls * r[p] + lc * r[q]
                    for r in m:
                        r[p], r[q] = rc * r[p] - rs * r[q], rs * r[p] + rc * r[q]
                    big = max(big, abs(m[p][p]), abs(m[q][q]))
    i = max(range(4), key=lambda i: abs(m[i][i]))
    s = -1. if m[i][i] < 0 else 1.
    return tuple(s * r[i] for r in U)


_EXPOSURE = np.dtype([("t", "<u8"), ("s", "<f8")])


def _source_times(path, have):
    """Where every frame of a clip trimmed by the camera's app was in the original recording, in ms, or None"""
    if meta.EDIT not in have:
        return None
    b = meta.record(path, meta.EDIT)
    head, _, size, count = struct.unpack_from("<4I", b)
    if size != count * 16 or head + 24 + size > len(b):
        raise ValueError("the trim record is damaged")
    return np.frombuffer(b, "<f8", count * 2, head + 24).reshape(-1, 2)[:, 1]


def frame_times(path, m):
    """Gyro time in seconds of the middle of every frame's exposure, one row per lens (left, right).
    GyroTimeConverter::StaticAddDeltaTime over the exposure records; frame 0 is the record nearest first_frame_timestamp,
    and in a trimmed clip every frame is the record nearest its own source time."""
    have, out, frames = meta.records(path), [], None
    for kind in (meta.EXPOSURE, meta.EXPOSURE2):
        if kind not in have:
            break
        b = meta.record(path, kind)
        e = np.frombuffer(b[:len(b) // 16 * 16], _EXPOSURE)
        us = e["t"].astype(float)
        if frames is None:
            source = _source_times(path, have)
            if source is None:
                frames = np.arange(np.argmin(np.abs(us - m["first_frame_timestamp"])), len(us))
            else:
                want = m["first_frame_timestamp"] + source * 1000.
                i = np.clip(np.searchsorted(us, want), 1, len(us) - 1)
                frames = np.where(np.abs(us[i - 1] - want) <= np.abs(us[i] - want), i - 1, i)
        ms = us / 1000.
        at = np.minimum(np.searchsorted(us, ms * 1000.), len(e) - 1)      # rounding can move this on to the next record; the SDK's does
        out.append(((ms - e["s"][at] * 500. + float(np.float32(m["gyro_timestamp"]))) * .001)[frames[frames < len(e)]])
    if not out:
        raise NotImplementedError("a clip without exposure records")
    n = min(map(len, out))
    return np.stack([out[0][:n], out[-1][:n]])
