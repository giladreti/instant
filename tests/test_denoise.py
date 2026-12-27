"""Denoising against captures (.oracle/denoise_*); see docs/sdk/denoise.md for how they were made"""
import cv2
import numpy as np
import pytest
from fractions import Fraction
from pathlib import Path
from instant import adjust, blockdenoise, blockflow, denoise, render

ORACLE = Path(__file__).resolve().parent.parent / ".oracle"
CLIPS = "x4", "air", "air2", "x5", "x5b", "x6"
PATHS = dict(l.split("\t") for l in (ORACLE / "clips.txt").read_text().splitlines()) if (ORACLE / "clips.txt").exists() else {}


@pytest.mark.parametrize("k", [k for k in CLIPS if (ORACLE / f"denoise_pic_{k}_on").is_dir()])
def test_picture(k):
    """The SDK's own picture without denoising, denoised here"""
    files = sorted((ORACLE / f"denoise_pic_{k}").glob("*.png"))
    assert len(files) >= 12
    for f in files:
        ours = denoise.picture(cv2.imread(str(f), cv2.IMREAD_COLOR_RGB))
        assert (ours[..., :3] != cv2.imread(str(ORACLE / f"denoise_pic_{k}_on" / f.name), cv2.IMREAD_COLOR_RGB)).sum() == 0, f.name


@pytest.mark.parametrize("k", [k for k in CLIPS if (ORACLE / f"denoise_pic_{k}_on").is_dir()])
def test_frames(k, tmp_path):
    """From the clip, on the GPU"""
    clip = render.Clip.open(PATHS[k])
    render.frames(clip, (1024, 512), tmp_path / "%d.png", 0, 12, ["-start_number", "0"], True, 2, "template", passes=denoise.passes((1024, 512)))
    for n in range(12):
        ours, sdk = (cv2.imread(str(d / f"{n}.png"), cv2.IMREAD_COLOR) for d in (tmp_path, ORACLE / f"denoise_pic_{k}_on"))
        assert (ours != sdk).sum() == 0, n


LOOK = {"exposure": 30, "contrast": -25, "saturation": 40, "warmth": 20, "definition": 35}         # in the denoise_mix captures


@pytest.mark.parametrize("k", [k for k in ("x4", "x6") if (ORACLE / f"denoise_mixpic_{k}/11.png").exists()])
def test_frames_with_sliders(k, tmp_path):
    clip = render.Clip.open(PATHS[k])
    render.frames(clip, (1024, 512), tmp_path / "%d.png", 0, 12, ["-start_number", "0"], True, 2, "template", passes=[*denoise.passes((1024, 512)), *adjust.passes(LOOK)])
    for n in range(12):
        ours, sdk = (cv2.imread(str(d / f"{n}.png"), cv2.IMREAD_COLOR) for d in (tmp_path, ORACLE / f"denoise_mixpic_{k}"))
        assert (ours != sdk).sum() == 0, n


RUNS = [(k, f"denoise_enc_{k}", {}, 87 if k == "x5" else 14) for k in CLIPS] + [(k, f"denoise_mix_{k}", LOOK, 14) for k in ("x4", "x6")]


@pytest.mark.parametrize("k,capture,look,count", [pytest.param(*r, id=r[1]) for r in RUNS if (ORACLE / r[1] / f"enc{r[3] - 1}_2.bin").exists()])
def test_video(k, capture, look, count, tmp_path):
    """What the encoder gets. The SDK ran on one core: only then does it repeat itself. x5 is the whole clip"""
    clip = render.Clip.open(PATHS[k])
    render.video(clip, (1024, 512), tmp_path / "o.yuv", 0, count + 3, ["-f", "rawvideo"], True, 2, "template", sound="none", denoise=True, passes=adjust.passes(look))
    ours = np.fromfile(tmp_path / "o.yuv", "<u2" if clip.ten_bit else "u1").reshape(-1, 1024 * 512 * 3 // 2)
    for n in range(count):
        sdk = np.concatenate([np.fromfile(ORACLE / capture / f"enc{n}_{p}.bin", ours.dtype) for p in range(3)])
        assert np.array_equal(ours[n], sdk), n


FORCED = [("denoise_fo_x4a_common", "x4", "x4a_common", None), ("denoise_fo_x6_x4a", "x6", "x4a_common", None), ("denoise_fo_bad300", "x4", "x4_common", 300)]


@pytest.mark.parametrize("d, k, table, bad", [c for c in FORCED if (ORACLE / c[0] / "enc13_2.bin").exists()])
def test_forced(d, k, table, bad, tmp_path, monkeypatch):
    """What no clip of ours leads to, forced in the SDK with gdb: a table, an ISO by frame, and the limit for a badly matching block"""
    c = render.Clip.open(PATHS[k])
    iso = np.array([100, 150, 250, 400, 401, 600, 800, 1200, 1600, 1900, 2200, 3000, 5000, 6400, 900, 900, 900, 900], float)
    monkeypatch.setattr(blockdenoise, "table", lambda c: table)
    monkeypatch.setattr(blockdenoise, "isos", lambda c: (np.array([float(n / Fraction(c.rate) * 1000) for n in range(18)]), iso))
    if bad:
        flow = blockflow.flow
        monkeypatch.setattr(blockflow, "flow", lambda a, b: flow(a, b, 4 * bad))
    render.video(c, (1024, 512), tmp_path / "o.yuv", 0, 18, ["-f", "rawvideo"], True, 2, "template", sound="none", denoise=True)
    t = "<u2" if c.ten_bit else "u1"
    ours = iter(np.fromfile(tmp_path / "o.yuv", t).reshape(18, -1))
    sdk = [np.concatenate([np.fromfile(ORACLE / d / f"enc{n}_{p}.bin", t) for p in range(3)]) for n in range(14)]
    skipped = 0
    for s in sdk:
        while not np.array_equal(next(ours), s):
            skipped += 1
    assert skipped <= 1                                             # gdb missed a frame in two of the captures
