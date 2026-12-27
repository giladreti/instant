"""A page that plays a 360 video as a sphere, beside the video, see docs/small-tools.md. It loads nothing but that video."""
import html
import http.server
import json
import re
import subprocess
import threading
import webbrowser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

PAGE = Path(__file__).with_name("player.html")


def make(video, out=None):
    """Writes NAME.html beside NAME.mp4, or `out` in the same folder; gives its path"""
    video = Path(video)
    said = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", str(video)], capture_output=True, text=True)
    s = (json.loads(said.stdout or "{}").get("streams") or [{}])[0]
    if not s:
        raise ValueError(f"{video} is not a video")
    if s["width"] != 2 * s["height"]:
        raise ValueError(f"{video.name} is {s['width']}x{s['height']}: only the whole sphere, twice as wide as high, can be played as one. instant video makes it without --view")
    out = Path(out) if out else video.with_suffix(".html")
    if out.resolve().parent != video.resolve().parent:
        raise ValueError("the page has to be in the folder of its video")
    if out.exists() and "<!-- instant player -->" not in out.read_text(errors="replace"):
        raise ValueError(f"{out} is there already and is something else")
    out.write_text(page(video.name))
    return out


def page(name):
    """The page for a video of this name in the same place"""
    text = {"__TITLE__": html.escape(Path(name).stem), "__NAME__": json.dumps(name).replace("<", "\\u003c")}
    return re.sub("__TITLE__|__NAME__", lambda m: text[m[0]], PAGE.read_text()) + "<!-- instant player -->\n"


def server(page, video, port=0):
    """An HTTP server for this page and this video alone, for this computer alone"""
    files = {f"/{p.name}": p for p in (Path(page), Path(video))}

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_GET(self):
            file = files.get(unquote(urlsplit(self.path).path))
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost") or not file:
                return self.send_error(404)
            size = file.stat().st_size
            a, b = 0, size - 1
            part = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if part and any(part.groups()):
                a, b = (int(part[1]), min(b, int(part[2] or b))) if part[1] else (max(0, size - int(part[2])), b)
                if a > b:
                    return self.send_error(416)
            else:
                part = None
            self.send_response(206 if part else 200)
            if part:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            self.send_header("Content-Type", "text/html; charset=utf-8" if file.suffix == ".html" else "video/mp4")
            self.end_headers()
            try:
                with open(file, "rb") as f:
                    f.seek(a)
                    left = b - a + 1
                    while left and (data := f.read(min(left, 1 << 18))):
                        self.wfile.write(data)
                        left -= len(data)
            except (BrokenPipeError, ConnectionResetError):      # the browser has enough
                self.close_connection = True

    s = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    s.daemon_threads = True
    return s, f"http://127.0.0.1:{s.server_port}/{quote(Path(page).name)}"


def play(page, video):
    """Shows it in the browser until Ctrl-C"""
    s, url = server(page, video)
    print(f"{url}   (Ctrl-C ends it)", flush=True)
    threading.Timer(.3, webbrowser.open, [url]).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        s.server_close()
