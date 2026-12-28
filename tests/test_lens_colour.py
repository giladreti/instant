"""The correction of a lens's colour shift inside a render: only the lens and the places it is for change, and nothing without a shift"""
import numpy as np, pytest
from PIL import Image
from instant import defringe, lampflicker, render
from test_known_answer import made           # noqa: F401, the fixture

def table(shift): return np.stack([np.interp(defringe.RADII, (.5, .8), (0, s)) for s in (-shift, shift)])

def stitched(made, folder, lateral, video=False, **how):
    c = render.Clip.open(made["still"]); c.lateral = lateral; folder.mkdir()
    if video:
        render.video(c, (1024, 512), folder / "a.yuv", 0, 2, ["-c:v", "rawvideo"], stitch="template", sound="none", **how); return np.fromfile(folder / "a.yuv", np.uint8)
    render.frames(c, (1024, 512), folder / "%d.png", 0, 1, stabilise=False, stitch="template", **how); return np.asarray(Image.open(next(folder.glob("*.png"))).convert("RGB")).astype(int)

@pytest.mark.parametrize("video", (False, True))
def test_no_shift_no_change(made, tmp_path, video):
    a, b = stitched(made, tmp_path / "a", None, video), stitched(made, tmp_path / "b", np.zeros((2, 2, 26)), video); assert a.shape == b.shape and (a == b).all()
    assert (stitched(made, tmp_path / "c", np.stack([table(3.), table(3.)]), video) != a[:]).any()

def test_only_where_the_lens_has_it(made, tmp_path):
    """One lens looks to the front, the other to the back; both stay as they are in their middle"""
    a = stitched(made, tmp_path / "a", None)
    moved = [abs(stitched(made, tmp_path / str(i), np.stack([table(3.) * (i == k) for k in (0, 1)])) - a).max(-1)[200:312] for i in (0, 1)]
    front, back = np.r_[312:712], np.r_[0:200, 824:1024]                # to 70 degrees from each lens's middle
    seen = [[d[:, side].max() > 20 for side in (front, back)] for d in moved]; assert sorted(seen) == [[False, True], [True, False]]
    assert all(d[:, side].max() == 0 for d, s in zip(moved, seen) for side, on in zip((front, back), s) if not on)
    assert all(d[40:72, np.r_[472:552, 0:40, 984:1024]].max() == 0 for d in moved)

def test_with_our_deflicker(made, tmp_path):
    c = render.Clip.open(made["still"]); lamp = lampflicker.Lamp(c, lampflicker.Geometry(c), lampflicker.Light(100, 9, np.array([0, 10]), np.full((2, *lampflicker.GRID[::-1], lampflicker.HARMONICS, 3), .1 + 0j, np.complex64)))
    a, b, c = (stitched(made, tmp_path / n, t, lamp=lamp) for n, t in (("a", None), ("b", np.zeros((2, 2, 26))), ("c", np.stack([table(3.), table(3.)])))); assert (a == b).all() and abs(a - c).max() > 20
