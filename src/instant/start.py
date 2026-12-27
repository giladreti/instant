"""Where the program begins. What a command needs is imported when it is known which one it is"""
import os
import signal
import subprocess
import sys
from pathlib import Path

from . import helping, options, terminal


def _move_in():
    """Favourites and small pictures from when this was called insv, until December 2026"""
    for name, usual in (("XDG_CONFIG_HOME", ".config"), ("XDG_CACHE_HOME", ".cache")):
        home = Path(os.environ.get(name) or Path.home() / usual)
        for old in (home / "insv").glob("*"):
            if not (new := home / "instant" / old.name).exists():
                new.parent.mkdir(exist_ok=True)
                old.rename(new)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["help"]:
        argv = ["help", *(w if w in ("-h", "--help") else w.lstrip("-") for w in argv[1:])]           # `instant help video --stitch` is meant well
    a = options.parser().parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))          # so that temporary files go, as after Ctrl-C
    try:
        _move_in()
        a.run(a)
    except (ValueError, NotImplementedError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"instant: {e}")
    finally:
        terminal.close()


def run():
    """The command itself: Tab, and errors in colour"""
    if "_ARGCOMPLETE" in os.environ:
        helping.complete(options.parser())
    try:
        main()
    except SystemExit as e:
        if not isinstance(e.code, str):
            raise
        terminal.failed(e.code)
        sys.exit(1)
