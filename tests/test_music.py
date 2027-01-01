"""Music under a film: made-up songs whose every sample is known, over cuts, speeds and joined shots of the clip of synthetic.py"""
import json
import subprocess
import types
import wave
from pathlib import Path

import numpy as np
import pytest

import synthetic
from instant import cli, export, music, project
from test_project import at, checked, clip, faults, film, made, raw          # noqa: F401, two are fixtures

RATE = 48000


def write(path, a, rate=RATE):
    a = np.atleast_2d(np.asarray(a).T).T
    with wave.open(str(path), "wb") as f:
        f.setparams((a.shape[1], 2, rate, 0, "NONE", "")); f.writeframes((a.clip(-1, 1) * 32767).round().astype("<i2").tobytes())
    return path


def ticks(seconds, every=.25, level=.5):
    """A song that says where in it you are: tick k, at k * every, is a burst of (20 + k) * 100 Hz, 20 ms long"""
    a, u = np.zeros((round(seconds * RATE), 2)), np.arange(960) / RATE
    for k in range(int(seconds / every)):
        i = round(k * every * RATE); a[i:i + 960] = level * np.sin(2 * np.pi * (20 + k) * 100 * u[:len(a[i:i + 960])])[:, None]
    return a


def heard(a, level=.5):
    """[(sample, which tick), ...]"""
    loud = np.nonzero(abs(a[:, 0]) > .15 * level)[0]; starts = loud[np.diff(loud, prepend=-9999) > 2000]
    return [(int(i), round(np.fft.rfft(a[i:i + 950, 0] * np.hanning(len(a[i:i + 950])), RATE)[:20000].__abs__().argmax() / 100 - 20)) for i in starts]


def stereo(path): return np.frombuffer(raw(path, "-map", "0:a", "-f", "f32le"), "<f4").reshape(-1, 2)


def piece(path, **more): return music.Piece(path, music.song(path), **more)


def under(p, n, begin=0, whole=None, talking=None): return np.concatenate(list(project._blocks(p.played(begin, n, whole or n, talking), n)))


def tune(bpm, seconds, first=.37):
    a, u = np.zeros(round(seconds * RATE)), np.arange(9600) / RATE; r, when = np.random.default_rng(0), np.arange(first, seconds - .3, 60 / bpm)
    for k, t in enumerate(when):
        i = round(t * RATE); a[i:i + 9600] += .5 * np.sin(2 * np.pi * (50 * u + 3 * (1 - np.exp(-u * 30)))) * np.exp(-u * 12) + k % 2 * .2 * r.normal(size=9600) * np.exp(-u * 25)
    return a * .7, when


# ---- a piece by itself, without an encoder: every sample

@pytest.mark.parametrize("ending,rate", [("wav", 48000), ("flac", 48000), ("mp3", 48000), ("m4a", 48000), ("ogg", 48000), ("mp3", 44100), ("wav", 44100)])
def test_formats(tmp_path, ending, rate):
    """Each begins where it should: an encoder's delay is not heard"""
    write(tmp_path / "a.wav", ticks(3)); out = tmp_path / f"b.{ending}"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "a.wav"), "-ar", str(rate), *(["-c:a", "libvorbis"] if ending == "ogg" else []), str(out)], check=True)
    s = music.song(out); assert abs(s.samples / RATE - 3) < .05 and len(s.peaks) == pytest.approx(s.samples / 480, abs=1) and .4 < s.peaks.max() < .7
    got = heard(under(piece(out, start=.5), RATE))
    assert [k for _, k in got] == [2, 3, 4, 5] and all(abs(i - (k * .25 - .5) * RATE) < (45 if ending in ("wav", "flac") else 60) for i, k in got), got


def test_place_start_and_length(tmp_path):
    a = ticks(4) + .01; write(tmp_path / "a.wav", a); n = 6 * RATE
    b = under(piece(tmp_path / "a.wav", at=1.5, start=.3, length=2, level=40), n); i, j = 72000, 14400
    assert not b[:i].any() and not b[i + 2 * RATE:].any() and np.allclose(b[i + 240:i + 2 * RATE - 240], .4 * a[j + 240:j + 2 * RATE - 240], atol=3e-5)
    assert abs(b[i]).max() < 1e-3 and abs(b[i + 2 * RATE - 1]).max() < 1e-3                     # cut into: a soft edge of 5 ms
    whole = piece(tmp_path / "a.wav"); assert np.allclose(under(whole, n)[:4 * RATE], a, atol=3e-5) and whole.span(n) == (0, 4 * RATE)       # all of it: not touched
    assert whole.span(3 * RATE) == (0, 3 * RATE)


def test_a_part_of_a_film_has_what_the_film_has_there(tmp_path):
    for p in (piece(write(tmp_path / "a.wav", ticks(3)), at=.5, start=.2, fade=(1, 2), repeat=True, level=70), piece(tmp_path / "a.wav", at=2, fade=(.5, .5))):
        whole = under(p, 10 * RATE); part = under(p, 3 * RATE, 4 * RATE + 77, 10 * RATE)
        assert whole.any() and np.allclose(part[:3 * RATE - 240], whole[4 * RATE + 77:7 * RATE + 77 - 240], atol=1e-6)


def test_repeat(tmp_path):
    p = piece(write(tmp_path / "a.wav", ticks(1)), start=.5, repeat=True); got = heard(under(p, 2 * RATE + 99))
    assert [k for _, k in got] == [2, 3] * 4 + [2] * (len(got) - 8) and all(abs(i - n * 12000) < (4 if n else 45) for n, (i, _) in enumerate(got))


def test_fades(tmp_path):
    write(tmp_path / "a.wav", np.full((10 * RATE, 2), .5)); b = under(piece(tmp_path / "a.wav", at=1, fade=(2, 3)), 8 * RATE)[:, 0]
    t = np.arange(8 * RATE) / RATE; assert np.allclose(b, .5 * np.clip(np.minimum((t - 1) / 2, (8 - t) / 3), 0, 1), atol=1e-3)


# ---- the mix

def test_limiter():
    quiet = np.full(4000, .8); assert (music.limits(quiet) == 1).all()
    r = np.random.default_rng(1); peaks = np.where(r.random(8000) < .01, r.uniform(1, 4, 8000), .5); g = music.limits(peaks)
    assert len(g) == 8001 and (np.maximum(g[1:], g[:-1]) * peaks <= music.TOP + 1e-9).all() and g.min() > .2 and abs(np.diff(g)).max() < .11
    one = music.limits(np.where(np.arange(8000) == 4000, 2., .5)); assert (one[:3990] == 1).all() and one[4000] < .45 and (one[4500:] == 1).all()     # back within half a second


def test_mix_never_clips_and_else_is_a_plain_sum(tmp_path):
    t = np.arange(20 * 1024) / RATE; loud, soft = (np.stack([k * np.sin(2 * np.pi * f * t)] * 2, 1).astype("<f4") for k, f in ((.9, 220), (.3, 330)))
    mix = lambda a, b: np.concatenate(list(music.mixed(iter(a.reshape(-1, 1024, 2)), [iter(b.reshape(-1, 1024, 2))], tmp_path / "raw")))
    assert np.array_equal(mix(soft, soft), soft + soft) and abs(loud + loud).max() > 1.7 and abs(mix(loud, loud)).max() <= music.TOP + 1e-6 and not (tmp_path / "raw").exists()


# ---- people who talk

def voice(seconds, pitch=130, seed=0):
    """Something like speech: pulses of a moving pitch through three resonances, in syllables"""
    n = round(seconds * RATE); t = np.arange(n) / RATE; r = np.random.default_rng(seed)
    f = pitch * (1 + .15 * np.sin(2 * np.pi * .7 * t) + .05 * np.sin(2 * np.pi * 3.1 * t)); ph = np.cumsum(f) / RATE; out = np.zeros(n)
    for k in range(1, 25):
        g = sum(w / (1 + ((k * f - c) / b) ** 2) for c, b, w in ((600, 120, 1), (1300, 150, .5), (2500, 200, .25))); out += g * np.sin(2 * np.pi * k * ph + r.random() * 6)
    return .08 * out * np.clip(np.sin(2 * np.pi * 2.2 * t) + .4, 0, 1)


def wind(seconds, level=.1, seed=3):
    """Noise that falls off towards the high notes and comes in gusts"""
    n = round(seconds * RATE); f = np.fft.rfftfreq(n, 1 / RATE); r = np.random.default_rng(seed)
    a = np.fft.irfft(np.fft.rfft(r.normal(size=n)) / np.maximum(f, 40) ** 1.1, n); return level * a / a.std() * (1 + .6 * np.sin(2 * np.pi * .23 * np.arange(n) / RATE))


def busy(a): return music.talking(a[:len(a) // 1024 * 1024].reshape(-1, 1024))


def test_talk_is_found_in_wind():
    a = wind(24, .03); a[8 * RATE:13 * RATE] += voice(5); b = busy(a); t = np.arange(len(b)) * 1024 / RATE
    assert b[(t > 8.3) & (t < 13)].mean() > .97 and not b[t < 7.5].any() and not b[t > 14.5].any()


def test_what_is_not_talk():
    t = np.arange(20 * RATE) / RATE; hum = .1 * sum(np.sin(2 * np.pi * 100 * k * t) / k for k in range(1, 12))
    assert not busy(wind(20, .1)).any() and not busy(np.random.default_rng(1).normal(size=20 * RATE) * .05).any() and not busy(hum).any() and not busy(np.zeros(5 * RATE)).any() and not busy(np.zeros(3000)).any()


def test_music_goes_down_while_somebody_talks(tmp_path):
    k = music.eased(np.repeat([0, 1, 0], 100) > 0); assert len(k) == 300 and k[:80].max() == 0 and k[130:170].min() > .999 and abs(np.diff(k)).max() < .05
    b = under(piece(write(tmp_path / "a.wav", np.full((6 * RATE, 2), .5)), duck=80), 300 * 1024 - 1024 * 20, talking=k)[:, 0]
    assert b[50 * 1024] == pytest.approx(.5, abs=1e-3) and b[150 * 1024] == pytest.approx(.1, abs=1e-3) and abs(np.diff(b[:270 * 1024])).max() < 1e-3


# ---- the project file

@pytest.fixture
def songs(clip): write(clip.path.with_name("song.wav"), ticks(4)); return clip


def test_project(songs):
    p = checked(songs, None, shots=[{"end": 4}, {"start": 6}], music=[{"file": "song.wav", "at": 2, "from": 1, "length": 2.5, "level": 60, "fade": [.5, 1], "duck": 70}, {"file": str(songs.path.with_name("song.wav")), "repeat": True}])
    a, b = p.music; assert (a.at, a.start, a.length, a.level, a.fade, a.repeat, a.duck) == (2, 1, 2.5, 60, (.5, 1), False, 70) and p.frames == 240 and [s.before for s in p.shots] == [0, 120]
    assert a.span(8 * RATE) == (2 * RATE, 4.5 * RATE) and b.span(8 * RATE) == (0, 8 * RATE)
    assert checked(songs).music == [] and checked(songs, music=[]).music == [] and checked(songs, {"options": {"sound-level": 30}}, options={"sound-level": 50}).shots[0].options.sound_level == 30


@pytest.mark.parametrize("given,said", [
    ({"file": "no.mp3"}, "music[0].file: there is no file "), ({}, "music[0].file: must be the path of a song"), ({"file": "a.insv"}, "music[0].file: a.insv has no sound that can be read"),
    ({"at": 10}, "music[0].at: 10 is not before the end of the film, 10.00 s"), ({"at": -1}, "music[0].at: -1 is not from 0"), ({"from": 4}, "music[0].from: 4 is not before the end of the song, 4.00 s"),
    ({"at": 8, "length": 3}, "music[0].length: the music would go on to 11.00 s, and the film ends at 10.00 s"), ({"from": 1, "length": 3.5}, 'music[0].length: the song has only 3.00 s from there. "repeat": true'),
    ({"level": 130}, "music[0].level: 130 is not from 0 to 100"), ({"duck": "much"}, 'music[0].duck: must be a number, not "much"'), ({"fade": 2}, "music[0].fade: must be [in, out] in seconds"),
    ({"fade": [3, 2]}, "music[0].fade: 3 and 2 are longer than the music, 4.00 s"), ({"repeat": 1}, "music[0].repeat: must be true or false"), ({"volume": 1}, "music[0]: unknown name 'volume'"), (3, "music[0]: must be an object")])
def test_messages(songs, given, said):
    got = faults(songs, music=[{"file": "song.wav", **given} if given else given] if isinstance(given, dict) else [given]); assert len(got) == 1 and got[0].startswith(said), got


def test_more_messages(songs):
    assert faults(songs, music={"file": "song.wav"}) == ['music: must be a list, [{"file": "song.mp3"}, ...]'] and faults(songs, options={"music-level": 3}) == ["options.music-level: is not an option here: music stands beside clip"]
    assert faults(songs, {"options": {"sound-level": 101}})[0].startswith("shots[0].options.sound-level:")
    songs.photo = True; assert "music: a photo makes pictures, and those have no sound" in faults(songs, music=[{"file": "song.wav"}])


# ---- films

SHOTS = [{"name": "a", "end": at(18), "cuts": [[at(3), at(8)]], "options": {"sound": "none"}}, {"name": "b", "end": at(10), "keys": [{"time": 0, "speed": .5}], "options": {"sound": "none"}},
         {"name": "c", "keys": [{"time": 0, "speed": 2}, {"time": at(10), "speed": 1}], "options": {"sound": "none"}}]                                    # 13 + 20 + 15 frames


def test_goes_on_over_cuts_speeds_and_joins(made, tmp_path):
    """From the encoded film: every tick of the song is at its time, in order, nothing missing"""
    write(tmp_path / "s.wav", ticks(3, .1)); m = [{"file": str(tmp_path / "s.wav"), "from": .5, "at": .1}]
    out, = film(made, tmp_path, SHOTS, tmp_path / "film.mp4", music=m); a = stereo(out); got = heard(a)
    assert len(a) == 48 * 1600 // 1024 * 1024 and [k for _, k in got][:14] == list(range(5, 19)) and all(abs(i - ((k - 5) * .1 + .1) * RATE) < 45 for i, k in got), got
    b = film(made, tmp_path / "apart", SHOTS, music=m)[1]                                     # the second shot alone: the music of its place in the film, second 13 / 30
    got = heard(stereo(b)); assert [k for _, k in got][:6] == list(range(9, 15)) and all(abs(i - ((k - 5) * .1 + .1 - 13 / 30) * RATE) < 30 for i, k in got), got


def test_levels(made, tmp_path):
    """The beep of the clip at the level of its shot, a song under it, and no clipping where both are loud"""
    shots = [{"name": "a", "options": {"sound-level": 50}}, {"name": "b"}]; flash = synthetic.FLASH / 30
    for name, level in (("without", None), ("quiet", 10), ("loud", 100)):
        out, = film(made, tmp_path, shots, tmp_path / f"{name}.mp4", options={"plain": True, "stitch": "template", "crf": 30, "sound-level": 100}, **({"music": [{"file": str(write(tmp_path / "s.wav", (sum(np.sin(2 * np.pi * f * np.arange(2 * RATE) / RATE + f) for f in (110, 220, 331, 554, 2100))).clip(-.95, .95))), "level": level}]} if level else {}))
        a = stereo(out)[:, 0]; beep = lambda t: np.abs(np.fft.rfft(a[(i := round((t + flash + .006) * RATE)):i + 960] * np.hanning(960)))[20] / 240           # 1000 Hz
        if level != 100: assert beep(0) == pytest.approx(.5 * beep(20 / 30), rel=.1) and beep(20 / 30) == pytest.approx(.5 * .5 ** .5, rel=.05), name               # ffmpeg spreads one channel over two like that
        else: assert abs(a).max() <= 1 and abs(a[9600:14400]).max() > .6


def test_nothing_changes_without_music(made, tmp_path, monkeypatch):
    """Not one sample, and the mixer is not even asked"""
    a, = film(made, tmp_path, SHOTS[1:] + [{"name": "d"}], tmp_path / "a.mp4"); monkeypatch.setattr(music, "mixed", None)
    b, = film(made, tmp_path, SHOTS[1:] + [{"name": "d", "options": {"sound-level": 100}}], tmp_path / "b.mp4", music=[]); assert raw(a, "-f", "md5") == raw(b, "-f", "md5")


def test_command_line(made, tmp_path, capsys):
    """`instant video` gives what a project with the same words gives"""
    write(tmp_path / "s.wav", ticks(3)); words = ["video", str(made), str(tmp_path / "v.mp4"), "--size", "512x256", "--plain", "--stitch", "template", "--crf", "12"]
    cli.main([*words, "--start", "3", "--music", str(tmp_path / "s.wav"), "--music-level", "60", "--sound-level", "30", "--music-from", ".5", "--music-fade", ".1,.2", "--music-at", ".05"])
    out, = film(made, tmp_path / "p", [{"start": at(3), "options": {"sound-level": 30}}], music=[{"file": str(tmp_path / "s.wav"), "level": 60, "from": .5, "fade": [.1, .2], "at": .05}])
    assert raw(out, "-map", "0:a", "-f", "md5") == raw(tmp_path / "v.mp4", "-map", "0:a", "-f", "md5") and raw(out, "-map", "0:v", "-f", "framemd5") == raw(tmp_path / "v.mp4", "-map", "0:v", "-f", "framemd5")
    cli.main([*words, "--sound", "none", "--music", str(tmp_path / "s.wav")]); assert [k for _, k in heard(stereo(tmp_path / "v.mp4"))] == [0, 1, 2]
    for more, said in ((["--music-level", "3"], "--music-level needs --music"), (["--music", "no.mp3"], "--music: there is no file no.mp3"), (["--music", str(tmp_path / "s.wav"), "--sound", "copy"], "copied sound cannot be mixed"), (["--music", str(tmp_path / "s.wav"), "--music-from", "9"], "--music-from: 9 is not before the end of the song")):
        with pytest.raises(SystemExit) as e: cli.main([*words, *more])
        assert said in str(e.value) + capsys.readouterr().err
    plan = {"instant": 1, "clip": str(made), "size": "512x256", "options": {"plain": True}, "shots": [{}], "music": [{"file": "s.wav", "duck": 70}]}; (tmp_path / "plan.json").write_text(json.dumps(plan)); cli.main(["check", str(tmp_path / "plan.json")])
    assert "music s.wav: 0.00 to 0.67 s of the film, level 100, 70 % quieter while people talk" in capsys.readouterr().out


def test_ducking_follows_the_clip(tmp_path, monkeypatch):
    """Cut, slowed down, and silent where the clip is not heard"""
    monkeypatch.setattr(music, "talk", lambda c: np.arange(600) * 1024 / RATE % 4 > 2); S = project.Stretch                                          # talk from 2 to 4, 6 to 8 ...
    shot = lambda *s, level=100, sound="sdk": project.Shot("a", None, None, [list(s)], (0, 0), types.SimpleNamespace(sound=sound, sound_level=level, sound_voices=100), project.Fraction(30))
    n = 60 * 1024 * 15; k = project._talking(types.SimpleNamespace(rate="30/1"), [shot(S(0, 120)), shot(S(60, 60, project.Fraction(1, 2))), shot(S(60, 60), sound="none"), shot(S(60, 60), level=0), shot(S(0, 120))], n)
    got = [bool(k[round(t * RATE / 1024)] > .5) for t in (1, 3, 5, 7, 9, 11, 13, 15)]; assert got == [False, True, True, True, False, False, False, True] and len(k) == n // 1024 + 1
