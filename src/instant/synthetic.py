"""A made-up .insv with a known answer: a painted sphere filmed by two ideal fisheyes that shake, with rolling shutter, gyro data
and a beep on a white frame, for the tests and `instant doctor`. Written from the physics and the file format alone: it must not import the rest of instant, or both could share a mistake.

World and camera axes are x back, y right, z up. A direction is (longitude, latitude) in degrees, right and up positive,
(0, 0) is the centre of the stitched picture. The front lens looks at the centre, the back lens the other way."""
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SIDE, RATE, FRAMES, FLASH = 960, 30, 20, 12
XI, FOCAL = 1.95, 0.882                    # pinhole behind a unit sphere; focal length over the picture's side
SWEEP, SHUTTER = .020, .004                      # rolling shutter from first to last row, exposure; seconds
START = 5.                                       # camera clock at the first frame
MARKS = {"red": (0, 0, (220, 40, 40)), "green": (45, 30, (40, 200, 40)), "blue": (-60, -35, (50, 60, 230)), "yellow": (90, 5, (230, 220, 30)),
         "cyan": (-90, -20, (30, 210, 220)), "magenta": (170, 20, (220, 40, 210)), "orange": (-150, -10, (240, 140, 20)), "white": (90, 50, (250, 250, 250))}
RADIUS = 4.                                      # of a mark, degrees


def angles(t):
    """Yaw, pitch and roll of the hand-held camera in radians, t seconds after the first gyro sample; level at 0"""
    return np.radians([9 * np.sin(5 * t), 6 * np.sin(7 * t), 7 * np.sin(6 * t)])


def attitude(t):
    """Matrix from camera to world"""
    a, b, c = angles(t)
    turn = lambda i, j, v: np.array([[1. if m == n else 0. for n in range(3)] for m in range(3)]) + (np.cos(v) - 1) * np.diag([m in (i, j) for m in range(3)]) \
        + np.sin(v) * np.array([[(m == j and n == i) - (m == i and n == j) for n in range(3)] for m in range(3)], float)
    return turn(0, 1, a) @ turn(0, 2, b) @ turn(1, 2, c)


def direction(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.stack([-np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], -1)


def paint(v):
    """Colour of the sphere, 0 to 255, for unit vectors (..., 3): a soft grid every 15 degrees and the marks"""
    lon, lat = np.degrees(np.arctan2(v[..., 1], -v[..., 0])), np.degrees(np.arcsin(np.clip(v[..., 2], -1, 1)))
    line = lambda a, k: np.exp(-(((a + 7.5) % 15 - 7.5) * k / .5) ** 2)
    grid = np.maximum(line(lat, 1), np.where(abs(lat) < 76, line(lon, np.cos(np.radians(lat))), 0))
    c = np.repeat((90 + 25 * np.sin(np.radians(3 * lon)) * np.cos(np.radians(lat)) + 70 * grid)[..., None], 3, -1)
    for a, b, colour in MARKS.values():
        near = v @ direction(a, b).astype(v.dtype)
        k = near > np.cos(np.radians(RADIUS + 1))
        off = np.degrees(np.arccos(np.minimum(near[k], 1)))
        c[k] += (np.array(colour) - c[k]) * np.clip((RADIUS - off) / .3 + .5, 0, 1)[:, None]
    return c


def _rays():
    """For the front lens: unit vectors in camera axes for every pixel, and which pixels see anything"""
    p = (np.arange(SIDE) - (SIDE - 1) / 2) / (FOCAL * SIDE)
    x, y = np.meshgrid(p, p)
    th = np.radians(np.linspace(0, 104, 4000))
    r = np.hypot(x, y)
    angle = np.interp(r, np.sin(th) / (np.cos(th) + XI), th)
    k = np.sin(angle) / np.maximum(r, 1e-9)
    return np.stack([-np.cos(angle), x * k, -y * k], -1).astype(np.float32), r < np.sin(th[-1]) / (np.cos(th[-1]) + XI)


def _frames(moving):
    """(front, back) RGB pictures of every frame"""
    rays, seen = _rays()

    def pair(n):
        t = START + n / RATE + SWEEP * (np.arange(SIDE) / (SIDE - 1) - .5)
        m = np.stack([attitude(v - START + 1. if moving else 0.) for v in t]).astype(np.float32)
        out = []
        for side in (1, -1):                                    # the back lens is the front one turned about the vertical
            v = (rays * np.array([side, side, 1], np.float32)) @ m.transpose(0, 2, 1)
            c = np.zeros((SIDE, SIDE, 3), np.float32)
            c[seen] = paint(v[seen])
            if n == FLASH:
                c = c * .3 + 178
            out.append((c * seen[..., None]).round().astype(np.uint8))
        return out
    with ThreadPoolExecutor(4) as pool:
        for both in pool.map(pair, range(FRAMES)):
            yield from both


def _field(k, v):
    def var(n):
        out = b""
        while n > 127:
            out, n = out + bytes([n & 127 | 128]), n >> 7
        return out + bytes([n])
    if isinstance(v, int): return var(k << 3) + var(v)
    if isinstance(v, float): return var(k << 3 | 1) + struct.pack("<d", v)
    v = v.encode() if isinstance(v, str) else v
    return var(k << 3 | 2) + var(len(v)) + v


def _trailer(moving, iso):
    lens = lambda i: f"{XI:.6f}_{FOCAL * SIDE:.3f}_{FOCAL * SIDE:.3f}_{(SIDE - 1) / 2 + i * SIDE:.3f}_{(SIDE - 1) / 2:.3f}_0.000_0.000_90.000_" + "0.000000_" * 3 + "0.00000000_" * 13 + f"{2 * SIDE}_{SIDE}_71"
    info = {2: "Insta360 X4", 3: "v0.0.0_synthetic", 24: int(START * 1e6), 25: SWEEP * 1000, 28: 0., 51: 1, 62: 1, 111: f"2_{lens(0)}_{lens(1)}_394240"}
    t = np.arange(START - 1, START + FRAMES / RATE + 1, .001)                    # one second before and after
    at = lambda s: attitude(s - START + 1. if moving else 0.)
    gyro = np.zeros(len(t), [("t", "<u8"), ("v", "<u2", 6)])
    gyro["t"] = np.round(t * 1e6)
    for i, s in enumerate(t):
        turn = at(s - 5e-5).T @ at(s + 5e-5) / 1e-4
        w, g = (turn[2, 1], turn[0, 2], turn[1, 0]), at(s).T @ [0, 0, -1.]
        chip = np.array([g[2], g[0], -g[1]]) * 1024, np.array([-w[2], -w[0], w[1]]) * 32768 / np.radians(2000)   # how an X4 mounts its chip
        gyro["v"][i] = np.round(np.concatenate(chip)) + 32768
    end = START + np.arange(FRAMES + 3) / RATE + SHUTTER / 2                     # stamped when the exposure ends
    shutter = b"".join(struct.pack("<Qd", round(e * 1e6), SHUTTER) for e in end)
    info[24] = round(end[0] * 1e6)
    records = [(1, b"".join(_field(k, v) for k, v in info.items())), (3, gyro.tobytes()), (4, shutter)]
    if iso:                                                                      # by picture, 40 of them from before the clip
        light = np.zeros(40 + FRAMES + 3, [("ms", "<u4"), ("", "V14"), ("iso", "<u2"), ("", "V28")])
        light["ms"], light["iso"] = np.round(np.arange(len(light)) * 1000 / RATE), round(iso * 5.12)
        records.append((9, light.tobytes()))
    body, index = b"", b""
    for k, data in records:
        index += struct.pack("<BBII", k, 0, len(data), len(body))
        body += data
    size = len(body) + len(index) + 78
    return body + index + struct.pack("<HI32sII32s", 0, len(index), b"", size, 3, b"8db42d694ccc418790edff439fe026bf")


def make(path, moving=True, iso=400, sound=None):
    """moving: the camera shakes. iso: the camera's notes about it, None for a clip without them. sound: a file, in place of the beep"""
    path = Path(path)
    mp4 = path.with_suffix(".mp4")
    beep = f"aevalsrc='0.5*sin(2*PI*1000*t)*between(t,{FLASH / RATE},{(FLASH + 1) / RATE})':s=48000:d={FRAMES / RATE}"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SIDE}x{SIDE}", "-r", str(2 * RATE), "-i", "-", *(["-i", str(sound)] if sound else ["-f", "lavfi", "-i", beep]),
                          "-filter_complex", "[0:v]scale=out_color_matrix=bt709:out_range=full,format=yuvj420p,split[a][b];[a]select='not(mod(n,2))',setpts=N/30/TB[f];[b]select='mod(n,2)',setpts=N/30/TB[r]",
                          "-map", "[f]", "-map", "[r]", "-map", "1:a", "-r", str(RATE), "-c:v", "libx264", "-preset", "veryfast", "-qp", "8", "-color_range", "pc", "-colorspace", "bt709", "-color_primaries", "bt709",
                          "-color_trc", "bt709", "-c:a", "aac", str(mp4)], stdin=subprocess.PIPE)
    for f in _frames(moving):
        p.stdin.write(f.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg could not write the clip")
    path.write_bytes(mp4.read_bytes() + _trailer(moving, iso))
    mp4.unlink()
    return path


def find(picture, name, near=12.):
    """Where a mark is in a stitched RGB picture: (degrees right, degrees up) from where it belongs, or None"""
    h, w = picture.shape[:2]
    lon, lat, colour = MARKS[name]
    x, y = (np.arange(w) + .5) * 360 / w - 180, 90 - (np.arange(h) + .5) * 180 / h
    dx, dy = (x - lon + 180) % 360 - 180, y - lat
    i, j = abs(dy) < near, abs(dx) * np.cos(np.radians(lat)) < near           # only the part it can be in
    picture, (dx, dy) = picture[i][:, j], np.meshgrid(dx[j], dy[i])
    k = np.clip(1 - np.linalg.norm(picture.astype(float) - colour, axis=-1) / 60, 0, 1) * (np.hypot(dx * np.cos(np.radians(lat)), dy) < near)
    return (float((dx * k).sum() / k.sum()), float((dy * k).sum() / k.sum())) if k.sum() > 20 else None
