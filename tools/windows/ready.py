"""Makes the C calculations on Windows with zig, which brings a compiler and the system's libraries; hatch_build.py calls it during `uv sync`. Into src/instant/ready, which git leaves out:
level.dll tells what the processor can do, and the four others are built for that: any 64-bit processor (1), AVX2 (3) or AVX-512 (4)."""
import ctypes
import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "src/instant"
NAMES, LEVELS = ("search", "seam", "maps", "gyro"), {1: "x86_64", 3: "x86_64_v3", 4: "x86_64_v4"}
FLAGS = "-O3", "-ffp-contract=off", "-fno-trapping-math", "-fno-math-errno", "-shared", "-fPIC", "-s", "-Wno-gcc-install-dir-libstdcxx"          # as native.py, but for the processor


def digest():
    """What the libraries are made from"""
    return hashlib.sha256(b"".join((HERE / f"{n}.c").read_bytes().replace(b"\r\n", b"\n") for n in ("level", *NAMES)) + repr((LEVELS, FLAGS)).encode()).hexdigest()


def fresh(out):
    """Whether those in the folder are made from the sources as they are now"""
    f = out / "made-from.txt"
    return f.is_file() and f.read_text().strip() == digest()


def compiled(name, level, to):
    subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", f"-mcpu={LEVELS[level]}", *FLAGS, "-o", str(to), str(HERE / f"{name}.c"), "-lm"], check=True)
    print(to.name, to.stat().st_size, flush=True)
    return to


def make(out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "made-from.txt").unlink(missing_ok=True)
    level = ctypes.CDLL(str(compiled("level", 1, out / "level.dll"))).level()
    for name in NAMES:
        compiled(name, level, out / f"{name}-{level}.dll")
    for f in out.iterdir():                    # what the linker leaves beside a .dll
        if f.suffix in (".lib", ".pdb"):
            f.unlink()
    (out / "made-from.txt").write_text(digest() + "\n")
