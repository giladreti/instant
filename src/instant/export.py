"""What an export of the SDK has around the pictures: the number of frames, the encoders' settings and the sound."""
import contextlib
import ctypes
import multiprocessing
import os
import subprocess
import threading
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import chip, color, decoder, native, system
from .names import GPU, SOUND

DEVICE = Path("/dev/dri/renderD128")
KERNEL = Path(__file__).parent / "kernels" / "encoded.cl"
RATE, FRAME = 48000, 1024                                 # of the sound


def length(clip):
    """Frames of the whole clip's export. One frame is added to the end time, so the last picture comes twice."""
    ms = float((clip.duration * 10 ** 9 + Fraction(1, 2)) // 1) * 1e-6
    step = 1000 / float(Fraction(clip.rate))
    return int(float(int((ms + step) * 10000)) / float(int(step * 10000)))


def samples(clip, frames):
    """Length of the sound under so many frames: whole AAC frames, as many as fit"""
    return max(1, int(frames * (1000 / float(Fraction(clip.rate))) / (1000 / RATE * FRAME))) * FRAME


def encoder(clip, codec="libx264", bitrate=None, ten=False):
    """The settings the SDK gives its software encoders, as ffmpeg options. bitrate: by default that of the clip's first track.
    libx264 makes a slice per processor, in the SDK too."""
    rate, every = str(bitrate or clip.bitrate), str(int(float(Fraction(clip.rate)) + .5))
    if codec == GPU:
        if not DEVICE.exists():
            raise ValueError(f"{GPU} needs a graphics chip that ffmpeg reaches through VAAPI, and there is no {DEVICE}")
        return ["-c:v", GPU, "-profile:v", "main10" if ten else "main", "-tag:v", "hvc1", "-b:v", rate, "-g", every, "-bf", "0", "-compression_level", "7"]     # 7: the quickest; hardly another picture (docs/speed.md)
    if ten:
        codec = "libx265"
    own = ["-profile:v", "main10" if ten else "main", "-tag:v", "hvc1", "-x265-params", "log-level=error"] if codec == "libx265" else \
          ["-profile:v", "baseline", "-level", "41", "-x264-params", "force-cfr=1"]
    return ["-c:v", codec, "-preset", "veryfast", "-tune", "zerolatency", "-b:v", rate, "-g", every, *own]


def quick(clip, size, bitrate=None, ten=False):
    """The settings of --fast: the graphics chip's encoder if it takes such pictures, else the usual one with less care"""
    form = "p010le" if ten else "nv12"
    test = ["ffmpeg", "-v", "quiet", "-nostdin", "-init_hw_device", f"vaapi=va:{DEVICE}", "-f", "lavfi", "-i", f"color=s={size[0]}x{size[1]}:r=30", "-vf", f"format={form},hwupload=derive_device=vaapi",
            "-frames:v", "1", "-c:v", GPU, "-b:v", "20M", "-f", "null", "-"]
    if DEVICE.exists() and not subprocess.run(test).returncode:
        return [*encoder(clip, GPU, bitrate, ten)[:-1], "8"]           # beyond the driver's quickest: encode.c then takes the chip's low power encoder, ffmpeg goes back to 7
    options = encoder(clip, "libx264", bitrate, ten)
    options[options.index("-preset") + 1] = "superfast"
    return options


class Direct:
    """The encoder in our own process, by encode.c. command: of the ffmpeg that puts its video and the sound together; it reads from pipe:0. again: how often the last picture comes once more"""

    def __init__(self, library, name, settings, clip, size, ten, command, again):
        self.library, self.command, self.again, rate = library, command, again, Fraction(clip.rate)
        self.how = (name.encode(), *size, b"yuv420p10le" if ten else b"yuv420p", rate.numerator, rate.denominator, int(clip.full_range), color.tag(clip.space[0]).encode(), str(DEVICE).encode() if name == GPU else None)
        self.settings, self.size, self.ten = "\n".join(f"{k}={v}" for k, v in settings.items()).encode(), size, ten
        P, I = ctypes.c_void_p, ctypes.c_int
        library.encoder_open.restype, library.encoder_open.argtypes = P, [I, ctypes.c_char_p, I, I, ctypes.c_char_p, I, I, I, ctypes.c_char_p, ctypes.c_char_p, P, P, ctypes.c_char_p]
        library.encoder_empty.restype, library.encoder_empty.argtypes, library.encoder_filled.argtypes = ctypes.c_int64, [P], [P]
        library.encoder_said.restype, library.encoder_said.argtypes = ctypes.c_char_p, [P]
        library.encoder_give.argtypes, library.encoder_close.argtypes = [P, P], [P]

    @staticmethod
    def _engine():
        """The lock of the chip's video engine, if this process may decode there, too"""
        if decode := native.library("decode", "libavformat", "libavcodec", "libavutil"):
            decode.decoder_engine.restype = ctypes.c_void_p
            return decode.decoder_engine()

    def begin(self, pipe):
        return subprocess.Popen(self.command, stdin=pipe)

    @contextlib.contextmanager
    def open(self, pipe, run=None):
        """Gives the function that encodes an array, which has a picture as it lies in a file. run: the chip.Run that made it"""
        display = getattr(run, "display", None) if self.how[-1] else None
        L, at = self.library, self.library.encoder_open(pipe, *self.how, display and display.at, self._engine() if self.how[-1] else None, self.settings)
        if not at:
            raise MemoryError("no encoder")
        fill = display and self._filler(run)

        def give(a):
            if fill and a is not None and run.memory.address(a) is not None:
                surface = L.encoder_empty(at)
                if surface >= 0 and not fill(a, surface):
                    raise BrokenPipeError                     # it was stopped
                code = -1 if surface < 0 else L.encoder_filled(at)
            else:
                code = L.encoder_give(at, a if a is None else a.ctypes.data)
            if code:
                raise BrokenPipeError if code == -2 else ValueError(f"no video: {L.encoder_said(at).decode(errors='replace')}")
        try:
            yield give
            give(None)
        finally:
            fill = None                                       # and with it the surfaces
            L.encoder_close(at)

    def _filler(self, run):
        """The function that has the chip copy an array to a surface of its own, or None. It says whether that is done"""
        cl, memory, (w, h) = run.cl, run.memory, self.size
        if w % 8 or h % 2:
            return None
        try:
            surfaces = decoder.Surfaces(cl, run.context, cl.mem_flags.WRITE_ONLY)
        except decoder.Lacks:
            return None
        line = cl.CommandQueue(run.context)
        program = cl.Program(run.context, f"#define DEEP {int(self.ten)}\n" + KERNEL.read_text()).build()
        luma, chroma = program.luma, program.chroma

        def fill(a, surface):
            at, images = memory.address(a), surfaces.planes(surface)
            buffer = memory.lend(at, line)
            with surfaces.lent(line, images):
                luma(line, (w // 4, h), None, images[0], buffer)
                chroma(line, (w // 8, h // 2), None, images[1], buffer, np.uint32(w * h), np.uint32(w * h * 5 // 4))
            event = memory.back(at, line)
            line.flush()
            return run._wait([event])
        return fill

    def write(self, pipe, pictures, run=None):
        last = None
        with self.open(pipe, run) as give:
            for a in pictures:
                give(a)
                last = a
            for _ in range(self.again if last is not None else 0):
                give(last)


class Part(chip.Taker):
    """`out` of a render.video whose pictures are part of a film: take(pictures) gets them in place of an encoder of its own. process: the ffmpeg
    that writes the film, without which there is no point in going on. fifo, size: where ffmpeg puts the pictures if it stitches, and their bytes"""

    def __init__(self, take, process, fifo, size):
        super().__init__(take)
        self.process, self.fifo, self.size, self.pid, self.error, self.reader = process, fifo, size, process.pid, None, None

    def write(self, pipe, pictures, run=None):
        self._taken(pictures)
        self.end(0)

    def _taken(self, pictures):
        try:
            self.take(pictures)
        except (BrokenPipeError, ValueError) as e:
            if isinstance(e, ValueError) and self.process.poll() is None:
                raise
            self.end(self.process.wait() or 1)              # no more pictures came because it has ended
            raise BrokenPipeError from None

    def poll(self):
        if self.code is None and self.process.poll() is not None:
            self.end(self.process.returncode or 1)
        return self.code

    def listen(self):
        """ffmpeg stitches: the pictures come through the fifo"""
        def pictures():
            with open(self.fifo, "rb") as f:
                while len(data := f.read(self.size)) == self.size:
                    yield np.frombuffer(data, np.uint8)

        def read():
            try:
                self._taken(pictures())
            except (OSError, ValueError) as e:
                self.error = e
        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()

    def close(self):
        if self.reader:
            with contextlib.suppress(OSError):     # if nobody ever wrote, it still waits
                os.close(os.open(self.fifo, os.O_WRONLY | os.O_NONBLOCK))
            self.reader.join()


# The options of ffmpeg that Direct knows, and what encode.c calls them. The pictures are copied before it goes on
NAMES = {"-preset": "preset", "-tune": "tune", "-b:v": "b", "-g": "g", "-profile:v": "profile", "-level": "level", "-x264-params": "x264-params", "-x265-params": "x265-params", "-crf": "crf", "-bf": "bf", "-compression_level": "compression_level"}
DIRECT = "libx264", "libx265", GPU


def _direct(options, clip, size, ten, again, inputs, more):
    """A Direct for these options, or None. inputs, more: ffmpeg's options for the second input and the following, and for the file"""
    if len(options) % 2 or not all(k in NAMES or k in ("-c:v", "-tag:v") or k.startswith("-color") for k in options[::2]):
        return None
    given = dict(zip(options[::2], options[1::2]))
    library = given.get("-c:v") in DIRECT and native.library("encode", "libavformat", "libavcodec", "libavutil")
    if not library:
        return None
    scale = Fraction(clip.rate).numerator
    while scale < 10000:                                      # as ffmpeg does by itself for a video that it encodes
        scale *= 2
    command = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "nut", "-i", "pipe:0", *inputs, "-map", "0:v", "-c:v", "copy", "-video_track_timescale", str(scale),
               *(["-tag:v", given["-tag:v"]] if "-tag:v" in given else []), *more]
    return Direct(library, given["-c:v"], {NAMES[k]: v for k, v in given.items() if k in NAMES}, clip, size, ten, command, again)


def direct(options, clip, size, ten, inputs, sound, count, total, out):
    """A Direct for `instant video`, or None. sound: ffmpeg's options for it"""
    return _direct(options, clip, size, ten, max(0, total - count), inputs, ["-map_metadata", "1", "-metadata", "creation_time=", *sound, "-t", f"{float(total / Fraction(clip.rate)):.6f}", str(out)])


@contextlib.contextmanager
def film(options, clip, size, ten, voice, out):
    """Encodes a film of arrays, which may come from several exports: gives (the function that takes them, the process that writes the file). voice: a file with the sound, or None"""
    sound = ["-map", "1:a", "-c:a", "copy"] if voice else []
    coder = _direct(options, clip, size, ten, 0, ["-i", str(voice)] if voice else [], [*sound, "-f", "mp4", str(out)])
    device, there = on_gpu(options, clip, ten)
    p = coder.begin(subprocess.PIPE) if coder else subprocess.Popen(
        ["ffmpeg", "-v", "error", "-nostdin", "-y", *device, *(["-filter_hw_device", "va"] if device else []), "-f", "rawvideo", "-pix_fmt", "yuv420p10le" if ten else "yuv420p", "-s", "%dx%d" % size, "-r", clip.rate, "-i", "pipe:0",
         *(["-i", str(voice), "-map", "0:v", *sound] if voice else []),
         "-vf", f"setparams=range={'pc' if clip.full_range else 'tv'}:color_primaries=bt709:color_trc=bt709:colorspace={color.tag(clip.space[0])},setsar=0{there}", *options, "-f", "mp4", str(out)], stdin=subprocess.PIPE)
    try:
        with coder.open(p.stdin.fileno()) if coder else contextlib.nullcontext(lambda a: p.stdin.write(memoryview(a).cast("B"))) as give:
            yield give, p
        p.stdin.close()
        if p.wait():
            raise subprocess.CalledProcessError(p.returncode, "ffmpeg")
    except BrokenPipeError:                    # it stopped, and has said why
        raise subprocess.CalledProcessError(p.wait(), "ffmpeg") from None
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        with contextlib.suppress(OSError):
            p.stdin.close()


def on_gpu(options, clip, ten):
    """For ffmpeg, if these options are for the encoder in the graphics chip: the device, called va, and the end of the filters.
    The range is named, as ffmpeg would make the smaller one of full range pictures"""
    if GPU not in options:
        return [], ""
    span = "pc" if clip.full_range else "tv"
    return ["-init_hw_device", f"vaapi=va:{DEVICE}"], f",scale=in_range={span}:out_range={span},format={'p010le' if ten else 'nv12'},hwupload=derive_device=vaapi"


def sound(*a, make=None):
    apart(make or _sound, *a)


def apart(job, *a):
    """A job that encodes sound, in a process of its own: a worker forked from one that has used PyAV hangs when Python collects the encoder there"""
    if system.WINDOWS:                         # which forks nothing
        return job(*a)
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("fork")) as pool:
        pool.submit(job, *a).result()


def _sound(clip, start, frames, out):
    """The clip's sound as the SDK encodes it, to the .m4a file `out`. The SDK mixes music in between these two, and so does project._sound."""
    encode_sound(raw_sound(clip, start, samples(clip, frames)), out)


def raw_sound(clip, start, n, speed=1, near=False):
    """n samples of the clip's sound from video frame `start`: float32 arrays of FRAME x 2, 48 kHz stereo, filled up with silence.
    speed: how fast it plays, with its pitch kept. near: begins to decode a second before, which is quicker late in a long clip and gives the same samples"""
    first = round(start / Fraction(clip.rate) * RATE)
    skip = max(0, first // RATE - 1) * near
    # atempo gives everything a little too early, 27 ms at half speed and nothing at 4x; measured with beeps
    tempo = f",atempo={speed},adelay={max(0, round(.015 * (1 / speed - .25) * RATE))}S:all=1" if speed != 1 else ""
    source = [*(["-ss", str(skip)] if skip else []), "-i", str(clip.path), "-map", "0:a:0"] if clip.channels else ["-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo"]
    with subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", *source, "-af",
                           f"aresample={RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=start_sample={first - skip * RATE},asetpts=N{tempo},apad=whole_len={n},atrim=end_sample={n}",
                           "-f", "f32le", "-"], stdout=subprocess.PIPE) as p:
        for _ in range(0, n, FRAME):
            a = np.frombuffer(p.stdout.read(8 * FRAME), "<f4")
            if a.size != 2 * FRAME:
                raise ValueError("could not decode the sound")
            yield a.reshape(FRAME, 2)


def encode_sound(blocks, out):
    """Arrays as raw_sound gives them to AAC, with the SDK's settings.
    FFmpeg's encoder writes its version into every 256th packet and counts those bits in its rate control, so the sound depends on
    the length of the version's name. The SDK's is Lavc60.3.100; Lavc61.3.100, inside PyAV 13.1.0, gives the same samples."""
    import av
    with av.open(str(out), "w", format="mp4") as f:
        s = f.add_stream("aac", rate=RATE, layout="stereo", bit_rate=128000)
        for i, a in enumerate(blocks):
            frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(a.T), "fltp", "stereo")
            frame.sample_rate, frame.pts = RATE, i * FRAME
            f.mux(s.encode(frame))
        f.mux(s.encode(None))
