"""Where the SDK would remove flicker, against its log (`-enable_deflicker`, video export)"""
from pathlib import Path

import pytest

from insv import deflicker, render

O = Path(__file__).parent.parent / ".oracle"
CLIPS = dict(l.split("\t") for l in (O / "clips.txt").read_text().splitlines()) if (O / "clips.txt").exists() else {}


@pytest.mark.parametrize("k", CLIPS)
def test_intervals(k):
    c = render.Clip.open(CLIPS[k])
    found = [(a, round(b, 1)) for a, b in deflicker.intervals(c)]
    assert found == ([(0, 10810.8)] if k == "x6" else [])
    if found:
        with pytest.raises(NotImplementedError):
            deflicker.check(c, 0, 14)
    else:
        deflicker.check(c, 0, 14)
