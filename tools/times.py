#!/usr/bin/env python
"""Where the time of an export goes: tools/times.py video CLIP OUT [options of instant]. Wall and processor milliseconds a frame of the steps in
Python, processor and GPU time of every process, and when the first frames came. Steps contain others, so the lines do not add up."""
import atexit, collections, glob, os, re, sys, threading, time
from pathlib import Path
T0 = time.perf_counter()
import numpy as np
from instant import blockdenoise, blockflow, cli, export, fdsflow, fusion, optflow, render

STEPS = {render: "_start _read_planes export_kernels", render.Template: "merge", render._Pipe: "put", optflow.Seam: "frame _strips _flows",
         optflow: "lens_strip picture_strip balance smooth trim motion follow close_ring shift _trim valid", fdsflow.Flow: "__call__ _remember _still",
         fdsflow: "_search _densify _tensor _median _coarser_rows", fusion.Fusion: "frame", fusion.Gains: "__call__", blockdenoise: "plan packed _weights settings",
         blockflow: "pyramid flow _search _finer _global _tiles", export: "sound"}
WORK = "_tables _geometry _finish"                    # these run in the workers
done, lock = collections.defaultdict(lambda: [0, 0., 0.]), threading.Lock()
marks, folder = {}, f"/dev/shm/instant-times-{os.getpid()}"


def timed(name, f):
    def g(*a, **k):
        w, c = time.perf_counter(), time.thread_time()
        try:
            return f(*a, **k)
        finally:
            w, c = time.perf_counter() - w, time.thread_time() - c
            with lock:
                d = done[name]
                d[0] += 1; d[1] += w; d[2] += c
    g.__name__, g.__qualname__, g.__module__ = getattr(f, "__name__", name), getattr(f, "__qualname__", name), getattr(f, "__module__", None)
    return g


def in_worker(name, f):
    def g(*a, **k):
        w, c = time.perf_counter(), time.thread_time()
        r = f(*a, **k)
        with open(f"{folder}/{os.getpid()}", "a") as o:
            print("worker " + name, time.perf_counter() - w, time.thread_time() - c, file=o)
        return r
    g.__name__, g.__qualname__, g.__module__ = name, name, "instant.render"          # pickled by name
    return g


def waiting(name, f):
    """A generator: the time until it gives the next"""
    def g(*a, **k):
        it = f(*a, **k)
        step = timed(name, lambda: next(it, it))
        try:
            while (x := step()) is not it:
                marks.setdefault("first " + name, time.perf_counter() - T0)
                yield x
        finally:
            it.close()
    return g


def watch_processes():
    """The last known processor time of every descendant, and what it used of the GPU's engines, seconds"""
    seen, me, tick = {}, os.getpid(), os.sysconf("SC_CLK_TCK")
    while True:
        parents = {}
        for p in glob.glob("/proc/[0-9]*/stat"):
            try: s = open(p).read()
            except OSError: continue
            head, rest = s.rsplit(")", 1); pid = int(head.split()[0]); r = rest.split()
            parents[pid] = int(r[1]), head.split("(", 1)[1], (int(r[11]) + int(r[12])) / tick
        for pid, (up, name, cpu) in parents.items():
            q = pid
            while q in parents and q != me: q = parents[q][0]
            if q != me or name == "tail": continue
            use, clients = collections.Counter(), set()
            if name == "ffmpeg":
                for f in glob.glob(f"/proc/{pid}/fdinfo/*"):
                    try: t = open(f).read()
                    except OSError: continue
                    c = re.search(r"drm-client-id:\s*(\d+)", t)
                    if c and c[1] not in clients:
                        clients.add(c[1])
                        for e, ns in re.findall(r"drm-engine-([\w-]+):\s*(\d+) ns", t): use[e] += int(ns) / 1e9
            if pid not in seen: seen[pid] = [name, "", {}, 0.]
            s = seen[pid]
            s[3], s[2] = cpu, dict(use) or s[2]
            if name == "ffmpeg" and not s[1]:
                try: line = open(f"/proc/{pid}/cmdline").read()
                except OSError: continue
                s[1] = "decode" if "vstack" in line else "second" if "average" in line and "libx26" in line or "-c:v" in line and "kernel=stitch" not in line else "stitch" if "kernel=stitch" in line else "sound"
        watch_processes.seen = seen
        time.sleep(.05)


def main():
    os.mkdir(folder)
    for owner, names in STEPS.items():
        for n in names.split():
            if hasattr(owner, n): setattr(owner, n, timed(f"{getattr(owner, '__name__', owner).split('.')[-1]}.{n}", getattr(owner, n)))
    for n in WORK.split(): setattr(render, n, in_worker(n, getattr(render, n)))
    render._decoded = waiting("wait for decoded", render._decoded)
    from instant import detour
    detour.Run._pictures = waiting("wait for half picture", detour.Run._pictures)
    for n in ("settle", "opened"): setattr(cli, n, timed("cli." + n, getattr(cli, n)))
    put, first = render._Pipe.put, time.perf_counter() - T0
    marks["imported"] = first
    out, count = Path(sys.argv[3]), int(sys.argv[sys.argv.index("--count") + 1])
    threading.Thread(target=watch_processes, daemon=True).start()
    before = time.process_time()
    try:
        cli.main(sys.argv[1:])
    finally:
        wall = time.perf_counter() - T0
        for f in glob.glob(folder + "/*"):
            for l in open(f):
                n, w, c = l.rsplit(" ", 2); d = done[n]; d[0] += 1; d[1] += float(w); d[2] += float(c)
            os.unlink(f)
        os.rmdir(folder)
        load = os.getloadavg()[0]
        print(f"whole {wall:.2f} s, {count} frames, load {load:.1f}; " + ", ".join(f"{k} {v:.2f}" for k, v in marks.items()))
        print(f"{'instant itself':34}{'':22}{(time.process_time() - before) * 1000 / count:9.1f} cpu")
        for pid, (name, what, gpu, cpu) in watch_processes.seen.items():
            if cpu > .1: print(f"{name + ' ' + what:34}{'':22}{cpu * 1000 / count:9.1f} cpu  " + " ".join(f"{k} {v * 1000 / count:.1f}" for k, v in gpu.items() if v))
        print(f"{'step':34}{'calls':>8}{'wall ms/f':>14}{'cpu ms/f':>9}")
        for n, (k, w, c) in sorted(done.items(), key=lambda x: -x[1][1]): print(f"{n:34}{k:8}{w * 1000 / count:14.1f}{c * 1000 / count:9.1f}")


if __name__ == "__main__":
    main()
