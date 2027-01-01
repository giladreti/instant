"""The colour sliders against what the SDK worked on (.oracle/filters_gdb, made with tools/sdk/gdb/color.gdb)"""
import cv2, pytest
from clstep import *
from instant import adjust
G = ROOT / ".oracle/filters_gdb"
ALL = sorted(p.parent for p in G.glob("**/f0_lut1.bin"))
PICTURES = [d for d in ALL if (d / "f0_loc1.bin").exists()]                                     # not kept by the first runs
TEN = {d: json.loads((d / "man.json").read_text())["f0_lut0"][0] == 18 for d in ALL}           # 16UC3
NAMES = "exposure", "brilliance", "highlights", "shadows", "contrast", "brightness", "blackpoint", "saturation", "vibrance", "warmth", "tint", "definition"

def sliders(d):
    v = dict(zip(NAMES, np.fromfile(d / "f0_obj.bin", "<i4", 155)[143:].tolist())); v.pop("brilliance")
    return adjust.check(v)

@pytest.mark.parametrize("d", ALL, ids=lambda d: d.name)
def test_table(d): assert (adjust.table(sliders(d), TEN[d]).ravel() != np.fromfile(d / "f0_lut1.bin", "<u2" if TEN[d] else np.uint8)).sum() == 0

def run(kernel, size, *images):
    """Pictures of 8 bits, or 10 in the high bits of 16"""
    ten = images[0].dtype == np.uint16; fmt = cl.ImageFormat(cl.channel_order.RGBA, cl.channel_type.UNORM_INT16 if ten else cl.channel_type.UNORM_INT8)
    ims = [cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, fmt, shape=a.shape[1::-1], hostbuf=np.ascontiguousarray(a)) for a in images]
    out = cl.Image(ctx, mf.WRITE_ONLY, fmt, shape=size); kernel(q, size, None, out, np.uint32(0), *ims)
    a = np.empty((size[1], size[0], 4), images[0].dtype); cl.enqueue_copy(q, a, out, origin=(0, 0), region=size); return a

def blurred(P, small, a): return run(P.blur_down, small, run(P.blur_across, small, run(P.shrink, small, a)))

@pytest.mark.parametrize("d", PICTURES, ids=lambda d: d.name)
def test_picture(d):
    ten = TEN[d]; h, w = json.loads((d / "man.json").read_text())["f0_loc0"][1:]
    def load(n):
        if ten and n == "in": raw = np.fromfile(d / "f0_in.bin", "<u4").reshape(h, w); a = np.stack([raw >> s & 1023 for s in (0, 10, 20)], -1).astype(np.uint16)
        else: a = np.fromfile(d / f"f0_{n}.bin", "<u2" if ten else np.uint8).reshape(h, w, 3)[..., ::-1]
        return np.dstack([a * 64, np.full((h, w), 65535, np.uint16)]) if ten else np.dstack([a, np.full((h, w), 255, np.uint8)])
    v = sliders(d); P = build(adjust.source(v, (w, h), ten)); a = load("in")
    assert (run(P.adjust, (w, h), a) != load("loc0")).sum() == 0
    if "definition" in v: assert (run(P.adjust_definition, (w, h), a, blurred(P, (w // 8, h // 8), a)) != load("loc1")).sum() == 0

@pytest.mark.parametrize("ten", (False, True))
def test_blur(ten):
    """Our passes and OpenCV's, for the sizes of the web page"""
    rng = np.random.default_rng(1); kind, top, shift = (np.uint16, 1024, 6) if ten else (np.uint8, 256, 0)
    for w in (256, 1024, 1920, 2880, 3840, 5760, 7680):
        g = cv2.resize(rng.integers(0, top, (w // 32, w // 16), kind), (w, w // 2), interpolation=cv2.INTER_NEAREST); small = (w // 8, w // 16)
        g[: w // 4] = rng.integers(0, top, (w // 4, w), kind)
        P = build(adjust.source({"definition": 50}, (w, w // 2), ten) + "kernel void show(write_only image2d_t dst, unsigned int frame, read_only image2d_t b) { int2 p = (int2)(get_global_id(0), get_global_id(1)); write_imagef(dst, p, stored(smooth(b, p))); }")
        r = w // 160; ours = run(P.show, (w, w // 2), blurred(P, small, np.repeat((g << shift)[..., None], 4, 2)))[..., 0] >> shift
        theirs = cv2.resize(cv2.GaussianBlur(cv2.resize(g, small, interpolation=1), (2 * r + 1,) * 2, 0), (w, w // 2), interpolation=1)
        assert (ours != theirs).sum() == 0, w

@pytest.mark.parametrize("ten", (False, True))
def test_gain(ten):
    """The division in definition, for every strength, grey and smooth grey"""
    P = build(adjust.source({"definition": 1}, (256, 128), ten) + """kernel void every(global float *out, float up, float down) {
      int y = get_global_id(0), s = get_global_id(1); out[y * (TOP + 1) + s] = gain(y, s, up, down); }""")
    F = np.float32; n = 1024 if ten else 256; b = cl.Buffer(ctx, mf.WRITE_ONLY, 4 * n * n); every = P.every
    y, s = np.arange(n, dtype=F)[:, None], np.arange(n, dtype=F); d = y - s; ours = np.empty((n, n), F)
    for v in range(1, 101):
        up, down = (F(v) * F(.01) * F(f) for f in (.3, .6))
        every(q, (n, n), None, b, up, down); cl.enqueue_copy(q, ours, b)
        assert (ours != ((d * np.where(d >= 0, up, down) + y) + F(1)) / (y + F(1))).sum() == 0, v

def test_check():
    assert adjust.check({"exposure": 0, "tint": -100}) == {"tint": -100}
    for bad in ({"definition": -1}, {"tint": 101}, {"tint": 1.5}, {"tint": True}, {"hue": 1}):
        with pytest.raises(ValueError): adjust.check(bad)

# whole pictures with optical flow, three frames in a row, and the pictures the SDK gave to its encoder; made with sdk.sh and video.sh (ENC=3) and these sliders
FRAMES = dict(exposure=30, highlights=40, shadows=-30, contrast=25, brightness=-20, blackpoint=15, saturation=35, vibrance=-45, warmth=22, tint=-18, definition=60)
VIDEO = dict(exposure=-25, highlights=-50, shadows=60, contrast=-30, brightness=35, blackpoint=-40, saturation=-20, vibrance=50, warmth=-45, tint=30, definition=100)

def clip(log):
    import re
    from instant import render
    p = Path(re.search(r"file: (.*?\.insv) video stream", log.read_text(errors="replace"))[1])
    if not p.exists(): pytest.skip("clip not on this machine")
    return render, render.Clip.open(p)

@pytest.mark.parametrize("d", sorted(d for d in (ROOT / ".oracle").glob("filters_pic_*") if (d / "2.png").exists()), ids=lambda d: d.name[12:])
def test_frames(d, tmp_path):
    from PIL import Image
    render, c = clip(d / "log"); render.frames(c, (1024, 512), tmp_path / "%d.png", 0, 3, ["-start_number", "0"], True, 2, passes=adjust.passes(FRAMES))
    for i in range(3):
        ours, sdk = (np.asarray(Image.open(p / f"{i}.png").convert("RGB")) for p in (tmp_path, d))
        assert (ours != sdk).any(-1).sum() == 0, i

@pytest.mark.parametrize("d", sorted(d for d in (ROOT / ".oracle").glob("filters_enc_*") if (d / "enc2_2.bin").exists()), ids=lambda d: d.name[12:])
def test_encoder_input(d, tmp_path):
    logs = [d / n for n in ("gdb.log", "log") if (d / n).exists()]; render, c = clip(logs[0])
    render.video(c, (1024, 512), tmp_path / "o.yuv", 0, 3, ["-f", "rawvideo"], True, 2, sound="none", passes=adjust.passes(VIDEO))
    ours = np.fromfile(tmp_path / "o.yuv", np.uint8).reshape(3, -1)
    for i in range(3): assert (ours[i] != np.concatenate([np.fromfile(d / f"enc{i}_{p}.bin", np.uint8) for p in range(3)])).sum() == 0, i
