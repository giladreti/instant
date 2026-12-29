"""Scene 3: a shaken stretch as filmed and stabilised, how the camera turned, and how it turned while one frame was read out.

shake/f_N.jpg as filmed, shake/s_N.jpg stabilised, flat views of 1200 x 675; motion.json: {rate, first, turn: for each frame (yaw, pitch, roll) of the camera's own view in
the still world, fine: the same 200 times a second with its times, rows: 51 of them for the frame ROLLING, sweep in ms}."""
import sys

from common import *
from instant import flowstate, view

NUMBER, FIRST, LAST, YAW, BODY = "067", 10970, 11121, 270., 0.          # directions: of the still view, and of the same view on the camera
FOV = 100.                                            # from side to side
ROLLING = 11120                                       # the frame whose rows are shown: the footage stops there


def view_turn(m):
    """(yaw, pitch, roll) of a view.rotation matrix"""
    return [float(np.degrees(a)) for a in (np.arctan2(-m[0, 2], m[2, 2]), np.arcsin(np.clip(-m[1, 2], -1, 1)), np.arctan2(m[1, 0], m[1, 1]))]


if __name__ == "__main__":
    c = clip(NUMBER)
    a, b = sphere.Clip(c), sphere.Clip(c, stabilise=False)
    s = a.template.stabiliser
    here = view.rotation(view.View(yaw=BODY))
    turn = lambda q: np.asarray(flowstate.rotation(q), float).reshape(4, 4)[:3, :3]           # from the lens maps' sphere to the still world
    still = b.template.geometry(0)[1][:3, :3]
    own = lambda q: view_turn(turn(q) @ still.T @ here)
    t = s.times[0]
    fine = np.arange(t[FIRST], t[LAST], .005)
    q = s.track.at(s.times[0, [ROLLING]])[0]
    rows = s.track.at(flowstate.row_times(t[ROLLING], s.sweep))
    speed = [float(np.degrees(2 * np.arccos(min(1, abs(np.dot(*s.track.at(flowstate.row_times(t[n], s.sweep))[[0, -1]])))))) for n in range(FIRST, LAST)]
    note("motion.json", {"clip": NUMBER, "rate": float(a.rate), "first": FIRST, "yaw": YAW, "fov": FOV, "turn": [own(s.attitude(n)) for n in range(FIRST, LAST)], "fine_step": .005, "fine": [own(x) for x in s.track.at(fine)],
                         "rolling": ROLLING, "sweep": s.sweep * 1000, "rows": [own(x) for x in rows], "turn_while_read": speed})
    print("read out in", s.sweep * 1000, "ms; most turned while read:", max(speed), "at", FIRST + int(np.argmax(speed)))
    every = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    (DATA / "shake").mkdir(parents=True, exist_ok=True)
    look, own_look = (sphere.Look(sphere.axes(sphere.direction(y, 0.)), FOV, 1200) for y in (YAW, BODY))
    cut = slice(600 - 337, 600 + 338)
    for f in a.frames(range(FIRST, LAST, every)):
        save(f"shake/s_{f.n:04d}.jpg", f.see(look)[cut])
        save(f"shake/f_{f.n:04d}.jpg", b._ready(f.n, f.levels[0]).see(own_look)[cut])
