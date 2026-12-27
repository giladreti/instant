"""--stitch auto: how far the seam may move before both lenses run out of picture. The numbers are made up, the last test uses the made-up clip."""
import numpy as np, pytest
from instant import autostitch as au
from instant.optflow import COLS, ROWS
from test_agree import same
from test_known_answer import frames, instant, made           # noqa: F401, the fixture

X = np.arange(COLS, dtype=np.float32)
WEIGHT = np.tile(np.clip(1 - (X - 8) / 43, 0, 1), (ROWS, 1)).astype(np.float32)          # the left lens's, 16 degrees wide

def lenses(left, right):
    """What each lens sees: the left one up to a column, the right one from another"""
    return [np.tile(v.astype(np.float32), (ROWS, 1)) for v in (X <= left, X >= right)]

def move(columns, rows=slice(None)):
    f = np.zeros((2, ROWS, COLS, 2), np.float32)
    f[0, rows, :, 0], f[1, rows, :, 0] = columns, -columns
    return list(f)

def test_goes_all_the_way_where_both_lenses_see(): assert (au.shares(lenses(45, 15), move(9), WEIGHT) == 1).all()

def test_stops_where_neither_lens_sees():
    s = au.shares(lenses(31, 26), move(12, slice(300, 400)), WEIGHT)
    assert (s[:300] == 1).all() and (s[400:] == 1).all()
    assert .2 < s[350] < .7                                    # they share 5 columns of the 12

def test_a_hole_that_the_template_has_too_does_not_count(): assert (au.shares(lenses(25, 34), move(0), WEIGHT) == 1).all()

def test_share_is_even_along_the_seam():
    s = np.ones(ROWS, np.float32); s[20] = .3; s[500:540] = .4
    e = au.even(s)
    assert (e <= s + 1e-6).all() and abs(np.diff(e)).max() < .05
    n = ROWS - au.TURN
    assert e[au.TURN + 20] < .31 and np.allclose(e[30:n - 30], e[au.TURN + 30:-30])           # the strip's ends are the same place

def test_follow_gives_way_at_once_and_comes_back_slowly():
    seam = object.__new__(au.Seam); seam.along, seam.share = WEIGHT, None
    seam.masks = [np.tile(v.astype(np.float32), (COLS, 1)) for v in (X <= 31, X >= 26)]
    line = np.dstack(np.broadcast_arrays((X + .5) / COLS, np.full((ROWS, 1), .5))).astype(np.float32)
    near, far = move(12), move(1)
    assert all(a is b for a, b in zip(seam.follow([line] * 2, far), far))                      # not touched at all
    a = seam.follow([line] * 2, near); low = seam.share.copy()
    assert low.max() < .7 and np.allclose(a[0], near[0] * low[:, None, None])
    seam.follow([line] * 2, far)
    assert np.allclose(seam.share, low + au.BACK)

def test_nothing_near_gives_optical_flow(made, tmp_path):
    """to the last bit"""
    a, b = (frames(made["shaking"], tmp_path / k, "--plain", "--stitch", k, count=5, size=(1024, 512)) for k in ("auto", "optflow"))
    assert same(a, b)
