"""Scene 7: seven neighbouring frames of the stitched video before the denoiser, the denoised one in their middle, and where the denoiser found each block again.

noise.json: {iso, frames, crop: [x, y, w, h], around: how many blocks, blocks: [{x, y, at: [[frame, dx, dy, weight], ...]}]}; noise_N.png: the crop of frame N (0 to 6); clean.png.
The denoiser works on the whole 5760 x 2880 picture in the way of an export; only the crop is kept."""
import sys
import tempfile
from fractions import Fraction

from common import *
from instant import blockdenoise, color

NUMBER, FRAME = "038", 900
SIZE = 5760, 2880
CROP = [int(v) for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else None        # x, y, w, h in the panorama, whole blocks of 16

if __name__ == "__main__":
    c = clip(NUMBER)
    w, h = SIZE
    raw = DATA / "tmp/noise.yuv"
    raw.parent.mkdir(parents=True, exist_ok=True)
    n = w * h * 3 // 2
    if not raw.exists() or raw.stat().st_size != 7 * n:
        render.video(c, SIZE, raw, FRAME - 3, 7, ["-f", "rawvideo"], sound="none", stitch="optflow", fusion=True)
    a = np.memmap(raw, np.uint8, "r").reshape(7, n)
    pairs, table = blockdenoise.isos(c), blockdenoise.table(c)
    assert c.full_range                                      # as every X4 clip; else the planes would have to be spread first
    frames = []
    for i in range(7):
        y, u, v = a[i, :w * h].reshape(h, w), a[i, w * h:w * h * 5 // 4].reshape(h // 2, w // 2), a[i, w * h * 5 // 4:].reshape(h // 2, w // 2)
        frames.append(blockdenoise.Frame(blockdenoise.half(y), blockdenoise.iso(pairs, float((FRAME - 3 + i) / Fraction(c.rate) * 1000)), [y, u, v]))
    new, plan = blockdenoise.denoise(frames, 3, table), blockdenoise.plan(frames, 3, table, False)
    m = color.matrix(True, False, c.space[0])
    r = m[:16].reshape(4, 4).T[:3].astype(float)
    colour = np.column_stack([r[:, :3], (r[:, 3] - (r[:, 1] + r[:, 2]) * m[16]) * 255]).astype(F)

    def rgb(planes):
        return cv2.transform(cv2.merge([planes[0]] + [cv2.resize(p, SIZE, interpolation=cv2.INTER_LINEAR) for p in planes[1:]]), colour)
    print("iso", frames[3].iso, "neighbours", plan.others, "weights", plan.cells[..., 2].mean((1, 2)))
    if not CROP:
        save("tmp/noise_whole.jpg", rgb(frames[3].planes)), save("tmp/clean_whole.jpg", rgb(new))
        sys.exit()
    x, y, cw, ch = CROP
    cut = lambda p: p[y:y + ch, x:x + cw]
    for i, f in enumerate(frames):
        save(f"noise_{i}.png", cut(rgb(f.planes)))
    save("clean.png", cut(rgb(new)))
    blocks = [{"x": bx * 16 - x, "y": by * 16 - y, "at": [[int(o + 3), *map(int, plan.cells[k, by, bx, :3])] for k, o in enumerate(plan.others)]}
              for by in range(y // 16, (y + ch) // 16) for bx in range(x // 16, (x + cw) // 16)]
    diff = lambda p: float(np.std(cut(p).astype(float) - cv2.GaussianBlur(cut(p).astype(F), (0, 0), 3)))
    note("noise.json", {"clip": NUMBER, "frame": FRAME, "iso": frames[3].iso, "crop": CROP, "own": blockdenoise.OWN, "blocks": blocks, "grain": [diff(frames[3].planes[0]), diff(new[0])]})
    print("grain", diff(frames[3].planes[0]), "to", diff(new[0]))
