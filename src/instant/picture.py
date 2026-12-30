"""Writing pictures quickly: PNG with all processors, BMP as it is."""
import os
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np


def png(path, a):
    """uint8 RGBA (h, w, 4). Every row is told as its difference from the one above; stretches of rows are compressed side by side and make one stream together"""
    h, w, _ = a.shape
    rows, flat, many = np.empty((h, 1 + 4 * w), np.uint8), a.reshape(h, -1), min(h, 2 * (os.cpu_count() or 1))
    rows[:, 0], rows[0, 1:] = 2, flat[0]                   # 2: the difference from above
    np.subtract(flat[1:], flat[:-1], out=rows[1:, 1:])

    def part(k):
        z = zlib.compressobj(1, zlib.DEFLATED, -15)
        return z.compress(rows[h * k // many:h * (k + 1) // many]) + z.flush(zlib.Z_FINISH if k == many - 1 else zlib.Z_FULL_FLUSH)

    def block(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(data, zlib.crc32(kind)))
    with ThreadPoolExecutor() as pool:
        check = pool.submit(zlib.adler32, rows)
        parts = [b"\x78\x01", *pool.map(part, range(many)), struct.pack(">I", check.result())]
    Path(path).write_bytes(b"".join([b"\x89PNG\r\n\x1a\n", block(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)), *(block(b"IDAT", p) for p in parts), block(b"IEND", b"")]))


def bmp(path, a):
    if not cv2.imwrite(str(path), cv2.cvtColor(a, cv2.COLOR_RGBA2BGR)):
        raise OSError(f"could not write {path}")


KINDS = {".png": png, ".bmp": bmp}
