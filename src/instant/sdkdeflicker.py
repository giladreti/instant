"""The SDK's deflicker (`bcv::DeflickerCpu::Deflick3`): every frame is averaged with the one before and the one after, moved onto it.
The motion comes from a network, sdknet.Motion, which sees the frames with the flicker already averaged out over four of them. All but the
network is here. When it acts is in deflicker.py. See docs/sdk/deflicker.md."""
import collections
import contextlib
import itertools

import cv2
import numpy as np
from numba import njit, prange

from . import deflicker, detour

F = np.float32
SMALL, TINY = (960, 544), (120, 68)            # width and height of what the network sees, and of what the first motion is found in
APART = 3                                      # frames between two that the first motion is found in
LOW, HIGH = F(.2), F(1)                        # motion that counts in full, and that no longer counts, in pixels of the small picture
BINS, PER_PIXEL = 200, 40                      # the motions counted, twentieths of |x| + |y|, and how many make one step of `_trust`
_eight = np.rint(np.arange(65536, dtype=F) * F(255 / 65535)).astype(np.uint8)

Frame = collections.namedtuple("Frame", "planes small tiny others")      # others: what other frames show at this time, with weights


@njit(cache=True)
def _filled(at, x, y, w, h):
    """The mean of the nearest known places left, right, above and below, by distance; whether they do not say more than nothing"""
    if x <= 0 or x >= w - 1 or y <= 0 or y >= h - 1:
        return F(0), F(0), True
    a, b, c, d = x, x, y, y
    while a > 0 and not at[y, a, 0] >= 0:
        a -= 1
    while b < w - 1 and not at[y, b, 0] >= 0:
        b += 1
    while c > 0 and not at[c, x, 0] >= 0:
        c -= 1
    while d < h - 1 and not at[d, x, 0] >= 0:
        d += 1
    if a == 0 or b == w - 1 or c == 0 or d == h - 1:
        return F(0), F(0), True
    s = F(x - a) / F(b - a)
    t = F(y - c) / F(d - c)
    if s + t < F(1e-6):
        return F(0), F(0), False
    v = [((at[y, a, k] * (F(1) - s) + at[y, b, k] * s) * t + (at[c, x, k] * (F(1) - t) + at[d, x, k] * t) * s) / (s + t) for k in (0, 1)]
    return v[0], v[1], False


@njit(cache=True)
def _back(flow, part):
    """Where each place of a frame in between comes from, and whether that is known. part: how much of the flow has passed by then"""
    h, w = flow.shape[:2]
    at, known = np.full((h, w, 2), F(-1)), np.ones((h, w), np.uint8)
    for y in range(h):
        for x in range(w):
            i, j = int(np.float64(flow[y, x, 0] * part + F(x)) + .5), int(np.float64(flow[y, x, 1] * part + F(y)) + .5)
            if 0 <= i < w and 0 <= j < h:
                at[j, i, 0], at[j, i, 1] = x, y
    for r in range(h + 1):                                               # from the middle outwards; filled places count as known
        y = h // 2 - r if r <= h // 2 else r - 1
        for c in range(w + 1):
            x = w // 2 - c if c <= w // 2 else c - 1
            if at[y, x, 0] < 0:
                at[y, x, 0], at[y, x, 1], lost = _filled(at, x, y, w, h)
                if lost:
                    known[y, x] = 0
    return at, known


def between(first, last):
    """What `first` shows at the times of the frames between it and `last`, with weights"""
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setVariationalRefinementEpsilon(.001)                            # its fixed value in the SDK's OpenCV, 4.7
    flow = cv2.resize(dis.calc(first.tiny, last.tiny, None), SMALL)
    out = []
    for k in range(1, APART):
        at, known = _back(flow, F(1 / (TINY[0] / SMALL[0] / (k / APART))))
        known = cv2.erode(known, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))).astype(F)
        out.append((cv2.remap(first.small, at, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101), cv2.blur(known, (7, 7))))
    return out


@njit(cache=True, parallel=True)
def _merged(own, others, weights):
    out, top = np.empty_like(own), np.iinfo(own.dtype).max
    for y in prange(own.shape[0]):
        for x in range(own.shape[1]):
            total, value = F(1), F(own[y, x])                            # added in the SDK's order, for the rounding
            for k in range(len(others)):
                total, value = total + weights[k][y, x], value + F(others[k][y, x]) * weights[k][y, x]
            out[y, x] = min(max(np.rint(value / total), 0), top)
    return out


def merged(own, others, weights):
    return _merged(own, tuple(others), tuple(weights))


def small(y):
    y = cv2.resize(y, SMALL, interpolation=cv2.INTER_AREA)
    return _eight[y] if y.dtype == np.uint16 else y


def _trust(motion):
    """How far two frames can be averaged: less where all of the picture moves, by the mean of the tenth of it that moves most"""
    count = np.bincount(np.minimum(motion * F(20), F(BINS)).astype(np.int64).ravel(), minlength=BINS + 1)[BINS - 1::-1]
    n = min(int(np.searchsorted(np.cumsum(count), int(F(motion.shape[0]) * F(.1) * F(motion.shape[1])), "right")) + 1, BINS)
    if not count[:n].sum():
        return F(0)
    mean = F((count[:n] * np.arange(BINS - 1, BINS - 1 - n, -1)).sum()) / F(PER_PIXEL) / F(count[:n].sum())
    if mean < 1.5:
        return F(1)
    if mean < 2.5:
        return F(1) - (mean - F(1.5)) * F(.5)
    if mean < 3.5:
        return F(.5) - (mean - F(2.5)) * F(.35)
    return F(.15) - (mean - F(3.5)) * F(.15) * F(.5) if mean < 5.5 else F(0)


def weight(flow):
    """How much a moved frame counts, by the motion that is left"""
    motion = np.abs(flow[..., 0]) + np.abs(flow[..., 1])
    w = np.where(motion < LOW, F(1), np.where(motion < HIGH, F(1) - (motion - LOW) / (HIGH - LOW), F(0)))
    return cv2.blur(cv2.erode(w, np.ones((5, 5), np.uint8)), (5, 5)) * _trust(motion)


def _moved(planes, flow):
    out = []
    for p in planes:
        h, w = p.shape
        if not out or p.shape != out[-1].shape:                          # u and v have the same map
            at = cv2.resize(flow * np.array([F(w) / F(flow.shape[1]), F(h) / F(flow.shape[0])], F), (w, h))
            at[..., 0] += np.arange(w, dtype=F)
            at[..., 1] += np.arange(h, dtype=F)[:, None]
        out.append(cv2.remap(p, at, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
    return out


def average(network, own, others):
    """own, others: (planes, small picture without flicker) of a frame and its neighbours -> the planes of the frame without flicker"""
    planes, steady = own
    moved = [_moved(p, network(steady, s)) for p, s in others]
    seen = small(planes[0])
    weights = [weight(network(seen, small(m[0]))) for m in moved]
    colour = [cv2.resize(w, planes[1].shape[::-1]) for w in weights]
    light = [cv2.resize(w, planes[0].shape[::-1]) for w in colour]        # so, by way of the colours' size
    return [merged(planes[i], [m[i] for m in moved], colour if i else light) for i in range(3)]


def filtered(network, pictures):
    """Pictures, each as three planes, without flicker. There must be more than three, as in the SDK"""
    waiting, steady = collections.deque(), collections.deque()           # steady: (planes, small picture without flicker), at most 3
    begun = False

    def next_():
        f = waiting.popleft()
        steady.append((f.planes, merged(f.small, *zip(*f.others)) if f.others else f.small))
        if len(steady) == 3:
            yield average(network, steady[1], [steady[0], steady[2]])
            steady.popleft()

    for p in pictures:
        s = small(p[0])
        waiting.append(Frame(p, s, cv2.resize(s, TINY, interpolation=cv2.INTER_AREA), []))
        if len(waiting) > APART:
            for f, other in zip(list(waiting)[1:], between(waiting[0], waiting[APART])):
                f.others.append(other)
            yield from next_()
            if len(steady) == 2 and not begun:
                begun = True
                yield average(network, steady[0], [steady[1]])
    while waiting:
        yield from next_()
        if len(steady) == 2 and not begun:                               # four frames in all: the SDK gives the second in place of the first
            begun = True
            yield average(network, steady[1], [steady[0]])
    if len(steady) == 2:
        yield average(network, steady[1], [steady[0]])


def step(clip, start, count, network):
    """The filter as a step of a video export, see detour; None where the camera noted no flicker. network: makes a sdknet.Motion"""
    on = deflicker.frames(clip, start, count)
    for flickers, run in itertools.groupby(on):
        if flickers and (n := len(list(run))) <= APART:
            raise ValueError(f"the SDK's deflicker needs {APART + 1} frames in a row where the camera noted flicker, here are {n}")

    def pictures(given):
        """Takes and gives pictures in YUV as kernels/export.cl lays them out"""
        with contextlib.closing(network()) as motion:
            last = None
            for flickers, run in itertools.groupby(zip(on, given), lambda p: p[0]):
                run = (p for _, p in run)
                if last is not None:                                     # the SDK loses the first frame after the flicker, so the one before stays
                    next(run)
                    yield last
                for last in map(_picture, filtered(motion, map(_planes, run))) if flickers else run:
                    yield last
                last = last if flickers else None
    return detour.OnCpu(pictures) if any(on) else None


def _planes(a):
    h, w = a.shape[0] * 2 // 3, a.shape[1]
    return [np.ascontiguousarray(p) for p in (a[:h], a[h:, :w // 2], a[h:, w // 2:])]


def _picture(p):
    return np.vstack([p[0], np.hstack(p[1:])])
