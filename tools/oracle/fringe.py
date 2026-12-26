"""The SDK's whole defringe filter on a picture of ours: the detector, the network and what is around it, as ground truth.
fringe.py SDK W H CAMERA FORMAT N IN OUT [air]: N pictures from IN; OUT gets, per picture, 1 byte (on or off) and the picture.
CAMERA 0 (what the SDK takes for all), 1 or 3; air: the model for X4 Air; FORMAT 4 for rgba, 6 for I420. Needs LD_LIBRARY_PATH as in sdk.sh."""
import ctypes as C
import os
import struct
import sys

import numpy as np

sdk, w, h, camera, form, n, src, dst = sys.argv[1], *map(int, sys.argv[2:7]), *sys.argv[7:9]
L, P, I, new = C.CDLL(f"{sdk}/lib/libMediaSDK.so"), C.c_void_p, C.c_int, C.create_string_buffer


def call(name, *types, result=None):
    f = L[name]
    f.argtypes, f.restype = types, result
    return f


config, keep = new(256), []
struct.pack_into("<5i", config, 0, w, h, form, 1, 1)
for at, text in (24, f"{sdk}/bin/models/defringe_{'air_hr_dynamic_6fbc2886' if 'air' in sys.argv else 'hr_dynamic_7b56e80f'}.ins"), (56, ""), (112, ""):
    keep.append(new(text.encode()))
    struct.pack_into("<QQ", config, at, C.addressof(keep[-1]), len(text))
struct.pack_into("<5i2B", config, 88, camera, 0, 1, 0, 0, 1, 0)
filter_ = new(4096)
call("_ZN3bac16DefringeInstanceC1Ev", P)(filter_)
if e := call("_ZN3bac16DefringeInstance4OpenERNS_14DefringeConfigE", P, P, result=I)(filter_, config):
    sys.exit(f"open: {e}")
shape = (h * 3 // 2, w, 1) if form == 6 else (h, w, 4)
kind, one = (shape[2] - 1) << 3, int(np.prod(shape))
mat, run = call("_ZN2cv3MatC1EiiiPvm", P, I, I, I, P, C.c_size_t), call("_ZN3bac16DefringeInstance11RunDefringeERKN2cv3MatERS2_Rbb", P, P, P, P, C.c_bool, result=I)
with open(src, "rb") as f, open(dst, "wb") as out:
    for _ in range(n):
        a, b, ma, mb, on = new(f.read(one), one), new(one), new(256), new(256), C.c_ubyte(0)
        mat(ma, *shape[:2], kind, a, 0)
        mat(mb, *shape[:2], kind, b, 0)
        e = run(filter_, ma, mb, C.byref(on), True)
        out.write(bytes([on.value]) + C.string_at(struct.unpack("<Q", mb.raw[16:24])[0], one))
        det = C.string_at(struct.unpack("<Q", filter_.raw[624:632])[0], 64)
        print("run", e, "on", on.value, "detector", struct.unpack("<8i", det[:32]), struct.unpack("<8f", det[32:64]), flush=True)
sys.stdout.flush()
os._exit(0)
