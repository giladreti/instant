"""The film's music: music.py OUT.wav. 184 s at 120 beats a minute, so a bar is 2 s and every scene begins on one.

Written here from nothing but numbers: a piano, a plucked figure, strings and a glockenspiel from the FluidR3 sound font (MIT), and pads, bass, drums, noise and the room made with numpy.
The effects are of the same stuff: a breath of noise for a flight, a low stroke for a hit, a tick for things that appear one by one, bells for what is found."""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR, BEAT = 48000, .5
LENGTHS = 16, 10, 12, 20, 12, 16, 14, 16, 40, 12, 16          # seconds of the scenes, as in page/film.js
STARTS = np.cumsum((0,) + LENGTHS)
T = int(STARTS[-1])
N = SR * T
FONT = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
rng = np.random.default_rng(14)

# E minor and its neighbours: root of the bass, then the notes of the chord from low to high
CHORDS = {"Em": (28, 52, 59, 64, 67, 71), "C": (24, 52, 55, 60, 64, 71), "G": (31, 50, 55, 59, 62, 69), "D": (26, 50, 57, 62, 66, 69), "Am": (33, 52, 57, 60, 64, 71), "Bm": (35, 50, 54, 59, 62, 69), "E": (28, 52, 56, 59, 64, 71), "Cl": (24, 52, 55, 60, 66, 71)}
# per scene: a chord for every 2 s, and how much there is of pad, piano, pluck, drums, strings (0 to 1)
SCENES = [
    ("Em Em Cl Cl G D Em Em", (.55, .30, 0, 0, 0)),                                  # 1 the camera
    ("Em C C G D", (.6, .55, .4, .2, 0)),                                            # 2 lens maps
    ("Am Am Em C D Bm", (.6, .3, .8, .7, .1)),                                       # 3 shake
    ("C C G G D Bm Bm Em C D", (.7, .65, .3, 0, .3)),                                # 4 directions, two eyes
    ("Em C G D Am D", (.6, .5, .8, .7, .3)),                                         # 5 the match
    ("G Cl Em Am C D D .", (.6, .5, .6, .4, .3)),                                      # 6 light, grain, violet, fog; then a hush
    (". G G D D C D", (.95, .75, .5, .6, .8)),                                       # 7 the sphere closes on the second bar
    ("Em Em G C C D Am D", (.6, .4, .9, .8, .25)),                                   # 8 finding
    ("G G D D Em Em C C G G Cl Cl G G D Em C G D D", (.75, .7, .6, .55, .55)),        # 9 views
    ("Em C G G D D", (.7, .55, .9, .95, .5)),                                        # 10 the editor
    ("G G D Cl Cl . E E", (.95, .7, 0, 0, .8)),                                      # 11 the end: a hush, and the title
]
SMALL_WORLD = sum(LENGTHS[:8]) + 24, sum(LENGTHS[:8]) + 28                                                      # nothing hurries while it is on the screen: no drums, no pluck
# the effects, in seconds of the film. A flight is loudest at its second; a hit is there at once, with its strength
S = dict(zip(range(1, 12), (int(a) for a in STARTS)))
FLIGHTS = [(S[1] + 6.2, 3.4), (S[2] + 9.6, 1.4), (S[4] - .1, 2.2), (S[4] + 8.7, 1.6), (S[6] - .2, 1.2), (S[7] + 3.3, 2.), (S[8], 1.8), (S[8] + 4.4, 1.4), (S[9] - .3, 1.8), (S[9] + 24.25, 2.2), (S[9] + 29.5, 1.8), (S[10] + 1., 2.), (S[10] + 5.8, 1.2), (S[10] + 8.9, 1.2), (S[11], 1.6), (S[11] + 5.6, 2.4)]
SWEEPS = [(S[5] + 5.1, 1.2), (S[6] + 2.1, 1.2), (S[6] + 7.9, 1.), (S[6] + 9.3, .9), (S[6] + 11.4, .9), (S[6] + 13.1, 1.6), (S[7] + 6.2, 1.8)]
HITS = [(S[10] + 2.2, .35), (S[1] + 9, .7), (S[2], .5), (S[3], .7), (S[4] + 14, .9), (S[5], .4), (S[6], .5), (S[7] + 2, 1.3), (S[8] + 10, .7), (S[9] + 24.4, .8), (S[10], .6), (S[11] + 12, 1.2)]
TICKS = [S[8] + .9 + 2.7 * k / 54 for k in range(0, 54, 2)] + [S[8] + 5.4 + .25 * k for k in range(6)] + [S[11] + 6.2 + .25 * k for k in range(10)] + [S[8] + .7 + .055 * k for k in range(22)] + [S[9] + 16.4 + .038 * k for k in range(52)] + [S[9] + 32.3 + .026 * k for k in range(68)]
BELLS = [(S[1] + 1.8, 83), (S[4] + .9, 79), (S[4] + 15, 88), (S[5] + 5.8, 83), (S[7] + 2, 83), (S[7] + 2.02, 91), (S[8] + 7.5, 86), (S[8] + 14.1, 88), (S[9] + 24.6, 79), (S[9] + 24.6, 86), (S[11] + 12, 83), (S[11] + 12.5, 88), (S[11] + 13, 91)]


def hz(m):
    return 440 * 2 ** ((np.asarray(m, float) - 69) / 12)


def filtered(x, f, kind="low", order=2):
    return sosfilt(butter(order, f, kind, fs=SR, output="sos"), x)


def put(out, x, at, gain=1.):
    i = int(at * SR)
    x = x[..., max(0, -i):max(0, N - i)]
    i = max(i, 0)
    out[..., i:i + x.shape[-1]] += x * gain


def midi(events, programs, path):
    """events: (second, length, channel, note, velocity)"""
    out = sorted([(s, 1, c, n, v) for s, l, c, n, v in events] + [(s + l, 0, c, n, 0) for s, l, c, n, v in events])

    def size(n):
        o = [n & 127]
        while n := n >> 7:
            o.append(128 | n & 127)
        return bytes(o[::-1])
    track = b"\x00\xff\x51\x03\x07\xa1\x20" + b"".join(bytes([0, 0xC0 | c, p]) for c, p in programs.items())
    last = 0
    for s, on, c, n, v in out:
        k = round(max(s, 0) * 960)
        track += size(k - last) + bytes([(0x90 if on else 0x80) | c, int(n), int(np.clip(v, 0, 127))])
        last = k
    track += size(4800) + b"\xff\x2f\x00"
    path.write_bytes(b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) + b"MTrk" + struct.pack(">I", len(track)) + track)


def played(events, programs, folder):
    midi(events, programs, folder / "a.mid")
    subprocess.run(["fluidsynth", "-ni", "-q", "-R", "0", "-C", "0", "-g", "0.6", "-r", str(SR), "-O", "s16", "-T", "wav", "-F", str(folder / "a.wav"), FONT, str(folder / "a.mid")], check=True, stdout=subprocess.DEVNULL)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(folder / "a.wav"), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).T[:, :N].astype(float)
    return np.pad(a, ((0, 0), (0, N - a.shape[1])))


def main(target):
    pads, bass, drums, air = np.zeros((2, N)), np.zeros(N), np.zeros(N), np.zeros((2, N))
    notes, soft = [], []                      # piano, pluck and bells; and strings
    for (chords, (pad, piano, pluck, beat, strings)), start in zip(SCENES, STARTS):
        chords = chords.split()
        for b, name in enumerate(chords):
            at = start + 2 * b
            if name == ".":
                continue
            root, *high = CHORDS[name]
            grow = .75 + .25 * b / max(1, len(chords) - 1)
            if b == 0 or chords[b - 1] != name:                                 # pads, bass and strings hold as long as the chord does
                long = 2 * next((k for k in range(1, len(chords) - b) if chords[b + k] != name), len(chords) - b)
                u = np.arange(int((long + 1.6) * SR)) / SR
                shape = np.clip(u / .9, 0, 1) ** 1.5 * np.clip((long + 1.6 - u) / 1.6, 0, 1) ** 1.5
                for k, m in enumerate(high):
                    for c in (0, 1):
                        x = sum(np.sin(2 * np.pi * hz(m + d * (1 + .4 * c)) * h * u + rng.random() * 6.28) / h ** 1.9 for d in (-.05, .06) for h in range(1, 6))
                        put(pads[c], x * shape * .05 * (1 - .1 * k), at - .25, pad * grow)
                low = np.sin(2 * np.pi * hz(root + 12) * u) + .3 * np.sin(4 * np.pi * hz(root + 12) * u)
                put(bass, low * np.clip(u / .05, 0, 1) * np.clip((long + .3 - u) / .5, 0, 1), at, .10 * max(pad, beat))
                if strings:
                    soft += [(at - .1, long + .2, 3, m, 35 + 60 * strings * grow) for m in (high[0], high[2], high[4])]
            if piano:                                                          # a figure of three against two, not the same in every other bar
                figure = ((0, 0), (0, 3), (.75, 4), (1.5, 2)) if b % 2 == 0 else ((0, 1), (.5, 3), (1, 5 - 1), (1.75, 2))
                notes += [(at + s + rng.normal(0, .006), 1.9 - s * .6, 0, high[i] + (12 if i == 4 and b % 4 == 2 else 0), 34 + 44 * piano * grow + rng.integers(-4, 5)) for s, i in figure]
                if b % 2 == 0:
                    notes.append((at, 3.6, 0, root + 24, 30 + 30 * piano))
            calm = SMALL_WORLD[0] <= at < SMALL_WORLD[1]
            if pluck and not calm:
                for k in range(8):
                    i = (0, 2, 4, 3, 1, 4, 2, 3)[(k + 3 * (b % 2)) % 8]
                    notes.append((at + k * .25, .22, 1, high[i] + 12, (30 + 52 * pluck * grow) * (1 if k % 2 == 0 else .72) + rng.integers(-3, 4)))
            if beat and not calm:
                u = np.arange(int(.5 * SR)) / SR
                kick = np.sin(2 * np.pi * (46 * u + 5.5 * (1 - np.exp(-u * 26)))) * np.exp(-u * 9)
                tick = filtered(rng.normal(size=len(u)), 6500, "high") * np.exp(-u * 70)
                for s in ((0, 1.25) if b % 2 == 0 else (0, .75, 1.25)):
                    put(drums, kick, at + s, .34 * beat)
                for s in np.arange(.25, 2, .5) if beat > .5 else (.5, 1.5):
                    put(drums, tick, at + s, .035 * beat)
    def breath(second, long, low, high, much):
        """Noise that opens and closes and goes from one side to the other"""
        u = np.arange(int(long * SR)) / SR / long
        x = filtered(filtered(rng.normal(size=len(u)), high), low, "high") * np.where(u < .5, (2 * u) ** 2.6, (2 - 2 * u) ** 1.7)
        side = .5 + .35 * np.sin((u - .5) * np.pi) * rng.choice((-1, 1))
        put(air, np.stack([x * np.sqrt(1 - side), x * np.sqrt(side)]), second - long / 2, much)
    for s, long in FLIGHTS:
        breath(s, long, 250, 2400, .16)
    for s, long in SWEEPS:
        breath(s, long, 1800, 7000, .05)
    for s, much in HITS:
        u = np.arange(int(3.4 * SR)) / SR
        put(air, np.sin(2 * np.pi * (36 * u + 3.4 * (1 - np.exp(-u * 9)))) * np.exp(-u * 1.7) * np.clip(u / .006, 0, 1), s, .36 * much)
        put(air, filtered(rng.normal(size=len(u)), 900) * np.exp(-u * 14), s, .10 * much)
    for s in TICKS:
        u = np.arange(int(.05 * SR)) / SR
        put(air, np.sin(2 * np.pi * rng.choice((2100, 2500, 2800)) * u) * np.exp(-u * 130), s + rng.normal(0, .003), .022)
    notes += [(s, 2.5, 2, n, 62) for s, n in BELLS]
    with tempfile.TemporaryDirectory() as d:
        keys = played(notes, {0: 0, 1: 45, 2: 9}, Path(d))                       # piano, pizzicato, glockenspiel
        bows = played(soft, {3: 49}, Path(d))
    keys, bows = (np.array([filtered(c, f) for c in x]) / np.abs(x).max() for x, f in ((keys, 6500), (bows, 4200)))
    level = lambda x, v: x * v
    dry = np.array([filtered(p, 1900) for p in pads]) * .9 + level(keys, .62) + level(bows, .36) + bass + drums + air
    u = np.arange(int(3.2 * SR)) / SR
    room = np.array([filtered(rng.normal(size=len(u)), 5000) * np.exp(-u * 2.1) * np.clip(u / .015, 0, 1) for _ in (0, 1)])
    room /= np.sqrt((room ** 2).sum(1, keepdims=True))
    wet = np.array([fftconvolve(dry[c] - bass - .8 * drums, room[c])[:N] for c in (0, 1)])
    mix = np.array([filtered(c, 28, "high") for c in dry + .4 * wet])
    t = np.arange(N) / SR
    mix *= np.clip(t / .8, 0, 1) * np.clip((T - .1 - t) / 2.6, 0, 1) ** 1.3
    mix = np.tanh(mix / np.percentile(np.abs(mix), 99.9) * .95)
    mix *= .56 / np.abs(mix).max()                     # about -16 LUFS
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", "-c:a", "pcm_s24le", target], input=mix.T.astype("<f4").tobytes(), check=True)
    for i, s in enumerate(STARTS[:-1]):
        print(f"{i + 1:2d} {s:4d} s  {20 * np.log10(np.sqrt((mix[:, s * SR:STARTS[i + 1] * SR] ** 2).mean())):.1f} dB")


if __name__ == "__main__":
    main(sys.argv[1])
