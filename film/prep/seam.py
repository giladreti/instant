"""Scenes 4 and 5: the seam at a hand, seen by each lens alone, the strip that the optical flow looks at, and the flow it finds.

seam_l.jpg, seam_r.jpg: the view VIEW from one lens; seam_w.png: the left one's weight in the template stitch; ring_l.jpg, ring_r.jpg: the whole seam unrolled;
seam.json: {view, arrows: [[from, to of the left lens's match in the right one, as directions], ...]}. The three stitches of the same view are made by stitch.sh."""
from common import *
from instant import optflow, view

NUMBER, FRAME, RUN = "086", 1160, 6                  # the flow builds on the frames before
VIEW = {"yaw": 83.4, "pitch": -33., "fov": 45.}
W, H = 1920, 1080


def rays(v, w=W, h=H):
    k = np.tan(np.radians(v["fov"] / 2))
    x, y = np.meshgrid(((np.arange(w) + .5) * 2 / w - 1) * k * w / h, (1 - (np.arange(h) + .5) * 2 / h) * k)
    d = sphere.unit(np.stack([x, y, -np.ones_like(x)], -1))
    return d @ view.rotation(view.View(yaw=v["yaw"], pitch=v["pitch"], fov=v["fov"])).T


def on_sphere(at, size=(200, 100)):
    """Directions of places (u, v) in the grid of the lens maps"""
    lon, lat = at[..., 0] / size[0] * 2 * np.pi, at[..., 1] / (size[1] - 1) * np.pi
    return np.stack([-np.sin(lat) * np.sin(lon), np.cos(lat), np.sin(lat) * np.cos(lon)], -1)


if __name__ == "__main__":
    c = sphere.Clip(clip(NUMBER))
    t, seam = c.template, None
    for f in c.frames(range(FRAME - RUN, FRAME + 1)):
        uv, _ = t.geometry(f.n)
        seam = seam or optflow.Seam(t.lenses, c.clip.camera, t.uv)
        seam.frame([m[..., :2] for m in uv], [p[0] for p in f.levels[0]], t.attitude(f.n))
    l, r, w = through(f, rays(VIEW))
    save("seam_l.jpg", l), save("seam_r.jpg", r), save("seam_w.png", np.round(w * 255).astype(np.uint8))
    l, r, w, _ = seam_strip(f, 15, 12)
    save("ring_l.jpg", l), save("ring_r.jpg", r)
    flow, here = seam.last["flows"][0], seam.to_sphere[0]                   # of the left strip: where the same thing is in the right one
    good = seam.mask > 0
    place = lambda x, y: on_sphere(np.dstack([cv2.remap(here[..., k], np.float32([[x]]), np.float32([[y]]), cv2.INTER_LINEAR) for k in (0, 1)])[0, 0]) @ f.turn.astype(float)
    arrows = []
    for y in range(60, 1020, 6):
        for x in range(12, 49, 9):
            if good[y, x]:
                a, b = place(x, y), place(float(np.clip(x + flow[y, x, 0], 0, 59)), float(np.clip(y + flow[y, x, 1], 0, 1079)))
                arrows.append([round(float(v), 4) for v in (*sphere.angles(a), *sphere.angles(b))])
    size = np.linalg.norm(flow, axis=-1)[good] * 400 / 1079
    left, a, b = seam_axes(f)
    note("seam.json", {"clip": NUMBER, "frame": FRAME, "view": VIEW, "arrows": arrows, "left": left.tolist(), "a": a.tolist(), "b": b.tolist(), "largest_move_degrees": float(size.max()), "points": int(good.sum())})
    print("moves in degrees: median", np.median(size), "largest", size.max(), "arrows", len(arrows), "mask", good.mean())
