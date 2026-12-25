"""Baseline JPEG to RGB with the arithmetic of stb_image, which is what the SDK decodes photos with. Other decoders differ by a few levels."""
import struct

import numba
import numpy as np

_c = lambda x: int(x * 4096 + .5)          # truncated towards 0, also below 0
C0, C1, C2, C3, C4, C5, C6, C7, C8, C9, C10, C11 = map(_c, (
    .5411961, -1.847759065, .765366865, 1.175875602, .298631336, 2.053119869, 3.072711026, 1.501321110, -.899976223, -2.562915447, -1.961570560, -.390180644))
RED, GREEN_R, GREEN_B, BLUE = (_c(x) << 8 for x in (1.402, .71414, .34414, 1.772))
ZIGZAG = np.array([0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43,
                   36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63])
jit = numba.njit(cache=True, nogil=True)


@jit
def _idct1(s0, s1, s2, s3, s4, s5, s6, s7):
    p1 = (s2 + s6) * C0
    t2, t3 = p1 + s6 * C1, p1 + s2 * C2
    t0, t1 = (s0 + s4) * 4096, (s0 - s4) * 4096
    x0, x3, x1, x2 = t0 + t3, t0 - t3, t1 + t2, t1 - t2
    p3, p4, p1, p2 = s7 + s3, s5 + s1, s7 + s1, s5 + s3
    p5 = (p3 + p4) * C3
    p1, p2, p3, p4 = p5 + p1 * C8, p5 + p2 * C9, p3 * C10, p4 * C11
    return x0, x1, x2, x3, s7 * C4 + p1 + p3, s5 * C5 + p2 + p4, s3 * C6 + p2 + p3, s1 * C7 + p1 + p4


@jit
def _idct(d, out):
    v = np.empty(64, np.int64)
    for i in range(8):
        x0, x1, x2, x3, t0, t1, t2, t3 = _idct1(d[i], d[i + 8], d[i + 16], d[i + 24], d[i + 32], d[i + 40], d[i + 48], d[i + 56])
        x0, x1, x2, x3 = x0 + 512, x1 + 512, x2 + 512, x3 + 512
        v[i], v[i + 56], v[i + 8], v[i + 48] = (x0 + t3) >> 10, (x0 - t3) >> 10, (x1 + t2) >> 10, (x1 - t2) >> 10
        v[i + 16], v[i + 40], v[i + 24], v[i + 32] = (x2 + t1) >> 10, (x2 - t1) >> 10, (x3 + t0) >> 10, (x3 - t0) >> 10
    r = 65536 + (128 << 17)
    for i in range(8):
        k = i * 8
        x0, x1, x2, x3, t0, t1, t2, t3 = _idct1(v[k], v[k + 1], v[k + 2], v[k + 3], v[k + 4], v[k + 5], v[k + 6], v[k + 7])
        x0, x1, x2, x3 = x0 + r, x1 + r, x2 + r, x3 + r
        for j, a in enumerate((x0 + t3, x1 + t2, x2 + t1, x3 + t0, x3 - t0, x2 - t1, x1 - t2, x0 - t3)):
            out[i, j] = min(255, max(0, a >> 17))


@jit
def _scan(data, table, quant, plan, restart, mcus, planes):
    """table: (4, 65536) code length << 8 | symbol; plan: for each block of an MCU its component, column and row; mcus: (across, down)"""
    pos = bits = have = 0
    dc = np.zeros(3, np.int64)
    d = np.zeros(64, np.int64)
    for m in range(mcus[0] * mcus[1]):
        if restart and m and m % restart == 0:         # to the next marker
            while not (data[pos] == 0xff and 0xd0 <= data[pos + 1] <= 0xd7):
                pos += 1
            pos += 2
            bits = have = 0
            dc[:] = 0
        for b in range(len(plan)):
            c, bx, by, across, down = plan[b]
            d[:] = 0
            k = 0
            while k < 64:
                while have < 32:
                    v = data[pos] if pos < len(data) else 0
                    if v == 0xff:
                        if pos + 1 < len(data) and data[pos + 1] == 0:
                            pos += 2
                        else:
                            v = 0                      # a marker: zeros from here on
                    else:
                        pos += 1
                    bits, have = (bits << 8 | v) & 0xffffffffffff, have + 8
                e = table[(0 if c == 0 else 1) + (2 if k else 0), bits >> (have - 16) & 0xffff]
                if e == 0:
                    return False
                have -= e >> 8
                run, s = e >> 4 & 15, e & 15
                if k and s == 0:
                    if run < 15:
                        break
                    k += 16
                    continue
                if k:
                    k += run
                v = bits >> (have - s) & ((1 << s) - 1)
                have -= s
                if s and v < 1 << (s - 1):
                    v += 1 - (1 << s)
                if k == 0:
                    dc[c] += v
                    v = dc[c]
                if k > 63:
                    return False
                d[ZIGZAG[k]] = v * quant[c, k]
                k += 1
            x, y = (m % mcus[0] * across + bx) * 8, (m // mcus[0] * down + by) * 8
            _idct(d, planes[c][y:y + 8, x:x + 8])
    return True


@jit
def _widen(near, far, out):
    """Twice as wide, between two rows of chroma"""
    t = 3 * int(near[0]) + far[0]
    out[0] = (t + 2) >> 2
    for i in range(1, len(near)):
        s, t = t, 3 * int(near[i]) + far[i]
        out[2 * i - 1], out[2 * i] = (3 * s + t + 8) >> 4, (3 * t + s + 8) >> 4
    out[2 * len(near) - 1] = (t + 2) >> 2


@jit
def _colour(y, cb, cr, w, h, out):
    cw, ch = (w + 1) // 2, (h + 1) // 2
    u, v = np.empty(2 * cw, np.uint8), np.empty(2 * cw, np.uint8)
    for j in range(h):
        near = j // 2
        far = min(ch - 1, max(0, near + (1 if j % 2 else -1)))
        _widen(cb[near, :cw], cb[far, :cw], u)
        _widen(cr[near, :cw], cr[far, :cw], v)
        for i in range(w):
            a, b, r = (int(y[j, i]) << 20) + (1 << 19), int(u[i]) - 128, int(v[i]) - 128
            out[j, i, 0] = min(255, max(0, (a + r * RED) >> 20))
            out[j, i, 1] = min(255, max(0, (a - r * GREEN_R + ((-b * GREEN_B) & -65536)) >> 20))
            out[j, i, 2] = min(255, max(0, (a + b * BLUE) >> 20))


def _segments(b):
    at = 2
    while at + 4 <= len(b):
        if b[at] != 0xff:
            raise ValueError("damaged JPEG")
        n = struct.unpack_from(">H", b, at + 2)[0]
        yield b[at + 1], b[at + 4:at + 2 + n], at + 2 + n
        at += 2 + n


def size(b):
    """(width, height)"""
    return next(struct.unpack_from(">HH", s, 1)[::-1] for k, s, _ in _segments(b) if k in (0xc0, 0xc1, 0xc2))


def decode(b):
    """(height, width, 3) uint8"""
    if b[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG picture")
    quant, table, restart, frame = {}, np.zeros((4, 65536), np.int64), 0, None
    for kind, s, end in _segments(b):
        if kind == 0xdb:
            while s:
                n = 128 if s[0] >> 4 else 64
                quant[s[0] & 15], s = np.frombuffer(s[1:1 + n], ">u2" if n == 128 else "u1").astype(np.int64), s[1 + n:]
        elif kind == 0xc4:
            while s:
                counts, code, at = s[1:17], 0, 17
                row = table[(s[0] >> 4) * 2 + (s[0] & 15)] if s[0] & 15 < 2 else np.zeros(65536, np.int64)
                row[:] = 0
                for bits, n in enumerate(counts, 1):
                    for symbol in s[at:at + n]:
                        row[code << (16 - bits):(code + 1) << (16 - bits)] = bits << 8 | symbol
                        code += 1
                    at += n
                    code <<= 1
                s = s[at:]
        elif kind == 0xdd:
            restart = struct.unpack(">H", s)[0]
        elif 0xc0 <= kind <= 0xcf and kind != 0xc8:
            frame = s
            if kind > 0xc1 or s[0] != 8 or s[5] != 3 or [s[7], s[10], s[13]] != [0x22, 0x11, 0x11]:
                raise NotImplementedError("only 8 bit baseline JPEG with halved chroma is read")
        elif kind == 0xda:
            if frame is None or list(s[2:7:2]) != [0, 0x11, 0x11]:
                raise NotImplementedError("a JPEG with an unusual scan")
            break
    else:
        raise ValueError("a JPEG without a picture")
    h, w = struct.unpack_from(">HH", frame, 1)
    mcus = (w + 15) // 16, (h + 15) // 16
    planes = np.empty((mcus[1] * 16, mcus[0] * 16), np.uint8), np.empty((mcus[1] * 8, mcus[0] * 8), np.uint8), np.empty((mcus[1] * 8, mcus[0] * 8), np.uint8)
    plan = np.array([[0, x, y, 2, 2] for y in (0, 1) for x in (0, 1)] + [[1, 0, 0, 1, 1], [2, 0, 0, 1, 1]])
    if not _scan(np.frombuffer(b, np.uint8, offset=end), table, np.stack([quant[frame[i]] for i in (8, 11, 14)]), plan, restart, mcus, planes):
        raise ValueError("damaged JPEG")
    out = np.empty((h, w, 3), np.uint8)
    _colour(*planes, w, h, out)
    return out
