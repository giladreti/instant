#!/usr/bin/env python3
"""nals.py A.mp4 B.mp4: compares the video of two files: decoded frames, then NAL units without the SEI"""
import subprocess, sys
def out(f, *a): return subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-map", "0:v:0", *a, "-"], stdout=subprocess.PIPE, check=True).stdout
def frames(f): return [l.split(b",")[-1].strip() for l in out(f, "-f", "framemd5").splitlines() if l[:1] != b"#"]
def nals(f):
    kind = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", f], capture_output=True, text=True).stdout.strip(",\n")
    data = out(f, "-c", "copy", "-bsf:v", f"{kind}_mp4toannexb", "-f", kind)
    sei = (lambda b: b & 31 == 6) if kind == "h264" else (lambda b: b >> 1 & 63 in (39, 40))
    return [n for n in (p.rstrip(b"\0") for p in data.split(b"\0\0\1")) if n and not sei(n[0])]
for name, f in ("frames", frames), ("NAL units", nals):
    a, b = f(sys.argv[1]), f(sys.argv[2])
    bad = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    print(f"{name}: {len(a)} and {len(b)}, {len(bad)} differ" + (f", first {bad[0]}" if bad else ""))
