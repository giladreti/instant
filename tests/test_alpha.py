"""Seam weights and their refinement against values read from the running SDK (X6, template)."""
import re
from pathlib import Path
import numpy as np, pytest
from insv import alpha, lens
from clstep import Cap
O = Path(__file__).resolve().parent.parent / ".oracle"
D = O / "gdb/x6"
ROT = np.array([(0.9999953508377075, -0.0020722399931401014, -0.0022397502325475216), (0.002059497172012925, 0.9999817609786987, -0.0056768860667943954),
                (0.002251473255455494, 0.005672247149050236, 0.9999813437461853)], np.float32)
WIDTHS = (1.1, 3), (-0.9063077569007874, 3), (-0.9848077297210693, 7.5), (-1.1, 7.5)
pytestmark = pytest.mark.skipif(not (D / "ref_out0.bin").exists(), reason="no SDK dump")
def dump(n, shape, t=np.float32): return np.fromfile(D / f"{n}.bin", t).reshape(shape)

def test_seam():
    assert np.array_equal(alpha.seam((200, 100), ROT, WIDTHS), dump("LSA3_1", (100, 200)))

def test_refine_stage():
    a, m = dump("ref_alpha0", (2, 100, 200)), dump("ref_map0", (2, 100, 200, 2))
    masks = [dump(f"ref_mask0_{i}", (800, 800)) for i in (0, 1)]
    assert np.array_equal(alpha.refine(a, m, masks, dump("ref_index0", (100, 200), np.uint8)), dump("ref_out0", (100, 200)))

def test_texture_from_our_maps():
    a = alpha.seam((200, 100), ROT, WIDTHS)
    L = lens.parse(re.search(r"lens offset: (\S+)", (O / "x6_tmpl/log").read_text()).group(1))
    m = [lens.lens_map(l, i == 0, (200, 100), (1920, 1920)) for i, l in enumerate(L)]
    masks = [dump(f"ref_mask0_{i}", (800, 800)) for i in (0, 1)]
    out = alpha.refine((a, 1 - a), m, masks, dump("ref_index0", (100, 200), np.uint8))
    assert np.array_equal(out, Cap(O / "x6_tmpl/gl").tex(0, "leftAlphaLookupMap"))
