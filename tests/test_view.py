"""Flat views against the viewer code in the SDK's library: its matrices and its shaders. Both run in processes of their own, as the library
wants its folders in LD_LIBRARY_PATH and brings an OpenGL loader along."""
import json
import math
import os
import random
import subprocess
import sys
from pathlib import Path
import numpy as np, pytest
from instant import render, view
R = Path(__file__).resolve().parent.parent
sdk = pytest.mark.skipif(not (R / ".sdk/sdk/lib/libMediaSDK.so").exists(), reason="no SDK")

def run(code):
    env = {**os.environ, "LD_LIBRARY_PATH": f"/usr/lib/x86_64-linux-gnu:{R}/.sdk/lib:{R}/.sdk/sdk/lib", "PYTHONPATH": f"{R}/tests:{R}/src"}
    p = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True); assert p.returncode == 0, p.stderr[-1500:]
    return json.loads(p.stdout.splitlines()[-1])

def some(n):
    random.seed(1); sizes = (1920, 1080), (1080, 1920), (1000, 1000), (1366, 768), (854, 480), (2160, 3840), (1081, 1920)
    return [(random.choice(sizes), [random.uniform(-180, 180), random.uniform(-90, 90), random.uniform(-180, 180), random.uniform(10, 170), random.choice([0, .01, random.uniform(0, 1.8)]), random.random() < .6]) for _ in range(n)]

@sdk
def test_matrices():
    """HybridProjectionParam::Build and IsValidCameraYFovInPanini, called with 600 views"""
    looks = some(600)
    got = run(f"""import json, sdkview; from instant.view import View
out = []
for size, v in {looks!r}:
    b = sdkview.build(View(*v), size); out.append([sdkview.fits(View(*v), size), b['first'].tolist(), b['params'].tolist()])
print(); print(json.dumps(out))""")
    seen = [0, 0]
    for (size, v), (fits, first, params) in zip(looks, got):
        v = view.View(*v); panini, x, y = view.scale(v, size); axes = view.rotation(v); first, params = np.array(first), np.array(params); seen[panini] += 1
        assert view.fits(v, size[0] / size[1]) == fits and panini == (params[0, 0] == 4)
        if panini:
            assert abs(first[:3, :3] - axes).max() < 1e-6 and abs(params[1, 2] / params[1, 0] / x - 1) < 1e-6 and abs(params[1, 3] / params[1, 1] / y - 1) < 1e-6
        else:
            p = np.random.default_rng(0).normal(size=(50, 3)); p /= np.linalg.norm(p, axis=1)[:, None]; c = np.c_[p, np.ones(50)] @ first; q = p @ axes; z = v.distance - q[:, 2]
            assert abs(c[:, 3] - z).max() < 2e-6 and abs(c[:, 0] - q[:, 0] / x).max() < 2e-5 and abs(c[:, 1] - q[:, 1] / y).max() < 2e-5
    assert min(seen) > 50

@sdk
def test_presets_and_easing():
    names = {"7Fisheye": "fisheye", "11Perspective": "perspective", "8Asteroid": "small-world", "9MagicBall": "magic-ball"}
    a, b = run(f"import json, sdkview; o = [[list(map(float, sdkview.preset(n))) for n in {list(names)}], [sdkview.eased(i / 100) for i in range(101)]]; print(); print(json.dumps(o))")
    for (yaw, pitch, fov, distance), n in zip(a, names.values()):
        m = view.MODES[n]; assert np.allclose([yaw, pitch, fov, distance], [0, math.radians(m.pitch), math.radians(m.fov), m.distance], atol=1e-6)
    assert max(abs(view.ease(i / 100) - v) for i, v in enumerate(b)) < 1e-6

CLIPS = R / ".oracle/clips.txt"
@sdk
@pytest.mark.skipif(not CLIPS.exists(), reason="no clips")
@pytest.mark.parametrize("look", ["MODES['small-world']", "View(yaw=40, pitch=15, roll=20, fov=110, distance=.8)", "View(yaw=90, fov=110, distance=.8, panini=True)"])
def test_shader(look):
    """The SDK's shaders and its sphere with quads 16 times finer give the same picture up to rounding"""
    clip = dict(l.split("\t")[:2] for l in CLIPS.read_text().splitlines() if "\t" in l)["x4"].strip()
    share, worst = run(f"""import tempfile, cv2, glview; from instant import render; from instant.view import MODES, View
c = render.Clip.open({clip!r}); look = {look}
with tempfile.TemporaryDirectory() as d:
    render.frames(c, (640, 360), d + '/a.png', 10, 1, ['-update', '1'], stitch='template', look=look); a = cv2.imread(d + '/a.png')[..., ::-1].astype(int)
b = glview.draw(c, 10, (640, 360), look, 16); e = abs(a - b[..., :3]).max(-1)[b[..., 3] > 0]; print(); print([float((e > 1).mean()), int(e.max())])""")
    assert share < 1e-3 and worst <= 8

def test_move():
    m = view.path([{"time": 1, "yaw": 10}, {"time": 3, "yaw": 50, "fov": 30}, {"time": 4}], view.MODES["fisheye"])
    assert m.at(0) == m.at(1) == view.View(yaw=10, fov=view.MODES["fisheye"].fov, distance=.6) and m.at(9) == m.at(3) == view.View(yaw=50, fov=30, distance=.6)
    assert abs(m.at(2).yaw - 30) < 1e-9 and m.at(1.5).yaw < 20
    for bad in ([], {}, [1], [{"yaw": 1}], [{"time": 1}, {"time": 1}], [{"time": 0, "fov": 200}], [{"time": 0, "zoom": 2}], [{"time": 0, "yaw": "1"}]):
        with pytest.raises(ValueError): view.path(bad)
