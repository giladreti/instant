"""Steps of the SDK in a video export that need the CPU. They work on the picture in YUV, between two ffmpegs: the first renders up to the
step, the second goes on from there. (One ffmpeg that also gets something back from what it gave out stops: version 6 waits for it.)"""
import collections
import os
import subprocess
import threading

import numpy as np

# All on the CPU. step: a generator over the pictures, (rows, columns) arrays, that gives as many
OnCpu = collections.namedtuple("OnCpu", "step")

# On the GPU with numbers from the CPU. source: OpenCL with the kernels `shrink`, whose result (half the luma, 8 bits) goes to the CPU, and
# `average`, for a frame out of `frames` (odd) around it and the numbers; shape: of these, rows and columns of 4 bytes
# numbers: a generator over what `shrink` gives. It gives first what is for the frames // 2 frames before the first
OnGpu = collections.namedtuple("OnGpu", "source frames shape numbers")


def graph(d, step, size, ten, count):
    """The filters around the cut: from [y0] to the outputs of the first ffmpeg, and from the inputs of the second to [y1] and a piece of the
    picture, [more], to make formats from"""
    (w, h), gray, clock = size, "gray16le" if ten else "gray", "settb=1/25,setpts=N"
    down, up = f"hwdownload,format={gray}", f"[1:v]{clock},split[a][b];[b]crop=16:16:0:0[more];[a]hwupload"
    if isinstance(step, OnCpu):
        return [f"[y0]{down}[out]"], [f"{up}[y1]"]
    (d / "step.cl").write_text(step.source)
    cl = lambda k, i, w, h: f"program_opencl=source={d}/step.cl:kernel={k}:inputs={i}:size={w}x{h}"
    n, late = step.frames, step.frames // 2                        # program_opencl begins when every input has a frame, so late ones repeat the first
    return ([f"[y0]split[y][z];[y]{down}[out];[z]{cl('shrink', 1, w // 2, h // 2)},{down}[half]"],
            [f"{up},split={n}" + "".join(f"[now{k}]" for k in range(n)), *(f"[now{k}]loop={k}:1:0,setpts=N[late{k}]" for k in range(n)), f"[2:v]{clock},hwupload[numbers]",
             "".join(f"[late{k}]" for k in range(n)) + f"[numbers]{cl('average', n + 1, w, h * 3 // 2)},trim=start_frame={late}:end_frame={late + count},setpts=PTS-{late}[y1]"])


class Run:
    """Stands in for the Popen of a single ffmpeg.
    first: command and filters; second: the command up to its inputs, and the rest from there"""

    def __init__(self, step, first, second, size, rate, ten):
        w, h = size
        kind, form = ("<u2", "gray16le") if ten else ("u1", "gray")
        raw = lambda f, w, h, at: ["-f", "rawvideo", "-pix_fmt", f, "-s", f"{w}x{h}", "-r", str(rate), "-i", f"pipe:{at}"]
        out = lambda name, at: ["-map", f"[{name}]", "-fps_mode", "passthrough", "-flush_packets", "1", "-f", "rawvideo", f"pipe:{at}"]
        whole, self.error = raw(form, w, h * 3 // 2, 0), None
        if isinstance(step, OnCpu):
            self.first = subprocess.Popen([*first, *out("out", 1)], stdout=subprocess.PIPE)
            self.second = subprocess.Popen([*second[0], *whole, *second[1]], stdin=subprocess.PIPE)
            work = lambda: self._write(self.second.stdin, step.step(self._pictures((h * 3 // 2, w), kind)))
        else:
            (get, give), (there, here) = os.pipe(), os.pipe()
            rows, cols = step.shape
            self.first = subprocess.Popen([*first, *out("half", 1), *out("out", give)], stdout=subprocess.PIPE, pass_fds=[give])
            self.second = subprocess.Popen([*second[0], *whole, *raw("rgba", cols, rows, there), *second[1]], stdin=get, pass_fds=[there])
            for f in get, give, there:
                os.close(f)
            work = lambda: self._write(open(here, "wb"), step.numbers((a >> 8).astype(np.uint8) if ten else a for a in self._pictures((h // 2, w // 2), kind)))
        self.thread = threading.Thread(target=self._run, args=[work], daemon=True)
        self.thread.start()

    def _pictures(self, shape, kind):
        size = int(np.prod(shape)) * np.dtype(kind).itemsize
        while len(data := self.first.stdout.read(size)) == size:
            yield np.frombuffer(data, kind).reshape(shape)

    def _write(self, file, arrays):
        try:
            for a in arrays:
                file.write(np.ascontiguousarray(a).data)
                file.flush()
        finally:
            try:
                file.close()
            except BrokenPipeError:
                pass

    def _run(self, work):
        try:
            work()
        except BrokenPipeError:                        # the second stopped; its exit status says why
            self.first.kill()
        except BaseException as e:
            self.error = e
            self.kill()

    def poll(self):
        """None while pictures are wanted"""
        return self.first.poll() if self.second.poll() is None else self.second.poll()

    def wait(self, timeout=None):
        a = self.first.wait(timeout)
        self.thread.join(timeout)
        b = self.second.wait(timeout)
        if self.error:
            raise self.error
        return b or a

    def kill(self):
        self.first.kill()
        self.second.kill()
