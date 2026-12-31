"""Where the SDK removes flicker, against its log, and what it makes of it, against what its encoder got (`-enable_deflicker`, video export).
fl_x6_1: as the clip says; flf_*: with intervals put in place of the clip's in the running SDK. Needs the SDK, for the network"""
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import pytest

from instant import adjust, blockdenoise, deflicker, detour, render, sdkdeflicker, sdknet

ROOT = Path(__file__).parent.parent
O, SDK = ROOT / ".oracle", ROOT / ".sdk/sdk"
pytestmark = pytest.mark.usefixtures("networks")
CLIPS = dict(l.split("\t") for l in (O / "clips.txt").read_text().splitlines()) if (O / "clips.txt").exists() else {}


@pytest.mark.parametrize("k", CLIPS)
def test_intervals(k):
    c = render.Clip.open(CLIPS[k])
    assert [(a, round(b, 1)) for a, b in deflicker.intervals(c)] == ([(0, 10810.8)] if k == "x6" else [])
    step = sdkdeflicker.step(c, 0, 14, None)
    assert isinstance(step, detour.OnCpu) if k == "x6" else step is None


def _ours(k, count, out, **options):
    c = render.Clip.open(CLIPS[k])
    network = lambda: sdknet.Motion(sdknet.folder(SDK))
    render.video(c, (1024, 512), out, 0, count, ["-f", "rawvideo"], workers=2, sound="none", ten=True, deflicker=sdkdeflicker.step(c, 0, count, network), **{"stitch": "template", **options})
    return np.fromfile(out, "<u2" if c.ten_bit else "u1").reshape(count, -1)


def _compare(capture, ours, lost=()):
    """lost: frames that the SDK leaves out"""
    kept = [i for i in range(len(ours)) if i not in lost]
    n = len(list((O / capture).glob("enc*_0.bin")))
    for q, i in zip(range(n), kept):
        sdk = np.concatenate([np.fromfile(O / capture / f"enc{q}_{p}.bin", ours.dtype) for p in range(3)])
        assert np.array_equal(sdk, ours[i]), f"frame {i}"


def needs(capture, k):
    return pytest.mark.skipif(k not in CLIPS or not (O / capture).exists() or not SDK.exists(), reason="no capture")


@needs("denoise_fl_x6_1", "x6")
def test_x6(tmp_path):
    _compare("denoise_fl_x6_1", _ours("x6", 18, tmp_path / "o.yuv"))


@needs("denoise_fl_x6_mix", "x6")
def test_with_denoise_and_sliders(tmp_path):
    passes = adjust.passes(adjust.check({"exposure": 20, "saturation": 30, "warmth": -25}))
    _compare("denoise_fl_x6_mix", _ours("x6", 24, tmp_path / "o.yuv", denoise=True, passes=passes))


@pytest.mark.parametrize("k", ["x6", "x4"])
def test_start_and_stop(k, tmp_path, monkeypatch):
    if k not in CLIPS or not (O / f"denoise_flf_{k}").exists() or not SDK.exists():
        pytest.skip("no capture")
    at = lambda n: float(n * 1000 / Fraction(render.Clip.open(CLIPS[k]).rate))
    monkeypatch.setattr(deflicker, "intervals", lambda c: [(at(2), at(5)), (at(7), at(13))])
    ours = _ours(k, 24, tmp_path / "o.yuv")
    _compare(f"denoise_flf_{k}", ours, lost=(6, 14))
    assert np.array_equal(ours[6], ours[5]) and np.array_equal(ours[14], ours[13])


@pytest.mark.skipif("x4" not in CLIPS, reason="no clip")
def test_short(monkeypatch):
    monkeypatch.setattr(deflicker, "intervals", lambda c: [(0, 70)])
    with pytest.raises(ValueError, match="4 frames"):
        sdkdeflicker.step(render.Clip.open(CLIPS["x4"]), 0, 20, None)


@needs("denoise_fl_x6_1", "x6")
def test_two_steps_on_the_cpu(tmp_path, monkeypatch):
    """The denoiser gives the same on the CPU, so the picture after both must be the same too"""
    a = _ours("x6", 8, tmp_path / "a.yuv", denoise=True)
    monkeypatch.setattr(blockdenoise, "step", lambda c, size, start: detour.OnCpu(lambda pictures: blockdenoise._pictures(c, size, blockdenoise.table(c), (blockdenoise.iso(blockdenoise.isos(c), float(n * 1000 / Fraction(c.rate))) for n in range(99)), pictures)))
    assert np.array_equal(a, _ours("x6", 8, tmp_path / "b.yuv", denoise=True))


def test_still_pictures():
    """Pictures that do not change stay as they are, whatever the network says"""
    still = [np.random.default_rng(0).integers(0, 256, s, np.uint8) for s in ((544, 960), (272, 480), (272, 480))]
    still = [cv2.blur(p, (31, 31)) for p in still]
    out = list(sdkdeflicker.filtered(lambda a, b: np.zeros((136, 240, 2), np.float32), [still] * 6))
    assert len(out) == 6 and all(np.array_equal(a, b) for f in out for a, b in zip(f, still))


@needs("denoise_fl_x6_ai", "x6")
def test_with_the_ai_stitch(tmp_path, monkeypatch):
    monkeypatch.setenv("INSTANT_SDK", str(SDK))
    _compare("denoise_fl_x6_ai", _ours("x6", 18, tmp_path / "o.yuv", stitch="sdk-ai"))
