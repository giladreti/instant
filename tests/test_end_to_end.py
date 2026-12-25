"""A clip rendered by ffmpeg with our maps and kernel must equal the SDK's exported image."""
import re
from pathlib import Path
import numpy as np, pytest
from PIL import Image
from insv import render
O = Path(__file__).resolve().parent.parent / ".oracle"
CAPS = [n for n in ("x4", "air", "air2", "x5", "x5b", "x6") if (O / f"{n}_tmpl/1.png").exists()]

@pytest.mark.parametrize("n", CAPS)
def test_frames(n, tmp_path):
    d = O / f"{n}_tmpl"
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (d / "log").read_text()).group(1))
    if not clip.exists(): pytest.skip("clip not on this machine")
    render.frames(render.Clip.open(clip), (1024, 512), tmp_path / "%d.png", 0, 2, ["-start_number", "0"])
    for i in (0, 1):
        ours, sdk = (np.asarray(Image.open(p / f"{i}.png").convert("RGB")) for p in (tmp_path, d))
        assert (ours != sdk).any(-1).sum() == 0
