"""The SDK's defringe: where a bright place meets a violet rim, a network corrects the two colours of the picture.
A detector without a network decides whether it runs. All but the network is here and in kernels/sdkdefringe.cl.
sdknet.Defringe describes the arrays of the network."""
import math
from pathlib import Path

import numpy as np

from . import resize, sdknet

KERNELS = Path(__file__).parent / "kernels"
GAP = 500                                      # ms between two looks of the detector
IN_CAMERA = 2
PLACES = 10                                    # blocks in a row and in a column
DIRECTIONS = (1, 0), (-1, 0), (0, 1), (0, -1)
F = np.float32


def ratio(planes):
    """How much fringe there is in the worst place. planes: uint8 (3, h, w), y, u and v"""
    y, u, v = planes.astype(np.int32)
    h, w = y.shape
    row, column = np.nonzero((y <= 179) & (u > np.maximum(F(150), y * F(.2) + F(130))) & (v > 95))
    y0, u0, hit = y[row, column], u[row, column], np.zeros(len(row), bool)
    for far in range(1, max(1, int(F(3 * max(w, h)) / F(1440 if w == 2 * h else 960) + F(.5))) + 1):
        for dy, dx in DIRECTIONS:
            r, c = row + dy * far, column + dx * far
            there = (r >= 0) & (r < h) & (c >= 0) & (c < w)
            r, c = np.where(there, r, 0), np.where(there, c, 0)
            hit |= there & (y[r, c] > 179) & (u[r, c] > 127) & (y0 - y[r, c] < -49) & (u0 - u[r, c] > 9)
    n = PLACES
    wide, high = F(w) / F(n), F(h) / F(n)
    count = np.zeros((h, n), np.int32)
    np.add.at(count, (row[hit], np.minimum((column[hit].astype(F) / wide).astype(np.int32), n - 1)), 1)
    weight = np.ones(h, F)
    if w == 2 * h:                             # the rows near the poles of a sphere count less
        middle, total = F(h - 1) * F(.5), F(0)
        weight = np.sqrt(np.maximum(F(1) - ((np.arange(h, dtype=F) - middle) / middle) ** 2, F(0)))
        for x in weight:
            total += x
        weight = weight * (F(h) / total)
    s, area = np.zeros((n, n), F), np.zeros((n, n), F)
    for i in range(h):
        b = int(F(i) / high)
        s[b] += count[i].astype(F) * weight[i]
        area[b] += weight[i] * wide
    s, area = (a[:-1, :-1] + a[:-1, 1:] + a[1:, :-1] + a[1:, 1:] for a in (s, area))
    return float((s / area).max())


class Change:
    """What to add to the two colours, for every frame; where there are no fringes infinity if the detector looked, else not a number"""

    def __init__(self, network, rate):
        self.network, self.every, self.n, self.on = network, math.ceil(GAP * rate / 1000 - 1e-6), 0, False

    def close(self):
        self.network.close()

    def __call__(self, picture):
        """picture: y, u and v as (h, w, 4), or below each other as (3h, w, 1). Gives float32 (2h, w)"""
        planes = picture[..., :3].transpose(2, 0, 1) if picture.shape[2] == 4 else picture.reshape(3, -1, picture.shape[1])
        _, h, w = planes.shape
        looks = self.n % self.every == 0
        if looks:
            low, high = (.0025, .005) if 2 * w == 3 * h else (.005, .01)
            now = ratio(planes)
            self.on = now >= F(high) or self.on and now >= F(low)
        self.n += 1
        return self.network(planes).reshape(2 * h, w) if self.on else np.full((2 * h, w), np.inf if looks else np.nan, F)


def source(size, flip=True, ten=False):
    half = size[0] // 2, size[1] // 2
    return f"#define FLIP {int(flip)}\n#define TEN {int(ten)}\n" + (KERNELS / "mesa.cl").read_text() + resize.source(sdknet.seen(size), half) + (KERNELS / "sdkdefringe.cl").read_text()


def _check(size):
    if size[0] % 2 or size[1] % 2:
        raise ValueError("defringe needs an even width and height")


def passes(network, rate):
    """For render.frames and render.video. network(size): makes the function; rate: frames in a second"""
    def defringe(size, ten):
        if ten:
            raise ValueError("defringe works on 8 bits only")
        _check(size)
        w, h = sdknet.seen(size)
        return source(size), [("seen", ("in",), "seen", (w, h)), (Change(network(size), rate), ("seen",), "change", (w, 2 * h)),
                              ("apply", ("in", "change"), "out", size)]
    return [defringe]


def last(network, rate):
    """The `last` passes of render.video: in a video the SDK looks for fringes again, after the sliders, in the first of the two
    YUV forms the picture goes through on its way to the encoder. In 10 bits it
    cuts the pictures to 8 for that, those too where the detector finds nothing"""
    def defringe(size, ten):
        _check(size)
        w, h = sdknet.seen(size)
        whole = size[0], size[1] * 3 // 2
        return source(size, False, ten), [("seen_encoded", ("in",), "seen", (w, 3 * h)), (Change(network(size), rate), ("seen",), "change", (w, 2 * h)),
                                     ("apply_encoded", ("in", "change"), "out", whole)]
    return [defringe]


def again(clip):
    """Whether the SDK does so for this clip: X4 has no such step, and the others can have taken the fringes away in the camera"""
    return clip.camera in ("X4 Air", "X5", "X6") and clip.meta.get("remove_purple_fringing") != IN_CAMERA
