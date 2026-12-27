"""Shots proposed for a clip: where something moves, see docs/small-tools.md. It finds movement and knows nothing of what is interesting:
a flag in the wind counts, a view does not, and what is near a walking camera moves, too. A start for a project file, not an edit."""
import json
import subprocess
from fractions import Fraction

import cv2
import numpy as np

from . import draft, project

F = np.float32
SAMPLES = 5                                    # pictures a second
LOW, HIGH = -20, 45                            # rows that are looked at, degrees: below are the ground and whoever carries the camera
WIDE = 50, 30                                  # degrees over which movement counts together, about what a shot shows
CLEAR = 1.6                                    # a direction is proposed if this many times as much moves there as in the usual one
FOV, PITCH = 65., (-15., 15.)
DIRECTIONS = np.stack(np.meshgrid(np.radians(np.arange(-180, 180)), np.radians(np.arange(HIGH, LOW - 1, -1))), -1)
WAY = np.stack([np.sin(DIRECTIONS[..., 0]) * np.cos(DIRECTIONS[..., 1]), np.sin(DIRECTIONS[..., 1]), -np.cos(DIRECTIONS[..., 0]) * np.cos(DIRECTIONS[..., 1])], -1)


def _around(a, r):
    """With r columns more at each side, so that behind is in one piece"""
    return np.concatenate([a[:, -r:], a, a[:, :r]], 1)


def changed(a, b):
    """How much each degree of the sphere changed from picture a to b, light and shifts of a degree aside"""
    a, b = (_around(p, 12) for p in (a, b))
    a, b = (p - cv2.GaussianBlur(p, (0, 0), 5) for p in (a, b))
    h, w = a.shape
    least = np.full((h, w), 255, F)
    edge = cv2.copyMakeBorder(a, 1, 1, 1, 1, cv2.BORDER_REPLICATE)
    for y in range(3):
        for x in range(3):
            np.minimum(least, np.abs(edge[y:y + h, x:x + w] - b), out=least)
    return least[:, 12:-12]


def movement(clip, source, progress=None):
    """(seconds, changes (n, rows, 360)) of the whole clip, from its small copy"""
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(source)], capture_output=True, text=True, check=True).stdout)["streams"][0]
    rate, table, turns = Fraction(s["r_frame_rate"]), draft.table(clip), draft.turns(clip)
    step, (w, h) = max(1, round(rate / SAMPLES)), (800, 400)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-i", str(source), "-map", "0:v:0", "-vf", rf"select=not(mod(n\,{step})),scale={w}:{h}:flags=area,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    seconds, out, before = [], [], None
    try:
        while len(data := p.stdout.read(w * h)) == w * h:
            t = len(seconds) * step / rate
            both, turn = np.frombuffer(data, np.uint8).reshape(h, w), turns[min(clip.frames - 1, round(t * Fraction(clip.rate)))]
            now = draft.towards(both, table, turn, WAY)[..., 0]
            if before is None:
                out.append(np.zeros(now.shape, F))
            else:                              # what holds still in the world does not count, nor what holds still before the camera: a helmet, the hand with the stick
                out.append(np.minimum(changed(before[1], now), changed(draft.towards(before[0], table, turn, WAY)[..., 0], now)))
            seconds.append(float(t))
            before = both, now
            if progress:
                progress(float(t))
        if p.wait():
            raise subprocess.CalledProcessError(p.returncode, "ffmpeg")
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    return np.array(seconds), np.array(out)


def peak(change):
    """(yaw, pitch, how many times the usual) of the direction with the most movement"""
    wide = cv2.GaussianBlur(_around(change, 90), (0, 0), WIDE[0] / 3, sigmaY=WIDE[1] / 3)[:, 90:-90]
    y, x = np.unravel_index(wide.argmax(), wide.shape)
    return float(x - 180), float(HIGH - y), float(wide[y, x] / max(np.median(wide), .05))


def choose(seconds, change, end, length=6., most=6):
    """[(start, end, [(second, yaw, pitch), ...], times the usual), ...] in order of time: the parts of the clip where one direction stands out most"""
    n = max(1, round(end / length))
    parts = []
    for i in range(n):
        a, b = i * end / n, (i + 1) * end / n
        k = (seconds > a) & (seconds <= b)
        if k.any():
            yaw, pitch, times = peak(change[k].mean(0))
            if times >= CLEAR:
                parts.append((a, b, [((a + b) / 2, yaw, pitch)], times))
    out = []
    for a, b, keys, times in sorted(sorted(parts, key=lambda p: -p[3])[:most]):
        if out and abs(out[-1][1] - a) < 1e-6 and abs(turn := (keys[0][1] - out[-1][2][-1][1] + 180) % 360 - 180) <= 40:        # it goes on there: one shot that follows
            t, _, pitch = keys[0]
            out[-1] = out[-1][0], b, [*out[-1][2], (t, out[-1][2][-1][1] + turn, pitch)], max(times, out[-1][3])
        else:
            out.append((a, b, keys, times))
    return out


def side(yaw):
    yaw = round((yaw + 180) % 360 - 180)
    return "ahead" if abs(yaw) < 10 else "behind" if abs(yaw) > 170 else f"{'right' if yaw > 0 else 'left'} {abs(yaw)}"


def make(clip, folder=".", length=6., most=6, progress=None):
    """(a project as project.save takes it, [times the usual, ...] for its shots). folder: where its file will be. Makes the clip's small copy if there is none"""
    if clip.photo:
        raise ValueError("a photo has no movement")
    if not 1 <= length <= 600 or most < 1:
        raise ValueError("the length must be from 1 to 600 seconds and the number of shots at least 1")
    source = draft.small(clip) or draft.make(clip)
    end = float(clip.frames / Fraction(clip.rate))
    found = choose(*movement(clip, source, progress), end, length, most)
    if not found:
        raise ValueError("no direction stands out: nothing moves, or everything does. instant edit makes a plain project")
    data = project.new(clip.path, folder)
    data["shots"] = [{"name": f"{i:02} {side(keys[0][1])}", "start": round(a, 3), "end": round(b, 3), "view": "perspective",
                      "keys": [{"time": round(t, 3), "yaw": round(yaw), "pitch": round(float(np.clip(pitch, *PITCH))), "fov": FOV, "move": "smooth"} for t, yaw, pitch in keys]} for i, (a, b, keys, _) in enumerate(found, 1)]
    return data, [times for *_, times in found]
