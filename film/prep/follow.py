"""Scenes 8 and 9: who is where in every single frame of the moving footage, so that no outline on screen stands still or steps.

follow.py walk: the command that is typed on screen, run as it is (track_keys.json, track.json), and that person looked for again in every frame between; follow.json:
{"keys": [...], "seen": [[from, to], ...], "frames": {frame: outline as (yaw, pitch)}}
follow.py crowd: everybody and every car in the stretch of the crowd; crowd.json: {"clip", "first", "count", "things": [{"name", "kind", "size", "frames": {frame: outline}}]}
Every frame has its own look at the picture. The shapes are then made calm over a few frames before and after, so nothing lags, and never across a time out of sight."""
import subprocess
import sys

from fractions import Fraction

from common import *
from instant import finder, objects, track

WALK = "026", 18.05, 33.
CROWD = "079", 4090, 180                              # clip, first frame, how many
NOT_THERE = "Person 2",                               # looked at by eye: the finder takes a shadow for somebody. The film leaves it out
SIDE = 220                                            # pixels of the square a shape is made calm in


def steady(there, shape=1.6, place=1.2, gap=8):
    """{frame: outline} made calm. shape, place: sigma in frames; gap: so many missing frames in a row are filled from both sides, more are a time out of sight"""
    runs, out = [], {}
    for n in sorted(there):
        runs[-1].append(n) if runs and n - runs[-1][-1] <= gap else runs.append([n])
    for run in runs:
        P = {}
        for n in run:
            p = np.array(there[n], float)
            p[:, 0] = p[0, 0] + (p[:, 0] - p[0, 0] + 180) % 360 - 180
            P[n] = p
        ref = P[run[0]][0, 0]
        mid = np.array([(p.min(0) + p.max(0)) / 2 for p in P.values()])
        rel = {n: p - m for (n, p), m in zip(P.items(), mid)}
        mid[:, 0] = np.degrees(np.unwrap(np.radians(mid[:, 0])))
        every = np.arange(run[0], run[-1] + 1)
        path = np.stack([np.interp(every, run, mid[:, k]) for k in (0, 1)], 1)
        half = max(np.abs(p).max() for p in rel.values()) * 1.15
        field = {}
        for n, p in rel.items():
            m = np.zeros((SIDE, SIDE), np.uint8)
            cv2.fillPoly(m, [np.round((p / half + 1) * SIDE / 2 * 16).astype(np.int32)], 1, shift=4)
            field[n] = cv2.distanceTransform(m, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)
        have = np.array(run)
        for i, n in enumerate(every):
            g = np.exp(-.5 * ((every - n) / place) ** 2)
            c = (path * g[:, None]).sum(0) / g.sum()
            c = path[i] if min(i, len(every) - 1 - i) < 2 else c                  # at the ends there is only one side: no drag
            w = np.exp(-.5 * ((have - n) / max(shape, np.abs(have - n).min())) ** 2)
            f = sum(field[k] * a for k, a in zip(run, w) if a > .02).astype(np.float32)
            big = cv2.resize(f, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
            found, _ = cv2.findContours((big > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if found:
                q = max(found, key=cv2.contourArea)[:, 0].astype(float)
                q = q[np.linspace(0, len(q), min(len(q), 150), endpoint=False).astype(int)]
                out[int(n)] = np.round(((q + .5) / 3 / SIDE * 2 - 1) * half + c, 3).tolist()
    return out


def looked(nets, c, o, first, last, name):
    """The outline of an Object in every frame; kept in a file, as it takes minutes"""
    keep = Path(out(name))
    if not keep.exists():
        rate = float(Fraction(c.rate))
        o = track.finer(nets, c, o, first / rate, last / rate, every=1, progress=lambda i, n: i % 60 or print(name, i, n, flush=True))
        keep.write_text(json.dumps({round(t * rate): x.told()["outline"] for t, x in o.sights if first <= round(t * rate) <= last}))
    return {int(n): p for n, p in json.loads(keep.read_text()).items()}


def sharper(nets, frames, there, kind):
    """The outlines again as the finder draws them in a view made for the thing, as `instant find` does it. The follower's are for knowing who is who and are now and then only a part"""
    done, last = {}, None
    for f in frames:
        old = there.get(f.n)
        if old is None and (last is None or f.n - last[0] > 12):
            continue
        a = np.radians(np.array(old if old is not None else last[1], float))
        t = track.closer(nets, f, objects.Thing(kind, 1., np.stack([np.sin(a[:, 0]) * np.cos(a[:, 1]), np.sin(a[:, 1]), -np.cos(a[:, 0]) * np.cos(a[:, 1])], 1)), .1)
        if t is not None and t.score > .35:
            done[f.n], last = t.told()["outline"], (f.n, t.told()["outline"])
        elif old is not None:
            done[f.n] = old
    return done


def apart(things):
    """Of two outlines that lie on one another the one of the thing seen worse goes: it is hidden behind the other, and the closer look took the one in front"""
    def box(p):
        p = np.array(p)
        return *p.min(0), *p.max(0)

    out = []
    for t in things:
        for n, p in list(t["frames"].items()):
            a = box(p)
            for o in out:
                if n in o["frames"]:
                    b = box(o["frames"][n])
                    both = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
                    if both > .5 * min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])):
                        t["frames"].pop(n, None)
        out.append(t)
    return out


if __name__ == "__main__":
    nets = None
    if "walk" in sys.argv:
        number, start, end = WALK
        if not (DATA / "track.json").exists():
            subprocess.run([sys.executable, "-m", "instant", "track", path(number), "--at", str(start), "--yaw", "15", "--pitch", "-4", "--from", str(start), "--to", str(end), "-o", out("track_keys.json"), "--track", out("track.json")], check=True)
        o = objects.Object.of(json.loads((DATA / "track.json").read_text())["objects"][0])
        c = sphere.Clip(clip(number))
        nets = finder.Networks()
        there = looked(nets, c, o, round(start * c.rate), round(end * c.rate), "looks_walk.json")
        done = steady(there)
        note("follow.json", {"keys": json.loads((DATA / "track_keys.json").read_text()), "seen": o.seen, "frames": done})
        print(len(there), "looks,", len(done), "frames with an outline;", o.seen)
    if "crowd" in sys.argv:
        number, first, count = CROWD
        c, nets = sphere.Clip(clip(number)), nets or finder.Networks()
        rate = float(c.rate)
        if not (DATA / "crowd_objects.json").exists():
            note("crowd_objects.json", [o.told() for o in track.throughout(nets, c, first / rate, (first + count) / rate, shapes=False)])
        things = []
        for o in map(objects.Object.of, json.loads((DATA / "crowd_objects.json").read_text())):
            print(o.name, o.kind, o.holder, o.seen, len(o.sights), flush=True)
            if not o.holder and o.name not in NOT_THERE:
                there = looked(nets, c, o, first, first + count, f"looks_{o.name.replace(' ', '_')}.json")
                things.append({"name": o.name, "kind": o.kind, "frames": steady(sharper(nets, c.frames(range(first, first + count + 1)), there, o.kind))})
        note("crowd.json", {"clip": number, "first": first, "count": count + 1, "things": apart(things)})
