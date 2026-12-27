"""What an export of the SDK has around the pictures: the number of frames, the encoders' settings and the sound."""
import multiprocessing
import subprocess
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

import numpy as np

SOUND = "sdk", "copy", "none"
GPU, DEVICE = "hevc_vaapi", Path("/dev/dri/renderD128")     # an encoder in the graphics chip; its H.264 stops at 4096 pixels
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
        return ["-c:v", GPU, "-profile:v", "main10" if ten else "main", "-tag:v", "hvc1", "-b:v", rate, "-g", every]
    if ten:
        codec = "libx265"
    own = ["-profile:v", "main10" if ten else "main", "-tag:v", "hvc1", "-x265-params", "log-level=error"] if codec == "libx265" else \
          ["-profile:v", "baseline", "-level", "41", "-x264-params", "force-cfr=1"]
    return ["-c:v", codec, "-preset", "veryfast", "-tune", "zerolatency", "-b:v", rate, "-g", every, *own]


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
