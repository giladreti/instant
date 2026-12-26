"""The web UI: look at stitched frames in a 360 viewer and queue exports.

Every picture and every export is made by an `insv` process of its own, so the page can do only what the command line does.
The server listens on 127.0.0.1, checks the Host header, and wants a custom header on every POST, which other sites cannot send.
Clips are named by their number in the list, never by a path from the page.
"""
import collections
import dataclasses
import hashlib
import http.server
import itertools
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from fractions import Fraction
from pathlib import Path

from . import accessory, adjust, enhance, export, lampflicker, parallax, render, sdknet, view

PAGE = Path(__file__).with_name("web.html")
LOCAL = "127.0.0.1", "localhost"
SIZES = 1024, 1920, 2880, 3840, 5760, 7680
VIEWS = "1920x1080", "2560x1440", "3840x2160", "1080x1920", "2160x3840", "1080x1080", "2160x2160"       # of a flat view
PRESETS = "ultrafast", "veryfast", "fast", "medium", "slow"
STEADY = {"flowstate": [], "lock": ["--direction-lock"], "unstabilised": ["--no-flowstate"]}
ENDINGS = {"video": ".mp4", "photo": ".jpg"}
KEPT = 200                                       # preview pictures on disk


def find(target):
    target = Path(target).expanduser().resolve()
    clips = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.suffix.lower() in (".insv", ".insp") and p.is_file())
    if not clips:
        raise ValueError(f"no .insv clip or .insp photo in {target}")
    return clips


def _stop(process):
    """Ends the process and the ffmpeg and workers it started"""
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass


def _spawn(args):
    return subprocess.Popen([sys.executable, "-m", "insv", *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)


def _number(o, key, low, high, default=None):
    v = o.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise ValueError(f"{key} must be a whole number from {low} to {high}")
    return v


def _choice(o, key, values, default):
    v = o.get(key, default)
    if v not in values:
        raise ValueError(f"{key} must be one of {', '.join(map(str, values))}")
    return v


USUAL = "fusion", "denoise", "defringe", "sdk-deflicker"          # on by default; the command line leaves out what a clip cannot have
EXTRA = "cooling-shell", "sdk-colorplus", "sdk-defringe"


def _filters(o):
    """What differs from the defaults, as options of the command line"""
    on = [f"--no-{k}" for k in USUAL if not _choice(o, k, (True, False), True)] + [f"--{k}" for k in EXTRA if _choice(o, k, (True, False), False)]
    if any(k.startswith("--sdk") for k in on):                   # not for --no-sdk-
        sdknet.folder()
    return on


def _enhance(o):
    """Our own enhancement, as options of the command line"""
    style = _choice(o, "enhance", ("", *enhance.STYLES), "")
    strength = _number(o, "enhance-strength", 0, 100, 100)
    return ["--enhance", style, "--enhance-strength", str(strength)] if style and strength else []


def _deflicker(o, clip):
    """Our own deflicker, as an option of the command line. Exports only: it has to read seconds of the clip around a frame first"""
    kind = _choice(o, "deflicker", ("", *lampflicker.CHOICES), "")
    if kind and clip.photo:
        raise ValueError("deflicker is not for photos")
    return ["--deflicker", kind] if kind else []


def _stitch(o, default):
    kind = _choice(o, "stitch", render.STITCH, default)
    if kind.startswith("sdk"):
        sdknet.folder()
    if kind == "parallax":
        parallax.model()
    return kind


def _sliders(o):
    """The colour sliders that are not at 0, as options of the command line"""
    if not isinstance(o, dict):
        raise ValueError("adjust must be an object")
    return [f"--{k}={v}" for k, v in adjust.check(o).items()]


def _accessory(o, clip):
    """What was in front of the lenses, as an option of the command line. auto, the default: what the clip says, if it does"""
    name = _choice(o, "accessory", ("auto", "none", *accessory.TYPES), "auto")
    if name in accessory.TYPES:
        accessory.number(name, clip.camera)
    return ["--accessory", name] if name != "auto" else []


def _view(o, clip):
    """(size, options of the command line) of a flat view: {"size": ..., "panini": ..., "keys": [{"frame": n, "yaw": ...}, ...]}"""
    if not isinstance(o, dict) or not isinstance(o.get("keys"), list) or not 1 <= len(o["keys"]) <= 500:
        raise ValueError("a view needs from 1 to 500 keyframes")
    size, keys = _choice(o, "size", VIEWS, VIEWS[0]), []
    for k in o["keys"]:
        if not isinstance(k, dict):
            raise ValueError("a keyframe must be an object")
        keys.append({"time": float(_number(k, "frame", 0, clip.frames - 1) / Fraction(clip.rate)), **{n: v for n, v in k.items() if n != "frame"}})
    view.path(keys)
    return size, ["--view", "panini" if o.get("panini") is True else "perspective", "--keys", json.dumps(keys)]


def _fits(name, camera):
    try:
        return bool(accessory.number(name, camera))
    except ValueError:
        return False


def _has(find):
    try:
        return bool(find())
    except ValueError:
        return False


class App:
    def __init__(self, target, out):
        self.clips, self.out = find(target), Path(out).expanduser().resolve()
        self.opened, self.lock = {}, threading.Lock()
        self.jobs, self.ids, self.wake = collections.OrderedDict(), itertools.count(1), threading.Condition()
        self.cache = tempfile.TemporaryDirectory(prefix="insv-web-")
        self.showing, self.preview = None, threading.Lock()
        threading.Thread(target=self._work, daemon=True).start()

    # --- clips -------------------------------------------------------------------------------------------------------
    def clip(self, n):
        with self.lock:
            if n not in self.opened:
                self.opened[n] = render.Clip.open(self.clips[n])
            return self.opened[n]

    def about(self, n):
        c = self.clip(n)
        return {"name": c.path.name, "camera": c.camera, "lens": list(c.size), "rate": c.rate, "frames": c.frames, "bits": 10 if c.ten_bit else 8, "photo": c.photo,
                "firmware": c.meta.get("fw_version", ""), "noted": accessory.noted(c), "accessories": [k for k in accessory.TYPES if _fits(k, c.camera)]}

    def listing(self):
        return {"clips": [{"id": i, "name": p.name, "folder": p.parent.name, "mb": round(p.stat().st_size / 1e6)} for i, p in enumerate(self.clips)],
                "out": str(self.out), "sizes": SIZES, "presets": PRESETS, "views": VIEWS, "modes": {k: dataclasses.asdict(v) for k, v in view.MODES.items()}, "farthest": view.FARTHEST, "sliders": adjust.SLIDERS, "sdk": _has(sdknet.folder), "parallax": _has(parallax.model)}

    # --- preview ----------------------------------------------------------------------------------------------------
    def picture(self, n, frame, width, stitch, steady, look=()):
        """Path of the stitched frame as PNG. look: more options of the command line. A newer request ends the one before."""
        c = self.clip(n)
        if not 0 <= frame < c.frames:
            raise ValueError(f"the clip has {c.frames} frames")
        d = Path(self.cache.name) / hashlib.sha256(repr((n, width, stitch, steady, look)).encode()).hexdigest()[:16]
        file = d / f"{frame}.png"
        if file.exists():
            os.utime(file)
            return file
        args = ["frames", str(c.path), str(d), "--size", f"{width}x{width // 2}", "--start", str(frame), "--stitch", stitch, *STEADY[steady], *look]
        with self.lock:
            if self.showing:
                _stop(self.showing)
            p = self.showing = _spawn(args)
        errors = p.stderr.read()
        code = p.wait()
        with self.lock:
            if self.showing is p:
                self.showing = None
        if code:
            file.unlink(missing_ok=True)
            if code < 0:
                raise InterruptedError
            raise RuntimeError(errors.strip()[-400:] or "ffmpeg failed")
        old = sorted(Path(self.cache.name).glob("*/*.png"), key=lambda p: p.stat().st_mtime)
        for p in old[:-KEPT]:
            p.unlink(missing_ok=True)
        return file

    # --- exports ----------------------------------------------------------------------------------------------------
    def add(self, o):
        n = _number(o, "clip", 0, len(self.clips) - 1)
        c = self.clip(n)
        kind = "photo" if c.photo else _choice(o, "kind", ("video", "frames"), "video")
        width = _choice(o, "width", SIZES, 5760)
        start = _number(o, "start", 0, c.frames - 1, 0)
        count = _number(o, "count", 1, c.frames - start, c.frames - start)
        stitch = _stitch(o, "optflow")
        steady = _choice(o, "steady", tuple(STEADY), "flowstate")
        look = _sliders(o.get("adjust", {}))
        adjusted, front = bool(look), [*_accessory(o, c), *_filters(o), *_deflicker(o, c)]
        ours = _enhance(o)
        size, flat = _view(o["view"], c) if o.get("view") else (f"{width}x{width // 2}", [])
        look += flat
        args = ["--size", size, "--start", str(start), "--count", str(count), "--stitch", stitch, *STEADY[steady], *front, *ours, *look]
        name = f"{c.path.stem}_{size if flat else width}_{stitch}{'' if steady == 'flowstate' else '_' + steady}{''.join('_' + x.lstrip('-') for x in front if x != '--accessory')}{'_' + '-'.join(ours[1::2]) if ours else ''}{'_adjusted' if adjusted else ''}{'_view' if flat else ''}_{start}-{start + count - 1}"
        if kind == "photo":
            args = ["--size", size, "--stitch", stitch, *(["--no-flowstate"] if steady == "unstabilised" else []), *front, *ours, *look]
            name = name.rsplit("_", 1)[0]
        if kind == "video":
            args += ["--codec", _choice(o, "codec", ("libx264", "libx265"), "libx264"), "--sound", _choice(o, "sound", export.SOUND, "sdk"), "--progress"]
            own = ["--crf", str(_number(o, "crf", 0, 51, 18)), "--preset", _choice(o, "preset", PRESETS, "fast")]
            if _choice(o, "encoder", ("sdk", "own"), "sdk") == "own":
                args += own
            if _choice(o, "ten", (True, False), False):
                args.append("--10bit")
        with self.wake:
            taken, end = {j["path"] for j in self.jobs.values()}, ENDINGS.get(kind, "")
            path, i = self.out / f"{name}{end}", 1
            while path in taken or path.exists():
                i += 1
                path = self.out / f"{name}_{i}{end}"
            job = {"id": next(self.ids), "kind": kind, "path": path, "state": "waiting", "done": 0, "count": count, "start": start, "error": "", "process": None,
                   "args": [kind, str(c.path), str(path), *args]}
            self.jobs[job["id"]] = job
            self.wake.notify()
        return self.show(job)

    def show(self, j):
        done = j["done"]
        if j["kind"] == "frames" and j["state"] == "running" and j["path"].is_dir():
            done = sum(1 for _ in j["path"].glob("*.png"))
        return {"id": j["id"], "kind": j["kind"], "name": j["path"].name, "state": j["state"], "done": done, "count": j["count"], "error": j["error"]}

    def cancel(self, n):
        with self.wake:
            j = self.jobs[n]
            if j["state"] == "waiting":
                j["state"] = "cancelled"
            elif j["state"] == "running":
                j["state"] = "cancelled"
                if j["process"]:
                    _stop(j["process"])

    def _work(self):
        while True:
            with self.wake:
                while not (j := next((j for j in self.jobs.values() if j["state"] == "waiting"), None)):
                    self.wake.wait()
                j["state"] = "running"
                self.out.mkdir(parents=True, exist_ok=True)
                p = j["process"] = _spawn(j["args"])
            tail = collections.deque(maxlen=8)
            for line in p.stderr:
                if m := re.fullmatch(r"frame (\d+)", line.strip()):
                    j["done"] = int(m[1])
                elif line.strip():
                    tail.append(line.strip())
            code = p.wait()
            with self.wake:
                j["process"] = None
                if j["state"] == "running":
                    j["state"], j["error"] = ("done", "") if code == 0 else ("failed", " ".join(tail)[-400:] or f"stopped with status {code}")
                if j["state"] == "done":
                    j["done"] = j["count"]
                elif j["kind"] == "video":
                    j["path"].unlink(missing_ok=True)              # half a video is of no use

    def close(self):
        with self.wake:
            for j in self.jobs.values():
                if j["process"]:
                    j["state"] = "cancelled"
                    _stop(j["process"])
                    if j["kind"] == "video":
                        j["path"].unlink(missing_ok=True)
        with self.lock:
            if self.showing:
                _stop(self.showing)
        self.cache.cleanup()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    app: App

    def log_message(self, *a):
        pass

    def reply(self, body, kind="application/json", code=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def file(self, path, kind):
        """The export, with byte ranges so that a browser can seek in it"""
        size = path.stat().st_size
        a, b, code = 0, size - 1, 200
        if m := re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")):
            a, b, code = int(m[1]), min(int(m[2] or size - 1), size - 1), 206
            if a > b:
                return self.reply({"error": "no such range"}, code=416)
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left and (data := f.read(min(1 << 20, left))):
                self.wfile.write(data)
                left -= len(data)

    def handle_one(self, act):
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL:
            self.close_connection = True
            return self.reply({"error": "wrong host"}, code=403)
        try:
            act()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except InterruptedError:
            self.reply({"error": "replaced by a newer request"}, code=409)
        except (KeyError, IndexError):
            self.reply({"error": "not found"}, code=404)
        except (ValueError, NotImplementedError) as e:
            self.reply({"error": str(e)}, code=400)
        except Exception as e:                             # the page shows it; the server goes on
            self.reply({"error": f"{type(e).__name__}: {e}"}, code=500)

    def do_GET(self):
        self.handle_one(self.get)

    def do_POST(self):
        self.handle_one(self.post)

    def get(self):
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        parts = url.path.strip("/").split("/")
        app = self.app
        if url.path == "/":
            return self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
        if parts == ["api", "clips"]:
            return self.reply(app.listing())
        if parts[:2] == ["api", "clip"] and len(parts) == 3:
            return self.reply(app.about(self.index(parts[2])))
        if parts[:2] == ["api", "frame"] and len(parts) == 3:
            o = {"width": int(q.get("width", 1920)), "stitch": q.get("stitch", "template")}
            n = self.index(parts[2])
            f = app.picture(n, int(q.get("n", 0)), _choice(o, "width", SIZES, 1920), _stitch(o, "template"), _choice(q, "steady", tuple(STEADY), "flowstate"),
                            [*_accessory(q, app.clip(n)), *_sliders({k: int(q[k]) for k in adjust.SLIDERS if k in q}), *_filters({k: q[k] == "1" for k in USUAL + EXTRA if k in q}),
                             *_enhance({k: int(v) if k == "enhance-strength" else v for k, v in q.items()})])
            return self.reply(f.read_bytes(), "image/png")
        if parts == ["api", "jobs"]:
            return self.reply([app.show(j) for j in list(app.jobs.values())])
        if parts[:2] == ["api", "file"] and len(parts) == 3:
            j = app.jobs[int(parts[2])]
            if j["kind"] in ENDINGS and j["state"] == "done":
                return self.file(j["path"], "image/jpeg" if j["kind"] == "photo" else "video/mp4")
        raise KeyError

    def index(self, text):
        n = int(text)
        if not 0 <= n < len(self.app.clips):
            raise KeyError
        return n

    def post(self):
        n = int(self.headers.get("Content-Length") or 0)
        if self.headers.get("X-Insv") != "1" or n > 65536:
            self.close_connection = True
            return self.reply({"error": "refused"}, code=403)
        o = json.loads(self.rfile.read(n) or "{}")
        if not isinstance(o, dict):
            raise ValueError("expected an object")
        if self.path == "/api/jobs":
            return self.reply(self.app.add(o))
        if m := re.fullmatch(r"/api/jobs/(\d+)/cancel", self.path):
            self.app.cancel(int(m[1]))
            return self.reply({})
        raise KeyError


def server(target, out, port=8360):
    app = App(target, out)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("Handler", (Handler,), {"app": app}))
    s.daemon_threads = True
    return s, app


def serve(target, out, port=8360):
    s, app = server(target, out, port)
    print(f"http://127.0.0.1:{s.server_address[1]}/  ({len(app.clips)} clips, exports go to {app.out}; Ctrl-C ends it)", flush=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)          # `kill` ends exports too, like Ctrl-C
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        s.server_close()
        app.close()
