"""The 360 player in a real browser: what it shows is where it belongs, it asks nobody else for anything, and opened as a file it takes the video that is chosen"""
import base64, http.client, io, re, subprocess
from pathlib import Path
import threading
import numpy as np, pytest
from PIL import Image
import browser
from instant import cli, player

BANDS = {(0, 0): (220, 40, 40), (90, 0): (40, 200, 40), (180, 0): (50, 60, 230), (-90, 0): (230, 220, 30), (0, 80): (30, 210, 220), (0, -80): (220, 40, 210)}     # by yaw and pitch

def ball(w=512):
    x, y = (np.arange(w) + .5) / w * 360 - 180, 90 - (np.arange(w // 2) + .5) / w * 360; a = np.empty((w // 2, w, 3), np.uint8)
    for (yaw, pitch), c in BANDS.items():
        if not pitch: a[:, abs((x - yaw + 180) % 360 - 180) <= 45] = c
    a[y > 50] = BANDS[0, 80]; a[y < -50] = BANDS[0, -80]; return a

@pytest.fixture(scope="module")
def film(tmp_path_factory):
    out = tmp_path_factory.mktemp("film") / "my film #1 & <b>.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "512x256", "-r", "10", "-i", "-", "-vf", "scale=out_color_matrix=bt709,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:v", "libx264", str(out)], input=ball().tobytes() * 30, check=True)
    return out

def test_page(film, tmp_path):
    page = player.make(film); text = page.read_text(); assert page.name == "my film #1 & <b>.html" and not re.search(r"(src|href)=.?(https?:)?//|https?://", text)
    assert player.make(film) == page                                                   # its own page may be replaced
    (film.parent / "other.html").write_text("mine")
    with pytest.raises(ValueError, match="something else"): player.make(film, film.parent / "other.html")
    with pytest.raises(ValueError, match="folder"): player.make(film, tmp_path / "x.html")
    flat = tmp_path / "flat.mp4"; subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x180:d=0.2", str(flat)], check=True)
    with pytest.raises(ValueError, match="320x180"): player.make(flat)
    with pytest.raises(SystemExit): cli.main(["player", str(page)])

@pytest.fixture
def served(film):
    s, url = player.server(player.make(film), film); threading.Thread(target=s.serve_forever, daemon=True).start(); yield s, url; s.shutdown(); s.server_close()

def test_server(served, film):
    s, url = served; path = url.split(str(s.server_port))[1]; name = path[:-5] + ".mp4"; data = film.read_bytes()
    def get(p, **h):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port); c.request("GET", p, headers=h); r = c.getresponse(); return r.status, r.read()
    assert get(name) == (200, data) and get(name, Range="bytes=5-9") == (206, data[5:10]) and get(name, Range="bytes=-4") == (206, data[-4:]) and get(name, Range=f"bytes={len(data)}-")[0] == 416
    assert get("/other.html")[0] == get("/../etc/passwd")[0] == get(name, Host="evil.example")[0] == 404

def middle(b): return np.asarray(Image.open(io.BytesIO(base64.b64decode(b.call("Page.captureScreenshot", format="png")["data"]))).convert("RGB"))[290:310, 390:410].reshape(-1, 3).mean(0)

needs_chrome = pytest.mark.skipif(not browser.CHROME, reason="no Chrome")

@needs_chrome
def test_shows_the_sphere(served):
    with browser.Browser(served[1], (800, 600)) as b:
        b.wait("ready&&!video.paused")
        for (y, p), c in BANDS.items():
            b.js(f"yaw={np.radians(y)},pitch={np.radians(p)},new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"); assert abs(middle(b) - c).max() < 25, (y, p)
        b.js("(yaw=pitch=0)"); b.drag((400, 300), (200, 300)); assert b.js("yaw") > .3                    # the picture goes with the mouse
        b.drag((400, 200), (400, 300)); assert b.js("pitch") > .1
        b.js("(yaw=0,pitch=-Math.PI/2,fov=150)"); assert abs(middle(b) - BANDS[0, -80]).max() < 25                    # a small world
        b.key("r"); assert b.js("[yaw,pitch,fov].join()") == "0,0,75"
        b.key(" "); assert b.js("video.paused"); assert not b.errors and all(u.startswith((served[1].rsplit("/", 1)[0], "data:")) for u in b.requests)

@needs_chrome
def test_opened_as_a_file(film):
    with browser.Browser(player.make(film).as_uri(), (800, 600)) as b:
        b.wait("$('ask').classList.contains('on')"); assert "Choose my film" in b.js("$('why').textContent")
        node = b.call("DOM.querySelector", nodeId=b.call("DOM.getDocument")["root"]["nodeId"], selector="#file")["nodeId"]
        b.call("DOM.setFileInputFiles", files=[str(film)], nodeId=node); b.wait("ready&&!$('ask').classList.contains('on')"); assert abs(middle(b) - BANDS[0, 0]).max() < 25
        assert not b.errors and all(u.startswith(("file:", "blob:", "data:")) for u in b.requests)
