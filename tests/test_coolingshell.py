"""Cooling shell: the detector stage by stage, and whole exports with the shell's edge, against the running SDK.
Captures: .oracle/denoise_cool_KEY (gdb), denoise_cs_x4, denoise_csf_x4, denoise_csd_x4 (X4 with -enable_coolingshell; template, optical flow and dynamic) and
denoise_on_KEY_STITCH (copies of the X5 clips with field 105 of the metadata set to 2, the shell is on)."""
import json
from pathlib import Path

import numpy as np
import pytest

from instant import coolingshell, lens, meta, render

O = Path(__file__).parent.parent / ".oracle"
CLIPS = dict(l.split("\t") for l in (O / "clips.txt").read_text().splitlines()) if (O / "clips.txt").exists() else {}
SAID = {"x4": True, "air": False, "air2": False, "x5": False, "x5b": False, "x6": False}          # from the SDK's log
need = lambda *p: pytest.mark.skipif(not all((O / x).exists() for x in p), reason="no SDK capture")


@pytest.fixture(autouse=True)
def sdk(monkeypatch):
    monkeypatch.setenv("INSTANT_SDK", str(O.parent / ".sdk/sdk"))


@pytest.mark.parametrize("k", [pytest.param(k, marks=need("clips.txt", "../.sdk/sdk/bin/models/coolingshell")) for k in SAID])
def test_answer(k):
    c = render.Clip.open(CLIPS[k])
    assert coolingshell.on(c, True) == SAID[k]
    assert not coolingshell.on(c)


@pytest.mark.parametrize("k", [pytest.param(k, marks=need(f"denoise_cool_{k}/hog0.bin")) for k in ("x4", "x5", "x5b")])
def test_stages(k):
    d, c = O / f"denoise_cool_{k}", render.Clip.open(CLIPS[k])
    load = lambda n, t, *s: np.fromfile(d / f"{n}.bin", t).reshape(s)
    pics = [coolingshell._bgr(*p) for p in coolingshell.pictures(c)]
    h, w = pics[0].shape[:2]
    for i, p in enumerate(pics):
        assert np.array_equal(p, load(f"in{i}", "u1", h, w, 3))
    _, fov, _, _, _, bottoms = coolingshell.SHELLED[c.camera]
    uv = coolingshell.face(coolingshell.shelled(lens.parse(meta.offset(c.meta))[1], c.camera), fov)
    rounds = [n for n in range(3) if (d / f"map{n + 1}_1.bin").exists()]
    assert rounds
    for n in rounds:
        at = uv[bottoms[n] - 40:bottoms[n]]
        assert np.array_equal(at * np.array([w, h], "f4"), load(f"map{n + 1}_1", "f4", 40, 200, 2))
        for i, p in enumerate(pics):
            grey = coolingshell.band(p, at)
            assert np.array_equal(grey[32:40, 54:134], load(f"face{3 * n + i}", "u1", 8, 80))
            assert np.abs(coolingshell.describe(grey) - load(f"hog{3 * n + i}", "f4", 684)).max() < 1e-6


CASES = [("x4", "template", "denoise_cs_x4", True), ("x4", "optflow", "denoise_csf_x4", True), ("x4", "dynamic", "denoise_csd_x4", True),
         *((k, s, f"denoise_on_{k}_{s}", False) for k in ("x5", "x5b") for s in ("template", "optflow"))]


@pytest.mark.parametrize("k,stitch,capture,detect", [pytest.param(*c, id=f"{c[0]}-{c[1]}", marks=need(f"{c[2]}/enc13_2.bin")) for c in CASES])
def test_export(k, stitch, capture, detect, tmp_path):
    """14 frames as the encoder gets them"""
    c = render.Clip.open(CLIPS[k])
    if not detect:
        c.meta["cooling_shell_selected_state"] = coolingshell.ON
    render.video(c, (1024, 512), tmp_path / "o.yuv", 0, 14, ["-f", "rawvideo"], True, 2, stitch, sound="none", shell=detect)
    ours = np.fromfile(tmp_path / "o.yuv", "u1").reshape(14, -1)
    sdk = np.stack([np.concatenate([np.fromfile(O / capture / f"enc{n}_{p}.bin", "u1") for p in range(3)]) for n in range(14)])
    assert np.array_equal(ours, sdk)
