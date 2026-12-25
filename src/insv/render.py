"""Template stitch of a clip through ffmpeg: the maps are computed here, the pixels in one program_opencl kernel."""
import collections
import itertools
import json
import multiprocessing
import os
import queue
import subprocess
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import alpha, color, flowstate, lens, mask, mesh, meta

F = np.float32
MAP = 200, 100
KERNELS = Path(__file__).parent / "kernels"
BOTTOM = {"X5": 15., "X6": 15.}                # wider seam at the nadir, degrees


def kernels():
    return "".join((KERNELS / n).read_text() for n in ("mesa.cl", "stitch.cl"))


def params(size, cells, rotation, colour, box, map_size, src):
    """The kernel's `params` image, float32 (9, width)"""
    w, h = size
    p = np.zeros((9, max(w, h, 39)), F)
    p[:4, :w], p[4:8, :h] = mesh.axis(w, cells[0]).T, mesh.axis(h, cells[1]).T
    p[8, :39] = np.concatenate([np.ravel(rotation), colour, box, map_size, src])
    return p


def maps(uv, weight):
    """The kernel's `maps` image: the four planes of the lens map and the left lens's weight, stacked"""
    return np.concatenate([*np.moveaxis(uv, -1, 0), weight]).astype(F)


@dataclass
class Clip:
    path: Path
    meta: dict
    camera: str
    size: tuple        # of one lens's track
    rate: str
    full_range: bool
    pix_fmt: str
    frames: int

    @property
    def ten_bit(self):
        return "10" in self.pix_fmt

    @classmethod
    def open(cls, path):
        m = meta.read(path)
        s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_streams", "-of", "json", str(path)],
                                      capture_output=True, text=True, check=True).stdout)["streams"]
        if len(s) < 2:
            raise NotImplementedError("both lenses in one video track")
        v = s[0]
        return cls(Path(path), m, meta.camera(m), (v["width"], v["height"]), v["r_frame_rate"], v.get("color_range") == "pc" or v["pix_fmt"].startswith("yuvj"),
                   v["pix_fmt"], int(v.get("nb_frames", 0)))


class Template:
    """The kernel's inputs, frame by frame, for a template stitch. Without FlowState every frame has the same ones."""

    def __init__(self, clip, size, stabilise=True):
        self.lenses = L = lens.parse(meta.offset(clip.meta))
        sw, sh = clip.size
        self.src, self.size = clip.size, size
        self.cells = (200, 100) if max(2 * sw, sh) > 5759 else (100, 50)
        self.box = [int(2 * sw / size[0]), int(sh / size[1])]
        self.colour = color.matrix(clip.full_range, clip.ten_bit)
        self.bottom = BOTTOM.get(clip.camera, 0.)
        self.uv = [lens.lens_map(l, i == 0, MAP, clip.size) for i, l in enumerate(L)]
        self.masks = mask.masks(L, clip.camera, self.uv)          # made once, from the unstabilised maps
        self.stabiliser = flowstate.Stabiliser(clip.path, clip.meta, L, clip.size, MAP) if stabilise else None

    def frame(self, n):
        """(params, maps)"""
        if self.stabiliser:
            uv, rotation = self.stabiliser.frame(n)
            table = flowstate.merge(*uv)
        else:
            uv, rotation = self.uv, np.eye(4)
            table = lens.merge(*uv, self.src[0])
        weight = alpha.weights(self.lenses, uv, self.masks, MAP, bottom=self.bottom)
        return params(self.size, self.cells, rotation, self.colour, self.box, MAP, self.src), maps(table, weight)


_worker = None


def _start(*a):
    global _worker
    _worker = Template(*a)


def _tables(n):
    return [a.astype("<f4").tobytes() for a in _worker.frame(n)]


class _Pipe(threading.Thread):
    """Writes one of ffmpeg's inputs. Each has its own thread: ffmpeg reads from the first before it opens the second."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.queue, self.broken = path, queue.Queue(64), False
        self.start()

    def run(self):
        try:
            with open(self.path, "wb", buffering=0) as f:
                while (data := self.queue.get()) is not None:
                    f.write(data)
        except BrokenPipeError:       # ffmpeg stopped; its exit status says why
            self.broken = True

    def put(self, data):
        while not self.broken:
            try:
                return self.queue.put(data, timeout=.2)
            except queue.Full:
                pass


def _window(pool, first, count, ahead):
    """pool.map without computing further ahead of ffmpeg than `ahead` frames"""
    waiting = collections.deque()
    for n in range(first, first + count):
        waiting.append(pool.submit(_tables, n))
        if len(waiting) >= ahead:
            yield waiting.popleft().result()
    while waiting:
        yield waiting.popleft().result()


def _seek(clip, frame):
    """Half a frame early, so rounding cannot skip the one wanted. ffmpeg decodes from the keyframe before it."""
    return ["-ss", f"{float((frame - Fraction(1, 2)) / Fraction(clip.rate)):.6f}"] if frame else []


def _raw(path, shape):
    return ["-f", "rawvideo", "-pix_fmt", "grayf32le", "-s", f"{shape[1]}x{shape[0]}", "-r", "25", "-i", str(path)]


def frames(clip, size, out, start=0, count=None, options=(), stabilise=True, workers=None):
    """Render `count` frames from frame `start` to `out`, an ffmpeg output such as frames/%05d.png"""
    w, h = size
    left = clip.frames - start
    count = left if count is None else min(count, left)
    if count < 1:
        raise ValueError(f"the clip has {clip.frames} frames")
    _start(clip, size, stabilise)                                  # workers are forked from here and share it
    first = _worker.frame(start)
    workers = workers or min(count, max(1, (os.cpu_count() or 2) - 2))
    with tempfile.TemporaryDirectory(prefix="insv-") as d:
        d = Path(d)
        (d / "stitch.cl").write_text(kernels())
        pipes = d / "params", d / "maps"
        if stabilise:
            for p in pipes:
                os.mkfifo(p)
        else:
            for p, a in zip(pipes, first):
                a.astype("<f4").tofile(p)
        # Only 16 bit grey can be uploaded; the SDK stores 10 bit samples there as they are, so widen and shift back.
        gray, raw = ("gray16le", "format=yuv420p16le," + "lutyuv=" + ":".join(f"{c}=floor(val/64)" for c in "yuv") + ",") if clip.ten_bit else ("gray", "")
        # Frames are paired by number, so every input gets the same clock.
        # The format is pinned so that ffmpeg cannot choose to take the picture through RGB.
        clock = "settb=1/25,setpts=N"
        g = []
        for name, track in (("l", 1), ("r", 0)):      # the left lens is the second track
            sel = f"[0:v:{track}]trim=end_frame={count},{clock},format={clip.pix_fmt}"
            g.append(sel + (",split[m0][l0];[m0]crop=16:16:0:0,format=rgba,hwupload[main];[l0]" if name == "l" else ",") + f"{raw}extractplanes=y+u+v[{name}ya][{name}ua][{name}va]")
            g += [f"[{name}{p}a]format={gray},hwupload[{name}{p}]" for p in "yuv"]
        g += [f"[1:v]{clock},hwupload[params]", f"[2:v]{clock},hwupload[maps]"]
        g.append(f"[main][params][maps][ly][lu][lv][ry][ru][rv]program_opencl=source={d}/stitch.cl:kernel=stitch:inputs=9:size={w}x{h},hwdownload,format=rgba[out]")
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", *_seek(clip, start), "-i", str(clip.path),
               *_raw(pipes[0], first[0].shape), *_raw(pipes[1], first[1].shape),
               "-filter_complex", ";".join(g), "-map", "[out]", "-fps_mode", "passthrough", *options, str(out)]
        if not stabilise:
            subprocess.run(cmd, check=True)
            return
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
            jobs = _window(pool, start, count, 3 * workers)
            head = next(jobs)                                      # forks the workers before there is a thread
            p = subprocess.Popen(cmd)
            try:
                feeds = [_Pipe(f) for f in pipes]
                for tables in itertools.chain([head], jobs):
                    if p.poll() is not None:
                        break
                    for f, t in zip(feeds, tables):
                        f.put(t)
                for f in feeds:
                    f.put(None)
                code = p.wait()
                for f in feeds:
                    if f.is_alive() and not f.broken:                  # still waiting for a reader: be one for a moment
                        f.broken = True
                        os.close(os.open(f.path, os.O_RDONLY | os.O_NONBLOCK))
                    f.join(5)
            finally:
                if p.poll() is None:                               # interrupted
                    p.kill()
                    p.wait()
            if code:
                raise subprocess.CalledProcessError(code, "ffmpeg")
