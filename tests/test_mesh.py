"""The mesh coordinates of every pixel against the GPU's own rasteriser, drawing the SDK's mesh."""
import numpy as np, pyopencl as cl, pytest
import clstep as c, gl
from instant.render import kernels, params
VS = "#version 300 es\nprecision highp float; in vec2 p; out vec2 t; void main(){t=p; gl_Position=vec4(p*2.-1.,0.,1.);}"
FS = "#version 300 es\nprecision highp float; in vec2 t; out vec4 c; void main(){c=vec4(t,0.,1.);}"
KERNEL = "kernel void coords(write_only image2d_t o, read_only image2d_t params){int2 p=(int2)(get_global_id(0),get_global_id(1)); write_imagef(o,p,(float4)(mesh_uv(p,params),0.0f,1.0f));}"
SIZES = [(2 * h, h) for h in (256, 512, 640, 720, 960, 1000, 1024, 1280, 1440, 1536, 1920, 2048, 2560, 2880, 2944, 3000, 3072, 3712, 3840)]

@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("cells", ((200, 100), (100, 50)))
def test_mesh(size, cells):
    p = c.build(kernels() + KERNEL); out = cl.Image(c.ctx, c.mf.WRITE_ONLY, cl.ImageFormat(cl.channel_order.RGBA, cl.channel_type.FLOAT), shape=size)
    p.coords(c.q, size, None, out, c.fimg(params(size, cells, np.eye(4), np.zeros(17), (1, 1), (200, 100), (1, 1))))
    a = np.empty((*size[::-1], 4), "f4"); cl.enqueue_copy(c.q, a, out, origin=(0, 0), region=size)
    v, i = gl.grid(*cells); b = gl.draw(gl.program(VS, FS), size, {"p": v}, i)
    assert (a[..., :2] != b[..., :2]).any(-1).sum() == 0
