"""A clip rendered by ffmpeg with our maps and kernel must equal the SDK's exported image."""
import re
from pathlib import Path
import numpy as np, pytest
from PIL import Image
from insv import render
O = Path(__file__).resolve().parent.parent / ".oracle"
# (capture, first frame, frames): _tmpl has FlowState off, _tmpl_fs on, _late takes frames further into the clip
RUNS = [(f"{n}_tmpl{s}", 0, 2) for n in ("x4", "air", "air2", "x5", "x5b", "x6") for s in ("", "_fs")]
RUNS += [(d.name, int(f.stem), 1) for d in sorted(O.glob("*_tmpl_fs_late")) for f in sorted(d.glob("*.png"))]
RUNS = [r for r in RUNS if (O / r[0] / f"{r[1]}.png").exists()]

@pytest.mark.parametrize("name,start,count", RUNS)
def test_frames(name, start, count, tmp_path):
    d = O / name
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (d / "log").read_text()).group(1))
    if not clip.exists(): pytest.skip("clip not on this machine")
    render.frames(render.Clip.open(clip), (1024, 512), tmp_path / "%d.png", start, count, ["-start_number", str(start)], "_fs" in name, 1)
    for i in range(start, start + count):
        ours, sdk = (np.asarray(Image.open(p / f"{i}.png").convert("RGB")) for p in (tmp_path, d))
        assert (ours != sdk).any(-1).sum() == 0
