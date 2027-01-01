"""instant doctor: says what is wrong in words, never works on when a picture is wrong, and never fails itself"""
import numpy as np, pytest
from instant import doctor, picture, probe, system


def test_without_a_device(monkeypatch, capsys):
    monkeypatch.setattr(doctor.chip, "devices", lambda cl: [])
    assert doctor.doctor() == (3 if system.WINDOWS else 1)
    said = " ".join(capsys.readouterr().out.split())                          # it breaks its lines
    assert "no OpenCL driver was found" in said and "does not work here yet" in said and "test stitch" not in said


def test_a_part_that_fails_does_not_hide_the_others(monkeypatch, capsys, tmp_path):
    def films(): raise RuntimeError("a surprise")
    monkeypatch.setattr(doctor, "films", films); doctor.doctor(True, tmp_path / "said.txt")
    said = capsys.readouterr().out
    assert "a surprise" in said and "free disk" in said and (tmp_path / "said.txt").read_text(encoding="utf-8").strip() in said


@pytest.mark.parametrize("wrong", ("black", "turned"))
def test_a_wrong_picture_is_not_right(monkeypatch, tmp_path, wrong):
    """What a driver with a fault may give without a word"""
    a = np.zeros((960, 1920, 3), np.uint8)
    if wrong == "turned":
        a[:] = 128; a[480 - 20:480 + 20, 960 - 20 + 15:960 + 20 + 15] = (40, 40, 220)              # the red mark, 2.8 degrees off
    def made(folder, *words, **k): (folder / "one").mkdir(); picture.write(folder / "one/7.png", a); return 1., None
    monkeypatch.setattr(doctor, "_instant", made); seconds, why = doctor.trial(tmp_path, tmp_path / "a.insv", None)
    assert seconds is None and "the red mark" in why and ("not there" if wrong == "black" else "degrees off") in why


@pytest.mark.parametrize("took, wanted", (((9, 3, 9), .5), ((9, 3, 3.1), 3.1 / 14), ((9, 3, 2), 2 / 14)))
def test_no_speed_that_cannot_be(monkeypatch, tmp_path, took, wanted):
    """The first start compiles, and a busy computer may take longer for 2 frames than for 14"""
    left = iter((1, *took))
    monkeypatch.setattr(doctor, "_instant", lambda *a, **k: (next(left), None)); monkeypatch.setattr(picture, "read", lambda f: np.zeros((2, 2, 3)))
    monkeypatch.setattr(doctor.synthetic, "find", lambda *a: (0, 0)); monkeypatch.setattr(probe, "video", lambda f: {"width": 5760})
    assert doctor.trial(tmp_path, tmp_path, None) == (pytest.approx(wanted), None)


@pytest.mark.parametrize("speeds, kept", (((.2, .19), None), ((.2, .1), "two"), ((None, .1), "two")))
def test_another_chip_only_if_it_is_clearly_better(monkeypatch, speeds, kept):
    from types import SimpleNamespace as N
    import pyopencl as cl
    two = [N(name=n, type=cl.device_type.GPU) for n in ("one", "two")]; seen = []; speed = dict(zip(("one", "two"), speeds))
    monkeypatch.delenv("INSTANT_DEVICE", raising=False); monkeypatch.setattr(doctor.chip, "devices", lambda cl: two); monkeypatch.setattr(doctor.chip, "keep", seen.append)
    monkeypatch.setattr(doctor.synthetic, "make", lambda f: f); monkeypatch.setattr(doctor, "trial", lambda d, c, name, n: (speed[name], None if speed[name] else "black"))
    list(doctor.proof()); assert seen == ([kept] if kept else [])


def test_administrators_learn_why_the_driver_is_not_seen(monkeypatch):
    """OpenCL on Windows does not listen to OCL_ICD_FILENAMES then"""
    monkeypatch.setattr(doctor.chip, "devices", lambda cl: []); monkeypatch.setattr(system, "WINDOWS", True); monkeypatch.setattr(doctor, "makers", lambda: {})
    monkeypatch.setenv("OCL_ICD_FILENAMES", "x.dll")
    for rights in (True, False):
        monkeypatch.setattr(system, "administrator", lambda: rights)
        said = " ".join(str(w) for line in doctor.graphics() for w in line); assert ("as administrator" in said) == rights
