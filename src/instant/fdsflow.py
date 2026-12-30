"""Dense flow between the two seam strips (bcv::flow::FDSFlow): inverse patch search, coarse to fine, with memory between frames.
One thread: the pictures are so small that sharing the work out costs more than it saves. Both directions run side by side (optflow)."""
import cv2, numpy as np
from numba import njit
from . import native
from .refine import refine

F = np.float32
FINEST, COARSEST, PATCH, STRIDE, STRIPES, STEPS, BORDER = 1, 2, 8, 3, 8, 6, 16
FAR = F(1e10)
INTERVAL, HISTORY = 10, 3                      # frames between full searches, length of the temporal median
BANDS, OFTEN = ((.236, .083), (.685, .083)), 5  # behind some dive cases parts of the seam (start and length) are searched fully more often


@njit(cache=True, nogil=True)
def _at(v, hi):
    """Position in the bordered image, clamped: whole part and fraction"""
    v = min(F(hi), max(F(BORDER - PATCH) + F(1), v)); i = int(v); return i, F(v - F(i))


@njit(cache=True, nogil=True)
def _weights(fx, fy):
    a = F(F(1) - fx); b = F(F(1) - fy); return F(a * b), F(fx * b), F(a * fy), F(fy * fx)


@njit(cache=True, nogil=True)
def _cost(I0, I1, K0, K1, W, inv, i, j, sx, sy, ymax, xmax):
    """Squared difference of two patches less its mean, over the pixels valid in both"""
    y, fy = _at(F(F(sy + F(i)) + F(BORDER)), ymax); x, fx = _at(F(F(sx + F(j)) + F(BORDER)), xmax); w0, w1, w2, w3 = _weights(fx, fy)
    n = 0; s = F(0); q = F(0)
    for r in range(PATCH):
        for c in range(PATCH):
            if not (K0[i + r, j + c] and K1[y + r, x + c]): continue
            d = F(F(F(F(F(F(I1[y + r, x + c + 1]) * w1) + F(F(I1[y + r, x + c]) * w0)) + F(F(I1[y + r + 1, x + c]) * w2)) + F(F(I1[y + r + 1, x + c + 1]) * w3)) - F(I0[i + r, j + c]))
            if inv >= F(0): d = F(d * F(W[i + r, j + c] * inv))
            s = F(s + d); q = F(q + F(d * d)); n += 1
    return F(q - F(F(s * s) / F(n))) if n > PATCH else FAR


@njit(cache=True, nogil=True)
def _step(I0, I1, K0, K1, W, inv, gx, gy, mx, my, i, j, sx, sy, ymax, xmax):
    """The same difference with its gradient"""
    y, fy = _at(F(F(F(i) + sy) + F(BORDER)), ymax); x, fx = _at(F(F(F(j) + sx) + F(BORDER)), xmax); w0, w1, w2, w3 = _weights(fx, fy)
    n = 0; s = F(0); q = F(0); a = F(0); b = F(0)
    for r in range(PATCH):
        for c in range(PATCH):
            if not (K0[i + r, j + c] and K1[y + r, x + c]): continue
            d = F(F(F(F(F(F(I1[y + r, x + c + 1]) * w1) + F(F(I1[y + r, x + c]) * w0)) + F(F(I1[y + r + 1, x + c]) * w2)) + F(F(I1[y + r + 1, x + c + 1]) * w3)) - F(I0[i + r, j + c]))
            if inv >= F(0): d = F(d * F(W[i + r, j + c] * inv))
            s = F(s + d); n += 1; a = F(a + F(F(gx[i + r, j + c]) * d)); b = F(b + F(F(gy[i + r, j + c]) * d)); q = F(q + F(d * d))
    if not n: return F(0), F(0), F(0)
    m = F(n); return F(q - F(F(s * s) / m)), F(a - F(F(mx * s) / m)), F(b - F(F(my * s) / m))


@njit(cache=True, nogil=True)
def _search(I0, I1, K0, K1, W, gx, gy, T, U, V, HU, HV, heavy, full, lo, hi, Sx, Sy):
    """One displacement per patch: best of the coarser flow, the last frame's and the neighbours', then gradient descent"""
    h, w = I0.shape; hs, ws = Sx.shape; size = -(-hs // STRIPES); ymax = BORDER + h - 1; xmax = BORDER + w - 1; half = PATCH // 2
    for stripe in range(STRIPES):
        a, b = min(stripe * size, hs), min((stripe + 1) * size, hs)
        for sweep in range(2):
            way = -1 if sweep else 1; first = b - 1 if sweep else a; left = ws - 1 if sweep else 0
            for m in range(b - a):
                p = first + way * m
                for k in range(ws):
                    q = left + way * k; i, j = p * STRIDE, q * STRIDE
                    if not sweep: Sx[p, q] = U[i + half, j + half]; Sy[p, q] = V[i + half, j + half]
                    inv = F(-1)
                    if heavy[p]: t = T[5, p, q]; inv = F(F(1) / t) if t > F(0) else F(0)
                    best = _cost(I0, I1, K0, K1, W, inv, i, j, Sx[p, q], Sy[p, q], ymax, xmax)
                    hx, hy = HU[i + half, j + half], HV[i + half, j + half]; c = _cost(I0, I1, K0, K1, W, inv, i, j, hx, hy, ymax, xmax)
                    if best > c: Sx[p, q] = hx; Sy[p, q] = hy; best = c
                    if k:
                        hx, hy = Sx[p, q - way], Sy[p, q - way]; c = _cost(I0, I1, K0, K1, W, inv, i, j, hx, hy, ymax, xmax)
                        if best > c: Sx[p, q] = hx; Sy[p, q] = hy; best = c
                    if m:
                        hx, hy = Sx[p - way, q], Sy[p - way, q]; c = _cost(I0, I1, K0, K1, W, inv, i, j, hx, hy, ymax, xmax)
                        if best > c: Sx[p, q] = hx; Sy[p, q] = hy; best = c
                    if not full[p]: continue
                    xx, yy, xy = T[0, p, q], T[1, p, q], T[2, p, q]; det = F(F(xx * yy) - F(xy * xy))
                    if not abs(det) >= F(.001): det = F(.001)
                    i11, i12, i22 = F(yy / det), F(-xy / det), F(xx / det); x, y = Sx[p, q], Sy[p, q]; prev = FAR
                    for _ in range(STEPS):
                        c, dx, dy = _step(I0, I1, K0, K1, W, inv, gx, gy, T[3, p, q], T[4, p, q], i, j, x, y, ymax, xmax)
                        x = F(x - F(F(i11 * dx) + F(i12 * dy))); y = F(y - F(F(dx * i12) + F(dy * i22)))
                        if c >= prev: break
                        prev = c
                    ex, ey = F(x - Sx[p, q]), F(y - Sy[p, q])
                    if not np.sqrt(F(F(ex * ex) + F(ey * ey))) <= F(PATCH): continue
                    if min(lo[0], hi[0]) < x < max(lo[0], hi[0]) and min(lo[1], hi[1]) < y < max(lo[1], hi[1]): Sx[p, q] = x; Sy[p, q] = y


def _quick(I0, I1, K0, K1, W, gx, gy, T, U, V, HU, HV, heavy, full, lo, hi, Sx, Sy):
    """_search, by seam.c if it is there"""
    c, a = native.library("seam"), (I0, I1, K0, K1, W, gx, gy, T, U, V, HU, HV, heavy, full, lo, hi, Sx, Sy)
    if not c:
        return _search(*a)
    a = [np.ascontiguousarray(x) for x in a[:-2]]
    native.give(c.search_patches, *a, Sx, Sy, *I0.shape, *Sx.shape)


@njit(cache=True, nogil=True)
def _densify(I0, I1, Sx, Sy, mask, U, V):
    """Every pixel: mean of the patches that cover it, weighted by how well each explains the pixel"""
    h, w = I0.shape; hs, ws = Sx.shape; xm = F(F(F(w) - F(1)) - F(.001)); ym = F(F(F(h) - F(1)) - F(.001))
    for i in range(h):
        p1 = min(i // STRIDE, hs - 1); p0 = min(max(0, -((PATCH - 1 - i) // STRIDE)) if i >= PATCH else 0, p1)
        for j in range(w):
            if mask is not None and not mask[i, j]: continue
            q1 = min(j // STRIDE, ws - 1); q0 = min(max(0, -((PATCH - 1 - j) // STRIDE)) if j >= PATCH else 0, q1); su = F(0); sv = F(0); sc = F(0)
            for p in range(p0, p1 + 1):
                for q in range(q0, q1 + 1):
                    u, v = Sx[p, q], Sy[p, q]; x = min(xm, max(F(0), F(F(j) + u))); y = min(ym, max(F(0), F(F(i) + v))); xi, yi = int(x), int(y)
                    fx, fy = F(x - F(xi)), F(y - F(yi)); gx, gy = F(F(xi + 1) - x), F(F(yi + 1) - y)
                    d = F(F(I1[yi + 1, xi]) * F(fy * gx)); d = F(d + F(F(I1[yi + 1, xi + 1]) * F(fx * fy))); d = F(d + F(F(I1[yi, xi + 1]) * F(fx * gy))); d = F(d + F(F(I1[yi, xi]) * F(gx * gy)))
                    d = F(abs(F(d - F(I0[i, j])))); c = F(F(1) / d) if d > F(1) else F(1)
                    sc = F(sc + c); su = F(su + F(u * c)); sv = F(sv + F(v * c))
            U[i, j] = F(su / sc); V[i, j] = F(sv / sc)


@njit(cache=True, nogil=True)
def _tensor(gx, gy, W):
    """Sums over each patch of xx, yy, xy, x, y and the weight, kept as running sums"""
    h, w = gx.shape; hs, ws = (h - PATCH) // STRIDE + 1, (w - PATCH) // STRIDE + 1; rows = np.zeros((6, h, ws), F); out = np.zeros((6, hs, ws), F); a = np.zeros(6, F)
    for i in range(h):
        a[:] = F(0)
        for j in range(w):
            x, y = int(gx[i, j]), int(gy[i, j])
            if j < PATCH: d = (F(x * x), F(y * y), F(x * y), F(x), F(y), W[i, j])
            else: k = j - PATCH; u, v = int(gx[i, k]), int(gy[i, k]); d = (F(x * x - u * u), F(y * y - v * v), F(x * y - u * v), F(x - u), F(y - v), F(W[i, j] - W[i, k]))
            for c in range(6): a[c] = F(a[c] + d[c])
            k = j - PATCH + 1
            if k >= 0 and k % STRIDE == 0: rows[:, i, k // STRIDE] = a
    s = np.zeros((6, ws), F)
    for i in range(h):
        for c in range(6):
            for q in range(ws): s[c, q] = F(s[c, q] + (rows[c, i, q] if i < PATCH else F(rows[c, i, q] - rows[c, i - PATCH, q])))
        k = i - PATCH + 1
        if k >= 0 and k % STRIDE == 0: out[:, k // STRIDE] = s
    return out


@njit(cache=True, nogil=True)
def _median(S, past, count, lo, scale, bins):
    """Temporal median of the horizontal displacements, in steps of 1/scale"""
    for p in range(S.shape[0]):
        for q in range(S.shape[1]):
            b = int(F(F(S[p, q] - lo) * scale))
            if not 0 <= b < bins: continue
            n = count[p, q]
            if n == HISTORY: past[p, q, :-1] = past[p, q, 1:].copy(); n -= 1
            past[p, q, n] = S[p, q]; n += 1; count[p, q] = n
            S[p, q] = F(F(F(np.sort(((past[p, q, :n] - lo) * scale).astype(np.int64))[(n + 1) // 2 - 1]) / scale) + lo)


@njit(cache=True, nogil=True)
def _row_means(a, use):
    """Of what is used in each row, added up one after another; 0 without any"""
    out = np.zeros(len(a), F)
    for i in range(len(a)):
        s = F(0); n = 0
        for j in range(a.shape[1]):
            if use[i, j]: s = F(s + a[i, j]); n += 1
        if n: out[i] = F(s / F(n))
    return out


@njit(cache=True, nogil=True)
def _hint_masks(h, w):
    """Pixels whose flow is remembered for the next frame: patch centres and everything the coarser levels need"""
    fine = np.zeros((h, w), np.uint8); coarse = np.zeros((h // 2, w // 2), np.uint8); half = PATCH // 2
    for i in range(half, h // 2 - half + 1, STRIDE):
        for j in range(half, w // 2 - half + 1, STRIDE): coarse[i, j] = 255
    for i in range(half, h - half + 1, STRIDE):
        for j in range(half, w - half + 1, STRIDE): fine[i, j] = 255
    for i in range(h // 2):
        for j in range(w // 2):
            if coarse[i, j]:
                for y in (2 * i, 2 * i + 1):
                    for x in (2 * j, 2 * j + 1): fine[min(y, h - 1), min(x, w - 1)] = 255
    return fine, coarse


def _coarser_rows(rows, h):
    """Rows of patches of the coarser level that touch a run of the finer one's"""
    n = (h - PATCH) // STRIDE + 1; out = np.zeros(n, bool); y = np.flatnonzero(rows)
    for run in np.split(y, np.flatnonzero(np.diff(y) > 1) + 1) if len(y) else ():
        a = F(F(run[0] * STRIDE) / F(2)); b = F(F(F((run[-1] - run[0]) * STRIDE + PATCH) / F(2)) + a)
        a = int(np.ceil(max(min(F(F(a - F(PATCH)) + F(PATCH // 2)), F(h - PATCH)), F(0)) / F(STRIDE))); b = int(np.floor(max(min(F(b - F(PATCH // 2)), F(h - 1)), F(0)) / F(STRIDE)))
        out[min(a, n - 1):min(b, n - 1) + 1] = True
    return out


def _shrink(a, level):
    if level == 1:                      # the SDK's resize goes through Intel's IPP here: a + (b - a) / 2, along rows and then down
        mid = lambda p, q: p + (q - p) * F(.5)
        return mid(mid(a[::2, ::2], a[::2, 1::2]), mid(a[1::2, ::2], a[1::2, 1::2]))
    return cv2.resize(a, (a.shape[1] >> level, a.shape[0] >> level), interpolation=cv2.INTER_LINEAR)


class Flow:
    """Flow of one direction; `far` and `near` are the limits of the displacement (x, y) in full-size pixels.
    photo: as set by `resetOptFlowForStitchImage`: always a full search, variational refinement, and for memory only the pass before"""
    def __init__(self, far, near, photo=False, bands=False):
        self.photo, self.bands = photo, bands
        self.lo, self.hi = [np.array([F(F(F(v) / F(1 << l)) / F(1 << l)) for v in near], F) for l in range(3)], [np.array([F(F(F(v) / F(1 << l)) / F(1 << l)) for v in far], F) for l in range(3)]
        self.count, self.hint, self.still = 0, None, None
        a, b = self.hi[FINEST][0], self.lo[FINEST][0]; self.scale = F(10 if a >= b else -10); self.low = b; self.bins = int(F(F(a - b) * self.scale))

    def __call__(self, a, b, ka, kb, motion=None, held=None):
        """motion: nonzero where the picture changed. Elsewhere the flow stays 98% `held`, the last frame's."""
        moved = [] if motion is None else [motion]
        for _ in range(COARSEST if moved else 0): m = moved[-1]; moved.append(cv2.resize(m, (m.shape[1] // 2, m.shape[0] // 2), interpolation=cv2.INTER_AREA))
        lv, pad = {}, lambda im: cv2.copyMakeBorder(im, *[BORDER] * 4, cv2.BORDER_REPLICATE)
        for l in range(1, COARSEST + 1):
            h, w = a.shape[0] // 2, a.shape[1] // 2; a, b = (cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA) for im in (a, b)); ka, kb = (cv2.resize(im, (w, h), interpolation=cv2.INTER_NEAREST) for im in (ka, kb))
            gx, gy = cv2.spatialGradient(a, ksize=3, borderType=cv2.BORDER_REFLECT_101); gx[ka == 0] = 0; gy[ka == 0] = 0
            W = cv2.GaussianBlur(np.abs(gx).astype(F) + np.abs(gy).astype(F), (3, 3), 1.); W[ka == 0] = 0; lv[l] = a, b, pad(b), ka, pad(kb), W, gx, gy, _tensor(gx, gy, W)
        fine = lv[FINEST]; h, w = fine[0].shape
        if self.hint is None:
            self.hint = {l: (np.zeros(lv[l][0].shape, F), np.zeros(lv[l][0].shape, F)) for l in lv}; self.masks = _hint_masks(h, w); hs, ws = fine[-1].shape[1:]
            self.past, self.held = np.zeros((hs, ws, HISTORY), F), np.zeros((hs, ws), np.int64); self.plain = self._plain(fine[-1][5])
        heavy = {FINEST: self.plain if self.still is None else self.plain | self.still}
        for l in range(FINEST + 1, COARSEST + 1): heavy[l] = _coarser_rows(heavy[FINEST], lv[l][0].shape[0])
        U, V = (np.zeros(lv[COARSEST][0].shape, F) for _ in range(2)); self.trace = {}
        for l in range(COARSEST, FINEST - 1, -1):
            I0, I1, J1, K0, K1, W, gx, gy, T = lv[l]; Sx, Sy = (np.zeros(T.shape[1:], F) for _ in range(2))
            _quick(I0, J1, K0, K1, W, gx, gy, T, U, V, *self.hint[l], heavy[l], self._full(l, len(heavy[l]), h * 2), self.lo[l], self.hi[l], Sx, Sy); self.trace[l] = Sx.copy(), Sy.copy()
            if l == FINEST: self.plain = self._plain(T[5])
            if l == FINEST and not self.photo: self._remember(I0, I1, Sx, Sy); _median(Sx, self.past, self.held, self.low, self.scale, self.bins)
            _densify(I0, I1, Sx, Sy, None, U, V)
            if self.photo: U, V = refine(I0, I1, U, V)
            if moved:
                old = [_shrink(held[..., k], l) * F(1 / (1 << l)) for k in (0, 1)]
                U, V = (np.where(moved[l] != 0, m, m * F(.02) + h * F(.98)) for m, h in zip((U, V), old))
            if l > FINEST: size = lv[l - 1][0].shape[::-1]; U, V = (cv2.resize(m, size, interpolation=cv2.INTER_LINEAR) * F(2) for m in (U, V))
        if self.count > 2: self.still = self._still(Sx, fine[3], F(w * 2 // 12))
        self.count += 1; out = cv2.resize(cv2.merge([U, V]), (w * 2, h * 2), interpolation=cv2.INTER_LINEAR) * F(2)
        if self.photo: self.hint = {l: tuple(_shrink(out[..., k], l) * F(1 / (1 << l)) for k in (0, 1)) for l in lv}
        return out

    def _full(self, l, rows, height):
        """Per row of patches: a full search, not only a look at the neighbours and the last frame"""
        out = np.full(rows, self.photo or self.count % INTERVAL == 0)
        if self.bands and self.count % OFTEN == 0:
            y = np.arange(rows) * STRIDE + PATCH // 2
            for start, long in BANDS: start, long = (F(F(height * v) / F(1 << l)) for v in (start, long)); out |= (y >= start) & (y < start + long)
        return out

    def _remember(self, I0, I1, Sx, Sy):
        U, V = (np.zeros(I0.shape, F) for _ in range(2)); fine, coarse = self.masks; _densify(I0, I1, Sx, Sy, fine, U, V); self.hint[FINEST] = U, V
        for l, m in ((FINEST + 1, coarse),):
            y, x = np.nonzero(m); h, w = U.shape; ys, xs = [np.minimum(2 * y + k, h - 1) for k in (0, 1)], [np.minimum(2 * x + k, w - 1) for k in (0, 1)]; out = []
            for a in (U, V): c = np.zeros(m.shape, F); c[y, x] = (((a[ys[0], xs[0]] + F(0)) + a[ys[0], xs[1]] + a[ys[1], xs[0]]) + a[ys[1], xs[1]]) * F(.25) * F(.5); out.append(c)
            self.hint[l] = tuple(out)

    @staticmethod
    def _plain(sums):
        """Rows of patches with little texture"""
        return F(2000) > _row_means(sums, sums > 1)

    def _still(self, Sx, mask, limit):
        """Rows whose mean horizontal displacement is small"""
        hs, ws = Sx.shape; view = np.lib.stride_tricks.sliding_window_view(mask != 0, (PATCH, PATCH))[::STRIDE, ::STRIDE].sum((2, 3)); use = ~(F(.1) > view.astype(F) / F(PATCH * PATCH))
        return limit > _row_means(np.abs(Sx), use)
