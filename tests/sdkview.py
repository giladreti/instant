"""Calls the viewer's code in the SDK's library, which this process loads; there is no window and no clip involved."""
import ctypes as C
import math
import os
from pathlib import Path

import numpy as np

SDK = Path(__file__).parents[1] / ".sdk"
_lib = []


def lib():
    if not _lib:
        _lib.append(C.CDLL(str(SDK / "sdk/lib/libMediaSDK.so")))
    return _lib[0]


def call(name, *args, result=None):
    f = getattr(lib(), name)
    f.restype = result
    return f(*args)


class Text(C.Structure):
    _fields_ = [("data", C.c_char_p), ("size", C.c_size_t), ("own", C.c_char * 16)]


def build(view, size):
    """HybridProjectionParam for the view: dict of float32 arrays, as the vertex shader gets them"""
    ctl, cam, look, out = (C.create_string_buffer(n) for n in (4096, 1024, 256, 256))
    call("_ZN9arvrender14SphereViewMode11PerspectiveEb", look, False)
    call("_ZN9arvrender16CameraControllerC1ERKNS_14SphereViewModeE", ctl, look)
    c = "_ZN9arvrender20BaseCameraController"
    for n, v in (("6SetYaw", math.radians(-view.yaw)), ("8SetPitch", math.radians(view.pitch)), ("7SetRoll", math.radians(view.roll)), ("6SetFov", math.radians(view.fov)),
                 ("11SetDistance", view.distance), ("9SetAspect", size[0] / size[1])):
        call(f"{c}{n}Ef", ctl, C.c_float(v))
    call(f"{c}23SetCameraProjectionTypeEN5Oryol17CameraProjectTypeE", ctl, 4 if view.panini else 1)
    name, zero = Text(b"view", 4), (C.c_float * 3)()
    call("_ZN5Oryol17PerspectiveCameraC1EffRKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEERKN3glm5tvec3IfLNS9_9precisionE0EEE",
         cam, C.c_float(1), C.c_float(1), C.byref(name), zero)
    call("_ZNK9arvrender20BaseCameraController13ApplyToCameraEPN5Oryol17PerspectiveCameraE", ctl, cam)
    call("_ZN9arvrender21HybridProjectionParam5BuildEPN5Oryol17PerspectiveCameraEii", out, cam, *size)
    a = np.frombuffer(out.raw, np.float32)
    return {"first": a[2:18].reshape(4, 4), "second": a[18:34].reshape(4, 4), "params": a[34:50].reshape(4, 4)}


def preset(name):
    """(yaw, pitch, fov, distance) of one of SphereViewMode's modes, radians"""
    look = C.create_string_buffer(256)
    call(f"_ZN9arvrender14SphereViewMode{name}Eb", look, False)
    fov, yaw, pitch, _, distance = np.frombuffer(look.raw, np.float32)[:5]
    return yaw, pitch, fov, distance


def eased(t):
    f = lib()._ZN5Oryol32AccelerateDecelerateInterpolator16GetInterpolationEf
    f.restype, f.argtypes = C.c_float, [C.c_void_p, C.c_float]
    return f(None, t)


def fits(view, size):
    return bool(call("_ZN9arvrender25IsValidCameraYFovInPaniniEddd", *map(C.c_double, (math.radians(view.fov), view.distance, size[0] / size[1])), result=C.c_bool))
