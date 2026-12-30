"""Optical flow stitch, `ins::stitcher::SeamlessBlenderImpl`: the seam strip of both lenses, the flow between them
and the correction it makes to the lens maps. Everything is float32 in the SDK's order of operations."""
from concurrent.futures import ThreadPoolExecutor

import cv2
import numba
import numpy as np

from . import alpha, fdsflow, mask, native
from .alpha import F, _turn, acosf, atan2f, c_atanf, c_fmodf, cosf, fmodf, sinf

ROWS, COLS = 1080, 60                    # the strip: along the seam (400 degrees, so both ends overlap) and across it
LON = F(-200), F(200)
STEP = F(400) / F(ROWS - 1)
SCALE = F(1) * (F(360) / STEP / F(6.2831855))      # columns per unit of tan(angle from the seam)
_pool = ThreadPoolExecutor(2)            # one for each lens
_RAD = F(0.017453292)

# usable half field of view at each angle around the lens edge, `calcPhiRadiusTableV6`
_OLD = ((0, 92.5), (11, 92.5), (47, 100)), ((0, 92.5), (10, 92.5), (18, 94.5), (24, 96), (28, 97.5), (42, 100))
_NEW = ((0, 93.5), (10, 93.5), (13, 94), (18, 94.5), (40, 100)), ((0, 93.5), (13, 93.5), (36, 100))
EDGE = {"X4": _OLD, "X5": _OLD, "X4 Air": _NEW, "X6": _NEW}
# The same by lens type, behind a dive case (see accessory.py)
_CASE = ((0, 92.5), (30, 92.5), (35, 94), (40, 95)), ((0, 93), (13, 93), (36, 95))
BEHIND = {117: (((0, 91), (10, 91), (32, 93.5), (50, 96)),) * 2, 119: (((0, 91), (10, 91), (32, 92.5), (55, 93.5)),) * 2, 147: _CASE, 148: _CASE,
          198: (((0, 92.3), (10, 92.5), (20, 93.2), (30, 94.2), (40, 95.5)), ((0, 92.5), (10, 92.8), (20, 94), (30, 95), (40, 96)))}

# Behind glass only the middle of the strip counts, this many degrees of it (calcLineImageMask); the bare lenses use all
_WIDE = {**dict.fromkeys((106, 108, 147, 148), 10), 107: 15, **dict.fromkeys((117, 119, 198), 12), **dict.fromkeys((115, 140, 141, 156, 196, 197), 13),
         **dict.fromkeys((86, 87, 118, 120, 149, 150, 199), 8)}
WHOLE = 106, 107, 108, 115, 140, 141, 156, 196      # here the edge of the valid part is not eroded, and parts of the seam are searched more often (fdsflow.BANDS)


def margin(kind, wide=_WIDE):
    """Columns left out at either side of the strip"""
    return (COLS - int(F(ROWS) * (F(wide[kind]) / F(400)))) // 2 if kind in wide else 0
SHELL = (0, 91.5), (14, 92), (19, 92.5), (24, 93.5), (30, 94.5), (60, 100)      # the right lens of X4 and X5 in a cooling shell


# --- sampling

def corners(m, x, y):
    """Bilinear weights and corner values, clamped at the edges (0x59f38b0)"""
    h, w = m.shape[:2]
    one = F(1)
    x, y = np.minimum(x, F(w - 1)), np.minimum(y, F(h - 1))
    px, py = x > 0, y > 0
    ix, iy = np.where(px, x, 0).astype(int), np.where(py, y, 0).astype(int)
    a = np.where(px, (one - x) + ix.astype(F), one).astype(F)
    b = np.where(py, (one - y) + iy.astype(F), one).astype(F)
    fx = np.where(px, one - a, F(0))
    w00, w01 = np.where(py, a * b, a), np.where(py, b - a * b, fx)
    w10, w11 = a - w00, (fx - b) + w00
    jx, jy = np.minimum(np.where(px, ix + 1, 1), w - 1), np.minimum(np.where(py, iy + 1, 1), h - 1)
    return (w00, w01, w10, w11), (m[iy, ix], m[iy, jx], m[jy, ix], m[jy, jx])


def sample(m, x, y, valid=False):
    """valid: zero unless all four corners are inside the lens"""
    w, c = corners(m, x, y)
    r = ((c[0] * w[0][..., None] + c[1] * w[1][..., None]) + w[2][..., None] * c[2]) + w[3][..., None] * c[3]
    if valid:
        r = np.where(np.all([k[..., 0] >= F(1e-8) for k in c], 0)[..., None], r, F(0))
    return r.astype(F)


@numba.njit(cache=True, nogil=True)
def _around(v, n):
    """Position on an axis of n that goes round: index, next index and the first one's weight"""
    if v < 0 or v >= n:
        v = c_fmodf(v, np.float32(n)) + np.float32(n if v < 0 else 0)
    i = int(v)
    return i, (i + 1) % n, (np.float32(1) - v) + np.float32(i)


@numba.njit(cache=True, nogil=True)
def _sample_around(m, at):
    """Transform::slerpFloat: bilinear, wrapping at both edges"""
    h, w, n = m.shape
    out = np.empty((*at.shape[:2], n), np.float32)
    for r in range(at.shape[0]):
        for c in range(at.shape[1]):
            (i, i1, a), (j, j1, b) = _around(at[r, c, 0], w), _around(at[r, c, 1], h)
            w00 = a * b
            w01, w10, w11 = b - w00, a - w00, ((np.float32(1) - a) - b) + w00
            for k in range(n):
                out[r, c, k] = ((m[j, i, k] * w00 + m[j, i1, k] * w01) + m[j1, i, k] * w10) + m[j1, i1, k] * w11
    return out


# --- geometry, the same for every frame

def _yaw(deg):
    return _turn(np.eye(3, dtype=F), "yaw", F(deg))


def _apply(r, x, y, z):
    return [((r[i, 0] * x + r[i, 1] * y) + r[i, 2] * z).astype(F) for i in range(3)]


def strip_to_sphere(right, size=(200, 100), cols=COLS):
    """Where on the equirect grid each strip pixel is (2584, 2680)"""
    w, h = size
    pi2 = F(6.2831855)
    ang = ((np.arange(ROWS).astype(F) * STEP + LON[0]).astype(float) * np.pi / 180).astype(F)
    x = ((F(cols - 1) * F(.5)) - np.arange(cols).astype(F)) / SCALE
    s, c = sinf(ang), cosf(ang)
    x, s = np.meshgrid(-x if right else x, s if right else -s)
    x, y, z = _apply(_yaw(-180. if right else -0.), x, s, np.repeat(c[:, None], cols, 1))
    n = np.sqrt((x * x + y * y) + z * z)
    lon, lat = atan2f(y / n, x / n), acosf(z / n)
    u = fmodf((pi2 + pi2) + (pi2 - lon), pi2) * F(w) / pi2
    v = ((F(h - 1) * lat).astype(float) / np.pi).astype(F)
    return np.stack([u, v], -1)


def seam_weight(size, blend):
    """getLeftSphereAlpha: 1 on the left lens's side, a linear ramp `blend` degrees wide across the seam"""
    x, y, z = alpha.sphere(*size)
    half = F(blend) * F(.5)
    r = _yaw(180)[0]
    lon = np.fmod((atan2f(y, x) * F(180)).astype(float) / np.pi + 360. + 180., 360.).astype(F)
    d = (x * r[0] + y * r[1]) + z * r[2]
    ang = ((acosf(-d) * F(180)).astype(float) / np.pi).astype(F)
    ramp = np.where(F(90) - half < ang, F(1) - (ang - (F(90) - half)) / (half + half), F(1))
    return np.where((ang >= 0) & (half + F(90) >= ang) & (lon >= 0) & (lon <= 360), ramp, F(0)).astype(F)


def sphere_to_strip(weight, size=(200, 100), cols=COLS):
    """Strip coordinates of the grid points inside the seam (2104), -1 elsewhere"""
    k = (weight > 0) & (weight < 1)
    x, y, z = _apply(_yaw(0), *(v[k] for v in alpha.sphere(*size)))
    n = np.sqrt((x * x + y * y) + z * z)
    x, y, z = x / n, y / n, z / n
    h = x * (F(1) / np.sqrt(y * y + z * z))
    ang = np.fmod((atan2f(-y, z) / _RAD + F(360)).astype(float), 360.).astype(F)
    ang = np.where(ang >= LON[1] - F(20), ang - F(360), ang)
    out = np.full((size[1], size[0], 2), F(-1))
    out[k] = np.stack([F(cols - 1) * F(.5) - SCALE * h, (ang - LON[0]) / STEP], -1)
    return out


def _within(table, limit):
    """The table up to where it reaches `limit`, half of what the lens sees"""
    n = next((k for k, (_, deg) in enumerate(table) if deg > limit), len(table))
    if n in (0, len(table)):
        return table[:n]
    (a, u), (b, v) = np.array(table[n - 1:n + 1], F)
    return (*table[:n], *([((F(limit) - u) * ((b - a) / (v - u)) + a, limit)] if u != limit else []))


def edge_tables(lenses, camera, maps, shell=False):
    """calcPhiRadiusTableV6: per lens (angles, radii in units of the lens width, slopes)"""
    out, (left, right) = [], BEHIND.get(lenses[0].type, EDGE[camera])
    for i, (l, table) in enumerate(zip(lenses, (left, SHELL if shell and camera in mask.SHELL and lenses[0].type not in BEHIND else right))):
        table = _within(table, l.fov / 2)
        a = np.array([t[0] for t in table], F)
        r = np.array([np.sqrt(mask._square_radius(l, i == 0, maps[i][..., :2], deg, around, 1)) for around, deg in table], F)
        out.append((a, r, (r[1:] - r[:-1]) / (a[1:] - a[:-1])))
    return out


# --- per frame

def lens_strip(m, at, left):
    """The lens map along the strip. From the first jump away from the middle column outwards it is invalid (filterFisheye2LineMap)."""
    out = _sample_around(m, at)
    u, mid = out[..., 0], out.shape[1] // 2
    if left:
        jump = np.abs(u[:, mid + 1:] - u[:, mid:-1]) > F(.005)
        out[:, mid + 1:][np.logical_or.accumulate(jump, 1)] = F(-20)
    else:
        jump = np.abs(u[:, 1:mid + 2] - u[:, :mid + 1]) > F(.005)
        out[:, :mid + 1][np.logical_or.accumulate(jump[:, ::-1], 1)[:, ::-1]] = F(-20)
    return out


@numba.njit(cache=True, error_model="numpy")
def _trim(m, u, v, cx, cy, a, r, slope, y0, y1, left, skip):
    """Clear a row from `skip` columns off the lens's outer edge inwards while it is past the radius for its angle, and fill holes up to the first valid pixel."""
    w = m.shape[1]
    for y in range(y0, y1):
        for i in range(skip, w):
            x = w - 1 - i if left else i
            if v[y, x] <= 0 or u[y, x] > 1 or u[y, x] <= 0 or v[y, x] > 1:
                continue
            dx, dy = u[y, x] - cx, v[y, x] - cy
            lim, ang = np.float32(1), np.float32(np.float64(c_atanf(abs(dx / dy)) * np.float32(180)) / np.pi)
            for k in range(len(a) - 1):
                if ang >= a[k] and a[k + 1] > ang:
                    q = (ang - a[k]) * slope[k] + r[k]
                    lim = q * q
                    break
            if dx * dx + dy * dy > lim:
                m[y, x] = 0
            elif m[y, x]:
                break
            else:
                m[y, x] = 255


def valid(line):
    """Strip pixels inside the lens's picture"""
    u, v = line[..., 0], line[..., 1]
    return np.where((v > 1) | (v <= 0) | (u > 1) | (u <= 0), 0, 255).astype(np.uint8)


def trim(masks, lines, lenses, tables, skip=0):
    """erodeBeltMasksUsingFovTable: apply the usable field of view to the first and last fifth of the strip, in place"""
    ends = (0, int(F(.2) * F(ROWS))), (int(F(ROWS) * F(.8)), ROWS)
    for i, (m, line, l, t) in enumerate(zip(masks, lines, lenses, tables)):
        full = F(l.size[0])
        cx, cy = (F(l.c[0]) if i == 0 else (F(l.c[0]) + full) - full) / full, F(l.c[1]) / full
        for a, b in ends:
            _trim(m, line[..., 0], line[..., 1], cx, cy, *t, a, b, i == 0, skip or margin(l.type))


def strip_masks(lines, lenses, tables, erode=0, skip=0):
    """calcLineImageMask: where each lens has a usable picture on the strip. skip: columns left out at the left lens's edge"""
    m = [valid(l) for l in lines]
    if erode and lenses[0].type not in WHOLE:
        m = [cv2.erode(a, np.ones((erode, erode), np.uint8), borderType=cv2.BORDER_CONSTANT) for a in m]
    cols = m[0].shape[1]
    side = margin(lenses[0].type) if cols == COLS else 0
    m[0][:, :side] = m[0][:, cols - max(side, skip):] = 0
    trim(m, lines, lenses, tables, skip)
    return m


def strip_mask(*args):
    """Where both have one"""
    a, b = strip_masks(*args)
    return a & b


@numba.njit(cache=True, nogil=True)
def _corners(v, n, i, i1, a, b, inside):
    """Clamped positions on an axis of n: index, next index, the two weights as `corners` has them, and whether v is positive"""
    for k in range(len(v)):
        x = min(v[k], F(n - 1))
        inside[k] = x > 0
        x = x if x > 0 else F(0)
        i[k] = np.int32(x)
        i1[k] = min(i[k] + 1, n - 1)
        a[k] = (F(1) - x) + F(i[k])
        b[k] = F(1) - a[k]


@numba.njit(cache=True, nogil=True)
def _room(n):
    return np.empty(n, np.int32), np.empty(n, np.int32), np.empty(n, F), np.empty(n, F), np.empty(n, np.bool_)


@numba.njit(cache=True, nogil=True)
def _read(luma, line, ten_bit, fine):
    """In short loops over a row, which the compiler does several numbers at a time"""
    h, w = luma.shape
    rows, cols = line.shape[:2]
    n = 3 * cols
    out = np.zeros((3 * rows, n) if fine else (rows, cols), np.uint8)
    scale, ninth = F(255) / F(1023), F(1) / F(9)
    across, down, along_x, along_y = _room(n), _room(3 * rows), _room(n), _room(n)
    _corners(np.arange(n).astype(F) * (F(cols) / F(n)), cols, *across)
    _corners(np.arange(3 * rows).astype(F) * (F(rows) / F(3 * rows)), rows, *down)
    (i, i1, a, fx, _), (j, j1, b, _, py), (k, k1, p, fp, _), (m, m1, q, _, qy) = across, down, along_x, along_y
    u, v, near, got = np.empty(n, F), np.empty(n, F), np.empty((4, n), F), np.empty((3, n), np.int32)
    for r in range(3 * rows):
        up, low, y, on = line[j[r]], line[j1[r]], b[r], py[r]
        for x in range(n):
            w00 = a[x] * y if on else a[x]
            w01 = y - a[x] * y if on else fx[x]
            w10, w11 = a[x] - w00, (fx[x] - y) + w00
            u[x] = ((up[i[x], 0] * w00 + up[i1[x], 0] * w01) + w10 * low[i[x], 0]) + w11 * low[i1[x], 0]
            v[x] = ((up[i[x], 1] * w00 + up[i1[x], 1] * w01) + w10 * low[i[x], 1]) + w11 * low[i1[x], 1]
        _corners(u * F(w), w, *along_x)
        _corners(v * F(h), h, *along_y)
        for x in range(n):
            near[0, x], near[1, x], near[2, x], near[3, x] = luma[m[x], k[x]], luma[m[x], k1[x]], luma[m1[x], k[x]], luma[m1[x], k1[x]]
        row = got[r % 3]
        for x in range(n):
            w00 = p[x] * q[x] if qy[x] else p[x]
            w01 = q[x] - p[x] * q[x] if qy[x] else fp[x]
            w10, w11 = p[x] - w00, (fp[x] - q[x]) + w00
            t = np.int32(((near[0, x] * w00 + near[1, x] * w01) + w10 * near[2, x]) + w11 * near[3, x])
            if ten_bit:                      # getImageNormUchar
                t = np.int32(F(t) * scale + F(.5))
            row[x] = min(t, 255) if ten_bit or (u[x] > 0 and v[x] > 0) else 0             # the 8 bit reader blanks what is left of or above the picture
        if fine:
            out[r] = row
        elif r % 3 == 2:
            for c in range(cols):
                out[r // 3, c] = np.uint8(np.rint(F(got[:, 3 * c:3 * c + 3].sum()) * ninth))
    return out


def picture_strip(luma, line, fine=False):
    """The lens's luma along the strip, three times finer both ways, then (unless fine) averaged down. luma: uint8, or uint16 with 10 bits"""
    c, (rows, cols), ten = native.library("seam"), line.shape[:2], luma.dtype == np.uint16
    if c and luma.dtype in (np.uint8, np.uint16):
        out, luma, line = np.empty((3 * rows, 3 * cols) if fine else (rows, cols), np.uint8), np.ascontiguousarray(luma), np.ascontiguousarray(line[..., :2], F)
        if native.give(c.read_strip, luma, *luma.shape[::-1], line, rows, cols, out, bool(ten), fine):
            return out
    return _read(luma, line, ten, fine)


def _half(a):
    return cv2.resize(a, (a.shape[1] // 2, a.shape[0] // 2), interpolation=cv2.INTER_LINEAR)


def grids(m):
    """Rectangles whose brightness is compared, one or two (across the ends) per row of the half size strip"""
    m = _half(m)
    h, w = m.shape
    any_ = (m > 0).any(1)
    first = np.where(any_, (m > 0).argmax(1), w // 2)
    last = np.where(any_, w - 1 - (m > 0)[:, ::-1].argmax(1), w // 2)
    out = []
    for y in range(h):
        a, b, seg = y - 4, y + 4, []
        if a < 0:
            seg.append((a + h, h))
        elif b > h:
            seg.append((0, b - h))
        seg.append((max(a, 0), min(b, h)))
        r = []
        for s, e in seg:
            lo, hi = first[s:e].max(), last[s:e].min()
            if lo > hi:
                lo = hi = w // 2
            x = max(w // 2 - w // 3, lo)
            r.append((x, s, min(w // 2 + w // 3, hi) - x, e - s))
        out.append(r)
    return np.array([r for g in out for r in g], np.int64), np.cumsum([0] + [len(g) for g in out])


@numba.njit(cache=True)
def _middle(hist, n):
    """Mean of the middle half of the values"""
    if n == 0:
        return np.float32(0)
    lo, hi = int(.25 * n), int(n * .75)
    cum = got = 0
    total = np.float32(0)
    for v in range(256):
        c = hist[v]
        cum += c
        k = 0
        if hi < cum:
            if hi >= cum - c:
                k, got = hi - lo - got, hi - lo
        elif lo <= cum:
            k, got = cum - lo - got, cum - lo
        total = np.float32(total + np.float32(v * k))
    return np.float32(total / np.float32(hi - lo))


@numba.njit(cache=True)
def _means(img, rects, start):
    out = np.zeros(len(start) - 1, np.float32)
    for i in range(len(out)):
        hist, n = np.zeros(256, np.int64), 0
        for x, y, w, h in rects[start[i]:start[i + 1]]:
            if w * h <= 0:
                continue
            for r in range(y, y + h):
                for c in range(x, x + w):
                    hist[img[r, c]] += 1
            n += w * h
        out[i] = _middle(hist, n)
    return out


def balance(left, right, rects, start):
    """adjustIntensityOfInputImage: brighten the darker lens row by row"""
    d = _means(_half(left), rects, start) - _means(_half(right), rects, start)
    dim_left = F(sum(d.tolist(), 0.)) / len(d) <= 0
    v = -d if dim_left else d
    h = len(d)
    f = (np.arange(ROWS) + .5) * .5 - .5
    i = np.floor(f).astype(int)
    f = (f - i).astype(F)
    lo, hi = i < 0, i >= h - 1
    f[lo | hi] = 0
    i = np.clip(i, 0, h - 1)
    j = np.minimum(i + 1, h - 1)
    up = v[i] + (v[j] - v[i]) * f
    img = left if dim_left else right
    img = np.clip(np.rint(img.astype(F) + up[:, None]), 0, 255).astype(np.uint8)
    return (img, right) if dim_left else (left, img)


def smooth(a):
    """5x5 Gaussian, sigma 0.8, in OpenCV's 8 bit fixed point"""
    k = (6, 58, 128, 58, 6)
    p = np.pad(a.astype(np.int32), 2, mode="reflect")
    t = sum(k[i] * p[:, i:p.shape[1] - 4 + i] for i in range(5))
    s = sum(k[i] * t[i:t.shape[0] - 4 + i] for i in range(5))
    return ((s + (1 << 15)) >> 16).astype(np.uint8)


def close_ring(flow, width=2.):
    """blendFlow: the strip covers 400 degrees; make both copies of the rows around -180 / 180 agree. Rows change in place, in order."""
    flow, a = flow.copy(), F(width)
    n = len(flow)
    lo, hi = LON
    step = (hi - lo) / F(n - 1)
    start, end = F(-180) - F(F(.5) * a), F(F(.5) * a) - F(180)
    first = int((start - lo) / step)
    if first < 0:
        end = end + F(360)
        first = int((start + F(360) - lo) / step)
    for i in range(max(first, 0), min(n, int((end - lo) / step))):
        deg = F(i) * step + lo
        other = deg + F(360)
        if other > hi:
            other = other - F(360)
        j = int((other - lo) / step)
        if 0 <= j < n:
            t = max(min(np.abs(deg - start) / a, F(1)), F(0))
            flow[i] = flow[j] = flow[i] * t + flow[j] * (F(1) - t)
    return flow


def shift(base, line, flow, weight, at):
    """Move the lens map of the grid points in the seam along the flow, further the less this lens counts there"""
    out, one = base.copy(), F(1)
    k = (weight > 0) & (weight < 1)
    p = at[k]
    q = (one - weight[k])[:, None] * sample(flow, p[:, 0], p[:, 1]) + p
    h, w = line.shape[:2]
    v = sample(line, np.minimum(np.maximum(q[:, 0], F(0)), F(w - 1)), np.minimum(np.maximum(q[:, 1], F(0)), F(h - 1)), True)
    good = (v > F(1e-8)).all(1)
    y, x = np.nonzero(k)
    out[y[good], x[good]] = v[good]
    return out


def motion(now, reference):
    """calcMotion: 255 where a fifth of the 13x21 neighbourhood changed, 1 where only the pixel did, else 0"""
    d = np.maximum(*(np.abs(a.astype(np.int16) - b) for a, b in zip(now, reference)))
    m = (d >= 10).astype(np.uint8)
    h, w = m.shape
    s = cv2.integral(m)
    y, x = np.arange(h), np.arange(w)
    y0, y1, x0, x1 = np.maximum(y - 10, 0), np.minimum(y + 10, h - 1), np.maximum(x - 6, 0), np.minimum(x + 6, w - 1)
    n = s[y1 + 1][:, x1 + 1] + s[y0 + 1][:, x0 + 1] - s[y1 + 1][:, x0 + 1] - s[y0 + 1][:, x1 + 1]
    area = ((y1 - y0)[:, None] * (x1 - x0)[None]).astype(F) * F(.2)
    return np.where(n >= area.astype(int), 255, m).astype(np.uint8)


def follow(reference, now):
    """Running average, 30% new. cv::addWeighted fuses the first product."""
    p = reference.astype(np.longdouble) * np.longdouble(F(1) - F(.3)) + (now.astype(F) * F(.3)).astype(np.longdouble)
    return np.rint(p.astype(F)).astype(np.uint8)


class Seam:
    """The stitch of one clip. Frames must come in order: the flow, the masks and the motion reference carry over."""

    cols = slice(None)                                             # columns of the strip that are looked at
    blend, margin = 16, 0                                          # degrees across the seam that are moved, columns of flow added on both sides for it
    skip = 0                                                       # columns left out of the mask at the left lens's edge
    cycling = False                                                # gyro.cycling, for the AI stitch
    fixed = False                                                  # without FlowState the SDK writes every frame into the same maps, so a point
    moved = None                                                   # that cannot be moved keeps what an earlier frame put there

    def __init__(self, lenses, camera, maps, size=(200, 100), photo=False, shell=False):
        """maps: the unstabilised lens maps. photo: both lenses are in one picture, and so are the maps given to `frame`"""
        self.photo = photo
        self.balanced = camera in ("X4 Air", "X6")                 # field 1093
        self.lenses, self.tables = lenses, edge_tables(lenses, camera, maps, shell)
        cols = COLS + 2 * self.margin
        self.to_sphere = [strip_to_sphere(right, size, cols) for right in (False, True)]
        self.weight = seam_weight(size, self.blend)
        self.to_strip = sphere_to_strip(self.weight, size, cols)
        near, far = F(-1.9998900890350342), F(60)
        self.flows = [fdsflow.Flow((s * far, -s * near), (s * F(-3.9997801780700684), s * near), photo, lenses[0].type in WHOLE) for s in (1, -1)]
        self.rects = self.mask = self.reference = None
        self.held = [None, None]

    def close(self):
        pass

    def frame(self, maps, lumas, attitude=None):
        """The two (h, w, 2) lens maps, left first, with the seam moved to where the pictures agree. attitude: the camera's quaternion"""
        lines = [lens_strip(m, at, i == 0) for i, (m, at) in enumerate(zip(maps, self.to_sphere))]
        inner = [l[:, self.margin:self.margin + COLS] for l in lines]
        own = [np.dstack([l[..., 0] * 2 - F(i), l[..., 1]]) for i, l in enumerate(inner)] if self.photo else inner
        flows = [close_ring(f) for f in self._flows(own, self._strips(inner, lumas, own))]
        self.last = dict(self.last, lines=lines, flows=flows)      # for the tests
        flows = self.follow(own, flows)
        if self.margin:
            flows = [self.extend(f) for f in flows]
        base = self.moved if self.fixed and self.moved else maps
        self.moved = [shift(m, l, f, w, self.to_strip) for m, l, f, w in zip(base, lines, flows, (self.weight, F(1) - self.weight))]
        return self.moved

    def follow(self, own, flows):
        """For autostitch.Seam, which does not always go all the way"""
        return flows

    def _strips(self, lines, lumas, own):
        """own: the lines with both coordinates in each lens's own picture"""
        strips = list(_pool.map(lambda a, l: picture_strip(a, l[:, self.cols]), lumas, lines))
        if self.balanced and self.rects is None:
            self.rects = grids(strip_mask([l[:, self.cols] for l in own], self.lenses, self.tables, 0, self.skip))
        return balance(*strips, *self.rects) if self.balanced else strips

    def _flows(self, own, strips):
        strips = [smooth(a) for a in strips]
        if self.mask is None:
            self.mask = strip_mask(own, self.lenses, self.tables, 9)
        else:
            trim([self.mask, self.mask], own, self.lenses, self.tables)       # the SDK's two masks share one buffer by now
        moved, passes = None, 3
        if self.reference is None:
            self.reference = strips
        else:
            moved, passes = motion(strips, self.reference), 1
            self.reference = [follow(r, a) for r, a in zip(self.reference, strips)]
        left, right = strips
        for _ in range(passes):
            flows = list(_pool.map(lambda f, a, b, h: f(a, b, self.mask, self.mask, moved, h), self.flows, (right, left), (left, right), self.held))
        a, b = self.flows
        if a.still is not None:
            a.still = b.still = a.still | b.still                    # mergeSmallDisparityRowsForFDS
        self.held = [close_ring(f) for f in flows]
        self.last = dict(strips=strips, moved=moved)
        return flows
