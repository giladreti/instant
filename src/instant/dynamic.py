"""Dynamic stitch, `ins::DynamicSticher`: blocks of the left lens's seam strip are looked up in the right lens's, the best
move of every row is kept and followed from frame to frame, and becomes the flow along the seam."""
import cv2
import numpy as np

from . import optflow
from .alpha import F

ROWS, COLS = 1080, 60
N = 60                                               # rows of blocks
MAX_TAN = F(1)
EXCLUDED = [1, 2, 3, 58, 59]                         # rows of blocks at -190 to -170 and 170 to 190 degrees, less one
HISTORY, PERIOD = 10, 20
_lr = lambda v: int(np.rint(v))


def _norm(d):
    return F(np.sqrt(float(d[0]) * float(d[0]) + 0. + float(d[1]) * float(d[1])))


def _cut(x, y, w, h, bw, bh):
    """The part of a rectangle inside the strip"""
    a, b, c, d = max(x, 0), max(y, 0), min(x + w, bw), min(y + h, bh)
    return (a, b, c - a, d - b) if c > a and d > b else (0, 0, 0, 0)


def _keep_inside(rect, d, cols, rows):
    """Shorten a block so that it stays inside the strip after the move d; also returns where it lands"""
    dx, dy = _lr(d[0]), _lr(d[1])
    x, y, w, h = rect
    to = _cut(x + dx, y + dy, w, h, cols, rows) if w > 0 and h > 0 else (0, 0, 0, 0)
    return (rect if to[2] >= w and to[3] >= h else (to[0] - dx, to[1] - dy, to[2], to[3])), to


class Match:
    """MatchedRect: a run of blocks of one row, how it moves, its likeness and its rank among the candidates"""
    __slots__ = "rect", "d", "score", "rank"

    def __init__(self, rect, d, score, rank):
        self.rect, self.d, self.score, self.rank = rect, d, score, rank

    def ranked(self, rank):
        return Match(self.rect, self.d, self.score, rank)


def ordered(matches):
    return sorted(matches, key=lambda m: -m.rank)


def best(matches):
    return ordered(matches)[0]


# --- likeness of blocks

def _normed(corr, templ, total, squares):
    """OpenCV's TM_CCOEFF_NORMED from the correlation, with `total` and `squares` the sums over every window"""
    mean, dev = cv2.meanStdDev(templ)
    mean, var, inv = mean[0, 0], dev[0, 0] * dev[0, 0], 1. / (templ.shape[0] * templ.shape[1])
    if var < np.finfo(float).eps:
        return np.ones(corr.shape, F)
    scale = np.sqrt(var) / np.sqrt(inv)
    num, var = corr - total * mean, squares - total * total * inv
    flat = var <= np.minimum(squares * 1.1920928955078125e-06, .5)
    t = np.sqrt(np.maximum(var, 0)) * scale
    size = np.abs(num)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(t > size, num / t, np.where(t * 1.125 <= size, 0., np.where(num > 0, 1., -1.)))
    return np.where(flat, 0., out).astype(F)


def likeness(block, window):
    """checkMatch: of two blocks of the same size"""
    a, b = block.astype(np.int64), window.astype(np.int64)
    one = np.ones((1, 1))
    corr = np.add.accumulate((a * b).astype(F).ravel())[-1]               # one float32 at a time, as the SDK does
    return _normed(one * float(corr), block, one * b.sum(), one * (b * b).sum())[0, 0]


# --- the stitcher

class Dynamic:
    """One clip. Frames must come in order."""

    def __init__(self, maps, blur, excluded=EXCLUDED, farthest=28., angle=.99, shortest=3, across=7, deg=F(400) / F(ROWS), right=None, apart=None):
        """maps: the two unstabilised strips of lens coordinates (left, right), or where the two have no picture. across: blocks side by side.
        deg: degrees per pixel. right: how far a match may be to the right. apart: how much the rows of one stretch may differ on the first frame"""
        self.rows, self.cols = rows, cols = maps[0].shape[:2]
        self.w = w = cols // across
        self.h = h = 2 * rows // (N + 1)
        self.stride, self.tall = stride, tall = h // 2, int(h * 1.5)          # distance of the rows of blocks, height searched
        self.deg, self.far = deg, F(.37) / deg * F(1.414)
        self.right = F(1.111) / deg if right is None else F(right)
        self.apart = F(2.963) / deg if apart is None else F(apart)
        self.blur, self.excluded, self.shortest = blur, excluded, shortest
        self.farthest, self.angle = F(farthest), F(angle)
        self.frame_no = 0
        self.valid, self.search = usable(*maps, stride, h)
        self.blocks = [[(w * c, r * stride, w, h) for c in range(across) if w * c <= right]
                       + ([(cols - w, r * stride, w, h)] if cols - right <= 2 else []) for r, right in enumerate(self.valid)]
        self.windows = [_cut(x, r * stride - (tall - h) // 2, cols, tall, cols, rows) for r, x in enumerate(self.search)]
        self.final = [None] * N                     # per row (likeness, move, rect)
        self.status = [None] * N                    # per row its last results (kind, likeness): 0 lost, 1 followed, 2 new, 3 not renewed
        self.failed = np.zeros(N, bool)
        self.still = np.zeros(N, bool)
        self.before = None

    # rows

    def _clear(self, r):
        self.final[r], self.status[r], self.failed[r] = None, None, True

    def _push(self, r, kind, score):
        self.status[r] = (self.status[r] + [(kind, score)])[-HISTORY:]

    def _means(self, rows):
        """UpdateAvePtDis: the move of every row, zero where there is none"""
        out = np.zeros((N, 2), F)
        for r, m in enumerate(rows):
            if m is not None:
                out[r] = m
        return out

    # matching

    def _textured(self, image, plain):
        """Pixels with an edge, or grain that the blur took away"""
        sharp = [cv2.threshold(cv2.convertScaleAbs(cv2.Sobel(image, -1, a, b, ksize=3, borderType=cv2.BORDER_REPLICATE)), 10, 255, 0)[1] for a, b in ((1, 0), (0, 1))]
        return (cv2.threshold(cv2.absdiff(plain, image), 8, 255, 0)[1] | sharp[0] | sharp[1]) > 0

    def _match(self, left, right, rows, texture):
        """Per row the candidates (CoarseBlockMatching, CalcPossibleMatches)"""
        out = [[] for _ in range(N)]
        H, SEARCH = self.h, self.tall
        for r in rows:
            blocks, (sx, sy, sw, sh) = self.blocks[r], self.windows[r]
            area = right[sy:sy + SEARCH]
            pad = np.zeros((cv2.getOptimalDFTSize(SEARCH), cv2.getOptimalDFTSize(self.cols)), F)
            pad[:SEARCH, :self.cols] = area
            spec = cv2.dft(pad, nonzeroRows=SEARCH)
            s, q = cv2.integral2(area, sdepth=cv2.CV_32S, sqdepth=cv2.CV_64F)
            box = lambda i: (i[H:, self.w:] + i[:-H, :-self.w] - i[:-H, self.w:] - i[H:, :-self.w]).astype(float)
            s, q = box(s), box(q)
            maps, first = [None] * len(blocks), [None] * len(blocks)
            for c, (x, y, w, h) in enumerate(blocks):
                if texture[r][c] <= 5 or w >= sw:
                    continue
                t = left[y:y + h, x:x + w]
                pad[:] = 0
                pad[:H, :self.w] = t
                f = cv2.mulSpectrums(spec, cv2.dft(pad, nonzeroRows=H), 0, conjB=True)
                corr = cv2.dft(f, flags=cv2.DFT_INVERSE | cv2.DFT_SCALE, nonzeroRows=SEARCH - H + 1)[:SEARCH - H + 1, :self.cols - self.w + 1]
                m = maps[c] = _normed(corr.astype(float), t, s, q)[:sh - h + 1, sx:sx + sw - w + 1]
                _, v, _, at = cv2.minMaxLoc(m)
                first[c] = F(v), (F(sx + at[0] + w // 2) - F(x + self.w // 2), F(sy + at[1] + h // 2) - F(y + H // 2))
            self.coarse[r] = first
            for c, f in enumerate(first):
                if f is None or not f[0] > F(.8):
                    continue
                run = [(f[0], f[1], c)]
                for way in (range(c + 1, len(blocks)), range(c - 1, -1, -1)):
                    for j in way:
                        near = self._near(maps[j], blocks[j], (sx, sy), f[1])
                        if near is None:
                            break
                        run.append((*near, j))
                m = self._merge(run, r)
                if m:
                    out[r].append(m)
            out[r] = ordered(out[r])
        return out

    def _near(self, m, block, origin, hint):
        """The best place for a block within a quarter of its width of the hint"""
        hx, hy = hint
        ix = _lr((F(self.w // 2 + block[0]) + hx) - F(origin[0] + self.w // 2))
        iy = _lr((F(self.h // 2 + block[1]) + hy) - F(origin[1] + self.h // 2))
        n = self.w // 2
        if m is None or min(ix, iy) < -n or ix >= m.shape[1] + n or iy >= m.shape[0] + n:
            return None
        ix, iy = min(max(ix, 0), m.shape[1] - 1), min(max(iy, 0), m.shape[0] - 1)
        if m[iy, ix] < F(.8):
            return None
        x, y, w, h = _cut(int(ix - n * .5), int(iy - n * .5), n, n, m.shape[1], m.shape[0])
        _, v, _, at = cv2.minMaxLoc(m[y:y + h, x:x + w])
        if not F(v) > F(.8):
            return None
        return F(v), ((F(at[0]) + hx) + F(x) - F(ix), (F(at[1]) + hy) + F(y) - F(iy))

    def _merge(self, run, r):
        n = len(run)
        x = self.blocks[r][min(j for *_, j in run)][0]
        if n == 1:
            score, d, _ = run[0]
            agree, rect = F(.261), (x, r * self.stride, self.w, self.h)
        else:
            total, sx, sy = F(0), F(0), F(0)
            for v, d, _ in run:
                total, sx, sy = total + v, sx + d[0], sy + d[1]
            norms = [_norm(d) for _, d, _ in run]
            part = F(1) / F(n)
            score, d = total / F(n), (part * sx, part * sy)
            agree = F(0)
            for i in range(n - 1):
                for j in range(i + 1, n):
                    if norms[i] <= F(1e-8) or norms[j] <= F(1e-8):
                        agree = F(float(agree) + .8)
                    else:
                        a, b = run[i][1], run[j][1]
                        agree = agree + (((a[0] * b[0]) + F(0)) + a[1] * b[1]) / norms[i] / norms[j]
            agree = agree / F(n * (n - 1) // 2) * F(.3)
            rect = _cut(x, r * self.stride, n * self.w, self.h, self.cols, self.rows)
        size = _norm(d)
        with np.errstate(divide="ignore", invalid="ignore"):
            if size > self.far and abs(d[1] / d[0]) > MAX_TAN or size > self.farthest or d[0] > self.right:
                return None
        rect, _ = _keep_inside(rect, d, self.cols, self.rows)
        return Match(rect, d, score, (F(rect[2]) / F(self.cols) * F(.2) + agree) + score * F(.5))

    # rows that move alike

    def _runs(self, means, there, limit, angle=None):
        """UpdateDisRegions(2): consecutive rows whose sideways moves stay within `limit` of their mean, as (first, last, mean).
        With `angle`, long moves must also point the same way as the row before."""
        out, first, mean = [], None, None
        for r in range(N + 1):
            if r == N or not there[r]:
                if first is not None:
                    out.append((first, r - 1, mean))
                first = None
                continue
            d = means[r]
            if first is not None:
                apart = abs(mean[0] - d[0])
                together = limit > apart
                if angle is not None:
                    a, b = _norm(means[r - 1]), _norm(d)
                    together = apart <= limit
                    if a > self.far and b > self.far:
                        p = means[r - 1]
                        together &= not angle > ((p[0] * d[0] + F(0)) + d[1] * p[1]) / a / b
                if together:
                    k = r - first
                    part = 1. / (k + 1)
                    mean = tuple(F(float(F(k) * m + v) * part) for m, v in zip(mean, d))
                    continue
                out.append((first, r - 1, mean))
            first, mean = r, tuple(d)
        return out

    def _of_winners(self, limit, angle=None):
        there = [w is not None for w in self.winners]
        return self._runs(self._means([w and w.d for w in self.winners]), there, limit, angle)

    def _of_final(self, limit):
        """UpdateAvePtDis(0), UpdateDisRegions"""
        self.mean = self._means([f and f[1] for f in self.final])
        return self._runs(self.mean, [f is not None and not x for f, x in zip(self.final, self.failed)], limit)

    # candidates that fit the neighbours

    def _follow(self, r, d):
        """FindFriendMatch: the candidate of row r that fits the move d best"""
        wide, size, found = F(5.926) / self.deg, _norm(d), []
        for m in self.possible[r]:
            n = _norm(m.d)
            same = (((m.d[0] * d[0]) + F(0)) + m.d[1] * d[1]) / size / n if size > F(1e-8) and n > F(1e-8) else F(.87)
            near = F(1) - abs(size - n) / wide
            if self.far <= size or F(1) - (F(.8889) / self.deg) / wide <= near:
                a, b = (F(0), F(1)) if self.far > size else (F(.5), F(.5))
                found.append(m.ranked((same * a + near * b) * F(.3) + F(.7) * m.rank))
        return best(found) if found else None

    def _next(self, last, r):
        """FindFriendMatch: the candidate of row r that carries on from the match `last` of a neighbouring row"""
        wide, size, tiny, found, small = F(5.926) / self.deg, _norm(last.d), F(.926) / self.deg, [], False
        for m in self.possible[r]:
            n = _norm(m.d)
            if tiny > size or tiny > n:
                same, ok, small = F(.87), True, True
            elif small:
                same, ok = F(0), True
            else:
                same = F(.87)
                if float(size) > 1e-8 and float(n) > 1e-8:
                    same = (((last.d[0] * m.d[0]) + F(0)) + last.d[1] * m.d[1]) / size / n
                ok = self.angle <= same
            dx, dy = float(m.d[0] - last.d[0]), float(m.d[1] - last.d[1])
            near = F(1. - np.sqrt(dx * dx + 0. + dy * dy) / float(wide))
            if ok and F(1) - (F(2.963) / self.deg) / wide <= near and (F(1) - (F(1.185) / self.deg) / wide <= near or not small):
                found.append(m.ranked((same * F(.5) + near * F(.5)) * F(.3) + F(.7) * m.rank))
        return best(found) if found else None

    def _chain(self, r, start, lo, hi):
        """The rows a match can be carried on to, both ways"""
        chain = [(r, start)]
        for way in (range(r + 1, hi + 1), range(r - 1, lo - 1, -1)):
            last = start
            for k in way:
                if not self.possible[k]:
                    break
                last = self._next(last, k)
                if last is None:
                    break
                chain.append((k, last))
        return chain

    @staticmethod
    def _rate(chain):
        """All matches of a chain share one rank: how long it is and how good on average"""
        total, n = F(0), len(chain)
        for _, m in chain:
            total = total + m.rank
        rank = F(n) / F(N) * F(.5) + total / F(n) * F(.5)
        return [(r, m.ranked(rank)) for r, m in chain]

    # the first frame

    def _drop_short(self, regions):
        for a, b, _ in regions:
            if b - a <= 1:
                self.winners[a:b + 1] = [None] * (b - a + 1)

    def _filter_regions(self):
        limit = self.apart
        self._drop_short(self._of_winners(limit))
        self._drop_short(self._of_winners(limit, self.angle))
        self.failed |= [w is None for w in self.winners]
        return self._of_winners(limit)

    def _expand(self, regions):
        """ExpandDisparityRegions: replace every region by the longest chain that covers it"""
        chosen, winners = [], [[] for _ in range(N)]
        for a, b, _ in regions:
            chains = [self._chain(r, self.winners[r], 0, N - 1) for r in range(a, b + 1, 2 if b - a > 9 else 1)]
            pick = None
            for c in chains:
                rows = [r for r, _ in c]
                if min(rows) <= a and max(rows) >= b and (pick is None or len(c) > len(pick)):
                    pick = c
            if pick:
                pick = self._rate(pick)
            else:
                rows = [[] for _ in range(N)]
                for c in chains:
                    for r, m in self._rate(c):
                        rows[r].append(m)
                pick = [(r, _first_best(m)) for r, m in enumerate(rows) if m]
            chosen.append(pick)
            for r, m in pick:
                winners[r].append(m)
        self.winners = [best(m) if m else None for m in winners]
        self._settle(chosen)

    def _settle(self, chains):
        """ProcessOverlapDisparityRegion: where two chains claim the same rows but move differently, the better stretch wins"""
        votes = [[] for _ in range(N)]
        spans = [(min(r for r, _ in c), max(r for r, _ in c)) for c in chains]
        for i in range(len(chains)):
            for j in range(i + 1, len(chains)):
                (a0, a1), (b0, b1) = spans[i], spans[j]
                if a0 >= b1 or a1 <= b0:
                    continue
                lo, hi = sorted((a0, a1, b0, b1))[1:3]
                one, two = ({r: m for r, m in chains[k] if lo <= r <= hi} for k in (i, j))
                dx = lambda s, r: s[r].d[0] if r in s else F(0)
                parts = []
                for r in range(lo, hi + 1):
                    if abs(dx(one, r) - dx(two, r)) <= F(1.4815) / self.deg:
                        continue
                    if parts and parts[-1][1] == r - 1:
                        parts[-1][1] = r
                    else:
                        parts.append([r, r])
                joined = []
                for p in parts:
                    if joined and p[0] - joined[-1][1] <= 2:
                        joined[-1][1] = p[1]
                    else:
                        joined.append(p)
                for a, b in joined:
                    if b - a <= 1:
                        continue
                    rate = []
                    for s in (one, two):
                        total, n = F(0), 0
                        for r in range(a, b + 1):
                            if r in s:
                                n += 1
                                total = (F(s[r].rect[2]) / F(self.cols) * F(.8) + F(.2) * s[r].score) + total
                        rate.append(total / F(n) if n else F(np.nan))
                    for r in range(a, b + 1):
                        m = (one if rate[0] > rate[1] else two).get(r)
                        if m:
                            votes[r].append(m.ranked(rate[0]))          # the first chain's rate either way
        for r, v in enumerate(votes):
            if v:
                self.winners[r] = _first_best(v)

    def _start(self):
        self.failed[:] = False
        self.failed[self.excluded] = True
        self.winners = [best(m) if m else None for m in self.possible]
        self._expand(self._filter_regions())
        self._filter_regions()
        self.failed[:] = False
        self.failed[self.excluded] = True
        for r, w in enumerate(self.winners):
            if self.failed[r]:
                continue
            self.final[r] = self.status[r] = None
            if w is None:
                self.failed[r] = True
            else:
                self._renew(r, w)
        self.mean = self._means([f and f[1] for f in self.final])

    def _renew(self, r, w):
        if self.status[r] is None:
            self.status[r], self.failed[r] = [], False
        self.final[r] = w.score, w.d, w.rect
        self._push(r, 2, w.score)

    # the later frames

    def _find_still(self):
        """DetectStaticRegion: rows followed without a break and with a steady likeness for the whole history"""
        self.still[:] = False
        for r, s in enumerate(self.status):
            if not s or len(s) < HISTORY:
                continue
            change = F(0)
            for a, b in zip(s[1:], s[2:]):
                change = change + abs(b[1] - a[1])
            self.still[r] = sum(k == 1 for k, _ in s) >= int(HISTORY * .9) and not change / F(len(s)) > F(.03)
        for a, b in _spans(self.still, end=False):
            if b - a < 3:
                self.still[a:b + 1] = False

    def _check(self, left, right):
        """CheckImage: does every row's match still hold in this frame?"""
        lost = np.zeros(N, bool)
        for r, s in enumerate(self.status):
            n = 0
            for kind, _ in reversed(s or []):
                if kind not in (0, 3):
                    break
                n += kind == 3
            lost[r] = n > 2
        for a, b in _spans(lost, end=False):
            if b - a >= 2:
                for r in range(a, b + 1):
                    self._clear(r)
        for r, f in enumerate(self.final):
            if f is None:
                continue
            (x, y, w, h), to = _keep_inside(f[2], f[1], self.cols, self.rows)
            v = likeness(left[y:y + h, x:x + w], right[to[1]:to[1] + h, to[0]:to[0] + w])
            self.final[r] = v, f[1], (x, y, w, h)
            self._push(r, int(v > F(.8)), v)

    def _stale(self):
        """UpdateReCalcRowRange: runs of rows to match again, each with the moves of the regions around it"""
        again = np.zeros(N, bool)
        for r, s in enumerate(self.status):
            need = 3 if self.still[r] else 1
            again[r] = s is not None and len(s) >= need and all(k == 0 for k, _ in s[-need:])
        if self.frame_no % PERIOD == 0:
            again |= ~self.still
        again[self.excluded] = False
        regions, out = self._of_final(F(1.4815) / self.deg), []
        for a, b in _spans(again):
            hints = []
            for ra, rb, d in regions:
                if a <= rb and b >= ra:
                    if a > ra and b > rb:
                        at = a
                    elif b < rb and a < ra:
                        at = b
                    elif b > rb and a < ra:
                        at = (ra + rb) // 2
                    else:
                        at = (a + b) // 2
                    hints.append((d, at))
                if b == ra - 1:
                    hints.append((d, b))
                if a == rb + 1:
                    hints.append((d, a))
            out.append((a, b, hints))
        return out

    def _rematch(self, stale):
        """ReMatchImage, FilterMatchesForReMatch"""
        self.winners = [None if f is None else Match(f[2], f[1], f[0], F(2)) for f in self.final]
        kind, votes = [None] * N, [[] for _ in range(N)]
        for a, b, _ in stale:
            for r in range(a, b + 1):
                kind[r] = 3
                self.winners[r] = best(self.possible[r]) if self.possible[r] else None
        for a, b, hints in stale:
            if b - a <= 1:
                continue
            starts = [(r, self.winners[r]) for r in range(a, b + 1)] + [(r, self._follow(r, d)) for d, r in hints]
            for r, m in starts:
                chain = self._chain(r, m, a, b) if m else []
                if len(chain) > 2:
                    for k, c in self._rate(chain):
                        votes[k].append(c)
        for a, b, hints in stale:
            if b - a <= 1:
                for r in range(a, b + 1):
                    votes[r] = [m for m in (self._follow(r, d) for d, _ in hints) if m]
        for r, v in enumerate(votes):
            if v:
                self.winners[r], kind[r] = best(v), 2
        for a, b, _ in self._of_winners(F(1.4815) / self.deg, self.angle):
            if b - a + 1 < self.shortest:
                for r in range(a, b + 1):
                    if kind[r]:
                        self.winners[r], kind[r] = None, 3
        for r, k in enumerate(kind):
            if k == 2:
                self._renew(r, self.winners[r])
            elif k == 3 and self.status[r] is not None:
                self._push(r, 3, self.final[r][0])
        for a, b, _ in self._of_final(F(5.926) / self.deg):
            if b - a + 1 < self.shortest:
                for r in range(a, b + 1):
                    self._clear(r)

    # the flow

    def _flow(self):
        """UpdateFlowMapAveForMergedPtdis2: the moves of this frame and the last averaged, on a grid ten times coarser"""
        now, before = (self.mean, self.failed.copy()), self.before or (self.mean, self.failed.copy())
        out, half, one = np.zeros((self.rows // 10, COLS // 10, 2), F), F(.5), F(1)
        for k in range(1, N + 1):
            i, j = k - 1, k % N
            y0, y1 = F(k * self.stride) / F(10), F((self.rows if k == N else k * self.stride) + self.stride) / F(10)
            if before[1][i] and before[1][j] and now[1][i] and now[1][j]:
                continue
            ends = []
            for d, failed in (before, now):
                a, b = d[i], d[j]
                a = b if failed[i] else a
                ends.append((a, a if failed[j] else b))
            (p, q), (a, b) = ends
            for y in range(int(y0), self.rows):
                if not y1 > F(y):
                    break
                u = (F(y) - y0) / (y1 - y0) - half
                t = min(max(u + u + half, F(0)), one)
                out[y % len(out), 1:5] = (p * (one - t) + q * t) * half + (t * b + (one - t) * a) * half
        self.before = now
        return cv2.resize(out, (COLS, self.rows), interpolation=cv2.INTER_LINEAR)

    def __call__(self, left, right):
        """The flows left to right and right to left between the two strips"""
        plain = left
        if self.blur:
            left, right = (cv2.GaussianBlur(a, (5, 5), 1) for a in (left, right))
        self.coarse = [None] * N
        marks = self._textured(left, plain)
        texture = [[int(np.count_nonzero(marks[y:y + h, x:x + w])) for x, y, w, h in b] for b in self.blocks]
        if self.frame_no == 0:
            self.possible = self._match(left, right, range(N), texture)
            self._start()
        else:
            self._find_still()
            self._check(left, right)
            stale = self.stale = self._stale()
            rows = [r for a, b, _ in stale for r in range(a, b + 1)]
            self.possible = self._match(left, right, rows, texture)
            self._rematch(stale)
        flow = self._flow()
        self.frame_no += 1
        self.last = dict(marks=marks, texture=texture)                       # for the tests
        return flow, -flow


def _first_best(matches):
    top, at = F(0), 0
    for i, m in enumerate(matches):
        if m.rank > top:
            top, at = m.rank, i
    return matches[at]


def _spans(flags, end=True):
    """Runs of set flags as (first, last); without `end` a run that reaches the last row is left out"""
    out, first = [], None
    for r in range(len(flags) + 1):
        on = r < len(flags) and flags[r]
        if on and first is None:
            first = r
        elif not on and first is not None:
            if end or r < len(flags):
                out.append((first, r - 1))
            first = None
    return out


def usable(left, right, stride, h):
    """InitNoBlackArea, InitNoBlackAreaUsingMask: how far to the right the left lens has a picture, and from where on the right lens has, for every row of blocks"""
    ends = []
    for m, back in ((left, True), (right, False)):
        m = cv2.resize(m, None, fx=.5, fy=.5, interpolation=cv2.INTER_LINEAR)
        w = m.shape[1]
        if m.ndim == 2:
            good = m == 0
            ends.append(np.where(good.any(1), w - 1 - good[:, ::-1].argmax(1) if back else good.argmax(1), 0))
            continue
        good = (np.abs(np.diff(m, axis=1)) < .1).all(2)                     # between columns c and c + 1
        here = m[:, 1:] if back else m[:, :-1]
        good &= ((here > F(1e-8)) & (F(1) - here > F(.001))).all(2)
        if back:
            good[:, 0] = False
            ends.append(np.where(good.any(1), w - 1 - good[:, ::-1].argmax(1), 0))
        else:
            ends.append(np.where(good.any(1), good.argmax(1), 0))
    rows = [(r * stride // 2, (r * stride + h) // 2) for r in range(N)]
    return [int(ends[0][a:b].min()) * 2 + 1 for a, b in rows], [int(ends[1][a:b].max()) * 2 for a, b in rows]


def belt(kind):
    """Columns of the strip that are looked at: 15 or 8 degrees in the middle behind a lens guard or dive case, else all"""
    if not optflow.margin(kind):
        return slice(0, COLS)
    n = int(F(ROWS) * (F(15 if kind in optflow.WHOLE else 8) / F(400)))
    return slice((COLS - n) // 2, (COLS - n) // 2 + n)


class Seam(optflow.Seam):
    """The stitch of one clip, as optflow.Seam with this flow"""
    skip = 8

    def __init__(self, lenses, camera, maps, size=(200, 100), photo=False, shell=False):
        super().__init__(lenses, camera, maps, size, photo, shell)
        glass = optflow.margin(lenses[0].type) > 0
        self.cols = belt(lenses[0].type)
        lines = [optflow.lens_strip(m[..., :2], at, i == 0)[:, self.cols] for i, (m, at) in enumerate(zip(maps, self.to_sphere))]
        self.dynamic = Dynamic(lines, glass or camera != "X6", **dict(farthest=np.inf, angle=.87, across=3) if glass else {})

    def _flows(self, lines, strips):
        self.last = dict(strips=strips)
        return self.dynamic(*strips)[::-1]
