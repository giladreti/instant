"""Other pictures in the "shell recognition" record (22) of a COPY of a clip: the SDK's accessory classifier looks at these.
  accframes.py FILE FRAME...    FRAME: SOURCE:N[LETTERS] = picture N of SOURCE's record, w = tinted blue-green (under water), r = tinted red, k = black, d = a fifth as bright, s = the lenses exchanged
  accframes.py FILE count=N | version=N     changes that number of the header only"""
import os, struct, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../src"))
from instant import meta


def exchange(b, args, source):
    """The record `b` with other pictures or numbers; source: gives the record of another clip"""
    b, n = bytearray(b), len(b)
    if "=" in args[0]:
        for a in args: k, v = a.split("="); struct.pack_into("<I", b, dict(version=0, count=16)[k], int(v))
    else:
        out = []
        for a in args:
            p, k = a.rsplit(":", 1); s = source(p); w, h = struct.unpack_from("<2I", s, 36); one = 28 + w * h * 3 // 2
            x = bytearray(s[36 + int(k.rstrip("wrkds")) * one:][:one])
            if k[-1] in "wr":
                uv = np.frombuffer(x, np.uint8, offset=28 + w * h).copy(); uv[1::2] = np.clip(uv[1::2].astype(int) + (-40 if k[-1] == "w" else 20), 0, 255); uv[::2] = np.clip(uv[::2].astype(int) + (10 if k[-1] == "w" else -10), 0, 255)
                x[28 + w * h:] = uv.tobytes()
            if set(k) & set("kds"):
                a = np.frombuffer(x, np.uint8, offset=28).reshape(-1, w).copy(); y = a[:h]
                if k[-1] in "kd": y[:] = 16 if k[-1] == "k" else 16 + (y.astype(int) - 16).clip(0) // 5
                if k[-1] == "k": a[h:] = 128
                x[28:] = (np.roll(a, w // 2, 1) if k[-1] == "s" else a).tobytes()
            out.append(bytes(x))
        b[16:20] = struct.pack("<I", len(out)); struct.pack_into("<I", b, 0, 1); new = b"".join(out); assert len(new) <= n - 36, (len(new), n)
        b[36:36 + len(new)] = new
    return b


if __name__ == "__main__":
    f = sys.argv[1]
    assert "acccheck" in os.path.realpath(f), "only copies"
    b = exchange(meta.record(f, 22), sys.argv[2:], lambda p: meta.record(p, 22))
    with open(f, "r+b") as o: o.seek(meta.records(f)[22][0]); o.write(b)
