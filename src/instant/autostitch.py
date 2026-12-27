"""`--stitch auto`, our own: the optical flow stitch, held back where it would pull the seam past the end of both lenses' pictures.
What is very near needs a large move, and past its edge a lens shows its own rim or the lens guard's. See docs/own/auto-stitch.md."""
import cv2
import numpy as np

from . import alpha, mask, optflow
from .alpha import F
from .optflow import COLS, LON, ROWS, STEP

ENOUGH = .8                                      # of a lens's weight in its mask: here one of the two must have a picture
SHARES = np.linspace(0, 1, 17).astype(F)
SHOWN = slice(20, 40)                            # columns in which both lenses can be seen, the middle 7 degrees
REACH, BACK = 21, .05                            # rows over which the share changes, at most how much it grows from frame to frame
TURN = int(round(360 / float(STEP)))             # rows; what is further along is on the strip twice


def _at(m, x, y):
    return cv2.remap(m, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def shares(seen, flows, weight):
    """How much of the flow, 0 to 1, each row can follow until a point is reached that neither lens sees.
    seen: per lens its mask along the strip. weight: the left lens's in the move. Where the template stitch has no picture either, that does not count."""
    x, y = np.meshgrid(np.arange(COLS, dtype=F)[SHOWN], np.arange(ROWS, dtype=F))
    moves = [f[:, SHOWN] * w[:, SHOWN, None] for f, w in zip(flows, (1 - weight, weight))]

    def best(s, rows):
        return np.maximum(*(_at(m, x[rows] + s * d[rows, :, 0], y[rows] + s * d[rows, :, 1]) for m, d in zip(seen, moves)))
    need = np.minimum(best(F(0), slice(None)), F(ENOUGH))
    out = np.ones(ROWS, F)
    short = np.flatnonzero((best(F(1), slice(None)) < need).any(1))
    if len(short):
        out[short] = 0
        for s in SHARES[1:-1]:
            short = short[(best(s, short) >= need[short]).all(1)]
            if not len(short):
                break
            out[short] = s
    return out


def even(share):
    """The same for both copies of a row, and changing slowly along the seam without ever being larger"""
    n = ROWS - TURN
    share = share.copy()
    share[:n] = share[TURN:] = np.minimum(share[:n], share[TURN:])
    if share.min() == 1:
        return share
    low = cv2.erode(share[:, None], np.ones((REACH, 1), np.uint8))
    return np.minimum(cv2.blur(low, (1, REACH), borderType=cv2.BORDER_REPLICATE)[:, 0], F(1))


class Seam(optflow.Seam):
    def __init__(self, lenses, camera, maps, size=(200, 100), photo=False, shell=False):
        super().__init__(lenses, camera, maps, size, photo, shell)
        self.masks = mask.masks(lenses, camera, maps, shell=shell)
        at = self.to_sphere[0]
        self.along = optflow._sample_around(self.weight[..., None], at[..., 0], at[..., 1])[..., 0]
        self.share = None

    def follow(self, own, flows):
        seen = [alpha._bilinear(m, np.clip(l[..., 0], 0, 1), np.clip(l[..., 1], 0, 1)).astype(F) for m, l in zip(self.masks, own)]
        share = even(shares(seen, flows, self.along))
        if self.share is not None:
            share = np.minimum(share, self.share + F(BACK))          # less at once, more slowly
        self.share = share
        return flows if share.min() == 1 else [f * share[:, None, None] for f in flows]
