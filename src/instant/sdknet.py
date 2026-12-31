"""Networks of the MediaSDK, run by the user's own copy of the SDK as a black box: an array goes in, an array comes out.

This is the only module that uses the SDK, and nothing else needs it. The networks are encrypted; the library opens them itself, in
a process of its own (`python -m instant.sdknet`), through functions it exports for its filters and stitches. Those are not a public interface:
this is for MediaSDK 3.2.0, linux64, and another version may refuse or stop, which ends here in an error message.

To use a network of your own, give colorplus.passes, sdkdefringe.passes, sdkdeflicker.step or aistitch.Seam something else that makes a
function with the same arrays, as `Colorplus`, `Defringe`, `Motion` and `Flow` here do."""
import contextlib
import ctypes
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from . import keeper, system, watch

LIBRARY = "lib/libMediaSDK.so"
COLORPLUS = "colorplus_model.ins"
DEFRINGE = "defringe_hr_dynamic_7b56e80f.ins"
DEFRINGE_AIR = "defringe_air_hr_dynamic_6fbc2886.ins"      # X4 Air
PHOTO = "alo9zXMdqW2MzZXCCNmNm.ins"
DEFLICKER = "deflicker_86ccba0d.ins"
FLOW, FLOW_PHOTO = "model_clean_video_v2_5_1_20260616.ins", "model_clean_v2_6_c7d8e5f9.ins"
STRIP = {FLOW: (544, 64, 1), FLOW_PHOTO: (1088, 128, 214)}          # rows and columns of the seam strips, and the version the SDK asks for


def folder(path=None):
    """The SDK's folder, the one with lib and bin/models: `path`, or else the environment's INSTANT_SDK"""
    if system.WINDOWS:
        raise ValueError("this runs networks of Insta360's MediaSDK for Linux, which Windows cannot")
    path = path or os.environ.get("INSTANT_SDK")
    if not path:
        raise ValueError("this needs the MediaSDK: name its folder, the one with lib and bin/models, with --sdk or INSTANT_SDK")
    path = Path(path).expanduser().resolve()
    for p in (LIBRARY, "bin/models/" + COLORPLUS, "bin/models/" + DEFRINGE):
        if not (path / p).exists():
            raise ValueError(f"{path} is not a MediaSDK folder: it has no {p}")
    return path


class Network:
    """A network in its process. model: one of the above; size: of the picture, for defringe and photos; iso: for photos"""

    def __init__(self, sdk, model, size=(0, 0), iso=0):
        self.model, self.sizes = model, sizes(model, size)
        self.kept = keeper.ask(self.sizes, str(sdk), model, size, iso)       # the web page keeps them for its previews
        if self.kept:
            return
        self.links = tempfile.TemporaryDirectory(prefix="instant-sdk-")
        tiff = Path("/usr/lib/x86_64-linux-gnu/libtiff.so.6")            # the SDK asks for 5, which newer systems do not have
        if tiff.exists() and not tiff.with_name("libtiff.so.5").exists():
            (Path(self.links.name) / "libtiff.so.5").symlink_to(tiff)
        self.said = tempfile.TemporaryFile()                             # a pipe could fill up
        env = dict(os.environ, LD_LIBRARY_PATH=f"{sdk}/lib:{self.links.name}", PYTHONPATH=str(Path(__file__).parent.parent))
        self.process = subprocess.Popen([sys.executable, "-m", "instant.sdknet", str(sdk), model, *map(str, size), str(iso)], env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.said)
        self._read(5)                                                    # "ready"

    def _read(self, n):
        with watch.answering(self.process):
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
        if self.kept:
            return self.kept.run(data)
        with contextlib.suppress(BrokenPipeError), watch.answering(self.process):       # _read says why
            self.process.stdin.write(data)
            self.process.stdin.flush()
        return self._read(self.sizes[1])

    def close(self):
        if self.kept:
            return self.kept.close()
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


class Photo(Network):
    """The denoiser of X4 photos from ISO 400 on, together with what follows its network in the SDK (bcv::isp::JpgDenoisePostProcess):
    uint8 (h, w, 3), red first -> the same"""

    def __init__(self, sdk, size, iso):
        super().__init__(sdk, PHOTO, size, iso)

    def __call__(self, picture):
        return np.frombuffer(self.run(picture[..., ::-1].tobytes()), np.uint8).reshape(picture.shape)[..., ::-1]


class Motion(Network):
    """The deflicker's flow. Two uint8 pictures (544, 960), grey -> float32 (136, 240, 2), how far each place of the first moved to the right and
    down in the second"""

    def __init__(self, sdk):
        if not (Path(sdk) / "bin/models" / DEFLICKER).exists():
            raise ValueError(f"{sdk} has no bin/models/{DEFLICKER}, which the deflicker needs")
        super().__init__(sdk, DEFLICKER)

    def __call__(self, first, second):
        return np.frombuffer(self.run(first.tobytes() + second.tobytes()), "<f4").reshape(136, 240, 2)


class Flow(Network):
    """The AI stitch's flow. uint8 (4, 544, 64), for photos (4, 1088, 128): the left and right strip along the seam and where each has a
    picture, 0 to 255 -> float32 (2, 136, 16, 2), for photos (2, 272, 32, 2): left to right and right to left, x and y"""

    def __init__(self, sdk, photo=False):
        model = FLOW_PHOTO if photo else FLOW
        if not (Path(sdk) / "bin/models" / model).exists():
            raise ValueError(f"{sdk} has no bin/models/{model}, which the AI stitch needs")
        super().__init__(sdk, model)

    def __call__(self, strips):
        _, h, w = strips.shape
        return np.frombuffer(self.run(strips.tobytes()), "<f4").reshape(2, h // 4, w // 4, 2)


def seen(size):
    """What the defringe network sees of a picture of this size: a quarter, up to a multiple of 16"""
    return tuple((v // 4 + 15) // 16 * 16 for v in size)


def sizes(model, size):
    """Bytes of a network's input and output"""
    if model == COLORPLUS:
        return 256 * 256 * 3, 33 ** 3 * 3
    if model == PHOTO:
        return (size[0] * size[1] * 3,) * 2
    if model == DEFLICKER:
        return 2 * 544 * 960, 136 * 240 * 2 * 4
    if model in STRIP:
        h, w, _ = STRIP[model]
        return 4 * h * w, h * w                                          # two flows of two float32 for every 4x4 pixels
    w, h = seen(size)
    return 3 * w * h * 4, 2 * w * h * 4


# In the process of its own. ctypes with the C++ names; objects are kept in buffers larger than any of them.

class _String(ctypes.Structure):
    _fields_ = [("text", ctypes.c_char_p), ("length", ctypes.c_size_t), ("buffer", ctypes.c_char * 16)]


STRING = "NSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE"
U8, U8C3, F32C3 = 0, 16, 21                           # OpenCV's types


def _serve(sdk, model, w, h, iso):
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
    if model == PHOTO:
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})              # on several cores no two runs are the same, in the SDK either
        function("_ZN3ins7InitEnvEv")()                                   # the SDK's own set up, without which it does not take this model
    path = os.fsencode(f"{sdk}/bin/models/{model}")
    text, config, context, engine = _String(path, len(path), b""), new(4096), new(4096), integer(1)      # 1: MNN
    n_in, n_out = sizes(model, (w, h))
    data, matrix = new(n_in), function("_ZN2cv3MatC1EiiiPvm", pointer, integer, integer, integer, pointer, ctypes.c_size_t)
    empty = function("_ZN2cv3MatC1Ev", pointer)

    def serve(run, given):
        """given: the cv::Mat it writes, all of one size"""
        out.write(b"ready")
        out.flush()
        while sys.stdin.buffer.readinto(data) == n_in:                   # the library changes this array, so it is filled anew
            if code := run():
                raise SystemExit(f"code {code}")
            for m in given:
                flags, _, rows, columns, at = struct.unpack("<IiiiQ", m.raw[:24])
                size = rows * columns * ((flags >> 3 & 511) + 1) * (4 if flags & 7 == 5 else 1)
                if size * len(given) != n_out:
                    raise SystemExit(f"it gave {rows}x{columns} values of type {flags & 4095}")
                out.write(ctypes.string_at(at, size))
            out.flush()

    if model in STRIP:                                                   # as StitcherImpl::SureInitFlowEstimator opens it
        (rows, columns, asked), owner, version = STRIP[model], (pointer * 2)(), integer(0)
        function(f"_ZN9arvrender19CreateFlowEstimatorERK{STRING}ibRi", *[pointer] * 2, integer, ctypes.c_bool, pointer)(owner, ctypes.byref(text), asked, True, ctypes.byref(version))
        if not owner[0]:
            raise SystemExit("it could not be opened")
        taken, given = [new(256) for _ in range(4)], [new(256) for _ in range(2)]
        for i, m in enumerate(taken):
            matrix(m, rows, columns, U8, ctypes.addressof(data) + i * rows * columns, 0)
        for m in given:
            empty(m)
        run = function("_ZN3bva4flow15AIFlowV2Context16EstimateWithMaskERKN2cv3MatES5_S5_S5_RS3_S6_", *[pointer] * 7, result=integer)
        return serve(lambda: run(owner[0], *taken, *given), given)
    if model == DEFLICKER:                                               # as DeflickerWrapper::Open opens it
        function("_ZN3bva4flow12UPFlowConfigC1ERKNS0_10UPFlowTaskEiiffiii", *[pointer] * 2, *[integer] * 2, *[ctypes.c_float] * 2, *[integer] * 3)(
            config, ctypes.byref(integer(7)), 544, 960, 0, 1, 1, 0, 0)
        struct.pack_into("<2i", config, 0x2c, 0, 1)
        function(f"_ZN3bva4flow13UPFlowContextC1ERK{STRING}RKNS_12AIEngineTypeERKNS0_12UPFlowConfigE", *[pointer] * 4)(context, ctypes.byref(text), ctypes.byref(engine), config)
        if code := function("_ZNK3bva4flow13UPFlowContext6IsOpenEv", pointer, result=integer)(context):
            raise SystemExit(f"it could not be opened (code {code})")
        taken, given = [new(256) for _ in range(2)], new(256)
        for i, m in enumerate(taken):
            matrix(m, 544, 960, U8, ctypes.addressof(data) + i * 544 * 960, 0)
        empty(given)
        run = function("_ZN3bva4flow13UPFlowContext8EstimateERKN2cv3MatES5_RS3_", *[pointer] * 4, result=integer)
        return serve(lambda: run(context, *taken, given), [given])
    if model == COLORPLUS:
        name, call, setting, shape = "16ColorplusContext", "10RunAutoLut", "15ColorplusConfig", (256, 256, U8C3)
    elif model == PHOTO:
        name, call, setting, shape = "8denoiser18JpgDenoiserContext", "10RunDenoise", "17JpgDenoiserConfig", (h, w, U8C3)
    else:
        name, call, setting, shape = "20DefringeInferContext", "16RunDefringeInfer", "19DefringeInferConfig", (*seen((w, h))[::-1], F32C3)
    inner, space, third = ("8denoiser", "S0", "S3") if model == PHOTO else ("", "S", "S2")          # where the C++ names say it is
    function(f"_ZN3bva{inner}{setting}C1Ev", pointer)(config)
    if model == PHOTO:                                                   # as fcp::ImageDenoiser sets them; 3: the sensor of X4
        struct.pack_into("<if", config, 0, 3, iso)
        struct.pack_into("<2i", config, 0x1c, 0, 1)
        struct.pack_into("<i", config, 0x60, 58)
    elif model != COLORPLUS:                                             # as DefringeInstance::Open sets them
        struct.pack_into("<2i", config, 0x24, 1, 1)
        struct.pack_into("<3i", config, 0xe0, w, h, 3)
    function(f"_ZN3bva{name}C1ERK{STRING}RKN{space}_{setting}ERKNS_12AIEngineTypeE", *[pointer] * 4)(context, ctypes.byref(text), config, ctypes.byref(engine))
    if code := function(f"_ZNK3bva{name}6IsOpenEv", pointer, result=integer)(context):
        raise SystemExit(f"it could not be opened (code {code})")
    run = function(f"_ZN3bva{name}{call}ERKN2cv3MatEP{third}_", *[pointer] * 3, result=integer)
    taken, given = new(256), new(256)                                    # two cv::Mat
    matrix(taken, *shape, data, 0)
    empty(given)
    if model != PHOTO:
        return serve(lambda: run(context, taken, given), [given])
    after = function("_ZN3bcv3isp21JpgDenoisePostProcessERKN2cv17_InputOutputArrayEiNS_12eComputeTypeE", pointer, pointer, integer, integer)
    wrapped, error = new(24), new(256)
    struct.pack_into("<iiQq", wrapped, 0, 0x3010000, 0, ctypes.addressof(given), 0)

    def both():
        if code := run(context, taken, given):
            return code
        after(error, wrapped, iso, 1)
        return struct.unpack("<i", error.raw[:4])[0]
    serve(both, [given])


def _with_parent(parent):
    """Ends this process soon after the one that started it, also when the library stands still in the middle of a picture"""
    while os.getppid() == parent:
        time.sleep(1)
    os._exit(1)


if __name__ == "__main__":
    threading.Thread(target=_with_parent, args=[os.getppid()], daemon=True).start()
    try:
        _serve(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:6]))
    except OSError as e:
        print(e, file=sys.stderr, flush=True)
    except SystemExit as e:
        print(e, file=sys.stderr, flush=True)
    sys.stderr.flush()
    os._exit(0)                                                          # the library does not always end well
