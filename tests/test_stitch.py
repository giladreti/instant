"""The draw step on the SDK's own textures must equal its framebuffer, pixel for pixel."""
import numpy as np, pytest
from clstep import Cap, ROOT, stitch
CAPS = sorted(p.parent for p in (ROOT / ".oracle").glob("*_tmpl*/gl"))

@pytest.mark.parametrize("d", CAPS, ids=lambda d: d.name)
def test_stitch(d):
    c = Cap(d / "gl")
    for i in range(len(c.r)):
        assert (stitch(c, i)[..., :3] != c.out(i)[..., :3]).any(-1).sum() == 0
