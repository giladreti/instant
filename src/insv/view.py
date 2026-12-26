"""Flat views: a camera inside (or behind) the sphere, with the projections of the SDK's viewer
(arvrender::SphereViewMode, BaseCameraController, HybridProjectionParam)."""
import json
import math
from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np

F = np.float32
KERNEL = Path(__file__).parent / "kernels" / "view.cl"
FARTHEST = 1.8                                  # the viewer's largest distance


@dataclass(frozen=True)
class View:
    """Angles in degrees. yaw: to the right, pitch: up, roll: the camera to the left. fov: from top to bottom, seen from the camera.
    distance: how far the camera is behind the sphere's centre, in radii. panini: Panini projection, with `distance` as its d."""
    yaw: float = 0.
    pitch: float = 0.
    roll: float = 0.
    fov: float = 90.
    distance: float = 0.
    panini: bool = False


MODES = {                                       # SphereViewMode::Perspective, Fisheye, Asteroid, MagicBall
    "perspective": View(),
    "fisheye": View(fov=math.degrees(F(1.3089969)), distance=.6),
    "small-world": View(pitch=-90., fov=math.degrees(F(2.3911011)), distance=1.),
    "magic-ball": View(fov=math.degrees(F(1.3089969)), distance=1.8),
    "panini": View(distance=1., panini=True)}   # the SDK has no preset for this one; 1 is the usual Panini projection


def check(view):
    """The view, or ValueError"""
    for f in fields(view):
        v = getattr(view, f.name)
        if f.name != "panini" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)):
            raise ValueError(f"{f.name} must be a number")
    if not 1 <= view.fov <= 179 or not 0 <= view.distance <= FARTHEST:
        raise ValueError(f"fov must be from 1 to 179 and distance from 0 to {FARTHEST}")
    return view


def _turn(half, distance):
    """CameraFovToCenterFovInRad, of half angles: seen from the camera to seen from the sphere's centre"""
    return math.asin(max(-1., min(1., math.sin(half) * distance))) + half


def _reach(half, distance):
    """How far from the middle of a Panini picture (or a perspective one from behind the centre) that direction is"""
    return math.sin(half) * (distance + 1) / (math.cos(half) + distance)


def fits(view, aspect):
    """IsValidCameraYFovInPanini"""
    fov, d = math.radians(view.fov), view.distance
    limit, across = math.radians(179), 2 * math.atan(math.tan(fov / 2) * aspect)
    if not math.radians(1) <= fov <= limit or d > FARTHEST or across > limit or 2 * math.atan(_reach(_turn(across / 2, d), d) / aspect) >= math.radians(135):
        return False
    return across < limit if d < 1 else max(across, fov) < 2 * math.asin(1 / d)


def scale(view, size):
    """(panini, x, y): which projection it is, and the picture's half width and height in it"""
    w, h = size
    up = math.tan(math.radians(view.fov) / 2)
    if not (view.panini and view.distance >= .0125 and fits(view, w / h)):       # the SDK turns to the perspective one then
        return False, up * w / h, up
    even = lambda long, other: int(int(long * other / max(w, h)) + 1) // 2 * 2
    long = (max(w, h) + 4) // 8 * 8
    mw, mh = (long, even(long, h)) if w >= h else (even(long, w), long)
    x = _reach(_turn(math.atan(up * w / h), view.distance), view.distance)
    return True, x, x * (mh - 1) / (mw - 1)


def rotation(view):
    """The camera's axes in the sphere (right, up, back) as columns: GetCameraRotation, whose yaw turns to the left"""
    (sy, cy), (sp, cp), (sr, cr) = ((math.sin(a), math.cos(a)) for a in map(math.radians, (-view.yaw, view.pitch, view.roll)))
    return np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])


def box(view, size, height, fov):
    """GetFilteringBoxSize: pixels of a lens per pixel of the picture, both reckoned per angle, from the lens's height and degrees"""
    r = rotation(view)
    w = math.sqrt(max(0., 1 + np.trace(r))) / 2
    if w < 1e-6:
        x, y, z = (math.sqrt(max(0., (1 + 2 * r[i, i] - np.trace(r)) / 4)) for i in range(3))
    else:
        x, y, z = (r[2, 1] - r[1, 2]) / (4 * w), (r[0, 2] - r[2, 0]) / (4 * w), (r[1, 0] - r[0, 1]) / (4 * w)
    t = x * y + z * w
    turned = 90. if abs(t) > .499999 else abs(math.degrees(math.atan2(2 * t, 1 - 2 * (x * x + z * z))))
    side, half = size[1], math.radians(view.fov) / 2
    if 45 < turned < 135:                                # the camera lies on its side
        side, half = size[0], math.atan(math.tan(half) * size[0] / size[1])
    return 2 * height * _turn(half, view.distance) / (side * math.radians(fov))


def numbers(view, size):
    """What kernels/view.cl reads behind the numbers of the stitch: the camera's axes, half width and height, distance, panini"""
    panini, x, y = scale(view, size)
    return [*rotation(view).T.ravel(), x, y, view.distance, float(panini)]


def ease(t):
    """AccelerateDecelerateInterpolator, with which the viewer goes from one mode to the next"""
    return (math.cos((t + 1) * math.pi) + 1) / 2


MOVES = "ease", "linear", "smooth", "hold"      # from a key to the next: ease is the SDK's; smooth does not stop at the keys between; hold stays until the next
TURNS = "yaw", "pitch", "roll", "fov", "distance"


def _slopes(keys, name):
    """Speed at each of the keys of one smooth move (Fritsch and Carlson's monotone cubic): never past a key, at rest at both ends and where it turns back"""
    t, v = [k for k, _ in keys], [getattr(k, name) for _, k in keys]
    h = [b - a for a, b in zip(t, t[1:])]
    d = [(b - a) / w for a, b, w in zip(v, v[1:], h)]
    out = [0.]
    for h0, h1, d0, d1 in zip(h, h[1:], d, d[1:]):
        out.append(3 * (h0 + h1) / ((2 * h1 + h0) / d0 + (h1 + 2 * h0) / d1) if d0 * d1 > 0 else 0.)
    return [*out, 0.]


@dataclass(frozen=True)
class Move:
    """Keyframes ((second, View), ...) in order of time, and how to get from each to the next, one of MOVES; with ease that is Oryol::Animator"""
    keys: tuple
    moves: tuple = ()          # ease where it is too short

    def at(self, t):
        keys = self.keys
        if t <= keys[0][0]:
            return keys[0][1]
        for i, ((t0, a), (t1, b)) in enumerate(zip(keys, keys[1:])):
            if t < t1:
                how, x = self.move(i), (t - t0) / (t1 - t0)
                if how == "hold":
                    return a
                if how == "smooth":
                    return replace(a, **self._smooth(i, x))
                k = x if how == "linear" else ease(x)
                return replace(a, **{n: getattr(a, n) + (getattr(b, n) - getattr(a, n)) * k for n in TURNS})
        return keys[-1][1]

    def move(self, i):
        return self.moves[i] if i < len(self.moves) else "ease"

    def _smooth(self, i, x):
        """The part x of the way from key i, on the curve through all keys that smooth moves connect"""
        first, last = i, i + 1
        while first and self.move(first - 1) == "smooth":
            first -= 1
        while last < len(self.keys) - 1 and self.move(last) == "smooth":
            last += 1
        (t0, a), (t1, b) = self.keys[i:i + 2]
        out = {}
        for n in TURNS:
            m0, m1 = _slopes(self.keys[first:last + 1], n)[i - first:i - first + 2]
            v0, v1 = getattr(a, n), getattr(b, n)
            k = x * x * (3 - 2 * x)
            out[n] = v0 + (v1 - v0) * k + (t1 - t0) * x * (1 - x) * ((1 - x) * m0 - x * m1)
        return out


def path(keys, start=View()):
    """From [{"time": s, "yaw": ..., "move": ...}, ...]; what a key leaves out stays as in the one before, `start` for the first"""
    out, moves = [], []
    if not isinstance(keys, list):
        raise ValueError("keyframes are a list")
    for k in keys:
        if not isinstance(k, dict) or not set(k) <= {"time", "move", *TURNS}:
            raise ValueError("a keyframe has time, yaw, pitch, roll, fov, distance and move")
        t = k.get("time")
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or (out and t <= out[-1][0]):
            raise ValueError("every keyframe needs a time in seconds, each later than the one before")
        moves.append(k.get("move", "ease"))
        if moves[-1] not in MOVES:
            raise ValueError(f"move must be one of {', '.join(MOVES)}")
        start = check(replace(start, **{n: v for n, v in k.items() if n in TURNS}))
        out.append((float(t), start))
    if not out:
        raise ValueError("no keyframes")
    return Move(tuple(out), tuple(moves))


def still(view):
    return Move(((0., check(view)),))


def options(q):
    """The command line's options for a flat view"""
    g = q.add_argument_group("flat view", "an ordinary picture out of the sphere, by default 1920x1080; angles in degrees")
    g.add_argument("--view", choices=MODES, help="projection, with its own fov, distance and pitch to start from; the others choose perspective")
    g.add_argument("--yaw", type=float, metavar="N", help="to the right")
    g.add_argument("--pitch", type=float, metavar="N", help="up")
    g.add_argument("--roll", type=float, metavar="N", help="the camera turned to the left")
    g.add_argument("--fov", type=float, metavar="N", help="from top to bottom, 1 to 179")
    g.add_argument("--distance", type=float, metavar="N", help=f"of the camera behind the sphere's centre, 0 to {FARTHEST}: more squeezes more in")
    g.add_argument("--keys", metavar="FILE", help='keyframes, JSON such as [{"time": 0, "yaw": 0}, {"time": 4, "yaw": 90, "fov": 60}]; seconds of the clip')


def chosen(a):
    """The view the options ask for: None, a View or a Move"""
    given = {f.name: v for f in fields(View) if (v := getattr(a, f.name, None)) is not None}
    if not (a.view or a.keys or given):
        return None
    look = check(replace(MODES[a.view or "perspective"], **given))
    if not a.keys:
        return look
    return path(json.loads(a.keys if a.keys.lstrip().startswith("[") else Path(a.keys).read_text()), look)
