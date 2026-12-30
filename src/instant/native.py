"""Small libraries in C, compiled when they are first used and kept. Without a compiler or the headers there are none, and the ways without them do the same, slower."""
import ctypes
import functools
import hashlib
import os
import subprocess
from pathlib import Path

from . import programs

HERE = Path(__file__).parent


@functools.cache
def library(name, *needs):
    """The library of name.c as ctypes has it, or None. needs: for pkg-config. INSTANT_NATIVE=no does without"""
    if os.environ.get("INSTANT_NATIVE") == "no":
        return None
    source = HERE / f"{name}.c"
    run = lambda *a: subprocess.run(a, capture_output=True, text=True, check=True).stdout
    try:
        flags = run("pkg-config", "--cflags", "--libs", *needs).split() if needs else []
        versions = run("pkg-config", "--modversion", *needs) if needs else ""
        cpu = next((l for l in open("/proc/cpuinfo") if l.startswith("flags")), "")
        path = programs.home() / f"{name}-{hashlib.sha256((source.read_text() + versions + cpu).encode()).hexdigest()[:16]}.so"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(f".{os.getpid()}")
            run("cc", "-O3", "-march=native", "-shared", "-fPIC", "-o", str(part), str(source), *flags)
            part.replace(path)
        return ctypes.CDLL(str(path))
    except (OSError, subprocess.CalledProcessError):
        return None
