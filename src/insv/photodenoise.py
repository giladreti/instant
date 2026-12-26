"""Denoise for photos (-enable_denoise with an .insp, ins::DenoiseProcessor::ProcessImageNoise): from ISO 400 on a neural network, and for
every photo a local contrast of the brightness after it. See docs/sdk/photos.md."""
import struct

import cv2
import numpy as np

from . import sdknet

F = np.float32
NETWORK_FROM = 400                                     # ISO; below it the SDK does not run the network
SHRINK, BOX = 15, 9                                    # the smooth picture: a guided filter worked out at a 15th of the size
EPS = F(.05 * 255 * 255)
_v = np.arange(256)
DARKER = np.where(_v < 48, 0, _v - 47)                 # by brightness: how far a pixel darker than its surroundings is moved,
LIGHTER = np.where(_v < 223, np.minimum(112 - abs(_v - 111), 64), 0)               # and a lighter one
EDGE = np.clip(_v - 4, 0, 4)                           # by the difference: little ones are left alone
STRENGTH = int(128 * F(.1)) * 16


def iso(jpeg):
    """Exif.Photo.ISOSpeedRatings, or 0"""
    try:
        i = jpeg.index(b"Exif\0\0", 0, 1 << 16) + 6
        order = "<" if jpeg[i:i + 2] == b"II" else ">"
        read = lambda form, at: struct.unpack_from(order + form, jpeg, i + at)[0]

        def find(at, tag):
            return next(at + 10 + 12 * k for k in range(read("H", at)) if read("H", at + 2 + 12 * k) == tag)
        return read("H", find(read("I", find(read("I", 4), 0x8769)), 0x8827))
    except (ValueError, StopIteration, struct.error):
        return 0


def contrast(rgb):
    """bcv::isp::LabProcessHpc with a local contrast of 0.1: on the brightness, through whole numbers"""
    h, w = rgb.shape[:2]
    r, g, b = np.moveaxis(rgb.astype(np.int32), -1, 0)
    y = (4899 * r + 9617 * g + 1868 * b + 8192) >> 14
    u = ((9246 * (b - y)[::2, ::2] + 8192) >> 14).clip(-128, 127)
    v = ((11686 * (r - y)[::2, ::2] + 8192) >> 14).clip(-128, 127)
    size = w // 2, h // 2
    enlarged = lambda m: cv2.resize(m, size, interpolation=cv2.INTER_LINEAR).astype(F)
    half = cv2.resize(y.astype(np.uint8), size, interpolation=cv2.INTER_LINEAR)
    small = cv2.resize(half, (size[0] // SHRINK, size[1] // SHRINK), interpolation=cv2.INTER_NEAREST).astype(F)
    box = lambda m: cv2.blur(m, (BOX, BOX))
    mean = box(small)
    var = box(small * small) - mean * mean
    gain = var / (var + EPS)
    base = np.clip(np.rint(box(mean - gain * mean)), 0, 255).astype(np.uint8)
    smooth = np.clip(np.rint(half * enlarged(box(gain)) + enlarged(base)), 0, 255).astype(np.int32)
    double = lambda m: m.repeat(2, 0).repeat(2, 1)
    d = y - double(smooth)
    y = np.clip(y + ((np.where(d > 0, LIGHTER[y], DARKER[y]) * EDGE[abs(d)] * d * STRENGTH) >> 19), 0, 255)
    u, v = double(u), double(v)
    out = np.dstack([y + (22970 * v + 8192 >> 14), y + (-5638 * u - 11700 * v + 8192 >> 14), y + (29032 * u + 8192 >> 14)])
    return np.clip(out, 0, 255).astype(np.uint8)


def denoise(rgb, camera, jpeg, sdk=None):
    """The finished picture, uint8 (h, w, 3). jpeg: the photo's bytes. sdk: the folder of the MediaSDK (sdknet.folder), for the network"""
    if camera != "X4":                                 # the SDK leaves photos of X4 Air, X5 and X6 as they are
        return rgb
    if (n := iso(jpeg)) < NETWORK_FROM:
        return contrast(rgb)
    network = sdknet.Photo(sdknet.folder(sdk), rgb.shape[1::-1], n)
    try:
        return network(rgb)
    finally:
        network.close()
