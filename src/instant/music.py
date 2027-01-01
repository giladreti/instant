"""Music under a film: pieces of songs, mixed with the clips' own sound before it is encoded, see docs/projects.md. Our own, not the SDK's.

Levels are parts of the amplitude. The music can go down while people talk; that is found in the clip's sound as it was recorded, before cuts and speed,
so the web page knows the same moments. A limiter keeps the mix from clipping; where nothing is too loud it changes no sample."""
import functools
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import export
from .export import FRAME, RATE

SOFT = 240                                     # samples in which a song that is cut into goes up and down: no click
PEAKS = RATE // 100                            # samples for each value of a waveform
TOP, STEP, AHEAD, BACK = 10 ** (-1.5 / 20), 64, 8, .5          # the limiter: highest sample (the encoder adds up to a decibel), samples for each of its gains, gains it looks ahead, seconds to come back from silence


# ---- songs

@dataclass(frozen=True)
class Song:
    samples: int
    peaks: np.ndarray                          # the loudest sample of every hundredth of a second, 0 to 1


def decoded(path, first=0):
    """The samples of a song from `first` on, 48 kHz stereo, in arrays of any length"""
    with subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0", "-af", f"aresample={RATE},aformat=sample_fmts=flt:channel_layouts=stereo,atrim=start_sample={first}",
                           "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        try:
            while data := p.stdout.read(8 * RATE):
                yield np.frombuffer(data[:len(data) // 8 * 8], "<f4").reshape(-1, 2)
        finally:
            p.kill()


def song(path):
    """What there is to know of a sound file, by decoding it once: what a file says of its length is often a guess"""
    s = os.stat(path)
    return _song(str(path), s.st_size, s.st_mtime_ns)


@functools.lru_cache(64)
def _song(path, *_):
    n, peaks, rest = 0, [], np.zeros(0, "<f4")
    for a in decoded(path):
        n += len(a)
        rest = np.concatenate([rest, abs(a).max(1)])
        cut = len(rest) // PEAKS * PEAKS
        peaks.append(rest[:cut].reshape(-1, PEAKS).max(1))
        rest = rest[cut:]
    if not n:
        raise ValueError(f"{Path(path).name} has no sound that can be read")
    return Song(n, np.nan_to_num(np.concatenate([*peaks, rest.max(keepdims=True)] if len(rest) else peaks)).clip(0, 1))


@dataclass(frozen=True)
class Piece:
    """A song, or a part of it, in a film. Times in seconds"""
    path: Path
    song: Song
    at: float = 0                              # of the film
    start: float = 0                           # of the song
    length: float | None = None                # to the end of the song or of the film
    level: int = 100
    fade: tuple = (0, 0)
    repeat: bool = False                       # from `start` again when the song is over
    duck: int = 0                              # how much quieter while people talk, in percent

    def span(self, film):
        """(first, last + 1) sample of the film"""
        first = round(self.at * RATE)
        last = film if self.repeat else min(film, first + self.song.samples - round(self.start * RATE))
        return first, last if self.length is None else min(last, first + round(self.length * RATE))

    def _source(self, skip, n):
        """n samples, the first being `skip` after where the piece begins in the song"""
        start = round(self.start * RATE)
        loop, short = self.song.samples - start, None
        if self.repeat:
            skip %= loop
            if loop < 60 * RATE:
                short = np.concatenate(list(decoded(self.path, start)))
        while n:
            had = n
            for a in [short[skip:]] if short is not None else decoded(self.path, start + skip):
                yield a[:n]
                n -= len(a[:n])
                if not n:
                    return
            if had == n or not self.repeat:
                raise ValueError(f"could not decode {self.path}")
            skip = 0

    def played(self, begin, n, film, talking=None):
        """What is heard of it in the n samples from `begin` on, of a film of `film` samples, in arrays of any length. talking: how much people talk at every
        FRAMEth of these samples, 0 to 1"""
        first, last = self.span(film)
        a, b = max(first, begin), min(last, begin + n)
        if a >= b or not self.level:
            return
        for k in range(begin, a, RATE):
            yield np.zeros((min(RATE, a - k), 2), "<f4")
        up, down = (max(f * RATE, SOFT * inside) for f, inside in zip(self.fade, (self.start > 0, last - first + round(self.start * RATE) != self.song.samples)))
        for x in self._source(a - first, b - a):
            t = a + np.arange(len(x)) + .5
            k = np.full(len(x), self.level / 100)
            if up:
                k *= np.minimum(1, (t - first) / up)
            if down:
                k *= np.minimum(1, (last - t) / down)
            if self.duck and talking is not None:
                k *= 1 - self.duck / 100 * np.interp((t - begin) / FRAME, np.arange(len(talking)), talking)
            yield x * k[:, None].astype("<f4")
            a += len(x)


# ---- the mix

def mixed(own, tracks, spool):
    """The blocks of `own` with those of the tracks added, limited. spool: a file to keep them in until the loudest is known"""
    peaks = []
    with open(spool, "wb") as f:
        for a in own:
            a = sum((next(t) for t in tracks), a)
            f.write(a.astype("<f4").tobytes())
            peaks.append(abs(a).reshape(-1, 2 * STEP).max(1))
    gains = limits(np.concatenate(peaks))
    part = np.arange(STEP) / STEP
    with open(spool, "rb") as f:
        for i in range(0, len(gains) - 1, FRAME // STEP):
            a = np.frombuffer(f.read(8 * FRAME), "<f4").reshape(FRAME, 2)
            g = gains[i:i + FRAME // STEP + 1]
            yield a if g.min() == 1 else a * (g[:-1, None] + np.diff(g)[:, None] * part).reshape(-1, 1).astype("<f4")
    spool.unlink()


def limits(peaks):
    """The gain at every border between steps of the sound, for the loudest sample in each: down ahead of a peak, slowly up after it"""
    need = TOP / np.maximum(peaks, TOP)
    if need.min() == 1:
        return np.ones(len(need) + 1)
    need = np.minimum(np.append(need, 1), np.append(1, need))                        # a border has a step on both sides
    ahead = np.lib.stride_tricks.sliding_window_view(np.append(need, np.ones(AHEAD - 1)), AHEAD).min(1)
    held, step, k = np.empty(len(ahead)), STEP / RATE / BACK, 1.
    for i, v in enumerate(ahead):
        held[i] = k = min(v, k + step)
    return np.lib.stride_tricks.sliding_window_view(np.append(np.full(AHEAD - 1, held[0]), held), AHEAD).mean(1)


# ---- people who talk

def talk(clip):
    """Whether people talk, for every FRAME samples of the clip's own sound: bool"""
    n = export.samples(clip, clip.frames)
    return talking(a.mean(1) for a in export.raw_sound(clip, 0, n)) if clip.channels else np.zeros(n // FRAME, bool)


def talking(blocks):
    """The same for blocks of mono samples. A voice has a pitch, and is louder than what is there all the time; where that is so often enough, somebody talks.
    Wind and water have no pitch. Other things with a pitch that come and go, a dog, a gull or a song nearby, count too"""
    hz = np.fft.rfftfreq(4 * FRAME, 1 / RATE)
    voice, pitched = (hz > 300) & (hz < 3400), (hz > 200) & (hz < 3400)
    window = np.hanning(2 * FRAME)
    low, high = RATE // 400, RATE // 75
    level, pitch, before = [], [], np.zeros(FRAME)
    for new in blocks:
        p = abs(np.fft.rfft(np.concatenate([before, new]) * window, 4 * FRAME)) ** 2
        before = new
        level.append(p[voice].sum())
        r = np.fft.irfft(np.sqrt(p * pitched))                                       # the root, or a rumble would hide everything above it
        a, b, c = r[low - 1:high - 1], r[low:high], r[low + 1:high + 1]
        pitch.append((b * (b > a) * (b >= c)).max() / max(r[0], 1e-12))
    level = 10 * np.log10(np.array(level) / (window ** 2).sum() / (2 * FRAME) + 1e-12)          # dB of full scale
    wide = round(10 * RATE / FRAME)
    around = np.pad(level, wide, mode="reflect" if len(level) > wide else "edge")
    floor = np.array([np.percentile(around[i:i + 2 * wide + 1:4], 15) for i in range(len(level))])
    voiced = (np.array(pitch) > .32) & (level > np.maximum(floor + 8, -60))
    some = round(.5 * RATE / FRAME)
    voiced &= np.convolve(voiced, np.ones(2 * some + 1))[some:some + len(voiced)] >= 5                   # of the 47 in a second
    early, late = round(.2 * RATE / FRAME), round(.9 * RATE / FRAME)
    return np.convolve(voiced, np.ones(early + late + 1))[early:early + len(voiced)] > 0          # a little before and after, so short breaks belong to it


def eased(busy):
    """0 to 1 in place of no or yes, going up and down within half a second"""
    k = round(.5 * RATE / FRAME) | 1
    return np.convolve(np.pad(busy.astype(float), k // 2, mode="edge"), np.ones(k) / k, "valid")
