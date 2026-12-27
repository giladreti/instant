"""Length, sound and encoder settings of whole exports against the SDK's own mp4 (.oracle/encode_*, made by video.sh)"""
import subprocess
from pathlib import Path
import numpy as np
import pytest
from instant import export, render

ROOT = Path(__file__).parents[1]
CLIPS = dict(l.split("\t") for l in (ROOT / ".oracle/clips.txt").read_text().splitlines()) if (ROOT / ".oracle/clips.txt").exists() else {}
CASES = [k for k in ("x4", "air", "x5", "x5b", "x6") if k in CLIPS and Path(CLIPS[k]).exists() and (ROOT / f".oracle/encode_{k}/out.mp4").exists()]

def decoded(f, kind, *a): return subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-map", f"0:{kind}:0", *a, "-"], stdout=subprocess.PIPE, check=True).stdout
def frames(f): return [l.split(b",")[-1] for l in decoded(f, "v", "-f", "framemd5").splitlines() if l[:1] != b"#"]

@pytest.mark.parametrize("k", CASES)
def test_length(k):
    c = render.Clip.open(CLIPS[k]); n = export.length(c)
    assert n == c.frames + 1 == len(frames(ROOT / f".oracle/encode_{k}/out.mp4"))

@pytest.mark.parametrize("k", CASES)
def test_sound(k, tmp_path):
    c = render.Clip.open(CLIPS[k]); export.sound(c, 0, export.length(c), tmp_path / "s.m4a")
    a, b = (np.frombuffer(decoded(f, "a", "-f", "f32le"), "<f4") for f in (tmp_path / "s.m4a", ROOT / f".oracle/encode_{k}/out.mp4"))
    assert len(a) == len(b) == 2 * export.samples(c, export.length(c)) and (a != b).sum() == 0

def test_raw_sound():
    """The samples given to the encoder, x4: whole, and from a later frame"""
    f = ROOT / ".oracle/encode_x4/audio.f32"
    if "x4" not in CASES or not f.exists(): pytest.skip("no capture")
    c = render.Clip.open(CLIPS["x4"]); n = export.samples(c, export.length(c)); sdk = np.fromfile(f, "<f4").reshape(-1, 2)
    assert np.array_equal(np.concatenate(list(export.raw_sound(c, 0, n))), sdk)
    assert np.array_equal(np.concatenate(list(export.raw_sound(c, 30, 4096))), sdk[48048:48048 + 4096])

ENCODED = [(k, d, o) for k, d, o in (("x4", "x4", {}), ("x4", "x4_rate", {"bitrate": 6000000}), ("x4", "x4_10b265rate", {"codec": "libx265", "bitrate": 6000000}), ("x5", "x5", {}), ("x5b", "x5b", {}), ("air", "air", {}),
    ("x6", "x6", {}), ("x6", "x6_h265", {"codec": "libx265"}), ("x6", "x6_10b", {"ten": True})) if (ROOT / f".oracle/encode_{d}/video.yuv").exists() and k in CASES]

@pytest.mark.parametrize("k,d,o", ENCODED)
def test_encoder(k, d, o, tmp_path):
    """The pictures the SDK gave its encoder, through ours. libx264 makes as many slices as there are processors: same computer only"""
    c = render.Clip.open(CLIPS[k]); d = ROOT / ".oracle" / f"encode_{d}"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p10le" if o.get("ten") else "yuvj420p" if c.full_range else "yuv420p", "-s", "1024x512", "-r", c.rate,
                    "-i", str(d / "video.yuv"), *export.encoder(c, **o), str(tmp_path / "o.mp4")], check=True)
    assert frames(tmp_path / "o.mp4") == frames(d / "out.mp4")

@pytest.mark.parametrize("k", CASES[:1])
def test_whole(k, tmp_path):
    """From the clip to the mp4: every decoded frame"""
    render.video(render.Clip.open(CLIPS[k]), (1024, 512), tmp_path / "o.mp4")
    assert frames(tmp_path / "o.mp4") == frames(ROOT / f".oracle/encode_{k}/out.mp4")
