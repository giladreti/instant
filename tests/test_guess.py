"""What was in front of the lenses, found as the SDK does: every step and the choice itself against the running SDK.
Captures: .oracle/accauto_NAME (tools/sdk/accessory/accauto.gdb with -camera_accessory_type -1). NAME is a clip; _sN: a copy with N as its offset_state
(tools/sdk/accessory/renote.py), _s: without one, _hN: with N as the sensor's value, _bareN: without the camera's pictures; _yes and _water: the SDK's checks made to
say yes, to get at what follows them, _torch: the SDK told that the lamp was on"""
import hashlib
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from instant import accessory, coolingshell, guess, lens, meta, render

O = Path(__file__).parent.parent / ".oracle"
sys.path.insert(0, str(O.parent / "tools/sdk/accessory"))
import accframes
CLIPS = dict(l.split("\t") for l in (O / "clips.txt").read_text().splitlines()) if (O / "clips.txt").exists() else {}
CAPTURES = {p.parent.name[8:]: p.parent for p in sorted(O.glob("accauto_*/steps.json"))}
PHOTOS = sorted(Path(CLIPS["x4"]).parent.glob("*.insp")) if "x4" in CLIPS else []
F = np.float32
some = lambda *names: [pytest.param(n, marks=pytest.mark.skipif(n not in CAPTURES, reason="no SDK capture")) for n in names]
FORCED = "x5_water", "x5b_yes", "air_water", "photo_6yes", "x4_6yes"


@pytest.fixture(autouse=True)
def sdk(monkeypatch):
    monkeypatch.setenv("INSTANT_SDK", str(O.parent / ".sdk/sdk"))


@pytest.fixture(autouse=True)
def bare(monkeypatch, request):
    if "bare" in str(request.node.callspec.params.get("k") if hasattr(request.node, "callspec") else ""):
        monkeypatch.setattr(coolingshell, "pictures", lambda c: [])


def clip(name):
    """The clip of a capture, with the notes its copy had"""
    key, _, more = name.partition("_")
    c = render.Clip.open(PHOTOS[0] if key == "photo" else CLIPS[key])
    n = re.fullmatch(r"(?:h(\d+))?(?:s(\d*))?(?:bare)?([06])?(torch)?(?:yes|water)?", more)
    if n[1] or n[4]:
        c.meta["offset_state"] = 0
    if n[1]:
        c.meta["guard_detected_type"] = int(n[1])
    if n[4]:
        c.meta["torch_mode"] = 1
    if n[2] == "":
        c.meta.pop("offset_state", None)
    elif n[2] or n[3]:
        c.meta["offset_state"] = int(n[2] or n[3])
    return c


class Steps:
    def __init__(self, name):
        self.dir = CAPTURES[name]
        self.mats, self.log = json.loads((self.dir / "steps.json").read_text())

    def mat(self, tag, kind="u1"):
        return np.fromfile(self.dir / f"{tag}.bin", kind).reshape(self.mats[tag][1:3] + [-1] * (self.mats[tag][0] >> 3 > 0))

    def belts(self, tag, i):
        return self.mat(f"{tag}_left{i}"), self.mat(f"{tag}_right{i}")

    def of(self, what):
        return [x for x in self.log if x[0].rstrip("0123456789") == what]


@pytest.mark.parametrize("k", some(*(n for n in CAPTURES if not re.search("yes|water", n))))
def test_choice(k):
    """Every note and sensor value, on copies of our clips"""
    f, chosen = guess.found(clip(k)), Steps(k).of("chosen")[0][1]
    assert f.kind == chosen
    if scores := [x[1] for x in Steps(k).of("score")]:
        assert not f.scores or np.allclose(f.scores, scores[:len(f.scores)], atol=1e-6, rtol=0)


@pytest.mark.parametrize("k", some("x5", "x5b", "air", "air2", "photo_6", "x4_6", "x4_bare6", "x5_bare0", "air_bare0"))
def test_pictures(k):
    """The camera's, a photo, and frames where the camera stored none"""
    s, pics = Steps(k), guess.pictures(clip(k)); assert len(pics) == (1 if "photo" in k else 3)
    for i, p in enumerate(pics):
        assert hashlib.md5(p.tobytes()).hexdigest() == s.mats[f"run0_pic{i}"][3]


def test_frames_of_ten_bits():
    if "x6" not in CAPTURES: pytest.skip("no SDK capture")
    for i, p in enumerate(guess.samples(clip("x6"))): assert hashlib.md5(p.tobytes()).hexdigest() == Steps("x6").mats[f"run0_pic{i}"][3]


@pytest.mark.parametrize("k", some("x5b", "air", "air2", *FORCED))
def test_belts(k):
    s, pics = Steps(k), guess.pictures(clip(k))
    rounds = s.of("belt"); assert rounds
    for tag, offsets, _ in rounds[:4]:
        for i, o in enumerate(offsets):
            if o:
                assert any(all(map(np.array_equal, guess.belts(p, o), s.belts(tag, i))) for p in pics), (tag, i)


@pytest.mark.parametrize("k", some("x5b", "air2", "photo_6", "x4_6"))
def test_classifier(k):
    s, c = Steps(k), clip(k)
    o = accessory.convert(meta.offset(c.meta), c.camera, 12)
    for i, p in enumerate(guess.pictures(c)):
        want, grey = np.fromfile(s.dir / f"hog{i}.bin", F), s.mat(f"hog{i}_pic")
        if c.camera == "X4":
            two = lens.parse(o)
            ours = np.vstack([coolingshell.band(p, coolingshell.face(two[j], 190, 100, j == 0, 0.)[y:y + 16]) for j, y in ((1, 36), (0, 48))])
            hog, at = guess.FACE_HOG, (2, 0)
        else:
            ours, hog, at = cv2.resize(guess.belts(p, o)[1], (400, 36), interpolation=cv2.INTER_LINEAR), guess.HOG, (0, 2)
        assert np.array_equal(ours, grey)
        assert np.abs(hog.compute(grey, winStride=(8, 8), locations=(at,)).ravel() - want).max() < 1e-6          # the SDK's own runs differ by 6e-8


@pytest.mark.parametrize("k", some(*FORCED))
def test_likeness(k):
    s = Steps(k)
    for tag, offsets, best, _ in s.of("ssim"):
        want = np.fromfile(s.dir / f"{tag}_score.bin", F)
        ours = [guess.alike(*s.belts(tag, i), lens.parse(o)[0].type) if o else 0 for i, o in enumerate(offsets)]
        assert np.abs(want - ours).max() < 1e-7 and np.argmax(ours) == best


@pytest.mark.parametrize("k", some(*FORCED))
def test_moves(k):
    s = Steps(k); pairs, disps, at = s.of("pair"), s.of("disp"), None
    assert len(disps) == 2 * len(pairs)
    tag = None
    n = 0
    for x in s.log:
        if x[0].startswith("ssim"):
            tag = x[0]
        elif x[0].startswith("pair"):
            _, (i, j), far, flags, answer, sure = x
            for side in (i, j):
                move, rich = guess.moves(*s.belts(tag, side), far)
                assert np.array_equal(move, np.fromfile(s.dir / f"disp{n}_move.bin", F).reshape(-1, 2)) and np.array_equal(rich, np.fromfile(s.dir / f"disp{n}_rich.bin", F))
                n += 1
            which, ok = guess.nearer(s.belts(tag, i), s.belts(tag, j), far, bool(flags[1]), bool(flags[3]))
            assert ((i, j, None)[which], ok) == (answer if answer in (i, j) else None, bool(sure))


@pytest.mark.parametrize("k", some("x5", "x4_6", "photo_6", *FORCED))
def test_colour(k):
    s, c = Steps(k), clip(k)
    pics, o = guess.pictures(c), accessory.convert(meta.offset(c.meta), c.camera, 12)
    want = [x[1] for x in s.of("color")]; assert want
    for i, v in enumerate(want[:len(pics)]):
        assert guess.blueness(pics[0 if c.camera == "X5" and c.meta["offset_state"] == 10 else i], o) == F(v)


@pytest.mark.parametrize("k,forced", [pytest.param(k, f, marks=some(k)[0].marks) for k, f in (("x5b_yes", "cased"), ("air_water", "cased"), ("x4_6yes", "cased_x4"), ("photo_6yes", "cased_x4"))])
def test_choice_when_the_classifier_says_yes(k, forced, monkeypatch):
    monkeypatch.setattr(guess, forced, lambda *a: 1.)
    assert guess.found(clip(k)).kind == Steps(k).of("chosen")[0][1]


@pytest.mark.parametrize("k", some("x5_water", "x5b_water", "x4_6water"))
def test_choice_in_water(k, monkeypatch):
    if k == "x5b_water": monkeypatch.setattr(guess, "cased", lambda *a: 1.)
    monkeypatch.setattr(guess, "blueness", lambda *a: F(0))
    assert guess.found(clip(k)).kind == Steps(k).of("chosen")[0][1]


@pytest.mark.parametrize("d", sorted(p.name for p in O.glob("accend_*") if list(p.glob("[0-9]*.png"))))
def test_whole(d, tmp_path):
    """The SDK's own pictures with -camera_accessory_type -1, frames in a row"""
    c = clip(d[7:]); c.accessory = guess.front(c, "auto"); f = sorted((O / d).glob("[0-9]*.png"), key=lambda p: int(p.stem)); assert len(f) == 6
    render.frames(c, (1024, 512), tmp_path / "%d.png", 0, 6, ["-start_number", "0"], True, 2, "optflow")
    for p in f: assert (cv2.imread(str(p)) != cv2.imread(str(tmp_path / p.name))).any(-1).sum() == 0, p


CHOICES = O.parent / "tools/sdk/accessory/accchoices.txt"           # clip | notes | pictures | the SDK's choice, for copies made with accmeta.py and accframes.py
OLD = "lens=1041", "lens=1048", "lens=1051", "lens=1053"       # lens types of older cameras, which ours leaves out


@pytest.fixture(scope="module")
def decoded():
    """Frames of a clip, decoded once for all its copies"""
    return {}


@pytest.mark.parametrize("row", [l for l in CHOICES.read_text().splitlines() if l[0] != "#" and not any(k in l for k in OLD)])
def test_copies(row, decoded, monkeypatch):
    """The SDK's choice on changed copies, here with the change made in memory"""
    name, notes, pictures, wanted = (s.strip() for s in row.split("|"))
    if name not in CLIPS or not Path(CLIPS[name]).exists(): pytest.skip("no such clip here")
    c, record, samples = render.Clip.open(CLIPS[name]), meta.record, guess.samples
    for k, v in (n.split("=") for n in notes.split()):
        if k == "camera":
            c.camera = v
        elif k in (names := {"state": "offset_state", "hall": "guard_detected_type", "torch": "torch_mode"}):
            c.meta.pop(names[k], None)
            if v != "none": c.meta[names[k]] = int(v)
    if pictures:
        other = accframes.exchange(record(c.path, 22), pictures.split(), lambda k: record(CLIPS[k], 22))
        monkeypatch.setattr(meta, "record", lambda p, k: other if k == 22 else record(p, k))
    monkeypatch.setattr(guess, "samples", lambda c: decoded[name] if name in decoded else decoded.setdefault(name, samples(c)))
    assert guess.found(c).kind == int(wanted)


# without the SDK

BARE = "2_1_1_1_1_1_0_0_0_0_0_0_0_0_0_0_0_0_2_1_71"
def made(camera, state=0, **more): return type("C", (), {"camera": camera, "photo": False, "meta": {"offset_state": state, "offset_v6": BARE, **more}})()


def test_sensor_and_note_need_no_pictures(monkeypatch):
    monkeypatch.setattr(guess, "pictures", lambda c: 1 / 0)
    f = lambda *a, **k: (guess.found(made(*a, **k)).kind, guess.found(made(*a, **k)).by)
    assert f("X5", 10, guard_detected_type=1) == f("X6", guard_detected_type=1) == (11, "sensor") and f("X4 Air", guard_detected_type=2) == (12, "sensor")
    assert f("X5", 7, guard_detected_type=5) == (14, "note") and f("X4 Air", 7, guard_detected_type=5) == (21, "note") and f("X5", 6, guard_detected_type=5) == (0, None)
    assert f("X4", 4, guard_detected_type=2) == (11, "note") and f("X4", 7) == f("X4", 2) == (0, None) and f("X3", 4) == (0, None)
    assert f("X6", 4, guard_detected_type=5) == (11, "note")


def test_without_the_sdk(monkeypatch):
    monkeypatch.setenv("INSTANT_SDK", "/nowhere"); monkeypatch.setattr(guess, "pictures", lambda c: [None])
    for c in (made("X5"), made("X4 Air", 4)):
        f = guess.found(c); assert (f.kind, f.name) == (0, None) and "INSTANT_SDK" in f.lacks and "\n" not in f.lacks
    assert not guess.found(made("X6")).lacks


BAD = {"missing": None, "damaged": "<opencv_storage><opencv_ml_svm>", "empty": "", "other": "<opencv_storage></opencv_storage>",
       "short": "<a><opencv_ml_svm><support_vectors><_>1 2</_></support_vectors><decision_functions><_><rho>1</rho></_></decision_functions></opencv_ml_svm></a>"}


@pytest.mark.parametrize("bad", [*BAD, "unreadable"])
def test_without_the_classifier(bad, monkeypatch, tmp_path):
    """The folder is there, its file is missing, damaged or not to be read: nothing stops, no dive case, and X4's guard is still found"""
    folder = tmp_path / "bin/models/cameraaccessory"; folder.mkdir(parents=True); monkeypatch.setenv("INSTANT_SDK", str(tmp_path))
    for name in ("2780de8f.xml", "761dd84e.xml", "79e7d25b.xml"):
        if bad == "unreadable": (folder / name).mkdir()
        elif BAD[bad] is not None: (folder / name).write_text(BAD[bad])
    monkeypatch.setattr(guess, "pictures", lambda c: [None]); monkeypatch.setattr(accessory, "convert", lambda *a: ""); monkeypatch.setattr(guess, "belts", lambda p, o: (0, 0, 0)); monkeypatch.setattr(guess, "blueness", lambda p, o: F(1)); monkeypatch.setattr(guess, "_guard_x4", lambda b: (3, 1.))
    for c, kind in ((made("X5"), 0), (made("X4 Air", 4), 0), (made("X5", torch_mode=1), 0), (made("X4", 6), 13)):
        f = guess.found(c); assert f.kind == kind and "missing or damaged" in f.lacks and str(folder) in f.lacks and "\n" not in f.lacks and not f.scores
    assert not guess.found(made("X4", 4)).lacks


def test_guard_without_the_sdk(monkeypatch):
    """The same answer on a real clip as the SDK gives without its file"""
    if "x4_6" not in CAPTURES: pytest.skip("no SDK capture")
    monkeypatch.setenv("INSTANT_SDK", "/nowhere"); f = guess.found(clip("x4_6")); assert f.kind == 13 and "INSTANT_SDK" in f.lacks


def test_votes(monkeypatch):
    """Dive case: most of the pictures. In water: any of them"""
    said = {}
    monkeypatch.setattr(guess, "cased", lambda p, *a: p[0]); monkeypatch.setattr(guess, "blueness", lambda p, o: F(p[1])); monkeypatch.setattr(guess, "belts", lambda p, o: p)
    monkeypatch.setattr(guess, "nearer", lambda *a, **k: (0, True))
    vote = lambda *pics: guess._vote(pics, lambda *a: None, None)[0]
    assert vote((1, 1), (1, 1), (-1, 0)) == 9 and vote((1, 1), (1, .5), (-1, 1)) == 10 and vote((1, 1), (-1, .5), (-1, .5)) == 0 and vote((1, 1), (-1, 1)) == 0
    monkeypatch.setattr(guess, "nearer", lambda *a, **k: (1, True)); assert vote((1, .5),) == 9


def test_a_case_that_the_classifier_is_unsure_of(monkeypatch):
    """Anything above 0 is a case, also when it comes to water"""
    monkeypatch.setattr(guess, "cased", lambda p, *a: p); monkeypatch.setattr(guess, "blueness", lambda p, o: F(.5))
    monkeypatch.setattr(guess, "nearer", lambda *a, **k: (0, True)); monkeypatch.setattr(guess, "belts", lambda p, o: (0, 0, 0))
    assert guess._vote((.01,), lambda *a: None, None)[0] == 10


def test_cases_of_the_x4_air(monkeypatch):
    """A noted case (state 3) is looked for, 10 and 11 say nothing; the numbers are its own"""
    monkeypatch.setattr(guess, "pictures", lambda c: [None]); monkeypatch.setattr(guess, "_classifier", lambda c: (1, None)); monkeypatch.setattr(guess, "_vote", lambda *a: (9, (1.,)))
    kind = lambda state, **k: guess.found(made("X4 Air", state, **k)).kind
    assert kind(3, guard_detected_type=5) == kind(0) == 19 and kind(10) == kind(11) == kind(10, guard_detected_type=5) == 0


def votes_x4(monkeypatch, dives, guards, blue=1.):
    """_vote_x4 with these answers for the pictures: (case, likeness, in water, sure) or None for no case, and (guard, likeness)"""
    d, g = iter([x for x in dives if x]), iter(guards)
    monkeypatch.setattr(guess, "cased_x4", lambda p, *a: 1. if dives[p] else -1.); monkeypatch.setattr(guess, "belts", lambda *a: 0); monkeypatch.setattr(guess, "blueness", lambda *a: F(blue))
    monkeypatch.setattr(guess, "_dive_x4", lambda b: (lambda v: (v[:2], *v[2:]))(next(d))); monkeypatch.setattr(guess, "_guard_x4", lambda b: next(g))
    return guess._vote_x4(range(len(dives)), lambda *a: None, 1)[0]


def test_votes_x4(monkeypatch):
    """Most pictures win; of as many the higher mean likeness"""
    f = lambda *a, **k: votes_x4(monkeypatch, *a, **k)
    yes, bare, guard = (2, .5, False, False), (0, .5), (3, .5)
    assert f([yes, yes, None], [bare] * 3) == 9 and f([yes, None, None], [guard] * 3) == 13 and f([None] * 3, [guard, guard, bare]) == 13 and f([None] * 3, [guard, bare, bare]) == 0
    assert f([None] * 2, [bare, (3, .6)]) == 13 and f([None] * 2, [(0, .6), guard]) == 0
    assert f([yes, yes], [bare] * 2, blue=.5) == 10 and f([(2, .5, True, True)] * 2, [bare] * 2) == 10 and f([(2, .5, False, True)] * 2, [bare] * 2, blue=.5) == 9


def liked(monkeypatch, *values, moves=(-1, False)):
    """Belts that agree this well, with one answer for every comparison of the moves; returns the pairs that were compared"""
    asked = []; v = iter(values); monkeypatch.setattr(guess, "alike", lambda *a: F(next(v))); monkeypatch.setattr(guess, "nearer", lambda a, b, *x, **k: asked.append((a[0][0], b[0][0])) or moves)
    return asked


def belted(n): return [([i], [i], 0) for i in range(n)]


def test_case_by_likeness(monkeypatch):
    """The case decides alone when it agrees better by more than .1 than bare and guard; else the moves do"""
    for at, water in ((2, True), (3, False)):
        s = [.5, .5, .1, .1]; s[at] = .61; asked = liked(monkeypatch, *s); assert guess._dive_x4(belted(4))[0][0] == 2 and not asked
        s = [.5, .5, .1, .1]; s[at] = .61; liked(monkeypatch, *s); assert guess._dive_x4(belted(4))[1] == water
        for near in (0, 1): s = [.4, .4, .1, .1]; s[at], s[near] = .59, .5; asked = liked(monkeypatch, *s); guess._dive_x4(belted(4)); assert asked


def test_guard_by_likeness(monkeypatch):
    """Two that are less than .1 apart are told apart by the moves; bare as the best needs none"""
    asked = liked(monkeypatch, .7, .65, .65); assert guess._guard_x4(belted(3))[0] == 0 and not asked
    asked = liked(monkeypatch, .3, .5, .61); assert guess._guard_x4(belted(3))[0] == 3 and not asked
    asked = liked(monkeypatch, .3, .5, .59, moves=(0, True)); assert guess._guard_x4(belted(3))[0] == 3 and asked == [(2, 1)]
    asked = liked(monkeypatch, .55, .3, .59, moves=(0, True)); assert guess._guard_x4(belted(3))[0] == 0 and asked == [(0, 2)]
    asked = liked(monkeypatch, .55, .58, .6, moves=(0, True)); assert guess._guard_x4(belted(3))[0] == 0 and asked == [(2, 1), (0, 2)]
