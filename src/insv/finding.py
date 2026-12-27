"""What the page's Objects tab asks of track.py, in a process of its own: the networks take memory, and may be busy for minutes.

A line of JSON on stdin is a task, a line on stdout the answer; while it works, lines {"done", "of"}. {"do": "stop"} ends the task, not the process,
which goes by itself when nothing has been asked for some minutes."""
import json
import os
import queue
import sys
import threading
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import finder, objects, sphere, track, view

IDLE = 300                                # seconds


def turned(things, was, now, rate):
    """Objects found with one stabilisation, as another one shows them. was, now: draft.turns of both"""
    def one(t, x):
        n = min(round(t * rate), len(was) - 1)
        m = np.asarray(was[n], float).T @ now[n]
        return t, replace(x, outline=x.outline @ m, more=[v @ m for v in x.more])
    return [replace(o, sights=[one(*s) for s in o.sights]) for o in things]


class Finding:
    def __init__(self, stop, progress):
        self.stop, self.progress, self.nets, self.open, self.clip, self.looked = stop, progress, None, None, None, None

    def networks(self):
        self.nets = self.nets or finder.Networks()
        return self.nets

    def answer(self, o):
        want = o["clip"], o["steady"], o["accessory"]
        if self.open != want and o["do"] != "keys":
            from . import cli
            a = cli.parser().parse_args(["find", o["clip"], *([] if o["accessory"] == "auto" else ["--accessory", o["accessory"]]), *{"lock": ["--direction-lock"], "unstabilised": ["--no-flowstate"]}.get(o["steady"], [])])
            c = cli.opened(a.clip, a)
            self.clip, self.open, self.looked = sphere.Clip(c, a.flowstate, a.lock and not c.photo), want, cli.looked(a)
        known = [objects.Object.of(d) for d in o["objects"]]
        mine = next((k for k in known if k.id == o.get("id")), None)
        if o.get("id") and not mine:
            raise ValueError("that object is no longer there")
        out = getattr(self, o["do"])(o, known, mine)
        return {**out, "looked": self.looked}

    def suggest(self, o, known, mine):
        return {"objects": [x.told() for x in track.suggest(self.networks(), self.clip, o["at"], known=known, stop=self.stop)]}

    def shot(self, o, known, mine):
        return {"objects": [x.told() for x in track.throughout(self.networks(), self.clip, o["start"], o["end"], known=known, progress=self.progress, stop=self.stop)]}

    def mark(self, o, known, mine):
        return {"objects": [track.mark(self.networks(), self.clip, o["at"], [tuple(c) for c in o["clicks"]], o["box"], mine, known).told()]}

    def follow(self, o, known, mine):
        return {"objects": [track.follow(self.networks(), self.clip, mine, o["at"], o["start"], o["end"], self.progress, self.stop).told()]}

    def keys(self, o, known, mine):
        return {"keys": mine.keys(o["start"], o["end"], keep=o["keep"] and (o["at"], view.View(**o["keep"])))}

    def picture(self, o, known, mine):
        file = Path(o["file"])
        part = file.with_suffix(".part")
        part.write_bytes(track.picture(self.clip, mine))
        part.replace(file)
        return {}


def main():
    out = os.fdopen(os.dup(1), "w")                         # nothing else gets into the answers
    quiet = os.open(os.devnull, os.O_WRONLY)
    os.dup2(quiet, 1), os.dup2(quiet, 2)
    tasks, stop = queue.Queue(), threading.Event()

    def tell(d):
        print(json.dumps(d, separators=(",", ":")), file=out, flush=True)

    def listen():
        for line in sys.stdin:
            o = json.loads(line)
            if o["do"] == "stop":
                stop.set()
            else:
                stop.clear()
                tasks.put(o)
        os._exit(0)                                         # the server has gone

    threading.Thread(target=listen, daemon=True).start()
    finding = Finding(stop.is_set, lambda done, of: tell({"done": done, "of": of}))
    while True:
        try:
            o = tasks.get(timeout=IDLE)
        except queue.Empty:
            os._exit(0)
        try:
            tell(finding.answer(o))
        except track.Stopped:
            tell({"stopped": True})
        except (ValueError, NotImplementedError) as e:
            tell({"error": str(e)})
        except Exception as e:                              # the page shows it; the next task may do better
            tell({"error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    main()
