"""Decoding on the GPU gives the CPU's pictures, and none is lost when the GPU fails."""
import subprocess
from pathlib import Path
import numpy as np, pytest
from insv import render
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
    cpu, got = list(render._decode(c, start, 5)), list(render._decode(c, start, 5, gpu))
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
    assert same(list(render._decoded(c, 0, 5)), cpu) and seen == [True, False]
    assert f"could not decode frame {whole}" in capfd.readouterr().err

def test_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("INSV_DECODE", "cpu")
    assert render._on_gpu(None) == []
    monkeypatch.setenv("INSV_DECODE", "gpu")
    with pytest.raises(ValueError): render._on_gpu(None)
