"""Decoding in the graphics chip for chip.Run, in our own process: the chip itself copies the pictures to the memory it shares with the processor. That is what ffmpeg's vaapi does with several copies and a pipe"""
import collections
import contextlib
import ctypes
import functools
import os
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import native

KERNEL = Path(__file__).parent / "kernels" / "decoded.cl"
DEVICE = "/dev/dri/renderD128"
UNDER_WAY = 3                                  # pictures decoded and on their way to memory
CONTEXT_DISPLAY, QUEUE_PRIORITY, HIGH = 0x4097, 0x1096, 1            # CL_CONTEXT_VA_API_DISPLAY_INTEL, CL_QUEUE_PRIORITY_KHR


class Lacks(Exception):
    """Why it cannot be done here; ffmpeg can"""


class Display:
    """libva's, for a context of OpenCL that shares its pictures"""

    def __init__(self):
        self.library = L = native.library("decode", "libavformat", "libavcodec", "libavutil")
        if not L:
            raise Lacks("no library to decode")
        L.decoder_open.restype = ctypes.c_void_p
        L.decoder_open.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_double, ctypes.c_int]
        L.decoder_said.restype = ctypes.c_char_p
        for f in L.decoder_said, L.decoder_close, L.decoder_free:
            f.argtypes = [ctypes.c_void_p]
        L.decoder_next.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_void_p)]
        try:
            self.va, drm = ctypes.CDLL("libva.so.2"), ctypes.CDLL("libva-drm.so.2")
            self.file = os.open(DEVICE, os.O_RDWR | os.O_CLOEXEC)
        except OSError as e:
            raise Lacks(e) from e
        drm.vaGetDisplayDRM.restype = self.va.vaSetInfoCallback.restype = self.va.vaSetErrorCallback.restype = ctypes.c_void_p
        self.at = ctypes.c_void_p(drm.vaGetDisplayDRM(self.file))
        self.va.vaSetInfoCallback(self.at, None, None)
        self.va.vaSetErrorCallback(self.at, None, None)
        a, b = ctypes.c_int(), ctypes.c_int()
        if self.va.vaInitialize(self.at, ctypes.byref(a), ctypes.byref(b)):
            os.close(self.file)
            raise Lacks("no VAAPI")

    def context(self, cl, device):
        """For OpenCL"""
        try:
            C = ctypes.CDLL("libOpenCL.so.1")
        except OSError as e:
            raise Lacks(e) from e
        C.clCreateContext.restype = ctypes.c_void_p
        C.clCreateContext.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        said, properties = ctypes.c_int(), (ctypes.c_ssize_t * 5)(cl.context_properties.PLATFORM, device.platform.int_ptr, CONTEXT_DISPLAY, self.at.value, 0)
        p = C.clCreateContext(properties, 1, ctypes.byref(ctypes.c_void_p(device.int_ptr)), None, None, ctypes.byref(said))
        if not p:
            raise Lacks(f"OpenCL takes no pictures of VAAPI ({said.value})")
        return cl.Context.from_int_ptr(p, False)


@functools.cache
def display():
    """One for all exports of this process, and never closed: Python may give OpenCL's pictures back long after an export, and Intel's driver then still needs it"""
    return Display()


class Surfaces:
    """The chip's pictures that libva has, for OpenCL. Drop it before they go"""

    def __init__(self, cl, context, flags):
        self.cl, self.context, self.flags, self.images = cl, context, flags, {}
        platform = context.devices[0].platform.int_ptr
        C = ctypes.CDLL("libOpenCL.so.1")
        C.clGetExtensionFunctionAddressForPlatform.restype = ctypes.c_void_p
        C.clGetExtensionFunctionAddressForPlatform.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        P, U = ctypes.c_void_p, ctypes.c_uint

        def function(name, *kinds):
            at = C.clGetExtensionFunctionAddressForPlatform(platform, name)
            if not at:
                raise Lacks("OpenCL cannot share pictures with VAAPI")
            return ctypes.CFUNCTYPE(*kinds)(at)
        self._create = function(b"clCreateFromVA_APIMediaSurfaceINTEL", P, P, ctypes.c_ulong, P, U, P)
        self._acquire, self._release = (function(n, ctypes.c_int, P, U, P, U, P, P) for n in (b"clEnqueueAcquireVA_APIMediaSurfacesINTEL", b"clEnqueueReleaseVA_APIMediaSurfacesINTEL"))

    def planes(self, surface):
        """Its luma and its chroma. The same few surfaces come again and again"""
        if surface not in self.images:
            made = []
            for plane in 0, 1:
                said = ctypes.c_int()
                p = self._create(self.context.int_ptr, self.flags, ctypes.byref(ctypes.c_uint(surface)), plane, ctypes.byref(said))
                if said.value:
                    raise RuntimeError(f"a picture that OpenCL cannot read ({said.value})")
                made.append(self.cl.Image.from_int_ptr(p, False))
            self.images[surface] = made
        return self.images[surface]

    @contextlib.contextmanager
    def lent(self, line, images):
        """While the commands are given that use them"""
        given = (ctypes.c_void_p * len(images))(*(i.int_ptr for i in images))
        if code := self._acquire(line.int_ptr, len(images), given, 0, None, None):
            raise RuntimeError(f"a picture that OpenCL does not get ({code})")
        yield
        if code := self._release(line.int_ptr, len(images), given, 0, None, None):
            raise RuntimeError(f"a picture that OpenCL does not give back ({code})")


class Decoder:
    """display: a Display, of whose context and `memory` (chip.Memory) this is"""

    def __init__(self, cl, context, display, memory, wait):
        self.cl, self.context, self.display, self.memory, self.wait = cl, context, display, memory, wait
        self.busy = False
        self.line = cl.CommandQueue(context, properties=[cl.queue_properties.PROPERTIES, 0, QUEUE_PRIORITY, HIGH])       # the stitch would keep it waiting
        self.library = display.library
        self.surfaces = Surfaces(cl, context, cl.mem_flags.READ_ONLY)

    def pictures(self, clip, start, count):
        """As render._decode with the graphics chip: y, u and v of both lenses, each (2, height, width); None in place of a picture if anything went wrong, and then no more. Says why in `said`"""
        cl, L, (w, h) = self.cl, self.library, clip.size
        kind, flight = np.dtype("<u2" if clip.ten_bit else "u1"), collections.deque()
        program = cl.Program(self.context, f"#define DEEP {int(clip.ten_bit)}\n" + KERNEL.read_text()).build()
        luma, chroma = program.luma, program.chroma
        whole, part = w * h, w * h // 4
        shapes = (0, 2 * whole, (2, h, w)), (2 * whole, 2 * part, (2, h // 2, w // 2)), (2 * whole + 2 * part, 2 * part, (2, h // 2, w // 2))
        decoder = L.decoder_open(os.fsencode(clip.path), self.display.at, self.display.va.vaSyncSurface, float((start - Fraction(1, 2)) / Fraction(clip.rate)) if start else 0., 2 * UNDER_WAY + 2)
        self.busy = True
        surface, frame, self.said = (ctypes.c_uint * 2)(), (ctypes.c_void_p * 2)(), ""

        def begin():
            """False if there was no picture"""
            if L.decoder_next(decoder, surface, frame) != 1:
                self.said = L.decoder_said(decoder).decode(errors="replace") or "it stopped"
                return False
            images = [i for s in surface for i in self.surfaces.planes(s)]
            a = self.memory.array(3 * whole * kind.itemsize)
            at = self.memory.address(a)
            buffer = self.memory.lend(at, self.line)
            with self.surfaces.lent(self.line, images):
                for lens in range(2):
                    luma(self.line, (w // 4, h), None, buffer, images[2 * lens], np.uint32(lens * whole))
                    chroma(self.line, (w // 8, h // 2), None, buffer, images[2 * lens + 1], np.uint32(2 * whole + lens * part), np.uint32(2 * whole + (2 + lens) * part))
            flight.append((self.memory.back(at, self.line), a, list(frame)))
            self.line.flush()
            return True

        def finish():
            event, a, frames = flight[0]
            done = self.wait([event])
            flight.popleft()
            for f in frames:
                L.decoder_free(f)
            if not done:
                return None
            a.flags.writeable = False
            a = a.view(kind)
            return [a[at:at + n].reshape(shape) for at, n, shape in shapes]
        try:
            if not decoder:
                raise RuntimeError("no memory")
            for n in range(count):
                while len(flight) < UNDER_WAY and n + len(flight) < count and not self.said:
                    if not begin():
                        break
                if not flight:
                    yield None
                    return
                if not (planes := finish()):
                    return
                yield planes
                del planes
        except RuntimeError as e:
            self.said = str(e)
            yield None
        finally:
            while flight:
                with contextlib.suppress(RuntimeError, TimeoutError):
                    finish()
            if decoder:
                self.surfaces.images.clear()
                L.decoder_close(decoder)
            self.busy = False
