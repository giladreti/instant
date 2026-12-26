"""Direction lock against dumps from the running SDK (.oracle/geometry_lock/g_*) and its pictures."""
import re
from pathlib import Path
import numpy as np, pytest
from PIL import Image
from insv import lens, lock, meta, render
O = Path(__file__).resolve().parent.parent / ".oracle/geometry_lock"
clip = lambda d: Path(re.search(r"file: (.*?\.insv) video stream", next(p for n in ("gdb.log", "log") if (p := O / d / n).exists()).read_text(errors="replace"))[1])
rd = lambda d, n: np.fromfile(O / d / f"{n}.bin").reshape(-1, 4)

@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("g_*")))
def test_steps(d):
    c = render.Clip.open(clip(d)); s = render.Template(c, (1024, 512), lock=True).stabiliser
    t = np.fromfile(O / d / "t.bin"); assert np.array_equal(t, s.heading.times)
    a = s.heading.axes; w = int(re.search(r"window (\d+)", (O / d / "gdb.log").read_text(errors="replace"))[1])
    assert np.array_equal(s.track.at(t) * [-1, -1, -1, 1], rd(d, "in")) and np.array_equal(lock.mul(rd(d, "in"), a), rd(d, "rolled"))
    h = np.array(lock._headings(rd(d, "rolled"), w)) * .5
    assert np.array_equal(np.stack([0 * h, 0 * h, np.sin(h), np.cos(h)], 1), rd(d, "planned"))
    assert np.array_equal(lock._box(rd(d, "planned"), w), rd(d, "boxed")) and np.array_equal(lock._smooth(rd(d, "boxed")), rd(d, "iterated"))
    assert np.array_equal(s.heading.quats, rd(d, "out"))
    for r in map(eval, (O / d / "orient.txt").read_text().splitlines()): assert np.array_equal(s.heading.at(r[0]), r[1:])

@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("inj_*")))
def test_made_up_orientations(d):
    """Orientations written into the running SDK: the camera on its side, at the start or in between"""
    h = np.array(lock._headings(rd(d, "rolled"), 90)) * .5
    assert np.array_equal(np.stack([0 * h, 0 * h, np.sin(h), np.cos(h)], 1), rd(d, "planned"))
    assert np.array_equal(lock._box(rd(d, "planned"), 90), rd(d, "boxed")) and np.array_equal(lock._smooth(rd(d, "boxed")), rd(d, "iterated"))

@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("*_tmpl")) + sorted(p.name for p in O.glob("*_opt")))
def test_frames(d, tmp_path):
    f = sorted(int(p.stem) for p in (O / d).glob("*.png")); runs = [[f[0]]]
    for i in f[1:]: runs[-1].append(i) if i == runs[-1][-1] + 1 else runs.append([i])
    for r in runs:
        render.frames(render.Clip.open(clip(d)), (1024, 512), tmp_path / "%d.png", r[0], len(r), ["-start_number", str(r[0])], True, 2, "template" if d.endswith("tmpl") else "optflow", lock=True)
        for i in r:
            a, b = (np.asarray(Image.open(p / f"{i}.png").convert("RGB")) for p in (tmp_path, O / d)); assert (a != b).any(-1).sum() == 0, i

@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("enc_*")))
def test_encoder_input(d, tmp_path):
    n = len((O / d / "frames.txt").read_text().splitlines())
    render.video(render.Clip.open(clip(d)), (1024, 512), tmp_path / "o.yuv", 0, n, ["-f", "rawvideo"], True, 2, sound="none", lock=True)
    ours = np.fromfile(tmp_path / "o.yuv", np.uint8).reshape(n, -1)
    for i in range(n): assert (ours[i] != np.concatenate([np.fromfile(O / d / f"enc{i}_{p}.bin", np.uint8) for p in range(3)])).sum() == 0, i
