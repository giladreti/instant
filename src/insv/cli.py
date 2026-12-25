"""insv: stitch Insta360 clips with the MediaSDK's own arithmetic."""
import argparse
import sys
from pathlib import Path

from . import meta, render


def size(text):
    try:
        w, h = (int(v) for v in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"a size is WIDTHxHEIGHT, not {text!r}") from None
    if w != 2 * h or w % 2 or w > 16384:
        raise argparse.ArgumentTypeError("the width must be twice the height, at most 16384")
    return w, h


def info(a):
    c = render.Clip.open(a.clip)
    print(f"{c.path.name}: Insta360 {c.camera}, 2 x {c.size[0]}x{c.size[1]}, {c.rate} fps, {c.frames} frames, {10 if c.ten_bit else 8} bit")
    print(f"firmware {c.meta.get('fw_version', '?')}, rolling shutter {c.meta.get('rolling_shutter_time', 0):.3f} ms")
    print(f"lens offset {meta.offset(c.meta)}")


def frames(a):
    a.out.mkdir(parents=True, exist_ok=True)
    c = render.Clip.open(a.clip)
    if c.frames and a.start >= c.frames:
        raise ValueError(f"the clip has {c.frames} frames")
    render.frames(c, a.size, a.out / "%d.png", a.start, a.count, ["-start_number", str(a.start)], a.flowstate, stitch=a.stitch)


def main(argv=None):
    p = argparse.ArgumentParser(prog="insv", description=__doc__)
    s = p.add_subparsers(dest="command", required=True)
    q = s.add_parser("info", help="what a clip says about itself")
    q.add_argument("clip", type=Path)
    q.set_defaults(run=info)
    q = s.add_parser("frames", help="stitch frames to PNG")
    q.add_argument("clip", type=Path)
    q.add_argument("out", type=Path, help="folder for N.png")
    q.add_argument("--size", type=size, default=(5760, 2880), help="default 5760x2880")
    q.add_argument("--start", type=int, default=0, help="first frame, from 0")
    q.add_argument("--count", type=int, default=1, help="how many frames")
    q.add_argument("--stitch", choices=render.STITCH, default="optflow", help="optflow (default) moves the seam to where the lenses agree; it builds on the frames since --start. template is faster")
    q.add_argument("--no-flowstate", dest="flowstate", action="store_false", help="leave out the stabilisation and rolling shutter correction")
    q.set_defaults(run=frames)
    a = p.parse_args(argv)
    try:
        a.run(a)
    except (ValueError, NotImplementedError, OSError) as e:
        sys.exit(f"insv: {e}")


if __name__ == "__main__":
    main()
