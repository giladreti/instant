"""The colour report's numbers on made-up pictures with known answers, its page, and what it renders again"""
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

import browser
import synthetic

sys.path.append(str(Path(__file__).parents[1] / "tools/colours"))
import colour_report as report           # noqa: E402

plain = lambda *rgb: np.full((320, 480, 3), rgb, np.uint8)
RAMP = np.repeat(np.linspace(20, 235, 480).round().astype(np.uint8)[None, :, None], 320, 0).repeat(3, 2)
near = lambda v: pytest.approx(v, abs=.05)

def test_the_same():
    n, d = report.measure(RAMP, RAMP.copy())
    assert d["most"] == d["mean"] == d["changed"] == 0 and all(a == b for a, b in n.values())

def test_brightness_and_contrast():
    a = plain(50, 50, 50); a[:, 240:] = 150
    n, d = report.measure(a, a + 10)
    assert n["brightness"] == [near(100), near(110)] and n["contrast"] == [near(50), near(50)] and d["most"] == 10 and d["changed"] == 100
    assert report.measure(plain(255, 0, 0), plain(0, 255, 0))[0]["brightness"] == [near(.2126 * 255), near(.7152 * 255)]

def test_local_contrast_is_not_contrast():
    fine = RAMP.copy(); fine[::16, :] = fine[::16, :] // 2
    n, _ = report.measure(RAMP, fine)
    assert n["local contrast"][1] > 3 * n["local contrast"][0] and n["contrast"][1] < 1.1 * n["contrast"][0]

def test_clipped():
    a, b = plain(100, 100, 100), plain(100, 100, 100)
    b[:80] = 0; b[80:112] = 255; b[112:128] = 255, 90, 90                     # a quarter, a tenth, a twentieth
    n, _ = report.measure(a, b)
    assert n["black"] == [0, near(25)] and n["white"] == [0, near(10)] and n["clipped"] == [0, near(40)]

def test_saturation():
    n, _ = report.measure(plain(255, 0, 0), plain(128, 128, 128))
    assert n["saturation"] == [pytest.approx(104.55, abs=.1), near(0)]        # red in Lab is 53.2, 80.1, 67.2

def test_colour_of_greys():
    a = plain(128, 128, 128); a[:160] = 200, 40, 40
    b = a.copy(); b[160:] = 138, 128, 108
    b[:160] = 40, 40, 200                                                   # not grey before, so it must not count
    n, d = report.measure(a, b)
    want = report.lab(plain(138, 128, 108))[0, 0]
    assert n["blue to yellow"] == [near(0), pytest.approx(want[2], abs=.3)] and want[2] > 5 and 48 < d["neutral"] < 51
    assert n["green to magenta"][1] == pytest.approx(want[1], abs=.3)
    assert report.measure(plain(128, 128, 128), plain(128, 118, 128))[0]["green to magenta"][1] > 3
    assert report.measure(plain(200, 40, 40), plain(200, 40, 40))[0]["blue to yellow"] == [None, None]

@pytest.mark.parametrize("sigma", [1.5, 4])
def test_noise(sigma):
    grain = np.random.default_rng(1).normal(0, 1, RAMP.shape[:2])[..., None]
    noisy = lambda a, s: (a + s * grain).round().clip(0, 255).astype(np.uint8)
    slope = RAMP // 8 + 100                                                 # a slope is not noise
    n, d = report.measure(noisy(slope, sigma), noisy(slope, 2 * sigma))
    assert n["noise"] == [pytest.approx(sigma, rel=.1), pytest.approx(2 * sigma, rel=.1)] and d["flat"] > 80
    stripes = plain(60, 60, 60); stripes[:, (np.arange(480) // 12) % 2 == 1] = 180
    assert report.measure(stripes, stripes)[0]["noise"] == [None, None]

def test_largest_difference():
    b = RAMP.copy(); b[200, 300, 1] ^= 64
    _, d = report.measure(RAMP, b)
    assert d["most"] == 64 and d["at"] == (300, 200) and 0 < d["changed"] < .001

def test_scenes(tmp_path):
    (tmp_path / "a b.insv").write_bytes(b"x")
    f = tmp_path / "scenes.txt"
    f.write_text("# mine\n\none 'a b.insv' 1.5 --yaw 30   # to the right\ntwo 'a b.insv' 0 --exposure 10\nthree 'a b.insv' 0 --view=fisheye\n")
    clip = tmp_path / "a b.insv"
    assert report.scenes(f) == [("one", clip, 1.5, ["--yaw", "30"]), ("two", clip, 0, ["--view", "perspective", "--exposure", "10"]), ("three", clip, 0, ["--view=fisheye"])]
    for bad, why in ("one", "line 1"), ("one 'a b.insv' x", "line 1"), ("one 'a b.insv' nan", "line 1"), ("one c.insv 0", "no file"), ("one 'a b.insv' 0\none 'a b.insv' 1", "line 2"), ("#", "no scenes"):
        f.write_text(bad)
        with pytest.raises(ValueError, match=why): report.scenes(f)

@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Runs the tool with a stand-in for the renderer; gives how many pictures that made, and the page"""
    (tmp_path / "a.insv").write_bytes(b"x")
    (tmp_path / "s.txt").write_text("calm a.insv 0\n<b>odd</b> a.insv 1\nbright a.insv 2\n")
    def render(tree, jobs, folder, told):
        failed = {}
        for job, clip, second, options in jobs:
            a = RAMP.copy()
            if "--enhance" in options and second: a[:, :, 2] //= int(second) + 1
            if "--bad" in options and second == 1: failed[job] = "no <such> option"
            else: cv2.imwrite(str(folder / f"{job}.png"), a[..., ::-1])
            told(job, failed.get(job), 1.)
        return failed
    monkeypatch.setattr(report, "render", render)
    def go(*args):
        monkeypatch.setattr(sys, "argv", ["colour_report", str(tmp_path / "s.txt"), "-o", str(tmp_path / "out"), *args])
        report.main()
        return int(re.search(r"(\d+) pictures rendered", capsys.readouterr().out)[1]), (tmp_path / "out/report.html").read_text()
    go.folder = tmp_path
    return go

def test_renders_only_what_changed(run):
    assert run("--after=--enhance vivid")[0] == 6
    assert run("--after=--enhance vivid")[0] == 0
    assert run("--after=--enhance natural")[0] == 3                          # the originals are there
    with (run.folder / "s.txt").open("a") as f: f.write("new a.insv 3\n")
    assert run("--after=--enhance vivid")[0] == 2
    (run.folder / "a.insv").write_bytes(b"xy")
    assert run("--after=--enhance vivid")[0] == 8
    with pytest.raises(SystemExit, match="the same"): run()

def test_says_what_changed(run):
    text = run("--after=--enhance vivid")[1]
    top = text[text.index("Changed most"):text.index("<section")]
    assert top.index("bright") < top.index("&lt;b&gt;odd") < top.index("Did not change at all") < top.index("calm") and "<b>odd" not in text
    assert text.count("<img") == 5 and "Every pixel is the same" in text       # the same picture only once
    assert not re.search(r"\{\{|(src|href)=\"(?!data:|#)", text)               # nothing left open, nothing from elsewhere

def test_failure_is_told(run):
    text = run("--after=--bad 1")[1]
    assert "Could not be compared" in text and "after: no &lt;such&gt; option" in text and text.count("Every pixel is the same") == 2

def test_revision(tmp_path):
    try: tree, called = report.checkout("HEAD", tmp_path / "x")
    except (ValueError, subprocess.CalledProcessError): pytest.skip("no git here")
    assert (report.package(tree) / "kernels").is_dir() and called.startswith("HEAD: ")
    if not subprocess.run(["git", "-C", str(report.ROOT), "status", "--porcelain", "src"], capture_output=True, text=True).stdout:
        assert report.stamp(tree) == report.stamp(report.ROOT / "src")
    with pytest.raises(ValueError, match="no revision"): report.checkout("--no-such", tmp_path / "y")

@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_page_in_a_browser(run):
    run("--after=--enhance vivid")
    with browser.Browser((run.folder / "out/report.html").as_uri(), (1000, 800)) as b:
        b.wait("document.images.length==5&&[...document.images].every(i=>i.complete&&i.naturalWidth==480)")
        box = "(s=>{const r=document.querySelector(s).getBoundingClientRect();return[r.x,r.y,r.width,r.height]})"
        x, y, w, h = b.js(box + "('.before .pane')"); x2, y2, w2, _ = b.js(box + "('.after .pane')")
        assert x + w <= x2 and y == y2 and w == w2 and abs(w / h - 1.5) < .01     # side by side, the original left
        b.click("#lined"); b.js("document.querySelector('.line').scrollIntoView({block:'center'})")
        x, y, w, h = b.js(box + "('.pair')")
        assert b.js(box + "('.before .pane')") == b.js(box + "('.after .pane')")
        b.drag((x + w / 2, y + h / 2), (x + w / 4, y + h / 2))
        assert b.js("getComputedStyle(document.querySelector('.after')).clipPath").startswith("inset(0px 0px 0px 25")
        b.js("document.querySelector('.line').focus()"); b.key("ArrowRight")
        assert b.js("document.querySelector('.line').getAttribute('aria-valuenow')") == "27"
        b.click("#side"); b.call("Emulation.setDeviceMetricsOverride", width=600, height=800, deviceScaleFactor=1, mobile=False); b.click("#full")
        assert b.js("document.querySelector('.before img').getBoundingClientRect().width") == 480                          # a pixel for a pixel
        b.js("document.querySelector('.before .pane').scrollLeft=90"); b.wait("document.querySelector('.after .pane').scrollLeft==90")
        b.click("#rings"); assert b.js("getComputedStyle(document.querySelector('.ring')).display") == "block"
        assert not b.errors and not [u for u in b.requests if not u.startswith(("file:", "data:"))]

def test_really_rendered(tmp_path):
    """Two scenes and a failing one, a made-up clip"""
    synthetic.make(tmp_path / "a.insv", False)
    small = "--size 320x180 --plain --stitch template"
    (tmp_path / "s.txt").write_text(f"red a.insv 0 --fov 50 {small}\ngreen a.insv .1 --yaw 45 --pitch 30 --fov 50 {small}\nlate a.insv 99 {small}\n")
    go = lambda *a: subprocess.run([sys.executable, report.__file__, str(tmp_path / "s.txt"), "-o", str(tmp_path / "out"), *a], capture_output=True, text=True)
    r = go("--after=--saturation -100"); text = (tmp_path / "out/report.html").read_text()
    assert r.returncode == 0 and "6 pictures rendered" in r.stdout, r.stderr
    assert text.count("<img") == 4 and "before: instant: the clip has" in text
    pictures = [cv2.imread(str(f))[90, 160, ::-1].astype(int) for f in (tmp_path / "out/pictures").glob("*.png")]
    assert len(pictures) == 4 and sorted(int(np.ptp(p)) < 40 for p in pictures) == [False, False, True, True]         # the mark in the middle, and its colour gone
    r = go("--after-code", "HEAD", "--before=--exposure 0"); assert r.returncode == 0, r.stderr
    assert "Every pixel is the same" in (tmp_path / "out/report.html").read_text()
