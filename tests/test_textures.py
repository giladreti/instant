"""The four textures of every draw (lens map, weight, both gain maps) must equal those the SDK gave its shader."""
import re
from pathlib import Path
import numpy as np, pytest
from instant import render
O = Path(__file__).resolve().parent.parent / ".oracle"
# (capture with -enable_stitchfusion and CAP=1, stitch, first frame, FlowState)
CASES = [c for c in (("stitches_x6_template_f", "template", 0, True), ("stitches_x6_optflow_f", "optflow", 0, True), ("stitches_x6_dynamicstitch_f", "dynamic", 0, True),
                     ("stitches_air_cap109", "optflow", 100, False)) if (O / c[0] / "gl/draws.jsonl").exists()]

@pytest.mark.parametrize("name,stitch,start,stabilise", CASES)
def test_textures(name, stitch, start, stabilise):
    import contextlib
    import clstep
    cap = clstep.Cap(O / name / "gl")
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (O / name / "log").read_text(errors="replace"))[1])
    if not clip.exists(): pytest.skip("clip not on this machine")
    class Now:                                                      # runs in this process, in order
        def submit(self, f, *a): self.v = f(*a); r = type("R", (), {})(); r.result = lambda v=self.v: v; return r
    c = render.Clip.open(clip); render._start(c, (1024, 512), stabilise)
    jobs = render._follow(render.STITCH[stitch], True, Now(), c, start, len(cap.r), 1, contextlib.ExitStack(), lambda plane: None)
    for i, (_, m) in enumerate(jobs):
        m = np.frombuffer(m, np.float32).reshape(-1, 100, 200); weight = cap.tex(i, "leftAlphaLookupMap")
        assert (np.moveaxis(m[:4], 0, -1) != cap.tex(i, "leftUVLookupMap")).sum() == 0, i
        assert (m[4] != (weight if weight.ndim == 2 else weight[..., 0])).sum() == 0, i
        for a, n in ((5, "leftFusionMap"), (8, "rightFusionMap")): assert (np.moveaxis(m[a:a + 3], 0, -1) != cap.tex(i, n)[..., :3]).sum() == 0, i
