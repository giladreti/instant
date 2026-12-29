"""Scenes 8 and 10: what the finder sees in one frame, view by view, and the paths of everybody in a stretch.

Writes finds.json, {time, views: [{yaw, pitch, fov, finds: [...]}], things: [...]}, and people.json, plain objects as in docs/tracking.md."""
import sys

from common import *
from instant import finder, objects, track

NUMBER, SECOND = "079", 4090 / 29.97          # the first frame of the crowd in follow.py
SHOT = "026", 18., 40.


def told(t):
    return {"name": t.name, "score": round(float(t.score), 2), "cut": bool(t.cut), "holder": bool(t.holder), **t.told()}


nets = finder.Networks()
if "frame" in sys.argv:
    c = sphere.Clip(clip(NUMBER))
    f = c.frame(round(SECOND * c.rate))
    views = []
    for yaw, pitch, fov in track.ring(True):
        look = sphere.Look(sphere.axes(sphere.direction(yaw, pitch)), fov, track.SIDE)
        views.append({"yaw": yaw, "pitch": pitch, "fov": fov, "finds": [told(t) for t in track._things(nets, f.see(look), look, track.SURE / 2) if track.named(t, track.SURE)]})
    note("finds.json", {"clip": NUMBER, "time": SECOND, "views": views, "things": [told(t) for t in track.find(nets, f)]})
if "shot" in sys.argv:
    n, start, end = SHOT
    c = sphere.Clip(clip(n))
    objs = track.throughout(nets, c, start, end, shapes=False)
    note("people.json", {"clip": n, "start": start, "end": end, "objects": [o.told() for o in objs]})
