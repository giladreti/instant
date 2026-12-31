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


def test_answers_are_kept(tmp_path, monkeypatch):
    """Only what was asked before comes from the folder: another input, network, size, ISO or SDK file runs the real one"""
    import kept_networks as k
    from instant import sdknet
    asked = []
    class Real:
        def __init__(self, *key): self.key = key
        def run(self, data): asked.append((self.key[1:], data)); return bytes([len(asked)]) * 4
        def close(self): asked.append("closed")
    sdk = tmp_path / "sdk"; (sdk / "lib").mkdir(parents=True); (sdk / "bin/models").mkdir(parents=True)
    for f in (sdknet.LIBRARY, "bin/models/a", "bin/models/b"): (sdk / f).write_bytes(b"x")
    monkeypatch.setattr(sdknet, "sizes", lambda model, size: (2, 4)); monkeypatch.setattr(sdknet, "Network", Real); monkeypatch.setattr(k.Kept, "folder", tmp_path / "kept"); k.Kept.folder.mkdir()
    one = k.Kept(str(sdk), "a", (1, 2), 0); first = one.run(b"ab"); assert one.run(b"ab") == first == k.Kept(str(sdk), "a", (1, 2), 0).run(b"ab") and len(asked) == 1
    assert one.run(b"ac") != first; one.close(); assert asked[-1] == "closed"; n = len(asked)
    for other in (("b", (1, 2), 0), ("a", (2, 1), 0), ("a", (1, 2), 5)): assert k.Kept(str(sdk), *other).run(b"ab") != first
    (sdk / sdknet.LIBRARY).write_bytes(b"xy"); assert k.Kept(str(sdk), "a", (1, 2), 0).run(b"ab") != first and len(asked) == n + 4
    unused = k.Kept(str(sdk), "a", (1, 2), 0); unused.close(); assert unused.poll() is None and len(asked) == n + 4
