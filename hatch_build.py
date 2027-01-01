"""Run by `uv sync`, on Windows only: makes the C calculations there, as a PC has no compiler. zig, which is one, is fetched for it and not installed. Packages from tools/windows/package.py
bring them, and Linux compiles them when they are first used (src/instant/native.py). If it fails, instant works without them, slower."""
import os
import sys
import tempfile
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools/windows"))
import ready  # noqa: E402

OUT = ready.HERE / "ready"


class CustomBuildHook(BuildHookInterface):
    def missing(self):
        return os.name == "nt" and not ready.fresh(OUT)

    def dependencies(self):
        return ["ziglang==0.15.2"] if self.missing() else []

    def initialize(self, version, build_data):
        if not self.missing():
            return
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            os.environ["ZIG_GLOBAL_CACHE_DIR"] = os.environ["ZIG_LOCAL_CACHE_DIR"] = d
            try:
                ready.make("windows", OUT, here=True)
            except Exception as e:             # an editor in use, a virus scanner, a full disk
                self.app.display_warning(f"The quick calculations could not be made, instant will be slower: {e}")
