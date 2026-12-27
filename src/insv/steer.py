"""Keyframes for a flat view that keeps something in the picture. See docs/tracking.md."""
import math

import numpy as np

from . import view
from .sphere import angles, apart, direction, unit


def camera(aims, spot):
    """Where an upright camera has to look so that it sees `aims` in the direction `spot` (right, up, back) from itself"""
    x, y, z = unit(spot)
    tilt = np.arcsin(np.clip(np.asarray(aims)[..., 1] / math.hypot(y, z), -1, 1)) - math.atan2(y, -z)
    yaw = angles(aims)[0] - np.degrees(np.arctan2(x, y * -np.sin(tilt) - z * np.cos(tilt)))
    return direction(yaw, np.degrees(tilt))


def keys(times, aims, sizes, start, end, calm=1., within=6., fill=None, aspect=16 / 9, near=1.5, spot=(0., 0., -1.)):
    """Keyframes for a flat view that keeps the thing in the picture: [{"time", "yaw", "pitch", "move"[, "fov"]}, ...].
    calm: seconds over which the camera's way is evened out. within: how far the thing may then be off the middle, in degrees; where it would be
    farther the camera follows more closely. fill: the share of the picture's height, or width if that is more, for the thing; gives a fov.
    near: how close the keys must come to the even way, in degrees; fewer keys for more. spot: where the thing shall be in the picture, as a direction
    from the camera (right, up, back); by default its middle"""
    if not len(times):
        raise ValueError("the thing is in none of the frames")
    times, aims = np.asarray(times, float), camera(unit(aims), spot)
    grid = np.linspace(start, end, int(np.clip(round((end - start) * 10), 1, 1500)) + 1) if end > start else np.array([float(start)])
    yaw, pitch = angles(aims)
    flat = np.cos(np.radians(pitch)) ** 2                       # near the poles the yaw says little, and the camera need not turn with it
    r = yaw[0]
    for i, y in enumerate(yaw):                                 # all the way round without a jump
        yaw[i] = y = r + (y - r + 180) % 360 - 180
        r += (y - r) * min(1, 4 * flat[i])
    pull = np.ones(len(times))
    for _ in range(12):
        turn = even(times, yaw, flat * pull + 1e-3, grid, calm)
        here = np.interp(times, grid, turn)
        ahead = (aims * direction(here, 0. * here)).sum(-1)           # how high it is, seen by a camera with this yaw
        tilt = even(times, np.degrees(np.arctan2(aims[:, 1], np.maximum(ahead, 0))), pull, grid, calm)
        off = apart(direction(here, np.interp(times, grid, tilt)), aims)
        if (off <= within).all():
            break
        pull = np.where(off > within, pull * 3, pull)
    tilt = np.clip(tilt, -90, 90)
    curves = {"yaw": turn, "pitch": tilt}
    if fill:
        w, h = np.radians(np.clip(np.asarray(sizes, float), .5, 150)).T / 2
        half = np.maximum(np.tan(np.minimum(h, 1.3)), np.tan(np.minimum(w, 1.3)) / aspect) / fill
        curves["fov"] = np.clip(np.exp(even(times, np.log(np.degrees(2 * np.arctan(half))), np.ones(len(times)), grid, 2 * calm)), 15, 110)
    return _few(grid, curves, near)


def even(times, values, weights, grid, calm):
    """A smooth curve on an even grid past values at `times`: least squares, with a price on bending. Goes straight on where there are none"""
    n = len(grid)
    if n < 3 or len(times) < 2:
        return np.full(n, np.average(values, weights=weights))
    h = grid[1] - grid[0]
    p = np.clip((times - grid[0]) / h, 0, n - 1)
    i = np.minimum(p.astype(int), n - 2)
    k = p - i
    dense = len(times) / max(times[-1] - times[0], h)
    price = dense * (calm / 2) ** 4 / h ** 3
    # the normal equations have two diagonals beside the middle one on each side
    d, e, f, b = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    np.add.at(d, i, weights * (1 - k) ** 2), np.add.at(d, i + 1, weights * k ** 2), np.add.at(e, i, weights * k * (1 - k))
    np.add.at(b, i, weights * (1 - k) * values), np.add.at(b, i + 1, weights * k * values)
    for j, c in enumerate((1, -2, 1)):
        d[j:n - 2 + j] += price * c * c
    e[:n - 2] += -2 * price
    e[1:n - 1] += -2 * price
    f[:n - 2] += price
    d += 1e-9
    for j in range(n):                                          # Cholesky and back
        d[j] = math.sqrt(d[j])
        e[j], f[j], b[j] = e[j] / d[j], f[j] / d[j], b[j] / d[j]
        if j + 1 < n:
            d[j + 1] -= e[j] ** 2
            e[j + 1] -= e[j] * f[j]
            b[j + 1] -= e[j] * b[j]
        if j + 2 < n:
            d[j + 2] -= f[j] ** 2
            b[j + 2] -= f[j] * b[j]
    for j in range(n - 1, -1, -1):
        b[j] = (b[j] - (e[j] * b[j + 1] if j + 1 < n else 0) - (f[j] * b[j + 2] if j + 2 < n else 0)) / d[j]
    return b


def _few(grid, curves, near):
    """As few keyframes as come close to the curves everywhere, with view.Move between them"""
    def made(chosen):
        out = [{"time": round(float(grid[i]), 2), **{n: round(float(c[i]), 1) for n, c in curves.items()}, "move": "smooth"} for i in chosen]
        return out

    def off(chosen):
        move = view.path(made(chosen))
        at = [move.at(t) for t in grid]
        d = apart(direction(np.array([v.yaw for v in at]), np.array([v.pitch for v in at])), direction(curves["yaw"], curves["pitch"]))
        if "fov" in curves:
            d = np.maximum(d, np.abs(np.log(np.array([v.fov for v in at]) / curves["fov"])) * 15)          # a tenth in size counts as 1.5 degrees
        return d

    last = len(grid) - 1
    chosen, apart_ = [0, last] if last else [0], max(1, round(.3 / (grid[1] - grid[0]))) if last else 1
    while last:
        d = off(chosen)
        for i in chosen:
            d[max(0, i - apart_ + 1):i + apart_] = 0
        if d.max() <= near:
            break
        chosen = sorted([*chosen, int(d.argmax())])
    for i in chosen[1:-1]:                                      # some were only needed on the way
        fewer = [j for j in chosen if j != i]
        if off(fewer).max() <= near:
            chosen = fewer
    return made(chosen)
