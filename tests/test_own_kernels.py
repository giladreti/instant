"""The kernels of our own (own.cl): the divisions in floats that stand in for those of whole numbers, for every number that can come. That whole pictures are the same as from the kernels of ffmpeg's way is in test_chip.py"""
from pathlib import Path
import numpy as np, pytest
from instant import blockdenoise, chip
from test_chip import one_chip
pytestmark = pytest.mark.skipif(not one_chip(), reason="needs a graphics chip with OpenCL")

def piece(text, begin, end): i = text.index(begin); return text[i:text.index(end, i) + len(end)]

@pytest.mark.parametrize("deep", [0, 1])
def test_quotients(deep):
    import pyopencl as cl
    own, old = (Path(blockdenoise.__file__).with_name("kernels").joinpath(n).read_text() for n in ("own.cl", "average.cl"))
    text = f"#define DEEP {deep}\n" + piece(own, "int4 alike4", "\n}") + piece(own, "int4 mean4", "}") + "\n" + piece(old, "int alike(", "\n}") + """
kernel void weights(global int *wrong) {                                /* every difference, every setting */
  int weight = get_global_id(1), d = (int)get_global_id(0) - 1100;
  int4 q = alike4((int4)(d, -d, d + 1, d - 1), weight);
  if (any(q != (int4)(alike(d, weight), alike(-d, weight), alike(d + 1, weight), alike(d - 1, weight)))) atomic_inc(wrong);
}
kernel void means(global int *wrong) {                                  /* every total; a quotient changes only at its first sum, and floats keep the order */
  int total = get_global_id(0) + 1, k = get_global_id(1), first = k * total - total / 2;
  int4 sum = max((int4)(first - 1, first, first + 1, first + total - 1), 0);
  if (any(mean4(sum, total) != (sum + total / 2) / total)) atomic_inc(wrong);
}"""
    device = chip._device(cl); device = device[0] if isinstance(device, (tuple, list)) else device; context = cl.Context([device]); line = cl.CommandQueue(context); p = cl.Program(context, text).build()
    for kernel, size in ((p.weights, (2201, 4096)), (p.means, (7 * 256, 1025 if deep else 257))):
        wrong = np.zeros(1, np.int32); b = cl.Buffer(context, cl.mem_flags.READ_WRITE | cl.mem_flags.COPY_HOST_PTR, hostbuf=wrong)
        kernel(line, size, None, b); cl.enqueue_copy(line, wrong, b); assert wrong[0] == 0

def test_what_a_picture_stores():
    """rt_unorm8 is what write_imagef makes of a number, too, so a kernel can go on without the picture: all numbers next to a step and many others"""
    import pyopencl as cl
    mesa = Path(blockdenoise.__file__).with_name("kernels").joinpath("mesa.cl").read_text()
    text = mesa + "kernel void both(write_only image2d_t im, global const float *v, global uchar *own) { int2 p = (int2)(get_global_id(0), get_global_id(1)); float x = v[p.y * 1024 + p.x]; write_imagef(im, p, (float4)(x)); own[p.y * 1024 + p.x] = rt_unorm8((float3)(x)).x; }"
    steps = ((np.arange(255) + .5) / 255).astype(np.float32).view(np.int32)[:, None] + np.arange(-20000, 20000, 7); v = np.concatenate([steps.view(np.float32).ravel(), np.random.default_rng(0).uniform(-.1, 1.1, 2 ** 20).astype(np.float32)])
    v = np.resize(v, (len(v) // 1024 + 1, 1024)); device = chip._device(cl); context = cl.Context([device]); line = cl.CommandQueue(context); f = cl.mem_flags
    im = cl.create_image(context, f.READ_WRITE, cl.ImageFormat(cl.channel_order.RGBA, cl.channel_type.UNORM_INT8), shape=v.shape[::-1]); own, seen = np.empty(v.shape, np.uint8), np.empty((*v.shape, 4), np.uint8); out = cl.Buffer(context, f.READ_WRITE, own.nbytes)
    cl.Program(context, text).build().both(line, v.shape[::-1], None, im, cl.Buffer(context, f.READ_ONLY | f.COPY_HOST_PTR, hostbuf=v), out)
    cl.enqueue_copy(line, own, out); cl.enqueue_copy(line, seen, im, origin=(0, 0), region=v.shape[::-1]); assert (own == seen[..., 0]).all() and len(np.unique(own)) == 256
