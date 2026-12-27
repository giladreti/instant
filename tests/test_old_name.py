"""Until December 2026 this was called insv: what the user has from then goes on working"""
import json
import os
import subprocess
import sys
from pathlib import Path

from instant import project

SRC = Path(__file__).resolve().parent.parent / "src"


def test_old_project_files(tmp_path):
    old = {"insv": 1, "clip": "gone.insv", "shots": [{}]}
    said = []
    try:
        project.check(old, tmp_path)
    except ValueError as e:
        said = str(e).split("\n")
    assert len(said) == 1 and said[0].startswith("clip:")           # only the missing file is wrong with it
    project.save(old, tmp_path / "p.json"); assert json.loads((tmp_path / "p.json").read_text()) == {"instant": 1, "clip": "gone.insv", "shots": [{}]}


def test_old_command_and_settings(tmp_path):
    (tmp_path / "c/insv").mkdir(parents=True); (tmp_path / "c/insv/stars").write_text("x")
    for f, text in (("k/insv/models/a", "net"), ("k/insv/both", "old"), ("k/instant/both", "new")):          # the new folder may be there already
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True); (tmp_path / f).write_text(text)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("INSV", "INSTANT"))} | {"PYTHONPATH": str(SRC), "XDG_CONFIG_HOME": str(tmp_path / "c"), "XDG_CACHE_HOME": str(tmp_path / "k")}
    p = subprocess.run([sys.executable, "-m", "insv", "frames", "none.insv", str(tmp_path)], env=env, capture_output=True, text=True)
    assert p.returncode and p.stderr.startswith("instant: ") and (tmp_path / "c/instant/stars").exists()
    assert (tmp_path / "k/instant/models/a").read_text() == "net" and (tmp_path / "k/instant/both").read_text() == "new"
    say = "from instant import sdknet; import os; print(os.environ.get('INSTANT_SDK'))"
    ask = lambda **e: subprocess.run([sys.executable, "-c", say], env=env | e, capture_output=True, text=True).stdout.strip()
    assert ask(INSV_SDK="/a") == "/a" and ask(INSV_SDK="/a", INSTANT_SDK="/b") == "/b" and ask() == "None"
