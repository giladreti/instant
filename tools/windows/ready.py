#!/usr/bin/env python3
"""Make the C calculations for other people's computers: uv run --no-project --with ziglang tools/windows/ready.py [windows linux]
Into src/instant/ready, which git leaves out: for each of the four a build for any 64-bit processor (1), for AVX2 (3) and for AVX-512 (4). While the folder is there, instant here uses it, too, in place of
what it compiles itself; so make packages with tools/windows/package.py, which works in a copy. Needs nothing but Python and zig, which brings a compiler and the libraries of both systems."""
import argparse, ctypes, hashlib, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "src/instant"
NAMES, LEVELS = ("search", "seam", "maps", "gyro"), {1: "x86_64", 3: "x86_64_v3", 4: "x86_64_v4"}
TARGETS = {"windows": ("x86_64-windows-gnu", ".dll"), "linux": ("x86_64-linux-gnu.2.17", ".so")}          # manylinux2014
FLAGS = "-O3", "-ffp-contract=off", "-fno-trapping-math", "-fno-math-errno", "-shared", "-fPIC", "-s", "-Wno-gcc-install-dir-libstdcxx"          # as native.py, but for the processor


def digest():
    """What the libraries are made from"""
    return hashlib.sha256(b"".join((HERE / f"{n}.c").read_bytes().replace(b"\r\n", b"\n") for n in ("level", *NAMES)) + repr((LEVELS, FLAGS)).encode()).hexdigest()


def fresh(out):
    """Whether those in the folder are made from the sources as they are now"""
    f = out / "made-from.txt"
    return f.is_file() and f.read_text().strip() == digest()


def make(system, out, zig=(sys.executable, "-m", "ziglang"), here=False):
    """here: only the build that suits this processor, as each kind takes zig a while"""
    target, ending = TARGETS[system]
    out.mkdir(parents=True, exist_ok=True)
    (out / "made-from.txt").unlink(missing_ok=True)
    wanted = [("level", 1)]
    for name, level in wanted:
        to = out / (f"{name}{ending}" if name == "level" else f"{name}-{level}{ending}")
        subprocess.run([*zig, "cc", "-target", target, f"-mcpu={LEVELS[level]}", *FLAGS, "-o", str(to), str(HERE / f"{name}.c"), "-lm"], check=True)
        print(to.name, to.stat().st_size, flush=True)
        if name == "level":
            best = ctypes.CDLL(str(to)).level() if here else None
            wanted += [(n, l) for n in NAMES for l in LEVELS if best in (None, l)]
    for f in out.iterdir():                    # what the linker leaves beside a .dll
        if f.suffix in (".lib", ".pdb"):
            f.unlink()
    (out / "made-from.txt").write_text(digest() + "\n")


if __name__ == "__main__":
    q = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q.add_argument("systems", nargs="*", default=["windows"], metavar="windows|linux")
    q.add_argument("--out", type=Path, default=HERE / "ready")
    a = q.parse_args()
    for s in a.systems:
        make(s, a.out)
