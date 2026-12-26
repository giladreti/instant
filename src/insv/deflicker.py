"""Where the SDK's deflicker (`fcp::DeflickerAlgoFilterWin`) acts. The camera notes in the clip when lamps flicker; the filter only
runs there, and only in video exports. The filter itself is a neural network whose model file is encrypted, so it is not here."""
import struct
from fractions import Fraction

from . import meta

RECORD = 29
BEFORE, GAP = 5000, 200                                 # ms: how long before the camera noticed it starts, and gaps that are closed


def intervals(clip):
    """[(from, to)] in ms of the clip, `VideoExportImp::GetDeflickerIntervalsInRange`"""
    if RECORD not in meta.records(clip.path):
        return []
    end = 1000 * clip.frames / float(Fraction(clip.rate))
    out, since = [], None
    for us, on in struct.iter_unpack("<QB", meta.record(clip.path, RECORD)):
        t = (us - clip.meta.get("first_frame_timestamp", 0)) / 1000
        if t < 0:
            continue
        if on and since is None:
            since = max(0, t - BEFORE)
        elif not on and since is not None:
            out.append((since, t))
            since = None
    if since is not None:
        out.append((since, end))
    joined = []
    for a, b in sorted(out):
        if joined and a - joined[-1][1] < GAP:
            joined[-1] = joined[-1][0], max(b, joined[-1][1])
        else:
            joined.append((a, b))
    return [(a, min(b, end)) for a, b in joined if a < end]


def check(clip, start, count):
    """NotImplementedError when the SDK would change one of these frames"""
    ms = 1000 / float(Fraction(clip.rate))
    if any(a < (start + count) * ms and b >= start * ms for a, b in intervals(clip)):
        raise NotImplementedError("the camera noted flicker in this part of the clip, and the SDK's deflicker model is encrypted; export it without deflicker")
