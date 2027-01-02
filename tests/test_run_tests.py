"""Which tests a change calls for"""
import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("run_tests", Path(__file__).resolve().parent.parent / "tools/run_tests.py"); r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)

def test_rules_name_tests_that_exist():
    for _, groups in r.RULES: assert set(groups or []) <= set(r.every()), groups

def test_choice():
    pick = lambda *f: r.tests(f)[0]
    assert pick("README.md", "docs/own/fog.md") == [] and pick("src/instant/fog.py", "TODO.md") == ["fog"] and pick("tests/test_lens.py") == ["lens"] and pick("tests/test_end_to_end.py") == [r.FRAMES, r.FLOW, r.OTHER]
    assert r.tests(["src/instant/page/editor.js"]) == (["live_sound", "page_look", "sound_tab", "web"], []) and "photo" in pick("src/instant/optflow.py")
    assert r.tests(["src/instant/render.py"]) == (r.every(), ["src/instant/render.py"]) and pick("uv.lock") == pick("tests/clpasses.py") == r.every()
