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
