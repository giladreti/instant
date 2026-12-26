"""Passes for render.frames run through pyopencl on numpy pictures (rgb, 8 bit), without ffmpeg."""
import collections, re, numpy as np, pyopencl as cl

ctx = cl.create_some_context(interactive=False); q = cl.CommandQueue(ctx); mf = cl.mem_flags

def fmt(kind): return cl.ImageFormat(cl.channel_order.RGBA, cl.channel_type.UNORM_INT8 if kind == np.uint8 else cl.channel_type.UNORM_INT16)

class Passes:
    """Call it with one picture after another; `data` keeps what the kernels gave between"""
    def __init__(self, make, size):
        source, self.steps = make(size, False); self.kernels = {k.function_name: k for k in cl.Program(ctx, source).build().all_kernels()}; self.past = collections.defaultdict(list)

    def __call__(self, rgb):
        self.data = {"in": np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])}
        for kernel, inputs, output, (w, h) in self.steps:
            a = self.data[inputs[0]]
            if "," in kernel:                                 # ffmpeg's filters: to 16 bits, and the mean over time
                a = a.astype(np.uint16) * 257 if a.dtype == np.uint8 else a
                if m := re.search(r"tmix=frames=(\d+)", kernel):
                    past = self.past[output]; past += [a] * (1 if past else int(m[1])); del past[0:len(past) - int(m[1])]; a = np.rint(np.mean(past, 0)).astype(np.uint16)
                self.data[output] = a; continue
            ims = [cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, fmt(self.data[i].dtype), shape=self.data[i].shape[1::-1], hostbuf=np.ascontiguousarray(self.data[i])) for i in inputs]
            out = cl.Image(ctx, mf.WRITE_ONLY, fmt(a.dtype), shape=(w, h)); self.kernels[kernel](q, (w, h), None, out, np.uint32(0), *ims)
            b = np.empty((h, w, 4), a.dtype); cl.enqueue_copy(q, b, out, origin=(0, 0), region=(w, h)); self.data[output] = b
        return self.data["out"][..., :3]
