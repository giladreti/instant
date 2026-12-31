"""Decoding on the GPU gives the CPU's pictures, and none is lost when the GPU fails."""
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
import numpy as np, pytest
from instant import render
from test_known_answer import made                             # noqa: F401, the fixture
LIST = Path(__file__).resolve().parent.parent / ".oracle/clips.txt"
CLIPS = dict(l.split("\t")[:2] for l in LIST.read_text().splitlines()) if LIST.exists() else {}
FAIL = "import sys; w = sys.stdout.buffer; w.write(sys.stdin.buffer.read({n})); w.flush(); print('HW busy now', file=sys.stderr, flush=True); {rest}"

def clip(key):
    if key not in CLIPS or not Path(CLIPS[key]).exists(): pytest.skip("clip not on this machine")
    return render.Clip.open(CLIPS[key])

def same(a, b): return len(a) == len(b) and all((x == y).all() for f, g in zip(a, b) for x, y in zip(f, g))

@pytest.mark.parametrize("key,start", [("x4", 0), ("x4", 47), ("air", 0), ("x5", 31), ("x6", 0), ("x6", 40)])
def test_gpu_equals_cpu(key, start):
    c = clip(key)
    gpu = render._on_gpu(c)
    if not gpu: pytest.skip("no GPU to decode with")
    cpu = list(render._decode(c, start, 5))
    with render._alone(True): got = list(render._decode(c, start, 5, gpu))
    if got[-1] is None:                              # a busy GPU may give up, but what it gave before that has to be right
        assert same(cpu[:len(got) - 1], got[:-1]) and same(cpu, list(render._decoded(c, start, 5)))
        pytest.skip("the GPU was too busy to decode everything")
    assert same(cpu, got)

@pytest.mark.parametrize("whole", [0, 1, 3])
@pytest.mark.parametrize("ends", [True, False])
def test_goes_on_without_the_gpu(whole, ends, monkeypatch, capfd):
    """whole: pictures that come out before the failure. ends: the decoder stops there, or goes on and leaves one out"""
    c = clip("x6")
    cpu, popen, seen = list(render._decode(c, 0, 5)), subprocess.Popen, []
    size = sum(p.nbytes for p in cpu[0])
    def fake(cmd, **k):
        seen.append("-hwaccel" in cmd)
        if not seen[-1]: return popen(cmd, **k)
        rest = "" if ends else f"sys.stdin.buffer.read({size}); w.write(sys.stdin.buffer.read())"
        real = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return popen(["python3", "-c", FAIL.format(n=whole * size, rest=rest)], stdin=real.stdout, **k)
    monkeypatch.setattr(render, "_on_gpu", lambda clip: ["-threads", "1", "-hwaccel", "vaapi"])
    monkeypatch.setattr(subprocess, "Popen", fake)
    alone = render._alone
    monkeypatch.setattr(render, "_alone", lambda: alone(True))      # wait for other tests
    assert same(list(render._decoded(c, 0, 5)), cpu) and seen == [True, False]
    said = re.search(r"could not decode frame (\d+)", capfd.readouterr().err)
    assert said and int(said[1]) <= whole             # earlier when the real GPU gave up before the made-up one

def test_one_at_a_time(monkeypatch, tmp_path):
    """While another instant decodes on the GPU this one takes the CPU at once, and the GPU again after it"""
    seen = []
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(render, "_on_gpu", lambda clip: ["gpu"])
    monkeypatch.setattr(render, "_decode", lambda clip, start, count, gpu=(), room=None: seen.append(bool(gpu)) or iter(range(count)))
    first = render._decoded(None, 0, 3); next(first)
    assert list(render._decoded(None, 0, 3)) == [0, 1, 2] and seen == [True, False]
    pid = os.fork()                                  # a worker that lives on must not keep it
    if not pid: time.sleep(20); os._exit(0)
    first.close()
    assert list(render._decoded(None, 0, 3)) == [0, 1, 2] and seen == [True, False, True]
    os.kill(pid, 9); os.waitpid(pid, 0)

def test_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("INSTANT_DECODE", "cpu")
    assert render._on_gpu(None) == []
    monkeypatch.setenv("INSTANT_DECODE", "gpu")
    with pytest.raises(ValueError): render._on_gpu(None)


def test_an_empty_recording_is_named_so(monkeypatch, tmp_path):
    monkeypatch.setattr(render.meta, "read", lambda p: {})
    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": '{"streams": []}'})())
    with pytest.raises(ValueError, match="no pictures"):
        render.Clip.open(tmp_path / "a.insv")

def test_picture_that_the_chip_does_not_decode(made, tmp_path, monkeypatch, capfd):
    """The processor goes on from there: the same pictures"""
    from instant import decoder; from test_chip import export
    if not decoder.native.library("decode", "libavformat", "libavcodec", "libavutil") or not render._on_gpu(render.Clip.open(made["shaking"])): pytest.skip("no decoder of our own here")
    alone = render._alone; monkeypatch.setattr(render, "_alone", lambda: alone(True))          # another test may be decoding now
    a = export(made, tmp_path / "a", monkeypatch, stitch="template"); image, n = decoder.Surfaces.planes, [0]
    def broken(self, *k):
        n[0] += 1
        if n[0] > 6: raise RuntimeError("no such picture")                     # each lens of a picture asks once
        return image(self, *k)
    monkeypatch.setattr(decoder.Surfaces, "planes", broken); b = export(made, tmp_path / "b", monkeypatch, stitch="template")
    assert n[0] == 7 and (a == b).all() and "the CPU goes on" in capfd.readouterr().err
