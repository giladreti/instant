"""Run a kernel on arrays with pyopencl (step tests against captures)."""
import json
from pathlib import Path
import numpy as np, pyopencl as cl
ROOT = Path(__file__).resolve().parent.parent
K = ROOT / "src/insv/kernels"
ctx = cl.Context(cl.get_platforms()[0].get_devices()); q = cl.CommandQueue(ctx)
mf = cl.mem_flags

class Cap:
    """A glcap capture directory."""
    def __init__(s, d): s.d = Path(d); s.r = [json.loads(l) for l in open(s.d / "draws.jsonl")]
    def tex(s, i, name):
        u = s.r[i]["uniforms"][name]; w, h, _ = u["dim"]
        t = {1: np.uint8, 2: np.uint16, 4: np.uint8, 16: np.float32}[u["bpp"]]
        c = 1
        if u["ifmt"] in (0x822e, 0x822d): t = np.float32
        elif u["ifmt"] == 0x822b: t, c = np.uint8, 2
        elif u["bpp"] in (4, 16): c = 4
        a = np.fromfile(s.d / f"blob_{u['blob']}.bin", t)
        return a.reshape((h, w) if c == 1 else (h, w, c))
    def out(s, i):
        o = s.r[i]["out"]; w, h = o["dim"]
        a = np.fromfile(s.d / f"out_{i:04d}.bin", np.uint8 if o["bpp"] == 4 else np.float32)
        return a.reshape(h, w, 4)
    def uni(s, i, name): return np.array(s.r[i]["uniforms"][name], np.float32)

def img(a):
    t = {np.dtype(np.uint8): cl.channel_type.UNORM_INT8, np.dtype(np.uint16): cl.channel_type.UNORM_INT16}[a.dtype]
    return cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, cl.ImageFormat(cl.channel_order.R, t), shape=a.shape[::-1], hostbuf=np.ascontiguousarray(a))
def buf(a): return cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=np.ascontiguousarray(a))
def build(src, opts=()): return cl.Program(ctx, src).build(options=list(opts))

STITCH = """
kernel void run(global uchar4 *dst, int2 out, int2 mesh, int2 msz, float2 src, float2 bs, constant float *rot, constant float *cm,
  global const float4 *uvm, global const float *am, read_only image2d_t a, read_only image2d_t b, read_only image2d_t c,
  read_only image2d_t d, read_only image2d_t e, read_only image2d_t f) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float3 v = stitch_pixel(p, out, mesh, msz, src, bs, rot, cm, uvm, am, a, b, c, d, e, f);
  dst[p.y * out.x + p.x] = (uchar4)(convert_uchar3(rt_unorm8(v)), 255);
}"""
def stitch(cap, i, opts=()):
    prg = build((K / "mesa.cl").read_text() + (K / "stitch.cl").read_text() + STITCH, opts)
    r = cap.r[i]; w, h = r["out"]["dim"]; tf = cap.uni(i, "TexFormatParam"); fs = cap.uni(i, "FSParam")
    cm = np.concatenate([tf[16:32], tf[32:33]]); mw, mh = fs[16:18].astype(int)
    out = cl.Buffer(ctx, mf.WRITE_ONLY, w * h * 4)
    n = r["count"] // 6; st = int(round((n / 2) ** .5))
    prg.run(q, (w, h), None, out, np.array([w, h], np.int32), np.array([2 * st, st], np.int32), np.array([mw, mh], np.int32), tf[36:38], tf[34:36],
            buf(fs[:16]), buf(cm), buf(cap.tex(i, "leftUVLookupMap")), buf(cap.tex(i, "leftAlphaLookupMap")),
            *[img(cap.tex(i, s)) for s in ("samplerImage", "samplerImage_sub0", "samplerImage_sub1", "samplerImageRight", "samplerImageRight_sub0", "samplerImageRight_sub1")])
    a = np.empty((h, w, 4), np.uint8); cl.enqueue_copy(q, a, out); return a
def report(name, a, b):
    d = np.abs(a.astype(int) - b.astype(int))[..., :3]
    print(f"{name}: max {d.max()}  differing {100 * (d.max(-1) > 0).mean():.4f}%  >1 {(d.max(-1) > 1).sum()} px")
    return d.max(-1)
