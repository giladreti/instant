"""The clip's own sound taken apart into voices, wind and the rest, each with a level of its own; see docs/own/sound.md.
A network finds the voices, arithmetic the wind in what is left. All parts together are the sound as it was, so a level of 100 changes nothing.
What the network found is kept beside the clip's other things in the cache, so another level takes no time. Nothing here prints."""
import contextlib
import copy
import itertools
import os
import struct
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import draft, export, system
from .names import PARTS

F = np.float32
RATE = export.RATE
STEP, JOIN = 5 * RATE, RATE                    # the network hears 6 s at a time, every 5; the second in common goes from one to the next
WHOLE = STEP + JOIN
SIZE, HOP, FRAMES = 2048, 512, 564             # of its spectra; tools/sound/model.py has the same
WIDE, STRIDE = 3840, 960                       # of the spectra for the wind. STEP is a multiple of STRIDE, so they lie the same wherever one begins
AROUND = 6 * STRIDE                            # samples on each side that a wind spectrum looks at
VERSION = 1                                    # of what is kept


def file():
    from . import finder
    return finder.folder() / "sound.xml"


def missing():
    """What keeps the network from running here, for people; empty if nothing does"""
    fetch = "uv run tools/sound/model.py"
    try:
        import openvino  # noqa: F401
    except ImportError:
        fetch = f"uv sync --extra sound, then {fetch}"
    else:
        if file().is_file():
            return ""
    return "cleaning the sound needs a network that is not here. Fetch it once: " + ('double-click "Set up cleaning the sound"' if system.WINDOWS else fetch)


def levels(options):
    """(voices, wind, rest) of these options, 1 as they are, or None where nothing is to change"""
    out = tuple(getattr(options, f"sound_{k}", 100) / 100 for k in PARTS)
    return None if out == (1, 1, 1) else out


# ---- the network

class Network:
    """On the processor, which was quicker than the small graphics chip beside it. INSTANT_SOUND_DEVICE=GPU takes that"""

    def __init__(self, device=None):
        if why := missing():
            raise ValueError(why)
        import openvino
        core = openvino.Core()
        core.set_property({"CACHE_DIR": str(file().parent / "compiled")})
        self.run = core.compile_model(str(file()), device or os.environ.get("INSTANT_SOUND_DEVICE") or "CPU", {"PERFORMANCE_HINT": "LATENCY"})

    def __call__(self, x):
        """The voices in WHOLE samples of one channel"""
        loud = x.std()
        if loud < 1e-6:
            return np.zeros(len(x), F)
        spectra = _spectra(np.pad(x / loud, (SIZE // 2, FRAMES * HOP + SIZE - HOP - WHOLE - SIZE // 2)), SIZE, HOP)
        mask = self.run(np.stack([spectra.real, spectra.imag], -1)[None])[0]
        return _sound(spectra * (mask[0] + 1j * mask[1]), SIZE, HOP)[SIZE // 2:][:len(x)] * loud


def _window(size):
    return np.sqrt(.5 - .5 * np.cos(2 * np.pi * np.arange(size) / size)).astype(F)


def _spectra(x, size, hop):
    at = np.arange((len(x) - size) // hop + 1)[:, None] * hop + np.arange(size)
    return np.fft.rfft(x[at] * _window(size)).astype(np.complex64)


def _sound(spectra, size, hop):
    """The way back. hop is a quarter of the size"""
    parts = np.fft.irfft(spectra, size).astype(F) * _window(size) / 2
    out = np.zeros(size + (len(parts) - 1) * hop, F)
    for i, p in enumerate(parts):
        out[i * hop:i * hop + size] += p
    return out


# ---- wind

def _mean(a, n, axis):
    """Over n neighbours, the last one again and again beyond the ends"""
    a = np.moveaxis(a, axis, 0)
    sums = np.cumsum(np.concatenate([np.zeros_like(a[:1]), *[a[:1]] * (n // 2), a, *[a[-1:]] * (n // 2)]), 0, np.float64)
    return np.moveaxis((sums[n:] - sums[:-n]) / n, 0, axis)


def wind(x):
    """The wind in x, which has AROUND samples more on both sides; that is also rumble and engines. Wind is strongest at the bottom, most other sound is not:
    below 800 Hz, fading in from 800 down to 400, it is whatever is more than 6 dB above the mean power from 800 to 2500 Hz"""
    spectra, f = _spectra(x, WIDE, STRIDE), np.fft.rfftfreq(WIDE, 1 / RATE)
    power = _mean(_mean(spectra.real.astype(float) ** 2 + spectra.imag.astype(float) ** 2, 5, 0), 3, 1)
    usual = power[:, (f >= 800) & (f < 2500)].mean(1, keepdims=True) * 10 ** .6
    stays = np.sqrt(np.minimum(1, usual / np.maximum(power, 1e-20)))
    above = np.clip(np.log2(np.maximum(f, 1) / 400), 0, 1)
    return _sound(spectra * ((1 - stays) * (1 - above)).astype(F), WIDE, STRIDE)[AROUND:-AROUND]


# ---- a stretch of a clip

def _pieces(clip, first, last):
    """(channels, WHOLE) for the pieces first to last, one channel where both are the same. Piece k begins at k * STEP"""
    at, rest = first * STEP, np.zeros((0, 2), F)
    n = (last - first) * STEP + WHOLE
    blocks = export.raw_sound(clip, Fraction(at, RATE) * Fraction(clip.rate), -(-n // export.FRAME) * export.FRAME, near=True)
    for _ in range(first, last + 1):
        parts, have = [rest], len(rest)
        while have < WHOLE:
            parts.append(next(blocks))
            have += export.FRAME
        rest = np.concatenate(parts)
        x = rest[:WHOLE].T
        yield x[:1] if abs(x[0] - x[1]).max() < 1e-3 else x        # some cameras write one channel twice, but for the coder's last digits
        rest = rest[STEP:]
    for _ in blocks:                           # to its end, or ffmpeg complains
        pass


def _file(folder, k):
    return folder / f"voices-{VERSION}-{k}.npy"


def _found(net, folder, k, x):
    """(channels, WHOLE), the voices in piece k, from the cache if they were looked for before"""
    f = _file(folder, k)
    with contextlib.suppress(OSError, ValueError):
        a = np.load(f)
        if a.shape == (len(x), WHOLE):
            return a.astype(F)
    a = np.stack([net()(c) for c in x]).astype(np.float16)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as t:
        np.save(t, a)
    try:
        os.replace(t.name, f)
    except OSError:                            # Windows, while another one reads it
        Path(t.name).unlink(missing_ok=True)
    return a.astype(F)                         # as from the cache, so that the second time gives the same


def _parts(net, clip, folder, first, last):
    """(x, voices), both (channels, STEP), for the pieces first to last. The second that two of them share goes from one to the other"""
    come, before = np.linspace(0, 1, JOIN, dtype=F), None
    for k, x in enumerate(_pieces(clip, max(0, first - 1), last), max(0, first - 1)):
        a = _found(net, folder, k, x)
        if before is not None and len(before) != len(a):
            before, a = (np.repeat(b, 2 // len(b), 0) for b in (before, a))
        now = a[..., :STEP].copy()
        if before is not None:
            now[..., :JOIN] = now[..., :JOIN] * come + before[..., STEP:] * (1 - come)
        if k >= first:
            yield np.broadcast_to(x[:, :STEP], now.shape), now
        before = a


def _apart(parts, windy=True):
    """(voices, wind, rest), each (channels, STEP), for each of the parts. windy: False leaves the wind in the rest"""
    before = None
    for (x, v), after in _ahead(parts):
        rest, blows = x - v, np.zeros_like(v)
        if windy:
            none = np.zeros((len(x), AROUND), F)
            left = none if before is None else before
            right = none if after is None else (after[0] - after[1])[:, :AROUND]
            left, right = (a if len(a) == len(x) else np.repeat(a[:1], len(x), 0) for a in (left, right))
            blows = np.stack([wind(a) for a in np.concatenate([left, rest, right], 1)])
        before = rest[:, -AROUND:]
        yield v, blows, rest - blows


def _mixed(parts, voices, windy, others):
    """(STEP, 2) for each of the parts"""
    for v, w, r in _apart(parts, windy != others):
        yield np.broadcast_to(voices * v + windy * w + others * r, (2, STEP)).T.astype(F)


def _ahead(parts):
    """Each with the one after it, or None"""
    now = None
    for p in parts:
        if now is not None:
            yield now, p
        now = p
    yield now, None


def _limit(sound, peaks):
    """Turns down, softly, what louder parts have brought above full scale. peaks: of every 10 ms of `sound`, which is changed in place"""
    hop, n = RATE // 100, 5
    if max(peaks) <= .99:
        return
    need = np.pad(np.minimum(1, .99 / np.maximum(peaks, 1e-9)), n, mode="edge")
    need = np.pad(np.lib.stride_tricks.sliding_window_view(need, 2 * n + 1).min(1), n, mode="edge")          # as low for 50 ms before and after, so that the mean stays below it
    gain = np.lib.stride_tricks.sliding_window_view(need, 2 * n - 1).mean(1)[1:-1]
    gain = np.append(gain, gain[-1])
    for i in range(0, len(peaks), 500):
        part = sound[i * hop:(i + 500) * hop]
        part *= np.interp(np.arange(len(part)) / hop, np.arange(501), np.pad(gain[i:i + 501], (0, 501 - len(gain[i:i + 501])), mode="edge"))[:, None].astype(F)


def last(clip):
    """The number of the piece with the end of the clip"""
    return max(0, -(-export.samples(clip, clip.frames) // STEP) - 1)


def lacks(clip, k):
    """The pieces whose voices have to be found before `parts` can give piece k: its own, and those that reach into it and into the one after it"""
    kept = draft.folder(clip.path)
    return [j for j in range(max(0, k - 2), k + 2) if not _file(kept, j).is_file()]


def find(clip, k, net):
    """Looks for the voices in piece k and keeps them, where `heard` and `parts` find them"""
    for x in _pieces(clip, k, k):
        _found(lambda: net, draft.folder(clip.path), k, x)


def parts(clip, k):
    """(voices, wind, rest) of the 5 seconds from k * 5 on, (3, channels, STEP), one channel where both are the same. Added up at their levels they are what `heard` gives"""
    def net():
        raise ValueError("these seconds are not taken apart yet")
    first = max(0, k - 1)
    return np.stack(next(itertools.islice(_apart(_parts(net, clip, draft.folder(clip.path), first, k + 1)), k - first, None))).astype(F)


def heard(clip, options, spans, folder, note=None):
    """The clip, or if these options change its sound a copy of it that sounds as they say, for export.raw_sound and export.sound. spans: [(first frame,
    how many), ...], where it has to. folder: for a file that is needed as long as the copy. note(text): told when there is something to wait for"""
    level = levels(options)
    if not level or not clip.channels:
        return clip
    if why := missing():
        raise ValueError(why)
    nets, kept = [], draft.folder(clip.path)
    def net():
        nets or nets.append(Network())
        return nets[0]
    at = lambda frame: round(frame * RATE / Fraction(clip.rate))
    runs = []
    for a, n in sorted(spans):                 # a second more on both sides, for whoever changes the speed
        first, last = max(0, at(a) - RATE) // STEP, (at(a + n) + RATE) // STEP
        if runs and first <= runs[-1][1] + 1:
            runs[-1][1] = max(last, runs[-1][1])
        else:
            runs.append([first, last])
    lacks = sum(not _file(kept, k).is_file() for a, b in runs for k in range(max(0, a - 1), b + 1))
    if note and lacks:
        note(f"looking for voices in {5 * lacks} seconds of sound, once; that takes about as long as they do")
    length = (runs[-1][1] + 1) * STEP
    number, path = tempfile.mkstemp(".wav", "sound-", folder)
    with open(number, "wb") as f:                # 32 bit float, and holes where nobody listens
        f.write(b"RIFF" + struct.pack("<I", 50 + 8 * length) + b"WAVEfmt " + struct.pack("<IHHIIHHH", 18, 3, 2, RATE, 8 * RATE, 8, 32, 0) + b"fact" + struct.pack("<II", 4, length) + b"data" + struct.pack("<I", 8 * length))
        head = f.tell()
        f.truncate(head + 8 * length)
    sound = np.memmap(path, "<f4", "r+", head, (length, 2))
    for first, last in runs:
        here, peaks = sound[first * STEP:(last + 1) * STEP], []
        for i, a in enumerate(_mixed(_parts(net, clip, kept, first, last), *level)):
            here[i * STEP:(i + 1) * STEP] = a
            peaks += abs(a).reshape(-1, 2 * RATE // 100).max(1).tolist()
        _limit(here, peaks)
    sound.flush()
    if lacks:
        draft.trim()
    del sound, here
    out = copy.copy(clip)
    out.path = Path(path)
    return out
