"""What must hold for each step whatever the look: directions and limits, no exact colours."""
import numpy as np, pytest
from instant import blockdenoise, render
import synthetic as s
from test_known_answer import frames, instant, made           # noqa: F401, the fixture

PLAIN = ["--plain", "--stitch", "template"]

@pytest.fixture(scope="module")
def shot(made, tmp_path_factory):
    """One frame with the given options"""
    d, seen = tmp_path_factory.mktemp("shot"), {}
    def take(*how):
        if how not in seen: seen[how] = frames(made["still"], d / str(len(seen)), *PLAIN, *how, count=1, size=(1024, 512))[0].astype(int)
        return seen[how]
    return take

light = lambda p: p @ [.2126, .7152, .0722]
colour = lambda p: np.ptp(p, -1)

def test_nothing_changes_at_0(shot):
    assert (shot() == shot(*(x for k in ("exposure", "contrast", "highlights", "shadows", "saturation", "vibrance", "warmth", "tint", "definition") for x in (f"--{k}", 0)))).all()
    assert (shot() == shot("--enhance", "vivid", "--enhance-strength", 0)).all()

@pytest.mark.parametrize("name", ["exposure", "brightness"])
def test_brighter_is_never_darker(shot, name):
    low, same, high = (light(p) for p in (shot(f"--{name}", -40), shot(), shot(f"--{name}", 40)))
    assert (high >= same - 1).all() and (low <= same + 1).all() and high.mean() > same.mean() + 5 > low.mean() + 10

def test_saturation(shot):
    grey = colour(shot()) <= 2
    assert grey.mean() > .3 and colour(shot("--saturation", 60))[grey].max() <= 6                  # what is grey stays grey
    assert colour(shot("--saturation", -100)).max() <= 3
    assert colour(shot("--saturation", 60)).mean() > colour(shot()).mean() > colour(shot("--saturation", -50)).mean()

def test_warmth_and_tint(shot):
    red_blue, green = lambda p: (p[..., 0] - p[..., 2]).mean(), lambda p: (p[..., 1] - (p[..., 0] + p[..., 2]) / 2).mean()
    assert red_blue(shot("--warmth", 50)) > red_blue(shot()) + 2 > red_blue(shot("--warmth", -50)) + 4
    assert abs(green(shot("--tint", 50)) - green(shot("--tint", -50))) > 2

def test_contrast_and_definition(shot):
    assert light(shot("--contrast", 50)).std() > light(shot()).std() > light(shot("--contrast", -50)).std()
    fine = lambda p: np.abs(np.diff(light(p), axis=1)).mean()
    assert fine(shot("--definition", 80)) > fine(shot()) * 1.03

@pytest.mark.parametrize("look", ["natural", "vivid"])
def test_enhance_keeps_the_picture(shot, look):
    a, b = light(shot()), light(shot("--enhance", look))
    assert np.corrcoef(a.ravel(), b.ravel())[0, 1] > .95 and abs(a.mean() - b.mean()) < 40
    assert (b > 254).mean() < .02 + (a > 254).mean() and (b < 1).mean() < .02 + (a < 1).mean()

def test_seam_weights(made):
    for name in made:
        c = render.Clip.open(made[name]); t = render.Template(c, (1024, 512))
        for n in (0, 9):
            _, maps = t.tables(*t.geometry(n), n)
            w = maps[4 * render.MAP[1]:5 * render.MAP[1]]                      # the left lens's; the right one has the rest up to 1
            assert w.min() == 0 and w.max() == 1
            assert .4 < w.mean() < .6
            assert np.abs(np.diff(w, axis=1)).max() < .7                       # no sudden change of lens beside a pixel of the map

@pytest.mark.parametrize("deep", [False, True])
def test_denoise(deep):
    """Seven frames of a moving picture with noise in them"""
    most, kind = (1023, np.uint16) if deep else (255, np.uint8)
    rng, (h, w) = np.random.default_rng(3), (256, 512)
    y, x = np.mgrid[:h, :w + 32]
    clean = np.where((x // 64 + y // 64) % 2, .7, .35) + .05 * np.sin(x / 9)
    noisy = lambda p, z: np.clip(np.rint((p + rng.normal(0, .02, p.shape)) * most), 0, most).astype(kind)
    plane = [[noisy(clean[:, 2 * n:2 * n + w], 1), *(noisy(np.full((h // 2, w // 2), .5), 1) for _ in "uv")] for n in range(7)]
    f = [blockdenoise.Frame(blockdenoise.half(p[0]), 800, p) for p in plane]
    got, true = blockdenoise.denoise(f, 3, "x4_common"), clean[:, 6:6 + w]
    off = lambda p: (p.astype(float) / most - true)
    before, after = off(plane[3][0]), off(got[0])
    assert after.std() < .8 * before.std() and got[1].std() < .8 * plane[3][1].std()
    edge = np.abs(np.diff(true, axis=1)) > .2
    assert np.abs(np.diff(got[0].astype(float) / most, axis=1))[edge].mean() > .95 * np.abs(np.diff(true, axis=1))[edge].mean()
    assert abs(after.mean()) < .004

def test_fusion_evens_out_the_lenses(made, tmp_path):
    """The made-up lenses are equally bright, so there is nothing to do"""
    a, b = (frames(made["still"], tmp_path / k, *PLAIN, *how, count=1, size=(1024, 512))[0].astype(int) for k, how in (("a", ()), ("b", ("--fusion",))))
    assert np.abs(a - b).mean() < .5
