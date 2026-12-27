"""Copies of clips with other colour tags or with lenses turned out of line (.oracle/geometry_colour): the SDK's pictures and what its encoder got."""
from pathlib import Path
import cv2, numpy as np, pytest
from instant import adjust, render
from instant.color import BT709, HLG, NONE, P3, P3PQ, SRGB, space
O = Path(__file__).resolve().parent.parent / ".oracle/geometry_colour"

def test_space():
    for tags, wanted in {("bt709", "bt709", "bt709"): BT709, ("bt709", "bt709", "iec61966-2-1"): SRGB, ("bt2020nc", "bt2020", "arib-std-b67"): HLG,
                         ("bt2020nc", "smpte432", "smpte2084"): P3PQ, ("smpte170m", "smpte432", "iec61966-2-1"): P3, ("smpte170m", "smpte170m", "smpte170m"): NONE}.items():
        assert space(*tags)[1] == wanted, tags

@pytest.mark.parametrize("d", sorted(d.name for d in O.glob("x*") if (d / "0.png").exists()))
def test_pictures(d, tmp_path):
    render.frames(render.Clip.open(O / (d.removesuffix(".fus") + ".insv")), (1024, 512), tmp_path / "0.png", 0, 1, ["-update", "1"], stitch="template", fusion=d.endswith(".fus"))
    assert (cv2.imread(str(O / d / "0.png")) != cv2.imread(str(tmp_path / "0.png"))).any(-1).sum() == 0

@pytest.mark.parametrize("d", sorted(d.name for d in O.glob("vid_*") if (d / "enc1_2.bin").exists()))
def test_encoder_input(d, tmp_path):
    """vid_CLIP, with .10b for a 10 bit export .adj for one with sliders and .den for denoise (the SDK on one core)"""
    name, *how = d[4:].split("."); ten = "10b" in how; n = len(list((O / d).glob("enc*_2.bin"))); kind = np.uint16 if ten else np.uint8; more = 3 * ("den" in how)      # the denoiser looks at three frames after each
    render.video(render.Clip.open(O / f"{name}.insv"), (1024, 512), tmp_path / "o.yuv", 0, n + more, ["-f", "rawvideo", "-pix_fmt", "yuv420p10le" if ten else "yuv420p"],
                 stitch="template", sound="none", ten=ten, passes=adjust.passes({"exposure": 30, "contrast": 20} if "adj" in how else {}), denoise="den" in how)
    ours = np.fromfile(tmp_path / "o.yuv", kind).reshape(n + more, -1)
    for i in range(n): assert (ours[i] != np.concatenate([np.fromfile(O / d / f"enc{i}_{p}.bin", kind) for p in range(3)])).sum() == 0, i
