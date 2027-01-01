"""The stitch in our own process (chip.py): the same bytes as ffmpeg's way, and an end whatever happens"""
import hashlib, os, re, signal, subprocess, sys, threading, time
import numpy as np, pytest
from instant import adjust, blockdenoise, chip, defringe, enhance, export as exports, lampflicker, looks, project, render, view
from test_known_answer import made                             # noqa: F401, the fixture

SIZE = (1024, 512)

def one_chip():
    try: import pyopencl as cl; chip._device(cl); return True
    except Exception: return False
pytestmark = pytest.mark.skipif(not one_chip(), reason="needs a graphics chip with OpenCL")

@pytest.fixture
def ways(monkeypatch):
    """Which way each export went"""
    seen, run, popen = [], chip.Run.__init__, subprocess.Popen.__init__
    def note(self, *a, **k): run(self, *a, **k); seen.append("own")
    def started(self, a, *b, **k):
        if "opencl=ocl" in a: seen.append("ffmpeg")
        popen(self, a, *b, **k)
    monkeypatch.setattr(chip.Run, "__init__", note); monkeypatch.setattr(subprocess.Popen, "__init__", started); return seen

def export(made, out, monkeypatch, way="own", count=6, start=2, size=SIZE, **how):
    monkeypatch.setenv("INSTANT_STITCH", way); c = render.Clip.open(made["shaking"]); c.lateral = how.pop("lateral", None)
    render.video(c, size, out, start, count, ["-f", "rawvideo"], workers=2, sound="none", **how)
    return np.fromfile(out, np.uint8).reshape(-1, size[0] * size[1] * 3 // 2)

class Lamp:
    """Gains of our deflicker for the made clip, others in every frame"""
    def texture(self, n): return np.random.default_rng(n).uniform(.7, 1.3, (6 * 192, 48)).astype(np.float32)
    def steps(self): return lampflicker.steps(self.clip)
    def filters(self, folder): return lampflicker.filters(folder, self.clip)
    def correct(self, planes, n): return planes

HOW = {"flow": {}, "vivid": dict(stitch="template", passes=[*defringe.passes(50), *enhance.passes("vivid")]), "look": dict(stitch="template", passes=[*enhance.passes("natural", 60), *looks.passes("hdr")]),
       "flat look": dict(stitch="template", look=view.View(), passes=looks.passes("bw", 70, True)), "lamp": dict(lamp=Lamp()), "lamp and lens colour": dict(stitch="template", lamp=Lamp(), lateral=np.array([np.linspace(0, 1, 26)] * 4).reshape(2, 2, 26)),
       "still": dict(stabilise=False, stitch="template"), "template": dict(stitch="template"), "fusion": dict(fusion=True), "defringe": dict(passes=defringe.passes(50)),
       "lens colour": dict(stitch="template", lateral=np.array([np.linspace(0, 1, 26)] * 2 + [np.linspace(0, -1, 26)] * 2).reshape(2, 2, 26)),
       "view": dict(stitch="template", look=view.View()), "sliders": dict(stitch="template", passes=adjust.passes(dict(exposure=20, contrast=30, saturation=25, definition=40)))}

@pytest.mark.parametrize("how", HOW)
def test_same_as_ffmpeg(made, tmp_path, monkeypatch, ways, how):
    Lamp.clip = render.Clip.open(made["shaking"]); monkeypatch.setattr(enhance, "MEMORY", 4)          # fewer frames than there are
    a, b = (export(made, tmp_path / w, monkeypatch, w, **HOW[how]) for w in ("own", "ffmpeg"))
    assert ways == ["own", "ffmpeg"] and len(a) == 6 and (a != b).sum() == 0 and len({r.tobytes() for r in a}) == 6

@pytest.mark.parametrize("count", [1, 3, 12])
@pytest.mark.parametrize("iso", [100, 400, 1600])
def test_denoise_same_as_ffmpeg(made, tmp_path, monkeypatch, ways, count, iso):
    """Fewer frames than the filter looks at, too; at ISO 100 and 1600 X4 has three frames each way"""
    monkeypatch.setattr(blockdenoise, "lacks", lambda c: None); monkeypatch.setattr(blockdenoise, "table", lambda c: "x5_low")
    monkeypatch.setattr(blockdenoise, "isos", lambda c: (np.array([0., 1000]), np.array([iso, iso * 1.5])))
    a, b = (export(made, tmp_path / w, monkeypatch, w, count, denoise=True, passes=defringe.passes(50)) for w in ("own", "ffmpeg"))
    assert ways[0] == "own" and set(ways[1:]) == {"ffmpeg"} and len(a) == count and (a != b).sum() == 0

@pytest.mark.parametrize("how", [k for k in HOW if k != "lens colour"])
def test_pictures_same_as_ffmpeg(made, tmp_path, monkeypatch, ways, how):
    """instant frames: the same pixels, for a size that a video could not have, too"""
    import cv2; Lamp.clip = c = render.Clip.open(made["shaking"]); more = dict(HOW[how]); c.lateral = more.pop("lateral", None); size = (1024, 512) if how in ("defringe", "vivid", "sliders") else (1022, 511)
    for w in ("own", "ffmpeg"):
        monkeypatch.setenv("INSTANT_STITCH", w); (tmp_path / w).mkdir(); render.frames(c, size, tmp_path / w / "%d.png", 3, 3, ["-start_number", "3"], workers=2, **more)
    a, b = ([cv2.imread(str(tmp_path / w / f"{n}.png"), -1) for n in (3, 4, 5)] for w in ("own", "ffmpeg"))
    assert ways == ["own", "ffmpeg"] and all(p.shape == (*size[::-1], 4) and (p == q).all() for p, q in zip(a, b))

def test_films_same_as_ffmpeg(made, tmp_path, monkeypatch, ways):
    """Cuts, speeds and fades; stitched here or by ffmpeg, encoded here or by ffmpeg: the same film"""
    at = lambda n: round(n / 30, 4); out = []; clip = render.Clip.open(made["shaking"]); clip.frames
    shots = [{"name": "a", "start": at(1), "end": at(9), "cuts": [[at(3), at(5)]], "fade": [at(2), at(2)]}, {"name": "b", "start": at(2), "end": at(8), "view": "perspective", "keys": [{"time": at(2), "speed": 2}, {"time": at(5), "speed": .5}]}]
    for way, native in (("own", "yes"), ("own", "no"), ("ffmpeg", "yes"), ("ffmpeg", "no")):
        monkeypatch.setenv("INSTANT_STITCH", way); monkeypatch.setenv("INSTANT_NATIVE", native); exports.native.library.cache_clear()
        plan = project.check({"instant": 1, "clip": str(made["shaking"]), "size": "512x256", "options": {"stitch": "template", "enhance": "vivid"}, "shots": shots}); out.append(looked(project.render(plan, tmp_path, tmp_path / f"{way}{native}.mp4")[0]))
    exports.native.library.cache_clear(); assert len(set(out)) == 1 and out[0][1].count("\n") > 12 and ways[:3] == ["own"] * 3 and ways[-1] == "ffmpeg"

def test_film_ends_with_its_writer(made, tmp_path, monkeypatch):
    """The ffmpeg that writes the film is gone: an error, no rest of the film, and no waiting"""
    monkeypatch.setenv("INSTANT_STITCH", "own"); begin = exports.Direct.begin
    def broken(self, pipe): p = begin(self, pipe); p.kill(); return p
    monkeypatch.setattr(exports.Direct, "begin", broken); plan = project.check({"instant": 1, "clip": str(made["shaking"]), "size": "512x256", "options": {"plain": True}, "shots": [{}]})
    with pytest.raises(subprocess.CalledProcessError): project.render(plan, tmp_path, tmp_path / "a.mp4")
    assert not list(tmp_path.iterdir())

def test_goes_back_to_ffmpeg(made, tmp_path, monkeypatch, ways, capfd):
    """Where the chip cannot be used from here"""
    a = export(made, tmp_path / "a", monkeypatch, "auto", stitch="template"); monkeypatch.setattr(chip, "devices", lambda cl: (_ for _ in ()).throw(chip.Lacks("a reason")))
    b = export(made, tmp_path / "b", monkeypatch, "auto", stitch="template")
    assert ways == ["own", "ffmpeg"] and (a == b).all() and "a reason" in capfd.readouterr().err
    with pytest.raises(ValueError, match="a reason"): export(made, tmp_path / "c", monkeypatch, "own", stitch="template")
    with pytest.raises(ValueError, match="must be"): export(made, tmp_path / "c", monkeypatch, "both", stitch="template")

def test_hang_was_noticed(made, tmp_path, monkeypatch):
    """The kernel says that it had to stop our work: such a picture may be wrong"""
    n = iter([0, 0, 0]); monkeypatch.setattr(chip, "_resets", lambda: next(n, 1))
    with pytest.raises(RuntimeError, match="hung"): export(made, tmp_path / "a", monkeypatch, stitch="template")

STUCK = """import sys, pyopencl as cl
from instant import chip, render
chip.LIMIT = 1.5; run, n, never = cl.enqueue_nd_range_kernel, [0], []
def stuck(line, *a, **k):
    n[0] += 1
    if n[0] == 9: never.append(cl.UserEvent(line.context)); k["wait_for"] = never
    return run(line, *a, **k)
cl.enqueue_nd_range_kernel = stuck
render.video(render.Clip.open(sys.argv[1]), (1024, 512), sys.argv[2], 0, 12, ["-f", "rawvideo"], workers=2, stitch="template", sound="none")"""

def test_chip_that_never_ends(made, tmp_path):
    """A clear error, and the program ends"""
    t = time.time(); r = subprocess.run([sys.executable, "-c", STUCK, made["shaking"], tmp_path / "o"], capture_output=True, text=True, timeout=60, env={**os.environ, "INSTANT_STITCH": "own"})
    assert r.returncode == 1 and "has not finished a picture" in r.stderr.strip().split("\n")[-1], r.stderr

def children(pid): return subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()

def test_interrupted(made, tmp_path):
    p = subprocess.Popen([sys.executable, "-m", "instant", "video", made["shaking"], tmp_path / "o.mp4", "--plain", "--size", "5760x2880", "--progress"], stderr=subprocess.PIPE, text=True,
                         start_new_session=True, env={**os.environ, "INSTANT_STITCH": "own"})
    for line in p.stderr:
        if line.startswith("frame 1"): break                    # the clip is short
    group = os.getpgid(p.pid); os.killpg(group, signal.SIGINT); assert p.wait(20) != 0
    time.sleep(.5)
    with pytest.raises(ProcessLookupError): os.killpg(group, 0)

def test_encoder_fails(made, tmp_path, monkeypatch):
    with pytest.raises(subprocess.CalledProcessError): export(made, tmp_path / "nowhere/a", monkeypatch, stitch="template")

def test_decoder_fails(made, tmp_path, monkeypatch):
    monkeypatch.setattr(render, "_decoded", lambda *a: (_ for _ in ()).throw(OSError("no pictures")))
    for stitch in ("template", "optflow"):
        with pytest.raises(OSError, match="no pictures"): export(made, tmp_path / "a", monkeypatch, stitch=stitch)

def test_memory_comes_back(made, tmp_path, monkeypatch):
    """A longer export needs no more, and nothing is left of it"""
    import gc; made_, init = [], chip.Memory.__init__
    monkeypatch.setattr(chip.Memory, "__init__", lambda self, *a: init(self, *a) or made_.append(self))
    for n in (8, 20): export(made, tmp_path / "a", monkeypatch, count=n, start=0)
    size = SIZE[0] * SIZE[1] * 3 // 2 + 960 * 960 * 3
    assert made_[1].made < 14 * size and made_[1].made <= made_[0].made + 5 * size
    made_.clear(); gc.collect(); assert not [o for o in gc.get_objects() if isinstance(o, chip.Run)] and "zero" not in open("/proc/self/maps").read()

def test_fork_after_an_export(made, tmp_path):
    """The process that encodes a film's sound inherits what is left of the export before, and must not give it back to the driver"""
    text = """import gc, os, sys; from instant import chip, render
runs, init = [], chip.Run.__init__
chip.Run.__init__ = lambda self, *a, **k: (init(self, *a, **k), setattr(self, "loop", self))[0]            # rubbish that only the collector finds
gc.disable()
for _ in range(2): render.video(render.Clip.open(sys.argv[1]), (1024, 512), sys.argv[2], 0, 4, ["-f", "rawvideo"], workers=2, stitch="template", sound="none")
if not (child := os.fork()): gc.collect(); os._exit(0)
assert os.waitpid(child, 0)[1] == 0; gc.collect(); print("well")"""
    r = subprocess.run([sys.executable, "-c", text, made["shaking"], tmp_path / "o"], capture_output=True, text=True, timeout=60, env={**os.environ, "INSTANT_STITCH": "own"})
    assert r.returncode == 0 and "well" in r.stdout, r.stderr

def test_nothing_is_collected_during_a_fork():
    """Whenever the collector's turn comes: Python's own work after a fork can bring it on, before chip.py is asked"""
    text = """import gc, os; from instant import chip
class Left:
    def __del__(self): os.getpid() == here or os._exit(7)
here, ends, kept = os.getpid(), set(), []
for n in range(1940, 2000):
    gc.collect(); gc.disable(); gc.set_threshold(2000); a = Left(); a.a = a; del a
    while gc.get_count()[0] < n: kept.append([])
    gc.enable(); child = os.fork()
    if not child: os._exit(0 if gc.isenabled() else 8)
    ends.add(os.waitpid(child, 0)[1])
print(ends, gc.isenabled())"""
    r = subprocess.run([sys.executable, "-c", text], capture_output=True, text=True, timeout=60); assert r.stdout == "{0} True\n", r.stdout + r.stderr

def looked(file):
    """The whole file without what it says about its greatest bitrate, and its decoded pictures"""
    b = re.sub(rb"(btrt.{4}).{4}", rb"\1", open(file, "rb").read(), flags=re.S)
    return b, subprocess.run(["ffmpeg", "-v", "error", "-i", file, "-map", "0:v", "-f", "framemd5", "-"], capture_output=True, text=True, check=True).stdout

@pytest.mark.parametrize("options", [[], ["--codec", "libx265", "--bitrate", "5M"], ["--crf", "30"], ["--count", "1"], ["--sound", "copy"], ["--sound", "none"]], ids=" ".join)
def test_c_changes_nothing(made, tmp_path, options):
    """Decoder, searches and encoder in C against the ways without them: the same file, but for a hint or two in it"""
    for n in ("yes", "no"):
        subprocess.run([sys.executable, "-m", "instant", "video", made["shaking"], tmp_path / f"{n}.mp4", "--size", "1024x512", *(options if "--count" in options else ["--count", "7", *options])], check=True, env={**os.environ, "INSTANT_NATIVE": n, "INSTANT_STITCH": "own"})
    (a, p), (b, q) = (looked(tmp_path / f"{n}.mp4") for n in ("yes", "no"))
    assert p == q and p.count("\n") > 6
    if "libx265" not in options: assert a == b

@pytest.mark.parametrize("settings", [["-c:v", "libx264", "-preset", "nonsense"], ["-c:v", "libx264", "-profile:v", "main", "-level", "1000"]])
def test_encoder_in_our_process_fails(made, tmp_path, monkeypatch, settings):
    """With a reason, and it ends"""
    monkeypatch.setenv("INSTANT_STITCH", "own")
    with pytest.raises((ValueError, subprocess.CalledProcessError)): render.video(render.Clip.open(made["shaking"]), SIZE, tmp_path / "a.mp4", 0, 5, settings, workers=2, stitch="template")
