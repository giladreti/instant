"""Our own deflicker against made-up lamps: a light curve integrated over the exposure, row by row, on a painted room that a turning camera films"""
from types import SimpleNamespace
import cv2, numpy as np, pytest
from clstep import build, cl, ctx, mf, q
from instant import flowstate, lampflicker as F, lens

ONE = "1.95_1270.0_1270.0_{}_719.5_{}_0.0_90.0_" + "0.0_" * 3 + "0.0_" * 13 + "2880_1440_71"
RATE, SWEEP, SHUTTER, FRAMES = 30000 / 1001, .02, .002, 75

@pytest.fixture(scope="module")
def room():
    """A geometry without a clip, and what its lenses see under steady light"""
    g = F.Geometry.__new__(F.Geometry)
    g.lenses, g.src, g.sweep = lens.parse("2_" + ONE.format(719.5, "0.0") + "_" + ONE.format(2159.5, "0.0") + "_394240"), (1440, 1440), SWEEP
    t = np.arange(FRAMES) / RATE
    g.times, g.exposure = np.stack([t, t + .002]), np.full((2, FRAMES), SHUTTER)
    turn = lambda times: np.array([[0, 0, np.sin(a / 2), np.cos(a / 2)] for a in .4 * np.sin(1.5 * np.asarray(times))])
    g.stabiliser = SimpleNamespace(track=SimpleNamespace(at=turn), mounts=[flowstate.mount(l, i == 0) for i, l in enumerate(g.lenses)])
    g.prepare()
    paint = F._smooth(np.random.default_rng(3).random((F.GRID[1], F.GRID[0], 3)).astype(np.float32), 1.5)
    paint = .15 + .6 * (paint - paint.min()) / np.ptp(paint)
    paint = g.paint = np.concatenate([paint, paint[:, :1]], 1)
    see = lambda i, n: cv2.resize(cv2.remap(paint, *(c.astype(np.float32) for c in g.table(i, n)), cv2.INTER_LINEAR), F.SMALL)
    return g, np.stack([[see(i, n) for i in (0, 1)] for n in range(FRAMES)])

def light(g, i, n, hertz):
    """What an unsmoothed lamp, |sin|, gave each row of TABLE, over its mean"""
    t = g.times[i, n] + np.linspace(-.5, .5, F.TABLE[1])[:, None] * SWEEP + (np.arange(400) + .5) / 400 * SHUTTER - SHUTTER / 2
    return abs(np.sin(np.pi * (hertz + .02) * t + 1)).mean(1) / (2 / np.pi)

def lit(g, pics, hertz, share=.5):
    row = lambda i, n: np.interp(np.linspace(0, 1, F.SMALL[1]), np.linspace(0, 1, F.TABLE[1]), light(g, i, n, hertz))[:, None, None]
    return np.stack([[p * (1 + share * (row(i, n) - 1)) for i, p in enumerate(two)] for n, two in enumerate(pics)]).astype(np.float32)

def left(g, clean, hertz):
    """(errors of the rows' brightness before, after), and what the frames were like"""
    seen = F.follow(g, lit(g, clean, hertz), 0, FRAMES); found, before, after = F.fit_all(g, 0, seen, hertz, RATE), [], []
    for n in range(10, FRAMES - 10, 5):
        for i in (0, 1):
            real = 1 + .5 * (light(g, i, n, hertz)[20:-20] - 1); ours = F.gains(g, found, n)[i, 20:-20, F.TABLE[0] // 3:-F.TABLE[0] // 3].mean((1, 2))
            before.append(np.log(real)); after.append(np.log(real * ours))
    return np.std(before), np.std(after), seen

def test_removes_jumping_bands(room):
    before, after, seen = left(*room, 100)
    assert after < .1 * before and F.score(room[0], 0, seen, 100, RATE, FRAMES // 2) > 3 * F.RATIO

def test_weakens_crawling_bands(room):
    before, after, _ = left(*room, 120); assert after < .5 * before

def test_leaves_steady_light_alone(room):
    g, clean = room; assert F.score(g, 0, F.follow(g, clean, 0, FRAMES), 100, RATE, FRAMES // 2) < F.RATIO

def test_directions_and_back(room):
    g = room[0]
    for i in (0, 1):
        m = g.world(i, 20); x, y = g.table(i, 20); inside = m[..., 2] > 0; inside[:2] = inside[-2:] = False
        back = cv2.remap(y.astype(np.float32), m[..., 0] * (F.TABLE[0] - 1), m[..., 1] * (F.TABLE[1] - 1), cv2.INTER_LINEAR)
        assert inside.any() and abs(back - np.arange(F.GRID[1])[:, None])[inside].max() < .1

def test_only_where_it_flickers(room):
    """A lamp that goes out after the first half: the rest of the clip gets no gains at all"""
    g, clean = room; long = F.Geometry.__new__(F.Geometry); long.__dict__.update(g.__dict__); n = 210
    long.times = np.stack([np.arange(n) / RATE] * 2); long.exposure = np.full((2, n), SHUTTER)
    long.stabiliser = SimpleNamespace(track=SimpleNamespace(at=lambda t: np.array([[0, 0, 0, 1.]] * len(t))), mounts=g.stabiliser.mounts)
    pics = [np.stack([cv2.resize(cv2.remap(g.paint, *(c.astype(np.float32) for c in long.table(i, 0)), cv2.INTER_LINEAR), F.SMALL) for i in (0, 1)])] * n
    flicker = np.concatenate([lit(long, pics[:80], 100), np.stack(pics[80:])])
    found = F.fit_all(long, 0, F.follow(long, flicker, 0, n), 100, RATE, F.RATIO)
    assert found and abs(F.gains(long, found, 30) - 1).max() > .05 and (F.gains(long, found, n - 5) == 1).all()
    assert F.fit_all(long, 0, F.follow(long, pics, 0, n), 100, RATE, F.RATIO) is None

@pytest.mark.parametrize("full", (True, False))
@pytest.mark.parametrize("ten", (False, True))
def test_what_the_stitches_see(room, ten, full):
    """Lamp.correct gives what the kernels give, give or take a level where colour changes quickly"""
    top, kind = (1023, np.uint16) if ten else (255, np.uint8); clip = SimpleNamespace(ten_bit=ten, full_range=full); g = room[0]; rng = np.random.default_rng(2)
    waves = F._smooth(rng.normal(size=(F.GRID[1], F.GRID[0], F.HARMONICS, 3)).astype(np.float32)) * .3
    lamp = F.Lamp(clip, g, F.Light(100, 9, np.array([0, 9]), np.stack([waves + 0j] * 2)))
    planes = [np.stack([(cv2.resize(cv2.GaussianBlur(rng.random((24, 24), np.float32), (0, 0), 2), (s, s), interpolation=cv2.INTER_CUBIC) * .4 + .3) * top for _ in (0, 1)]).astype(kind) for s in (256, 128, 128)]
    out, only = lamp.correct(planes, 5), lamp.correct(planes[:1], 5)
    for i in (0, 1):
        P = build(F.kernels(clip, i)); y, u, v = (p[i] for p in planes); t = lamp.texture(5)
        for ours, theirs in zip((o[i] for o in out), (run(P.flicker_y, (y, u, v), t), run(P.flicker_u, (u, y, v), t), run(P.flicker_v, (v, y, u), t))):
            d = abs(ours.astype(int) - theirs.astype(int)); assert d.mean() < .3 * (top // 255) and np.percentile(d, 99) <= 2 * top // 255
        assert abs(only[0][i].astype(int) - out[0][i]).mean() < 3 * (top // 255)

def run(kernel, planes, gains):
    kind = planes[0].dtype; image = lambda a, t: cl.Image(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, cl.ImageFormat(cl.channel_order.R, t), shape=a.shape[::-1], hostbuf=np.ascontiguousarray(a))
    t = cl.channel_type.UNORM_INT16 if kind == np.uint16 else cl.channel_type.UNORM_INT8; h, w = planes[0].shape
    out = cl.Image(ctx, mf.WRITE_ONLY, cl.ImageFormat(cl.channel_order.R, t), shape=(w, h))
    kernel(q, (w, h), None, out, np.uint32(0), *(image(p, t) for p in planes), image(gains, cl.channel_type.FLOAT))
    a = np.empty((h, w), kind); cl.enqueue_copy(q, a, out, origin=(0, 0), region=(w, h)); return a

@pytest.mark.parametrize("full", (True, False))
@pytest.mark.parametrize("ten", (False, True))
def test_kernel(ten, full):
    kind, top = (np.uint16, 1023) if ten else (np.uint8, 255); rng = np.random.default_rng(1); clip = SimpleNamespace(ten_bit=ten, full_range=full)
    y, u, v = (rng.integers(0, top + 1, s, kind) for s in ((64, 64), (32, 32), (32, 32))); ones = np.ones((6 * 8, 4), np.float32)
    for i in (0, 1):
        P = build(F.kernels(clip, i))
        for k, planes in ((P.flicker_y, (y, u, v)), (P.flicker_u, (u, y, v)), (P.flicker_v, (v, y, u))):
            assert (run(k, planes, ones) == planes[0]).all()                                # a gain of 1 changes nothing, whatever the colour
        half = (top + 1) // 2; grey = [np.full(s, half, kind) for s in ((64, 64), (32, 32), (32, 32))]; low = 0 if full else 16 * (top + 1) // 256
        gains = ones.copy(); gains[24 * i:24 * i + 24] = .8
        assert abs(run(P.flicker_y, grey, gains).astype(int) - (low + (half - low) * .8)).max() <= 1      # this lens's gains
        gains = ones.copy(); gains[24 * (1 - i):24 * (1 - i) + 24] = .8
        assert (run(P.flicker_y, grey, gains) == half).all()                                         # not the other's
