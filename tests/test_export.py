"""The passes of a video export against captures of the SDK's (.oracle/*_video/gl)"""
import pytest
from clstep import *
from instant.render import export_kernels
CASES = [k for k in ("x4", "x6") if (ROOT / f".oracle/{k}_video/gl/draws.jsonl").exists()]
TYPE = {"rgba8": (cl.channel_order.RGBA, cl.channel_type.UNORM_INT8, np.uint8, 4), "rgba16": (cl.channel_order.RGBA, cl.channel_type.UNORM_INT16, np.uint16, 4),
        "gray8": (cl.channel_order.R, cl.channel_type.UNORM_INT8, np.uint8, 1), "gray16": (cl.channel_order.R, cl.channel_type.UNORM_INT16, np.uint16, 1)}

def image(a, kind):
    o, t, d, n = TYPE[kind]
    return cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, cl.ImageFormat(o, t), shape=a.shape[1::-1], hostbuf=np.ascontiguousarray(a, d))

def run(kernel, size, kind, *args):
    o, t, d, n = TYPE[kind]
    out = cl.Image(ctx, mf.WRITE_ONLY, cl.ImageFormat(o, t), shape=size); kernel(q, size, None, out, np.uint32(0), *args)
    a = np.empty((size[1], size[0], n), d); cl.enqueue_copy(q, a, out, origin=(0, 0), region=size); return a.squeeze()

def planar(luma, chroma):
    """The SDK's luma and interleaved chroma textures as our single picture"""
    return np.vstack([luma, np.hstack([chroma[:, ::2], chroma[:, 1::2]])])

def filed(a):
    """The same with u and v one after the other, as the last picture has them"""
    h, w = a.shape[0] * 2 // 3, a.shape[1] // 2
    return np.concatenate([a[:h].ravel(), a[h:, :w].ravel(), a[h:, w:].ravel()]).reshape(a.shape)

def setup(k):
    c = Cap(ROOT / f".oracle/{k}_video/gl"); ten = k == "x6"
    return c, ten, build(export_kernels(not ten, ten)), lambda *p: [i for i, r in enumerate(c.r) if r["prog"] in p]

def packed(c, i, pair, ten):
    """Output of the luma draw i and the chroma draw after it"""
    j = next(j for j in range(i + 1, len(c.r)) if c.r[j]["prog"] == pair); h = c.r[i]["viewport"][3]
    k = c.out(i)[:h].reshape(h, -1), c.out(j)[h:h + h // 2].reshape(h // 2, -1)
    return planar(*[a.copy().view("<u2") if ten else a for a in k])

@pytest.mark.parametrize("k", CASES)
def test_draw(k):
    c, ten, P, at = setup(k); kind = "rgba16" if ten else "rgba8"
    for i in at(18)[:3]:
        r = c.r[i]; w, h = r["out"]["dim"]; tf, fs = c.uni(i, "TexFormatParam"), c.uni(i, "FSParam"); st = int(round((r["count"] / 12) ** .5))
        Y = [img(c.tex(i, s)) for s in ("samplerImage", "samplerImage_sub0", "samplerImage_sub1", "samplerImageRight", "samplerImageRight_sub0", "samplerImageRight_sub1")]
        a = run(P.stitch, (w, h), kind, Y[0], fimg(params((w, h), (2 * st, st), fs[:16], tf[16:33], tf[34:36], fs[16:18], tf[36:38])),
                fimg(maps(c.tex(i, "leftUVLookupMap"), c.tex(i, "leftAlphaLookupMap"))), *Y)[::-1, :, :3]
        g = c.out(i)[..., :3]
        g = np.rint(g * 1023).astype(int) if ten else g
        d = a // 64 != g if ten else a != g
        assert d.sum() == 0, (i, int(d.sum()), int(np.abs(a.astype(int) // (64 if ten else 1) - g).max()))

@pytest.mark.parametrize("k", CASES)
def test_pack(k):
    c, ten, P, at = setup(k)
    for first in (True, False):
        prog, pair = (36, 39) if first else (42, 45); t = ten and first
        for i in at(prog)[:3]:
            rgb = c.tex(i, "tex")[::-1]; h, w = rgb.shape[:2]
            if t: rgb = np.rint(rgb * 1023) * 64
            src = image(rgb, "rgba16" if t else "rgba8")
            a = run(P.pack1 if first else P.pack2, (w, h * 3 // 2), "gray16" if t else "gray8", src, src)
            j = [j for j in range(i + 1, len(c.r)) if c.r[j]["prog"] == pair]
            if j and c.r[j[0]]["uniforms"]["tex"]["blob"] == c.r[i]["uniforms"]["tex"]["blob"]:
                b = packed(c, i, pair, t); assert (a != (b if first else filed(b))).sum() == 0, (first, i)

@pytest.mark.parametrize("k", CASES)
def test_unpack(k):
    c, ten, P, at = setup(k)
    for i in at(33)[:3]:
        y, u, v = (c.tex(i, s) for s in ("samplerImage", "samplerImage_sub0", "samplerImage_sub1"))
        yuv = image(np.vstack([y, np.hstack([u, v])]), "gray16" if ten else "gray8"); h, w = y.shape
        assert (run(P.unpack, (w, h), "rgba8", yuv, yuv)[..., :3] != c.out(i)[::-1, :, :3]).sum() == 0, i

ENCODER = sorted(d.name for d in (ROOT / ".oracle/gdb/encof").glob("*") if (d / "frames.txt").exists())

@pytest.mark.parametrize("k", ENCODER)
def test_encoder_input(k, tmp_path):
    """The whole export, with optical flow, against the pictures the SDK handed to its encoder"""
    import re
    from instant import render
    d = ROOT / ".oracle/gdb/encof" / k
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (d / "gdb.log").read_text(errors="replace"))[1])
    if not clip.exists(): pytest.skip("clip not on this machine")
    n = len((d / "frames.txt").read_text().splitlines())
    render.video(render.Clip.open(clip), (1024, 512), tmp_path / "o.yuv", 0, n, ["-f", "rawvideo"], True, 2, sound="none")
    ours = np.fromfile(tmp_path / "o.yuv", np.uint8).reshape(n, -1)
    for i in range(n): assert (ours[i] != np.concatenate([np.fromfile(d / f"enc{i}_{p}.bin", np.uint8) for p in range(3)])).sum() == 0, i

# exports with other stitches: stitches_enc_CLIP_STITCH[_fus][_aACCESSORY][_10b]
OTHER = sorted(d.name for d in (ROOT / ".oracle").glob("stitches_enc_*") if (d / "frames.txt").exists())

@pytest.mark.parametrize("k", OTHER)
def test_other_stitch(k, tmp_path, monkeypatch):
    monkeypatch.setenv("INSTANT_SDK", str(ROOT / ".sdk/sdk"))
    import re
    from instant import render
    d = ROOT / ".oracle" / k
    clip = Path(re.search(r"file: (.*?\.insv) video stream", (d / "log").read_text(errors="replace"))[1])
    if not clip.exists(): pytest.skip("clip not on this machine")
    n = len((d / "frames.txt").read_text().splitlines())
    c = render.Clip.open(clip); c.accessory = int((re.search(r"_a(\d+)", k) or [0, 0])[1])
    render.video(c, (1024, 512), tmp_path / "o.yuv", 0, n, ["-f", "rawvideo"], True, 2, {"ai": "sdk-ai"}.get(k.split("_")[3], k.split("_")[3]), "_fus" in k, "none", k.endswith("_10b"))
    ours = np.fromfile(tmp_path / "o.yuv", np.uint8).reshape(n, -1)
    for i in range(n): assert (ours[i] != np.concatenate([np.fromfile(d / f"enc{i}_{p}.bin", np.uint8) for p in range(3)])).sum() == 0, i

SLIDERS = dict(exposure=20, contrast=30, saturation=25, definition=40)

@pytest.mark.parametrize("name,sliders", (("x6_10b", {}), ("x6_10b_sliders", SLIDERS)))
def test_ten_bit_input(name, sliders, tmp_path):
    """The same for a 10 bit export, without and with the colour sliders"""
    from instant import adjust, render
    sdk = ROOT / f".oracle/encode_{name}/video.yuv"; n = 10
    if not sdk.exists(): pytest.skip("no capture")
    clip = Path(dict(l.split("\t") for l in (ROOT / ".oracle/clips.txt").read_text().splitlines())["x6"])
    if not clip.exists(): pytest.skip("clip not on this machine")
    render.video(render.Clip.open(clip), (1024, 512), tmp_path / "o.yuv", 0, n, ["-f", "rawvideo"], True, 2, sound="none", ten=True, passes=adjust.passes(sliders) if sliders else ())
    ours = np.fromfile(tmp_path / "o.yuv", "<u2").reshape(n, -1)
    assert (ours != np.fromfile(sdk, "<u2", ours.size).reshape(n, -1)).sum() == 0

@pytest.mark.parametrize("which", ["first", "second"])
def test_one_of_two_stops(which):
    """The stitch and the encoder are two programs: when either fails, the other ends, too, and the export fails"""
    from instant import detour
    endless, bad = ["ffmpeg", "-v", "quiet", "-nostdin", "-f", "lavfi", "-i", "testsrc=s=640x640", "-filter_complex", "format=gray[out]"], ["ffmpeg", "-v", "quiet", "-nostdin", "-i", "/nothing"]
    read = ["ffmpeg", "-v", "quiet", "-nostdin", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "640x640", "-i", "pipe:0", "-f", "null", "-"]
    assert detour.Apart(*((bad, read) if which == "first" else (endless, bad))).wait(20) != 0
