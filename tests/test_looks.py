"""Rules the ready-made looks keep, whatever their values are set to"""
import cv2, numpy as np, pytest
pytest.importorskip("pyopencl")
from clpasses import Passes
from instant import cli, looks, project, render
from test_enhance import ODD, scene
from test_known_answer import made, frames, instant          # noqa: F401, the fixture

LUMA = [.2126, .7152, .0722]
def run(a, *how): return Passes(looks.passes(*how)[0], a.shape[1::-1])(a)

@pytest.mark.parametrize("name", looks.LOOKS)
@pytest.mark.parametrize("flat", (False, True))
def test_black_and_white_stay(name, flat):
    for a in ("black", "white"): assert abs(run(ODD[a], name, 100, flat).astype(int) - ODD[a]).max() <= 1

def test_bw_is_grey():
    for a in ODD.values(): assert np.ptp(run(a, "bw").astype(int), -1).max() == 0

def test_hdr_opens_shadows_and_holds_skies():
    a = np.full((512, 1024, 3), 40, np.uint8); a[:, 512:] = 215; y = run(a, "hdr", 100, True).astype(int)
    assert y[250, 200, 0] > 50 and y[250, 800, 0] < 210

def test_no_halo():
    """Beside a hard edge the two sides are as bright as far from it, but for a tenth of the step"""
    a = np.full((512, 1024, 3), 60, np.uint8); a[:, 512:] = 200
    for name in looks.LOOKS: y = run(a, name, 100, True)[250, :, 0].astype(int); assert abs(y[60:508] - y[250]).max() <= 14 and abs(y[516:960] - y[780]).max() <= 14, name

def test_brighter_stays_brighter():
    a = np.repeat(np.tile(np.linspace(0, 255, 1024), (512, 1))[..., None], 3, 2).round().astype(np.uint8)
    for name in looks.LOOKS: y = cv2.blur(run(a, name, 100, True)[250:251, :, 0].astype(np.float32), (9, 1))[0]; assert np.diff(y[8:-8:8]).min() > -.5, name

@pytest.mark.parametrize("name", looks.LOOKS)
def test_sides(name):
    """The sphere goes on behind its sides, an ordinary picture does not"""
    a = scene(); assert abs(np.roll(run(a, name), 332, 1).astype(int) - run(np.roll(a, 332, 1), name)).max() <= 1
    b = np.full((512, 1024, 3), 90, np.uint8); c = b.copy(); c[:, -40:] = 230
    assert abs(run(b, name, 100, True)[:, :60].astype(int) - run(c, name, 100, True)[:, :60]).max() == 0 < abs(run(b, name)[:, :60].astype(int) - run(c, name)[:, :60]).max()

def test_strength():
    a = scene(); full, half = (run(a, "hdr", s).astype(float) for s in (100, 50)); assert looks.passes("bw", 0) == [] and abs(half - (a + full) / 2).max() <= 1.01
    for bad in (("sepia", 50), ("hdr", 101), ("hdr", True)):
        with pytest.raises(ValueError): looks.passes(*bad)

def test_noise():
    a = np.clip(np.random.default_rng(4).normal(90, 2, (512, 1024, 3)), 0, 255).round().astype(np.uint8); out = run(a, "hdr").astype(float) @ LUMA
    assert out.std() < 1.4 * (a @ LUMA).std()

def test_command(made, tmp_path):
    """Sphere, flat view and project; at strength 0 nothing changes"""
    how = "--plain", "--stitch", "template"; take = lambda d, *o, size=(512, 256): frames(made["still"], tmp_path / d, *how, *o, count=1, size=size)[0].astype(int)
    assert (take("a") == take("b", "--look", "hdr", "--look-strength", 0)).all() and np.ptp(take("c", "--look", "bw"), -1).max() == 0
    grey = take("d", "--look", "bw", "--yaw", 20, size=(320, 180)); assert grey.shape == (180, 320, 3) and np.ptp(grey, -1).max() == 0
    project.save({"instant": 1, "clip": str(made["still"]), "size": "320x180", "options": {"plain": True, "stitch": "template"}, "shots": [{"name": "x", "end": .2, "keys": [{"time": 0, "yaw": 20}], "options": {"look": "bw"}}]}, tmp_path / "p.json")
    instant("render", tmp_path / "p.json", "-o", tmp_path / "out"); f = cv2.VideoCapture(str(tmp_path / "out/x.mp4")).read()[1].astype(int); assert np.ptp(f, -1).max() <= 2 and abs(f[..., 0] - grey[..., 0]).mean() < 4
