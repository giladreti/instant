"""The SDK's block motion search (bcv::BlockFlow), used by the video denoiser: MVTools' hierarchical search with 16x16 blocks,
whole pixels and no overlap. See docs/sdk/denoise.md."""
import ctypes
import functools
import platform

import numpy as np
from llvmlite import ir
from numba import njit, types
from numba.core import cgutils
from numba.extending import intrinsic

from . import native

BLOCK = 16
LEVEL_PARAM = 2                                # largest square searched around the best guess on the coarse levels
NEW, ZERO = 50, 50                             # what a new vector and the zero vector cost, in 1/256 of the difference
BAD, BAD_RANGE = 40000, 24
SPLITS = 7                                     # how often TBB's auto_partitioner halves a range on one core
HEX = np.array([(-1, -2), (-2, 0), (-1, 2), (1, 2), (2, 0), (1, -2), (-1, -2), (-2, 0)])
HEX4 = np.array([(-4, 2), (-4, 1), (-4, 0), (-4, -1), (-4, -2), (4, -2), (4, -1), (4, 0), (4, 1), (4, 2), (2, 3), (0, 4), (-2, 3), (-2, -3), (0, -4), (2, -3)])


@njit(cache=True, nogil=True)
def _smaller(a):
    """Half the rows, then half the columns, of a picture with an even number of both"""
    h, w = a.shape[0] // 2, a.shape[1] // 2
    out, row = np.empty((h, w), np.uint8), np.empty(2 * w, np.int32)
    for y in range(h):
        j = 2 * y
        if 0 < y < h - 1:
            for x in range(2 * w):
                row[x] = (np.int32(a[j - 1, x]) + 3 * np.int32(a[j, x]) + 3 * np.int32(a[j + 1, x]) + np.int32(a[j + 2, x]) + 4) >> 3
        else:
            for x in range(2 * w):
                row[x] = (np.int32(a[j, x]) + np.int32(a[j + 1, x]) + 1) >> 1
        out[y, 0], out[y, w - 1] = (row[0] + row[1] + 1) >> 1, (row[2 * w - 2] + row[2 * w - 1] + 1) >> 1
        for x in range(1, w - 1):
            i = 2 * x
            out[y, x] = (row[i - 1] + 3 * row[i] + 3 * row[i + 1] + row[i + 2] + 4) >> 3
    return out


def levels(w, h):
    n = 0
    while (w >> n) >= BLOCK and (h >> n) >= BLOCK:
        n += 1
    return n


def pyramid(gray):
    """The picture and its halvings, down to a single block"""
    out = [np.ascontiguousarray(gray)]             # _sad counts on it
    for _ in range(1, levels(gray.shape[1] // BLOCK * BLOCK, gray.shape[0] // BLOCK * BLOCK)):
        h, w = (n // 2 for n in out[-1].shape)
        out.append(_smaller(np.ascontiguousarray(out[-1][:2 * h, :2 * w])))
    return out


def _row(module, builder, p, q):
    """Sum of absolute differences of 16 bytes"""
    if platform.machine() in ("x86_64", "AMD64"):          # one instruction for it, which LLVM does not always find by itself
        few, half = p.type, ir.VectorType(ir.IntType(64), 2)
        two = builder.call(cgutils.get_or_insert_function(module, ir.FunctionType(half, [few, few]), "llvm.x86.sse2.psad.bw"), [p, q])
        return builder.add(*(builder.extract_element(two, ir.Constant(ir.IntType(32), i)) for i in (0, 1)))
    wide = ir.VectorType(ir.IntType(32), 16)
    p, q = builder.zext(p, wide), builder.zext(q, wide)
    d = builder.select(builder.icmp_signed("<", p, q), builder.sub(q, p), builder.sub(p, q))
    add = cgutils.get_or_insert_function(module, ir.FunctionType(ir.IntType(32), [wide]), "llvm.vector.reduce.add.v16i32")
    return builder.zext(builder.call(add, [d]), ir.IntType(64))


@intrinsic
def _rows(typing, a, b, w):
    """The same of four rows at two addresses in pictures w wide. Written for LLVM, as numba makes slow loops of it"""
    def code(context, builder, signature, args):
        (a, b, w), few, total = args, ir.VectorType(ir.IntType(8), 16), ir.Constant(ir.IntType(64), 0)
        for _ in range(4):
            total = builder.add(total, _row(builder.module, builder, *(builder.load(builder.inttoptr(v, few.as_pointer()), align=1) for v in (a, b))))
            a, b = builder.add(a, w), builder.add(b, w)
        return total
    return types.int64(types.uintp, types.uintp, types.uintp), code


# `at` is a block: the addresses of the two pictures, their width and height, and the block's x and y. Numbers and not arrays, as numba
# counts the references to an array at every call, and the threads would wait for each other's counts.

@njit(cache=True, nogil=True)
def _sad(at, vx, vy, enough=1 << 30):
    """Sum of absolute differences of two blocks; if it reaches `enough`, some number from there up"""
    a, b, w, _, x, y = at
    s, p, q = 0, a + y * w + x, b + (y + vy) * w + x + vx
    for j in range(0, BLOCK, 4):
        s += _rows(np.uintp(p + j * w), np.uintp(q + j * w), np.uintp(w))
        if s >= enough:
            break
    return s


@njit(cache=True, nogil=True)
def _check(at, vx, vy, best, new):
    """Take the vector if it costs less. best: x, y, difference, cost"""
    _, _, w, h, x, y = at
    if not (-x <= vx < w - x - BLOCK and -y <= vy < h - y - BLOCK):
        return False
    s = best[2] if vx == best[0] and vy == best[1] else _sad(at, vx, vy, best[3])
    cost = s + (new * s >> 8)
    if cost < best[3]:
        best[0], best[1], best[2], best[3] = vx, vy, s, cost
        return True
    return False


@njit(cache=True, nogil=True)
def _square(at, r, cx, cy, best):
    for i in range(1 - r, r):
        _check(at, cx + i, cy - r, best, NEW)
        _check(at, cx + i, cy + r, best, NEW)
    for j in range(1 - r, r):
        _check(at, cx - r, cy + j, best, NEW)
        _check(at, cx + r, cy + j, best, NEW)
    for i, j in ((-r, -r), (-r, r), (r, -r), (r, r)):
        _check(at, cx + i, cy + j, best, NEW)


@njit(cache=True, nogil=True)
def _hexagon(at, reach, best):
    _, _, w, h, x, y = at
    cx, cy = best[0], best[1]
    if reach > 1:
        side = -2
        for d in range(6):
            if _check(at, cx + HEX[d + 1, 0], cy + HEX[d + 1, 1], best, NEW):
                side = d
        if side != -2:
            cx, cy = cx + HEX[side + 1, 0], cy + HEX[side + 1, 1]
            for _ in range(1, reach // 2):
                if not (-x <= cx < w - x - BLOCK and -y <= cy < h - y - BLOCK):
                    break
                turn, side = side % 6, -2
                for k in range(3):
                    if _check(at, cx + HEX[turn + k, 0], cy + HEX[turn + k, 1], best, NEW):
                        side = turn - 1 + k
                if side == -2:
                    break
                cx, cy = cx + HEX[side + 1, 0], cy + HEX[side + 1, 1]
        best[0], best[1] = cx, cy
    _square(at, 1, cx, cy, best)


@njit(cache=True, nogil=True)
def _wide(at, best):
    """x264's uneven multi-hexagon search around the zero vector, for blocks that match badly"""
    for i in range(1, BAD_RANGE, 2):
        _check(at, -i, 0, best, NEW)
        _check(at, i, 0, best, NEW)
    for i in range(1, BAD_RANGE, 2):
        _check(at, 0, i, best, NEW)                # only downwards, as the SDK does
    for i in range(1, BAD_RANGE // 4 + 1):
        for k in range(16):
            _check(at, HEX4[k, 0] * i, HEX4[k, 1] * i, best, NEW)
    _hexagon(at, BAD_RANGE, best)


@njit(cache=True, nogil=True)
def _clip(v, x, y, w, h):
    return min(max(v[0], -x), w - x - BLOCK), min(max(v[1], -y), h - y - BLOCK), v[2]


@njit(cache=True, nogil=True)
def _median(a, b, c):
    return max(min(a, b), min(max(a, b), c))


@functools.cache
def _tiles(rows, cols):
    """The order in which TBB hands out the blocks on one core: ranges halved down to 4 rows by 8 columns, but only SPLITS times"""
    out = []

    def split(r, c, left):
        (r0, r1), (c0, c1) = r, c
        if not left or r1 - r0 <= 4 and c1 - c0 <= 8:
            return out.append((r0, r1, c0, c1))
        if (c1 - c0) * 4 > (r1 - r0) * 8:
            m = c0 + (c1 - c0) // 2
            split(r, (c0, m), left - 1), split(r, (m, c1), left - 1)
        else:
            m = r0 + (r1 - r0) // 2
            split((r0, m), c, left - 1), split((m, r1), c, left - 1)
    split((0, rows), (0, cols), SPLITS)
    return np.array(out)


@njit(cache=True, nogil=True)
def _search(a, b, v, tiles, top, bottom, glob, bad):
    """Improve the vectors v (rows, columns, 3: x, y, difference) of a level in place. The order matters: neighbours done already are guesses."""
    h, w = a.shape
    rows, cols = v.shape[:2]
    pa, pb = a.ctypes.data, b.ctypes.data
    count = 0
    guess, best = np.zeros((4, 3), np.int64), np.zeros(4, np.int64)
    zero = (0, 0, 0)
    for t in range(len(tiles)):
        for by in range(tiles[t, 0], tiles[t, 1]):
            for bx in range(tiles[t, 2], tiles[t, 3]):
                x, y = bx * BLOCK, by * BLOCK
                at = pa, pb, w, h, x, y
                own = _clip(v[by, bx], x, y, w, h)
                guess[1] = _clip(v[by, bx - 1], x, y, w, h) if bx else zero
                guess[2] = _clip(v[by - 1, bx], x, y, w, h) if by else zero
                corner = by + 1 if by < rows - 1 and not top else by - 1        # below is a guess from the level before
                guess[3] = _clip(v[corner, bx + 1], x, y, w, h) if corner >= 0 and bx < cols - 1 else zero
                if by:
                    for k in range(2):
                        guess[0, k] = _median(guess[1, k], guess[2, k], guess[3, k])
                    guess[0, 2] = max(guess[1, 2], guess[2, 2], guess[3, 2])
                else:
                    guess[0] = guess[1]
                if top:
                    own = (guess[0, 0], guess[0, 1], guess[0, 2])
                s = _sad(at, 0, 0)
                best[:] = 0, 0, s, s + (ZERO * s >> 8)
                for g in (_clip(glob, x, y, w, h), own):
                    s = best[2] if g[0] == best[0] and g[1] == best[1] else _sad(at, g[0], g[1])
                    if s < best[3]:
                        best[:] = g[0], g[1], s, s
                for k in range(4):
                    _check(at, guess[k, 0], guess[k, 1], best, 0)
                if bottom:
                    _hexagon(at, 1, best)
                else:
                    cx, cy = best[0], best[1]
                    for r in range(1, LEVEL_PARAM + 1):
                        _square(at, r, cx, cy, best)
                if by * cols + bx > 1 and best[2] > bad + bad * count // 16:
                    count += 1
                    _wide(at, best)
                v[by, bx] = best[:3]


def _in_c(a, b, v, tiles, top, bottom, glob, bad):
    """_search by search.c, or without it"""
    c = native.library("search")
    if not c:
        return _search(a, b, v, tiles, top, bottom, glob, bad)
    at, n = lambda x: ctypes.c_void_p(x.ctypes.data), ctypes.c_int64
    glob, tiles = np.array(glob, np.int64), np.ascontiguousarray(tiles, np.int64)
    c.search(at(a), at(b), n(a.shape[1]), n(a.shape[0]), at(v), n(v.shape[0]), n(v.shape[1]), at(tiles), n(len(tiles)), int(top), int(bottom), at(glob), n(bad))


def _global(v):
    """Twice the usual vector: the mean of those near the commonest"""
    v = v.reshape(-1, 3)[:, :2]
    mode = []
    for k in range(2):
        low = v[:, k].min()
        mode.append(low + np.argmax(np.bincount(v[:, k] - low)))
    near = v[(np.abs(v - mode) <= 5).all(1)]
    if not len(near):
        return 2 * int(mode[0]), 2 * int(mode[1]), 0
    return *(int(2 * int(s) / len(near)) for s in near.sum(0)), 0


@njit(cache=True, nogil=True)
def _finer(v, rows, cols):
    """The guesses for the next level: 9:3:3:1 of the four nearest vectors"""
    r, c = v.shape[:2]
    out = np.empty((rows, cols, 3), np.int64)
    other = lambda i, n: i // 2 if i == 0 or i >= 2 * n - 1 else i // 2 - 1 + 2 * (i % 2)
    for y in range(rows):
        i = min(y, 2 * r - 1)
        for x in range(cols):
            j = min(x, 2 * c - 1)
            for k in range(3):
                s = 9 * v[i // 2, j // 2, k] + 3 * v[i // 2, other(j, c), k] + 3 * v[other(i, r), j // 2, k] + v[other(i, r), other(j, c), k]
                out[y, x, k] = s >> 3 if k < 2 else s + 8 >> 4
    return out


def flow(cur, ref, bad=BAD):
    """Vectors (rows, columns, 3: x, y, difference) from the blocks of one pyramid to where they are found in the other"""
    v, glob = None, (0, 0, 0)
    for i in reversed(range(len(cur))):
        rows, cols = (n // BLOCK for n in cur[i].shape)
        top = v is None
        if not top:
            glob = _global(v)
        v = np.zeros((rows, cols, 3), np.int64) if top else _finer(v, rows, cols)
        _in_c(cur[i], ref[i], v, _tiles(rows, cols), top, i == 0, glob, bad)
    return v
