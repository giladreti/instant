"""Stitching a clip through ffmpeg: the maps are computed here, the pixels in program_opencl kernels."""
import collections
import contextlib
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

from . import accessory, alpha, blockdenoise, color, coolingshell, denoise as denoiser, detour, dynamic, export, flowstate, fusion, lens, mask, mesh, meta, optflow, view
from . import alpha, color, flowstate, lens, mask, mesh, meta, optflow, tap

F = np.float32
MAP = 200, 100
KERNELS = Path(__file__).parent / "kernels"
STITCH = {"template": None, "optflow": optflow.Seam, "dynamic": dynamic.Seam}        # what moves the seam
BOTTOM = {"X5": 15., "X6": 15.}                # wider seam at the nadir, degrees


def kernels(ten=False, flat=False):
    """The stitch program. ten: 10 bit output, which only video export has. flat: for a view"""
    return f"#define TEN {int(ten)}\n#define VIEW {int(flat)}\n#define PLAIN {'1.1f' if flat else '2.0f'}\n" \
        + "".join((KERNELS / n).read_text() for n in ("mesa.cl", "view.cl", "stitch.cl"))


def export_kernels(full_range, ten, ten_out=False, space="bt709"):
    """The stitch program with the passes of a video export. ten: the passes before the last have 10 bits; ten_out: all have. space: the clip's matrix"""
    table = lambda name, v: f"constant float {name}[] = {{{', '.join(float(x).hex() + 'f' for x in v)}}};\n"
    back = ten_out and not color.passes(color.again(space))          # a second conversion gets 8 bits, as the first does without a 10 bit export
    return f"#define TEN_OUT {int(ten_out)}\n#define TEN_BACK {int(back)}\n" + kernels(ten) + table("RGB2YUV1", color.to_yuv(full_range, ten, space)) + table("RGB2YUV2", color.to_yuv(full_range, ten_out, color.encoded(space))) \
        + table("YUV2RGB", color.back(full_range, ten, space)) + (KERNELS / "export.cl").read_text()


def params(size, cells, rotation, colour, box, map_size, src):
    """The kernel's `params` image, float32 (9, width)"""
    w, h = size
    p = np.zeros((9, max(w, h, 72)), F)
    x, y = mesh.axis(w, cells[0]), mesh.axis(h, cells[1])
    p[:4, :w], p[4:8, :h] = x.T, y.T
    p[8, :59] = np.concatenate([np.ravel(rotation), colour, box, map_size, src, mesh.slopes(x, y)])
    return p


def maps(uv, weight, gains=None):
    """The kernel's `maps` image: the four planes of the lens map and the left lens's weight, stacked. gains: from Fusion, six more"""
    more = [g[..., i] for g in gains for i in (2, 1, 0)] if gains else []
    return np.concatenate([*np.moveaxis(uv, -1, 0), weight, *more]).astype(F)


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
    duration: Fraction          # of the first video track, seconds
    bitrate: int                # the same track's
    channels: int               # of the sound, 0 without any
    space: tuple = ("bt709", color.BT709)          # color.space
    photo = False
    accessory = 0          # in front of the lenses, see accessory.TYPES

    @property
    def ten_bit(self):
        return "10" in self.pix_fmt

    @classmethod
    def open(cls, path):
        """A clip, or a photo"""
        if Path(path).suffix.lower() == ".insp":
            from .photo import Photo
            return Photo.open(path)
        m = meta.read(path)
        streams = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
                                            capture_output=True, text=True, check=True).stdout)["streams"]
        s, a = ([x for x in streams if x["codec_type"] == t] for t in ("video", "audio"))
        if len(s) < 2:
            raise NotImplementedError("both lenses in one video track")
        v = s[0]
        return cls(Path(path), m, meta.camera(m), (v["width"], v["height"]), v["r_frame_rate"], v.get("color_range") == "pc" or v["pix_fmt"].startswith("yuvj"),
                   v["pix_fmt"], int(v.get("nb_frames", 0)), v.get("duration_ts", 0) * Fraction(v["time_base"]), int(v.get("bit_rate", 0)), a[0]["channels"] if a else 0,
                   color.space(v.get("color_space"), v.get("color_primaries"), v.get("color_transfer")))


class Template:
    """The kernel's inputs, frame by frame, for a template stitch. Without FlowState every frame has the same ones."""

    def __init__(self, clip, size, stabilise=True, lock=False, look=None, shell=False):
        self.look = look if look is None or isinstance(look, view.Move) else view.still(look)
        self.rate = Fraction(clip.rate)
        self.lenses = L = lens.parse(accessory.convert(meta.offset(clip.meta), clip.camera, clip.accessory, clip.meta.get("offset_state", 0)))
        sw, sh = clip.size
        self.src, self.size, self.shell = clip.size, size, shell
        self.cells = (200, 100) if max(2 * sw, sh) > 5759 else (100, 50)
        self.box = [int(2 * sw / size[0]), int(sh / size[1])]
        self.colour = color.matrix(clip.full_range, clip.ten_bit, clip.space[0])
        self.bottom = BOTTOM.get(clip.camera, 0.)
        self.uv = [lens.lens_map(l, i == 0, MAP, clip.size) for i, l in enumerate(L)]
        self.masks = mask.masks(L, clip.camera, self.uv, shell=shell)          # made once, from the unstabilised maps
        self.stabiliser = flowstate.Stabiliser(clip.path, clip.meta, L, clip.size, MAP, clip.frames if lock else None, clip.photo) if stabilise or lock else None

    def geometry(self, n):
        """(lens maps, view matrix)"""
        return self.stabiliser.frame(n) if self.stabiliser else (self.uv, np.eye(4))

    def merge(self, uv, moved=False):
        return flowstate.merge(*uv, moved) if self.stabiliser else lens.merge(*uv, self.src[0], moved)

    def tables(self, uv, rotation, n=0, moved=False, gains=None):
        """(params, maps). n: the frame, for a moving view. moved: whether a stitch has moved the seam in uv"""
        table = self.merge(uv, moved)
        weight = alpha.weights(self.lenses, uv, self.masks, MAP, bottom=self.bottom)
        if not self.look:
            return params(self.size, self.cells, rotation, self.colour, self.box, MAP, self.src), maps(table, weight, gains)
        look = self.look.at(float(n / self.rate))
        p = np.zeros((9, 72), F)
        p[8, :39] = np.concatenate([np.ravel(rotation), self.colour, [view.box(look, self.size, self.src[1], self.lenses[0].fov)] * 2, MAP, self.src])
        p[8, 59:] = view.numbers(look, self.size)
        return p, maps(table, weight, gains)

    def frame(self, n):
        return self.tables(*self.geometry(n), n)


_worker = None


def _start(*a):
    global _worker
    _worker = Template(*a)


def _bytes(tables):
    return [a.astype("<f4").tobytes() for a in tables]


def _tables(n):
    return _bytes(_worker.frame(n))


def _geometry(n):
    return _worker.geometry(n)


def _finish(*a):
    return _bytes(_worker.tables(*a))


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


def _ahead(jobs, n):
    """Results of a generator of futures, in order, keeping up to n of them in flight"""
    waiting = collections.deque()
    for job in jobs:
        waiting.append(job)
        if len(waiting) >= n:
            yield waiting.popleft().result()
    while waiting:
        yield waiting.popleft().result()


def _decoded(clip, start, count, chroma):
    """The decoded brightness of both lenses, left first; with `chroma` y, u and v"""
    w, h = clip.size
    pick = "" if chroma else ",extractplanes=y"
    g = ";".join(f"[0:v:{t}]trim=end_frame={count},format={clip.pix_fmt}{pick}[{n}]" for n, t in (("l", 1), ("r", 0)))
    kind = np.dtype("<u2" if clip.ten_bit else "u1")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", *_seek(clip, start), "-i", str(clip.path), "-filter_complex", g + ";[l][r]vstack=shortest=1[o]",
           "-map", "[o]", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", clip.pix_fmt if chroma else "gray10le" if clip.ten_bit else "gray", "-"]
    shapes = [(2, h, w)] + [(2, h // 2, w // 2)] * 2 * chroma
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    try:
        for i in range(count):
            planes = []
            for shape in shapes:
                size = int(np.prod(shape))
                data = p.stdout.read(size * kind.itemsize)
                if len(data) < size * kind.itemsize:
                    raise ValueError(f"could not decode frame {start + i}")
                planes.append(np.frombuffer(data, kind).reshape(shape))
            yield planes
    finally:
        p.kill()
        p.wait()


def _follow(kind, fuse, pool, clip, start, count, workers):
    """Tables of a stitch that looks at the pictures: `kind` moves the seam, `fuse` evens out the colours.
    Maps and weights are made in parallel, what depends on earlier frames in order in between."""
    seam = kind and kind(_worker.lenses, clip.camera, _worker.uv, shell=_worker.shell)
    if seam:
        seam.fixed = not _worker.stabiliser
    fuser = fuse and fusion.Fusion(clip.camera, clip.ten_bit, clip.full_range, clip.space[0])
    geometry = _ahead((pool.submit(_geometry, n) for n in range(start, start + count)), 2 * workers)

    def jobs():
        for n, (uv, rotation), planes in zip(itertools.count(start), geometry, _decoded(clip, start, count, fuse)):
            gains = None
            if seam:
                moved = seam.frame([m[..., :2] for m in uv], planes[0])
                uv = [np.dstack([a, m[..., 2]]) for a, m in zip(moved, uv)]
            if fuser:
                gains = fuser.frame(fusion.lenses(_worker.merge(uv, bool(seam))), list(zip(*planes)))
            yield pool.submit(_finish, uv, rotation, n, bool(seam), gains)
    return _ahead(jobs(), workers)


def _seek(clip, frame):
    """Half a frame early, so rounding cannot skip the one wanted. ffmpeg decodes from the keyframe before it."""
    return ["-ss", f"{float((frame - Fraction(1, 2)) / Fraction(clip.rate)):.6f}"] if frame else []


def _raw(path, shape):
    return ["-f", "rawvideo", "-pix_fmt", "grayf32le", "-s", f"{shape[1]}x{shape[0]}", "-r", "25", "-i", str(path)]


def frames(clip, size, out, start=0, count=None, options=(), stabilise=True, workers=None, stitch="optflow", fusion=False, passes=(), lock=False, look=None, denoise=False, shell=False):
    """Render `count` frames from frame `start` to `out`, an ffmpeg output such as frames/%05d.png
    lock: direction lock, which includes FlowState
    stitch: one of STITCH. The flow carries over between frames and starts afresh at `start`, as in the SDK.
    fusion: even out the colours of the lenses at the seam (the SDK's image fusion)
    passes: what the picture goes through after the stitch, in order; see `_chain`
    look: a flat view in place of the panorama, a view.View or a view.Move; the size can then have any shape
    denoise: the SDK's picture denoiser. shell: look for a cooling shell on the camera (coolingshell.on)"""
    if clip.photo:
        return clip.save(size, str(out).replace("%d", "0"), stabilise or lock, stitch, passes, look, fusion, denoise, shell)     # the SDK has no direction lock for photos
    _run(clip, size, out, start, count, options, stabilise, workers, stitch, fusion, False, [*denoiser.passes(size), *passes] if denoise else passes, lock=lock, look=look, shell=shell)


def video(clip, size, out, start=0, count=None, options=None, stabilise=True, workers=None, stitch="optflow", fusion=False, sound="sdk", ten=False, progress=None, passes=(), lock=False, look=None, denoise=False, shell=False):
    """Render `count` frames from frame `start` to a video. The pictures and the sound are those of the SDK's own export; its last
    picture comes twice, so ours does too when it runs to the end of the clip.
    options: ffmpeg's for the encoder, in place of the SDK's (export.encoder). sound: sdk (encoded as the SDK does), copy or none.
    ten: 10 bit video, for a 10 bit clip; others give 8 bits, as in the SDK. passes, lock, look, shell: as for `frames`. denoise: makes 10 bits of a 10 bit clip
    in any case, as in the SDK. progress(n) is called with the number of frames under way."""
    if clip.photo:
        raise ValueError("a photo makes no video")
    if sound not in export.SOUND:
        raise ValueError(f"sound must be one of {', '.join(export.SOUND)}")
    ten = (ten or denoise) and clip.ten_bit
    tags = ["-color_range", "pc" if clip.full_range else "tv", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", color.tag(clip.space[0])]
    _run(clip, size, out, start, count, [*tags, *(export.encoder(clip, ten=ten) if options is None else options)], stabilise, workers, stitch, fusion, True, passes, progress, sound, ten, lock, look, blockdenoise.step(clip, size, start) if denoise else None, shell)


def _export_graph(d, size, ten, ten_out, passes, cut):
    """From [formats] and the picture [passed] on the GPU to [yuv], yuv420p or yuv420p10le. passes: on the picture that comes back from the first YUV.
    In two parts: up to the first YUV picture [y0], and from there. cut: something comes between, see
    detour.graph; the second part begins with [y1] and has another [more]"""
    w, h = size
    cl = lambda k, h: f"program_opencl=source={d}/export.cl:kernel={k}:inputs=2:size={w}x{h}"
    deep = lambda t: "gray16le" if t else "gray"
    # ffmpeg narrows 16 bits to 10 without loss when the low bits repeat the high ones, as pack10 writes them
    plane = ",format=gray10le" if ten_out else ""
    first = [f"[formats]{'null' if cut else 'split'}[f0]{'' if cut else '[more]'};[f0]format={deep(ten)},hwupload[g0]", f"[g0][passed]{cl('pack1', h * 3 // 2)}[y0]"]
    return first, [
            f"[more]split[f1][f2];[f1]format={'rgba64le' if ten_out else 'rgba'},hwupload[g1];[f2]format={deep(ten_out)},hwupload[g2]",
            f"[g1][{'y1' if cut else 'y0'}]{cl('unpack', h)}[r1];[g2][r2]{cl('pack10' if ten_out else 'pack2', h * 3 // 2)},hwdownload,format={deep(ten_out)},split=3[p0][p1][p2]",
            *_chain(d, passes, "r1", "r2"),
            f"[p0]crop={w}:{h}:0:0{plane}[py];[p1]crop={w // 2}:{h // 2}:0:{h}{plane}[pu];[p2]crop={w // 2}:{h // 2}:{w // 2}:{h}{plane}[pv];"
            f"[py][pu][pv]mergeplanes=0x001020:yuv420p{'10le' if ten_out else ''}[yuv]"]


def _chain(d, passes, picture="rgb", end="passed"):
    """Passes after the stitch, from [rgb] to [passed], all on the GPU. A pass is (source, steps): an OpenCL program and its
    kernels in order, each as (kernel, inputs, output, size). Inputs and outputs are names of pictures: `in` is what the pass
    gets, `out` what it must give, any other is its own. Every picture has the format of the stitched one (rgba, 8 or 16 bit)."""
    g, first = [], picture
    for i, (source, steps) in enumerate(passes):
        n = f"{first}{i}"
    return [f"[formats]split=3[f0][f1][f2];[f0]format={'gray16le' if ten else 'gray'},hwupload[g0];[f1]format=rgba,hwupload[g1];[f2]format=gray,hwupload[g2]",
            f"[g0][passed]{cl('pack1', h * 3 // 2)}[y0];[g1][y0]{cl('unpack', h)}[r1];[g2][r1]{cl('pack2', h * 3 // 2)},hwdownload,format=gray,split=3[p0][p1][p2]",
            f"[p0]crop={w}:{h}:0:0[py];[p1]crop={w // 2}:{h // 2}:0:{h}[pu];[p2]crop={w // 2}:{h // 2}:{w // 2}:{h}[pv];[py][pu][pv]mergeplanes=0x001020:yuv420p[yuv]"]


def _chain(d, passes, size, ten):
    """The passes after the stitch, from [rgb] to [passed], all on the GPU. A pass is (source, steps): an OpenCL program and its
    kernels in order, each as (kernel, inputs, output, size). Inputs and outputs are names of pictures: `in` is what the pass
    gets, `out` what it must give, any other is its own. Every picture has the format of the stitched one (rgba, 8 or 16 bit).
    In place of a kernel's name there can be a Python function of a small picture; see tap.Tap. Gives (the graph, the taps)."""
    g, taps, picture = [], [], "rgb"
    for n, (source, steps) in enumerate(passes):
        (d / f"pass{n}.cl").write_text(source)
        label = {"in": picture, "out": f"p{n}out"}
        uses = collections.Counter(i for _, inputs, _, _ in steps for i in inputs)
        for i, many in uses.items():
            label.setdefault(i, f"p{n}{i}")
            g.append(f"[{label[i]}]split={many}" + "".join(f"[p{n}{i}_{k}]" for k in range(many)))
        sizes = {"in": size}
        for kernel, inputs, output, (w, h) in steps:
            sizes[output] = w, h
            taken = ""
            for i in inputs:
                uses[i] -= 1
                taken += f"[p{n}{i}_{uses[i]}]"
            if callable(kernel):
                taps.append(tap.Tap(d / f"tap{len(taps)}", kernel, sizes[inputs[0]], (w, h), ten))
                g += taps[-1].graph(2 + len(taps), taken[1:-1], label[output])
                continue
            g.append(f"{taken}program_opencl=source={d}/pass{n}.cl:kernel={kernel}:inputs={len(inputs)}:size={w}x{h}[{label[output]}]")
        picture = label["out"]
    return [*g, f"[{picture}]null[{end}]"]
    return [*g, f"[{picture}]null[passed]"], taps


def _run(clip, size, out, start, count, options, stabilise, workers, stitch, fuse, video, passes=(), progress=None, sound="none", ten=False, lock=False, look=None, step=None, shell=False):
    if stitch not in STITCH:
        raise ValueError(f"stitch must be one of {', '.join(STITCH)}")
    convert = color.passes(clip.space[1])
    seam = STITCH[stitch]
    looks = seam is not None or fuse
    moving = stabilise or lock or looks or isinstance(look, view.Move) and len(look.keys) > 1
    w, h = size
    left = clip.frames - start
    count = left if count is None else min(count, left)
    if count < 1:
        raise ValueError(f"the clip has {clip.frames} frames")
    _start(clip, size, stabilise, lock, look, coolingshell.on(clip, shell))      # workers are forked from here and share it
    first = _worker.frame(start)                                  # for the shapes, and all there is when nothing moves
    map_rows = first[1].shape[0] + 6 * MAP[1] * fuse
    workers = workers or min(count, max(1, (os.cpu_count() or 2) - 2))
    with tempfile.TemporaryDirectory(prefix="insv-") as d, contextlib.ExitStack() as ends:
        d = Path(d)
        ten_bit = video and clip.ten_bit
        stitched = ten_bit and (ten or not passes and not convert)      # with a pass after it the stitch has 10 bits only in a 10 bit export
        deep = stitched or ten_bit and bool(convert)                    # the pictures' format: the converter always gives 10
        (d / "stitch.cl").write_text(kernels(stitched, look is not None))
        if video:
            (d / "export.cl").write_text(export_kernels(clip.full_range, clip.ten_bit, ten, clip.space[0]))
        rgba = "rgba64le" if deep else "rgba"
        pipes = d / "params", d / "maps"
        if moving:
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
            g.append(sel + (",split[m0][l0];[m0]crop=16:16:0:0" + (",split[formats]" if video else "") + f",format={rgba},hwupload[main];[l0]" if name == "l" else ",") + f"{raw}extractplanes=y+u+v[{name}ya][{name}ua][{name}va]")
            g += [f"[{name}{p}a]format={gray},hwupload[{name}{p}]" for p in "yuv"]
        g += [f"[1:v]{clock},hwupload[params]", f"[2:v]{clock},hwupload[maps]"]
        g.append(f"[main][params][maps][ly][lu][lv][ry][ru][rv]program_opencl=source={d}/stitch.cl:kernel=stitch:inputs=9:size={w}x{h}[rgb]")
        chain = _chain(d, [*(p(size, stitched) for p in passes), *(p(size, deep, stitched) for p in convert)])
        before, after = chain, ["[passed]hwdownload,format=rgba[out]"]
        inputs = []
        if video:
            before, after = _export_graph(d, size, clip.ten_bit, ten, [p(size, ten) for p in color.passes(color.again(clip.space[0]))], bool(step))
            if step:
                end, begin = detour.graph(d, step, size, clip.ten_bit, count)
                before, after = before + end, begin + after
            before = chain + before
            rate = Fraction(clip.rate)
            total = export.length(clip) - start if count == left else count
            after.append(f"[yuv]settb={rate.denominator}/{rate.numerator},setpts=N,tpad=stop_mode=clone:stop={max(0, total - count)},"
                     f"setparams=range={'pc' if clip.full_range else 'tv'}:color_primaries=bt709:color_trc=bt709:colorspace={color.tag(clip.space[0])},setsar=0[out]")
            if sound == "sdk":
                export.sound(clip, start, total, d / "sound.m4a")
                inputs, options = ["-i", str(d / "sound.m4a")], ["-map", f"{2 if isinstance(step, detour.OnCpu) else 3}:a", "-c:a", "copy", *options]
            elif sound == "copy":
                options = ["-map", "0:a:0?", "-c:a", "copy", *options]
            options = [*options, "-t", f"{float(total / rate):.6f}"]
        ffmpeg = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", *_seek(clip, start), "-i", str(clip.path)]
        raws = [*_raw(pipes[0], first[0].shape), *_raw(pipes[1], (map_rows, first[1].shape[1]))]
        end = ["-map", "[out]", "-fps_mode", "passthrough"]
        if step:
            go = lambda: detour.Run(step, [*ffmpeg, *raws, "-filter_complex", ";".join(g + before)],
                                    (ffmpeg, [*inputs, "-filter_complex", ";".join(after), *end, *options, str(out)]), size, clip.rate, clip.ten_bit)
        else:
            go = lambda: subprocess.Popen([*ffmpeg, *raws, *inputs, "-filter_complex", ";".join(g + before + after), *end, *options, str(out)])
        if not moving:
            if code := go().wait():
                raise subprocess.CalledProcessError(code, "ffmpeg")
            return
        chain, taps = _chain(d, [p(size, ten) for p in passes], size, ten)
        g += chain
        for t in taps:
            ends.callback(t.close)
        if not export:
            g.append("[passed]hwdownload,format=rgba[out]")
        else:
            g += _export_graph(d, size, clip.ten_bit)
            rate = Fraction(clip.rate)
            g.append(f"[yuv]settb={rate.denominator}/{rate.numerator},setpts=N,setparams=range={'pc' if clip.full_range else 'tv'}:color_primaries=bt709:color_trc=bt709:colorspace=bt709[out]")
            options = [*options, "-t", f"{float(count / rate):.6f}"]
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", *_seek(clip, start), "-i", str(clip.path),
               *_raw(pipes[0], first[0].shape), *_raw(pipes[1], first[1].shape), *itertools.chain(*(t.input() for t in taps)),
               "-filter_complex", ";".join(g), *itertools.chain(*(t.output() for t in taps)), "-map", "[out]", "-fps_mode", "passthrough", *options, str(out)]
        def ffmpeg():
            p = subprocess.Popen(cmd)
            for t in taps:
                t.follow(p, _Pipe, count)
            return p

        def finish(code):
            if error := next((t.error for t in taps if t.error), None):
                raise error
            if code:
                raise subprocess.CalledProcessError(code, "ffmpeg")
        if not moving:
            return finish(ffmpeg().wait())
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
            if looks:
                jobs = _follow(seam, fuse, pool, clip, start, count, workers)
            else:
                jobs = _ahead((pool.submit(_tables, n) for n in range(start, start + count)), 3 * workers)
            head = next(jobs)                                      # forks the workers before there is a thread
            p = go()
            p = ffmpeg()
            try:
                feeds = [_Pipe(f) for f in pipes]
                for i, tables in enumerate(itertools.chain([head], jobs)):
                    if progress:
                        progress(i)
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
            finish(code)
