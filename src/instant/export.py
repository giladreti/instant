"""What an export of the SDK has around the pictures: the number of frames, the encoders' settings and the sound."""
import ctypes
import multiprocessing
import subprocess
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import color, native
from .names import GPU, SOUND

DEVICE = Path("/dev/dri/renderD128")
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
        return encoder(clip, GPU, bitrate, ten)
    options = encoder(clip, "libx264", bitrate, ten)
    options[options.index("-preset") + 1] = "superfast"
    return options


class Direct:
    """The encoder in our own process, by encode.c. command: of the ffmpeg that puts its video and the sound together; it reads from pipe:0. again: how often the last picture comes once more"""

    def __init__(self, library, name, settings, clip, size, ten, command, again):
        self.library, self.command, self.again, rate = library, command, again, Fraction(clip.rate)
        self.how = (name.encode(), *size, b"yuv420p10le" if ten else b"yuv420p", rate.numerator, rate.denominator, int(clip.full_range), color.tag(clip.space[0]).encode(), str(DEVICE).encode() if name == GPU else None,
                    "\n".join(f"{k}={v}" for k, v in settings.items()).encode())
        P, I = ctypes.c_void_p, ctypes.c_int
        library.encoder_open.restype, library.encoder_open.argtypes = P, [I, ctypes.c_char_p, I, I, ctypes.c_char_p, I, I, I, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
        library.encoder_said.restype, library.encoder_said.argtypes = ctypes.c_char_p, [P]
        library.encoder_give.argtypes, library.encoder_close.argtypes = [P, P], [P]

    def write(self, pipe, pictures):
        """Encodes arrays, each as a picture lies in a file"""
        L, at, last = self.library, self.library.encoder_open(pipe, *self.how), None
        if not at:
            raise MemoryError("no encoder")

        def give(a):
            if code := L.encoder_give(at, a if a is None else a.ctypes.data):
                raise BrokenPipeError if code == -2 else RuntimeError(f"no video: {L.encoder_said(at).decode(errors='replace')}")
        try:
            for a in pictures:
                give(a)
                last = a
            for _ in range(self.again if last is not None else 0):
                give(last)
            give(None)
        finally:
            L.encoder_close(at)


# The options of ffmpeg that Direct knows, and what encode.c calls them. The pictures are copied before it goes on
NAMES = {"-preset": "preset", "-tune": "tune", "-b:v": "b", "-g": "g", "-profile:v": "profile", "-level": "level", "-x264-params": "x264-params", "-x265-params": "x265-params", "-crf": "crf", "-bf": "bf", "-compression_level": "compression_level"}
DIRECT = "libx264", "libx265", GPU


def direct(options, clip, size, ten, inputs, sound, count, total, out):
    """A Direct for these options, or None. inputs, sound: ffmpeg's options for the second input and the following, and for the sound"""
    if len(options) % 2 or not all(k in NAMES or k in ("-c:v", "-tag:v") or k.startswith("-color") for k in options[::2]):
        return None
    given = dict(zip(options[::2], options[1::2]))
    library = given.get("-c:v") in DIRECT and native.library("encode", "libavformat", "libavcodec", "libavutil")
    if not library:
        return None
    scale = Fraction(clip.rate).numerator
    while scale < 10000:                                      # as ffmpeg does by itself for a video that it encodes
        scale *= 2
    command = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "nut", "-i", "pipe:0", *inputs, "-map", "0:v", "-c:v", "copy", "-video_track_timescale", str(scale), "-map_metadata", "1", "-metadata", "creation_time=",
               *(["-tag:v", given["-tag:v"]] if "-tag:v" in given else []), *sound, "-t", f"{float(total / Fraction(clip.rate)):.6f}", str(out)]
    return Direct(library, given["-c:v"], {NAMES[k]: v for k, v in given.items() if k in NAMES}, clip, size, ten, command, max(0, total - count))


def on_gpu(options, clip, ten):
    """For ffmpeg, if these options are for the encoder in the graphics chip: the device, called va, and the end of the filters.
    The range is named, as ffmpeg would make the smaller one of full range pictures"""
    if GPU not in options:
        return [], ""
    span = "pc" if clip.full_range else "tv"
    return ["-init_hw_device", f"vaapi=va:{DEVICE}"], f",scale=in_range={span}:out_range={span},format={'p010le' if ten else 'nv12'},hwupload=derive_device=vaapi"


def sound(*a):
    apart(_sound, *a)


def apart(job, *a):
    """A job that encodes sound, in a process of its own: a worker forked from one that has used PyAV hangs when Python collects the encoder there"""
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("fork")) as pool:
        pool.submit(job, *a).result()


def _sound(clip, start, frames, out):
    """The clip's sound as the SDK encodes it, to the .m4a file `out`. The SDK mixes music in between these two."""
    encode_sound(raw_sound(clip, start, samples(clip, frames)), out)


def raw_sound(clip, start, n, speed=1):
    """n samples of the clip's sound from video frame `start`: float32 arrays of FRAME x 2, 48 kHz stereo, filled up with silence.
    speed: how fast it plays, with its pitch kept"""
    first = round(start / Fraction(clip.rate) * RATE)
    # atempo gives everything a little too early, 27 ms at half speed and nothing at 4x; measured with beeps
    tempo = f",atempo={speed},adelay={max(0, round(.015 * (1 / speed - .25) * RATE))}S:all=1" if speed != 1 else ""
    source = ["-i", str(clip.path), "-map", "0:a:0"] if clip.channels else ["-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo"]
    with subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", *source, "-af",
                           f"aresample={RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=start_sample={first},asetpts=N{tempo},apad=whole_len={n},atrim=end_sample={n}",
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
