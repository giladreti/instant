"""Stitching a clip through ffmpeg: the maps are computed here, the pixels in program_opencl kernels."""
import collections
import contextlib
import fcntl
import gc
import itertools
import json
import multiprocessing
import os
import queue
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import accessory, aistitch, alpha, autostitch, blockdenoise, chip, color, coolingshell, defringe, detour, dynamic, export, flowstate, fusion, gyro, lens, mask, mesh, meta, optflow, parallax, picture, programs, tap, view, watch

F = np.float32
MAP = 200, 100
KERNELS = Path(__file__).parent / "kernels"
STITCH = {"template": None, "optflow": optflow.Seam, "auto": autostitch.Seam, "dynamic": dynamic.Seam, "sdk-ai": aistitch.Seam, "parallax": parallax.Seam}        # what moves the seam
BOTTOM = {"X5": 15., "X6": 15.}                # wider seam at the nadir, degrees


def kernels(ten=False, flat=False):
    """The stitch program. ten: 10 bit output, which only video export has. flat: for a view"""
    return f"#define TEN {int(ten)}\n#define VIEW {int(flat)}\n#define PLAIN {'1.1f' if flat else '2.0f'}\n" \
        + "".join((KERNELS / n).read_text() for n in ("mesa.cl", "view.cl", "stitch.cl"))


def _table(name, v):
    return f"constant float {name}[] = {{{', '.join(float(x).hex() + 'f' for x in v)}}};\n"


def pack_kernels(full_range, ten, space, alone=True):
    """What a kernel needs that gives the first yuv picture itself. alone: the program is not `kernels`"""
    return (f"#undef TEN\n#define TEN {int(ten)}\n" + (KERNELS / "mesa.cl").read_text() if alone else "") + _table("RGB2YUV1", color.to_yuv(full_range, ten, space)) + (KERNELS / "pack.cl").read_text()


def export_kernels(full_range, ten, ten_out=False, space="bt709", flat=False):
    """The stitch program with the passes of a video export. ten: the passes before the last have 10 bits; ten_out: all have. space: the clip's matrix"""
    back = ten_out and not color.passes(color.again(space))          # a second conversion gets 8 bits, as the first does without a 10 bit export
    return f"#define TEN_OUT {int(ten_out)}\n#define TEN_BACK {int(back)}\n" + kernels(ten, flat) + pack_kernels(full_range, ten, space, False) + _table("RGB2YUV2", color.to_yuv(full_range, ten_out, color.encoded(space))) \
        + _table("YUV2RGB", color.back(full_range, ten, space)) + (KERNELS / "export.cl").read_text()


def own_kernels(clip, size, stitched, ten, flat, fused, denoise, side=1, small=False, pack=False):
    """The program of chip.Run in place of all these: own.cl. stitched: the stitch gives 10 bits; ten: the export does. fused: with image fusion. denoise: a detour.OnGpu's `defines` or ''. side, small, pack: see its stitch_near"""
    return f"#define STITCH_TEN {int(stitched)}\n#define FUSED {int(fused)}\n#define PARAMS {72 if flat else max(*size, 72)}\n#define DENOISE {int(bool(denoise))}\n#define SIDE {side}\n#define SMALL {int(small)}\n#define PACK {int(pack)}\n{denoise}" \
        + export_kernels(clip.full_range, clip.ten_bit, ten, clip.space[0], flat) + (KERNELS / "own.cl").read_text()


def params(size, cells, rotation, colour, box, map_size, src):
    """The kernel's `params` image, float32 (9, width)"""
    w, h = size
    p = np.zeros((9, max(w, h, 72)), F)
    x, y = mesh.axis(w, cells[0]), mesh.axis(h, cells[1])
    p[:4, :w], p[4:8, :h] = x.T, y.T
    p[8, :59] = np.concatenate([np.ravel(rotation), colour, box, map_size, src, mesh.slopes(x, y)])
    return p


def maps(uv, weight, gains=None):
    """The kernel's `maps` image: the four planes of the lens map and the left lens's weight, stacked. gains: from Fusion, six more, narrower than a finer lens map"""
    more = [np.pad(g[..., i], ((0, 0), (0, weight.shape[1] - g.shape[1]))) for g in gains for i in (2, 1, 0)] if gains else []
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
    fog = None             # a fog.Fog takes the veil of a fogged lens off the decoded pictures
    lateral = None         # defringe.measure's tables take each lens's colour shift out of its pictures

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
        if not s:
            raise ValueError("there are no pictures in this clip: the recording is empty or was cut off")
        if len(s) < 2:
            raise NotImplementedError("both lenses in one video track")
        v = s[0]
        return cls(Path(path), m, meta.camera(m), (v["width"], v["height"]), v["r_frame_rate"], v.get("color_range") == "pc" or v["pix_fmt"].startswith("yuvj"),
                   v["pix_fmt"], int(v.get("nb_frames", 0)), v.get("duration_ts", 0) * Fraction(v["time_base"]), int(v.get("bit_rate", 0)), a[0]["channels"] if a else 0,
                   color.space(v.get("color_space"), v.get("color_primaries"), v.get("color_transfer")))


class Template:
    """The kernel's inputs, frame by frame, for a template stitch. Without FlowState every frame has the same ones."""

    def __init__(self, clip, size, stabilise=True, lock=False, look=None, shell=False, lamp=None):
        self.lamp = lamp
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
        if (stabilise or lock) and not gyro.usable(clip.path):                 # so does the SDK without gyro data
            print("instant: the clip has no usable gyro data, so it is not stabilised", file=sys.stderr, flush=True)
            stabilise = lock = False
        self.stabiliser = flowstate.Stabiliser(clip.path, clip.meta, L, clip.size, MAP, clip.frames if lock else None, clip.photo) if stabilise or lock else None

    def geometry(self, n):
        """(lens maps, view matrix)"""
        return self.stabiliser.frame(n) if self.stabiliser else (self.uv, np.eye(4))

    def attitude(self, n):
        return self.stabiliser.attitude(n) if self.stabiliser else (0, 0, 0, 1)

    def merge(self, uv, moved=False):
        return flowstate.merge(*uv, moved) if self.stabiliser else lens.merge(*uv, self.src[0], moved)

    def tables(self, uv, rotation, n=0, moved=False, gains=None, field=None):
        """(params, maps), and the gains with a lamp. n: the frame, for a moving view and the lamp. moved: whether a stitch has moved the seam in uv. field: from parallax.Seam"""
        table = self.merge(uv, moved)
        weight = alpha.weights(self.lenses, uv, self.masks, MAP, bottom=self.bottom)
        if field is not None:
            table, weight = parallax.refine(table, weight, field)
        more = [self.lamp.texture(n)] if self.lamp else []
        points = weight.shape[::-1]
        if not self.look:
            return params(self.size, self.cells, rotation, self.colour, self.box, points, self.src), maps(table, weight, gains), *more
        look = self.look.at(float(n / self.rate))
        p = np.zeros((9, 72), F)
        p[8, :39] = np.concatenate([np.ravel(rotation), self.colour, [view.box(look, self.size, self.src[1], self.lenses[0].fov)] * 2, points, self.src])
        p[8, 59:] = view.numbers(look, self.size)
        return p, maps(table, weight, gains), *more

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


class _Pipe(chip.Feed, threading.Thread):
    """Writes one of ffmpeg's inputs. Each has its own thread: ffmpeg reads from the first before it opens the second."""

    def __init__(self, path, size=64, start=True):
        """size: how many may wait, 0 for any number"""
        threading.Thread.__init__(self, daemon=True)
        chip.Feed.__init__(self, size)
        self.path = path
        if start:
            self.start()

    start = threading.Thread.start

    def run(self):
        try:
            with open(self.path, "wb", buffering=0) as f:
                while (data := self.queue.get()) is not None:
                    f.write(data)
        except BrokenPipeError:       # ffmpeg stopped; its exit status says why
            self.broken = True

    def release(self):
        """Nobody reads any more: ends the thread, wherever it waits"""
        super().release()
        with contextlib.suppress(OSError):
            os.close(os.open(self.path, os.O_RDONLY | os.O_NONBLOCK))
        with contextlib.suppress(queue.Full):
            self.queue.put_nowait(None)


def _ahead(jobs, n):
    """Results of a generator of futures, in order, keeping up to n of them in flight"""
    waiting = collections.deque()
    for job in jobs:
        waiting.append(job)
        if len(waiting) >= n:
            yield waiting.popleft().result()
    while waiting:
        yield waiting.popleft().result()


def _on_gpu(clip):
    """ffmpeg's options to decode on the GPU, [] to do it on the CPU. The pictures are the same: the standard leaves decoders no freedom.
    One thread: with more, some drivers answer "HW busy" and lose pictures, and it is slower. INSTANT_DECODE=cpu turns it off."""
    how = os.environ.get("INSTANT_DECODE", "auto")
    if how not in ("auto", "cpu"):
        raise ValueError("INSTANT_DECODE must be auto or cpu")
    return ["-threads", "1", "-hwaccel", "vaapi"] if how == "auto" and Path("/dev/dri/renderD128").exists() else []


@contextlib.contextmanager
def _alone(wait=False):
    """Whether this is the only instant of this user that decodes on the GPU now. Intel's video engine hangs when two programs decode
    large pictures at once, which costs each of them many seconds; the CPU is quicker then."""
    with open(Path(tempfile.gettempdir()) / f"instant-decoder-{os.getuid()}", "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)      # closing is not enough: the workers have been forked with the file open


def _decoded(clip, start, count, run=None):
    """The pictures of both lenses, left first: y, u and v, each (2, height, width). run: who gets them; a chip.Run has memory for them, and perhaps a decoder"""
    pictures = _from_file(clip, start, count, run)
    if getattr(run, "decoder", None):
        pictures = _beside(pictures, 2)
    fog = getattr(clip, "fog", None)
    return fog.pictures(pictures, start) if fog else pictures


def _beside(things, n):
    """What a generator gives, made in a thread of its own while the last is still in use. n: how many may wait"""
    ready, over = queue.Queue(n), threading.Event()

    def give(*a):
        while not over.is_set():
            with contextlib.suppress(queue.Full):
                return ready.put(a, timeout=.2)

    def work():
        try:
            for thing in things:
                give(thing, None)
                if over.is_set():
                    break
                del thing
            give(None, None)
        except BaseException as e:
            give(None, e)
        finally:
            things.close()
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    try:
        while (got := ready.get())[0] is not None:
            yield got[0]
            del got
        if got[1]:
            raise got[1]
    finally:
        over.set()
        if not sys.is_finalizing():            # then other threads no longer run
            thread.join(5)


def _from_file(clip, start, count, run=None):
    done, gpu, room, own = 0, _on_gpu(clip), getattr(run, "room", None), getattr(run, "decoder", None)
    if gpu:
        with _alone() as alone:
            for planes in (own.pictures(clip, start, count) if own else _decode(clip, start, count, gpu, room)) if alone else ():
                if planes is None:             # the GPU failed: go on from here without it
                    if own:
                        print(f"instant: the GPU could not decode frame {start + done}, the CPU goes on from there: {own.said}", file=sys.stderr)
                    break
                yield planes
                done += 1
    if done < count:
        yield from _decode(clip, start + done, count - done, (), room)


def _decode(clip, start, count, gpu=(), room=None):
    """gpu: gives None and ends if anything at all goes wrong, as ffmpeg only leaves out a picture it did not get, and calls that a success"""
    w, h = clip.size
    g = ";".join(f"[0:v:{t}]trim=end_frame={count},format={clip.pix_fmt}[{n}]" for n, t in (("l", 1), ("r", 0)))
    kind = np.dtype("<u2" if clip.ten_bit else "u1")
    shapes = [(2, h, w)] + [(2, h // 2, w // 2)] * 2
    sizes = [int(np.prod(s)) * kind.itemsize for s in shapes]
    room = room or (lambda size: np.empty(size, np.uint8))
    with tempfile.TemporaryFile() as said:
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", *gpu, *_seek(clip, start), "-i", str(clip.path), "-filter_complex", g + ";[l][r]vstack=shortest=1[o]",
                              "-map", "[o]", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", clip.pix_fmt, "-"], stdout=subprocess.PIPE, stderr=said if gpu else None)
        try:
            for i in range(count):
                planes, data = [], None                              # their memory may be wanted for this one
                for data, shape in zip(np.split(room(sum(sizes)), np.cumsum(sizes)[:-1]), shapes):
                    with watch.answering(p):
                        got = p.stdout.readinto(data)
                    if got == data.size:
                        data.flags.writeable = False                 # others look at it, too
                        planes.append(data.view(kind).reshape(shape))
                if gpu and (len(planes) < 3 or os.fstat(said.fileno()).st_size):
                    said.seek(0)
                    why = said.read(300).decode(errors="replace").split("\n")[0] or "it stopped"
                    print(f"instant: the GPU could not decode frame {start + i}, the CPU goes on from there: {why}", file=sys.stderr)
                    yield None
                    return
                if len(planes) < 3:
                    raise ValueError(f"could not decode frame {start + i}")
                yield planes
        finally:
            p.kill()
            p.wait()
            p.stdout.close()


def _follow(kind, fuse, pool, clip, start, count, workers, ends, seen, decoded=None):
    """Tables of a stitch that looks at the pictures: `kind` moves the seam, `fuse` evens out the colours.
    Maps and weights are made in parallel, what depends on earlier frames in order in between.
    seen: gets the planes of each picture, for the stitch; decoded(): the pictures, if not simply those of the clip"""
    ours = kind is parallax.Seam
    seam = parallax.of(_worker) if ours else kind and kind(_worker.lenses, clip.camera, _worker.uv, shell=_worker.shell)
    if seam and not ours:
        seam.fixed = not _worker.stabiliser
        seam.cycling = bool(_worker.stabiliser) and gyro.cycling(clip.path)
        ends.callback(seam.close)
    fuser = fuse and fusion.Fusion(clip.camera, clip.ten_bit, clip.full_range, clip.space[0])
    geometry = _ahead((pool.submit(_geometry, n) for n in range(start, start + count)), 2 * workers)

    # The fusion of a frame goes on beside the seam of the next one: neither needs the other's memory. One thread keeps the frames in order.
    after = ThreadPoolExecutor(1) if fuser else None
    if fuser:
        ends.callback(after.shutdown, cancel_futures=True)

    def finish(uv, rotation, n, moved, field, planes):
        table = _worker.merge(uv, moved)
        gains = fuser.frame(fusion.lenses(parallax.coarse(table, field) if ours else table), list(zip(*planes)))
        return pool.submit(_finish, uv, rotation, n, moved, gains, field)

    def pictures():
        """The planes, and as the seam search and the fusion are to see them"""
        source = decoded() if decoded else _decoded(clip, start, count)
        lamp = _worker.lamp
        pairs = ((p, lamp.correct(p, n) if lamp else p) for n, p in enumerate(source, start))
        try:
            yield from _beside(pairs, 2) if lamp else pairs
        finally:
            with contextlib.suppress(ValueError):                  # a thread that did not end still has it
                source.close()

    def jobs():
        for n, (uv, rotation), (planes, lit) in zip(itertools.count(start), geometry, pictures()):
            for plane in planes:
                seen(plane)
            field, planes = None, lit
            if ours:
                field = seam.frame(uv, planes[0])
            elif seam:
                moved = seam.frame([m[..., :2] for m in uv], planes[0], _worker.attitude(n))
                uv = [np.dstack([a, m[..., 2]]) for a, m in zip(moved, uv)]
            moved = bool(seam) and not ours
            yield after.submit(finish, uv, rotation, n, moved, field, planes) if fuser else pool.submit(_finish, uv, rotation, n, moved, None, field)
    done = _ahead(jobs(), min(workers, 4))              # as many decoded pictures wait for the stitch
    return (f.result() for f in done) if fuser else done


def _seek(clip, frame):
    """Half a frame early, so rounding cannot skip the one wanted. ffmpeg decodes from the keyframe before it."""
    return ["-ss", f"{float((frame - Fraction(1, 2)) / Fraction(clip.rate)):.6f}"] if frame else []


def _raw(path, shape):
    return ["-f", "rawvideo", "-pix_fmt", "grayf32le", "-s", f"{shape[1]}x{shape[0]}", "-r", "25", "-i", str(path)]


def frames(clip, size, out, start=0, count=None, options=(), stabilise=True, workers=None, stitch="optflow", fusion=False, passes=(), lock=False, look=None, shell=False, lamp=None):
    """Render `count` frames from frame `start` to `out`, an ffmpeg output such as frames/%05d.png
    lock: direction lock, which includes FlowState
    stitch: one of STITCH. The flow carries over between frames and starts afresh at `start`, as in the SDK.
    fusion: even out the colours of the lenses at the seam (the SDK's image fusion)
    passes: what the picture goes through after the stitch, in order; see `_chain`
    look: a flat view in place of the panorama, a view.View or a view.Move; the size can then have any shape
    shell: look for a cooling shell on the camera (coolingshell.on)
    lamp: our own deflicker, a lampflicker.Lamp; works on the decoded pictures"""
    if clip.photo:
        return clip.save(size, str(out).replace("%d", "0"), stabilise or lock, stitch, passes, look, fusion, False, shell)     # the SDK has no direction lock for photos
    _run(clip, size, out, start, count, options, stabilise, workers, stitch, fusion, False, passes, lock=lock, look=look, shell=shell, lamp=lamp)


def tags(clip):
    """ffmpeg's options that say what the colours of a video mean"""
    return ["-color_range", "pc" if clip.full_range else "tv", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", color.tag(clip.space[0])]

def video(clip, size, out, start=0, count=None, options=None, stabilise=True, workers=None, stitch="optflow", fusion=False, sound="sdk", ten=False, progress=None, passes=(), last=(), lock=False, look=None, denoise=False, shell=False, deflicker=None, lamp=None):
    """Render `count` frames from frame `start` to a video. The pictures and the sound are those of the SDK's own export; its last
    picture comes twice, so ours does too when it runs to the end of the clip.
    options: ffmpeg's for the encoder, in place of the SDK's (export.encoder). sound: sdk (encoded as the SDK does), copy or none.
    ten: 10 bit video, for a 10 bit clip; others give 8 bits, as in the SDK. passes, lock, look, shell, lamp: as for `frames`. last: what its
    first YUV form goes through; see `_chain`. denoise: makes 10 bits of a 10 bit clip
    in any case, as in the SDK. deflicker: sdkdeflicker.step, comes after it. progress(n) is called with the number of frames under way."""
    if clip.photo:
        raise ValueError("a photo makes no video")
    if sound not in export.SOUND:
        raise ValueError(f"sound must be one of {', '.join(export.SOUND)}")
    ten = (ten or denoise) and clip.ten_bit
    _run(clip, size, out, start, count, [*tags(clip), *(export.encoder(clip, ten=ten) if options is None else options)], stabilise, workers, stitch, fusion, True, passes, progress, sound, ten, lock, look, [s for s in (blockdenoise.step(clip, size, start) if denoise else None, deflicker) if s], shell, last, lamp)


def _export_graph(d, program, size, ten, ten_out, passes, cut):
    """From [formats] and the picture [passed] on the GPU to [out], a grey picture with the bytes of yuv420p or yuv420p10le. passes: on the picture that comes back from the first YUV.
    program: export_kernels. In two parts: up to the first YUV picture [packed], one grey picture (see export.cl), and from it [y0] after the last passes. cut: something comes between, see
    detour.graphs; the second part begins with [y1] and has another [more]"""
    w, h = size
    cl = lambda k, h: f"program_opencl=source={program}:kernel={k}:inputs=2:size={w}x{h}"
    deep = lambda t: "gray16le" if t else "gray"
    first = [f"[formats]{'null' if cut else 'split'}[f0]{'' if cut else '[more]'};[f0]format={deep(ten)},hwupload[g0]", f"[g0][passed]{cl('pack1', h * 3 // 2)}[packed]"]
    return first, [
            f"[more]split[f1][f2];[f1]format={'rgba64le' if ten_out else 'rgba'},hwupload[g1];[f2]format={deep(ten_out)},hwupload[g2]",
            f"[g1][{'y1' if cut else 'y0'}]{cl('unpack', h)}[r1];[g2][r2]{cl('pack10' if ten_out else 'pack2', h * 3 // 2)},hwdownload,format={deep(ten_out)}[out]",
            *_chain(d, passes, size, "rgba", "r1", "r2")[0]]


def _own(p, size, ten, form):
    """A pass for `_more`. form: of the pictures, if the kernels that do the same with less work are wanted"""
    return p.own(size, ten) if hasattr(p, "own") else p.quick(size, ten, form) if form and hasattr(p, "quick") else p(size, ten)


def _more(steps, passes, picture):
    """Adds passes to chip.Steps, as `_chain` does for ffmpeg, and gives the name of the last picture. NotImplementedError if one is not made for that"""
    for n, one in enumerate(passes):
        if isinstance(one, list):                                     # chip.Steps already
            name = lambda i: (name(i[0]), i[1]) if isinstance(i, tuple) else picture if i == "in" else i[1:] if i[0] == "/" else f"{picture}/{n}{i}"
            steps.extend([s._replace(inputs=[name(i) for i in s.inputs], output=tuple((name(o), *more) for o, *more in s.output) if isinstance(s.output, tuple) else name(s.output)) for s in one])
            picture = name("out")
            continue
        source, some = one
        name = {"in": picture}
        for kernel, inputs, output, to in some:
            if callable(kernel) or "," in kernel:
                raise NotImplementedError
            name[output] = f"{picture}/{n}{output}"
            steps.append(chip.Step(source, kernel, [name[i] for i in inputs], name[output], to))
        picture = name["out"]
    return picture


def _files(out, size, options):
    """Writes numbered pictures here, if it can; ffmpeg takes seconds for a large PNG"""
    out, first = Path(out), "".join(options[1:2])
    write = picture.KINDS.get(out.suffix)
    if not write or "%d" not in out.name or options != ["-start_number", first]:
        return None

    def take(pictures):
        for n, a in enumerate(pictures, int(first)):
            write(out.with_name(out.name.replace("%d", str(n))), a.reshape(size[1], size[0], 4))
    return chip.Taker(take)


def _named_out(steps):
    end = steps[-1]
    return [*steps[:-1], end._replace(output=tuple(("out", *more) for _, *more in end.output) if isinstance(end.output, tuple) else "out")]


def through(a, passes):
    """A picture, uint8 RGBA (h, w, 4), as it is after these passes"""
    h, w = a.shape[:2]
    if not passes:
        return a
    if chip.wanted():
        steps = []
        with contextlib.suppress(NotImplementedError):
            _more(steps, [_own(p, (w, h), False, "rgba") for p in passes], "in")
            if out := chip.one(a, _named_out(steps)):
                return out[0].reshape(h, w, 4)
    with tempfile.TemporaryDirectory(prefix="instant-") as d:
        chain, _ = _chain(Path(d), [p((w, h), False) for p in passes], (w, h), "rgba")
        out = subprocess.run(["ffmpeg", "-v", "error", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-i", "-", "-filter_complex",
                              ";".join(["[0:v]hwupload[rgb]", *chain, "[passed]hwdownload,format=rgba[out]"]), "-map", "[out]", "-f", "rawvideo", "-"], input=a.tobytes(), stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(h, w, 4)


def _steps(clip, size, stitched, deep, ten, flat, passes, convert, last, cuts, points=MAP, fused=False, lamp=None, video=True):
    """All of the above for chip.Run in place of ffmpeg, or None if something in it is not made for that. stitched, deep, points: see `_run`. With a cut there are two lists. video: else the pictures stay RGB"""
    if len(cuts) > 1 or not all(isinstance(c, detour.OnGpu) for c in cuts):
        return None
    (w, h), whole, form, gray = size, (size[0], size[1] * 3 // 2), "rgba64le" if deep else "rgba", lambda t: "gray16le" if t else "gray"
    planes, steps = [f"{l}{p}" for l in "lr" for p in "yuv"], []
    if lamp:
        steps, planes = lamp.steps()
    if clip.lateral is not None:
        more, planes = defringe.lateral_steps(clip, clip.lateral, "c" * bool(lamp))
        steps += more
    # Where nothing comes between them, the kernels of own.cl do the same with less work
    quick = not (video and (last or color.passes(color.again(clip.space[0])) or w % 8 or h % 2) or any(c.defines is None for c in cuts)) and os.environ.get("INSTANT_KERNELS") != "ffmpeg"
    if quick:
        low, luma, chroma = (w // 2, h // 2), gray(clip.ten_bit), "ya16le" if clip.ten_bit else "ya8"
        yuv, small, pack = [("luma", luma, size), ("chroma", chroma, low)], bool(passes) and hasattr(passes[0], "quick"), video and not passes and not convert
        side = 4 if small else 1 if w % 2 or h % 2 else 2
        own = own_kernels(clip, size, stitched, ten, flat, fused, "".join(c.defines for c in cuts), side, small, pack)
        step = lambda kernel, inputs, work, *outputs: steps.append(chip.Step(own, kernel, inputs, outputs, work))
        long = max(w, h, 72), 2
        if not flat:
            step("mesh_points", ["params"], long, ("mesh", "rgbaf32le", long))
        step("lens_points", ["maps"], points, ("points", "rgbaf32le", points))
        step("weight_points", ["maps"], points, ("weight", "grayf32le", points))
        if fused:
            step("gain_points", ["maps"], (MAP[0], 2 * MAP[1]), ("gain", "rgbaf32le", (MAP[0], 2 * MAP[1])))
        step("stitch_near", ["=params", "points" if flat else "mesh", "points", "weight", *["gain"] * fused, *planes], (w // side, h // side), *(yuv if pack else [("rgb", form, size)]), *[("small", form, (w // 4, h // 4))] * small)
    else:
        steps.append(chip.Step(kernels(stitched, flat), "stitch", [planes[0], "params", "maps", *planes], "rgb", size, form))

    program = export_kernels(clip.full_range, clip.ten_bit, ten, clip.space[0])
    try:
        made = [_own(p, size, stitched, quick and form) for p in passes]
        if quick and small:                                           # what would be a picture between two kernels is none, where one can do the work of both
            last_too = video and not convert and len(passes) == 1
            made[0] = passes[0].quick(size, stitched, form, True, last_too and (pack_kernels(clip.full_range, clip.ten_bit, clip.space[0]), luma, chroma))
            pack = pack or last_too
        rgb = _more(steps, [*made, *(p(size, deep, stitched) for p in convert)], "rgb")
        if not video:
            return _named_out(steps)
        if quick:
            if not pack:
                step("pack_near", [rgb], low, *yuv)
            first, seen = [], ("luma", "chroma")
            for c in cuts:
                step("shrink_near", ["luma"], (w // 8, h // 2), ("=half", "gray", low))
                first, steps = steps, []
                others = lambda name: [(name, c.frames // 2 - k) for k in range(c.frames)]
                step("average_luma", [*others("luma"), "=numbers"], (w // 4, h // 2), ("luma2", luma, size))
                step("average_chroma", [*others("chroma"), "=numbers"], (w // 4, h // 2), ("chroma2", chroma, low))
                seen = "luma2", "chroma2"
            step("finish_near", seen, (w // 4, h // 2), ("=out", gray(ten), whole))
            return [first, steps] if cuts else steps
        steps.append(chip.Step(program, "pack1", [rgb, rgb], "yuv", whole, gray(clip.ten_bit)))
        yuv = _more(steps, [p(size, clip.ten_bit) for p in last], "yuv")
        first = []
        for c in cuts:
            first, steps = [*steps, chip.Step(c.source, "shrink", [yuv], "half", (w // 2, h // 2))], []
            others = [(yuv, c.frames // 2 - k) for k in range(c.frames)]
            steps.append(chip.Step(c.source, "average", [*others, "numbers"], "steady", whole, gray(clip.ten_bit)))
            yuv = "steady"
        steps.append(chip.Step(program, "unpack", [yuv, yuv], "again", size, "rgba64le" if ten else "rgba"))
        rgb = _more(steps, [p(size, ten) for p in color.passes(color.again(clip.space[0]))], "again")
    except NotImplementedError:
        return None
    steps.append(chip.Step(program, "pack10" if ten else "pack2", [rgb, rgb], "out", whole, gray(ten)))
    return [first, steps] if cuts else steps


def _chain(d, passes, size, form, picture="rgb", last="passed", used=0):
    """The passes after the stitch, from [picture] to [last], all on the GPU. A pass is (source, steps): an OpenCL program and its
    kernels in order, each as (kernel, inputs, output, size). Inputs and outputs are names of pictures: `in` is what the pass
    gets, `out` what it must give, any other is its own. Every picture has the format of the first one, `form` (rgba, 8 or 16 bit).
    A kernel with a comma in it is a chain of ffmpeg's own filters instead, and may change the format for the kernels after it.
    In place of a kernel's name there can be a Python function of a small picture; see tap.Tap. used: how many there are already.
    Gives (the graph, the taps)."""
    g, taps = [], []
    for n, (source, steps) in enumerate(passes):
        n = f"{last}{n}"
        program = programs.file(d, n, source)
        label = {"in": picture, "out": f"{n}out"}
        uses = collections.Counter(i for _, inputs, _, _ in steps for i in inputs)
        for i, many in uses.items():
            label.setdefault(i, f"{n}{i}")
            g.append(f"[{label[i]}]split={many}" + "".join(f"[{n}{i}_{k}]" for k in range(many)))
        sizes = {"in": size}
        for kernel, inputs, output, (w, h) in steps:
            sizes[output] = w, h
            taken = ""
            for i in inputs:
                uses[i] -= 1
                taken += f"[{n}{i}_{uses[i]}]"
            if callable(kernel):
                taps.append(tap.Tap(d / f"tap{used + len(taps)}", kernel, sizes[inputs[0]], (w, h), form))
                g += taps[-1].graph(2 + used + len(taps), taken[1:-1], label[output])
                continue
            step = kernel if "," in kernel else f"program_opencl=source={program}:kernel={kernel}:inputs={len(inputs)}:size={w}x{h}"
            g.append(f"{taken}{step}[{label[output]}]")
        picture = label["out"]
    return [*g, f"[{picture}]null[{last}]"], taps


def _run(clip, size, out, start, count, options, stabilise, workers, stitch, fuse, video, passes=(), progress=None, sound="none", ten=False, lock=False, look=None, cuts=(), shell=False, last=(), lamp=None):
    if stitch not in STITCH:
        raise ValueError(f"stitch must be one of {', '.join(STITCH)}")
    convert = color.passes(clip.space[1])
    seam = STITCH[stitch]
    looks = seam is not None or fuse
    moving = stabilise or lock or looks or lamp is not None or isinstance(look, view.Move) and len(look.keys) > 1
    w, h = size
    left = clip.frames - start
    count = left if count is None else min(count, left)
    if count < 1:
        raise ValueError(f"the clip has {clip.frames} frames")
    _start(clip, size, stabilise, lock, look, coolingshell.on(clip, shell), lamp)      # workers are forked from here and share it
    first = _worker.frame(start)                                  # for the shapes, and all there is when nothing moves
    points = parallax.fine(MAP) if seam is parallax.Seam else MAP
    map_shape = 5 * points[1] + 6 * MAP[1] * fuse, points[0]
    workers = workers or min(count, max(1, (os.cpu_count() or 2) - 2))
    with tempfile.TemporaryDirectory(prefix="instant-") as d, contextlib.ExitStack() as ends:
        d = Path(d)
        ten_bit, part = video and clip.ten_bit, None
        stitched = ten_bit and (ten or not passes and not convert)      # with a pass after it the stitch has 10 bits only in a 10 bit export
        deep = stitched or ten_bit and bool(convert)                    # the pictures' format: the converter always gives 10
        stitcher = programs.file(d, "stitch", kernels(stitched, look is not None))
        rgba = "rgba64le" if deep else "rgba"
        pipes, pictures = [d / "params", d / "maps", d / "gains"][:len(first)], d / "pictures"
        os.mkfifo(pictures)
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
        lw, lh = clip.size
        g.append(f"[PICTURES:v]{clock},format={clip.pix_fmt},split[both0][both1]")
        for i, name in enumerate("lr"):
            sel = f"[both{i}]crop={lw}:{lh}:0:{i * lh}"
            g.append(sel + (",split[m0][l0];[m0]crop=16:16:0:0" + (",split[formats]" if video else "") + f",format={rgba},hwupload[main];[l0]" if name == "l" else ",") + f"{raw}extractplanes=y+u+v[{name}ya][{name}ua][{name}va]")
            g += [f"[{name}{p}a]format={gray},hwupload[{name}{p}]" for p in "yuv"]
        g += [f"[1:v]{clock},hwupload[params]", f"[2:v]{clock},hwupload[maps]"]
        made = "c" if lamp else ""
        if clip.lateral is not None:
            g += defringe.lateral(clip, d, clip.lateral, made)
            made = "x"
        planes = "".join(f"[{l}{p}{made}]" for l in "lr" for p in "yuv")
        g.append(f"[main][params][maps]{planes}program_opencl=source={stitcher}:kernel=stitch:inputs=9:size={w}x{h}[rgb]")
        chain, taps = _chain(d, [*(p(size, stitched) for p in passes), *(p(size, deep, stitched) for p in convert)], size, rgba)
        for t in taps:
            t.unit = 257 if deep and not stitched else 1              # 8 bits in a picture of 16
        before, after = chain, ["[passed]hwdownload,format=rgba[out]"]
        if video:
            program = programs.file(d, "export", export_kernels(clip.full_range, clip.ten_bit, ten, clip.space[0]))
            before, after = _export_graph(d, program, size, clip.ten_bit, ten, [p(size, ten) for p in color.passes(color.again(clip.space[0]))], bool(cuts))
            more, late = _chain(d, [p(size, clip.ten_bit) for p in last], (w, h * 3 // 2), "gray16le" if clip.ten_bit else "gray", "packed", "y0", len(taps))
            before, taps = before + more, taps + late
            if cuts:
                end, between, begin = detour.graphs(d, cuts, size, clip.ten_bit, count)
                before, after = before + end, begin + after
            before = chain + before
            rate = Fraction(clip.rate)
            total = export.length(clip) - start if count == left else count
            device, there = export.on_gpu(options, clip, ten)
            inputs, plain = [*_seek(clip, start), "-i", str(clip.path)], options           # for its sound and what it says about itself
            if sound == "sdk":
                export.sound(clip, start, total, d / "sound.m4a")
                inputs, options = [*inputs, "-i", str(d / "sound.m4a")], ["-map", "2:a", "-c:a", "copy", *options]
            elif sound == "copy":
                options = ["-map", "1:a:0?", "-c:a", "copy", *options]
            part = out if isinstance(out, export.Part) else None
            direct, out = part or export.direct(plain, clip, size, ten, inputs, options[:len(options) - len(plain)], count, total, out), part.fifo if part else out
            coder = ["ffmpeg", "-v", "error", "-nostdin", "-y", *device, *(["-filter_hw_device", "va"] if device else []), "-f", "rawvideo", "-pix_fmt", "yuv420p10le" if ten else "yuv420p",
                     "-s", f"{w}x{h}", "-r", str(rate), "-thread_queue_size", "1", "-i", "pipe:0", *inputs, "-filter_complex",
                     f"[0:v]settb={rate.denominator}/{rate.numerator},setpts=N,tpad=stop_mode=clone:stop={max(0, total - count)},"
                     f"setparams=range={'pc' if clip.full_range else 'tv'}:color_primaries=bt709:color_trc=bt709:colorspace={color.tag(clip.space[0])},setsar=0{there}[out]",
                     "-map", "[out]", "-map_metadata", "1", "-metadata", "creation_time=", "-fps_mode", "passthrough", *options, "-t", f"{float(total / rate):.6f}", str(out)]
        for t in taps:
            ends.callback(t.close)
        ffmpeg = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", *_seek(clip, start), "-i", str(clip.path)]
        raws = [*_raw(pipes[0], first[0].shape), *_raw(pipes[1], map_shape), *itertools.chain(*(t.input() for t in taps)),
                "-thread_queue_size", "1", "-f", "rawvideo", "-pix_fmt", clip.pix_fmt, "-s", f"{lw}x{2 * lh}", "-r", str(clip.rate), "-i", str(pictures)]          # the encoder goes by this rate
        g[0] = g[0].replace("PICTURES", str(3 + len(taps)))
        if lamp:                                                      # one input more, the last
            g += [f"[{4 + len(taps)}:v]{clock},hwupload[gains]", *lamp.filters(d)]
            raws += _raw(pipes[2], first[2].shape)
        seen = [*itertools.chain(*(t.output() for t in taps))]
        head = [*ffmpeg, *raws, "-filter_complex"]
        if cuts:
            launch = lambda: detour.Run(cuts, [*head, ";".join(g + before), *seen], between, (ffmpeg, ["-filter_complex", ";".join(after)], coder), size, clip.rate, clip.ten_bit)
        elif video:
            launch = lambda: detour.Apart([*head, ";".join(g + before + after), *seen], coder)
        else:
            launch = lambda: subprocess.Popen([*head, ";".join(g + before + after), *seen, "-map", "[out]", "-fps_mode", "passthrough", *options, str(out)])
            direct, coder = _files(out, size, options), ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(clip.rate), "-i", "pipe:0", "-fps_mode", "passthrough", *options, str(out)]
        # What this process can do itself goes without that ffmpeg; its pipes then stay unused
        steps = _steps(clip, size, stitched, deep, ten, look is not None, passes, convert, last, cuts, points, fuse, lamp, video) if not taps and chip.wanted() else None
        if steps is None:
            chip.left("not everything that is on can be done there")

        def go(pool=None):
            nonlocal shown
            names = [((f"l{p}", f"r{p}"), (s, t)) for p, s, t in (("y", lh, lw), ("u", lh // 2, lw // 2), ("v", lh // 2, lw // 2))]
            tables = [("params", first[0]), ("maps", np.broadcast_to(np.float32(0), map_shape) if moving else first[1]), *(("gains", a) for a in first[2:])]
            p = steps and chip.start(names, "gray16le" if clip.ten_bit else "gray", tables, steps, count, direct or coder, moving, 0 if looks else 3, *cuts, decode=bool(_on_gpu(clip)) and clip.size[0] % 16 == clip.size[1] % 2 == 0)
            if p:
                ends.callback(p.close)
                shown = p.pictures
                return p, p.tables, watch.Watch(p, [*p.tables, shown], pool)
            if part:
                ends.callback(part.close)
                part.listen()
            p = launch()
            for t in taps:
                t.follow(p, _Pipe, count)
            feeds = [_Pipe(f, 4 if points != MAP else 64) for f in pipes if moving]           # a fine map has 25 MB
            return p, feeds, watch.Watch(p, [*feeds, shown, *(t.pipe for t in taps)], pool)

        def finish(code, guard):
            if error := guard.close() or shown.error or next((t.error for t in taps if t.error), None):
                raise error
            if part:
                part.close()
            late = part and part.error
            if code and not isinstance(late, BrokenPipeError):
                raise subprocess.CalledProcessError(code, "ffmpeg")
            if late:
                raise late
        shown = _Pipe(pictures, 0 if looks else 3, False)
        ends.callback(shown.release)
        if not moving:
            p, _, guard = go()
            shown.start()
            try:
                shown.follow(_decoded(clip, start, count, p), p)
                code = p.wait()
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
                guard.close()
            return finish(code, guard)
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork"), initializer=gc.freeze) as pool:
            if looks:
                jobs = _follow(seam, fuse, pool, clip, start, count, workers, ends, lambda plane: shown.put(plane), lambda: _decoded(clip, start, count, p))
            else:
                jobs = _ahead((pool.submit(_tables, n) for n in range(start, start + count)), 3 * workers)
            pool.submit(int).result()                              # forks the workers before there is a thread
            p, feeds, guard = go(pool)
            try:
                shown.start()
                if not looks:
                    threading.Thread(target=shown.follow, args=[_decoded(clip, start, count, p), p], daemon=True).start()
                for i, tables in enumerate(jobs):
                    if progress:
                        progress(i)
                    if p.poll() is not None:
                        break
                    for f, t in zip(feeds, tables):
                        f.put(t)
                for f in feeds:
                    f.put(None)
                if looks:
                    shown.put(None)
                code = p.wait()
            except BrokenProcessPool:                              # the watch ends the workers, too
                raise guard.close() or ValueError("a process that prepares the frames was ended from outside; perhaps the memory ran out") from None
            finally:
                if p.poll() is None:                               # interrupted
                    p.kill()
                    p.wait()
                guard.close()
                watch.end(pool)
            finish(code, guard)
