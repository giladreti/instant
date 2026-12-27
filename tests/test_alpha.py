"""Seam rotation, fisheye masks, seam weights and their refinement against the running SDK (template stitch)."""
import re
from pathlib import Path
import numpy as np, pytest
from instant import alpha, lens, mask
from clstep import Cap
O = Path(__file__).resolve().parent.parent / ".oracle"
X6 = O / "gdb/x6"
CASES = [pytest.param(*c, id=c[0], marks=pytest.mark.skipif(not (O / f"gdb/m/{c[0]}/mask1.bin").exists(), reason="no SDK dump"))
         for c in (("x6", "X6", 1920, 15.), ("air", "X4 Air", 3840, 0.), ("air2", "X4 Air", 3840, 0.), ("x4", "X4", 2880, 0.),
                   ("x5", "X5", 3840, 15.), ("x5b", "X5", 3840, 15.))]

def lenses(c): return lens.parse(re.search(r"lens offset: (\S+)", (O / f"{c}_tmpl/log").read_text()).group(1))
def maps(L, src): return [lens.lens_map(l, i == 0, (200, 100), (src, src)) for i, l in enumerate(L)]
def dump(d, n, shape, t=np.float32): return np.fromfile(d / f"{n}.bin", t).reshape(shape)

@pytest.mark.parametrize("c,camera,src,bottom", CASES)
def test_rotation(c, camera, src, bottom):
    rot = re.search(r"^IMU \(5, 3, 3\) (\[.*\])$", (O / "gdb/m" / c / "gdb.log").read_text(), re.M).group(1)
    assert np.array_equal(alpha.rotation(lenses(c)), np.array(eval(rot), np.float32))

@pytest.mark.parametrize("c,camera,src,bottom", CASES)
def test_masks(c, camera, src, bottom):
    for i, m in enumerate(mask.masks(lenses(c), camera, maps(lenses(c), src))):
        assert np.array_equal(m, dump(O / "gdb/m" / c, f"mask{i}", (800, 800)))

@pytest.mark.parametrize("c,camera,src,bottom", CASES)
def test_texture_from_offset_string(c, camera, src, bottom):
    L = lenses(c)
    m = maps(L, src)
    out = alpha.weights(L, m, mask.masks(L, camera, m), bottom=bottom)
    cap = Cap(O / f"{c}_tmpl/gl")
    for frame in (0, 1):
        assert np.array_equal(out, cap.tex(frame, "leftAlphaLookupMap"))

@pytest.mark.skipif(not (X6 / "ref_out0.bin").exists(), reason="no SDK dump")
def test_index_and_refine_stage():
    a, m = dump(X6, "ref_alpha0", (2, 100, 200)), dump(X6, "ref_map0", (2, 100, 200, 2))
    idx = alpha.index_map(a)
    assert np.array_equal(idx, dump(X6, "ref_index0", (100, 200), np.uint8))
    assert np.array_equal(alpha.refine(a, m, [dump(X6, f"ref_mask0_{i}", (800, 800)) for i in (0, 1)], idx), dump(X6, "ref_out0", (100, 200)))
