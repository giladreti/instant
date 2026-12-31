"""--codec hevc_vaapi: the graphics chip encodes. Its pictures are not the SDK's encoder's, but what goes in is"""
import argparse, json, subprocess
import numpy as np, pytest
from instant import cli, export, render
from test_known_answer import instant, made           # noqa: F401, the fixture

chip = pytest.mark.skipif(not export.DEVICE.exists(), reason="no graphics chip")
SIZE = 1024, 512

def looked(file):
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-count_packets", "-show_streams", "-of", "json", file], capture_output=True, check=True).stdout)["streams"][0]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", file, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout           # another format could change the range
    return s, np.frombuffer(raw, np.uint8).reshape(-1, SIZE[1] * 3 // 2 * SIZE[0]).astype(int)

@chip
def test_close_to_the_other_encoder(made, tmp_path):
    for codec in ("libx265", export.GPU):
        instant("video", made["shaking"], tmp_path / f"{codec}.mp4", "--count", 6, "--size", "1024x512", "--bitrate", "20M", "--no-flowstate", "--codec", codec)          # unsteady, so that no two frames are alike
    (a, p), (b, q) = (looked(tmp_path / f"{c}.mp4") for c in ("libx265", export.GPU))
    assert a["nb_read_packets"] == b["nb_read_packets"] == "6" and b["codec_name"] == "hevc" and all(a[k] == b[k] for k in ("pix_fmt", "color_range", "color_space", "r_frame_rate", "codec_tag_string"))
    n = SIZE[0] * SIZE[1]; assert all(np.abs((p - q)[:, k].mean(1)).max() < .3 for k in (slice(0, n), slice(n, n * 5 // 4), slice(n * 5 // 4, None)))               # a wrong range would move the mean
    assert all(2 * np.abs(p[i] - q[i]).mean() < np.abs(p[i] - q[i - 1]).mean() for i in range(1, 6))        # the right frame in every place

def test_goes_by_bitrate_only():
    a = argparse.Namespace(codec=export.GPU, crf=20, preset=None, bitrate=None)
    with pytest.raises(ValueError, match="goes by --bitrate"): cli.coder(a, None, False, SIZE)

def test_without_a_chip(monkeypatch, tmp_path):
    monkeypatch.setattr(export, "DEVICE", tmp_path / "none"); c = argparse.Namespace(bitrate=1, rate="30")
    with pytest.raises(ValueError, match="VAAPI"): export.encoder(c, export.GPU)

@chip
def test_fast(made, tmp_path):
    """The chip's quick encoder: every picture in its place and near to the usual one's, over several groups and with other bitrates; also in a film"""
    for rate in ("3M", "20M"):
        for name, options in (("a", ["--fast"]), ("b", ["--codec", export.GPU])): instant("video", made["shaking"], tmp_path / f"{name}.mp4", "--count", 6, "--size", "1024x512", "--no-flowstate", "--bitrate", rate, *options)
        (a, p), (b, q) = (looked(tmp_path / f"{n}.mp4") for n in "ab"); assert a["nb_read_packets"] == "6" and all(a[k] == b[k] for k in ("codec_name", "pix_fmt", "color_range", "color_space", "codec_tag_string"))
        assert np.abs((p - q).mean(1)).max() < .5 and all(2 * np.abs(p[i] - q[i]).mean() < np.abs(p[i] - q[i - 1]).mean() for i in range(1, 6))
    (tmp_path / "p.json").write_text(json.dumps({"instant": 1, "clip": str(made["shaking"]), "size": "1024x512", "options": {"crf": 20}, "shots": [{"name": "a", "start": 0, "end": .2}]}))
    instant("render", tmp_path / "p.json", "--fast", "-o", tmp_path); assert looked(tmp_path / "a.mp4")[0]["codec_name"] == "hevc"

def test_fast_without_a_chip(monkeypatch, tmp_path):
    monkeypatch.setattr(export, "DEVICE", tmp_path / "none"); c = argparse.Namespace(bitrate=9, rate="30"); a = argparse.Namespace(fast=True, crf=None, preset=None, bitrate=None)
    o, usual = cli.coder(a, c, False, SIZE), export.encoder(c); assert "superfast" in o and [x if x != "superfast" else "veryfast" for x in o] == usual
    a.crf = 20
    with pytest.raises(ValueError, match="--fast"): cli.coder(a, c, False, SIZE)

@chip
def test_a_film_of_two_shots(made, tmp_path):
    """Faded frames go through an encoder of their own"""
    for codec in ("libx265", export.GPU):
        (tmp_path / "p.json").write_text(json.dumps({"instant": 1, "clip": str(made["shaking"]), "size": "1024x512", "options": {"codec": codec, "bitrate": "20M"},
                                                     "shots": [{"name": "a", "start": 0, "end": .2, "fade": [.1, 0]}, {"name": "b", "start": .1, "end": .2}]}))
        instant("render", tmp_path / "p.json", "--join", tmp_path / f"{codec}.mp4")
    (a, p), (b, q) = (looked(tmp_path / f"{c}.mp4") for c in ("libx265", export.GPU))
    assert b["codec_name"] == "hevc" and a["color_range"] == b["color_range"] == "pc" and p.shape == q.shape
    assert np.abs((p - q).mean(1)).max() < .3 and p[0].mean() < p[2].mean() - 5            # a wrong range would move the mean; the first is darker

@chip
def test_quick_keeps_the_bitrate(tmp_path):
    """Easy pictures, then hard ones, then easy ones: the groups' qualities differ, and still all of it decodes, near to what went in and near to the bitrate"""
    clip = argparse.Namespace(rate="30", bitrate=8000000, full_range=True, space=("bt709",)); out, n = tmp_path / "q.mp4", 240; w, h = SIZE
    options = export.quick(clip, SIZE); direct = export._direct(options, clip, SIZE, False, 0, [], [str(out)]); assert direct and options[-1] == "8"
    r = np.random.default_rng(1); ramp = np.add.outer(np.arange(h) // 4, np.arange(w) // 8).astype(np.uint8); rough = r.integers(0, 40, (8, h, w), np.uint8)
    luma = [ramp + (rough[i % 8] if 80 <= i < 160 else 0) + i % 7 for i in range(n)]; p = direct.begin(subprocess.PIPE)
    with direct.open(p.stdin.fileno()) as give:
        for y in luma: give(np.concatenate([y.astype(np.uint8).ravel(), np.full(w * h // 2, 128, np.uint8)]))
    p.stdin.close(); assert p.wait() == 0
    said = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-f", "null", "-"], capture_output=True, text=True).stderr; s, seen = looked(out); assert not said and len(seen) == n
    off = [np.abs(seen[i][:w * h] - luma[i].ravel()).mean() for i in range(n)]; assert max(off[:80] + off[170:]) < 6 and max(off) < 14
    size = out.stat().st_size * 8 / 8; assert .3 * 8e6 < size < 1.35 * 8e6
