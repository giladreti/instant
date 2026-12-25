"""bcv::flow::VariationalRefinement::calcUV (0x694d170), used for photos only: a copy of the one in OpenCV 4 with its default
settings. cv2's own differs: it warps with exact positions, the SDK's older one with positions rounded to 1/32 pixel."""
import numpy as np
from numba import njit

F = np.float32
ROUNDS, OMEGA = 5, F(1.6)                          # of both the outer and the inner loop
SMOOTH, COLOUR, GRADIENT = F(10), F(2.5), F(5)     # alpha, delta and gamma, halved
ZETA, EPS = F(F(.1) * F(.1)), F(F(.001) * F(.001))


def _warp(a, U, V):
    h, w = a.shape; x, y = (np.rint((m + k.astype(F)) * F(32)).astype(np.int32) for m, k in ((U, np.arange(w)[None]), (V, np.arange(h)[:, None])))
    fx, fy = ((m & 31).astype(F) / F(32) for m in (x, y)); x >>= 5; y >>= 5
    at = lambda i, j: a[np.clip(y + i, 0, h - 1), np.clip(x + j, 0, w - 1)].astype(F)
    return at(0, 0) * ((1 - fy) * (1 - fx)) + at(0, 1) * ((1 - fy) * fx) + at(1, 0) * (fy * (1 - fx)) + at(1, 1) * (fy * fx)


def _across(a): p = np.pad(a, ((0, 0), (1, 1)), "edge"); return p[:, 2:] - p[:, :-2]
def _down(a): p = np.pad(a, ((1, 1), (0, 0)), "edge"); return p[2:] - p[:-2]


@njit(cache=True)
def _solve(Ix, Iy, Iz, Ixx, Ixy, Iyy, Ixz, Iyz, U, V):
    h, w = U.shape; dU, dV, W = np.zeros((3, h + 2, w + 2), F); A, B, C, D, E = np.zeros((5, h, w), F); u, v = U.copy(), V.copy()
    for _ in range(ROUNDS):
        for i in range(h):
            for j in range(w):
                x, y, t, p, q = Ix[i, j], Iy[i, j], Iz[i, j], dU[i + 1, j + 1], dV[i + 1, j + 1]
                n = F(F(F(x * x) + F(y * y)) + ZETA); e = F(F(t + F(x * p)) + F(y * q)); k = F(F(COLOUR / np.sqrt(F(F(F(e * e) / n) + EPS))) / n)
                a = F(F(k * F(x * x)) + ZETA); b = F(k * F(x * y)); c = F(F(k * F(y * y)) + ZETA); d = F(-k * F(t * x)); g = F(-k * F(t * y))
                xx, xy, yy, xz, yz = Ixx[i, j], Ixy[i, j], Iyy[i, j], Ixz[i, j], Iyz[i, j]
                n = F(F(F(xx * xx) + F(xy * xy)) + ZETA); m = F(F(F(yy * yy) + F(xy * xy)) + ZETA); e = F(F(xz + F(xx * p)) + F(xy * q)); f = F(F(yz + F(xy * p)) + F(yy * q))
                k = F(GRADIENT / np.sqrt(F(F(F(F(e * e) / n) + F(F(f * f) / m)) + EPS)))
                A[i, j] = F(a + F(k * F(F(F(xx * xx) / n) + F(F(xy * xy) / m)))); B[i, j] = F(b + F(k * F(F(F(xx * xy) / n) + F(F(xy * yy) / m)))); C[i, j] = F(c + F(k * F(F(F(xy * xy) / n) + F(F(yy * yy) / m))))
                D[i, j] = F(d - F(k * F(F(F(xx * xz) / n) + F(F(xy * yz) / m)))); E[i, j] = F(g - F(k * F(F(F(xy * xz) / n) + F(F(yy * yz) / m))))
        for down in (0, 1):                        # smoothness, to the right then down; red squares first, as the order of the sums matters
            for colour in (0, 1):
                for i in range(h):
                    for j in range((i + colour) & 1, w, 2):
                        r, s = min(j + 1, w - 1), min(i + 1, h - 1)
                        if not down:
                            a, b, c, d = F(u[i, r] - u[i, j]), F(v[i, r] - v[i, j]), F(u[s, j] - u[i, j]), F(v[s, j] - v[i, j])
                            W[i + 1, j + 1] = F(SMOOTH / np.sqrt(F(F(F(F(F(a * a) + F(b * b)) + F(c * c)) + F(d * d)) + EPS)))
                        y, x = (s, j) if down else (i, r)
                        if y == i and x == j: continue
                        k = W[i + 1, j + 1]; a = F(k * F(U[y, x] - U[i, j])); b = F(k * F(V[y, x] - V[i, j]))
                        A[i, j] = F(A[i, j] + k); C[i, j] = F(C[i, j] + k); D[i, j] = F(D[i, j] + a); E[i, j] = F(E[i, j] + b)
                        A[y, x] = F(A[y, x] + k); C[y, x] = F(C[y, x] + k); D[y, x] = F(D[y, x] - a); E[y, x] = F(E[y, x] - b)
        for step in range(2 * ROUNDS):
            for i in range(1, h + 1):
                for j in range(1 + ((i - 1 + step) & 1), w + 1, 2):
                    k, l, t, b = W[i, j], W[i, j - 1], W[i - 1, j], B[i - 1, j - 1]
                    p = F(F(F(F(l * dU[i, j - 1]) + F(k * dU[i, j + 1])) + F(t * dU[i - 1, j])) + F(k * dU[i + 1, j]))
                    q = F(F(F(F(l * dV[i, j - 1]) + F(k * dV[i, j + 1])) + F(t * dV[i - 1, j])) + F(k * dV[i + 1, j]))
                    x, y = dU[i, j], dV[i, j]
                    x = F(x + F(OMEGA * F(F(F(F(p + D[i - 1, j - 1]) - F(y * b)) / A[i - 1, j - 1]) - x))); dU[i, j] = x
                    dV[i, j] = F(y + F(OMEGA * F(F(F(F(q + E[i - 1, j - 1]) - F(x * b)) / C[i - 1, j - 1]) - y)))
        for i in range(h):
            for j in range(w): u[i, j] = F(U[i, j] + dU[i + 1, j + 1]); v[i, j] = F(V[i, j] + dV[i + 1, j + 1])
    return u, v


def refine(I0, I1, U, V):
    """The displacement U, V of I0 towards I1, made smoother where the pictures say nothing"""
    moved = _warp(I1, U, V); I0 = I0.astype(F); mean = I0 * F(.5) + moved * F(.5); Iz = moved - I0; Ix, Iy = _across(mean), _down(mean)
    u, v = _solve(Ix, Iy, Iz, _across(Ix), _down(Ix), _down(Iy), _across(Iz), _down(Iz), U, V)
    return (U, V) if max(u.max(), v.max()) > u.shape[1] else (u, v)      # FDSFlow::checkMatIsInValid
