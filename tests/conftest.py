"""The comparisons decode the same moments of the same few clips again and again, which was most of their time. Here they share the
pictures, kept in .oracle/decoded. Not for tests of decoding, nor for whole exports: those go the whole way."""
import os
from pathlib import Path
import numpy as np, pytest
from instant import render

ORACLE = Path(__file__).resolve().parent.parent / ".oracle"
STORE, MOST = ORACLE / "decoded", 5 << 30                   # bytes
OWN_WAY = {"test_decode", "test_agree", "test_whole_export", "test_full_size", "test_gpu_encoder", "test_watch", "test_fog", "test_known_answer", "test_export"}


def shared(decode, store=STORE, most=MOST):
    """`render._from_file`, but pictures there already are read"""
    def pictures(clip, start, count, room=None):
        s = Path(clip.path).stat(); w, h = clip.size; kind = np.dtype("<u2" if clip.ten_bit else "u1")
        name = lambda n: store / f"{s.st_dev}-{s.st_ino}-{s.st_size}-{s.st_mtime_ns}-{w}x{h}-{clip.pix_fmt}-{n}"
        cut, whole = [2 * w * h, 2 * w * h * 5 // 4], 3 * w * h
        have = 0
        while have < count and name(start + have).exists(): have += 1
        for n in range(start, start + have):
            a = np.fromfile(name(n), kind); assert a.size == whole, name(n)
            yield [p.reshape(2, y, x) for p, (y, x) in zip(np.split(a, cut), ((h, w), (h // 2, w // 2), (h // 2, w // 2)))]
        if have == count: return
        room = most - sum(f.stat().st_size for f in store.glob("*")) if store.is_dir() else most
        for n, planes in enumerate(decode(clip, start + have, count - have), start + have):
            size = whole * kind.itemsize
            if room >= size:
                store.mkdir(exist_ok=True); new = store / f"new-{os.getpid()}-{n}"
                with open(new, "wb") as f:
                    for p in planes: f.write(np.ascontiguousarray(p))
                new.replace(name(n)); room -= size
            yield planes
    return pictures


@pytest.fixture(autouse=True)
def share_pictures(request, monkeypatch):
    if ORACLE.is_dir() and request.module.__name__ not in OWN_WAY: monkeypatch.setattr(render, "_from_file", shared(render._from_file))
