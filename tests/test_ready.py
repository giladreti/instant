"""The C calculations for Windows: when they are made again, and where they travel"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/windows"))
import package  # noqa: E402
import ready  # noqa: E402


def test_made_again_when_a_source_changes(tmp_path, monkeypatch):
    here, out = tmp_path / "src", tmp_path / "out"; here.mkdir(); out.mkdir()
    for n in ("level", *ready.NAMES): (here / f"{n}.c").write_bytes((ready.HERE / f"{n}.c").read_bytes())
    monkeypatch.setattr(ready, "HERE", here)
    assert not ready.fresh(out)
    (out / "made-from.txt").write_text(ready.digest() + "\n"); assert ready.fresh(out)
    seam = here / "seam.c"; seam.write_bytes(seam.read_bytes().replace(b"\n", b"\r\n")); assert ready.fresh(out)      # git on Windows
    seam.write_bytes(seam.read_bytes() + b"\n"); assert not ready.fresh(out)


def test_a_build_that_breaks_off_is_not_fresh(tmp_path, monkeypatch):
    (tmp_path / "made-from.txt").write_text(ready.digest())
    monkeypatch.setattr(ready.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.CalledProcessError(1, "zig")))
    try: ready.make("windows", tmp_path)
    except subprocess.CalledProcessError: pass
    assert not ready.fresh(tmp_path)


def test_package_and_source_hold_what_the_install_needs():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    assert {"hatch_build.py", "tools/windows/ready.py", "pyproject.toml", "uv.lock", "tools/windows/prepare.cmd"} <= set(package.wanted(files))


def test_the_files_to_double_click_work_from_both_places():
    for f in (ROOT / "tools/windows").glob("* *.cmd"):
        assert "if not exist pyproject.toml cd ..\\.." in f.read_text().splitlines(), f


def test_from_source_only_the_build_for_this_processor(tmp_path, monkeypatch):
    made = []
    monkeypatch.setattr(ready.subprocess, "run", lambda a, **k: (made.append(Path(a[a.index("-o") + 1]).name), Path(a[a.index("-o") + 1]).write_bytes(b"x")))
    monkeypatch.setattr(ready.ctypes, "CDLL", lambda f: type("L", (), {"level": staticmethod(lambda: 3)}))
    ready.make("windows", tmp_path, here=True); assert made == ["level.dll", *(f"{n}-3.dll" for n in ready.NAMES)] and ready.fresh(tmp_path)
    made.clear(); ready.make("windows", tmp_path); assert len(made) == 1 + 3 * len(ready.NAMES)
