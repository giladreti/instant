"""The metadata the SDK's accessory choice reads, and copies of a clip with other values.
  accmeta.py show FILE...            accmeta.py set FILE NAME=VALUE...   (changes FILE in place: a COPY of yours; "none" removes)
Names: state (68 offset_states), hall (104 guard_detected_type), torch (96), battery (45), camera=X5 (same length), lens=N (last number of "offset", 1024 + type).
The record keeps its length: the difference is made up in field 2000, which nothing reads, and if there is no room the serial number goes."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../src"))
from instant import meta
F = dict(state=68, hall=104, torch=96, battery=45)
OFF = {5: "offset", 17: "original", 53: "v2", 54: "v3", 55: "orig_v2", 56: "orig_v3", 111: "v6", 112: "orig_v6", 187: "accessory_offset", 197: "v8"}


def fields(b):
    i = 0
    while i < len(b):
        a = i; k, i = meta._varint(b, i); t = k & 7
        if t == 0: i = meta._varint(b, i)[1]
        elif t == 2: n, i = meta._varint(b, i); i += n
        else: i += 8 if t == 1 else 4
        yield k >> 3, b[a:i]


def vi(n):
    o = b""
    while n > 127: o += bytes([n & 127 | 128]); n >>= 7
    return o + bytes([n])


def show(p):
    m = meta.message(meta.record(p, meta.METADATA))
    print(p.split("/")[-1], m[2][-1].decode(), m.get(3, [b""])[-1].decode(), {k: m[v][-1] if v in m else None for k, v in F.items()}, "lens type:",
          {n: m[k][-1].decode().split("_")[-1] for k, n in OFF.items() if m.get(k, [b""])[-1]}, "records", sorted(meta.records(p)))


def change(p, args):
    at, n = meta.records(p)[meta.METADATA]; b = meta.record(p, meta.METADATA); out = [x for x in fields(b) if x[0] != 2000]
    for a in args:
        k, v = a.split("=")
        if k == "drop": out = [x for x in out if x[0] != int(v)]; continue
        if k == "lens":
            for i, (f, raw) in enumerate(out):
                if f == 5:                        # the string the SDK looks at first; +1024 is a flag
                    s = meta.message(raw)[f][0].decode(); s = re.sub(r"_\d+$", "_" + v, s)
                    out[i] = f, vi(f << 3 | 2) + vi(len(s)) + s.encode()
            continue
        if k == "camera": out = [(f, raw[:-len(v)] + v.encode()) if f == 2 else (f, raw) for f, raw in out]; continue     # X4 -> X5
        out = [x for x in out if x[0] != F[k]]
        if v != "none": out.append((F[k], vi(F[k] << 3) + vi(int(v))))
    size = lambda: sum(len(x) for _, x in out)
    if n != size() and n - size() < 4: out = [x for x in out if x[0] != 1]     # room: the serial number goes
    new = b"".join(x for _, x in out); left = n - len(new)
    if left and left < 4: raise SystemExit(f"{left} bytes left over: give up a field with drop=NUMBER")
    if left:
        k = vi(2000 << 3 | 2); body = left - len(k) - 1
        if body > 127: body -= 1
        new += k + vi(body) + b"\0" * (left - len(k) - len(vi(body)))
    assert len(new) == n and sum(len(x) for _, x in fields(new)) == n
    with open(p, "r+b") as f: f.seek(at); f.write(new)


if sys.argv[1] == "show":
    for p in sys.argv[2:]: show(p)
else: 
    assert "acccheck" in os.path.realpath(sys.argv[2]), "only copies"
    change(sys.argv[2], sys.argv[3:]); show(sys.argv[2])
