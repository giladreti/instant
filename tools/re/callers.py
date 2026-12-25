"""Direct callers of an exported function, PLT calls included: callers.py LIB REGEX  (scans call/jmp rel32 in .text)"""
import bisect, mmap, re, struct, subprocess, sys
import numpy as np
lib, rx = sys.argv[1:3]
f = open(lib, "rb"); d = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
got, tgt = {}, {}
for l in subprocess.run(["readelf", "-rW", lib], capture_output=True, text=True).stdout.splitlines():
    p = l.split()
    if len(p) > 4 and p[2] in ("R_X86_64_JUMP_SLOT", "R_X86_64_JUMP_SLO") and re.search(rx, p[4]): got[int(p[0], 16)] = p[4]; tgt[int(p[3], 16)] = p[4]
sec = {p[1]: (int(p[3], 16), int(p[5], 16)) for l in subprocess.run(["readelf", "-SW", lib], capture_output=True, text=True).stdout.splitlines()
       if len(p := l.replace("[ ", "[").split()) > 6 and p[1].startswith(".") and re.fullmatch(r"[0-9a-f]{16}", p[3])}
def rel(name):
    a, n = sec[name]; b = np.frombuffer(d[a:a + n], np.uint8)
    for o in range(4):
        v = np.frombuffer(b[o:o + (n - o) // 4 * 4].tobytes(), "<i4").astype(np.int64); at = a + o + 4 * np.arange(len(v))
        yield v + at + 4, at
for s in [s for s in sec if s.startswith(".plt")]:
    for to, at in rel(s):
        for g in got:
            for x in at[to == g]:
                if d[int(x) - 2:int(x)] == b"\xff\x25": tgt[(int(x) - 2) & ~15] = got[g]
hdr = 0xde5d00; n = struct.unpack_from("<I", d, hdr + 8)[0]
st = sorted((hdr + a) & (2**64 - 1) for a, _ in struct.iter_unpack("<ii", d[hdr + 12:hdr + 12 + 8 * n]))
for to, at in rel(".text"):
    for t in tgt:
        for x in at[to == t]:
            if d[int(x) - 1] in (0xe8, 0xe9): print(f"{tgt[t]} called at {int(x) - 1:#x} in {st[bisect.bisect(st, int(x)) - 1]:#x}")
