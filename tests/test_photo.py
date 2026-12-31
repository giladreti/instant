"""Photos against dumps from the running SDK and its pictures (.oracle/geometry_photo)."""
import json, re
from pathlib import Path
import cv2, numpy as np, pytest
from instant import adjust, colorplus, flowstate, jpeg, meta, photodenoise, render, sdknet, view
from instant.refine import refine
from clstep import Cap
O = Path(__file__).resolve().parent.parent / ".oracle/geometry_photo"
C = Path.home() / "Pictures/Insta360/Madeira"
photo = lambda n: next((C / "DCIM/Camera01").glob(f"*_{n[:3]}.insp"))
SDK = Path(__file__).resolve().parent.parent / ".sdk/sdk"
SLIDERS = {"012_opt_cp_adj": {"exposure": 30, "definition": 40}, "012_opt_den_cp_adj": {"exposure": 30, "definition": 40}, "050_opt_den_adj": {"shadows": 60, "saturation": -40, "tint": 25}, "005_opt_adj": {"contrast": 40, "definition": 30, "exposure": 20, "warmth": -30}, "050_tmpl_adj": {"shadows": 60, "saturation": -40, "tint": 25}}
pytestmark = pytest.mark.skipif(not O.exists() or not C.exists(), reason="no photo captures")

def test_steps():
    """What the SDK gave to its draw call: the decoded picture, the lens maps, the seam weights and the view"""
    g = Cap(O / "p003_cap/gl"); p = render.Clip.open(photo("003")); t = render.Template(p, (1024, 512))
    assert np.array_equal(jpeg.decode(p.path.read_bytes()), g.tex(0, "samplerImage")[..., :3])
    uv, rotation = t.geometry(0); par, maps = t.tables(uv, rotation)
    assert np.array_equal(flowstate.merge(*uv), g.tex(0, "leftUVLookupMap")) and np.array_equal(np.ravel(rotation).astype("f4"), g.uni(0, "FSParam")[:16])

def test_refinement():
    man = json.loads((O / "var/man.json").read_text()); n = 0
    get = lambda k: np.fromfile(O / f"var/{k}.bin", np.uint8 if man[k][0] == 0 else np.float32).reshape(man[k][1:])
    while f"v{n}_Uo" in man:
        u, v = refine(*(get(f"v{n}_{k}") for k in ("I0", "I1", "U", "V"))); assert np.array_equal(u, get(f"v{n}_Uo")) and np.array_equal(v, get(f"v{n}_Vo")); n += 1
    assert n

@pytest.mark.parametrize("d", sorted(p.name for p in (O / "out").glob("*") if list(p.glob("out.*"))))
def test_pictures(d, tmp_path, networks):
    f = next((O / "out" / d).glob("out.*")); b = cv2.imread(str(f)); out = tmp_path / f.name
    iso = re.search(r"iso\d+", d); c = render.Clip.open(O / f"on_{d[:3]}.insp" if "_on" in d else O / f"{iso[0]}_{d[:3]}.insp" if iso else photo(d)); c.accessory = 11 if "_acc" in d else 0
    c.save(b.shape[1::-1], out, "_off" not in d, "dynamic" if "_dyn" in d else "optflow" if "_opt" in d else "template", [*(colorplus.passes(lambda: sdknet.Colorplus(SDK), 1.) if "_cp" in d else []), *adjust.passes(SLIDERS.get(d, {}))], None, "_fus" in d, "_den" in d, "_shell" in d, SDK)
    assert (cv2.imread(str(out)) != b).any(-1).sum() == 0
    if f.suffix == ".jpg": assert out.read_bytes() == f.read_bytes()

# stitches_photo_NUMBER[_off][_acc][_fus][_full]
@pytest.mark.parametrize("d", sorted(p.name for p in O.parent.glob("stitches_photo_*") if list(p.glob("out.*"))))
def test_ai_stitch(d, tmp_path, monkeypatch, networks):
    monkeypatch.setenv("INSTANT_SDK", str(SDK)); f = next((O.parent / d).glob("out.*")); b = cv2.imread(str(f)); out = tmp_path / f.name
    c = render.Clip.open(photo(d.split("_")[2])); c.accessory = 11 if "_acc" in d else 0
    c.save(b.shape[1::-1], out, "_off" not in d, "sdk-ai", (), None, "_fus" in d)
    assert (cv2.imread(str(out)) != b).any(-1).sum() == 0
    if f.suffix == ".jpg": assert out.read_bytes() == f.read_bytes()

def test_not_a_photo(tmp_path):
    (tmp_path / "a.insp").write_bytes(b"\0" * 99)
    with pytest.raises(ValueError, match="not a photo"): render.Clip.open(tmp_path / "a.insp")

def test_denoise(monkeypatch):
    """Below ISO 400 without the SDK; from there on with it; other cameras' photos stay as they are"""
    monkeypatch.delenv("INSTANT_SDK", raising=False); data = photo("005").read_bytes(); high = (O / "iso600_005.insp").read_bytes(); a = np.random.default_rng(0).integers(0, 256, (256, 512, 3), np.uint8)
    assert photodenoise.iso(data) == 113 and photodenoise.iso(high) == 600 and photodenoise.iso(b"x") == 0
    assert (photodenoise.denoise(a, "X4", data) != a).any() and photodenoise.denoise(a, "X5", high) is a
    with pytest.raises(ValueError, match="INSTANT_SDK"): photodenoise.denoise(a, "X4", high)

def test_view(tmp_path):
    """The view straight ahead is the middle of the sphere's picture"""
    c = render.Clip.open(photo("003")); c.save((1920, 960), tmp_path / "s.png", True, "template"); c.save((480, 480), tmp_path / "v.png", True, "template", (), view.View(fov=60))
    sphere, flat = cv2.imread(str(tmp_path / "s.png")).astype(np.float32), cv2.imread(str(tmp_path / "v.png")).astype(np.float32); t = np.tan(np.pi / 6)
    x, y = np.meshgrid(*[(np.arange(480) + .5) / 240 - 1] * 2); lon, lat = np.arctan(x * t), np.arctan(y * t * np.cos(np.arctan(x * t)))
    there = cv2.remap(sphere, (960 + lon * 960 / np.pi - .5).astype(np.float32), (480 + lat * 960 / np.pi - .5).astype(np.float32), cv2.INTER_LINEAR)
    small = lambda a: cv2.blur(a, (9, 9)); assert np.abs(small(there) - small(flat)).mean() < 2
