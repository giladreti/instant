"""Our own writer of PNG: others read what was written"""
import cv2, numpy as np, pytest
from PIL import Image
from instant import picture

@pytest.mark.parametrize("size", [(1, 1), (3, 2), (640, 5), (333, 700)])
@pytest.mark.parametrize("kind", ["noise", "flat"])
def test_png(tmp_path, size, kind):
    w, h = size; a = np.random.default_rng(1).integers(0, 256, (h, w, 4), np.uint8) if kind == "noise" else np.full((h, w, 4), 77, np.uint8); f = tmp_path / "a.png"; picture.png(f, a)
    assert (np.asarray(Image.open(f)) == a).all() and (cv2.cvtColor(cv2.imread(str(f), -1), cv2.COLOR_BGRA2RGBA) == a).all()

def test_bmp(tmp_path):
    a = np.random.default_rng(1).integers(0, 256, (31, 17, 4), np.uint8); picture.bmp(tmp_path / "a.bmp", a); assert (cv2.imread(str(tmp_path / "a.bmp"))[..., ::-1] == a[..., :3]).all()
    with pytest.raises(OSError): picture.bmp(tmp_path / "nowhere" / "a.bmp", a)
