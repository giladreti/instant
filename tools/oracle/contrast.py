"""The SDK's local contrast, the last part of colour plus, on a picture of ours: contrast.py SDK W H IN OUT, rgba bytes, W with the
margins. Needs LD_LIBRARY_PATH as in sdk.sh."""
import ctypes as C
import os
import struct
import sys

import numpy as np

sdk, w, h, src, dst = sys.argv[1], *map(int, sys.argv[2:4]), *sys.argv[4:6]
L, P, I, F, new = C.CDLL(f"{sdk}/lib/libMediaSDK.so"), C.c_void_p, C.c_int, C.c_float, C.create_string_buffer
CLASS = "_ZN3bcv3isp9DetailHpc"


def call(name, *types):
    f = L[name]
    f.argtypes, f.restype = types, None
    return f


filter_, error, mat = new(512), new(512), new(256)
data = new(open(src, "rb").read(), w * h * 4)
call(CLASS + "4OpenEiiiNS_12eComputeTypeENS1_3VerENS_8eBitTypeE", P, P, *[I] * 6)(error, filter_, w, h, h // 12, 1, 0, 1)       # on the CPU, 8 bits
call(CLASS + "14SetPixelFormatENS_12ePixelFormatE", P, I)(filter_, 4)                                                       # rgba
call("_ZN2cv3MatC1EiiiPvm", P, I, I, I, P, C.c_size_t)(mat, h, w, 24, data, 0)
array = new(struct.pack("<iiQii", 0x3010000, 0, C.addressof(mat), 0, 0), 64)
call(CLASS + "27LocalContrastDarkLightEqualERKN2cv17_InputOutputArrayEff", P, P, P, F, F)(error, filter_, array, .7, 1.)
code, at, step = struct.unpack("<i", error.raw[:4])[0], *struct.unpack("<QQ", mat.raw[16:24] + mat.raw[80:88])
np.stack([np.frombuffer(C.string_at(at + y * step, w * 4), np.uint8) for y in range(h)]).tofile(dst)
sys.stdout.flush()
os._exit(code != 0)
