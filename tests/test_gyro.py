"""The gyro filter, its lookups and the stabilised lens map, bit for bit against dumps from the running SDK (.oracle/gdb/{g,s})."""
import re
from pathlib import Path
import numpy as np, pytest
from insv import flowstate, gyro, lens, render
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
    from insv import gyro
    seen = {}
    for log in sorted((Path(__file__).resolve().parent.parent / ".oracle").glob("*/log")):
        text = log.read_text(errors="replace")
        clip, on, flag = re.search(r"file: (.*?\.insv) video stream", text), "flowstate: ON" in text, re.findall(r"is Bike:(\d)", text)
        if clip and on and flag and Path(clip[1]).exists(): seen[clip[1]] = flag[-1] == "1"
    if not seen: pytest.skip("no captures")
    for clip, flag in seen.items(): assert gyro.cycling(clip) == flag, clip
