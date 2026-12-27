"""Rules our own enhancement keeps, whatever its colours are set to."""
import cv2, numpy as np, pytest
pytest.importorskip("pyopencl")
from clpasses import Passes
from instant import enhance

W, H = 1024, 512

def run(a, *how): return Passes(enhance.passes(*how)[0], a.shape[1::-1])(a)

def scene(w=W, dark=0.):
    """Sky, sun, ground with detail, a grey road and a patch of skin"""
    h = w // 2; y, x = np.mgrid[0:h, 0:w] / h; rng = np.random.default_rng(1); a = np.empty((h, w, 3))
    a[:] = np.where(y[..., None] < .5, [.35, .55, .9], [.25, .3, .15]); a += .15 * np.sin(2 * np.pi * x)[..., None] * (y > .5)[..., None]
    a[(x - .6) ** 2 + (y - .3) ** 2 < .005] = 1; a[(abs(x - 1) < .2) & (y > .6)] = .4; a[(abs(x - 1.6) < .1) & (abs(y - .6) < .1)] = .8, .6, .5
    a += cv2.resize(rng.normal(0, .02, (128, 256, 3)), (w, h), interpolation=1)
    return np.clip(a * (1 - dark) * 255, 0, 255).round().astype(np.uint8)

ODD = {"black": np.zeros((H, W, 3), np.uint8), "white": np.full((H, W, 3), 255, np.uint8), "red": np.full((H, W, 3), (255, 0, 0), np.uint8),
       "noise": np.random.default_rng(2).integers(0, 256, (H, W, 3), np.uint8), "scene": scene(), "night": scene(dark=.85)}

@pytest.mark.parametrize("style", enhance.STYLES)
@pytest.mark.parametrize("name", ODD)
def test_curve(name, style):
    """It rises, never by much more than the picture did, and black and white stay"""
    p = Passes(enhance.passes(style)[0], (W, H)); out = p(ODD[name]); c = p.data["curve"][0, :, 0] / 65535; d = np.diff(c) * 255
    assert (d >= -1e-3).all() and d.max() < 3 and c[0] == 0 and c[-1] > .99
    if name in ("black", "white"): assert abs(out.astype(int) - ODD[name]).max() <= 1

@pytest.mark.parametrize("style", enhance.STYLES)
def test_sides_meet(style):
    """Turning the camera turns the result: nothing happens at the left and right edges"""
    a = scene(); d = np.roll(run(a, style), 332, 1).astype(int) - run(np.roll(a, 332, 1), style)
    assert abs(d).max() <= 1

def test_poles_count_by_area():
    """The lowest rows are a quarter of a percent of the sphere, but five percent of the picture"""
    a = scene(); b = a.copy(); b[-H // 32:] = 255, 0, 0
    c = [None, None]
    for i, x in enumerate((a, b)): p = Passes(enhance.passes()[0], (W, H)); p(x); c[i] = p.data["curve"][0].astype(int)
    assert abs(c[0] - c[1]).max() < 65535 * .01

def test_grey_stays_grey():
    g = np.repeat(scene()[..., 1:2], 3, 2); out = run(g, "vivid").astype(int)
    assert (out.max(-1) - out.min(-1)).max() <= 1

def test_warm_light_is_kept():
    """A blue cast is removed further than a warm one"""
    g = np.repeat(scene()[..., 1:2], 3, 2).astype(float); left = []
    for cast in ((.93, 1, 1.07), (1.07, 1, .93)):
        a = np.clip(g * cast, 0, 255).round().astype(np.uint8); out = run(a).astype(float); part = lambda v: abs(v[..., 0].mean() - v[..., 2].mean()) / v[..., 1].mean()
        left.append(part(out) / part(a))
    assert left[0] < .8 and left[0] < left[1] < 1.05

@pytest.mark.parametrize("style", enhance.STYLES)
@pytest.mark.parametrize("tint", ((1, .97, .92), (1, 1, 1), (.75, .9, 1)))
def test_bright_stays_bright(style, tint):
    """In a grey picture, whose bright parts are lifted, a cloud that shades from grey to nearly white still does"""
    a = np.full((H, W, 3), 165, np.uint8); a[100:300] = np.linspace(120, 255, W)[None, :, None] * tint
    y = cv2.blur(run(a, style) @ [.2126, .7152, .0722], (9, 9))[200]
    assert np.diff(y[20:-20:16]).min() > -.3

def test_black_clothes_on_snow():
    """What is nearly black in a bright picture keeps its folds"""
    a = np.full((H, W, 3), 190, np.uint8); a[200:400, 300:500] = np.tile(np.repeat(np.arange(4, 24, 2), 20), 1)[None, :, None]
    out = run(a, "vivid")[220:380, 310:490]
    assert out.min() > 0 and out.mean() > .5 * a[220:380, 310:490].mean() and (np.diff(out[80, 5::20, 0].astype(int)) >= 0).all()

def test_noise():
    """A flat wall gets no noisier than its brightening alone makes it"""
    a = np.clip(np.random.default_rng(4).normal(90, 2, (H, W, 3)), 0, 255).round().astype(np.uint8); out = run(a, "vivid").astype(float)
    assert (out @ [.2126, .7152, .0722]).std() < 1.35 * (a @ [.2126, .7152, .0722]).std() * max(1, out.mean() / a.mean())

def test_strength():
    a = scene(); full, half = (run(a, "vivid", s).astype(float) for s in (100, 50))
    assert enhance.passes("natural", 0) == [] and abs(half - (a + full) / 2).max() <= 1.01

def test_no_jumps():
    """The light goes from one frame to the next to half; the enhancement follows over a second, not at once"""
    p = Passes(enhance.passes()[0], (W, H)); curves = []
    for i in range(enhance.MEMORY + 2): p(scene(dark=.5 if i else 0.)); curves.append(p.data["curve"][0, :, 0] / 257)
    step = abs(np.diff(curves, axis=0)).max(1); total = abs(curves[-1] - curves[0]).max()
    assert total > 2 and step.max() < total / 10 and step[-1] < .01

def test_same_at_every_size():
    small, big = run(scene(1024)), run(scene(2048)); assert abs(cv2.resize(big, (1024, 512), interpolation=cv2.INTER_AREA).astype(int) - small).mean() < 1

def test_check():
    for bad in (("loud", 50), ("vivid", 101), ("vivid", -1), ("vivid", True), ("vivid", 1.5)):
        with pytest.raises(ValueError): enhance.passes(*bad)
