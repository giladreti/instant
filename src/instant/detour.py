"""Steps of the SDK in a video export that need the CPU. They work on the picture in YUV, between two ffmpegs: the first renders up to the
step, the second goes on from there; with two steps there is a third. (One ffmpeg that also gets something back from what it gave out stops: version 6 waits for it.)"""
import collections
import contextlib
import fcntl
import os
import subprocess
import threading

import numpy as np

from . import programs

# All on the CPU. step: a generator over the pictures, (rows, columns) arrays, that gives as many
OnCpu = collections.namedtuple("OnCpu", "step")

# On the GPU with numbers from the CPU. source: OpenCL with the kernels `shrink`, whose result (half the luma, 8 bits) goes to the CPU, and
# `average`, for a frame out of `frames` (odd) around it and the numbers; shape: of these, rows and columns of 4 bytes
# defines: what the source begins with, if own.cl has kernels for the same
# numbers: a generator over what `shrink` gives. It gives first what is for the frames // 2 frames before the first
OnGpu = collections.namedtuple("OnGpu", "source frames shape numbers defines", defaults=[None])


def graphs(d, steps, size, ten, count):
    """The filters around the cuts: from [y0] to the outputs of the first ffmpeg; all those of the ffmpegs between two steps; and from the inputs
    of the last to [y1] and a piece of the picture, [more], to make formats from"""
    ends, begins = zip(*(_graph(d, s, size, ten, count) for s in steps))
    return ends[0], [[*b, "[more]nullsink", "[y1]null[y0]", *e] for b, e in zip(begins, ends[1:])], begins[-1]


def _graph(d, step, size, ten, count):
    (w, h), gray, clock = size, "gray16le" if ten else "gray", "settb=1/25,setpts=N"
    down, up = f"hwdownload,format={gray}", f"[1:v]{clock},split[a][b];[b]crop=16:16:0:0[more];[a]hwupload"
    if isinstance(step, OnCpu):
        return [f"[y0]{down}[out]"], [f"{up}[y1]"]
    program = programs.file(d, "step", step.source)
    cl = lambda k, i, w, h: f"program_opencl=source={program}:kernel={k}:inputs={i}:size={w}x{h}"
    n, late = step.frames, step.frames // 2                        # program_opencl begins when every input has a frame, so late ones repeat the first
    return ([f"[y0]split[y][z];[y]{down}[out];[z]{cl('shrink', 1, w // 2, h // 2)},{down}[half]"],
            [f"{up},split={n}" + "".join(f"[now{k}]" for k in range(n)), *(f"[now{k}]loop={k}:1:0,setpts=N[late{k}]" for k in range(n)), f"[2:v]{clock},hwupload[numbers]",
             "".join(f"[late{k}]" for k in range(n)) + f"[numbers]{cl('average', n + 1, w, h * 3 // 2)},trim=start_frame={late}:end_frame={late + count},setpts=N[y1]"])


class Apart:
    """Stands in for the Popen of a single ffmpeg, but the encoder has one of its own: version 6 does nothing else while it encodes a picture.
    first: command and filters, up to [out]; coder: the command that reads its pictures from pipe:0"""

    def __init__(self, first, coder, pass_fds=(), **pipes):
        get, give = os.pipe()
        with contextlib.suppress(OSError):                         # no more than so much for one user
            fcntl.fcntl(give, fcntl.F_SETPIPE_SZ, 1 << 20)
        self.first = subprocess.Popen([*first, "-map", "[out]", "-fps_mode", "passthrough", "-avioflags", "direct", "-f", "rawvideo", f"pipe:{give}"], pass_fds=[give, *pass_fds], **pipes)
        self.second = subprocess.Popen(coder, stdin=get)
        os.close(get)
        os.close(give)
        self.stdin, self.pids = self.first.stdin, [self.first.pid, self.second.pid]

    def poll(self):
        """None while pictures are wanted"""
        return self.first.poll() if self.second.poll() is None else self.second.poll()

    def wait(self, timeout=None):
        a, b = self.first.wait(timeout), self.second.wait(timeout)
        return b or a

    def kill(self):
        self.first.kill()
        self.second.kill()


class Run:
    """Stands in for the Popen of a single ffmpeg.
    first: command and filters; between: the filters of the ffmpegs between two steps; last: the command up to its inputs, the rest from there, and that of the encoder"""

    def __init__(self, steps, first, between, last, size, rate, ten, **pipes):
        w, h = size
        step, *steps = steps
        kind, form = ("<u2", "gray16le") if ten else ("u1", "gray")
        raw = lambda f, w, h, at: ["-f", "rawvideo", "-pix_fmt", f, "-s", f"{w}x{h}", "-r", str(rate), "-i", f"pipe:{at}"]
        out = lambda name, at: ["-map", f"[{name}]", "-fps_mode", "passthrough", "-enc_time_base", "1:25", "-flush_packets", "1", "-f", "rawvideo", f"pipe:{at}"]
        whole, self.error = raw(form, w, h * 3 // 2, 0), None

        def second(inputs, **pipes):
            if steps:
                return Run(steps, [*last[0], *inputs, "-filter_complex", ";".join(between[0])], between[1:], last, size, rate, ten, **pipes)
            return Apart([*last[0], *inputs, *last[1]], last[2], **pipes)
        if isinstance(step, OnCpu):
            self.first = subprocess.Popen([*first, *out("out", 1)], stdout=subprocess.PIPE, **pipes)
            self.second = second(whole, stdin=subprocess.PIPE)
            work = lambda: self._write(self.second.stdin, step.step(self._pictures((h * 3 // 2, w), kind)))
        else:
            (get, give), (there, here) = os.pipe(), os.pipe()
            rows, cols = step.shape
            self.first = subprocess.Popen([*first, *out("half", 1), *out("out", give)], stdout=subprocess.PIPE, pass_fds=[give, *pipes.pop("pass_fds", [])], **pipes)
            self.second = second([*whole, *raw("rgba", cols, rows, there)], stdin=get, pass_fds=[there])
            for f in get, give, there:
                os.close(f)
            work = lambda: self._write(open(here, "wb"), step.numbers((a >> 8).astype(np.uint8) if ten else a for a in self._pictures((h // 2, w // 2), kind)))
        self.stdin = self.first.stdin
        self.pids = [self.first.pid, *self.second.pids]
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
