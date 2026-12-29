"""Pictures that do not belong between their neighbours: jumps.py FILM.mp4 [START END]. Prints each cut that is not planned, each flash and each stretch that stands still, and ends with 1 if there is one.

The rough cut, with half the pictures and a quarter of the size, does not show all of them: the final film needs its own look."""
import subprocess
import sys

import numpy as np

PLANNED = 26, 52, 58, 88, 110, 156, 158.37, 164, 168, 180     # seconds: hard cuts (156: only the clip, whose next picture comes 1/60 s early; 164: the clip in the editor jumps over the piece taken out), and light that comes with a beat
W, H = 320, 180


def changes(path):
    """How much each picture differs from the one before (mean of 255 steps), pictures a second"""
    rate = eval(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", path], text=True).strip().strip(","))
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={W}:{H}", "-pix_fmt", "gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    last, out = None, []
    while len(b := p.stdout.read(W * H)) == W * H:
        a = np.frombuffer(b, np.uint8).astype(np.float32)
        out.append(0. if last is None else float(np.abs(a - last).mean()))
        last = a
    if p.wait():
        sys.exit(f"{path} does not decode")
    return np.array(out), rate


def jumps(d, rate):
    """Seconds and strength of what stands out from the pictures round it; footage has every picture twice at 60 a second, so two at a time count"""
    e = np.convolve(d, [1, 1])[:len(d)]
    near = np.array([max(e[max(0, k - 9):max(0, k - 3)].max(initial=0), e[k + 5:k + 11].max(initial=0)) for k in range(len(e))])
    hit = np.flatnonzero((e > 1.3 * near + 1.5) & (d > 1.5))
    return [(k / rate, d[k]) for k in hit if not any(abs(k / rate - p) < .06 for p in PLANNED)]


if __name__ == "__main__":
    d, rate = changes(sys.argv[1])
    bad = jumps(d, rate)
    n = int(1.5 * rate)
    still = [k / rate for k in range(1, len(d) - n, n) if d[k:k + n].max() < .02]
    for t, s in bad:
        print(f"jump at {int(t // 60)}:{t % 60:05.2f}, strength {s:.1f}")
    for t in still:
        print(f"nothing moves from {t:.1f} s")
    print(f"{len(d)} pictures, {len(d) / rate:.3f} s, {len(bad)} jumps, {len(still)} still")
    sys.exit(bool(bad or still))
