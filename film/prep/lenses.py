"""Scenes 1 and 2: the lens pictures as they are in the file, its sound and motion, and what the lens's own map does to a grid.

lens_l.jpg, lens_r.jpg; file.json: {info, sound: [peaks], motion: [[x, y, z], ...]}; map.json: for both lenses where the direction (yaw, pitch) of the lens lies in
its picture, with the lens guard and without, from 0 to 1."""
import subprocess
from dataclasses import replace

from common import *
from instant import gyro, lens, meta

NUMBER, FRAME = "075", 140
STEP = 3                                             # degrees between two points of the grid


def straight(planes, colour):
    """Decoded planes as RGB, nothing else"""
    y, u, v = planes
    big = lambda p: cv2.resize(p, y.shape[::-1], interpolation=cv2.INTER_LINEAR)
    return cv2.transform(cv2.merge([y, big(u), big(v)]), colour)


def grid(l, size):
    yaw, pitch = np.meshgrid(np.radians(np.arange(-90, 91, STEP)), np.radians(np.arange(90, -91, -STEP)))
    u, v, _ = lens.project(l.resized(*size), np.cos(pitch) * np.sin(yaw), -np.sin(pitch), np.cos(pitch) * np.cos(yaw), np.radians(230))
    return np.round(np.stack([u / (size[0] - 1), v / (size[1] - 1)], -1), 5).tolist()


if __name__ == "__main__":
    c = clip(NUMBER)
    s = sphere.Clip(c)
    f = s.frame(FRAME)
    for name, planes in zip("lr", f.levels[0]):
        save(f"lens_{name}.jpg", cv2.resize(straight(planes, f.colour), (2048, 2048), interpolation=cv2.INTER_AREA), 93)
    offset, state = meta.offset(c.meta), c.meta.get("offset_state", 0)
    maps = {k: [grid(l, c.size) for l in lens.parse(accessory.convert(offset, c.camera, a, state))] for k, a in (("guard", c.accessory), ("bare", 0))}
    apart = [np.linalg.norm((np.array(a) - b) * c.size[0], axis=-1) for a, b in zip(maps["guard"], maps["bare"])]
    note("map.json", {"step": STEP, **maps, "most": float(max(a.max() for a in apart)), "circle": [[l.c[0] / l.size[0], l.c[1] / l.size[1]] for l in lens.parse(offset)]})
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "3", "-t", "6", "-i", str(c.path), "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    a = np.abs(np.frombuffer(raw, F))
    g = gyro.samples(c.path)
    k = (g[:, 6] >= g[0, 6] + 3) & (g[:, 6] < g[0, 6] + 9)
    size = Path(c.path).stat().st_size
    note("file.json", {"name": Path(c.path).name, "megabytes": size / 1e6, "camera": c.camera, "left": seam_axes(f)[0].tolist(), "size": c.size, "rate": c.rate, "frames": c.frames, "seconds": float(c.duration), "motion_per_second": round((len(g) - 1) / (g[-1, 6] - g[0, 6])),
                       "sound": np.round([p.max() for p in np.array_split(a, 600)], 4).tolist(), "motion": np.round(np.degrees(g[k, 3:6][::10]), 2).tolist()})
    print(c.camera, c.accessory, "largest move by the guard, pixels:", [round(float(x.max()), 1) for x in apart], "at the middle row", np.round(apart[0][30, 30:], 1))
