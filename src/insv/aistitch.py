"""AI stitch, `SeamlessBlenderImpl::setAIFlowMap`: the flow along the seam comes from a network, all the rest is made here.
The network is the MediaSDK's own and runs in the user's copy of it (sdknet.Flow)."""
import cv2
import numba
import numpy as np

from . import optflow, sdknet
from .alpha import F
from .optflow import COLS, ROWS

W, H, CELL = 64, 544, 4                              # what the network looks at, and how many of its pixels share a flow
REST = float(F(.001))                                # the camera's quaternion may change by this much from frame to frame
AT = np.ix_((np.arange(ROWS).astype(F) / (F(ROWS) / F(H))).astype(int), (np.arange(COLS).astype(F) / F(COLS / W)).astype(int))
FAR, BACK, ONE = F(12), F(.25) * F(3.9997801780700684), F(1)          # how far a lens's flow may go outwards and inwards

# Behind glass, by lens type (see accessory.py): the degrees of the strip that count, where they are not optflow's
WIDE = {**optflow._WIDE, **dict.fromkeys((106, 108), 15), **dict.fromkeys((115, 140, 141, 156, 196, 197), 10)}


def limits(left, right, kind=None):
    """calcMaxFlowForAIflow: the farthest flow of each row at both ends of the strip, from where the lenses' pictures begin and stop"""
    rows, w = left.shape[0] // CELL, left.shape[1]
    out = np.full(rows, w // CELL, F)
    ends = *range(int(F(.17) * F(rows))), *range(int(np.rint(F(.83) * F(rows))), rows)
    for i in range(rows) if kind in (198, 199) else ends:
        a, b = np.flatnonzero(right[CELL * i]), np.flatnonzero(left[CELL * i])
        n = (b[-1] if len(b) else w - 1) - (a[0] if len(a) else 0)
        out[i] = max(F(n) + F(1), F(0)) * F(.29 if kind == 147 else .45 if i in ends else .7) * (F(1) / F(CELL))
    return out


@numba.njit(cache=True)
def agree(a, b, left, right, most, far, back, one):
    """calcPureAIFlow, in place: where only one lens has a picture the other's flow is its opposite; where both have, the longer one
    decides, if it is no farther out or back than it may be. a, b: left to right, right to left"""
    for r in range(a.shape[0]):
        for c in range(a.shape[1]):
            l, m = left[CELL * r, CELL * c] >= 192, right[CELL * r, CELL * c] >= 192
            if l and m:
                x, y = a[r, c, 0], b[r, c, 0]
                x_good, y_good = -far <= x <= back, -back <= y <= far
                if x_good and ((x < -one and y < -one) or abs(x) > abs(y)):
                    y = -x
                if y_good and ((x > one and y > one) or abs(y) > abs(x)):
                    x = -y
                a[r, c, 0], b[r, c, 0] = x, y
            elif right[CELL * r, CELL * c] > 192:
                a[r, c] = -b[r, c]
            elif left[CELL * r, CELL * c] > 192:
                b[r, c] = -a[r, c]
            a[r, c, 0], b[r, c, 0] = max(a[r, c, 0], -most[r]), min(b[r, c, 0], most[r])


def settle(new, held, changed, towards):
    """While the camera is at rest, or on a bicycle: the held flow with 2% of the new one, or only the new one where the pictures changed.
    What is out of range in the new flow does not count. towards: 1 for the flow left to right, -1 for the other"""
    x, y = new[..., 0] * F(towards), new[..., 1]
    good = np.stack([(x > -F(60)) & (x < F(3.9997801780700684)), np.abs(y) < F(1.9998900890350342)], -1)
    return np.where(good, new if changed is None else np.where(changed[..., None], new, held * F(.98) + new * F(.02)), held)


class Seam(optflow.Seam):
    """The AI stitch of one clip. Frames must come in order: the masks carry over, the limits are the first frame's, and at rest
    the flow does too."""

    blend, margin, most = 32, 30, None

    def __init__(self, lenses, *args, network=None, photo=False, **options):
        """network: a function like sdknet.Flow; default: the SDK's. The one for photos looks at strips twice as fine"""
        if photo:
            self.blend, self.margin = optflow.Seam.blend, optflow.Seam.margin                # and the flow is not extended
        super().__init__(lenses, *args, photo=photo, **options)
        self.network, self.fine = network or sdknet.Flow(sdknet.folder(), photo), 1 + photo
        self.side = optflow.margin(lenses[0].type, WIDE)
        self.attitude, self.rest = np.zeros(4), False

    def frame(self, maps, lumas, attitude=None):
        out = super().frame(maps, lumas)
        if attitude is not None:
            self.rest = self.cycling or bool((np.abs(np.subtract(attitude, self.attitude)) < REST).all())       # for the next frame
            self.attitude = np.array(attitude)
        return out

    def close(self):
        getattr(self.network, "close", lambda: None)()

    def extend(self, flow):
        """extendFlow: a wider strip, on which the flow stays as it is at 30% from either edge"""
        n = int(COLS * .3)
        return flow[:, np.clip(np.arange(-self.margin, COLS + self.margin), n, COLS - n - 1)]

    def _strips(self, lines, lumas, own):
        return [cv2.resize(optflow.picture_strip(a, l, True), (W * self.fine, H * self.fine), interpolation=cv2.INTER_AREA) for a, l in zip(lumas, lines)]

    def _flows(self, lines, strips):
        if self.mask is None:
            self.mask = [optflow.valid(l) for l in lines]
            self.mask[0][:, COLS - self.side:] = self.mask[1][:, :self.side] = 0            # each lens's outer edge
        optflow.trim(self.mask, lines, self.lenses, self.tables, self.side)
        k = self.fine
        masks = [cv2.resize(m, (W * k, H * k)) for m in self.mask]
        if self.most is None:
            self.most = limits(*masks, self.lenses[0].type)
        a, b = self.network(np.stack([*strips, *masks])).copy()
        agree(a, b, *masks, self.most, FAR * k, BACK * k, ONE * k)
        scale = np.array([F(CELL) * F(COLS / (W * k)), F(CELL) * (F(ROWS) / F(H * k))], F)
        self.last = dict(strips=strips)
        flows = [cv2.resize(f * scale, (COLS, ROWS)) for f in (a, b)]
        if self.rest:
            changed = None
            if self.reference is None:
                self.reference = strips
            else:
                changed = optflow.motion(strips, self.reference)[AT] > 0
                self.reference = [optflow.follow(r, s) for r, s in zip(self.reference, strips)]
            flows = [settle(f, h, changed, t) for f, h, t in zip(flows, self.held, (1, -1))]
        self.held = [optflow.close_ring(f) for f in flows]
        return flows[::-1]                                         # each lens moves along the flow towards it
