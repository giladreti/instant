"""Our own defringe: rules it must keep, on made up pictures. How strong it is may change, these may not."""
import cv2, pytest
from types import SimpleNamespace
from clstep import *
from instant import defringe
W, H = 1920, 960
RGBA = lambda t: cl.ImageFormat(cl.channel_order.RGBA, {np.dtype(np.uint8): cl.channel_type.UNORM_INT8, np.dtype(np.uint16): cl.channel_type.UNORM_INT16}[np.dtype(t)])

def apply(a, strength=50):
    a = np.dstack([a, np.full(a.shape[:2], 255 if a.dtype == np.uint8 else 65535, a.dtype)]); src, steps = defringe.passes(strength)[0]((W, H), a.dtype == np.uint16); P = build(src)
    im = {"in": cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, RGBA(a.dtype), shape=(W, H), hostbuf=np.ascontiguousarray(a))}
    for k, inputs, output, size in steps:
        im[output] = cl.Image(ctx, mf.READ_WRITE, RGBA(a.dtype), shape=size); getattr(P, k)(q, size, None, im[output], np.uint32(0), *(im[i] for i in inputs))
    out = np.empty_like(a); cl.enqueue_copy(q, out, im["out"], origin=(0, 0), region=(W, H)); return out[..., :3]

def branches(spill=70., colour=(70, 74, 66)):
    """Dark branches before a white sky, over a dark ground of the same colour; the sky spills blue"""
    light = np.zeros((H, W), np.uint8); light[200:500] = 1
    for x in range(40, W, 60): cv2.line(light, (x, 200), (x + 25, 500), 0, 14)
    near = cv2.GaussianBlur(light.astype(np.float32), (0, 0), 10)[..., None]
    a = np.where(light[..., None] > 0, 255, np.float32(colour) + near * np.float32([.2, .1, 1]) * spill)
    return a.clip(0, 255).round().astype(np.uint8), (light == 0) & (near[..., 0] > .2)

blue = lambda a: a[..., 2].astype(int) - a[..., 1]
grey = lambda a: a @ np.array([.2126, .7152, .0722])

def test_fringe_goes():
    a, m = branches(); b, clean = apply(a), branches(0.)[0]
    assert abs(blue(b) - blue(clean))[m].mean() < .5 * abs(blue(a) - blue(clean))[m].mean()
    assert abs(grey(a) - grey(b)).max() <= 1.5                       # brightness, and with it sharpness, stays

def test_stronger_takes_more():
    a, m = branches(); left = [blue(apply(a, s))[m].mean() for s in (10, 50, 100)]
    assert blue(a)[m].mean() > left[0] > left[1] > left[2]

def test_without_blown_out_light_nothing_changes():
    a = cv2.resize(np.random.default_rng(1).integers(0, 200, (30, 60, 3), np.uint8), (W, H), interpolation=cv2.INTER_CUBIC).clip(0, 200)
    assert (apply(a, 100) == a).all() and defringe.passes(0) == []

@pytest.mark.parametrize("colour", ((150, 40, 140), (200, 40, 40), (40, 140, 50), (210, 170, 40)))
def test_real_colours_stay(colour):
    """Magenta, red, green and yellow right in front of the light"""
    a = np.full((H, W, 3), 255, np.uint8); a[600:] = 60; cv2.circle(a, (900, 400), 60, colour, -1)
    assert abs(apply(a).astype(int) - a)[350:450, 850:950].max() <= 2

@pytest.mark.parametrize("colour", ((60, 60, 150), (40, 110, 200), (110, 60, 170)))
def test_large_things_keep_their_blue(colour):
    """A thing that is as blue far from the light as next to it"""
    a = np.full((H, W, 3), colour, np.uint8); a[:200] = 255
    d = abs(apply(a).astype(int) - a)[200:].max(-1)
    assert d.max() <= 8

def test_sky_and_cloud_beside_the_sun_stay():
    a = np.full((H, W, 3), (120, 180, 240), np.uint8); a[300:420, ::7] = (190, 205, 225); a[500:] = (90, 140, 40); cv2.circle(a, (900, 300), 80, (255, 255, 255), -1)
    assert abs(apply(a).astype(int) - a)[:500].max() <= 2

def test_no_edge_where_the_picture_wraps():
    a, _ = branches(); assert abs(np.roll(apply(np.roll(a, 640, 1)), -640, 1).astype(int) - apply(a)).max() <= 1

def test_ten_bits():
    a, _ = branches(); b = apply(a.astype(np.uint16) * 4 * 64); assert (b % 64 == 0).all() and abs(b / 256. - apply(a)).max() < 4

CLIP = SimpleNamespace(size=(1200, 1200), full_range=True, ten_bit=False); LENS = SimpleNamespace(c=(600., 600.)); LENS.resized = lambda w, h: LENS

def lens_picture(shift):
    """Grey blots, red and blue further out by `shift` pixels of the colour planes from half the radius on"""
    g = cv2.GaussianBlur(np.random.default_rng(2).normal(size=(600, 600)).astype(np.float32), (0, 0), 3); g = (g / g.std() * 30 + 120).clip(20, 220)
    x, y = np.meshgrid(np.arange(600, dtype=np.float32), np.arange(600, dtype=np.float32)); dx, dy = x - 300, y - 300; r = np.hypot(dx, dy) + 1e-6
    def moved(s): s = s * np.clip((r / 300 - .5) * 4, 0, 1); return cv2.remap(g, x - s * dx / r, y - s * dy / r, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    red, b = moved(shift[0]), moved(shift[1]); luma = .2126 * red + .7152 * g + .0722 * b
    return luma, (b - luma) / 1.8556, (red - luma) / 1.5748

@pytest.mark.parametrize("ten", (False, True))
def test_lateral(ten):
    y, u, v = lens_picture((.4, -.6)); t = defringe.fit([(y, u, v)], (300, 300)); far = (defringe.RADII > .78) & (defringe.RADII < .91)
    assert np.allclose(t[0, far], -.4, atol=.09) and np.allclose(t[1, far], .6, atol=.09) and abs(t[:, defringe.RADII < .45]).max() < .02
    P = build(defringe.lateral_source(SimpleNamespace(**{**vars(CLIP), "ten_bit": ten}), LENS, t)); k, kind, form = (4, np.uint16, cl.channel_type.UNORM_INT16) if ten else (1, np.uint8, cl.channel_type.UNORM_INT8); b8 = lambda a: (a * k).round().clip(0, 256 * k - 1).astype(kind)
    y_, u_, v_ = (img(b8(a)) for a in (cv2.resize(y, (1200, 1200), interpolation=cv2.INTER_LINEAR), u + 128, v + 128))
    def run(f, *i): o = cl.Image(ctx, mf.WRITE_ONLY, cl.ImageFormat(cl.channel_order.R, form), shape=(600, 600)); f(q, (600, 600), None, o, np.uint32(0), *i); a = np.empty((600, 600), kind); cl.enqueue_copy(q, a, o, origin=(0, 0), region=(600, 600)); return a.astype(np.float32) / k - 128
    u2, v2 = run(P.lateral_u, u_, y_, v_), run(P.lateral_v, v_, y_, u_); left = defringe.shifts(y, u2, v2, (300, 300)); left = left[left[:, 0] > .78]
    assert abs(np.nanmedian(left[:, 1:3], 0)).max() < .12

def test_lateral_leaves_a_good_lens_alone(): assert (defringe.fit([lens_picture((0, .05))], (300, 300)) == 0).all()

LENSES = [LENS, LENS]
def rgb_of(planes, size=1200): return np.dstack([cv2.resize(c, (size, size), interpolation=cv2.INTER_LINEAR) for c in defringe.rgb(*planes)]).round().clip(0, 255).astype(np.uint8)

def photo(monkeypatch, tmp_path, *shifts):
    """A photo whose lenses have these shifts"""
    a = np.hstack([rgb_of(lens_picture(s)) for s in shifts]); (tmp_path / "a.insp").write_bytes(b"")
    monkeypatch.setattr(defringe.jpeg, "decode", lambda data: a); monkeypatch.setattr(defringe.lens, "parse", lambda offset: LENSES); monkeypatch.setattr(defringe.meta, "offset", lambda m: "")
    return SimpleNamespace(size=(1200, 1200), photo=True, path=tmp_path / "a.insp", meta={}, camera="X5"), a

def test_photo(monkeypatch, tmp_path):
    c, a = photo(monkeypatch, tmp_path, (.5, -.7), (0, 0)); t = defringe.measure(c); far = (defringe.RADII > .78) & (defringe.RADII < .91)
    assert np.allclose(t[0, 0, far], -.5, atol=.1) and np.allclose(t[0, 1, far], .7, atol=.1) and not t[1].any()
    b = defringe.in_photo(c, a, t); assert (b[:, 1200:] == a[:, 1200:]).all() and (b[500:700, 500:700] == a[500:700, 500:700]).all()
    left = defringe.shifts(*next(defringe._halves(b)), (300, 300)); left = left[(left[:, 0] > .78) & (left[:, 0] < .91)]; assert abs(np.nanmedian(left[:, 1:3], 0)).max() < .12
    good = rgb_of(lens_picture((0, 0))).astype(int); m = 40; assert abs(b[m:-m, m:1200 - m] - good[m:-m, m:-m]).mean() < .6 * abs(a[m:-m, m:1200 - m] - good[m:-m, m:-m]).mean()

def test_one_good_picture_clears_a_lens():
    """Water on the lens guard shifts colours too, but not all the time"""
    bad, other, good, dull = lens_picture((.6, -.6)), lens_picture((.5, -.6)), lens_picture((0, 0)), tuple(np.full((600, 600), v, np.float32) for v in (90, 0, 0)); fit = lambda *p, **k: defringe.fit(p, (300, 300), **k).any()
    assert fit(bad, other, least=2) and fit(dull, bad, other, least=2) and not fit(bad, other, good) and not fit(dull, dull)
    assert not fit(bad, bad, dull, least=2)                          # twice the same picture is one

def test_few_edges_prove_nothing():
    y, u, v = lens_picture((1.5, -1.5)); y[:, :450] = y[:, :450].mean(); u[:, :450] = v[:, :450] = 0
    assert not defringe.fit([(y, u, v)], (300, 300)).any()
    noise = np.random.default_rng(3).normal(0, 6, (3, 600, 600)).astype(np.float32); assert not defringe.fit([(noise[0] + 60, noise[1], noise[2])], (300, 300)).any()
