"""What was made for Windows, as far as it can be tried here: threads in place of forked workers, PyAV in place of ffprobe, one of several graphics chips, names that OpenCV does not know"""
import json, re, subprocess
from pathlib import Path
from types import SimpleNamespace as Some
import numpy as np, pytest
from instant import chip, picture, probe, render, system
from test_chip import HOW, export, one_chip
from test_known_answer import made                             # noqa: F401, the fixture
from conftest import ORACLE

@pytest.mark.skipif(not one_chip(), reason="needs a graphics chip with OpenCL")
@pytest.mark.parametrize("how", ["flow", "fusion", "view"])
def test_threads_same_as_processes(made, tmp_path, monkeypatch, how):
    a = export(made, tmp_path / "a", monkeypatch, **HOW[how]); monkeypatch.setenv("INSTANT_WORKERS", "threads"); b = export(made, tmp_path / "b", monkeypatch, **HOW[how]); assert len(a) == 6 and (a == b).all()

NAMES = "codec_name width height pix_fmt r_frame_rate color_range color_space color_primaries color_transfer duration_ts time_base nb_frames bit_rate channels".split()

def test_streams_as_ffprobe_has_them(made):
    kept = ORACLE / "clips.txt"; files = [made["shaking"], *(l.split("\t")[1] for l in (kept.read_text().splitlines() if kept.exists() else []))]
    for f in files:
        said = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", f], capture_output=True, text=True, check=True).stdout)["streams"]; ours = probe.streams(f); assert len(said) == len(ours)
        for a, b in zip(said, ours):
            names = NAMES if a["codec_type"] == "video" else ["codec_name", "channels"]
            if a["codec_type"] in ("video", "audio"): assert {k: str(a[k]) for k in names if k in a} == {k: str(b[k]) for k in names if k in b}, f
        t = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", "0.5%+#1", "-show_entries", "packet=pts_time", "-of", "csv=p=0", f], capture_output=True, text=True).stdout
        assert probe.key_before(f, .5) == pytest.approx(float(t.split()[0].strip(",")), abs=1e-5)

def test_not_a_video(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"no"); assert probe.video(tmp_path / "a.mp4") == {} and probe.key_before(tmp_path / "a.mp4", 1) is None
    with pytest.raises(subprocess.CalledProcessError): probe.streams(tmp_path / "a.mp4")

@pytest.mark.parametrize("ending", [".png", ".jpg", ".bmp"])
def test_pictures_as_opencv_writes_them(tmp_path, ending):
    import cv2; a = np.random.default_rng(0).integers(0, 255, (40, 60, 3)).astype(np.uint8); how = [cv2.IMWRITE_JPEG_QUALITY, 82] if ending == ".jpg" else []
    ours = tmp_path / f"é ש{ending}"; picture.write(ours, a, how); cv2.imwrite(str(tmp_path / f"a{ending}"), a, how); assert ours.read_bytes() == (tmp_path / f"a{ending}").read_bytes() and (picture.read(ours) == cv2.imread(str(ours))).all()
    with pytest.raises(ValueError): picture.write(tmp_path / "a.nothing", a)

class Platforms:
    """As pyopencl"""
    class Error(Exception): pass
    device_type = Some(GPU=4)
    def __init__(self, *devices): self.all = devices
    def get_platforms(self): return [Some(get_devices=lambda: list(self.all))]

def device(name, kind=4, shared=False, memory=8, platform="NVIDIA CUDA", images=True): return Some(name=name, type=kind, host_unified_memory=shared, global_mem_size=memory, available=True, image_support=images, platform=Some(name=platform))

def test_the_best_device_first(monkeypatch):
    monkeypatch.delenv("INSTANT_DEVICE", raising=False)
    cl = Platforms(device("On D3D12", platform="OpenCLOn12"), device("Some CPU", 2, True, 32), device("Iris", shared=True, memory=12), device("GeForce"), device("Big GeForce", memory=16), device("Old", images=False))
    assert [d.name for d in chip.devices(cl)] == ["Big GeForce", "GeForce", "Iris", "Some CPU", "On D3D12"]
    monkeypatch.setenv("INSTANT_DEVICE", "iris"); assert [d.name for d in chip.devices(cl)] == ["Iris"]
    monkeypatch.setenv("INSTANT_DEVICE", "arc")
    with pytest.raises(chip.Lacks, match="arc"): chip.devices(cl)

@pytest.mark.skipif(not one_chip(), reason="needs a graphics chip with OpenCL")
def test_a_chip_that_fails_is_left(made, tmp_path, monkeypatch, capfd):
    """The next one draws; where there is none and ffmpeg cannot help, one clear line"""
    import pyopencl as cl; good = chip.devices(cl)[0]; bad = Some(name="Broken"); run = chip.Run.__init__
    def begin(self, *a, device=None, **k):
        if device is bad: raise chip.Lacks("its driver is broken")
        run(self, *a, device=device, **k)
    monkeypatch.setattr(chip.Run, "__init__", begin); monkeypatch.setattr(chip, "devices", lambda cl: [bad, good]); a = export(made, tmp_path / "a", monkeypatch, "auto", stitch="template")
    assert len(a) == 6 and "Broken: its driver is broken" in capfd.readouterr().err
    monkeypatch.setattr(chip, "devices", lambda cl: [bad]); monkeypatch.setattr(system, "FIFOS", False)
    with pytest.raises(ValueError, match="its driver is broken.*instant doctor"): export(made, tmp_path / "b", monkeypatch, "auto", stitch="template")

@pytest.mark.skipif(not one_chip(), reason="needs a graphics chip with OpenCL")
def test_without_named_pipes(made, tmp_path, monkeypatch):
    a = export(made, tmp_path / "a", monkeypatch, fusion=True); monkeypatch.setattr(system, "FIFOS", False); monkeypatch.setenv("INSTANT_WORKERS", "threads"); b = export(made, tmp_path / "b", monkeypatch, fusion=True); assert (a == b).all()


def test_rough_functions_only_where_they_are_the_sdks():
    """Another driver's native_recip moved pixels: exact ones there, and not a letter more on Intel's graphics chips"""
    cl = type("cl", (), {"device_type": type("t", (), {"GPU": 4, "CPU": 2})}); device = lambda kind, maker: type("D", (), {"type": kind, "vendor_id": maker})
    assert chip.exact(cl, device(4, 0x8086)) == ""
    text = "".join(f.read_text() for f in sorted((Path(chip.__file__).parent / "kernels").glob("*.cl")))
    for d in (device(2, 0x8086), device(4, 0x10de), device(4, 0x1002)): assert all(f"#define {n}" in chip.exact(cl, d) for n in {*re.findall(r"native_[a-z0-9]+", text)})


def test_the_zip_for_others_has_no_pictures_and_notes(monkeypatch):
    """docs/media, docs/own and docs/sdk hold pictures and numbers of the clips of whoever packs it"""
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent; monkeypatch.syspath_prepend(str(root / "tools/windows")); import package
    has = package.wanted(subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout.splitlines())
    assert {"docs/install.md", "docs/using.md", "src/instant/chip.py", "tools/windows/prepare.cmd", "uv.lock"} <= set(has)
    assert {Path(f).suffix for f in has} <= {".py", ".c", ".h", ".cl", ".md", ".cmd", ".toml", ".lock", ".js", ".css", ".html", ".json", ".svg"}, sorted({Path(f).suffix for f in has})
    assert not [f for f in has if f.startswith(("docs/own/", "docs/sdk/", "docs/media/", "tests/"))]
