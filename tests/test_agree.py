"""Runs that must give the same pictures: twice the same command, any number of workers, either decoder, a frame alone or among others."""
import numpy as np, pytest
from instant import render
from test_known_answer import frames, instant, made           # noqa: F401, the fixture

HOW = ["--plain", "--stitch", "template"]

def same(a, b): return a.keys() == b.keys() and all((a[n] == b[n]).all() for n in a)

@pytest.mark.parametrize("how", [HOW, []], ids=["template", "defaults"])
def test_twice_and_on_the_cpu(made, tmp_path, how):
    a, b, c = (frames(made["shaking"], tmp_path / k, *how, count=6, size=(1024, 512), INSTANT_DECODE=d) for k, d in (("a", "auto"), ("b", "auto"), ("c", "cpu")))
    assert same(a, b) and same(a, c)

@pytest.mark.parametrize("stitch", ["template", "optflow"])
def test_number_of_workers(made, tmp_path, stitch):
    from PIL import Image
    got = []
    for w in (1, 5):
        (tmp_path / str(w)).mkdir()
        render.frames(render.Clip.open(made["shaking"]), (1024, 512), tmp_path / str(w) / "%d.png", 0, 6, ["-start_number", "0"], workers=w, stitch=stitch)
        got.append({n: np.asarray(Image.open(tmp_path / str(w) / f"{n}.png")) for n in range(6)})
    assert same(*got)

@pytest.mark.parametrize("n", [1, 13])
def test_frame_alone(made, tmp_path, n):
    many = frames(made["shaking"], tmp_path / "a", *HOW, count=16, size=(1024, 512))
    assert (many[n] == frames(made["shaking"], tmp_path / "b", *HOW, start=n, count=1, size=(1024, 512))[n]).all()
