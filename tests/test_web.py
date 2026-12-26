"""The web server, without rendering"""
import http.client
import json
import threading
import time
from pathlib import Path
import pytest
from insv import render, sdknet, web
from insv.photo import Photo

@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "a.insv").write_bytes(b"x")
    clip = render.Clip(tmp_path / "a.insv", {}, "X4", (2880, 2880), "30/1", True, "yuvj420p", 100, 0, 0, 0)
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, p: clip))
    # stands in for `insv video`: reports frames and writes the file, or waits for ever when asked for frame 7
    monkeypatch.setattr(web, "_spawn", lambda args: web.subprocess.Popen(
        ["sh", "-c", '[ "$2" = 7 ] && sleep 60; echo frame 3 >&2; printf 0123456789 > "$1"', "sh", args[2], args[args.index("--start") + 1]],
        stderr=web.subprocess.PIPE, text=True, start_new_session=True))
    s, app = web.server(tmp_path, tmp_path / "out", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    def ask(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, headers); r = c.getresponse(); data = r.read(); c.close()
        return r.status, data
    yield ask
    s.shutdown(); s.server_close(); app.close()

def wait(ask, state):
    for _ in range(100):
        j = json.loads(ask("GET", "/api/jobs")[1])[-1]
        if j["state"] == state: return j
        time.sleep(.05)
    raise AssertionError(j)

def test_only_this_page(site):
    assert site("GET", "/api/clips", Host="evil.example")[0] == 403
    assert site("POST", "/api/jobs", {"clip": 0})[0] == 403
    assert site("GET", "/api/clip/1")[0] == 404
    assert site("GET", "/api/clip/-1")[0] == 404
    assert site("GET", "/../pyproject.toml")[0] == 404

@pytest.mark.parametrize("bad", [{"clip": 5}, {"clip": 0, "start": 100}, {"clip": 0, "count": 101}, {"clip": 0, "width": 123}, {"clip": 0, "stitch": "--x"}, {"clip": 0, "crf": "1"}, {"clip": 0, "adjust": {"exposure": 101}}, {"clip": 0, "adjust": {"--out": 1}}, {"clip": 0, "adjust": [1]}, {"clip": 0, "sdk-defringe": "yes"}, {"clip": 0, "enhance": "loud"}, {"clip": 0, "enhance": "vivid", "enhance-strength": 101}, []])
def test_bad_exports(site, bad): assert site("POST", "/api/jobs", bad, **{"X-Insv": "1"})[0] == 400

def test_export(site):
    assert site("POST", "/api/jobs", {"clip": 0, "start": 1, "count": 9}, **{"X-Insv": "1"})[0] == 200
    j = wait(site, "done"); assert j["done"] == 9
    assert site("GET", "/api/file/1") == (200, b"0123456789")
    assert site("GET", "/api/file/1", Range="bytes=2-4") == (206, b"234")

def test_stitch_options(site):
    assert site("POST", "/api/jobs", {"clip": 0, "count": 2, "stitch": "dynamic", "fusion": False}, **{"X-Insv": "1"})[0] == 200
    assert "_dynamic_no-fusion_0-1" in str(wait(site, "done"))
    assert site("POST", "/api/jobs", {"clip": 0, "fusion": "yes"}, **{"X-Insv": "1"})[0] == 400

def test_parallax_needs_its_network(site, monkeypatch):
    monkeypatch.delenv("INSV_PARALLAX", raising=False)
    assert site("POST", "/api/jobs", {"clip": 0, "stitch": "parallax"}, **{"X-Insv": "1"})[0] == 400
    assert json.loads(site("GET", "/api/clips")[1])["parallax"] is False
    monkeypatch.setattr(web.parallax, "model", lambda: "x")
    assert site("POST", "/api/jobs", {"clip": 0, "stitch": "parallax"}, **{"X-Insv": "1"})[0] == 200
    assert json.loads(site("GET", "/api/clips")[1])["parallax"] is True

def test_encoder_options(site, monkeypatch):
    seen = []; spawn = web._spawn; monkeypatch.setattr(web, "_spawn", lambda args: seen.append(args) or spawn(args))
    site("POST", "/api/jobs", {"clip": 0}, **{"X-Insv": "1"}); wait(site, "done")
    assert "--crf" not in seen[0] and "--preset" not in seen[0] and seen[0][seen[0].index("--sound") + 1] == "sdk"
    site("POST", "/api/jobs", {"clip": 0, "encoder": "own", "crf": 20, "sound": "copy", "ten": True}, **{"X-Insv": "1"})
    while len(seen) < 2: time.sleep(.05)
    assert seen[1][seen[1].index("--crf") + 1] == "20" and "--10bit" in seen[1] and "copy" in seen[1]

def test_cancel(site):
    site("POST", "/api/jobs", {"clip": 0, "start": 7}, **{"X-Insv": "1"}); wait(site, "running")
    assert site("POST", "/api/jobs/1/cancel", {}, **{"X-Insv": "1"})[0] == 200
    wait(site, "cancelled")

def test_colour(site):
    assert site("POST", "/api/jobs", {"clip": 0, "start": 1, "count": 9, "adjust": {"exposure": -20, "tint": 0}}, **{"X-Insv": "1"})[0] == 200
    assert "_adjusted_" in wait(site, "done")["name"]
    assert site("GET", "/api/frame/0?exposure=200")[0] == 400

def test_colour_options():
    assert web._sliders({"exposure": -20, "tint": 0, "definition": 5}) == ["--exposure=-20", "--definition=5"]

def test_deflicker(site, monkeypatch):
    seen = []; spawn = web._spawn; monkeypatch.setattr(web, "_spawn", lambda args: seen.append(args) or spawn(args))
    assert site("POST", "/api/jobs", {"clip": 0, "count": 2, "deflicker": "50"}, **{"X-Insv": "1"})[0] == 200
    assert "_deflicker_50_0-1" in wait(site, "done")["name"] and seen[0][seen[0].index("--deflicker"):][:2] == ["--deflicker", "50"]
    assert site("POST", "/api/jobs", {"clip": 0, "deflicker": "55"}, **{"X-Insv": "1"})[0] == 400 and web._deflicker({}, None) == []

def test_enhance(site, monkeypatch):
    seen = []; spawn = web._spawn; monkeypatch.setattr(web, "_spawn", lambda args: seen.append(args) or spawn(args))
    assert site("POST", "/api/jobs", {"clip": 0, "count": 2, "enhance": "vivid", "enhance-strength": 60}, **{"X-Insv": "1"})[0] == 200
    assert "_vivid-60_0-1" in wait(site, "done")["name"] and seen[0][seen[0].index("--enhance"):][:4] == ["--enhance", "vivid", "--enhance-strength", "60"]
    site("GET", "/api/frame/0?enhance=natural&enhance-strength=30"); assert seen[1][-4:] == ["--enhance", "natural", "--enhance-strength", "30"]
    assert site("GET", "/api/frame/0?enhance=loud")[0] == 400 and web._enhance({}) == web._enhance({"enhance": "vivid", "enhance-strength": 0}) == []

def test_view(site):
    key = {"yaw": 10, "pitch": 0, "roll": 0, "fov": 80, "distance": 0}; ask = lambda **v: site("POST", "/api/jobs", {"clip": 0, "start": 1, "count": 9, "view": v}, **{"X-Insv": "1"})
    assert ask(size="1080x1920", panini=False, keys=[{"frame": 3, **key}, {"frame": 9, **key}])[0] == 200
    assert "1080x1920" in wait(site, "done")["name"]
    for bad in ({}, {"keys": []}, {"keys": [{"frame": 100, **key}]}, {"keys": [{"frame": 1, "zoom": 1}]}, {"keys": [{"frame": 3}, {"frame": 2}]}, {"size": "9x9", "keys": [{"frame": 3}]}): assert ask(**bad)[0] == 400 or not bad

def test_view_options():
    clip = render.Clip(Path("a.insv"), {}, "X4", (2880, 2880), "30/1", True, "yuvj420p", 100, 0, 0, 0)
    size, options = web._view({"panini": True, "keys": [{"frame": 15, "yaw": 5}]}, clip)
    assert size == "1920x1080" and options == ["--view", "panini", "--keys", '[{"time": 0.5, "yaw": 5}]']

def test_photo_view(tmp_path, monkeypatch):
    """A photo takes the view on the screen like a clip, and gives a JPEG"""
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, p: Photo(p, {}, "X4", (2944, 2944)))); (tmp_path / "a.insp").write_bytes(b"x")
    monkeypatch.setattr(web, "_spawn", lambda args: web.subprocess.Popen(["true"], stderr=web.subprocess.PIPE, text=True, start_new_session=True))
    s, app = web.server(tmp_path, tmp_path / "out", 0)
    app.add({"clip": 0, "view": {"size": "1080x1080", "keys": [{"frame": 0, "pitch": -90, "fov": 137, "distance": 1}]}, "adjust": {"exposure": 20}})
    job = app.jobs[1]; s.server_close(); app.close()
    assert job["path"].name == "a_1080x1080_optflow_adjusted_view.jpg" and job["args"][0] == "photo"
    assert job["args"][3:] == ["--size", "1080x1080", "--stitch", "optflow", "--exposure=20", "--view", "perspective", "--keys", '[{"time": 0.0, "pitch": -90, "fov": 137, "distance": 1}]']

def test_sdk_filters(site, monkeypatch, tmp_path):
    ask = lambda: site("POST", "/api/jobs", {"clip": 0, "start": 1, "count": 9, "sdk-defringe": True}, **{"X-Insv": "1"})
    monkeypatch.delenv("INSV_SDK", raising=False)
    assert not json.loads(site("GET", "/api/clips")[1])["sdk"] and ask()[0] == 400 and b"MediaSDK" in ask()[1]
    for f in (sdknet.LIBRARY, "bin/models/" + sdknet.COLORPLUS, "bin/models/" + sdknet.DEFRINGE):
        (tmp_path / "sdk" / f).parent.mkdir(parents=True, exist_ok=True); (tmp_path / "sdk" / f).write_bytes(b"x")
    monkeypatch.setenv("INSV_SDK", str(tmp_path / "sdk"))
    assert json.loads(site("GET", "/api/clips")[1])["sdk"] and ask()[0] == 200 and "_sdk-defringe_" in wait(site, "done")["name"]

def test_filters(site, monkeypatch):
    seen = []; spawn = web._spawn; monkeypatch.setattr(web, "_spawn", lambda args: seen.append(args) or spawn(args))
    site("POST", "/api/jobs", {"clip": 0, "denoise": False, "defringe": True, "cooling-shell": True}, **{"X-Insv": "1"})
    assert "_no-denoise_cooling-shell_" in wait(site, "done")["name"]
    assert "--no-denoise" in seen[0] and "--cooling-shell" in seen[0] and not any("deflicker" in x or "defringe" in x or "fusion" in x or "accessory" in x for x in seen[0])
    assert site("POST", "/api/jobs", {"clip": 0, "denoise": "yes"}, **{"X-Insv": "1"})[0] == 400


def test_address_through_a_pipe(tmp_path):
    """A script that starts the server reads the address from it"""
    import select, subprocess, sys
    (tmp_path / "a.insv").touch()
    p = subprocess.Popen([sys.executable, "-m", "insv.cli", "web", str(tmp_path), "--out", str(tmp_path / "out"), "--port", "0"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        assert select.select([p.stdout], [], [], 20)[0] and p.stdout.readline().startswith(b"http://127.0.0.1:")
    finally:
        p.terminate()
        p.wait(10)
        p.stdout.close()
