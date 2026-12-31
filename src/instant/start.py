"""Where the program begins. What a command needs is imported when it is known which one it is"""
import os
import signal
import subprocess
import sys

from . import helping, options, system, terminal


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["help"]:
        argv = ["help", *(w if w in ("-h", "--help") else w.lstrip("-") for w in argv[1:])]           # `instant help video --stitch` is meant well
    a = options.parser().parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))          # so that temporary files go, as after Ctrl-C
    try:
        a.run(a)
    except (ValueError, NotImplementedError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"instant: {e}")
    finally:
        terminal.close()


def run():
    """The command itself: Tab, and errors in colour"""
    system.begin()
    if "_ARGCOMPLETE" in os.environ:
        helping.complete(options.parser())
    try:
        main()
    except SystemExit as e:
        if not isinstance(e.code, str):
            raise
        terminal.failed(e.code)
        sys.exit(1)
