"""The lens map must equal the SDK's, bit for bit, on every sample."""
import re
from pathlib import Path
import numpy as np, pytest
from instant import lens
from clstep import Cap
O = Path(__file__).resolve().parent.parent / ".oracle"

@pytest.mark.parametrize("name,src", [("x6_tmpl", 1920), ("air_tmpl", 3840), ("air2_tmpl", 3840), ("x4_tmpl", 2880), ("x5_tmpl", 3840), ("x5b_tmpl", 3840)])
def test_lens_map(name, src):
    d = O / name
    if not d.exists(): pytest.skip("no SDK capture")
    L = lens.parse(re.search(r"lens offset: (\S+)", (d / "log").read_text()).group(1))
    c = Cap(d / "gl")
    m = lens.merge(*[lens.lens_map(l, i == 0, (200, 100), (src, src)) for i, l in enumerate(L)], src)
    for i in range(len(c.r)):
        t = c.tex(i, "leftUVLookupMap")
        assert m.dtype == t.dtype and m.shape == t.shape
        assert (m.view(np.uint32) != t.view(np.uint32)).sum() == 0
