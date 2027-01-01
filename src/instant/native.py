"""Small libraries in C. On Windows those that need nothing else are made while instant is installed (hatch_build.py) for this processor, or come with the package (tools/windows/ready.py) in three builds, of which it gets the quickest it can run. The rest, and all of them
in the project's own folder on Linux, are compiled when they are first used, and kept. Without a compiler or the headers there are none, and the ways without them do the same, slower."""
import contextlib
import ctypes
import functools
import hashlib
import os
import subprocess
from pathlib import Path

from . import programs, system

HERE = Path(__file__).parent
READY, ENDING = HERE / "ready", ".dll" if system.WINDOWS else ".so"
LEVELS = 4, 3, 1                               # as level.c tells them
FLAGS = "-O3", "-march=native", "-ffp-contract=off", "-fno-trapping-math", "-fno-math-errno", "-shared", "-fPIC"


@functools.cache
def library(name, *needs):
    """The library of name.c as ctypes has it, or None. needs: for pkg-config. INSTANT_NATIVE=no does without"""
    if os.environ.get("INSTANT_NATIVE") == "no":
        return None
    if not needs and (made := ready(name)):
        return made
    if system.WINDOWS:                         # there is hardly ever a compiler: hatch_build.py has tried
        return None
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
    """The best build for this processor, or None if there are none. INSTANT_CPU=1, 3 or 4 asks for a lesser one"""
    try:
        best = ctypes.CDLL(str(READY / f"level{ENDING}")).level()
    except OSError:
        return None
    wish = os.environ.get("INSTANT_CPU", "")
    if wish and wish not in map(str, LEVELS):
        raise ValueError("INSTANT_CPU must be 1, 3 or 4")
    return min(best, int(wish or best))


def ready(name):
    """The ready-made library, or None"""
    for n in LEVELS if level() else ():
        with contextlib.suppress(OSError):
            if n <= level():
                return ctypes.CDLL(str(READY / f"{name}-{n}{ENDING}"))
    return None


def give(function, *a):
    """Calls it with arrays as their addresses, whole numbers with 64 bits and truth values as int"""
    return function(*(ctypes.c_void_p(x.ctypes.data) if hasattr(x, "ctypes") else ctypes.c_int(x) if isinstance(x, bool) else ctypes.c_int64(x) for x in a))
