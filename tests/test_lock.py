"""Direction lock against dumps from the running SDK (.oracle/geometry_lock/g_*) and its pictures."""
import re
from pathlib import Path
import numpy as np, pytest
from PIL import Image
from instant import gyro, lens, lock, meta, render
O = Path(__file__).resolve().parent.parent / ".oracle/geometry_lock"
V = O.with_name("lock_vertical")
clip = lambda d: Path(re.search(r"file: (.*?\.insv) video stream", next(p for n in ("gdb.log", "log") if (p := O / d / n).exists()).read_text(errors="replace"))[1])
rd = lambda d, n: np.fromfile(O / d / f"{n}.bin").reshape(-1, 4)
window = lambda d: int(next(m[1] for p in (O / d).glob("*log") if (m := re.search(r"window (\d+)", p.read_text(errors="replace")))))
runs = lambda g: sorted(p.name for p in O.glob(g)) + sorted(f"../lock_vertical/{p.name}" for p in V.glob(g))

@pytest.mark.parametrize("d", runs("g_*"))
def test_steps(d):
    c = render.Clip.open(clip(d)); s = render.Template(c, (1024, 512), lock=True).stabiliser
    t = np.fromfile(O / d / "t.bin"); assert np.array_equal(t, s.heading.times)
    a = s.heading.axes; w = window(d)
    assert np.array_equal(s.track.at(t) * [-1, -1, -1, 1], rd(d, "in")) and np.array_equal(lock.mul(rd(d, "in"), a), rd(d, "rolled"))
    h = np.array(lock._headings(rd(d, "rolled"), w)) * .5
    assert np.array_equal(np.stack([0 * h, 0 * h, np.sin(h), np.cos(h)], 1), rd(d, "planned"))
    assert np.array_equal(lock._box(rd(d, "planned"), w), rd(d, "boxed")) and np.array_equal(lock._smooth(rd(d, "boxed")), rd(d, "iterated"))
    assert np.array_equal(s.heading.quats, rd(d, "out"))
    for r in map(eval, (O / d / "orient.txt").read_text().splitlines()): assert np.array_equal(s.heading.at(r[0]), r[1:])

@pytest.mark.parametrize("d", runs("inj_*"))
def test_made_up_orientations(d):
    """Orientations written into the running SDK: the camera on its side or exactly up and down, at the start or in between"""
    w = window(d); h = np.array(lock._headings(rd(d, "rolled"), w)) * .5
    assert np.array_equal(np.stack([0 * h, 0 * h, np.sin(h), np.cos(h)], 1), rd(d, "planned"))
    assert np.array_equal(lock._box(rd(d, "planned"), w), rd(d, "boxed")) and np.array_equal(lock._smooth(rd(d, "boxed")), rd(d, "iterated"))

@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("*_tmpl")) + sorted(p.name for p in O.glob("*_opt")) + runs("r_*"))
def test_frames(d, tmp_path):
    f = sorted(int(p.stem) for p in (O / d).glob("*.png")); parts = [[f[0]]]
    for i in f[1:]: parts[-1].append(i) if i == parts[-1][-1] + 1 else parts.append([i])
    for r in parts:
        render.frames(render.Clip.open(clip(d)), (1024, 512), tmp_path / "%d.png", r[0], len(r), ["-start_number", str(r[0])], True, 2, "optflow" if d.endswith("opt") else "template", lock=True)
        for i in r:
            a, b = (np.asarray(Image.open(p / f"{i}.png").convert("RGB")) for p in (tmp_path, O / d)); assert (a != b).any(-1).sum() == 0, i

@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("enc_*")))
def test_encoder_input(d, tmp_path):
    n = len((O / d / "frames.txt").read_text().splitlines())
    render.video(render.Clip.open(clip(d)), (1024, 512), tmp_path / "o.yuv", 0, n, ["-f", "rawvideo"], True, 2, sound="none", lock=True)
    ours = np.fromfile(tmp_path / "o.yuv", np.uint8).reshape(n, -1)
    for i in range(n): assert (ours[i] != np.concatenate([np.fromfile(O / d / f"enc{i}_{p}.bin", np.uint8) for p in range(3)])).sum() == 0, i


# what the SDK's own ins::lookAt answers, up being (0, 0, 1): exactly vertical, just inside and outside its limit, and further off
LOOK = [
    ((0.0, 0.0, 1.0), "-0 -0 -0x1p+0 -0 0x1p+0 -0 0x1p+0 0 -0"),
    ((0.0, 0.0, -1.0), "-0 -0 0x1p+0 0 -0x1p+0 -0 0x1p+0 0 0"),
    ((-0.0, 0.0, 1.0), "0 -0 -0x1p+0 -0 0x1p+0 -0 0x1p+0 0 0"),
    ((0.0, -0.0, -1.0), "-0 0 0x1p+0 -0 -0x1p+0 0 0x1p+0 0 0"),
    ((2.220446049250313e-16, 0.0, 1.0), "-0x1p-52 -0 -0x1p+0 -0 0x1p+0 -0 0x1p+0 0 -0x1p-52"),
    ((0.0, -2.220446049250313e-16, -1.0), "-0 0x1p-52 0x1p+0 -0x1.e848000000000p-33 -0x1p+0 0x1p-52 0x1p+0 -0x1.e848000000000p-33 0x1.e848000000000p-85"),
    ((1.1102230246251565e-16, -7.401486830834377e-17, 0.3), "-0x1.aaaaaaaaaaaabp-52 0x1.1c71c71c71c72p-52 -0x1p+0 -0x1.1c01aa03be895p-1 -0x1.aa027f059dcdfp-1 0 -0x1.aa027f059dce1p-1 0x1.1c01aa03be896p-1 0x1.00650ed19a3c0p-51"),
    ((2.2204460492503136e-16, 0.0, 1.0), "-0x1.0000000000001p-52 -0 -0x1p+0 0 -0x1p+0 0 -0x1p+0 0 0x1.0000000000001p-52"),
    ((0.0, 3e-16, -1.0), "-0 -0x1.59e05f1e2674dp-52 0x1p+0 0x1p+0 -0 0 0 0x1p+0 0x1.59e05f1e2674dp-52"),
    ((1.2246132714073337e-16, -9.06254366e-19, -1.0), "-0x1.1a6068891c507p-53 0x1.0b7aa4d5cb5a8p-60 0x1p+0 -0x1.fe2d04b4db6fdp-41 -0x1p+0 0x1.0b7aa4d53eab1p-60 0x1p+0 -0x1.fe2d04b4db6fdp-41 0x1.1a6068891c528p-53"),
    ((1e-09, 2e-07, 1.0), "-0x1.12e0be826d634p-30 -0x1.ad7f29abcaeb1p-23 -0x1.fffffffffff4cp-1 0x1.fffe5c93d4b0ep-1 -0x1.47ad080cb1151p-8 0 -0x1.47ad080cb10dep-8 -0x1.fffe5c93d4a5ap-1 0x1.ad80898338e5ap-23"),
    ((0.6, 0.0, -0.8), "-0x1.3333333333333p-1 -0 0x1.999999999999ap-1 0 -0x1p+0 0 0x1.999999999999ap-1 0 0x1.3333333333333p-1"),
]

@pytest.mark.parametrize("v,sdk", LOOK)
def test_look(v, sdk): assert [*map(str, sum(lock.look(*v), ()))] == [str(float.fromhex(x)) for x in sdk.split()]

def test_lens_straight_up():
    """A middle ray that is exactly vertical has axes as well: a proper turn, no error"""
    for z in 1., -1.: m = np.array(lock.look(0., 0., z)); assert np.array_equal(m @ m.T, np.eye(3)) and np.linalg.det(m) == 1 and m[0, 2] == -z

def test_frames_without_gyro_data():
    """Only frames inside the gyro data count, as in the SDK; none inside must not stop an export"""
    f, l = np.arange(60) / 30., lens.Lens(2., (4000, 4000), (2655, 2656), (0, 0, 90), (0, 0, 0), (0,) * 13, (5312, 5312), 0)
    a = np.linspace(0, 1.5, 200); q = np.stack([0 * a, 0 * a, np.sin(a), np.cos(a)], 1); track = lambda t0, t1: gyro.Track(np.linspace(t0, t1, 200), q)
    assert np.array_equal(lock.Lock(l, track(.5, 1.01), f).times, f[15:31])
    for t in ((-3, -2), (5, 6), (.01, .02)): h = lock.Lock(l, track(*t), f); assert np.isfinite([h.at(t) for t in f]).all()

