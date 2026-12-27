"""The pictures the tests share are the decoder's"""
import types
import numpy as np, pytest
from conftest import shared

@pytest.mark.parametrize("ten", [False, True])
def test_shared(ten, tmp_path):
    f = tmp_path / "clip"; f.write_bytes(b"x"); kind = "<u2" if ten else "u1"; made = []; clip = types.SimpleNamespace(path=f, size=(8, 4), ten_bit=ten, pix_fmt="p")
    def decode(c, start, count):
        for n in range(start, start + count): made.append(n); yield [np.full((2, h, w), n * 3 + i, kind) for i, (h, w) in enumerate(((4, 8), (2, 4), (2, 4)))]
    get = shared(decode, tmp_path / "s", 5 * 96 * (1 + ten)); same = lambda start, count: [[(p.shape, int(p.min()), int(p.max()), p.dtype.str) for p in x] for x in get(clip, start, count)]
    want = lambda start, count: [[(p.shape, int(p.min()), int(p.max()), p.dtype.str) for p in x] for x in decode(clip, start, count)]
    for at in (0, 3), (1, 2), (0, 5), (4, 3): got = same(*at); seen = made[:]; assert got == want(*at); made[:] = seen
    assert made == [0, 1, 2, 3, 4, 5, 6] and len(list((tmp_path / "s").iterdir())) == 5           # full: the rest is decoded each time
    f.write_bytes(b"xy"); made.clear(); same(0, 1); assert made == [0]                         # another file by that name
