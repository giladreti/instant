"""A contact sheet: the whole clip in one picture, time running down and directions across, see docs/small-tools.md.
Made from the camera's small copy with the web page's quick stitch: to choose from, not to keep."""
import math
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from . import draft, view

F = np.float32
TILE = 320, 180
MARGIN, HEAD, GAP = 72, 48, 4                  # pixels left for the times and above for the directions
ACROSS = 1.15                                  # a tile shows this much of its share of the circle, so that nothing falls between two
SIDES = {0: "ahead", 90: "right", 180: "behind", -90: "left"}


def columns(n):
    """Yaw of n directions round the circle, ahead in the middle"""
    return [round((i - n // 2) * 360 / n, 1) for i in range(n)]


def look(yaw, pitch, n, tile=TILE):
    """The view of one of n columns"""
    across = math.radians(min(120, 360 / n * ACROSS))
    return view.View(yaw=yaw, pitch=pitch, fov=math.degrees(2 * math.atan(math.tan(across / 2) * tile[1] / tile[0])))


def times(clip, rows, start=0., end=None):
    """The middles of `rows` equal parts of the time from start to end, in frames"""
    rate = Fraction(clip.rate)
    whole = float(clip.frames / rate)
    end = whole if end is None else min(end, whole)
    if not 0 <= start < end:
        raise ValueError(f"the time from {start:g} to {end:g} s is empty; the clip has {whole:.1f} s")
    rows = min(rows, max(1, round((end - start) * rate)))
    return [min(clip.frames - 1, int((start + (i + .5) / rows * (end - start)) * rate)) for i in range(rows)]


def _write(picture, text, x, y, size=.5, colour=(235, 235, 235)):
    cv2.putText(picture, text, (int(x), int(y)), cv2.FONT_HERSHEY_SIMPLEX, size, colour, 1, cv2.LINE_AA)


def make(clip, rows=8, across=6, pitch=0., start=0., end=None, progress=None):
    """The sheet, uint8 BGR. rows: moments, across: directions. progress(n): rows done"""
    w, h = TILE
    yaws, table, turns, source = columns(across), draft.table(clip), draft.turns(clip), draft.small(clip)
    shown = [0] if clip.photo else times(clip, rows, start, end)
    paper = lambda rows: np.full((rows, MARGIN + across * (w + GAP), 3), 24, np.uint8)
    out, last = [paper(HEAD)], None
    _write(out[0], clip.path.name + f"   up {pitch:g}" * bool(pitch), 8, 18, .45, (170, 170, 170))
    for i, yaw in enumerate(yaws):
        _write(out[0], f"yaw {yaw:g}  {SIDES.get(yaw if yaw > -180 else 180, '')}", MARGIN + i * (w + GAP) + 6, 40)
    for j, n in enumerate(shown):
        both, n = draft.moment(clip, n, source)
        if n != last:                          # without a small copy two moments can have the same key frame
            row, last = paper(h + GAP), n
            if not clip.photo:
                _write(row, f"{float(n / Fraction(clip.rate)):.1f} s", 6, 18)
            for i, yaw in enumerate(yaws):
                x = MARGIN + i * (w + GAP)
                row[:h, x:x + w] = cv2.resize(draft.picture(both, table, turns[n], look(yaw, pitch, across), (2 * w, 2 * h)), (w, h), interpolation=cv2.INTER_AREA)
            out.append(row)
        if progress:
            progress(j + 1, len(shown))
    return np.vstack(out)


def save(picture, path):
    path = Path(path)
    if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        raise ValueError(f"{path.name}: a sheet ends in .jpg or .png")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), picture, [cv2.IMWRITE_JPEG_QUALITY, 90] if path.suffix.lower() != ".png" else []):
        raise ValueError(f"could not write {path}")
