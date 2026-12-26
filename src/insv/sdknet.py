"""The two networks of the MediaSDK, run by the user's own copy of the SDK as a black box: an array goes in, an array comes out.

This is the only module that uses the SDK, and nothing else needs it. The networks are encrypted; the library opens them itself, in
a process of its own (`python -m insv.sdknet`), through functions it exports for its filters. Those are not a public interface:
this is for MediaSDK 3.2.0, linux64, and another version may refuse or stop, which ends here in an error message.

To use a network of your own, give colorplus.passes or sdkdefringe.passes something else that makes a function with the same arrays,
as `Colorplus` and `Defringe` here do."""
import contextlib
import ctypes
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

LIBRARY = "lib/libMediaSDK.so"
COLORPLUS = "colorplus_model.ins"
DEFRINGE = "defringe_hr_dynamic_7b56e80f.ins"
DEFRINGE_AIR = "defringe_air_hr_dynamic_6fbc2886.ins"      # X4 Air


def folder(path=None):
    """The SDK's folder, the one with lib and bin/models: `path`, or else the environment's INSV_SDK"""
    path = path or os.environ.get("INSV_SDK")
    if not path:
        raise ValueError("this needs the MediaSDK: name its folder, the one with lib and bin/models, with --sdk or INSV_SDK")
    path = Path(path).expanduser().resolve()
    for p in (LIBRARY, "bin/models/" + COLORPLUS, "bin/models/" + DEFRINGE):
        if not (path / p).exists():
            raise ValueError(f"{path} is not a MediaSDK folder: it has no {p}")
    return path


class Network:
    """A network in its process. model: one of the above; size: of the picture, for defringe"""

    def __init__(self, sdk, model, size=(0, 0)):
        self.model, self.sizes = model, sizes(model, size)
        self.links = tempfile.TemporaryDirectory(prefix="insv-sdk-")
        tiff = Path("/usr/lib/x86_64-linux-gnu/libtiff.so.6")            # the SDK asks for 5, which newer systems do not have
        if tiff.exists() and not tiff.with_name("libtiff.so.5").exists():
            (Path(self.links.name) / "libtiff.so.5").symlink_to(tiff)
        self.said = tempfile.TemporaryFile()                             # a pipe could fill up
        env = dict(os.environ, LD_LIBRARY_PATH=f"{sdk}/lib:{self.links.name}", PYTHONPATH=str(Path(__file__).parent.parent))
        self.process = subprocess.Popen([sys.executable, "-m", "insv.sdknet", str(sdk), model, *map(str, size)], env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.said)
        self._read(5)                                                    # "ready"

    def _read(self, n):
        data = self.process.stdout.read(n)
        if len(data) < n:
            code = self.process.wait()
            self.said.seek(0)
            said = self.said.read().decode(errors="replace").strip().splitlines()
            raise ValueError(f"the SDK's network {self.model} stopped: {said[-1] if said else f'code {code}'}")
        return data

    def run(self, data):
        """bytes in, bytes out"""
        assert len(data) == self.sizes[0]
        try:
            self.process.stdin.write(data)
            self.process.stdin.flush()
        except BrokenPipeError:
            pass                                                         # _read says why
        return self._read(self.sizes[1])

    def close(self):
        self.process.kill()
        self.process.wait()
        for f in (self.process.stdin, self.process.stdout, self.said):
            with contextlib.suppress(OSError):
                f.close()
        self.links.cleanup()


class Colorplus(Network):
    """uint8 (256, 256, 3), red first, top row first -> the colour table, uint8 (33, 33, 33, 3): blue, green, red by blue, green, red"""

    def __init__(self, sdk):
        super().__init__(sdk, COLORPLUS)

    def __call__(self, picture):
        return np.frombuffer(self.run(picture[..., ::-1].tobytes()), np.uint8).reshape(33, 33, 33, 3)


class Defringe(Network):
    """uint8 (3, h, w), the planes y, u and v -> float32 (2, h, w), what to add to u and v"""

    def __init__(self, sdk, size, air=False):
        super().__init__(sdk, DEFRINGE_AIR if air else DEFRINGE, size)

    def __call__(self, planes):
        return np.frombuffer(self.run(planes.astype("<f4").tobytes()), "<f4").reshape(2, *planes.shape[1:])


def seen(size):
    """What the defringe network sees of a picture of this size: a quarter, up to a multiple of 16"""
    return tuple((v // 4 + 15) // 16 * 16 for v in size)


def sizes(model, size):
    """Bytes of a network's input and output"""
    if model == COLORPLUS:
        return 256 * 256 * 3, 33 ** 3 * 3
    w, h = seen(size)
    return 3 * w * h * 4, 2 * w * h * 4


# In the process of its own. ctypes with the C++ names; objects are kept in buffers larger than any of them.

class _String(ctypes.Structure):
    _fields_ = [("text", ctypes.c_char_p), ("length", ctypes.c_size_t), ("buffer", ctypes.c_char * 16)]


STRING = "NSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE"
U8C3, F32C3 = 16, 21                           # OpenCV's types


def _serve(sdk, model, w, h):
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)                         # the library logs to stdout
    library = ctypes.CDLL(f"{sdk}/{LIBRARY}")
    pointer, integer, new = ctypes.c_void_p, ctypes.c_int, lambda n: ctypes.create_string_buffer(n)

    def function(name, *arguments, result=None):
        try:
            f = library[name]
        except AttributeError:
            raise SystemExit("this version of the MediaSDK is not known; it should be 3.2.0") from None
        f.argtypes, f.restype = arguments, result
        return f
    path = os.fsencode(f"{sdk}/bin/models/{model}")
    text, config, context, engine = _String(path, len(path), b""), new(4096), new(4096), integer(1)      # 1: MNN
    if model == COLORPLUS:
        name, call, setting, shape = "16ColorplusContext", "10RunAutoLut", "15ColorplusConfig", (256, 256, U8C3)
    else:
        name, call, setting, shape = "20DefringeInferContext", "16RunDefringeInfer", "19DefringeInferConfig", (*seen((w, h))[::-1], F32C3)
    function(f"_ZN3bva{setting}C1Ev", pointer)(config)
    if model != COLORPLUS:                                               # as DefringeInstance::Open sets them
        struct.pack_into("<2i", config, 0x24, 1, 1)
        struct.pack_into("<3i", config, 0xe0, w, h, 3)
    function(f"_ZN3bva{name}C1ERK{STRING}RKNS_{setting}ERKNS_12AIEngineTypeE", *[pointer] * 4)(context, ctypes.byref(text), config, ctypes.byref(engine))
    if code := function(f"_ZNK3bva{name}6IsOpenEv", pointer, result=integer)(context):
        raise SystemExit(f"it could not be opened (code {code})")
    run = function(f"_ZN3bva{name}{call}ERKN2cv3MatEPS2_", *[pointer] * 3, result=integer)
    n_in, n_out = sizes(model, (w, h))
    data, taken, given = new(n_in), new(256), new(256)                   # two cv::Mat
    function("_ZN2cv3MatC1EiiiPvm", pointer, integer, integer, integer, pointer, ctypes.c_size_t)(taken, *shape, data, 0)
    function("_ZN2cv3MatC1Ev", pointer)(given)
    out.write(b"ready")
    out.flush()
    while sys.stdin.buffer.readinto(data) == n_in:                       # the library changes this array, so it is filled anew
        if code := run(context, taken, given):
            raise SystemExit(f"code {code}")
        flags, _, rows, columns, at = struct.unpack("<IiiiQ", given.raw[:24])
        if rows * columns * ((flags >> 3 & 511) + 1) * (4 if flags & 7 == 5 else 1) != n_out:
            raise SystemExit(f"it gave {rows}x{columns} values of type {flags & 4095}")
        out.write(ctypes.string_at(at, n_out))
        out.flush()


if __name__ == "__main__":
    try:
        _serve(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:5]))
    except OSError as e:
        print(e, file=sys.stderr, flush=True)
    except SystemExit as e:
        print(e, file=sys.stderr, flush=True)
    sys.stderr.flush()
    os._exit(0)                                                          # the library does not always end well
