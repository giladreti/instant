"""Serves the film's page, its data and three.js on this computer only, and takes the pictures the page makes.
FILM_DATA, FILM_THREE and FILM_OUT say where the three folders are, FILM_PORT the port."""
import http.server
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOTS = {"data": Path(os.environ.get("FILM_DATA", HERE / "data")), "three": Path(os.environ.get("FILM_THREE", HERE / "three")),
         "fonts": Path(os.environ.get("FILM_FONTS", "/usr/share/fonts/opentype/inter")), "page": HERE / "page"}
OUT = Path(os.environ.get("FILM_OUT", HERE / "out"))


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def translate_path(self, path):
        first, _, rest = path.split("?")[0].lstrip("/").partition("/")
        root = ROOTS.get(first)
        there = (root / rest).resolve() if root else HERE / "none"
        return str(there if root and there.is_relative_to(root.resolve()) else HERE / "none")

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_POST(self):
        body, name = self.rfile.read(int(self.headers["Content-Length"])), os.path.basename(self.path.split("?")[0])
        if name == "log":
            with open(OUT / f"log_{os.path.basename(self.path.split('=')[-1])}", "ab") as f:
                f.write(body + b"\n")
        else:
            (OUT / f"{name}.part").write_bytes(body)
            os.replace(OUT / f"{name}.part", OUT / name)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


OUT.mkdir(parents=True, exist_ok=True)
http.server.ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FILM_PORT", 8179))), Handler).serve_forever()
