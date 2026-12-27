"""Exports at 5760x2880 against what the SDK gave its encoder. A frame has 25 MB, so .oracle/stitches_full_CLIP_WHAT keeps only the SHA-256 of
its planes; made with ENC=6 SZ=5760x2880 tools/oracle/video.sh, denoise on one core."""
import argparse, hashlib, json
from pathlib import Path
import numpy as np, pytest
from instant import cli, render
ROOT = Path(__file__).resolve().parent.parent; O = ROOT / ".oracle"; SDK = ROOT / ".sdk/sdk"; W, H = 5760, 2880
CLIPS = dict(l.rstrip("\n").split("\t")[:2] for l in open(O / "clips.txt") if "\t" in l) if (O / "clips.txt").exists() else {}
WHAT = {"tmpl": ["--stitch", "template"], "opt": ["--stitch", "optflow"], "dyn": ["--stitch", "dynamic"], "ai": ["--stitch", "sdk-ai"], "fus": ["--fusion"], "a11": ["--accessory", "lens-guard-a"],
        "cp": ["--sdk-colorplus"], "df": ["--sdk-defringe"], "den": ["--denoise"], "10b": ["--10bit"], "violet": ["--tint", "100", "--warmth", "-100", "--contrast", "100", "--saturation", "100"]}

def export(name, count, out):
    """Our frames as the SDK's encoder would get them, one flat array each. name: CLIP_WHAT_WHAT..."""
    k, *what = name.split("_"); p = argparse.ArgumentParser(); cli.clip_options(p); p.add_argument("--10bit", dest="ten_bit", action="store_true")
    a = p.parse_args(["--size", f"{W}x{H}", "--plain", "--sdk", str(SDK), *(x for w in what for x in WHAT[w])])
    c = cli.opened(CLIPS[k], a); cli.settle(a, c); ten = (a.ten_bit or a.denoise or a.sdk_defringe) and c.ten_bit; before, last = cli.passes(a, c, ten, True); more = 3 * a.denoise
    render.video(c, a.size, out, 0, count + more, ["-f", "rawvideo"], stitch=a.stitch, fusion=a.fusion, sound="none", ten=ten, passes=before, last=last, denoise=a.denoise)
    n = W * H * 3 // 2 * (1 + ten); assert out.stat().st_size == n * (count + more)
    return np.memmap(out, np.uint8, "r").reshape(-1, n)[:count]

def planes(frame):
    n = len(frame) // 6; return frame[:4 * n], frame[4 * n:5 * n], frame[5 * n:]

@pytest.mark.parametrize("name", sorted(p.parent.name.removeprefix("stitches_full_") for p in O.glob("stitches_full_*/sums.json")))
def test_encoder_input(name, tmp_path, monkeypatch):
    monkeypatch.setenv("INSTANT_SDK", str(SDK)); sums = json.loads((O / f"stitches_full_{name}/sums.json").read_text()); out = tmp_path / "o.yuv"
    for i, (frame, sdk) in enumerate(zip(export(name, len(sums), out), sums)): assert [hashlib.sha256(p).hexdigest() for p in planes(frame)] == sdk, f"frame {i}"
    out.unlink()

@pytest.mark.skipif(not (O / "stitches_tiles/tiles.json").exists(), reason="no capture")
def test_tiles():
    """The order in which the denoiser's search visits a level, read from the running SDK on one core. The frames above are the same with one halving less"""
    from instant.blockflow import _tiles
    for level in json.loads((O / "stitches_tiles/tiles.json").read_text()):
        cols, rows = level["nb"]; assert _tiles(rows, cols).tolist() == [[t[1], t[0], t[5], t[4]] for t in level["tiles"]], (rows, cols)
