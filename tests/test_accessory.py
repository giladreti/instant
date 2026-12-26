"""Lens guards and dive cases (.oracle/geometry_acc): offset strings from the SDK's own function, and its pictures."""
import json
from pathlib import Path
import cv2, numpy as np, pytest
from insv import accessory, render
R = Path(__file__).resolve().parent.parent / ".oracle"; O = R / "geometry_acc"
pytestmark = pytest.mark.skipif(not O.exists(), reason="no accessory captures")

def test_offsets():
    given = {(k, v): o for k, _, v, o in json.loads((O / "in.json").read_text())}; n = 0
    for k, camera, v, kind, state, wanted in json.loads((O / "out.json").read_text()):
        if v == "offset_v6": assert accessory.convert(given[k, v], camera, kind, state) == wanted, (k, kind, state); n += 1
    assert n == 144

KIND = {"tmpl": "template", "opt": "optflow", "dyn": "dynamic"}

@pytest.mark.parametrize("d", sorted(d.name for d in O.glob("*_*_*") if d.name.split("_")[1] in KIND and "-1" not in d.name and list(d.glob("[0-9]*.png"))))
def test_pictures(d, tmp_path):
    clips = dict(l.split("\t")[:2] for l in (R / "clips.txt").read_text().splitlines() if "\t" in l); name, stitch, *more = d.split("_")
    c = render.Clip.open(O / f"{name}_on.insv" if "on" in more else clips[name].strip()); c.accessory = next(int(x) for x in more if x.isdigit()); f = sorted((O / d).glob("[0-9]*.png"), key=lambda p: int(p.stem))
    render.frames(c, (1024, 512), tmp_path / "%d.png", 0, len(f), ["-start_number", "0"], "_off" not in d, 2, KIND[stitch], "_fus" in d, shell="shell" in more)
    for p in f: assert (cv2.imread(str(p)) != cv2.imread(str(tmp_path / p.name))).any(-1).sum() == 0, p

@pytest.mark.parametrize("d", sorted(d.name for d in O.glob("enc_*") if (d / "enc2_2.bin").exists()))
def test_encoder_input(d, tmp_path):
    """enc_CLIP_TYPE, 14 frames in a row: the flow searches fully every 10, and parts of it every 5; with _dyn the dynamic stitch, with _den denoise"""
    clips = dict(l.split("\t")[:2] for l in (R / "clips.txt").read_text().splitlines() if "\t" in l); _, name, kind, *more = d.split("_")
    c = render.Clip.open(clips[name].strip()); c.accessory = int(kind); n = len(list((O / d).glob("enc*_2.bin"))); k = n + 3 * ("den" in more); T = np.uint8
    render.video(c, (1024, 512), tmp_path / "o.yuv", 0, k, ["-f", "rawvideo", "-pix_fmt", "yuv420p"], stitch="dynamic" if "dyn" in more else "optflow", sound="none", denoise="den" in more)
    ours = np.fromfile(tmp_path / "o.yuv", T).reshape(k, -1)
    for i in range(n): assert (ours[i] != np.concatenate([np.fromfile(O / d / f"enc{i}_{p}.bin", T) for p in range(3)])).sum() == 0, i

def test_names():
    assert accessory.number("nd-filter", "X4 Air") == 21 and accessory.number("auto", "X4", 4) == 11
    for a in (("lens-guard-as", "X5"), ("nd-filter", "X6"), ("auto", "X5", 10), ("auto", "X4", 0)):
        with pytest.raises(ValueError): accessory.number(*a)

def test_ai_stitch_refuses():
    from types import SimpleNamespace as N
    from insv import aistitch
    for kind, photo, said in ((107, False, "behind"), (71, True, "photos")):
        with pytest.raises(ValueError, match=said): aistitch.Seam([N(type=kind)] * 2, "X4", None, network=lambda a: a, photo=photo)
