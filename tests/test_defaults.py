"""What the command line does when nothing is asked for: on where it can work, off with --plain, and an error only for what was asked for by name"""
import ast
from pathlib import Path
from types import SimpleNamespace as N

import pytest

from instant import cli, guess, render, sdknet


class Clip(render.Clip):
    pass


def clip(camera="X4", state=0, photo=False, tmp=None, ten=False):
    path = (tmp or Path(".")) / "a.insv"
    if tmp: path.write_bytes(b"")
    c = Clip(path, {"offset_state": state}, camera, (2880, 2880), "30/1", True, "yuv420p10le" if ten else "yuvj420p", 100, 0, 0, 0); c.photo = photo
    return c


def ask(monkeypatch, *options, c=None, count=0, noted=(), size=(1024, 512)):
    """The options after the defaults are filled in, and the clip"""
    c = c or clip(); got = {}
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, path: c))
    monkeypatch.setattr(cli.deflicker, "frames", lambda c, start, n: [i in noted for i in range(start, start + n)])
    monkeypatch.setattr(cli.blockdenoise, "lacks", lambda c: None)
    monkeypatch.setattr(cli, "frames", lambda a: got.update(a=a, c=cli.opened(a.clip, a)) or setattr(a, "size", size) or cli.settle(a, c, 0, count))
    cli.main(["frames", "a.insv", "out", *options])
    return got["a"], c


def test_on_by_default(monkeypatch):
    a, c = ask(monkeypatch); assert (a.fusion, a.denoise, a.defringe, a.sdk_deflicker, c.accessory) == (True, True, 50, False, 0) and a.deflicker is None


def test_plain(monkeypatch):
    a, c = ask(monkeypatch, "--plain", c=clip(state=4), count=30, noted=range(30)); assert (a.fusion, a.denoise, a.defringe, a.sdk_deflicker, c.accessory) == (False, False, 0, False, 0)
    a, c = ask(monkeypatch, "--plain", "--denoise", "--accessory", "auto", c=clip(state=4)); assert a.denoise and not a.fusion and c.accessory == 11


def test_each_can_be_turned_off(monkeypatch):
    a, c = ask(monkeypatch, "--no-fusion", "--no-denoise", "--no-defringe", "--no-sdk-deflicker", "--accessory", "none", c=clip(state=4), count=30, noted=range(30))
    assert (a.fusion, a.denoise, a.defringe, a.sdk_deflicker, c.accessory) == (False, False, 0, False, 0)


@pytest.mark.parametrize("camera, state, kind", [("X4", 4, 11), ("X4", 3, 10), ("X4", 0, 0), ("X5", 10, 9), ("X6", 0, 0), ("X4 Air", 0, 0)])
def test_accessory(monkeypatch, camera, state, kind):
    monkeypatch.setattr(guess, "pictures", lambda c: [None]); monkeypatch.setattr(guess, "_wet_x5", lambda p, t: 9); monkeypatch.setenv("INSTANT_SDK", "/nowhere")
    assert ask(monkeypatch, c=clip(camera, state))[1].accessory == kind


def test_accessory_says_what_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(guess, "pictures", lambda c: [None]); monkeypatch.setenv("INSTANT_SDK", "/nowhere")
    for more in ([], ["--accessory", "auto"]):
        assert ask(monkeypatch, *more, c=clip("X5"))[1].accessory == 0
        said = [l for l in capsys.readouterr().err.splitlines() if "dive case" in l]; assert len(said) == 1 and "INSTANT_SDK" in said[0]
    for more in (["--accessory", "none"], ["--plain"], ["--accessory", "lens-guard-a"]):
        assert ask(monkeypatch, *more, c=clip("X5"))[1].accessory == 11 * ("lens-guard-a" in more) and "dive case" not in capsys.readouterr().err


def test_accessory_says_what_was_found(monkeypatch, capsys):
    ask(monkeypatch, c=clip(state=4)); assert "lens-guard-a, as the clip notes; --accessory none leaves it out" in capsys.readouterr().err
    c = clip("X6"); c.meta["guard_detected_type"] = 2
    ask(monkeypatch, c=c); assert "lens-guard-s, as the camera's sensor noted" in capsys.readouterr().err


def test_deflicker_is_only_offered(monkeypatch, capsys):
    monkeypatch.setattr(sdknet, "folder", lambda path=None: Path("sdk"))
    assert not ask(monkeypatch, count=30, noted=range(30))[0].sdk_deflicker and "--sdk-deflicker" in capsys.readouterr().err
    assert not ask(monkeypatch, count=30)[0].sdk_deflicker and "flicker" not in capsys.readouterr().err
    assert ask(monkeypatch, "--sdk-deflicker", count=30, noted=range(30))[0].sdk_deflicker

@pytest.mark.parametrize("how", ("auto", "50", "60"))
def test_our_deflicker_replaces_the_sdks(monkeypatch, how):
    monkeypatch.setattr(sdknet, "folder", lambda path=None: Path("sdk"))
    a, _ = ask(monkeypatch, "--deflicker", how, count=30, noted=range(30)); assert a.deflicker == how and not a.sdk_deflicker
    with pytest.raises(SystemExit, match="choose one"): ask(monkeypatch, "--deflicker", how, "--sdk-deflicker", count=30)
    with pytest.raises(SystemExit, match="not for photos"): ask(monkeypatch, "--deflicker", how, c=clip(photo=True))


def test_defringe(monkeypatch):
    assert ask(monkeypatch, "--sdk-defringe")[0].defringe == 0 and ask(monkeypatch, "--defringe", "80")[0].defringe == 80
    assert ask(monkeypatch, size=(1022, 510))[0].defringe == 0                  # it needs sizes that divide by 4


def test_photo_denoise_without_the_sdk(monkeypatch, tmp_path):
    def none(path=None): raise ValueError("no SDK")
    monkeypatch.setattr(sdknet, "folder", none)
    for iso, on in ((100, True), (800, False)):
        monkeypatch.setattr(cli.photodenoise, "iso", lambda jpeg: iso); assert ask(monkeypatch, c=clip(photo=True, tmp=tmp_path))[0].denoise == on


@pytest.mark.parametrize("path", sorted(Path(cli.__file__).parent.glob("*.py")), ids=lambda p: p.stem)
def test_no_name_is_defined_twice(path):
    """Two branches that each add a function of the same name merge without a conflict, and the later one silently wins"""
    body = ast.parse(path.read_text()).body
    made = [n.name for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    brought = {a.asname or a.name.split(".")[0] for n in body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert len(made) == len(set(made)) and not brought & set(made)



def test_lens_colour(monkeypatch, tmp_path, capsys):
    """Measured once for a clip, and only where defringe is on and the camera may need it"""
    import numpy as np
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); asked = []; bad = np.zeros((2, 2, 26)); bad[0, 1, 20] = .6
    monkeypatch.setattr(cli.defringe, "measure", lambda c: asked.append(c) or bad)
    for camera, *options in ("X4",), ("X5", "--plain"), ("X5", "--no-defringe"), ("X5", "--sdk-defringe"): assert ask(monkeypatch, *options, c=clip(camera, tmp=tmp_path))[1].lateral is None
    assert not asked
    c = clip("X5", tmp=tmp_path)
    for _ in range(2): assert (ask(monkeypatch, c=c)[1].lateral == bad).all()
    assert len(asked) == 1 and "up to 1.2 pixels" in capsys.readouterr().err
    (tmp_path / "a.insv").write_bytes(b"other"); monkeypatch.setattr(cli.defringe, "measure", lambda c: 0 * bad); assert ask(monkeypatch, c=clip("X5", tmp=tmp_path))[1].lateral is None
    def fails(c): raise ValueError("no picture")
    (tmp_path / "a.insv").write_bytes(b"a third"); monkeypatch.setattr(cli.defringe, "measure", fails); assert ask(monkeypatch, c=clip("X5", tmp=tmp_path))[1].lateral is None and "no picture" in capsys.readouterr().err
