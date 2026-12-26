"""Colour plus: a network looks at the picture made small and gives a colour table; a local contrast without a network follows.
All but the network is here and in kernels/colorplus.cl. sdknet.Colorplus describes the arrays of the network."""
from pathlib import Path

import numpy as np

from . import resize

KERNELS = Path(__file__).parent / "kernels"
SIDE, TABLE = 256, 33
EVERY = 5                                      # frames between two looks of the network
GAP = 200                                      # ms between two frames after which it looks at once
STRENGTH = int(128 * .7) * 16


class Tables:
    """The table for every frame, as the SDK keeps it: from the network every fifth time, half of it the one before"""

    def __init__(self, network, rate, ten=False):
        self.network, self.now, self.n, self.scale = network, None, 0, 4 if ten else 1
        self.every = 1 if 1000 / rate >= GAP else EVERY

    def close(self):
        self.network.close()

    def __call__(self, picture):
        """picture: rgba, (256, 256, 4), 0 to 255. Gives float32 (3 x 33, 33 x 33) for the kernel."""
        if self.n % self.every == 0:
            new = np.asarray(self.network(picture[..., :3].astype(np.uint8)), np.uint16) * self.scale
            new = new.reshape(TABLE, TABLE, TABLE, 3)
            self.now = new if self.now is None else np.rint((new.astype(np.float32) + self.now) / 2)
        self.n += 1
        return self.now.transpose(3, 2, 0, 1).reshape(3 * TABLE, TABLE * TABLE).astype("<f4")


def source(size, ten=False):
    """(the program, the sizes of the padded picture made half and tiny)"""
    w, h = size
    if h % 2 or h < 128:
        raise ValueError("colour plus needs an even height of at least 128")
    pad = h // 6
    pad = (pad + pad % 2) // 2
    half = (w + 2 * pad) // 2, h // 2
    radius = h // 12
    less = min(radius // 2, 15)
    text = f"#define TEN {int(ten)}\n#define PAD {pad}\n#define BOX {2 * (radius // 2) // less + 1}\n#define STRENGTH {STRENGTH}\n"
    tiny = half[0] // less, half[1] // less
    return text + (KERNELS / "mesa.cl").read_text() + resize.source(tiny, half) + (KERNELS / "colorplus.cl").read_text(), half, tiny


def passes(network, rate):
    """For render.frames and render.video. network(): makes the function; rate: frames in a second"""
    def colorplus(size, ten):
        text, half, tiny = source(size, ten)
        return text, [("small", ("in",), "seen", (SIDE, SIDE)), (Tables(network(), rate, ten), ("seen",), "table", (TABLE * TABLE, 3 * TABLE)),
                      ("look", ("in", "table"), "coloured", size), ("halve", ("coloured",), "half", half), ("shrink", ("half",), "tiny", tiny),
                      ("gain", ("tiny",), "a", tiny), ("base", ("tiny",), "b", tiny), ("gain_mean", ("a",), "am", tiny), ("base_mean", ("b",), "bm", tiny),
                      ("contrast", ("coloured", "half", "am", "bm"), "out", size)]
    return [colorplus]
