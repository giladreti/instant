"""The gyro filter, its lookups and the stabilised lens map, bit for bit against dumps from the running SDK (.oracle/gdb/{g,s})."""
import re
from pathlib import Path
import numpy as np, pytest
from PIL import Image
from instant import flowstate, gyro, lens, meta, render
from clstep import Cap
O = Path(__file__).resolve().parent.parent / ".oracle"
G = [n for n in ("x4", "x5", "x5b", "air", "x6") if (O / f"gdb/g/{n}/q_all.bin").exists()]
S = [n for n in ("x4", "x6") if (O / f"gdb/s/{n}/q5_q.bin").exists()]
rd = lambda p: np.fromfile(O / "gdb" / p)
raw = lambda p: np.delete(rd(p).reshape(-1, 10), [6, 7, 8], 1)

@pytest.mark.parametrize("n", G)
def test_orientation(n):
    t, q = gyro.orientation(raw(f"g/{n}/in.bin"))
    assert np.array_equal(t, rd(f"g/{n}/t_all.bin")[:len(t)])
    assert np.array_equal(q, rd(f"g/{n}/q_all.bin").reshape(-1, 4)[:len(q)])

@pytest.mark.parametrize("n", S)
def test_lookup(n):
    T = gyro.Track(*gyro.orientation(raw(f"s/{n}/in_batch.bin")))
    for k in range(6):
        assert np.array_equal(T.at(rd(f"s/{n}/q{k}_t.bin")), rd(f"s/{n}/q{k}_q.bin").reshape(-1, 4))
    sweep = {"x4": .008956889152526855, "x6": .01952}[n]
    for i, t in enumerate(rd(f"s/{n}/q2_t.bin")):
        assert np.array_equal(flowstate.row_times(t, sweep), rd(f"s/{n}/q{3 + i}_t.bin"))
    view = flowstate.conj(gyro.average(rd(f"s/{n}/q2_q.bin").reshape(-1, 4).tolist()))
    assert np.array_equal(view, rd(f"s/{n}/fm0_rdx.bin"))

@pytest.mark.skipif("x4" not in S, reason="no dump")
def test_map():
    L = lens.parse(re.search(r"lens offset: (\S+)", (O / "x4_tmpl/log").read_text()).group(1))
    r, mid = Cap(O / "x4_tmpl_fs/gl").tex(0, "leftUVLookupMap"), rd("s/x4/q2_q.bin").reshape(-1, 4)
    m = [flowstate.lens_map(L[i], rd(f"s/x4/fm{i}_rcx.bin"), rd(f"s/x4/fm{i}_rdx.bin"), mid[i], rd(f"s/x4/q{3 + i}_q.bin").reshape(-1, 4), (200, 100), (2880, 2880)) for i in (0, 1)]
    for i in (0, 1):
        k = m[i][..., 2] > 0
        assert np.array_equal(m[i][k, 0] * np.float32(.5) + np.float32(.5 * i), r[k, 2 * i]) and np.array_equal(m[i][..., 1], r[..., 2 * i + 1])
        assert (r[~k, 2 * i] == -1).all()

FS = [n for n in ("x4", "air", "air2", "x5", "x5b", "x6") if (O / f"{n}_tmpl_fs/gl").exists()]

@pytest.mark.parametrize("n", FS)
def test_from_file(n):
    """Frame times, lens maps, view matrix and weights of two frames, from nothing but the clip"""
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (O / f"{n}_tmpl_fs/log").read_text()).group(1))
    if not clip.exists(): pytest.skip("clip not on this machine")
    c, cap = render.Clip.open(clip), Cap(O / f"{n}_tmpl_fs/gl")
    T = render.Template(c, (1024, 512))
    for i in (0, 1):
        uv, view = T.stabiliser.frame(i)
        assert np.array_equal(flowstate.merge(*uv), cap.tex(i, "leftUVLookupMap"))
        assert np.array_equal(view, cap.uni(i, "FSParam")[:16].reshape(4, 4))
        assert np.array_equal(T.frame(i)[1][400:].ravel(), cap.tex(i, "leftAlphaLookupMap").ravel())

def test_cycling():
    """`is Bike` in the logs of the SDK's runs"""
    import re
    from pathlib import Path
    from instant import gyro
    seen = {}
    for log in sorted((Path(__file__).resolve().parent.parent / ".oracle").glob("*/log")):
        text = log.read_text(errors="replace")
        clip, on, flag = re.search(r"file: (.*?\.insv) video stream", text), "flowstate: ON" in text, re.findall(r"is Bike:(\d)", text)
        if clip and on and flag and Path(clip[1]).exists(): seen[clip[1]] = flag[-1] == "1"
    if not seen: pytest.skip("no captures")
    for clip, flag in seen.items(): assert gyro.cycling(clip) == flag, clip


def recording(name):
    """Made-up samples, 50 a second: the chip's x axis points up when the camera stands upright, which reads -1 g"""
    n = 20 if name in ("upside down", "nearly") else 900
    k, s = np.arange(n), np.zeros((n, 7))
    s[:, 6], s[:, 0] = k / 50., 1.
    if n == 20:
        if name == "nearly": s[:, 1:3] = 3e-7, -8e-7
        return s
    s[:, 0], s[:, 1], s[:, 2] = -1., ((k * 53) % 89 - 44) / 400., ((k * 37) % 101 - 50) / 500.
    s[:, 3:6] = np.stack([((k * m) % 97 - 48) / 300. for m in (11, 23, 41)], 1)
    if name == "turned over halfway": s[450:, :3] *= -1
    if name.startswith("upside"): s[:, :2] *= -1
    if "weight" in name: s[:900 if "never" in name else 30, :3] = 0
    return s

# the first, middle and last orientation that the SDK's inputGyroDataBatch makes of them
MADE_UP = {
    "upside down": "1 0 0 0 1 0 0 0 1 0 0 0",
    "nearly": "0x1.df6689b80d993p-1 -0x1.678ce749196cbp-2 0 0x1.caba8aa3d76e1p-22 0x1.df6689b80d993p-1 -0x1.678ce749196cbp-2 0 0x1.caba8aa3d76e1p-22 0x1.df6689b80d993p-1 -0x1.678ce749196cbp-2 0 0x1.caba8aa3d76e1p-22",
    "weightless at first": "-0x1.681379814b5b2p-10 0x1.ae305475dbec5p-10 0x1.ffc63cb704002p-27 0x1.ffffb32a277aep-1 0x1.94f47f40e335ep-15 -0x1.91c97b659a00fp-10 0x1.6ec2bbc3715dfp-11 0x1.ffffd056a8af2p-1 0x1.59bce78e29cd5p-11 0x1.c31948ed5e890p-10 -0x1.a646d775e08ccp-10 0x1.ffff9b7d3f9e0p-1",
    "never any weight": "1 0 0 0 0x1.ffff2ce1cea61p-1 0x1.6fd073e9dfa1ep-11 0x1.9fdc77e484bffp-9 -0x1.7508047f495a5p-10 0x1.ffff8f03b6818p-1 -0x1.a72ed704198ffp-10 -0x1.45488742d0561p-14 -0x1.0a2012c485ab4p-9",
    "turned over halfway": "-0x1.0306f89302956p-11 0x1.960cd4c4e8f9ap-9 0 0x1.ffff5ae45c12ep-1 0x1.6088435addd37p-9 0x1.914e14b84c804p-9 0x1.72e15a73aaafap-11 0x1.fffee0f7412ccp-1 0x1.43e2a743dca64p-8 0x1.2ac4c8926ad3dp-7 -0x1.a5fb243d08241p-10 0x1.fff8c7f9157a9p-1",
    "upside down, weightless at first": "-0x1.3ef7f71d65093p-1 0x1.90808328b9ae4p-1 -0x1.2d3c159bb97d4p-16 -0x1.14e3c9bf73df2p-9 -0x1.3f3fc4576b069p-1 0x1.9047769ed6231p-1 -0x1.cee654cbf3e2ap-11 0x1.49380c15b3856p-10 -0x1.3e52bd4994e13p-1 0x1.9103f8068dbaep-1 0x1.a931fb4685787p-10 -0x1.dc35261853e46p-11",
}

@pytest.mark.parametrize("name", MADE_UP)
def test_upside_down_and_weightless(name):
    t, q = gyro.orientation(recording(name))
    assert q[[0, len(q) // 2, -1]].ravel().tolist() == [float.fromhex(v) for v in MADE_UP[name].split()]

def test_after_the_last_orientation():
    """The lookup stops interpolating once a time lay in the last interval; before the data it holds the first orientation"""
    t, q = gyro.orientation(recording("weightless at first")); T, e = gyro.Track(t, q), t[-1]
    assert (T.at([e - .001, e, e + 9]) == q[-1]).all() and (T.at([e - .025, e - .015, e - .001])[2] == q[-1]).all()
    assert (T.at([e - .025, e - .015])[1] != q[-1]).any() and np.allclose(T.at([t[0] - 9, t[0]]), q[0], atol=1e-15)

@pytest.mark.parametrize("n", (0, 1, 2, 3))
def test_almost_no_gyro_data(n, monkeypatch):
    """0 to 2 samples, or no time between them, are not used; with 3 there is one orientation"""
    s = recording("upside down")
    monkeypatch.setattr(meta, "records", lambda path: {meta.GYRO: (0, n)}); monkeypatch.setattr(gyro, "samples", lambda path: s[:n])
    assert gyro.usable("") == (n == 3)
    if n == 3:
        assert len(gyro.orientation(s[:n])[0]) == 1
        s[:, 6] = 1; assert not gyro.usable("")
    monkeypatch.setattr(meta, "records", lambda path: {}); assert not gyro.usable("")

E = O / "gyro_edges"

@pytest.mark.parametrize("d", sorted(p.name for p in E.glob("[sl]_*") if (E / f"{p.name[2:]}.insv").exists()))
def test_changed_gyro_data(d, tmp_path):
    """Pictures of a clip whose gyro record was changed: s with FlowState, l with direction lock"""
    c = render.Clip.open(E / f"{d[2:]}.insv")
    for p in sorted((E / d).glob("*.png")):
        render.frames(c, (1024, 512), tmp_path / "%d.png", int(p.stem), 1, ["-start_number", p.stem], True, 2, "template", lock=d[0] == "l")
        a, b = (np.asarray(Image.open(q).convert("RGB")) for q in (tmp_path / p.name, p)); assert (a != b).sum() == 0, p.stem

