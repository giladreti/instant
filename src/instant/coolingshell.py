"""Is the camera in a cooling shell (-enable_coolingshell)? The shell narrows the view, so the seam has to stay further inside: `mask.SHELL`
and `optflow.SHELL`. The camera's own setting decides; when that is "automatic" a classifier looks at pictures the camera stored
in the clip (`InstaMetaData::CoolingShellStateDetection`). See docs/sdk/cooling-shell.md."""
import os
import struct
from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree

import cv2
import numpy as np

from . import jpeg, lens, mask, meta
from .alpha import F, _turn, acosf, atan2f, cosf, sinf

AUTO, ON = 1, 2
PICTURES, FACE = 22, 200                                  # record of the trailer; size of the cube face
# Lens with the shell on: its type, its field of view, xi, focal length in mm, distortion; lower edge of the band on the face in each round
SHELLED = {
    "X4": (106, 190., 1.94817, 3.74310154 / 1.002, (0.7377793719939669, -2.7700429891419356, 14.11492830084103, -28.163174893027904, 0.), (110, 112, 110)),
    "X5": (115, 195., 2., 5.327691706, (0.2701227043, 1.213889541, 1.572668844, -10.02050387, 0.), (105, 109, 111)),
}
LIMITS = {"X4": (0., F(.1), F(.4)), "X5": (0., 0., F(.4))}


def models(kind="coolingshell", what="looking for a cooling shell"):
    """The SDK's folder of classifiers"""
    root = Path(os.environ.get("INSTANT_SDK", ".sdk/sdk")).expanduser()
    for d in (root / "bin/models" / kind, root / "models" / kind, root / kind):
        if d.is_dir():
            return d
    raise ValueError(f"{what} needs the SDK's models; set INSTANT_SDK to its folder ({root} has none)")


def on(clip, detect=False):
    """detect: look at the pictures if the camera was left to find out by itself. Only the masks of X4 and X5 know the shell"""
    state = clip.meta.get("cooling_shell_selected_state")
    if clip.camera not in SHELLED or state not in (AUTO, ON):
        return False
    return state == ON or detect and _detect(clip)


def pictures(clip):
    """The camera's stored pictures of both lenses, NV12: (luma, chroma)"""
    if PICTURES not in meta.records(clip.path):
        return []
    b = memoryview(meta.record(clip.path, PICTURES))
    version, _, matrix, zero, n = struct.unpack_from("<5I", b)
    if version != 1 or matrix != 1 or zero or n > 3:
        raise NotImplementedError("pictures for the cooling shell in an unknown form")
    at, out = 36, []
    for _ in range(n):
        w, h = struct.unpack_from("<2I", b, at)
        a = np.frombuffer(b, np.uint8, w * h * 3 // 2, at + 28)
        out.append((a[:w * h].reshape(h, w), a[w * h:].reshape(h // 2, w // 2, 2)))
        at += 28 + w * h * 3 // 2
    return out


def _bgr(y, uv):
    """libyuv's H420ToABGR: BT.709 limited range, six bits of fraction, each chroma sample for 2x2 pixels"""
    y = (y.astype(np.uint32) * 0x0101 * 18997 >> 16).astype(np.int32) - 1160
    u, v = (np.repeat(np.repeat(uv[..., k], 2, 0), 2, 1).astype(np.int32) - 128 for k in (0, 1))
    return np.dstack([np.clip(c >> 6, 0, 255).astype(np.uint8) for c in (y + 128 * u, y - 14 * u - 34 * v, y + 115 * v)])


def _radius(theta, xi, k):
    s = np.sin(theta) / (np.cos(theta) + xi)
    return s + k[0] * s ** 3 + k[1] * s ** 5 + k[2] * s ** 7 + k[3] * s ** 9 + k[4] * s ** 11


def shelled(l, camera):
    """The lens as it is behind the shell (`OffsetConvert::convertOffset`): the focal length keeps the pixels per mm of the old one"""
    kind, _, xi, mm, k, _ = SHELLED[camera]
    c, half = mask.COEFF[l.type], lens._FOV.get(l.type, 190) / 2
    theta = np.cumsum(np.r_[0, np.full(int(10 * half) + 1, .1)])
    theta = theta[theta < half]
    real = sum(a * theta ** i for i, a in enumerate(c))
    seen = float(F(np.sqrt(F(l.f[0]) * F(l.f[1])))) * _radius(theta / 180 * np.pi, float(F(l.xi)), [float(F(v)) for v in l.d[:5]])
    f = round(float(F(mm * (seen @ real / (real @ real)))), 3)
    return replace(l, xi=xi, f=(f, f), d=(*(round(v, 8) for v in k), *l.d[5:]), type=kind)


def _poly(kind, a):
    """mask.radius in single precision"""
    c, a = [F(v) for v in mask.COEFF[kind]], np.asarray(a, F)
    b = a * a
    return (((c[1] * a + c[0]) + c[2] * b) + c[3] * (a * b)) + (a * (a * b)) * c[4]


def face(l, fov, n=FACE, first=False, extra=2.):
    """Where the pixels of the downward cube face are in the right lens, or in the first one (0 to 1 over both lens images) (`ins::Dewarp::getCubeMap`)"""
    yaw, pitch, roll = l.euler
    r = _turn(_turn(_turn(np.eye(3, dtype=F), "pitch", F(F(pitch) + F(90))), "yaw", yaw), "roll", roll)
    r = _turn(r, "yaw", 180) if first else r
    at = (2. * np.arange(n) - n) / n
    x, y = np.meshgrid(at, at, indexing="ij")
    x, y, z = x.astype(F), y.astype(F), F(-1)
    p = [(r[i, 0] * x + r[i, 1] * y) + r[i, 2] * z for i in range(3)]
    norm = np.sqrt((p[0] * p[0] + p[1] * p[1]) + p[2] * p[2])
    deg = ((acosf(p[2] / norm) * F(180)).astype(float) / np.pi).astype(F)
    around = atan2f(p[1] / norm, p[0] / norm)
    scale = mask.edge_radius(l, fov) / _poly(l.type, fov / 2)
    d = _poly(l.type, deg) * scale
    x0 = 0 if first else l.size[0]
    u, v = cosf(around) * d + F(l.c[0] + x0), sinf(around) * d + F(l.c[1])
    w, h = 2 * l.size[0], l.size[1]
    inside = (deg <= fov / 2 + extra) & (u >= x0) & (u < x0 + w // 2 - 1) & (v >= 0) & (v < h - 1)
    return np.dstack([np.where(inside, u, 0), np.where(inside, v, 0)]).astype(F) * np.array([F(1) / F(w), F(1) / F(h)])


def band(picture, uv):
    """The strip of the face with the shell's edge, grey. uv: 40 rows of the face"""
    h, w = picture.shape[:2]
    return cv2.cvtColor(_remap(picture, uv * np.array([w, h], F)), cv2.COLOR_BGR2GRAY)


def _remap(p, at):
    """cv::remap as it was before OpenCV 5: bilinear with positions in 1/32 of a pixel. All of `at` is inside the picture"""
    q = np.rint(at * F(32)).astype(np.int32)
    (x, y), (a, b) = np.moveaxis(q >> 5, -1, 0), np.moveaxis(q & 31, -1, 0)[..., None]
    at = lambda i, j: p[y + i, x + j].astype(np.int32)
    return (((32 - b) * ((32 - a) * at(0, 0) + a * at(0, 1)) + b * ((32 - a) * at(1, 0) + a * at(1, 1)) + 512) >> 10).astype(np.uint8)


def describe(grey):
    """Histograms of gradients of 8 x 80 pixels of the band: `cv::HOGDescriptor`, blocks of 2x2 cells of 4x4 pixels, 9 directions"""
    g = np.sqrt(np.arange(256, dtype=F))[grey]
    g = np.vstack([g, g[-2:-1]])
    rows, cols = np.arange(32, 40), np.arange(54, 134)
    dx, dy = g[rows][:, cols + 1] - g[rows][:, cols - 1], g[rows + 1][:, cols] - g[rows - 1][:, cols]
    size, angle = cv2.cartToPolar(dx, dy)
    angle = angle * F(9 / np.pi) - F(.5)
    at = np.floor(angle).astype(int)
    part = angle - at.astype(F)
    parts = ((at % 9, size * (F(1) - part)), ((at + 1) % 9, size * part))
    side = np.arange(8)
    bell = np.exp(-((side[:, None] - F(4)) ** 2 + (side[None] - F(4)) ** 2) / F(8)).astype(F)
    near = np.maximum(F(1) - np.abs((side + F(.5)) / F(4) - F(.5) - np.arange(2)[:, None]), 0).astype(F)      # of a pixel to each cell
    out = []
    for x in range(0, 73, 4):
        hist = np.zeros((2, 2, 9), F)                      # columns first
        for k, v in parts:
            for cx in range(2):
                for cy in range(2):
                    np.add.at(hist[cx, cy], k[:, x:x + 8], v[:, x:x + 8] * (bell * (near[cy][:, None] * near[cx])))
        hist = np.minimum(hist * (F(1) / (np.sqrt((hist * hist).sum()) + F(3.6))), F(.2))
        out.append(hist * (F(1) / (np.sqrt((hist * hist).sum()) + F(1e-3))))
    return np.concatenate(out, None)


def _model(name, folder=None):
    """(weights, offset) of a linear support vector machine as OpenCV writes it"""
    m = ElementTree.parse((folder or models()) / name).getroot().find("opencv_ml_svm")
    return np.array(m.find("support_vectors/_").text.split(), F), float(m.find("decision_functions/_/rho").text)


def _detect(clip):
    """`ProtectorClassify::detectHeat`: up to three rounds, each a vote of the pictures"""
    pics = [jpeg.decode(clip.path.read_bytes())[..., ::-1]] if clip.photo else [_bgr(*p) for p in pictures(clip)]
    if not pics:
        raise NotImplementedError("the clip has no pictures to look for a cooling shell in")
    camera, fov, bottoms = clip.camera, *SHELLED[clip.camera][1::4]
    uv = face(shelled(lens.parse(meta.offset(clip.meta))[1], camera), fov)
    names = ("heatX5_d1790022.xml",) * 2 if camera == "X5" else ("e6e1de02.xml", "7105bb47.xml") if 2 * clip.size[0] == 7680 else ("0810e5c7.xml", "bc29340e.xml")
    svm = [_model(n) for n in names]
    for n, (bottom, limit) in enumerate(zip(bottoms, LIMITS[camera])):
        w, rho = svm[min(n, 1)]
        yes = sum(F(w @ describe(band(p, uv[bottom - 40:bottom])) - rho) > limit for p in pics)
        if yes > len(pics) - yes:
            return True
    return False
