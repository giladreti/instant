"""Judge detectors on the same flat views of one's own clips, against what somebody saw in them: uv run python tools/track/compare.py FOLDER ...

    views FOLDER CLIP@SECOND ...     cuts the views track.find looks at out of the keyframes nearest to these moments, FOLDER/views/NAME/NN.jpg with views.json.
                                     CLIP@fNUMBER is that very frame
    run FOLDER NAME [WEIGHTS]        looks at all of them with one detector and writes FOLDER/runs/NAME.json. WEIGHTS: an OpenVINO finder with names beside it
    candidates FOLDER                a sheet per moment of everything any of them saw, numbered, for truth.json by hand:
                                     {"MOMENT": {"3": "person", "7": "boat"}, ...}; what is not in it is a false find, "-" is not counted
                                     "shadow" is a false find that is counted by itself, too
    find FOLDER NAME                 looks with the whole way of finding, track.find, at the same moments and writes FOLDER/runs_whole/NAME.json
    judge FOLDER [RUNS]              found, missed and false finds of every run in FOLDER/runs, or in FOLDER/RUNS

A detector is one function: a flat RGB picture and the least score in, [(name, score, (x0, y0, x1, y1), outline (n, 2) or None), ...] out, in pixels.
Finds of the same thing in several views are put together the same way for all. Nothing here belongs in git: the pictures are private."""
import functools
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from instant import finder, guess, objects, render, sphere, track

F = np.float32
FLOOR = .2


def moments(folder):
    return sorted(p for p in (folder / "views").iterdir() if p.is_dir())


def opened(path, accessory=None):
    """accessory: what was in front of the lenses; None: look, as `instant find` does"""
    c = render.Clip.open(Path(path))
    c.accessory = guess.front(c) if accessory is None else accessory
    return sphere.Clip(c)


def views(folder, wanted):
    for w in wanted:
        path, at = w.rsplit("@", 1)
        c = opened(path)
        n = int(at[1:]) if at[0] == "f" else min(c.keys, key=lambda k: abs(k - float(at) * float(c.rate)))
        to = folder / "views" / f"{Path(path).stem[-3:]}_{n / float(c.rate):.1f}"
        to.mkdir(parents=True, exist_ok=True)
        f, told = c.frame(n), []
        for i, (yaw, pitch, fov) in enumerate(track.ring()):
            cv2.imwrite(str(to / f"{i:02}.jpg"), f.see(sphere.Look(sphere.axes(sphere.direction(yaw, pitch)), fov, finder.SIDE))[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 95])
            told.append((yaw, pitch, fov))
        (to / "views.json").write_text(json.dumps({"clip": path, "frame": n, "accessory": c.clip.accessory, "handle": track.handle(f).tolist(), "views": told}))
        cv2.imwrite(str(to / "sphere.jpg"), f.panorama(3840)[..., ::-1])
        print(to.name, flush=True)


def gathered(finds):
    """One Thing for each thing, from the finds of all views: uncut ones first, then the surest. Thing.cut stays where no view had all of it"""
    out = []
    for t in sorted(finds, key=lambda t: (t.cut, -t.score)):
        if not any(objects.same(t, o) or max(objects.common(t, o)) > .7 and t.cut for o in out):
            out.append(t)
    return out


def run(folder, name, detect):
    out, spent, n = {}, 0., 0
    for m in moments(folder):
        finds = []
        for i, (yaw, pitch, fov) in enumerate(json.loads((m / "views.json").read_text())["views"]):
            picture = cv2.imread(str(m / f"{i:02}.jpg"))[..., ::-1]
            t = time.time()
            boxes = detect(picture, FLOOR)
            spent, n = spent + time.time() - t, n + 1

            class One:
                find = staticmethod(lambda *_: boxes)
            finds += track._things(One, picture, sphere.Look(sphere.axes(sphere.direction(yaw, pitch)), fov, finder.SIDE), FLOOR)
        out[m.name] = [{"name": t.name, "score": round(t.score, 3), "cut": t.cut, **t.told()} for t in gathered(finds) if t.name in track.KNOWN]
    (folder / "runs").mkdir(exist_ok=True)
    (folder / "runs" / f"{name}.json").write_text(json.dumps({"ms": round(spent / n * 1000), "found": out}))
    print(name, f"{spent / n * 1000:.0f} ms a view", {k: len(v) for k, v in out.items()})


def find(folder, name):
    """The whole way of finding, closer looks and all"""
    out, spent, nets = {}, 0., finder.Networks()
    for m in moments(folder):
        told = json.loads((m / "views.json").read_text())
        f = opened(told["clip"], told.get("accessory", 0)).frame(told["frame"])
        t = time.time()
        out[m.name] = [{"name": t.name, "score": round(float(t.score), 3), "holder": t.holder, **t.told()} for t in track.find(nets, f)]
        spent += time.time() - t
        print(m.name, len(out[m.name]), flush=True)
    (folder / "runs_whole").mkdir(exist_ok=True)
    (folder / "runs_whole" / f"{name}.json").write_text(json.dumps({"ms": round(spent / len(out) * 1000), "found": out}))


def read(d):
    v = np.array(d["outline"], F)
    return objects.Thing(d["name"], d["score"], sphere.direction(v[:, 0], v[:, 1]), not d.get("rough"), d.get("cut", False))


def runs(folder, of="runs"):
    return {p.stem: json.loads(p.read_text()) for p in sorted((folder / of).glob("*.json"))}


@functools.lru_cache(None)
def everything(folder, moment):
    """All finds of all runs in one moment, each thing once, always in the same order"""
    kept = folder / "candidates.json"
    old = json.loads(kept.read_text()) if kept.exists() else {}
    out = [read(d) for d in old.get(moment, [])]
    for r in [*runs(folder).values(), *runs(folder, "runs_whole").values()]:
        for t in map(read, r["found"].get(moment, [])):
            if not any(objects.same(t, o) for o in out):
                out.append(t)
    old[moment] = [{"name": t.name, "score": t.score, "cut": t.cut, **t.told()} for t in out]                      # numbers stay when a run is added
    kept.write_text(json.dumps(old))
    return out


def candidates(folder, n=190, across=10):
    for m in moments(folder):
        told, ims = json.loads((m / "views.json").read_text()), []
        ball = cv2.imread(str(m / "sphere.jpg"))
        for i, t in enumerate(everything(folder, m.name)):
            look = sphere.Look(sphere.axes(t.aim), float(np.clip(1.8 * t.size, 5, 130)), n)
            x, y = np.meshgrid(np.arange(n) + .5, np.arange(n) + .5)
            yaw, pitch = sphere.angles(look.rays(x, y))
            im = cv2.remap(ball, ((yaw / 360 + .5) * ball.shape[1] - .5).astype(F), ((.5 - pitch / 180) * ball.shape[0] - .5).astype(F), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
            u, v, _ = look.places(t.outline)
            cv2.polylines(im, [np.stack([u, v], -1).astype(np.int32)], True, (0, 255, 255), 1)
            cv2.putText(im, f"{i} {t.name} {t.score:.2f}", (3, 14), 0, .45, (0, 0, 0), 3)
            cv2.putText(im, f"{i} {t.name} {t.score:.2f}", (3, 14), 0, .45, (255, 255, 255), 1)
            cv2.putText(im, "%.0f %.0f  %.0f" % (*sphere.angles(t.aim), t.size), (3, n - 5), 0, .4, (0, 255, 0), 1)
            ims.append(im)
        ims += [np.zeros((n, n, 3), np.uint8)] * (-len(ims) % across)
        if ims:
            cv2.imwrite(str(folder / f"candidates_{m.name}.jpg"), np.vstack([np.hstack(ims[i:i + across]) for i in range(0, len(ims), across)]))
        print(m.name, len(told["views"]), "views")


def judge(folder, which="runs"):
    truth, all_runs = json.loads((folder / "truth.json").read_text()), runs(folder, which)
    truth = {m: t for m, t in truth.items() if all(m in r["found"] for r in all_runs.values())}
    print(f"{len(truth)} moments")
    real = lambda k: k not in ("-", "shadow")
    for floor in (.25, .4, .5):
        print(f"from {floor} on" + " " * 14 + "found  small  missed  false  shadows   ms a view")
        for name, r in all_runs.items():
            hit = small = false = dark = of = tiny = 0
            for m, labels in truth.items():
                all_ = everything(folder, m)
                there = {int(i): all_[int(i)] for i, k in labels.items() if real(k)}
                skip = [all_[int(i)] for i, k in labels.items() if k == "-"]
                got = [t for t in map(read, r["found"].get(m, [])) if t.score >= floor]
                seen = {i for i, w in there.items() if any(max(objects.common(t, w)) > .5 and min(objects.common(t, w)) > .25 for t in got)}
                hit, of = hit + len(seen), of + len(there)
                small, tiny = small + sum(there[i].size < 6 for i in seen), tiny + sum(w.size < 6 for w in there.values())
                wrong = [t for t in got if not any(max(objects.common(t, w)) > .5 for w in [*there.values(), *skip])]
                shadows = [all_[int(i)] for i, k in labels.items() if k == "shadow"]
                false, dark = false + len(wrong), dark + sum(any(max(objects.common(t, w)) > .5 for w in shadows) for t in wrong)
            print(f"  {name:22} {hit:3}/{of}  {small:2}/{tiny}  {of - hit:5}  {false:5}  {dark:7}   {r['ms']}")


if __name__ == "__main__":
    what, folder, *more = sys.argv[1], Path(sys.argv[2]), *sys.argv[3:]
    if what == "views":
        views(folder, more)
    elif what == "run":
        nets = finder.Networks()
        if len(more) > 1:
            names = json.loads(Path(more[1]).with_suffix(".json").read_text())
            net = nets.core.read_model(more[1])
            net.reshape([1, 3, finder.SIDE, finder.SIDE])
            nets.names = names["names"] if isinstance(names, dict) else names
            nets.loaded["finder"] = nets.core.compile_model(net, nets.device, {"PERFORMANCE_HINT": "LATENCY"}).create_infer_request()
        run(folder, more[0], nets.find)
    elif what == "find":
        find(folder, more[0])
    elif what == "candidates":
        candidates(folder)
    elif what == "judge":
        judge(folder, *more)
