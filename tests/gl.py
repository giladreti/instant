"""Runs GLSL ES shaders on this computer's GPU without a window, as the SDK does, and reads the picture back as float32."""
import ctypes as C
import numpy as np
egl, gles = C.CDLL("libEGL.so.1"), C.CDLL("libGLESv2.so.2")
for n in ("eglGetPlatformDisplay", "eglCreateContext", "eglGetProcAddress"): getattr(egl, n).restype = C.c_void_p
P = C.c_void_p
_ready = []

def _start():
    if _ready: return
    d = P(egl.eglGetPlatformDisplay(0x31DD, None, None)); assert egl.eglInitialize(d, None, None)     # surfaceless
    egl.eglBindAPI(0x30A0); c = P(egl.eglCreateContext(d, None, None, (C.c_int * 5)(0x3098, 3, 0x30FB, 2, 0x3038)))
    assert c.value and egl.eglMakeCurrent(d, None, None, c); _ready.append(c)

def program(vertex, fragment):
    _start(); p = gles.glCreateProgram()
    for kind, src in ((0x8B31, vertex), (0x8B30, fragment)):
        s = gles.glCreateShader(kind); b = src.encode(); gles.glShaderSource(s, 1, C.byref(C.c_char_p(b)), None); gles.glCompileShader(s)
        log = C.create_string_buffer(4000); ok = C.c_int(); gles.glGetShaderiv(s, 0x8B81, C.byref(ok)); gles.glGetShaderInfoLog(s, 4000, None, log)
        assert ok.value, log.value.decode(); gles.glAttachShader(p, s)
    gles.glLinkProgram(p); gles.glGetProgramiv(p, 0x8B82, C.byref(ok)); gles.glGetProgramInfoLog(p, 4000, None, log); assert ok.value, log.value.decode()
    return p

def texture(a, linear=True, wrap=0x812F):
    """uint8 RGBA or float32 with 1, 2 or 4 channels"""
    _start(); a = np.ascontiguousarray(a); t = C.c_uint(); gles.glGenTextures(1, C.byref(t)); gles.glBindTexture(0x0DE1, t); gles.glPixelStorei(0x0CF5, 1)
    n = 1 if a.ndim == 2 else a.shape[2]; inner, form = {1: (0x822E, 0x1903), 2: (0x8230, 0x8227), 4: (0x8814, 0x1908)}[n]
    kind = 0x1406
    if a.dtype == np.uint8: inner, kind = {1: 0x8229, 2: 0x822B, 4: 0x8058}[n], 0x1401
    gles.glTexImage2D(0x0DE1, 0, inner, a.shape[1], a.shape[0], 0, form, kind, a.ctypes.data_as(P))
    for k, v in ((0x2800, 0x2601 if linear else 0x2600), (0x2801, 0x2601 if linear else 0x2600), (0x2802, wrap), (0x2803, wrap)): gles.glTexParameteri(0x0DE1, k, v)
    return t

def draw(p, size, attributes, index, uniforms={}, textures={}, eight_bit=False, inside=False):
    """inside: only triangles that go round clockwise. attributes: name -> (vertices, components) float32. uniforms: name -> int, float or float32 array (vectors, or 4x4 column by column)"""
    w, h = size; gles.glUseProgram(p); t, f = C.c_uint(), C.c_uint(); gles.glGenTextures(1, C.byref(t)); gles.glBindTexture(0x0DE1, t)
    gles.glTexStorage2D(0x0DE1, 1, 0x8058 if eight_bit else 0x8814, w, h); gles.glGenFramebuffers(1, C.byref(f)); gles.glBindFramebuffer(0x8D40, f)
    gles.glFramebufferTexture2D(0x8D40, 0x8CE0, 0x0DE1, t, 0); assert gles.glCheckFramebufferStatus(0x8D40) == 0x8CD5
    gles.glViewport(0, 0, w, h); gles.glClearColor.argtypes = [C.c_float] * 4; gles.glClearColor(0, 0, 0, 0); gles.glClear(0x4000)
    at = lambda n: gles.glGetUniformLocation(p, n.encode())
    for i, (n, x) in enumerate(textures.items()): gles.glActiveTexture(0x84C0 + i); gles.glBindTexture(0x0DE1, x); gles.glUniform1i(at(n), i)
    for n, v in uniforms.items():
        if isinstance(v, (int, np.integer)): gles.glUniform1i(at(n), int(v)); continue
        v = np.ascontiguousarray(v, np.float32); k = v.ctypes.data_as(P)
        if v.shape == (4, 4): gles.glUniformMatrix4fv(at(n), 1, 0, k)
        else: v2 = v.reshape(-1, v.shape[-1] if v.ndim else 1); getattr(gles, f"glUniform{v2.shape[1]}fv")(at(n), len(v2), k)
    keep = []
    for n, a in attributes.items():
        a = np.ascontiguousarray(a, np.float32); keep.append(a); i = gles.glGetAttribLocation(p, n.encode())
        if i < 0: continue
        gles.glEnableVertexAttribArray(i); gles.glVertexAttribPointer(i, a.shape[1], 0x1406, 0, 0, a.ctypes.data_as(P))
    if inside: gles.glEnable(0x0B44); gles.glFrontFace(0x0900); gles.glCullFace(0x0405)
    index = np.ascontiguousarray(index, np.uint32); gles.glDrawElements(4, index.size, 0x1405, index.ctypes.data_as(P)); gles.glDisable(0x0B44)
    out = np.empty((h, w, 4), np.uint8 if eight_bit else np.float32); gles.glReadPixels(0, 0, w, h, 0x1908, 0x1401 if eight_bit else 0x1406, out.ctypes.data_as(P))
    e = gles.glGetError(); assert e == 0, hex(e)
    gles.glDeleteFramebuffers(1, C.byref(f)); gles.glDeleteTextures(1, C.byref(t)); return out

def grid(nx, ny):
    """(vertices with u, v from 0 to 1, indices) of the SDK's mesh: two triangles per quad"""
    F = np.float32; v, u = np.meshgrid(np.arange(ny + 1, dtype=F) * (F(1) / F(ny)), np.arange(nx + 1, dtype=F) * (F(1) / F(nx)), indexing="ij")
    a = (np.arange(ny)[:, None] * (nx + 1) + np.arange(nx)).ravel(); n = nx + 1
    return np.stack([u, v], -1).reshape(-1, 2), np.stack([a, a + 1, a + n + 1, a, a + n + 1, a + n], 1)
