"""The picture work of a video export in our own process: the same kernels that ffmpeg would run, through pyopencl, on memory that the processor
and the graphics chip share. ffmpeg only decodes and encodes. See docs/speed.md"""
import collections
import contextlib
import ctypes
import gc
import mmap
import os
import queue
import struct
import subprocess
import sys
import threading
import time
import warnings
import weakref

import numpy as np

from . import decoder, programs, system

UNDER_WAY = 3                                  # pictures on the chip, or finished and waiting for the encoder
LIMIT = 60                                     # seconds for a picture; one takes a tenth of a second
STEP = .001
OTHERWISE = "; INSTANT_STITCH=ffmpeg stitches another way" if system.FIFOS else "; try again, or name another chip with INSTANT_DEVICE (instant doctor lists them)"
FORMS = {"gray": ("R", "UNORM_INT8", 1), "gray16le": ("R", "UNORM_INT16", 2), "grayf32le": ("R", "FLOAT", 4), "rgba": ("RGBA", "UNORM_INT8", 4), "rgba64le": ("RGBA", "UNORM_INT16", 8),
         "ya8": ("RG", "UNORM_INT8", 2), "ya16le": ("RG", "UNORM_INT16", 4), "rgbaf32le": ("RGBA", "FLOAT", 16)}     # by ffmpeg's names

# One kernel, called as ffmpeg's program_opencl does. text: the program; inputs, output: names of pictures; form: of the output, by default that of the first input
# Those of own.cl have for `output` a tuple of (name, form, size) and for `size` that of the work, and take only pictures and memory. A name with = in front is a block of memory:
# =params, =maps and =numbers as they are, =half and =out for the results, whose `size` is as that of a picture
Step = collections.namedtuple("Step", "text kernel inputs output size form", defaults=[None])
AHEAD = 2                                      # pictures that the first part of the work is further than the second needs, while the processor reckons


class Lacks(Exception):
    """Why it cannot be done here; ffmpeg can perhaps"""


class Feed:
    """What the stitch waits for: a queue that no longer takes anything, and keeps nobody waiting, once it is released"""

    def __init__(self, size=0):
        self.queue, self.broken, self.error = queue.Queue(size), False, None

    def start(self):
        pass

    def put(self, data):
        while not self.broken:
            try:
                return self.queue.put(data, timeout=.2)
            except queue.Full:
                pass

    def get(self):
        """None at the end"""
        while not self.broken:
            with contextlib.suppress(queue.Empty):
                return self.queue.get(timeout=.2)

    def follow(self, pictures, process):
        """Puts all planes of the pictures, for as long as they are wanted"""
        try:
            for planes in pictures:
                if self.broken:
                    break
                for plane in planes:
                    self.put(plane)
                del planes, plane              # their memory is wanted for the next
        except Exception as e:
            self.error = e
            process.kill()
        finally:
            pictures.close()
            self.put(None)

    def release(self):
        self.broken = True
        self.queue.mutex.acquire(timeout=.5)   # a Ctrl-C at the wrong moment leaves it locked, and who waits for it would never see the above
        self.queue.mutex.release()


def wanted():
    """Whether to try: INSTANT_STITCH is auto, own (an error if it cannot be) or ffmpeg"""
    how = os.environ.get("INSTANT_STITCH", "auto")
    if how not in ("auto", "own", "ffmpeg"):
        raise ValueError("INSTANT_STITCH must be auto, own or ffmpeg")
    if how == "ffmpeg" and not system.FIFOS:
        raise ValueError("INSTANT_STITCH=ffmpeg is not for Windows")
    return how != "ffmpeg"


def left(why):
    """Says so if somebody insists"""
    if os.environ.get("INSTANT_STITCH") == "own":
        raise ValueError(f"no stitch in our own process: {why}")


# A forked process must not tidy up what is left of an export here: it would give the driver's pictures back through the same file, and take them from this process, or the driver
# ends it. The collector is off during the fork, as Python's threading, which comes before us in the child, can set it off
if hasattr(os, "register_at_fork"):
    os.register_at_fork(before=gc.disable, after_in_parent=gc.enable, after_in_child=lambda: (gc.freeze(), gc.enable()))


def start(*a, **k):
    """A Run, or None if ffmpeg has to do it. Only when the workers have been forked: what a driver holds does not survive that"""
    try:
        import pyopencl as cl
        found, why = devices(cl) or [None], []
    except (ImportError, Lacks) as e:
        found, why = [], [str(e)]
    for device in found:
        try:
            run = Run(*a, **k, device=device)
        except Lacks as e:
            why.append(f"{device.name.strip()}: {e}" if device and len(found) > 1 else str(e))
            continue
        if why:
            print(f"instant: {device.name.strip()} draws the pictures, because of {'; '.join(why)}", file=sys.stderr, flush=True)
        return run
    why = "; ".join(why)
    left(why)
    if not system.FIFOS:                       # ffmpeg cannot help there
        raise ValueError(f"the pictures cannot be drawn on this computer: {why}. `instant doctor` says what to do")
    print(f"instant: ffmpeg stitches, which is slower: {why}", file=sys.stderr, flush=True)


class Taker:
    """In place of an encoder: take(pictures) gets the finished pictures, arrays of bytes. For Run it is the coder and its process at once"""

    def __init__(self, take):
        self.take, self.over, self.code, self.pid = take, threading.Event(), None, os.getpid()

    def begin(self, pipe):
        return self

    def write(self, pipe, pictures, run=None):
        self.take(pictures)
        self.end(0)

    def end(self, code):
        if self.code is None:
            self.code = code
        self.over.set()

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        while self.poll() is None:
            self.over.wait(.2)
        return self.code

    def kill(self):
        self.end(-9)


def one(picture, steps, tables=()):
    """[a single picture, uint8 RGBA (h, w, 4), after these steps from `in` to `out`], or None as `start`. tables: as for Run"""
    made = []
    if run := start([(("in",), picture.shape[:2])], "rgba", tables, steps, 1, Taker(lambda pictures: made.extend(np.array(p) for p in pictures)), False):
        run.pictures.put(np.ascontiguousarray(picture))
        run.wait()
        return made


def load():
    """What the first Run needs, before it is known what that will be"""
    if wanted():
        with contextlib.suppress(ImportError):
            import pyopencl as cl
            with contextlib.suppress(cl.Error, Lacks):
                _device(cl)


def exact(cl, device):
    """Goes before a program. native_* are the instructions that the SDK gets on Intel's graphics chips, good to the last bits; other drivers may make them as rough as they like. Intel's
    own for the processor is off by 5e-5 in 1 / x, which moved pixels by a third of a point, near the poles by more. So there the exact ones take their place"""
    if device.type & cl.device_type.GPU and device.vendor_id == 0x8086:
        return ""
    return "#define native_recip(x) (1.0f / (x))\n" + "".join(f"#define native_{n} {n}\n" for n in ("rsqrt", "sqrt", "sin", "cos", "exp2", "log2")) + "#line 1\n"


def devices(cl):
    """What OpenCL can draw with, the best first: graphics chips with memory of their own, then those that share the processor's, then the processor itself, slow but right. INSTANT_DEVICE: a part of the
    name of the only one to take"""
    try:
        found = [d for p in cl.get_platforms() for d in p.get_devices()]
    except cl.Error:                           # that is how it says that there is no driver
        found = []
    if name := os.environ.get("INSTANT_DEVICE", "").strip().lower():
        found = [d for d in found if name in d.name.lower()]
        if not found:
            raise Lacks(f"no graphics chip has a name with {name} in it, as INSTANT_DEVICE wants")
    kind = lambda d: 3 if "OpenCLOn12" in d.platform.name else 2 if not d.type & cl.device_type.GPU else 1 if d.host_unified_memory else 0          # OpenCLOn12: Microsoft's, on top of the others
    first = "" if name else kept()
    return sorted((d for d in found if d.available and d.image_support), key=lambda d: (d.name.strip() != first, kind(d), -d.global_mem_size))


def _choice():
    return programs.home().with_name("device.txt")


def kept():
    """The name of the device that `instant doctor` found better than the one that would be first, or ''"""
    try:
        return _choice().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def keep(name):
    _choice().parent.mkdir(parents=True, exist_ok=True)
    _choice().write_text(name, encoding="utf-8")


def _device(cl):
    if not (found := devices(cl)):
        raise Lacks("no graphics chip with an OpenCL driver")
    return found[0]


class Memory:
    """Blocks for both. The processor has a block until `lend` and again when the event is over that `back` gives.
    A block is free again when nobody holds the array that `array` gave, or a part of it."""

    def __init__(self, cl, context, line):
        self.cl, self.context, self.line = cl, context, line
        self.free, self.known, self.made = collections.defaultdict(collections.deque), {}, 0

    def array(self, size):
        """size bytes"""
        try:
            at = self.free[size].pop()
        except IndexError:
            at = self._make(size)
        a = np.frombuffer(self.known[at][0], np.uint8, size)
        weakref.finalize(a, self.free[size].append, at).atexit = False
        return a

    def _make(self, size):
        cl, pages = self.cl, mmap.mmap(-1, -(-size // 4096) * 4096)
        if hasattr(mmap, "MADV_DONTFORK"):
            pages.madvise(mmap.MADV_DONTFORK)
        flags = cl.mem_flags.READ_WRITE | cl.mem_flags.USE_HOST_PTR
        whole = np.frombuffer(pages, np.uint8)
        at = whole.ctypes.data
        self.known[at] = [pages, cl.Buffer(self.context, flags, hostbuf=whole), None]
        self.made += len(pages)
        self.back(at)
        return at

    def address(self, a):
        """Of an array that begins with a block, None for others"""
        at = a.__array_interface__["data"][0]
        return at if at in self.known else None

    def lend(self, at, line=None):
        """The block's buffer, for commands of the graphics chip. line: another queue, for this and `back`"""
        block = self.known[at]
        block[2].release(line or self.line)
        return block[1]

    def back(self, at, line=None):
        cl, block = self.cl, self.known[at]
        a, event = cl.enqueue_map_buffer(line or self.line, block[1], cl.map_flags.READ | cl.map_flags.WRITE, 0, (len(block[0]),), np.uint8, is_blocking=False)
        block[2] = a.base
        return event


def _resets():
    """How often the kernel had to stop work of this process on Intel's graphics chip because it hung: pictures may be wrong then"""
    n = 0
    if system.WINDOWS:
        return n
    import fcntl
    for f in os.listdir("/proc/self/fd"):
        with contextlib.suppress(OSError):
            if not os.readlink(f"/proc/self/fd/{f}").startswith("/dev/dri/renderD"):
                continue
            for context in range(1, 65):
                n += struct.unpack("6I", fcntl.ioctl(int(f), 0xC0186472, struct.pack("6I", context, 0, 0, 0, 0, 0)))[3]          # DRM_IOCTL_I915_GET_RESET_STATS: batch_active
    return n


class Run:
    """Stands in for the Popen of a single ffmpeg, like detour.Apart: `pictures` takes the decoded planes, `tables` the stitch's, and `coder`, the command of an ffmpeg, reads the results from pipe:0; or it is an export.Direct or export.Part.
    planes: (names, (rows, columns)) of what each decoded plane has for the two lenses; tables: [(name, array)], used for all pictures if nothing `moves`
    steps: up to the picture `out`, a grey one with the bytes for the encoder; ahead: how many planes may wait, 0 for any number
    cut: a detour.OnGpu between the steps, which are two lists then: the first ends with the picture `half`, which goes to the processor. In the second,
    `numbers` is what comes back, and an input (name, n) is a picture of the first part, n frames later
    decode: whether to have a `decoder`, if there can be one; device: one of `devices`"""

    def __init__(self, planes, form, tables, steps, count, coder, moves=True, ahead=0, cut=None, decode=False, device=None):
        try:
            import pyopencl as cl
        except ImportError as e:
            raise Lacks(e) from e
        self.cl, self.count, self.error, self.over, self.last = cl, count, None, threading.Event(), []
        self.planes, self.still = planes, None if moves else [a for _, a in tables]
        try:
            device = device or _device(cl)
            self.display = self.decoder = None
            if decode:
                with contextlib.suppress(decoder.Lacks):
                    display = decoder.display()
                    self.context, self.display = display.context(cl, device), display
            if not self.display:
                self.context = cl.Context([device])
            self.line = cl.CommandQueue(self.context)
            self.memory = Memory(cl, self.context, self.line)
            if self.display:
                with contextlib.suppress(decoder.Lacks):
                    self.decoder = decoder.Decoder(cl, self.context, self.display, self.memory, self._wait)
            self.cut, self.lag = cut, cut.frames // 2 + AHEAD if cut else 0
            self._prepare(form, tables, steps if cut else [steps])
            self.resets = _resets()
        except cl.Error as e:
            raise Lacks(str(e).strip().split("\n")[0]) from e
        self.pictures, self.tables, self.done = Feed(ahead), [Feed(1) for _ in tables] if moves else [], Feed()
        self.halves, self.numbers = Feed(), Feed()
        self.places = threading.Semaphore(UNDER_WAY)
        get, give = os.pipe()
        system.widen(give)
        self.direct = None if isinstance(coder, list) else coder
        self.coder = subprocess.Popen(coder, stdin=get) if isinstance(coder, list) else coder.begin(get)
        os.close(get)
        self.stdin, self.pids = None, [self.coder.pid]
        self.threads = [threading.Thread(target=self._guarded, args=a, daemon=True) for a in ((self._stitch,), (self._give, give), *[(self._reckon,)] * bool(cut))]
        for t in self.threads:
            t.start()

    def _prepare(self, form, tables, parts):
        """Compiles, and makes the pictures between the kernels. All frames use the same ones, as the chip does one command after another, except those that other frames want, too"""
        cl, self.images, programs, spare, self.blocks = self.cl, {}, {}, collections.defaultdict(list), {}
        steps = sum(parts, [])
        used = {i[0] if isinstance(i, tuple) else i for s in steps for i in s.inputs}
        whole = lambda n, form, size: [self._image(n, form, size)] if n in used else []
        self.uploads = [[[self._image(n, form, (w, h)) for names, (h, w) in self.planes for n in names], *(whole(n, "grayf32le", a.shape[::-1]) for n, a in tables)],
                        [whole("numbers", "rgba", self.cut.shape[::-1])] if self.cut else []]
        self.names = [["", *(f"={n}" for n, _ in tables)], ["=numbers"]]
        given = set(self.images)
        self.rings = {i[0]: [] for s in steps for i in s.inputs if isinstance(i, tuple)}
        away = lambda name: [i[1] for s in steps for i in s.inputs if isinstance(i, tuple) and i[0] == name]
        last = {name: k for k, s in enumerate(steps) for name in s.inputs}
        done = []
        for k, s in enumerate(steps):
            ours = isinstance(s.output, tuple)
            outputs = s.output if ours else [(s.output, s.form or self.images[s.inputs[0][0] if isinstance(s.inputs[0], tuple) else s.inputs[0]][1], s.size)]
            for name, form, size in outputs:
                if name.startswith("="):
                    self.blocks[name] = form, size
                elif name in self.rings:
                    self.rings[name] = [self._image(name, form, size)[0] for _ in range(self.cut.frames + AHEAD if max(away(name)) > 0 else 1 - min(away(name)))]
                elif spare[form, size]:
                    self.images[name] = spare[form, size].pop()
                else:
                    self._image(name, form, size)
            if s.text not in programs:
                with warnings.catch_warnings():            # some drivers talk while they build
                    warnings.simplefilter("ignore", cl.CompilerWarning)
                    programs[s.text] = cl.Program(self.context, exact(cl, self.line.device) + s.text).build()
            kernel, names = cl.Kernel(programs[s.text], s.kernel), [*(o[0] for o in outputs), *([] if ours else [None]), *s.inputs]
            some = any(isinstance(i, tuple) or i and (i in self.rings or i.startswith("=")) for i in names)
            if not some:
                self._set(kernel, names, 0)
            done.append((kernel, s.size, names if some else None))
            for i in {*s.inputs} - given:
                if last[i] == k and i in self.images and i not in self.rings:
                    spare[self.images[i][1], self.images[i][2]].append(self.images[i])
        self.kernels = [done[:len(parts[0])], done[len(parts[0]):]]

    def _set(self, kernel, names, n, lent=None):
        """The pictures for frame n. Before the first and after the last there are only these again"""
        def one(name):
            if name is None:
                return np.uint32(0)                                # ffmpeg gives the frame's number here; none of our kernels looks at it
            name, away = name if isinstance(name, tuple) else (name, 0)
            if name.startswith("="):
                return lent[name]
            ring = self.rings.get(name)
            return ring[min(max(n + away, 0), self.count - 1) % len(ring)] if ring else self.images[name][0]
        kernel.set_args(*map(one, names))

    def _image(self, name, form, size):
        cl, (order, kind, _) = self.cl, FORMS[form]
        if size[0] > self.context.devices[0].image2d_max_width or size[1] > self.context.devices[0].image2d_max_height:
            raise Lacks(f"the graphics chip has no pictures of {size[0]}x{size[1]}")
        im = cl.create_image(self.context, cl.mem_flags.READ_WRITE, cl.ImageFormat(getattr(cl.channel_order, order), getattr(cl.channel_type, kind)), shape=tuple(size))
        self.images[name] = im, form, tuple(size)
        return self.images[name]

    def room(self, size):
        """Memory for a decoded picture, which then need not be copied"""
        return self.memory.array(size)

    def _guarded(self, work, *a):
        try:
            work(*a)
        except BrokenPipeError:                                    # the encoder stopped; its exit status says why
            self.release()
        except BaseException as e:
            self.error = self.error or e
            self.kill()

    def _picture(self):
        """The next decoded picture as one array"""
        planes = [self.pictures.get() for _ in self.planes]
        if any(p is None for p in planes):
            return None
        at, whole = self.memory.address(planes[0]), sum(p.nbytes for p in planes)
        for p in planes:
            if at is None or p.ctypes.data != at or not p.flags.c_contiguous:
                break
            at += p.nbytes
        else:
            return planes
        a, at = self.memory.array(whole), 0
        for p in planes:
            a[at:at + p.nbytes].view(p.dtype).reshape(p.shape)[:] = p
            at += p.nbytes
        return [a]

    def _table(self, data):
        data = np.frombuffer(data, np.uint8) if isinstance(data, bytes) else np.ascontiguousarray(data).view(np.uint8).ravel()
        a = self.memory.array(data.size)
        a[:] = data
        return a

    def _do(self, part, n, sent, want):
        """Has the chip upload the arrays `sent`, run the kernels of a part for frame n and copy the picture `want` to an array. (events, this array, those)"""
        cl, line, memory = self.cl, self.line, self.memory
        lent = {}
        for a, name, images in zip(sent, self.names[part], self.uploads[part]):
            at, buffer = 0, memory.lend(memory.address(a))
            lent[name] = buffer
            for im, form, (w, h) in images:
                cl.enqueue_copy(line, im, buffer, offset=at, origin=(0, 0), region=(w, h))
                at += w * h * FORMS[form][2]
        form, (w, h) = self.blocks.get(f"={want}") or self.images[want][1:]
        out = memory.array(w * h * FORMS[form][2])
        lent[f"={want}"] = memory.lend(memory.address(out))
        for kernel, size, names in self.kernels[part]:
            if names:
                self._set(kernel, names, n, lent)
            events = [cl.enqueue_nd_range_kernel(line, kernel, size, None)]
        if f"={want}" not in self.blocks:
            events = [cl.enqueue_copy(line, lent[f"={want}"], self.images[want][0], offset=0, origin=(0, 0), region=(w, h))]
        events += [memory.back(memory.address(a)) for a in (*sent, out)]
        line.flush()
        self.last = events
        return events, out, sent

    def _stitch(self):
        for n in range(self.count + self.lag):
            if n < self.count:
                tables = [f.get() for f in self.tables] if self.still is None else self.still
                picture = self._picture()
                if picture is None or any(t is None for t in tables):
                    break
                sent = [picture[0], *map(self._table, tables)]
                if self.cut:
                    self.halves.put(self._do(0, n, sent, "half"))
                if n == self.count - 1:
                    self.halves.put(None)
            if self.cut and n >= self.lag:
                if (numbers := self.numbers.get()) is None:
                    break
                sent = [self._table(numbers)]
            if n >= self.lag:
                while not self.places.acquire(timeout=.2):
                    if self.over.is_set():
                        return
                self.done.put(self._do(len(self.kernels[1]) and 1, n - self.lag, sent, "out"))
            picture = sent = tables = None
        self.halves.put(None)
        self.done.put(None)

    def _reckon(self):
        """The processor's part of the cut"""
        form, (w, h) = self.blocks.get("=half") or self.images["half"][1:]

        def halves():
            while item := self.halves.get():
                events, half, _ = item
                if not self._wait(events):
                    return
                half = half.view("<u2").reshape(h, w) >> 8 if form == "gray16le" else half.reshape(h, w)
                half = half.astype(np.uint8, copy=False)
                half.flags.writeable = False
                del item, events, _
                yield half
        for k, numbers in enumerate(self.cut.numbers(halves())):
            if k >= self.cut.frames // 2:                          # what ffmpeg wants to have before the first
                self.numbers.put(numbers)
        self.numbers.put(None)

    def _wait(self, events):
        """Not cl.wait_for_events: that would never come back from a chip that hangs"""
        checks, limit = 0, LIMIT if self.line.device.type & 4 else 10 * LIMIT         # 4: a GPU. A slow processor may need a minute
        for e in events:
            while state := e.command_execution_status:             # 0 is done
                if state < 0:
                    raise RuntimeError(f"the graphics chip failed (OpenCL's error {state}){OTHERWISE}")
                if self.over.is_set():
                    return False
                checks += 1
                if checks * STEP > limit:
                    raise TimeoutError(f"the graphics chip has not finished a picture in {limit} s{OTHERWISE}")
                time.sleep(STEP)
        return True

    def _results(self):
        """The finished pictures. One is gone when the next is wanted"""
        while item := self.done.get():
            events, out, _ = item
            if not self._wait(events):
                return
            if _resets() != self.resets:
                raise RuntimeError(f"the graphics chip hung and lost a picture{OTHERWISE}")
            yield out
            del item, events, out, _
            self.places.release()

    def _give(self, pipe):
        try:
            if self.direct:
                return self.direct.write(pipe, self._results(), self)
            for out in self._results():
                left = memoryview(out)
                while left:
                    left = left[system.write(pipe, left):]
                del out, left
        finally:
            os.close(pipe)

    def poll(self):
        """None while pictures are wanted"""
        return self.coder.poll()

    def wait(self, timeout=None):
        code = self.coder.wait(timeout)
        self.close()
        if self.error:
            raise self.error
        return code

    def release(self):
        self.over.set()
        for f in (self.pictures, *self.tables, self.done, self.halves, self.numbers):
            f.release()

    def kill(self):
        self.coder.kill()
        self.release()

    def close(self):
        """Hands everything back"""
        self.release()
        for t in self.threads:
            t.join(5)
        self.over.clear()                      # the chip may still work with the memory
        try:
            self._wait(self.last)
        except (RuntimeError, TimeoutError):
            ctypes.pythonapi.Py_IncRef(ctypes.py_object(self))         # and so it stays, also when Python ends: giving it back would wait for the chip
        self.last = []
