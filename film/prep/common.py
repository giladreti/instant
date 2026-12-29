"""What the scripts here share: the clips by number, and a frame's lens pictures seen in any direction."""
import glob
import json
import os
from pathlib import Path

import cv2
import numpy as np

from instant import accessory, guess, render, sphere

CLIPS = Path(os.environ.get("FILM_CLIPS", "~/Pictures/Insta360/Madeira/DCIM/Camera01")).expanduser()
DATA = Path(os.environ.get("FILM_DATA", Path(__file__).parents[1] / "data"))
F = np.float32


def path(number):
    return glob.glob(str(CLIPS / f"VID_*_{number}.insv"))[0]


def clip(number, guard=True):
    """The clip with what its lens guards need, as `--accessory auto` does it"""
    c = render.Clip.open(path(number))
    c.accessory = guess.front(c) if guard else 0
    return c


def out(name):
    DATA.mkdir(parents=True, exist_ok=True)
    return str(DATA / name)


def save(name, picture, quality=92):
    """RGB, as jpg or png"""
    cv2.imwrite(out(name), picture[..., ::-1] if picture.ndim == 3 else picture, [cv2.IMWRITE_JPEG_QUALITY, quality])


def note(name, data):
    Path(out(name)).write_text(json.dumps(data, separators=(",", ":")))


def through(frame, rays, mix=None):
    """What rays (h, w, 3) of the stitched picture's directions see: the RGB of the left lens, of the right one, and the left one's weight"""
    v = rays @ frame.turn.T.astype(float)
    h, w = frame.table.shape[:2]
    x = (np.arctan2(-v[..., 0], v[..., 2]) / (2 * np.pi) % 1 * w).astype(F)
    y = (np.arccos(np.clip(v[..., 1], -1, 1)) / np.pi * (h - 1)).astype(F)
    wide = np.concatenate([frame.table, frame.table[:, :1]], 1)
    t = np.dstack([cv2.remap(wide[..., k], x, y, cv2.INTER_LINEAR) for k in range(5)])
    seen = []
    for i in (0, 1):
        at = lambda p: cv2.remap(p, t[..., 2 * i] * p.shape[1] - .5, t[..., 2 * i + 1] * p.shape[0] - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0 if p.shape[0] > 1500 else 128)
        seen.append(cv2.transform(cv2.merge([at(p) for p in frame.levels[0][i]]), frame.colour))
    return *seen, t[..., 4]


def seam_axes(frame):
    """Unit vectors of the stitched picture: along the left lens, and two in the plane of the seam (right-handed)"""
    h, w = frame.table.shape[:2]
    lat, lon = np.mgrid[:h, :w]
    lat, lon = lat / (h - 1) * np.pi, lon / w * 2 * np.pi
    d = np.stack([-np.sin(lat) * np.sin(lon), np.cos(lat), np.sin(lat) * np.cos(lon)], -1)
    area = np.sin(lat) * (frame.table[..., 4] - .5)
    left = sphere.unit((d * area[..., None]).sum((0, 1)))
    left = left @ frame.turn.astype(float)                      # back to the stitched picture's directions
    up = np.array([0., 1, 0])
    a = sphere.unit(up - left * (up @ left))
    return left, a, np.cross(left, a)


def seam_strip(frame, wide=15, step=8):
    """The seam unrolled, both lenses mixed by the template's weights: 360 degrees to the right, `wide` degrees up and down"""
    left, a, b = seam_axes(frame)
    t, s = np.meshgrid(np.radians((np.arange(360 * step) + .5) / step - 180), np.radians(wide - (np.arange(2 * wide * step) + .5) / step))
    ring = np.cos(t)[..., None] * a + np.sin(t)[..., None] * b
    rays = np.cos(s)[..., None] * ring + np.sin(s)[..., None] * left
    l, r, w = through(frame, rays)
    return l, r, w, rays
