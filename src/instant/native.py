"""Small libraries in C. On Windows those that need nothing else are made for this processor while instant is installed (hatch_build.py). On Linux all are compiled when they are first used, and kept.
Without a compiler or the headers there are none, and the ways without them do the same, slower."""
import contextlib
import ctypes
import functools
import hashlib
import os
import subprocess
from pathlib import Path

from . import programs, system

HERE = Path(__file__).parent
READY = HERE / "ready"
FLAGS = "-O3", "-march=native", "-ffp-contract=off", "-fno-trapping-math", "-fno-math-errno", "-shared", "-fPIC"


@functools.cache
def library(name, *needs):
    """The library of name.c as ctypes has it, or None. needs: for pkg-config. INSTANT_NATIVE=no does without"""
    if os.environ.get("INSTANT_NATIVE") == "no":
        return None
    if system.WINDOWS:                         # there is hardly ever a compiler: what hatch_build.py made, or none
        return None if needs else ready(name)
    source = HERE / f"{name}.c"
    run = lambda *a: subprocess.run(a, capture_output=True, text=True, check=True).stdout
    try:
        flags = run("pkg-config", "--cflags", "--libs", *needs).split() if needs else []
        versions = run("pkg-config", "--modversion", *needs) if needs else ""
        cpu = next((l for l in open("/proc/cpuinfo") if l.startswith("flags")), "")
        path = programs.home() / f"{name}-{hashlib.sha256((source.read_text() + versions + cpu + str(FLAGS)).encode()).hexdigest()[:16]}.so"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(f".{os.getpid()}")
            run("cc", *FLAGS, "-o", str(part), str(source), *flags, "-lm")
            part.replace(path)
        return ctypes.CDLL(str(path))
    except (OSError, subprocess.CalledProcessError):
        return None


@functools.cache
def level():
    """What level.c says of this processor, or None if nothing was made while installing"""
    try:
        return ctypes.CDLL(str(READY / "level.dll")).level()
    except OSError:
        return None


def ready(name):
    """The library made while installing, or None"""
    with contextlib.suppress(OSError):
        return ctypes.CDLL(str(READY / f"{name}-{level()}.dll"))


def give(function, *a):
    """Calls it with arrays as their addresses, whole numbers with 64 bits and truth values as int"""
    return function(*(ctypes.c_void_p(x.ctypes.data) if hasattr(x, "ctypes") else ctypes.c_int(x) if isinstance(x, bool) else ctypes.c_int64(x) for x in a))
