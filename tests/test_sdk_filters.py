"""Colour plus and defringe with the networks of the SDK: parts of the SDK on pictures of ours, at many sizes, and our whole chain
against the SDK's pictures and what it gave its encoder (.oracle/filters_net, made with tools/oracle/{sdk,video}.sh)"""
import argparse, hashlib, os, re, subprocess, sys
import cv2, pytest
from clstep import *
from instant import cli, colorplus, render, sdkdefringe, sdknet
from test_colorplus import contrast, picture
SDK = ROOT / ".sdk/sdk"
pytestmark = [pytest.mark.skipif(not (SDK / "bin/models").exists(), reason="needs the SDK"), pytest.mark.usefixtures("networks")]
SIZES = [(1024, 512), (1440, 720), (1280, 720), (1080, 1080), (1000, 700)]

def scene(w, h, seed, spots):
    """Dark and soft, with white spots that have violet rims"""
    g = np.random.default_rng(seed); a = cv2.resize(g.integers(0, 120, (9, 17, 3), np.uint8), (w, h), interpolation=2).astype(np.float32)
    for _ in range(spots):
        x, y, r = (int(g.integers(*k)) for k in ((0, w), (0, h), (4, h // 8)))
        cv2.circle(a, (x, y), r + int(g.integers(2, h // 60 + 4)), tuple(int(v) for v in g.integers([70, 40, 200], [190, 120, 256])), -1); cv2.circle(a, (x, y), r, (255, 250, 252), -1)
    return np.dstack([np.clip(a + g.normal(0, 2, a.shape), 0, 255).astype(np.uint8), np.full((h, w), 255, np.uint8)])

def asked(tool, a, args):
    """Where the SDK's answer to this picture is kept: its start takes most of the time of these tests. Another picture, tool, SDK file or argument is another name"""
    files = [SDK / "lib/libMediaSDK.so", *sorted((SDK / "bin/models").glob("defringe*"))]; h = hashlib.sha256((ROOT / "tools/oracle" / tool).read_bytes())
    h.update(repr([args, a.shape, a.dtype.str, *((f.name, (s := f.stat()).st_size, s.st_mtime_ns) for f in files)]).encode()); h.update(np.ascontiguousarray(a)); return ROOT / ".oracle/sdk_answers" / f"{h.hexdigest()}.npz"

def sdk(tool, tmp, a, *args):
    kept = asked(tool, a, args)
    if kept.exists():
        with np.load(kept) as z: return z["out"], str(z["log"])
    a.tofile(tmp / "in"); env = dict(os.environ, LD_LIBRARY_PATH=f"{ROOT}/.sdk/lib:{SDK}/lib")
    r = subprocess.run([sys.executable, str(ROOT / "tools/oracle" / tool), str(SDK), *map(str, args[:-1 if "air" in args else None]), str(tmp / "in"), str(tmp / "out"), *(["air"] if "air" in args else [])], env=env, capture_output=True, text=True, check=True)
    out = np.fromfile(tmp / "out", np.uint8); assert not r.returncode and len(out), r.stderr
    kept.parent.mkdir(exist_ok=True); new = kept.with_name(f"new-{os.getpid()}.npz"); np.savez_compressed(new, out=out, log=r.stdout); new.replace(kept)
    return out, r.stdout

@pytest.mark.parametrize("air", (0, 1))
@pytest.mark.parametrize("size", SIZES)
def test_defringe(size, air, tmp_path):
    w, h = size; a = np.stack([scene(w, h, s, k) for s, k in ((0, 60), (2, 3), (3, 1), (5, 0))]); b, log = sdk("fringe.py", tmp_path, a, w, h, 0, 4, len(a), *["air"] * air)
    b = b.reshape(len(a), -1); ratios = re.findall(r"fringe_ratio : (\S+)", log); P = build(sdkdefringe.source(size, False)); W, H = sdknet.seen(size); net = sdknet.Defringe(SDK, size, air); C = sdkdefringe.Change(net, 1)
    for x, y, r in zip(a, b, ratios, strict=True):
        s = picture(P.seen, (W, H), x); c = C(s); assert C.on == y[0] and f"{sdkdefringe.ratio(s[..., :3].transpose(2, 0, 1)):.6g}" == r
        assert (picture(P.apply, size, x, c)[..., :3].ravel() != y[1:].reshape(h, w, 4)[..., :3].ravel()).sum() == 0
    net.close()

def grey(k, size, *images):
    out = cl.Image(ctx, mf.WRITE_ONLY, cl.ImageFormat(cl.channel_order.R, cl.channel_type.UNORM_INT8), shape=size); k(q, size, None, out, np.uint32(0), *(fimg(a) if a.dtype == np.float32 else img(a) for a in images))
    a = np.empty(size[::-1], np.uint8); cl.enqueue_copy(q, a, out, origin=(0, 0), region=size); return a

@pytest.mark.parametrize("size", SIZES)
def test_defringe_encoded(size, tmp_path):
    w, h = size; a = np.stack([cv2.cvtColor(scene(w, h, s, k)[..., :3].copy(), cv2.COLOR_RGB2YUV_I420) for s, k in ((0, 60), (3, 1))]); b = sdk("fringe.py", tmp_path, a, w, h, 0, 6, len(a))[0].reshape(len(a), -1)
    pack = lambda x: np.concatenate([x[:w * h].reshape(h, w), np.concatenate([p.reshape(h // 2, w // 2) for p in np.split(x[w * h:], 2)], 1)])
    P = build(sdkdefringe.source(size, False)); W, H = sdknet.seen(size); net = sdknet.Defringe(SDK, size); C = sdkdefringe.Change(net, 1)
    for x, y in zip(a, b): g = pack(x.ravel()); c = C(grey(P.seen_encoded, (W, 3 * H), g)[..., None]); assert C.on == y[0] and (grey(P.apply_encoded, (w, h * 3 // 2), g, c) != pack(y[1:])).sum() == 0
    net.close()

@pytest.mark.parametrize("size", SIZES)
def test_contrast(size, tmp_path):
    w, h = size; a = scene(w, h, 0, 40); text, half, tiny = colorplus.source(size); pad = half[0] - w // 2; p = np.concatenate([a[::-1, -pad:], a[::-1], a[::-1, :pad]], 1)
    b = sdk("contrast.py", tmp_path, p, w + 2 * pad, h)[0].reshape(h, -1, 4)[::-1, pad:pad + w, :3]
    assert (b != a[..., :3]).any() and (contrast(build(text), half, tiny, a)[..., :3] != b).sum() == 0

NET = ROOT / ".oracle/filters_net"; CLIPS = dict(l.rstrip("\n").split("\t") for l in open(ROOT / ".oracle/clips.txt")) if (ROOT / ".oracle/clips.txt").exists() else {}
VIOLET = ["--sdk-defringe", "--tint", "100", "--warmth", "-100", "--contrast", "100", "--saturation", "100"]      # makes fringes where there are none
WHAT = {"violet": VIOLET, "df": ["--sdk-defringe"], "cp": ["--sdk-colorplus"], "all": ["--sdk-defringe", "--sdk-colorplus", "--exposure", "30", "--definition", "40"]}
WHAT |= {"mix": [*WHAT["all"], "--denoise"], "violetmix": [*VIOLET, "--denoise"]}      # these captures of the SDK on one core, see docs/sdk/denoise.md
def chain(name):
    k, what = name.removeprefix("enc_").split("_"); a = argparse.ArgumentParser(); cli.clip_options(a); a = a.parse_args(["--size", "1024x512", "--plain", "--sdk", str(SDK), *WHAT[what]])
    c = render.Clip.open(CLIPS[k]); cli.settle(a, c); ten = name.startswith("enc_") and a.sdk_defringe and c.ten_bit; return c, a.denoise, ten, *cli.passes(a, c, ten, name.startswith("enc_"))

@pytest.mark.parametrize("d", sorted(p.parent for p in NET.glob("*_*/7.png")), ids=lambda d: d.name)
def test_pictures(d, tmp_path):
    c, _, _, before, _ = chain(d.name); render.frames(c, (1024, 512), tmp_path / "%d.png", 0, 8, ["-start_number", "0"], stitch="optflow", passes=before)
    for i in range(8): assert (cv2.imread(str(tmp_path / f"{i}.png")) != cv2.imread(str(d / f"{i}.png"))).sum() == 0

@pytest.mark.parametrize("d", sorted(p.parent for p in NET.glob("enc_*/frames.txt")), ids=lambda d: d.name)
def test_encoder_input(d, tmp_path):
    c, denoise, ten, before, last = chain(d.name); n = len(open(d / "frames.txt").readlines())
    kind = np.uint16 if ten else np.uint8
    render.video(c, (1024, 512), tmp_path / "o.yuv", 0, n + 3 * denoise, ["-f", "rawvideo"], stitch="template", sound="none", ten=ten, passes=before, last=last, denoise=denoise); v = np.fromfile(tmp_path / "o.yuv", kind).reshape(n + 3 * denoise, -1)
    for i in range(n): assert (v[i] != np.concatenate([np.fromfile(d / f"enc{i}_{p}.bin", kind) for p in range(3)])).sum() == 0
