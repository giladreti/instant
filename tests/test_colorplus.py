"""Colour plus around its network, against what the SDK drew (.oracle/filters_cp_*, made with
CAP=1 tools/oracle/sdk.sh ... -enable_colorplus, and in 10 bits CAP=1 tools/oracle/video.sh ... -enable_colorplus -enable_10bit)"""
import cv2, pytest
from clstep import *
from instant import colorplus
CAPS = [p.parent for n in ("filters_cp_*",) for p in sorted((ROOT / ".oracle").glob(n + "/gl/draws.jsonl"))]

def picture(kernel, size, *images):
    kind = next(a.dtype for a in images if a.dtype != np.float32); fmt = cl.ImageFormat(cl.channel_order.RGBA, cl.channel_type.UNORM_INT16 if kind == np.uint16 else cl.channel_type.UNORM_INT8)
    ims = [fimg(a) if a.dtype == np.float32 else cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, fmt, shape=a.shape[1::-1], hostbuf=np.ascontiguousarray(a)) for a in images]
    out = cl.Image(ctx, mf.WRITE_ONLY, fmt, shape=size); kernel(q, size, None, out, np.uint32(0), *ims)
    a = np.empty((size[1], size[0], 4), kind); cl.enqueue_copy(q, a, out, origin=(0, 0), region=size); return a

def contrast(P, half, tiny, a):
    k = lambda name, size, *x: picture(getattr(P, name), size, *x)
    h = k("halve", half, a); t = k("shrink", tiny, h)
    return k("contrast", a.shape[1::-1], a, h, k("gain_mean", tiny, k("gain", tiny, t)), k("base_mean", tiny, k("base", tiny, t)))

def load(c, i, name=None):
    """A picture of the SDK, top row first. 10 bits as in our passes, in the high bits of 16"""
    u = c.r[i]["uniforms"][name] if name else c.r[i]["out"]; w, h = u["dim"][:2]; f = c.d / (f"blob_{u['blob']}.bin" if name else f"out_{i:04d}.bin")
    a = np.fromfile(f, np.float32 if u["bpp"] == 16 else np.uint8).reshape(-1, h, w, 4)
    if u["bpp"] == 16: a = np.rint(a * [1023, 1023, 1023, 3]).astype(np.uint16); a[..., :3] *= 1 if h == 33 else 64; a[..., 3] = 65535
    return a[0, ::-1] if h != 33 else a[..., 2::-1]

@pytest.mark.parametrize("d", CAPS, ids=lambda d: d.parent.name)
def test_draws(d):
    c = Cap(d); seen = 0
    for i, r in enumerate(c.r):
        if r["uniforms"].get("lutTexture", {}).get("dim") != [33, 33, 33]: continue
        a = load(c, i, "inputTexture"); ten = a.dtype == np.uint16; size = a.shape[1::-1]; text, half, tiny = colorplus.source(size, ten); P = build(text)
        t = colorplus.Tables(lambda x: load(c, i, "lutTexture"), 30)
        if c.r[i - 1]["out"]["dim"] == [256, 256]: assert (picture(P.small, (256, 256), a)[..., :3] != c.out(i - 1)[..., :3]).sum() == 0
        b = picture(P.look, size, a, t(np.empty((256, 256, 4), np.uint8)))[..., :3]; want = load(c, i)[..., :3]
        assert (b != want).sum() == 0
        last = next((j for j in range(i + 1, len(c.r)) if c.r[j]["uniforms"].get("tex", {}).get("dim") == [2 * half[0], size[1], 1]), None)      # the export's own draws can come between
        if last is None: continue
        assert (contrast(P, half, tiny, load(c, i))[..., :3] != load(c, last)[..., :3]).sum() == 0; seen += 1
    assert seen
