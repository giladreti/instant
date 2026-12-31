"""Steps of the pass chain that are Python functions: a small picture leaves ffmpeg through one pipe, and what the function makes of
it comes back through another as an input of the same graph."""
import contextlib
import math
import os
import threading

import numpy as np

from . import system

CLOCK = "settb=1/25,setpts=N"


class Tap(threading.Thread):
    """One such step. function: from the picture, (h, w, 4), or (h, w, 1) if it is grey, of 8 or 16 bits as `form` (ffmpeg's pixel
    format) has it, to float32 numbers for a picture of `size`, one number in a pixel. It is called for every frame, in order; its close(), if it has one, at the end."""

    def __init__(self, path, function, seen, size, form):
        super().__init__(daemon=True)
        self.path, self.function, self.seen, self.size, self.form, self.unit, self.error = path, function, seen, size, form, 1, None
        if not system.FIFOS:
            raise ValueError("this needs pipes with names between instant and ffmpeg, which Windows does not have")
        for p in ("out", "in"):
            os.mkfifo(f"{path}.{p}")

    def graph(self, n, picture, result):
        """n: the index of the input. ffmpeg wants a frame before it opens the outputs, so a blank one goes first."""
        return [f"[{picture}]hwdownload,format={self.form}[{self.path.name}]", f"[{n}:v]trim=start_frame=1,{CLOCK},hwupload[{result}]"]

    def input(self):
        return ["-f", "rawvideo", "-pix_fmt", "grayf32le", "-s", f"{self.size[0]}x{self.size[1]}", "-r", "25", "-i", f"{self.path}.in"]

    def output(self):
        """Without threads or buffers, which would hold a frame back"""
        return ["-map", f"[{self.path.name}]", "-fps_mode", "passthrough", "-threads", "1", "-flush_packets", "1", "-f", "rawvideo", f"{self.path}.out"]

    def follow(self, process, pipe, count):
        """process: the ffmpeg, just started; pipe: what writes to its input"""
        self.process, self.pipe, self.count = process, pipe(f"{self.path}.in"), count
        self.pipe.put(np.zeros(self.size, "<f4").tobytes())
        self.start()

    def run(self):
        shape = (*self.seen[::-1], 1 if self.form.startswith("gray") else 4)
        kind = np.dtype("<u2" if "16" in self.form or "64" in self.form else "u1")
        size = math.prod(shape) * kind.itemsize
        try:
            with open(f"{self.path}.out", "rb") as f:
                for _ in range(self.count):
                    if len(data := f.read(size)) < size:
                        break
                    self.pipe.put(np.asarray(self.function(np.frombuffer(data, kind).reshape(shape) // self.unit), "<f4").tobytes())
        except Exception as e:
            self.error = e
            self.process.kill()
        self.pipe.put(None)

    def close(self):
        for end, how in (("out", os.O_WRONLY), ("in", os.O_RDONLY)):       # a thread that still waits for ffmpeg to open its pipe
            with contextlib.suppress(OSError):
                os.close(os.open(f"{self.path}.{end}", how | os.O_NONBLOCK))
        getattr(self.function, "close", lambda: None)()
