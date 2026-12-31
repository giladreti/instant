"""An export ends whatever happens: pipes nobody opens, parts that stand still, and steps in Python (tap.Tap) between ffmpeg's own"""
import multiprocessing, os, shutil, signal, subprocess, sys, threading, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pytest
from instant import render, tap, watch
SIDE = 32

@pytest.fixture(autouse=True)
def soon(monkeypatch): monkeypatch.setattr(watch, "LIMIT", 5)

def within(seconds, work):
    """Fails, and does not wait, if it takes longer"""
    out = []; t = threading.Thread(target=lambda: out.append(work()), daemon=True); t.start(); t.join(seconds); assert not t.is_alive(), "it hangs"; return out[0]

def pipe(d, name="p"): os.mkfifo(d / name); return render._Pipe(d / name)

def test_dead_before_it_reads(tmp_path):
    f = pipe(tmp_path); p = subprocess.Popen(["false"]); w = watch.Watch(p, [f])
    def feed():
        for _ in range(200): f.put(b"x")
        f.join(); return w.close()
    assert within(4, feed) is None

def test_stands_still(tmp_path, monkeypatch):
    monkeypatch.setattr(watch, "LIMIT", .5); f = pipe(tmp_path); p = subprocess.Popen(["sleep", "60"]); w = watch.Watch(p, [f])
    assert within(4, p.wait) and "has not read or written" in str(within(4, w.close))

def export(d, count, functions, limit=20):
    """A clip and a table go in, and through a tap for each function: half of the picture before, half of what the function gives. No GPU"""
    os.mkfifo(d / "table"); c = tap.CLOCK; taps = []; flat = "scale={0}:{0},format=gray".format(SIDE)
    g = [f"[0:v]trim=end_frame={count},{c},{flat}[clip]", f"[1:v]{c},{flat}[table]", "[clip][table]blend=all_expr=A,format=gray[s0]"]
    for k, function in enumerate(functions):
        t = tap.Tap(d / f"tap{k}", function, (SIDE, SIDE), (SIDE, SIDE), "gray"); taps.append(t); a, b = t.graph(2 + k, f"b{k}", f"c{k}")
        g += [f"[s{k}]split[a{k}][b{k}]", a.replace("hwdownload,", ""), b.replace("hwupload", "format=gray"), f"[a{k}][c{k}]blend=all_expr=(A+B)/2,format=gray[s{k + 1}]"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={SIDE}x{SIDE}", "-frames:v", str(count + 9), "-c:v", "libx264", d / "clip.mp4"], check=True)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", d / "clip.mp4", *render._raw(d / "table", (SIDE, SIDE)), *(x for t in taps for x in t.input()), "-filter_complex", ";".join(g),
                          *(x for t in taps for x in t.output()), "-map", f"[s{len(taps)}]", "-fps_mode", "passthrough", "-f", "rawvideo", d / "out"])
    for t in taps: t.follow(p, render._Pipe, count)
    f = render._Pipe(d / "table"); w = watch.Watch(p, [f, *(t.pipe for t in taps)])
    def feed():
        for _ in range(count): f.put(np.zeros((SIDE, SIDE), "<f4").tobytes())
        f.put(None); code = p.wait(); return code, w.close() or next((t.error for t in taps if t.error), None)
    try: return within(limit, feed)
    finally:
        p.kill()
        for t in taps: t.close()

@pytest.mark.parametrize("slow", (0, .01))
@pytest.mark.parametrize("many", (1, 2, 3))
def test_taps(many, slow, tmp_path):
    seen = [[] for _ in range(many)]
    def function(k): return lambda a: (seen[k].append(a[..., 0].astype(int)), time.sleep(slow), np.full((SIDE, SIDE), .2 * (k + 1)))[2]
    assert export(tmp_path, 100, [function(k) for k in range(many)]) == (0, None)
    out = np.fromfile(tmp_path / "out", np.uint8).reshape(-1, SIDE, SIDE).astype(int); assert len(out) == 100 and all(len(s) == 100 for s in seen)
    after = [*(np.stack(s) for s in seen[1:]), out]                      # every frame meets its own answer
    for k in range(many): assert abs(after[k] - (np.stack(seen[k]) + 51 * (k + 1)) / 2).max() <= 2

def test_function_fails(tmp_path):
    n = []
    def function(a):
        n.append(1)
        if len(n) == 5: raise ValueError("it broke")
        return a[..., 0] / 255
    code, error = export(tmp_path, 100, [function]); assert code and str(error) == "it broke"

def test_network_stalls(tmp_path, monkeypatch):
    """A network's process that is frozen, as Tap meets it: it is ended and the export says so"""
    monkeypatch.setattr(watch, "IDLE", .6); p = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE); n = []
    def function(a):
        n.append(1)
        if len(n) == 5: p.send_signal(signal.SIGSTOP)
        with watch.answering(p): p.stdin.write(a.tobytes()); p.stdin.flush(); data = p.stdout.read(SIDE * SIDE)
        if not data: raise ValueError("the network stopped")
        return np.frombuffer(data, "u1") / 255
    code, error = export(tmp_path, 100, [function]); assert code and str(error) == "the network stopped" and len(n) == 5

def test_busy_process_may_take_long(monkeypatch):
    monkeypatch.setattr(watch, "IDLE", .4); p = subprocess.Popen([sys.executable, "-c", "import time\nwhile time.process_time() < 1.5: pass\nprint('ok')"], stdout=subprocess.PIPE)
    with watch.answering(p): assert p.stdout.read() == b"ok\n"

def test_frozen_worker():
    """All the work is done, and one of the workers does not end by itself"""
    def work():
        with ProcessPoolExecutor(3, mp_context=multiprocessing.get_context("fork")) as pool:
            assert list(pool.map(abs, range(9))) == list(range(9)); os.kill(next(iter(pool._processes)), signal.SIGSTOP); watch.end(pool)
        return True
    assert within(5, work)

def big(n): return bytes(30_000_000)

def test_workers_ended_in_the_middle_of_an_answer():
    def work():
        for i in range(8):
            with ProcessPoolExecutor(3, mp_context=multiprocessing.get_context("fork")) as pool:
                jobs = [pool.submit(big, n) for n in range(30)]; jobs[0].result(); time.sleep(.003 * i); watch.end(pool)
        return True
    assert within(20, work)


def locks(pid):
    """How many of the locks that hold the computer awake belong to this process"""
    held = [w for l in subprocess.run(["systemd-inhibit", "--list", "--no-legend"], capture_output=True, text=True).stdout.splitlines() if "instant" in l for w in l.split() if w.isdigit()]
    return sum(f"--pid={pid}\0" in Path(f"/proc/{h}/cmdline").read_text() for h in set(held) if Path(f"/proc/{h}/cmdline").exists())


@pytest.mark.skipif(not shutil.which("systemd-inhibit") or subprocess.run(["systemd-inhibit", "--list"], capture_output=True).returncode, reason="no systemd")
def test_keeps_the_computer_awake():
    def until(pid, n):
        for _ in range(60):
            if locks(pid) == n: return True
            time.sleep(.1)
    with watch.awake(print): assert until(os.getpid(), 1)
    assert until(os.getpid(), 0)
    p = subprocess.Popen([sys.executable, "-c", "import time; from instant import watch\nwith watch.awake(print): print(1, flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
    p.stdout.readline(); assert until(p.pid, 1)
    p.kill(); p.wait(); assert until(p.pid, 0)                            # also when it was killed


def test_tells_when_the_computer_slept(monkeypatch):
    said, slept = [], iter([10., 10., 10., 500.])
    monkeypatch.setattr(watch.system, "slept", lambda: next(slept)); monkeypatch.setattr(watch.system.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    with watch.awake(said.append): pass
    assert not said
    with watch.awake(said.append): pass
    assert "slept" in said[0]
