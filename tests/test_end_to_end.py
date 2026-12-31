"""A clip rendered by ffmpeg with our maps and kernel must equal the SDK's exported image."""
import re
from pathlib import Path
import numpy as np, pytest
from PIL import Image
from instant import render
O = Path(__file__).resolve().parent.parent / ".oracle"
# (capture, first frame, frames): _tmpl has FlowState off, _tmpl_fs on, _late takes frames further into the clip
RUNS = [(f"{n}_tmpl{s}", 0, 2) for n in ("x4", "air", "air2", "x5", "x5b", "x6") for s in ("", "_fs")]
RUNS += [(d.name, int(f.stem), 1) for d in sorted(O.glob("*_tmpl_fs_late")) for f in sorted(d.glob("*.png"))]
RUNS = [r for r in RUNS if (O / r[0] / f"{r[1]}.png").exists()]

# the optical flow builds on the frames before, so these are runs of consecutive frames
FLOW = [(d.name, sorted(int(f.stem) for f in d.glob("*.png"))) for d in sorted(O.glob("*_opt_*")) if d.name.endswith(("_seq", "_late", "_nofs"))]
FLOW = [r for r in FLOW if r[1]]

# stitches_CLIP_STITCH[_fus][_aACCESSORY]_(seq|late|nofs)
OTHER = [(d.name, sorted(int(f.stem) for f in d.glob("*.png"))) for d in sorted(O.glob("stitches_*")) if d.name.endswith(("_seq", "_late", "_nofs"))]
OTHER = [r for r in OTHER if r[1]]
KIND = {"template": "template", "optflow": "optflow", "dynamic": "dynamic", "dyn": "dynamic", "ai": "sdk-ai"}
SDK = O.parent / ".sdk/sdk"             # the networks run in it

def behind(name): return int((re.search(r"_a(\d+)", name) or [0, 0])[1])

def check(name, start, count, tmp_path, stabilise, stitch, fusion=False, accessory=0):
    d = O / name
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (d / "log").read_text()).group(1))
    if not clip.exists(): pytest.skip("clip not on this machine")
    c = render.Clip.open(clip); c.accessory = accessory
    render.frames(c, (1024, 512), tmp_path / "%d.png", start, count, ["-start_number", str(start)], stabilise, 2, stitch, fusion)
    for i in range(start, start + count):
        ours, sdk = (np.asarray(Image.open(p / f"{i}.png").convert("RGB")) for p in (tmp_path, d))
        assert (ours != sdk).any(-1).sum() == 0, f"frame {i}"

@pytest.mark.parametrize("name,start,count", RUNS)
def test_frames(name, start, count, tmp_path): check(name, start, count, tmp_path, "_fs" in name, "template")

@pytest.mark.parametrize("name,frames", FLOW, ids=[r[0] for r in FLOW])
def test_flow(name, frames, tmp_path): check(name, frames[0], len(frames), tmp_path, "_nofs" not in name, "optflow")

@pytest.mark.parametrize("name,frames", OTHER, ids=[r[0] for r in OTHER])
def test_other(name, frames, tmp_path, monkeypatch, networks):
    monkeypatch.setenv("INSTANT_SDK", str(SDK))
    check(name, frames[0], len(frames), tmp_path, "_nofs" not in name, KIND[name.split("_")[2]], "_fus_" in name, behind(name))
