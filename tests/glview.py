"""Draws a flat view the way the SDK's viewer would: its own shaders (read from the user's library), its sphere of 100 x 50 quads and
the uniforms its own code builds, with the inputs of one of our frames."""
import functools
import subprocess
import numpy as np
import gl, sdkview
from instant import render, view
F = np.float32

@functools.cache
def shaders():
    """(vertex, fragment) of DynamicStitchDoubleFisheye2TextureRenderProgram_YUV, as GLSL ES"""
    data = (sdkview.SDK / "sdk/lib/libMediaSDK.so").read_bytes(); found = []
    i = data.find(b"#version 330")
    while i >= 0:
        e = data.index(b"\0", i); found.append(data[i:e].decode("latin1")); i = data.find(b"#version 330", e)
    vertex = next(t for t in found if "HybridProject" in t and "gl_Position" in t and "leftFusionMap" in t)
    fragment = next(t for t in found if "TexFormatParam[10]" in t and "samplerImageRight_sub1" in t and "uvRight" in t and "leftFisheyeAlpha" in t)
    return [t.replace("#version 330", "#version 320 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2D;") for t in (vertex, fragment)]

def sphere(nx=100, ny=50):
    """arvrender::BuildSphere: (positions, texture coordinates, indices)"""
    u, v = np.meshgrid(np.arange(nx + 1), np.arange(ny + 1)); a = (u.astype(F) * F(F(2 * np.pi) / F(nx))).astype(float); t = (v.astype(F) * F(F(np.pi) / F(ny))).astype(float)
    p = np.stack([-np.sin(a) * np.sin(t), np.cos(t), np.cos(a) * np.sin(t)], -1).reshape(-1, 3).astype(F)
    return p, np.stack([u / nx, v / ny], -1).reshape(-1, 2).astype(F), gl.grid(nx, ny)[1]

@functools.cache
def _planes(path, n): return planes(render.Clip.open(path), n)

def planes(clip, n):
    """Y, U, V of the left lens, then the right"""
    w, h = clip.size; out = []
    for track in (1, 0):
        raw = subprocess.run(["ffmpeg", "-v", "error", *render._seek(clip, n), "-i", str(clip.path), "-map", f"0:v:{track}", "-frames:v", "1", "-pix_fmt", clip.pix_fmt, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, np.uint8); out += [a[:w * h].reshape(h, w), a[w * h:w * h * 5 // 4].reshape(h // 2, w // 2), a[w * h * 5 // 4:].reshape(h // 2, w // 2)]
    return out

def draw(clip, n, size, look, fine=1, stitch=None):
    """uint8 (h, w, 4); alpha is 0 beside the sphere. fine: this many times more quads each way than the SDK has"""
    t = stitch or render.Template(clip, size, look=look); params, maps = t.frame(n); k = params[8]
    m = k[:16].reshape(4, 4).T.astype(float); turn = np.diag([-1., 1, -1, 1]); world = np.linalg.inv(m) @ turn        # columns act on positions
    b = sdkview.build(look, size); p, uv, index = sphere(100 * fine, 50 * fine)
    vs = np.zeros((21, 4), F); vs[:4] = (b["first"].T.astype(float) @ world).T; vs[8] = 200, 100, 0, 0; vs[9:13] = b["params"]; vs[13:17] = b["second"]; vs[17:21] = np.eye(4)
    tex = np.zeros((10, 4), F); tex[:4] = np.eye(4); tex[4:8] = k[16:32].reshape(4, 4); tex[8] = k[32], 0, k[33], k[34]; tex[9, :2] = k[37:39]
    h = 100; lens = np.stack([maps[i * h:(i + 1) * h] for i in range(4)], -1); one = np.ones((2, 2, 4), F)
    images = {name: gl.texture(a) for name, a in zip([s + e for s in ("samplerImage", "samplerImageRight") for e in ("", "_sub0", "_sub1")], _planes(clip.path, n))}
    images |= {"leftUVLookupMap": gl.texture(lens, wrap=0x2901), "leftAlphaLookupMap": gl.texture(maps[4 * h:], wrap=0x2901), **{s: gl.texture(one) for s in ("fisheyeAlphaMap", "leftFusionMap", "rightFusionMap", "colorAdjustMap")}}
    # only the triangles that show their inner side: the SDK culls the others
    out = gl.draw(gl.program(*shaders()), size, {"position": p, "texcoord0": uv}, index, {"VSParam": vs, "TexFormatParam": tex, "FSParam": np.array([[200, 100, 2, 2], [0, 0, 0, 0]], F)}, images, eight_bit=True, inside=True)
    return out[::-1]
