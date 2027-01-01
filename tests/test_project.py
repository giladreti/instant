"""Project files: the frames a shot shows, camera curves, cuts and messages without any clip; then films of the made-up clip of synthetic.py"""
import json
import subprocess
from fractions import Fraction
from types import SimpleNamespace as N

import numpy as np
import pytest

import synthetic
from instant import cli, export, project, render, view
from instant.project import Stretch

F = Fraction


def flat(pieces): return [n for p in pieces for s in p for n in s.shown]


def test_frames_of_a_plain_shot(): assert flat(project.pieces(3, 9)) == [3, 4, 5, 6, 7, 8]


def test_cuts():
    assert flat(project.pieces(0, 10, [(2, 5), (7, 8)])) == [0, 1, 5, 6, 8, 9]
    assert [[(s.first, s.many) for s in p] for p in project.pieces(0, 10, [(4, 6), (2, 5)])] == [[(0, 2)], [(6, 4)]]        # they overlap, in any order
    assert flat(project.pieces(2, 6, [(0, 3), (5, 9)])) == [3, 4]                    # beyond the shot
    assert project.pieces(2, 6, [(0, 9)]) == []


def test_speed():
    assert flat(project.pieces(0, 10, speeds=[(0, F(2))])) == [0, 2, 4, 6, 8]
    assert flat(project.pieces(0, 3, speeds=[(0, F(1, 2))])) == [0, 0, 1, 1, 2, 2]
    assert flat(project.pieces(0, 6, speeds=[(0, F("1.5"))])) == [0, 1, 3, 4]
    assert flat(project.pieces(0, 10, speeds=[(4, F(3)), (7, F(1))])) == [0, 1, 2, 3, 4, 7, 8, 9]           # as shot before the first key
    assert flat(project.pieces(0, 12, [(4, 8)], [(2, F(2))])) == [0, 1, 2, 8, 10]                         # and it goes on after a cut
    assert flat(project.pieces(5, 8, speeds=[(0, F(1)), (2, F(3)), (20, F(1))])) == [5]               # keys outside the shot
    for speed in ("0.5", "0.7", "1", "2.3", "20"):
        s = Stretch(100, 997, F(speed)); assert abs(len(s.shown) - 997 / float(speed)) < 1 and s.shown == sorted(s.shown) and s.shown[-1] < 1097


def test_loudness():
    k = project.loudness(np.array([0, .25, .5, 5, 9, 9.5, 10]), 10, (.5, 1)); assert k.tolist() == [0, .5, 1, 1, 1, .5, 0]
    assert (project.loudness(np.arange(5.), 5, (0, 0)) == 1).all()


def test_blocks():
    a = np.arange(6000, dtype="<f4").reshape(-1, 2)
    b = list(project._blocks([a[:10], a[10:2500], a[2500:]], 2048)); assert [len(x) for x in b] == [1024] * 2 and (np.concatenate(b) == a[:2048]).all()
    b = np.concatenate(list(project._blocks([a], 4096))); assert (b[:3000] == a).all() and not b[3000:].any()


def yaws(keys, times): m = view.path(keys); return [m.at(t).yaw for t in times]


def test_moves():
    keys = lambda how: [{"time": 0, "yaw": 0, "move": how}, {"time": 4, "yaw": 40}]
    assert yaws(keys("linear"), (0, 1, 2, 4, 5)) == pytest.approx([0, 10, 20, 40, 40])
    assert yaws(keys("hold"), (0, 3.99, 4)) == [0, 0, 40]
    assert yaws(keys("ease"), (0, 1, 2, 3)) == yaws([{"time": 0, "yaw": 0}, {"time": 4, "yaw": 40}], (0, 1, 2, 3)) and yaws(keys("ease"), (1,))[0] < 10
    assert yaws(keys("smooth"), (0, 1, 2, 4)) == pytest.approx([0, 6.25, 20, 40])


def test_smooth_goes_through_the_keys_without_stopping_or_overshooting():
    way = [(0, 0), (2, 30), (3, 50), (5, 55), (8, 20)]
    m = view.path([{"time": t, "yaw": y, "pitch": 5, "move": "smooth"} for t, y in way])
    t = np.arange(0, 8, .001); y = np.array([m.at(v).yaw for v in t]); v = np.gradient(y, t)
    assert [m.at(a).yaw for a, _ in way] == pytest.approx([b for _, b in way]) and all(m.at(a).pitch == 5 for a in t[::100])
    assert abs(np.diff(v)).max() < .2 and v[(t > .5) & (t < 4)].min() > 1             # no jump in speed, no stop at the keys it passes
    assert y.min() > -.001 and y.max() < 55.001 and abs(v[0]) < .1 and abs(v[-1]) < .1 and abs(v[5000]) < .1             # at rest at the ends and where it turns


def test_smooth_beside_another_move():
    m = view.path([{"time": 0, "yaw": 0, "move": "linear"}, {"time": 1, "yaw": 10, "move": "smooth"}, {"time": 2, "yaw": 20, "move": "smooth"}, {"time": 3, "yaw": 30, "move": "hold"}, {"time": 4, "yaw": 0}])
    assert m.at(.5).yaw == pytest.approx(5) and 0 < m.at(1.01).yaw - 10 < .01 and m.at(2.01).yaw - 20 > .1 and m.at(3.5).yaw == 30


@pytest.mark.parametrize("speed", (.5, .8, 2, 4))
def test_sound_keeps_its_place_and_pitch(tmp_path, speed):
    """Beeps of 0.3 s in raw_sound: their middle is where the picture has it, their pitch as before"""
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc='0.5*sin(2*PI*1000*t)*lt(mod(t,1.37),0.3)':s=48000:d=12", "-c:a", "pcm_f32le", str(tmp_path / "a.wav")], check=True)
    a = np.concatenate(list(export.raw_sound(N(path=tmp_path / "a.wav", rate="30/1", channels=1), 0, int(12 / speed * 48000) // 1024 * 1024, speed)))[:, 0]
    t = np.arange(len(a)) / 48000
    for i in range(1, 8):
        k = abs(t - (1.37 * i + .15) / speed) < .3 / speed; loud = t[k][abs(a[k]) > .05]
        assert abs((loud[0] + loud[-1]) / 2 - (1.37 * i + .15) / speed) < .012
        x = a[(t > loud[0] + .02) & (t < loud[-1] - .02)] if speed < 4 else a[(t > loud[0]) & (t < loud[-1])]
        assert abs(np.diff(np.signbit(x)).sum() / 2 / (len(x) / 48000) - 1000) < 40


# ---- the file

@pytest.fixture
def clip(monkeypatch, tmp_path):
    c = render.Clip(tmp_path / "a.insv", {"offset_state": 0}, "X4", (2880, 2880), "30/1", True, "yuvj420p", 300, F(10), 10 ** 7, 2)
    c.path.write_bytes(b"")
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, path: c))
    return c


def checked(clip, shot=None, /, **more): return project.check({"instant": 1, "clip": "a.insv", "shots": [{} if shot is None else shot], **more}, clip.path.parent)


def faults(clip, /, *a, **k):
    with pytest.raises(ValueError) as e: checked(clip, *a, **k)
    return str(e.value).split("\n")


def test_a_full_project(clip):
    p = checked(clip, {"name": "a", "start": 1, "end": 7, "cuts": [[2, 3]], "view": "perspective", "fade": [.5, 1], "options": {"exposure": 20, "flowstate": False},
                       "keys": [{"time": 1, "yaw": -58, "fov": 92}, {"time": 5, "yaw": -50, "move": "smooth", "speed": 2}]}, size="1280x720", options={"stitch": "template", "exposure": 5, "contrast": 7, "10bit": True, "fusion": False})
    s, = p.shots
    assert s.frames == 30 + 60 + 30 and s.seconds == 4 and s.size == (1280, 720) and s.look.at(3).yaw == -54
    a = s.options; assert (a.exposure, a.contrast, a.flowstate, a.stitch, a.ten_bit, a.fusion, a.denoise) == (20, 7, False, "template", True, False, None)


def test_what_is_left_out(clip):
    s, = checked(clip).shots; assert (s.name, s.size, s.look, s.frames) == ("shot1", (5760, 2880), None, 300)
    s, = checked(clip, {"keys": [{"time": 0, "yaw": 9}]}).shots; assert s.size == (1920, 1080) and s.look.at(0) == view.View(yaw=9)
    s, = checked(clip, {"keys": [{"time": 0, "speed": 4}]}).shots; assert s.look is None and s.frames == 75


def test_bitrate():
    q = project._parser(False)
    for v, good in (("60M", True), ("7.5M", True), (60000000, True), ("800k", True), ("lots", False), ("", False), ("-5M", False), ("0", False)):
        faults = project._Faults(); project._options(faults, "options", q, {"bitrate": v}, True); assert (not faults) == good, (v, faults)
    assert faults == ['options.bitrate: must be bits a second, such as 60M, not "0"']

@pytest.mark.parametrize("shot,said", [
    ({"strat": 1}, "shots[0]: unknown name 'strat', did you mean 'start'?"),
    ({"start": "1"}, 'shots[0].start: must be a number, not "1"'),
    ({"end": 11}, "shots[0].end: 11 is after the end of the clip, 10.000"),
    ({"start": 5, "end": 5}, "shots[0].end: 5 is not after the start, 5"),
    ({"cuts": [[1, 2], [4, 3]]}, "shots[0].cuts[1]: ends at 3, not after its beginning at 4"),
    ({"cuts": [[1]]}, "shots[0].cuts[0]: must be [from, to] in seconds of the clip, not [1]"),
    ({"cuts": [[0, 10]]}, "shots[0].cuts: leave nothing of the shot"),
    ({"fade": [1, -1]}, "shots[0].fade: -1 is not from 0 to inf"),
    ({"end": 1, "fade": [1, 1]}, "shots[0].fade: 1 and 1 are longer than the shot, 1.00 s"),
    ({"name": "a/b"}, 'shots[0].name: must be text that can name a file, not "a/b"'),
    ({"view": "wide"}, 'shots[0].view: must be null (the whole sphere) or one of perspective, fisheye, small-world, magic-ball, panini, not "wide"'),
    ({"view": "fisheye", "keys": [{"time": 0}, {"time": 1, "yaww": 2}]}, "shots[0].keys[1]: unknown name 'yaww', did you mean 'yaw'?"),
    ({"view": "fisheye", "keys": [{"yaw": 1}]}, "shots[0].keys[0].time: is missing: seconds of the clip"),
    ({"view": "fisheye", "keys": [{"time": 2}, {"time": 1}]}, "shots[0].keys[1].time: 1 must come after the key before it, 2"),
    ({"view": "fisheye", "keys": [{"time": 0, "fov": 200}]}, "shots[0].keys[0]: fov must be from 1 to 179 and distance from 0 to 1.8"),
    ({"view": "fisheye", "keys": [{"time": 0, "move": "jump"}]}, "shots[0].keys[0]: move must be one of ease, linear, smooth, hold"),
    ({"view": "fisheye", "keys": [{"time": 0, "speed": 30}]}, "shots[0].keys[0].speed: 30 is not from 0.5 to 20"),
    ({"view": None, "keys": [{"time": 0, "yaw": 3}]}, "shots[0].keys[0]: yaw has no use without a view, and view is null here (the whole sphere)"),
    ({"options": {"exposur": 1}}, "shots[0].options.exposur: unknown option, did you mean 'exposure'?"),
    ({"options": {"exposure": 500}}, "shots[0].options.exposure: exposure must be a whole number from -100 to 100"),
    ({"options": {"fusion": 1}}, "shots[0].options.fusion: must be true or false, not 1"),
    ({"options": {"crf": 20}}, "shots[0].options.crf: holds for the whole project: put it into the options beside clip"),
    ({"options": {"yaw": 20}}, "shots[0].options.yaw: is not an option here: size stands beside clip; start, end, view and keys stand in the shot"),
    ({"options": {"sound": "copy"}}, "shots[0].options.sound: sdk or none: copied sound cannot be cut"),
    (7, "shots[0]: must be an object, {...}")])
def test_messages(clip, shot, said): assert faults(clip, shot) == [said]


def test_says_early_that_the_sdk_is_missing(clip, monkeypatch):
    monkeypatch.delenv("INSTANT_SDK", raising=False)
    got = faults(clip, shots=[{"name": "a"}, {"name": "b"}], options={"stitch": "sdk-ai"})
    assert len(got) == 1 and got[0].startswith("options.stitch: this needs the MediaSDK")
    assert faults(clip, shots=[{"name": "a"}, {"name": "b", "options": {"sdk-defringe": True}}])[0].startswith("shots[1].options.sdk-defringe: this needs")


def test_all_faults_at_once(clip):
    got = faults(clip, {"start": -1, "view": "x"}, instant=2, size="10x10", options={"stitch": "glue"}, shoots=[])
    assert [g.split(":")[0] for g in got] == ["project", "instant", "size", "options.stitch", "shots[0].view", "shots[0].start"] and "invalid choice" in got[3]
    assert faults(clip, clip="b.insv")[0].startswith("clip: there is no file")
    assert "same" not in faults(clip, shots=[{"name": "a"}, {"name": "a"}])[0] and "shots[1].name: 'a' is the name of shots[0] too" in faults(clip, shots=[{"name": "a"}, {"name": "a"}])
    assert "twice as wide" in faults(clip, size="1920x1080")[0]


def test_file(clip, tmp_path):
    made = project.new(clip.path, tmp_path); made["shots"][0].update(name="a [b]  {c}", keys=[{"time": 0, "speed": 2}])
    project.save(made, tmp_path / "p.json"); text = (tmp_path / "p.json").read_text()
    assert project.load(tmp_path / "p.json") == made and made["clip"] == "a.insv" and '{"time": 0, "speed": 2}' in text
    assert project.check(made, tmp_path).shots[0].frames == 150
    (tmp_path / "p.json").write_text("{,}")
    with pytest.raises(ValueError, match="is not JSON: .*line 1"): project.load(tmp_path / "p.json")
    with pytest.raises(SystemExit, match="there already"): cli.main(["edit", str(clip.path), "-o", str(tmp_path / "p.json")])


def test_selection_and_preview(clip):
    data = {"instant": 1, "clip": "a.insv", "options": {"denoise": True, "crf": 10}, "shots": [{"name": "a"}, {"name": "b", "view": "perspective"}]}
    p = project.check(data, clip.path.parent, only=["b"], preview=True); assert [s.name for s in p.shots] == ["b"] and p.shots[0].size == (960, 540) and p.shots[0].options.stitch == "template"
    assert project.check(data, clip.path.parent, preview=True).shots[0].size == (960, 480)
    with pytest.raises(ValueError, match="no shot is called 'c'; there are a, b"): project.check(data, clip.path.parent, only=["c"])
    with pytest.raises(ValueError, match="1920x1080 and 5760x2880"): project.render(project.check(data, clip.path.parent), "x", "film.mp4")


def test_never_over_the_clip(clip, tmp_path):
    p = checked(clip)
    with pytest.raises(ValueError, match="end in .mp4"): project.render(p, tmp_path, clip.path)
    p.clip.path = tmp_path / "shot1.mp4"; p.clip.path.write_bytes(b"")
    with pytest.raises(ValueError, match="overwrite the clip"): project.render(p, tmp_path)


# ---- films

@pytest.fixture(scope="module")
def made(tmp_path_factory): return synthetic.make(tmp_path_factory.mktemp("made") / "a.insv", False)


def raw(path, *a): return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), *a, "-"], capture_output=True, check=True).stdout
def light(path): return np.frombuffer(raw(path, "-map", "0:v", "-vf", "scale=64:32,format=gray", "-f", "rawvideo"), np.uint8).reshape(-1, 32, 64).mean((1, 2))
def sound(path): return np.frombuffer(raw(path, "-map", "0:a", "-ac", "1", "-f", "f32le"), "<f4")


def film(made, folder, shots, join=None, **more):
    data = {"instant": 1, "clip": str(made), "size": "512x256", "options": {"plain": True, "stitch": "template", "crf": 12}, "shots": shots, **more}
    return project.render(project.check(data), folder, join)


def together(path, *spans, by=.012):
    """The frames that flash and the time that beeps are the same: [(first, last + 1), ...]"""
    bright, loud = light(path), np.nonzero(abs(sound(path)) > .1)[0] / 48000
    assert np.nonzero(bright > 170)[0].tolist() == [n for a, b in spans for n in range(a, b)], bright
    edges = [loud[0], *(t for i in np.nonzero(np.diff(loud) > .02)[0] for t in loud[i:i + 2]), loud[-1]]
    assert edges == pytest.approx([n / 30 for s in spans for n in s], abs=by)


at = lambda n: round(n / 30, 4)
FLASH = synthetic.FLASH


def test_same_as_instant_video(made, tmp_path):
    """Pictures and sound, to the end of the clip and only a part, on a moving view and with the settings that come by default"""
    keys = [{"time": 0, "yaw": 10, "fov": 80}, {"time": .5, "yaw": 60}]
    for name, shot, more in (("end", {"start": at(8)}, ["--start", 8]), ("part", {"start": at(3), "end": at(9)}, ["--start", 3, "--count", 6])):
        cli.main(["video", str(made), str(tmp_path / "cli.mp4"), "--size", "512x256", "--keys", json.dumps(keys), *map(str, more)])
        ours, = film(made, tmp_path, [{"name": name, **shot, "keys": keys}], options={})
        for what in (["-map", "0:v", "-f", "framemd5"], ["-map", "0:a", "-f", "md5"]): assert raw(ours, *what) == raw(tmp_path / "cli.mp4", *what)
        for f in (ours, tmp_path / "cli.mp4"): f.unlink()


def test_cut_and_speed(made, tmp_path):
    a, b, c, d = film(made, tmp_path, [{"name": "cut", "cuts": [[at(3), at(8)]]}, {"name": "slow", "keys": [{"time": at(10), "speed": .5}]},
                                    {"name": "fast", "end": at(18), "keys": [{"time": at(0), "speed": 2}, {"time": at(8), "speed": 1}]}, {"name": "racing", "keys": [{"time": 0, "speed": 6}]}])
    together(a, (FLASH - 5, FLASH - 4)); together(b, (14, 16), by=.035); together(c, (8, 9))
    assert [len(light(p)) for p in (a, b, c, d)] == [15, 30, 14, 4] and light(d)[2] > 170 and not sound(d).any()
    for p in (a, b, c, d): assert 0 <= len(light(p)) / 30 - len(sound(p)) / 48000 < .022


def test_join(made, tmp_path):
    out, = film(made, tmp_path, [{"name": "a", "start": at(10), "end": at(15)}, {"name": "b", "view": "perspective", "start": at(11), "end": at(16), "keys": [{"time": 0, "speed": .5}]},
                                 {"name": "c", "start": at(12), "options": {"sound": "none"}}], tmp_path / "film.mp4")
    v = light(out); assert out.name == "film.mp4" and len(v) == 5 + 10 + 8 and sorted(p.name for p in tmp_path.iterdir()) == ["film.mp4"]
    assert np.nonzero(v > 170)[0].tolist() == [2, 7, 8, 15] and not (abs(sound(out)[round(15 / 30 * 48000) + 1100:]) > .01).any()
    loud = np.nonzero(abs(sound(out)[:24000]) > .1)[0] / 48000; assert loud[[0, -1]] == pytest.approx([2 / 30, 9 / 30], abs=.035)


def test_fades(made, tmp_path):
    a, b = film(made, tmp_path, [{"name": "a"}, {"name": "b", "start": 0, "end": at(20), "fade": [at(4), at(10)]}])
    k = project.loudness((np.arange(20) + .5) / 30, 20 / 30, (4 / 30, 10 / 30)); assert light(b) == pytest.approx(light(a)[:20] * k, abs=1.5)
    peak = lambda p: abs(sound(p)).max(); assert peak(b) / peak(a) == pytest.approx(.78, abs=.05)


def test_stopped_encoder(made, tmp_path):
    with pytest.raises((ValueError, subprocess.CalledProcessError)): film(made, tmp_path, [{}], options={"plain": True, "stitch": "template", "preset": "nothing"})
    assert not list(tmp_path.iterdir())


def test_the_example_in_the_docs(clip):
    """docs/projects.md: its project is right, and as long as it says there"""
    text = (synthetic.Path(__file__).parents[1] / "docs/projects.md").read_text(); blocks = [b.split("\n```")[0] for b in text.split("```json\n")[1:]]
    clip.rate, clip.frames = "30000/1001", 1200
    data = json.loads(blocks[0]); clip.path.with_name(data["clip"]).write_bytes(b"")
    said = "\n".join(f"{s.name}: {s.seconds:.2f} s, {s.size[0]}x{s.size[1]}" + (f", {len(s.pieces)} pieces" if len(s.pieces) > 1 else "") for s in project.check(data, clip.path.parent).shots); assert said in text, said
    plan = project.check(json.loads(blocks[1]), clip.path.parent); assert [s.seconds for s in plan.shots] == pytest.approx([7], abs=.05)         # from one view into another
    readme = json.loads((synthetic.Path(__file__).parents[1] / "README.md").read_text().split("```json\n")[1].split("\n```")[0]); clip.path.with_name(readme["clip"]).write_bytes(b""); clip.frames = 1500
    assert [s.name for s in project.check(readme, clip.path.parent).shots] == ["walk", "view"]
    (clip.path.parent / "music").mkdir(); (clip.path.parent / "music/song.mp3").write_bytes(b""); mp = pytest.MonkeyPatch(); mp.setattr(project.music, "song", lambda p: project.music.Song(48000 * 200, None))
    plan = project.check(json.loads(blocks[2]), clip.path.parent); mp.undo(); assert plan.music[0].duck == 70 and [s.options.sound_level for s in plan.shots] == [50, 100]
    clip.photo = True; data = json.loads(blocks[3]); clip.path.with_name(data["clip"]).write_bytes(b""); assert len(project.check(data, clip.path.parent).shots) == 2


def test_defog_speaks_to_whoever_asked(monkeypatch):
    said = []; monkeypatch.setattr(cli.fog, "find", lambda *a, **k: None); monkeypatch.setattr(cli.fog, "lacks", lambda c: "")
    a = cli.parser().parse_args(["frames", "a.insv", "x", "--defog", "50"]); a.note = said.append
    assert cli.defog(a, None, 0, 5) is None and said == ["defog: both lenses are clear, nothing is changed"]


def test_names_with_brackets_stay_as_they_are(tmp_path):
    d = {"instant": 1, "music": [{"file": "a [ live ] { x }.mp3", "fade": [1, 2]}]}; project.save(d, tmp_path / "p.json"); assert project.load(tmp_path / "p.json") == d and '"fade": [1, 2]' in (tmp_path / "p.json").read_text()
