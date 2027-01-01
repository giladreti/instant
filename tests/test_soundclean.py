"""The clip's sound in parts. But for the last test without the network: a made-up one takes its place, which knows what it was given"""
import subprocess
from types import SimpleNamespace as N

import numpy as np
import pytest

from instant import cli, export, project, soundclean
from instant.soundclean import AROUND, JOIN, RATE, STEP, WHOLE
from test_web import film          # noqa: F401, a fixture

T = np.arange(13 * RATE) / RATE
VOICE, SONG = .2 * np.sin(2 * np.pi * 1000 * T) * (T % 1 < .5), .1 * sum(np.sin(2 * np.pi * f * T) for f in (110, 165, 220, 277))
NOISE = np.random.default_rng(1).normal(0, .02, len(T))


def options(**k): return N(**{f"sound_{n}": v for n, v in k.items()})


def written(path, *sides):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", str(len(sides)), "-i", "-", "-c:a", "pcm_f32le", str(path)], input=np.stack(sides, 1).astype("<f4").tobytes(), check=True)
    return N(path=path, rate="30000/1001", channels=len(sides))


def sound(clip, start=0, n=12 * RATE): return np.concatenate(list(export.raw_sound(clip, start, n // 1024 * 1024)))


def heard_in(file): return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, check=True).stdout, "<f4")[::2]


@pytest.fixture
def made_up(monkeypatch, tmp_path):
    """Finds VOICE in the sound by looking up where it is from"""
    asked = []

    class Net:
        def __call__(self, x):
            k = next(k for k in range(4) if abs(x[:RATE] - TOLD[0][k * STEP:][:RATE]).max() < 1e-4 or abs(x[:RATE] - TOLD[-1][k * STEP:][:RATE]).max() < 1e-4)
            asked.append(k)
            return np.pad(VOICE, (0, STEP * 2))[k * STEP:][:WHOLE].astype("f4")
    TOLD = [VOICE + SONG + NOISE]
    monkeypatch.setattr(soundclean, "Network", Net), monkeypatch.setattr(soundclean, "missing", lambda: ""), monkeypatch.setattr(soundclean.draft, "folder", lambda path: tmp_path / "kept")
    return N(clip=written(tmp_path / "a.wav", *TOLD * 2), asked=asked, told=TOLD, folder=tmp_path)


def test_without_a_level_nothing_is_touched(monkeypatch):
    monkeypatch.setattr(soundclean, "missing", lambda: pytest.fail("nobody needs the network"))
    clip = N(channels=2)
    for o in (N(), options(voices=100, wind=100, rest=100)): assert soundclean.heard(clip, o, [(0, 9)], None) is clip
    assert soundclean.heard(N(channels=0), options(wind=0), [], None).channels == 0 and soundclean.levels(options(rest=40)) == (1, 1, .4)


def test_says_what_is_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("INSTANT_MODELS", str(tmp_path))
    with pytest.raises(ValueError, match="sync --extra sound|tools/sound/model.py"): soundclean.heard(N(channels=2), options(wind=0), [(0, 9)], tmp_path)


def test_every_part_gets_its_level(made_up):
    m, n = made_up, 12 * RATE // 1024 * 1024; get = lambda **level: sound(soundclean.heard(m.clip, options(**level), [(0, 360)], m.folder))
    for level, want in (({"voices": 0}, SONG + NOISE), ({"wind": 0, "rest": 0}, VOICE), ({"voices": 200}, 2 * VOICE + SONG + NOISE), ({"voices": 50, "wind": 0, "rest": 0}, .5 * VOICE), ({"wind": 50, "rest": 50}, VOICE + .5 * (SONG + NOISE))):
        got = get(**level); assert got.shape == (n, 2) and abs(got - want[:n, None]).max() < 2e-4, level
    assert sorted(m.asked) == [0, 1, 2]                            # the first time only
    was = sound(m.clip); assert abs(was - (VOICE + SONG + NOISE)[:n, None]).max() < 1e-6
    # the song has its low notes far above the noise, as wind has; the 1000 Hz of the voice are not touched. Both parts taken out come to what both hold
    f = np.fft.rfftfreq(5 * RATE, 1 / RATE); at = lambda a, hz: abs(np.fft.rfft(a[3 * RATE:8 * RATE, 0]))[abs(f - hz) < 1].max(); calm, only = get(wind=0), get(voices=0, rest=0)
    assert at(calm, 110) < .1 * at(was, 110) and at(only, 110) > .9 * at(was, 110) and at(calm, 1000) == pytest.approx(at(was, 1000), rel=.02) and abs(calm + only - was).max() < 2e-4


def test_a_shot_sounds_the_same_wherever_it_begins(made_up):
    m, a, n = made_up, {"voices": 60, "wind": 0, "rest": 70}, 2 * RATE
    whole, notes = sound(soundclean.heard(m.clip, options(**a), [(0, 360)], m.folder)), []
    part = sound(soundclean.heard(m.clip, options(**a), [(165, 60)], m.folder, notes.append), 165, n)
    at = round(165 * 1001 / 30000 * RATE); assert abs(part - whole[at:at + len(part)]).max() < 1e-6 and not notes


def test_sides_that_differ_stay_apart(made_up):
    m = made_up; m.told.append(m.told[0] + .1 * np.sin(2 * np.pi * 3000 * T)); clip = written(m.folder / "b.wav", *m.told)
    got = sound(soundclean.heard(clip, options(voices=0), [(0, 360)], m.folder)); assert abs(got - (np.stack(m.told, 1) - VOICE[:, None])[:len(got)]).max() < 2e-4


def test_louder_voices_do_not_clip(made_up):
    m = made_up
    got = sound(soundclean.heard(m.clip, options(voices=200), [(0, 360)], m.folder)); assert abs(got).max() <= .99
    x = np.stack([np.sin(2 * np.pi * 300 * T[:RATE])] * 2, 1).astype("f4"); x[:RATE // 2] *= .5; x[RATE // 2:] *= 1.8; y = x.copy(); soundclean._limit(y, abs(y).reshape(-1, 960).max(1).tolist())
    assert abs(y).max() <= .9901 and abs(y[-RATE // 4:]).max() > .95 and np.array_equal(y[:RATE // 3], x[:RATE // 3])


def test_wind_is_the_rumble_and_not_the_water():
    rng = np.random.default_rng(2); n = STEP + 2 * AROUND; f = np.maximum(np.fft.rfftfreq(n, 1 / RATE), 1)
    made = lambda shape, loud: (lambda a: a / a.std() * loud)(np.fft.irfft(np.fft.rfft(rng.normal(size=n)) * shape, n)).astype("f4")
    gust, water = made(1 / (1 + (f / 40) ** 2), .1), made((f > 50) / (1 + (f / 4000) ** 2), .03)
    db = lambda a: 20 * np.log10(a.std()); cut = lambda a: a[AROUND:-AROUND]
    assert db(cut(gust) - soundclean.wind(gust)) < db(gust) - 12 and db(cut(water) - soundclean.wind(water)) > db(water) - .5
    assert db(cut(gust + water) - soundclean.wind(gust + water) - cut(water)) < db(gust) - 8


def test_in_a_project_and_on_the_command_line(made_up, film, tmp_path, monkeypatch):
    """The sound of a shot is cleaned before its cuts and speeds, and only in that shot"""
    monkeypatch.setenv("INSTANT_DECODE", "cpu"); seen = []
    def heard(clip, o, spans, folder, note=None): seen.append((soundclean.levels(o), spans)); return N(**vars(clip) | {"path": loud}) if soundclean.levels(o) else clip
    loud = written(tmp_path / "loud.wav", *[.3 * np.sin(2 * np.pi * 500 * T)] * 2).path; monkeypatch.setattr(soundclean, "heard", heard)
    small = {"plain": True, "stitch": "template", "accessory": "none"}; shots = [{"name": "a", "end": .3}, {"name": "b", "end": .66, "cuts": [[.2, .4]], "options": {"sound-voices": 150, "sound-wind": 0}}]
    plan = project.check({"instant": 1, "clip": str(film), "size": "256x128", "options": small, "shots": shots}); project.render(plan, tmp_path, tmp_path / "all.mp4")
    assert seen == [(None, [(0, 9)]), ((1.5, 0, 1), [(0, 6), (12, 8)])]
    tone = lambda file, a, b: (lambda x: abs(np.fft.rfft(x))[round(500 * (b - a))] / len(x) * 2)(heard_in(file)[round(a * RATE):round(b * RATE)])
    assert tone(tmp_path / "all.mp4", .04, .24) < .05 and tone(tmp_path / "all.mp4", .34, .46) == pytest.approx(.3, abs=.03) and tone(tmp_path / "all.mp4", .54, .7) == pytest.approx(.3, abs=.03)
    words = ["video", str(film), str(tmp_path / "v.mp4"), "--plain", "--stitch", "template", "--accessory", "none", "--size", "256x128", "--count", "20"]; seen.clear()
    assert not cli.main([*words, "--sound-rest", "0"]) and seen == [((1, 1, 0), [(0, 20)])] and tone(tmp_path / "v.mp4", .1, .5) == pytest.approx(.3, abs=.03)
    with pytest.raises(SystemExit, match="copied sound"): cli.main([*words, "--sound-rest", "0", "--sound", "copy"])
    assert not cli.main([*words, "--sound-rest", "0", "--sound", "none"]) and len(seen) == 1


@pytest.mark.skipif(bool(soundclean.missing()), reason="needs the network: uv run tools/sound/model.py")
def test_the_network():
    """Neither noise nor a chord is a voice"""
    net = soundclean.Network(); strings = sum(np.sin(2 * np.pi * f * k * T[:WHOLE]) / k * np.exp(-3 * (T[:WHOLE] % .5)) for f in (196, 247, 294) for k in range(1, 8)).astype("f4") * .05
    for x in (np.random.default_rng(4).normal(0, .05, WHOLE).astype("f4"), strings): assert net(x).std() < .1 * x.std()
    assert not net(np.zeros(WHOLE, "f4")).any() and JOIN == RATE
