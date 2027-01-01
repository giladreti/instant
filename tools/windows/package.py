#!/usr/bin/env python3
"""Pack instant for another Windows computer: uv run --no-project --with ziglang tools/windows/package.py [OUT.zip]
What git knows of the program and its guides, the C calculations ready-made (tools/windows/ready.py) and three files to double-click. No clips, no films, no networks, nothing of the SDK, no history."""
import subprocess, sys, tempfile, zipfile
from pathlib import Path

import ready

ROOT = Path(__file__).resolve().parents[2]
WANTED = "src/", "docs/", "tools/track/models.py", "tools/windows/", "hatch_build.py", "pyproject.toml", "uv.lock", "README.md"
NOT = "docs/media/", "docs/own/", "docs/sdk/", "docs/walkthrough-plan.md", "tools/windows/package.py", "tools/windows/same_numbers.py"               # pictures and notes from the clips of whoever packs it


def wanted(files):
    return [f for f in files if f.startswith(WANTED) and not f.startswith(NOT)]


def pack(to, calculations=None):
    """calculations: the folder where they are already"""
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as z:
        if not calculations:
            ready.make("windows", calculations := Path(d))
        for f in wanted(files):
            data = (ROOT / f).read_bytes()
            if f.endswith(".cmd"):                                       # cmd.exe loses its place in files without
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            top = f.startswith("tools/windows/") and " " in f
            z.writestr(f"instant/{Path(f).name if top else f}", data)
        for f in sorted([*Path(calculations).glob("*.dll"), Path(calculations) / "made-from.txt"]):
            z.write(f, f"instant/src/instant/ready/{f.name}")
    print(to, round(Path(to).stat().st_size / 1e6), "MB")


if __name__ == "__main__":
    pack(Path(sys.argv[1] if len(sys.argv) > 1 else "instant-windows.zip").resolve(), *map(Path, sys.argv[2:3]))
