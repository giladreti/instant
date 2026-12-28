"""renote.py CLIP COPY FIELD=NUMBER...: a copy of a clip or photo with other numbers in its metadata, e.g. 104=1 for the guard sensor; FIELD= takes one out.
In a clip -22 hides record 22 of the trailer, the pictures the camera stored."""
import struct
import sys
import tempfile
from pathlib import Path

from instant import meta


def varint(n):
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def renote(b, notes, hidden=()):
    """The file `b` with {field: number or None} in its metadata; hidden: records of a clip that get a number nobody knows"""
    with tempfile.NamedTemporaryFile() as f:
        f.write(b), f.flush()
        at, n = (r := meta.records(f.name))[meta.METADATA]
    old, i, new = b[at:at + n], 0, b""
    while i < n:                                # every field but the changed ones as it is
        start, (k, i) = i, meta._varint(old, i)
        if k & 7 == 0:
            _, i = meta._varint(old, i)
        elif k & 7 == 2:
            size, i = meta._varint(old, i)
            i += size
        else:
            i += 8 if k & 7 == 1 else 4
        if k >> 3 not in notes:
            new += old[start:i]
    new += b"".join(varint(k << 3) + varint(v) for k, v in notes.items() if v is not None)
    more, end = len(new) - n, len(b)
    kind, size, zero, total, version, magic = struct.unpack("<HI32sII32s", b[end - 78:])
    start = end - total
    tail = bytearray(b[at + n:end - 78])
    if tail:                                    # its size behind it
        struct.pack_into("<I", tail, 2, len(new))
    if end - 78 - size == at:
        size = len(new)
    if not kind:
        index = len(tail) - size
        for i in range(index, index + size // 10 * 10, 10):
            k, fmt, s, off = struct.unpack_from("<BBII", tail, i)
            if k in hidden:
                struct.pack_into("<B", tail, i, 250)
            if k == meta.METADATA:
                struct.pack_into("<I", tail, i + 2, len(new))
            elif s and start + off > at:
                struct.pack_into("<I", tail, i + 6, off + more)
    return b[:at] + new + bytes(tail) + struct.pack("<HI32sII32s", kind, size, zero, total + more, version, magic)


if __name__ == "__main__":
    notes = {int(k): int(v) if v else None for k, v in (a.split("=") for a in sys.argv[3:] if a[0] != "-")}
    Path(sys.argv[2]).write_bytes(renote(Path(sys.argv[1]).read_bytes(), notes, [-int(a) for a in sys.argv[3:] if a[0] == "-"]))
    print({k: meta.message(meta.record(sys.argv[2], meta.METADATA)).get(k) for k in notes}, sorted(meta.records(sys.argv[2])))
