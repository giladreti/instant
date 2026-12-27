"""The whole command line on a made-up clip whose right answer is known (synthetic.py): where things are, when they happen, and that they stay.
It says nothing about taste: colours may change as long as the marks can be told apart. Needs neither the SDK nor anyone's footage."""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pytest
from PIL import Image
import synthetic as s

SIZE, SEEN = (1920, 960), [0, 7, 19]            # frames that are looked at closely
LEVEL = ["red", "green", "blue", "magenta", "orange", "white"]       # yellow and cyan are on the seam

def instant(*a, **env):
    r = subprocess.run([sys.executable, "-m", "instant", *map(str, a)], capture_output=True, text=True, env={**os.environ, **env})
    assert r.returncode == 0, r.stderr[-2000:]
    return r

def frames(clip, out, *how, start=0, count=s.FRAMES, size=SIZE, **env):
    instant("frames", clip, out, "--size", "%dx%d" % size, "--start", start, "--count", count, *how, **env)
    return {n: np.asarray(Image.open(out / f"{n}.png").convert("RGB")) for n in range(start, start + count)}

@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp("made")
    with ThreadPoolExecutor(2) as both:
        return dict(zip(("still", "shaking"), both.map(lambda k: s.make(d / f"{k}.insv", k == "shaking", 400 if k == "shaking" else None), ("still", "shaking"))))

@pytest.fixture(scope="module")
def steady(made, tmp_path_factory):
    return frames(made["shaking"], tmp_path_factory.mktemp("steady"), "--plain", "--stitch", "template")

def track(pictures, name):
    """(degrees right, degrees up) from its place, per frame"""
    p = [s.find(v, name) for n, v in pictures.items() if n != s.FLASH]
    assert None not in p, f"{name} is lost"
    return np.array(p)

@pytest.mark.parametrize("name", s.MARKS)
def test_marks_are_where_they_were_painted(steady, name):
    at = track(steady, name)
    assert np.hypot(*at.T).mean() < .25                                   # a pixel is .19
    assert np.hypot(*(at - at.mean(0)).T).max() < .3                      # and stay there though the camera swings by 9 degrees

@pytest.mark.parametrize("stitch", ["template", "optflow", "dynamic"])
def test_still_camera(made, tmp_path, stitch):
    for n, p in frames(made["still"], tmp_path, "--plain", "--stitch", stitch, count=4).items():
        for name in s.MARKS: assert np.hypot(*s.find(p, name)) < (.15 if name in LEVEL else .4), (n, name)

def test_defaults_keep_the_places(made, tmp_path):
    for n, p in frames(made["shaking"], tmp_path, count=5).items():
        for name in s.MARKS: assert np.hypot(*s.find(p, name)) < .5, (n, name)

def test_stabilisation_is_what_holds_them(made, steady, tmp_path):
    free = frames(made["shaking"], tmp_path, "--plain", "--stitch", "template", "--no-flowstate")
    spread = lambda pictures: np.mean([np.ptp(np.array([f for n, p in pictures.items() if n != s.FLASH and (f := s.find(p, m, 25))]), 0).max() for m in ("red", "green", "blue")])
    assert spread(free) > 10 * spread(steady)

def test_lines_cross_the_seam(steady):
    """The painted parallels, followed from 20 degrees before the seam to 20 behind it"""
    h, w = SIZE[1], SIZE[0]
    for n in SEEN:
        light = steady[n].astype(float).sum(-1)
        for middle in (90, -90):
            for lat in (-45, -30, 15, 30, 60):
                if middle == 90 and lat == 60: continue                    # the white mark is there
                x = ((np.arange(middle - 20, middle + 20, .5) + 180) * w / 360).astype(int)
                x = x[abs(((x + .5) * 360 / w - 180 + 7.5) % 15 - 7.5) > 2.5]          # not where a meridian crosses
                up = 90 - (np.arange(h) + .5) * 180 / h
                k = abs(up - lat) < 3
                v = light[k][:, x]; v = np.clip(v - np.median(v, 0) - 25, 0, None)
                y = (v * up[k][:, None]).sum(0) / v.sum(0)
                assert abs(y - lat).max() < .4, (n, middle, lat)
                assert abs(np.diff(y)).max() < .3, (n, middle, lat)

@pytest.mark.parametrize("yaw,pitch,name", [(0, 0, "red"), (45, 30, "green"), (-150, -10, "orange")])
def test_flat_view_looks_where_it_is_told(made, tmp_path, yaw, pitch, name):
    p = frames(made["still"], tmp_path, "--plain", "--stitch", "template", "--view", "perspective", "--yaw", yaw, "--pitch", pitch, "--fov", 60, "--distance", 0, count=1, size=(640, 480))[0]
    k = np.linalg.norm(p.astype(float) - s.MARKS[name][2], axis=-1) < 60
    y, x = np.nonzero(k)
    assert np.hypot(x.mean() - 319.5, y.mean() - 239.5) < 2 and 400 < k.sum()
    across = 2 * np.degrees(np.arctan(np.ptp(x) / 2 / (240 / np.tan(np.radians(30)))))
    assert abs(across - 2 * s.RADIUS) < .6

def test_clip_that_lacks_something(made, tmp_path):
    """The still one has no notes about sensitivity: a default that needs them is left out, one that was asked for is refused"""
    assert "no denoise" in instant("video", made["still"], tmp_path / "a.mp4", "--size", "1024x512", "--count", 2).stderr
    with pytest.raises(AssertionError, match="sensitive"): instant("video", made["still"], tmp_path / "b.mp4", "--size", "1024x512", "--count", 2, "--denoise")

@pytest.fixture(scope="module")
def film(made, tmp_path_factory):
    out = tmp_path_factory.mktemp("film") / "a.mp4"
    instant("video", made["shaking"], out, "--size", "1024x512")
    return out

def probe(path, *what):
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-count_packets", *what, str(path)], capture_output=True, check=True).stdout)

def test_video_is_whole(film):
    """A whole clip shows its last picture twice, as the SDK's exports do"""
    v, a = (next(t for t in probe(film, "-show_streams")["streams"] if t["codec_type"] == k) for k in ("video", "audio"))
    assert (int(v["nb_read_packets"]), v["width"], v["height"], v["r_frame_rate"]) == (s.FRAMES + 1, 1024, 512, "30/1")
    assert (v["color_range"], v["color_space"], v["color_primaries"], v["color_transfer"]) == ("pc", "bt709", "bt709", "bt709")
    assert abs(float(v["duration"]) - (s.FRAMES + 1) / s.RATE) < .001 and -.03 < float(a["duration"]) - float(v["duration"]) < .001

def test_flash_and_beep_coincide(film):
    raw = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-i", str(film), *a, "-"], capture_output=True, check=True).stdout
    light = np.frombuffer(raw("-map", "0:v", "-vf", "scale=64:32,format=gray", "-f", "rawvideo"), np.uint8).reshape(-1, 32, 64).mean((1, 2))
    assert light.argmax() == s.FLASH and light[s.FLASH] > np.delete(light, s.FLASH).max() + 40
    sound = abs(np.frombuffer(raw("-map", "0:a", "-ac", "1", "-ar", "48000", "-f", "f32le"), np.float32))
    loud = np.nonzero(sound > .25)[0] / 48000
    assert abs(loud[0] - s.FLASH / s.RATE) < .006 and abs(loud[-1] - (s.FLASH + 1) / s.RATE) < .006
