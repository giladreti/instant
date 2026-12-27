"""The web server without rendering, and the page in a browser with a made-up clip"""
import http.client
import json
import shutil
import sys
import threading
import time
from pathlib import Path
import cv2
import numpy as np
import pytest
import browser
import synthetic
from insv import draft, project, render, sdknet, view, web
from insv.photo import Photo

X = {"X-Insv": "1"}
PLAN = {"shots": [{"start": 1, "end": 2, "keys": [{"time": 1, "yaw": 5}]}]}

@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("INSV_SDK", raising=False)
    (tmp_path / "a.insv").write_bytes(b"x")
    clip = render.Clip(tmp_path / "a.insv", {}, "X4", (2880, 2880), "30/1", True, "yuvj420p", 100, 0, 0, 0)
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, p: clip))
    monkeypatch.setattr(draft, "about", lambda c: {"date": "2026-01-02", "time": "03:04:05"})
    # stands in for the renderer: reports a frame and writes the files, or waits for ever for a shot named "slow"
    seen = []
    def spawn(args, module="insv"):
        seen.append(args)
        out = str(Path(args[1]).with_name(f"{args[3] if len(args) > 3 else 'film'}.mp4")) if module != "insv" else args[2]
        return web.subprocess.Popen(["sh", "-c", 'case "$1" in *slow*) sleep 60;; esac; echo frame 3 >&2; echo insv: a note >&2; printf 0123456789 > "$1"', "sh", out],
                                    stderr=web.subprocess.PIPE, text=True, start_new_session=True)
    monkeypatch.setattr(web, "_spawn", spawn)
    s, app = web.server(tmp_path, tmp_path / "out", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    def ask(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, headers); r = c.getresponse(); data = r.read(); c.close()
        return r.status, data
    ask.seen, ask.out = seen, tmp_path / "out"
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
    for path in ("/api/clip/1", "/api/clip/-1", "/../pyproject.toml", "/page/index.html", "/api/project/0/..%2F..%2Fa"): assert site("GET", path)[0] in (400, 404), path

def test_page_files(site):
    """Every file that the page names is served, and nothing comes from elsewhere"""
    page = site("GET", "/")[1].decode()
    for f in ("style.css", "common.js", "viewer.js", "editor.js", "clips.js"):
        code, text = site("GET", "/" + f); assert code == 200 and f'"{f}"' in page and b"https://" not in text and b"http://" not in text
    assert "http" not in page

@pytest.mark.parametrize("bad", [{}, {"clip": 5}, {"clip": 0}, {"clip": 0, "project": {"shots": []}}, {"clip": 0, "project": {"shots": [{"start": 2, "end": 1}]}}, {"clip": 0, "project": {"shots": [{}], "options": {"stitch": "--x"}}},
                                 {"clip": 0, "project": {"shots": [{}], "options": {"out": "x"}}}, {"clip": 0, "project": {"shots": [{}], "options": {"exposure": 101}}}, {"clip": 0, "project": PLAN, "make": "x"}, {"clip": 0, "project": PLAN, "shots": ["nobody"]},
                                 {"clip": 0, "project": PLAN, "name": "../x"}, {"clip": 0, "project": PLAN, "make": "picture", "frame": 100}, {"clip": 0, "project": {"shots": [{"fade": [1, 0]}]}, "make": "frames"}, []])
def test_bad_renders(site, bad): assert site("POST", "/api/jobs", bad, **X)[0] == 400 and not site.seen

def test_render_a_shot(site):
    assert site("POST", "/api/jobs", {"clip": 0, "project": PLAN, "name": "my film"}, **X)[0] == 200
    j = wait(site, "done"); assert j["done"] == j["count"] == 30 and j["files"] == ["shot1.mp4"] and j["notes"] == ["a note"]
    assert site.seen[0][0] == "render" and site.seen[0][2:] == ["shots", "shot1"]
    assert site("GET", "/api/file/1/0") == (200, b"0123456789") and site("GET", "/api/file/1/0", Range="bytes=2-4") == (206, b"234")
    site("POST", "/api/jobs", {"clip": 0, "project": PLAN, "name": "my film"}, **X)          # a file that is there stays
    while len(json.loads(site("GET", "/api/jobs")[1])) < 2: time.sleep(.05)
    assert wait(site, "done")["files"] == ["shot1_2.mp4"] and sorted(f.name for f in (site.out / "my film").iterdir()) == ["shot1.mp4", "shot1_2.mp4"] and not list(site.out.glob(".insv-*"))

def test_render_one_film_or_every_shot(site):
    two = {"shots": [{"name": "a", "end": 1}, {"name": "b", "start": 2, "end": 3}]}
    assert len(json.loads(site("POST", "/api/jobs", {"clip": 0, "project": two, "make": "film"}, **X)[1])) == 1 and wait(site, "done")["count"] == 60
    assert len(json.loads(site("POST", "/api/jobs", {"clip": 0, "project": two}, **X)[1])) == 2

def test_render_copied_sound_and_pictures(site):
    """What insv render has no word for goes to insv video and insv frames, with the options of the shot"""
    plan = {"options": {"denoise": False, "crf": 20}, "shots": [{"start": 1, "end": 2, "options": {"exposure": -20}, "keys": [{"time": 1, "yaw": 5}]}]}
    site("POST", "/api/jobs", {"clip": 0, "project": plan, "copy": True}, **X); wait(site, "done"); a = site.seen[0]
    assert a[0] == "video" and a[a.index("--start") + 1] == "30" and a[a.index("--count") + 1] == "30" and a[-3:] == ["--sound", "copy", "--progress"] and {"--no-denoise", "--crf=20", "--exposure=-20"} <= set(a)
    site("POST", "/api/jobs", {"clip": 0, "project": plan, "make": "picture", "frame": 40}, **X)
    while len(site.seen) < 2: time.sleep(.05)
    b = site.seen[1]; assert b[0] == "frames" and b[b.index("--start") + 1] == "40" and b[b.index("--count") + 1] == "1" and "--crf=20" not in b and json.loads(b[b.index("--keys") + 1]) == [{"time": 1, "yaw": 5}]

def test_cancel(site):
    site("POST", "/api/jobs", {"clip": 0, "project": {"shots": [{"name": "slow"}]}}, **X); wait(site, "running")
    assert site("POST", "/api/jobs/1/cancel", {}, **X)[0] == 200
    wait(site, "cancelled"); time.sleep(.2); assert not list(site.out.glob("*/*")) and not list(site.out.glob(".insv-*"))

def test_favourites(site, tmp_path):
    """Kept in the user's settings, not with the clips"""
    star = lambda: json.loads(site("GET", "/api/clips")[1])["clips"][0]["favourite"]; before = {p.name for p in tmp_path.iterdir()}
    assert not star() and site("POST", "/api/favourite/0", {"on": True})[0] == 403 and site("POST", "/api/favourite/7", {"on": True}, **X)[0] == 404
    site("POST", "/api/favourite/0", {"on": True}, **X); assert star() and (tmp_path / "config/insv/favourites.json").is_file() and {p.name for p in tmp_path.iterdir()} - before <= {"config", "out", "cache"}
    site("POST", "/api/favourite/0", {"on": False}, **X); assert not star()

def test_render_projects_of_several_clips(site):
    """One after another; a failure does not stop the rest, a clip without a project is named, what was rendered before is asked about"""
    go = lambda **o: (lambda r: (r[0], json.loads(r[1])))(site("POST", "/api/batch", {"clips": [0], **o}, **X)); rows = lambda: json.loads(site("GET", "/api/batch")[1])
    def finished():
        for _ in range(100):
            if all(j["state"] not in ("waiting", "running") for r in rows() for j in r["jobs"]): return rows()
            time.sleep(.05)
    assert go(clips=[])[0] == go(clips=[4])[0] == go(earlier="x")[0] == 400 and site("POST", "/api/batch", {"clips": [0]})[0] == 403
    code, r = go(); assert code == 200 and [(x["clip"], x["skipped"], x["jobs"]) for x in r] == [("a.insv", "no project", [])]
    two = {"shots": [{"name": "x", "end": 1}, {"name": "y", "start": 2, "end": 3}]}
    for name, plan in (("one", PLAN), ("two", two)): assert site("POST", "/api/project/0", {"name": name, "project": plan}, **X)[0] == 200
    file = site.out / "projects/bad.json"; file.write_text(json.dumps({**json.loads((site.out / "projects/one.json").read_text()), "shots": [{"zoom": 1}]}))
    go(); done = {r["project"]: r for r in finished()}
    assert "zoom" in done["bad"]["failed"] and [j["files"] for n in ("one", "two") for j in done[n]["jobs"]] == [["shot1.mp4"], ["film.mp4"]]
    n = len(site.seen); code, r = go(); assert sorted(r["ask"]) == ["one", "two"] and len(site.seen) == n                                  # asked first
    go(earlier="leave"); assert all(r.get("skipped") == "rendered before" or r["project"] == "bad" for r in rows()) and len(site.seen) == n
    go(earlier="again"); assert [j["files"] for r in finished() if r["project"] == "one" for j in r["jobs"]] == [["shot1_2.mp4"]] and (site.out / "one/shot1.mp4").exists()
    go(join=False, earlier="again"); assert [len(r["jobs"]) for r in finished() if r["project"] == "two"] == [2]

def test_cancel_all(site):
    slow = {"shots": [{"name": "slow"}]}
    for name in "ab": site("POST", "/api/project/0", {"name": name, "project": slow}, **X)
    site("POST", "/api/batch", {"clips": [0]}, **X); time.sleep(.3); assert site("POST", "/api/batch/cancel", {}, **X)[0] == 200; time.sleep(.3)
    assert [j["state"] for r in json.loads(site("GET", "/api/batch")[1]) for j in r["jobs"]] == ["cancelled"] * 2 and len(site.seen) == 1 and not list(site.out.glob(".insv-*"))

def test_parallax_and_the_sdk(site, monkeypatch, tmp_path):
    says = lambda: json.loads(site("GET", "/api/clips")[1]); ask = lambda **o: site("POST", "/api/jobs", {"clip": 0, "project": {"options": o, "shots": [{}]}}, **X)
    monkeypatch.setattr(web.parallax, "model", lambda: None); assert says()["parallax"] is False
    monkeypatch.setattr(web.parallax, "model", lambda: "x"); assert says()["parallax"] is True
    assert not says()["sdk"]
    for f in (sdknet.LIBRARY, "bin/models/" + sdknet.COLORPLUS, "bin/models/" + sdknet.DEFRINGE):
        (tmp_path / "sdk" / f).parent.mkdir(parents=True, exist_ok=True); (tmp_path / "sdk" / f).write_bytes(b"x")
    monkeypatch.setenv("INSV_SDK", str(tmp_path / "sdk")); assert says()["sdk"] and ask(**{"sdk-defringe": True})[0] == 200

def test_paused_picture(site):
    """The options of the project go to insv frames, without those that only a film has; the look is put on afterwards"""
    q = web.urllib.parse.urlencode({"n": 7, "width": 1920, "options": json.dumps({"stitch": "dynamic", "fusion": False, "crf": 20, "deflicker": "50", "enhance": "vivid"})})
    site("GET", "/api/frame/0?" + q); a = site.seen[0]
    assert a[0] == "frames" and a[a.index("--start") + 1] == "7" and a[-2:] == ["--stitch=dynamic", "--no-fusion"]
    for bad in ("n=100", "n=0&width=9", "n=0&options=[1]", "n=0&options=%7B%22out%22:1%7D"): assert site("GET", "/api/frame/0?" + bad)[0] == 400, bad

def test_projects(site, tmp_path):
    assert site("POST", "/api/project/0", {"name": "x", "project": PLAN})[0] == 403
    for bad in ({"name": "../x", "project": PLAN}, {"name": "", "project": PLAN}, {"name": "x", "project": {"shots": [{"zoom": 1}]}}, {"name": "x"}): assert site("POST", "/api/project/0", bad, **X)[0] == 400
    assert site("POST", "/api/project/0", {"name": "Été 1", "project": PLAN}, **X)[0] == 200
    file = site.out / "projects" / "Été 1.json"; plan = project.load(file); assert plan["clip"] == str(tmp_path / "a.insv") and project.check(plan, file.parent).shots[0].frames == 30
    assert json.loads(site("GET", "/api/project/0/%C3%89t%C3%A9%201")[1])["shots"][0]["keys"] == [{"time": 1, "yaw": 5}]
    c = json.loads(site("GET", "/api/clips")[1])["clips"][0]; assert c["projects"] == [{"name": "Été 1", "shots": 1}]

def test_card_of_a_damaged_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); (tmp_path / "a.insv").write_bytes(b"x")
    s, app = web.server(tmp_path, tmp_path / "out", 0); s.server_close(); app.close()
    with pytest.raises(ValueError, match="a.insv cannot be read. It is damaged"): app.clip(0)

@pytest.fixture(scope="module")
def film(tmp_path_factory):
    return synthetic.make(tmp_path_factory.mktemp("film") / "a.insv")

def test_draft(film, monkeypatch, tmp_path):
    """Cards and the small copy are made outside the clip's folder, and the draft shows the marks where they were painted"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path)); before = {f: f.stat().st_mtime for f in film.parent.iterdir()}
    clip = draft.readable(film); assert draft.small(clip) is None
    draft.make(clip, lambda *_: None); assert draft.small(clip).is_file() and 0 < draft.used() == sum(f.stat().st_size for f in tmp_path.rglob("*") if f.is_file())
    assert draft.strip(clip).is_file() and {f: f.stat().st_mtime for f in film.parent.iterdir()} == before
    both, table, turn = draft.frame(draft.small(clip), 5.7 / synthetic.RATE), draft.table(clip), draft.turns(clip)[6]; off = {}
    for name, (lon, lat, colour) in synthetic.MARKS.items():
        p = draft.picture(both, table, turn, view.View(yaw=lon, pitch=lat, fov=24), (240, 240)); near = np.abs(p[..., ::-1].astype(int) - colour).sum(-1) < 110
        y, x = np.nonzero(near); off[name] = max(abs(x.mean() - 119.5), abs(y.mean() - 119.5)) / 10
    assert max(off.values()) < .4, off                                         # degrees: the draft does not undo the rolling shutter
    draft.trim(0); assert draft.small(clip) is None

def test_colours_alone_are_not_stitched_again(film, monkeypatch, tmp_path):
    """The colour steps on the stitched picture give the very same as all steps in one go"""
    monkeypatch.setenv("INSV_DECODE", "cpu"); look = {"enhance": "vivid", "enhance-strength": 60, "exposure": 30, "definition": 40}; seen = []; spawn = web._spawn
    monkeypatch.setattr(web, "_spawn", lambda args, *m: seen.append(args[0]) or spawn(args, *m))
    app = web.App(film, tmp_path / "out")
    try:
        one = app.picture(0, 3, 1024, {}); two = app.picture(0, 3, 1024, look); assert seen == ["frames", "colour"]
        assert app.picture(0, 3, 1024, look) == two and seen == ["frames", "colour"]
        spawn(["frames", str(film), str(tmp_path / "all"), "--size", "1024x512", "--start", "3", *web._words(look)]).communicate()
        a, b, c = (cv2.imread(str(f)) for f in (one, two, tmp_path / "all" / "3.png")); assert (b == c).all() and (a != b).any()
        view_, key = ["--view", "perspective", "--yaw=20", "--fov=70"], {"yaw": 20, "fov": 70}                       # a flat view gets the look that its own render has
        spawn(["frames", str(film), str(tmp_path / "flat"), "--size", "640x480", "--start", "3", *view_, *web._words(look)]).communicate()
        d, e, f = (cv2.imread(str(f)).astype(int) for f in (app.picture(0, 3, 2880, look, {"size": "640x480", "view": "perspective", "key": key}), tmp_path / "flat" / "3.png", app.picture(0, 3, 2880, {}, None)))
        assert d.shape == e.shape == (480, 640, 3) and abs(d - e).mean() < 3 and abs((d - e).mean()) < .5
    finally:
        app.close()

def test_look(site):
    code, table = site("GET", "/api/look?values=%7B%22exposure%22:50%7D"); assert code == 200 and table == web.adjust.table({"exposure": 50}).tobytes() and len(table) == 2187
    for bad in ("[1]", "%7B%22exposure%22:101%7D", "x"): assert site("GET", "/api/look?values=" + bad)[0] == 400

@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_in_the_browser(film, monkeypatch, tmp_path):
    """Open the folder, a clip, aim, two keyframes, save, come back: they are there"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSV_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); folder = tmp_path / "clips"; folder.mkdir(); shutil.copy(film, folder / "a.insv"); (folder / "bad.insv").write_bytes(b"x")
    s, app = web.server(folder, tmp_path / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
            b.wait("document.querySelectorAll('.card .strip[style*=url]').length===1&&document.querySelector('.tag.bad')", 40)
            b.click(".card .star"); b.wait("L.clips[0].favourite"); b.click("#stars"); assert b.js("shownCards.length") == 1; b.click(".star.on"); b.wait("!shownCards.length"); b.click("#stars")
            b.choose("#sort", "long"); assert b.js("document.querySelector('h2').textContent") == "Clips by length"; b.choose("#sort", "old")
            b.click(".tick"); assert b.js("[!$('foot').hidden,$('renderall').disabled,$('picknote').textContent.startsWith('None')]") == [True] * 3; b.click("#untick"); assert b.js("$('foot').hidden")
            b.js("store.set('pq','0')||($('pq').value='0')"); b.click(".card[data-id='0']"); b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0", 40)
            assert b.js("[$('which').textContent,P.size,shot().sphere,shot().keys.length]") == ["draft", "1920x1080", False, 1]
            yaw = b.js("shot().keys[0].yaw"); b.drag((400, 300), (520, 300)); assert b.js("shot().keys[0].yaw") < yaw - 5
            b.js("seek(.4)"); b.wait("!video.seeking&&seen===12"); b.click("#addk"); b.drag((400, 300), (300, 340)); assert b.js("[shot().keys.length,dirty]") == [2, True]
            b.key("ArrowLeft"); assert b.js("frameOf(T)") == 11
            for tab in ("flat", "color", "fix", "info", "help", "objects", "timeline"): b.click(f"[data-tab={tab}]"); assert b.js(f"$('tab-{tab}').offsetHeight") > 0
            path = [{"time": t, "yaw": y, "pitch": -y / 3, "roll": 0, "fov": 60 + y / 2, "distance": 0, "move": m} for t, y, m in ((0, 0, "ease"), (.1, 20, "smooth"), (.2, 50, "smooth"), (.35, 40, "smooth"), (.4, 70, "linear"), (.5, 10, "hold"), (.6, 0, "ease"))]
            move = view.path(path); times = [i / 90 for i in range(60)]
            for t, seen in zip(times, b.js(f"{json.dumps(times)}.map(t=>pathAt({json.dumps(path)},t))")): assert all(abs(seen[k] - getattr(move.at(t), k)) < 1e-9 for k in seen), t       # the page has view.Move once more
            colour = "(gl.finish(),[...(p=>(gl.readPixels(cv.width>>1,cv.height>>1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p),p))(new Uint8Array(4))])"      # a slider shows at once, on the draft too
            before = b.js(colour); b.js("change(()=>setOpt(shot(),'exposure',-100))"); b.wait("lattice.includes('exposure')"); time.sleep(.3); after = b.js(colour); assert after[1] < .7 * before[1] and "quick colours" in b.js("$('which').textContent")
            b.click("#undo"); time.sleep(.2); assert b.js(colour) == before
            b.wait("tiles.size&&!tileQueue.length&&!busy"); r = b.js("(r=>[r.x,r.y,r.width])($('tl').getBoundingClientRect())")                                     # pictures above the timeline
            x = r[0] + r[2] * b.js("(([a,b])=>(.4-a)/(b-a))(range())"); b.drag((x, r[1] + 76), (x, r[1] + 76), steps=1)                                               # a keyframe clicked there is alone in the panel
            assert b.js("[selK,$('onekey').offsetHeight>0,$('theshot').offsetHeight,$('onename').textContent]") == [1, True, 0, "Keyframe 2 of 2"]
            b.key("Escape"); assert b.js("[selK,$('onekey').offsetHeight,$('theshot').offsetHeight>0]") == [-1, 0, True]
            b.js("change(()=>setOpt(shot(),'exposure',-100))"); b.key("b"); time.sleep(.4); side = lambda x: b.js(f"(p=>(gl.readPixels(cv.width*{x},cv.height>>1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p),p[1]))(new Uint8Array(4))")
            left = side(.4); b.js("setSplit(.2)"); time.sleep(.2); assert side(.4) < .7 * left and not b.js("$('line').hidden"); b.key("b"); b.click("#undo"); assert b.js("split===null&&$('line').hidden||null") is not None
            assert b.js("$('bar').clientHeight") < 50
            keys = b.js("JSON.stringify(toProject().shots[0].keys)")
            b.click("#lib"); b.wait("document.querySelector('.tag.warn')"); b.js("location.hash='#0'"); b.wait("C&&shots.length"); assert b.js("[dirty,shot().keys.length]") == [True, 2]     # left without saving
            b.click("#save"); b.wait("!dirty"); b.js("store.set('gone',null)||location.reload()"); time.sleep(.5); b.wait("C&&shots.length&&haveSmall", 20)
            assert b.js("JSON.stringify(toProject().shots[0].keys)") == keys and b.js("[dirty,projectName]") == [False, "a"]
            b.js("location.hash='#1'"); b.wait("$('msg').textContent.includes('cannot be read')")
            assert not b.errors and all(u.startswith((f"http://127.0.0.1:{s.server_address[1]}/", "data:", "blob:")) for u in b.requests)
    finally:
        s.shutdown(); s.server_close(); app.close()


def ring(lon, lat, n=16):
    """The outline of a mark, as docs/tracking.md has one"""
    v = np.radians(synthetic.RADIUS); return [[round(float(np.degrees(np.radians(lon) + np.arctan2(np.sin(u) * np.sin(v), np.cos(v) * np.cos(np.radians(lat)) - np.sin(v) * np.sin(np.radians(lat)) * np.cos(u)))), 3),
        round(float(np.degrees(np.arcsin(np.sin(np.radians(lat)) * np.cos(v) + np.cos(np.radians(lat)) * np.sin(v) * np.cos(u)))), 3)] for u in np.arange(n) * 2 * np.pi / n]

def sight(time, lon, lat): return {"time": time, "yaw": lon, "pitch": lat, "width": 8., "height": 8., "outline": ring(lon, lat)}

def thing(name, *sights, seen=((0, 1),)): return {"id": name, "name": name, "kind": "shape", "by": "found", "score": .9, "seen": [list(x) for x in seen], "sights": list(sights)}

def objects_of(clip, *things): return {"version": 1, "clip": clip, "looked": {"flowstate": True, "lock": False, "accessory": None, "plain": False}, "objects": list(things)}

def test_objects_beside_a_project(site):
    get = lambda name="b": site("GET", "/api/objects/0/" + name); folder = site.out / "projects"; folder.mkdir(parents=True); assert json.loads(get()[1]) == {"objects": []}
    file = folder / "a.objects.json"; file.write_text(json.dumps(objects_of("a.insv", thing("x", sight(0, 1, 2))))); assert json.loads(get()[1])["file"] == "a.objects.json" and json.loads(get()[1])["objects"][0]["name"] == "x"
    assert json.loads(site("GET", "/api/clips")[1])["clips"][0]["projects"] == [] and site("POST", "/api/project/0", {"name": "a.objects", "project": PLAN}, **X)[0] == 400
    file.write_text(json.dumps({**objects_of("a.insv"), "version": 2})); assert get()[0] == 400
    file.write_text(json.dumps(objects_of("other.insv"))); assert json.loads(get()[1]) == {"objects": []}

@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_boundaries_in_the_browser(film, monkeypatch, tmp_path):
    """The lines lie round the marks of the made-up clip in every view, whatever the stabilisation; a click selects"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSV_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); at = synthetic.MARKS
    (tmp_path / "out/projects").mkdir(parents=True); still = [thing(n, sight(0, *at[n][:2]), sight(.9, *at[n][:2])) for n in ("red", "yellow", "magenta", "cyan")]
    moving = thing("moving", sight(.1, 20, 0), sight(.3, 40, 20), sight(.7, -5, 5), seen=((.1, .4), (.6, .8)))
    (tmp_path / "out/projects/a.objects.json").write_text(json.dumps(objects_of("a.insv", *still, moving)))
    s, app = web.server(film, tmp_path / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
            b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0&&Objects.marks.length", 40); b.choose("#pq", "0")
            where = """(name=>{const [r,g,h]=%s[name][2],W=cv.width,H=cv.height,p=new Uint8Array(4*W*H);gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,p);let n=0,x=0,y=0;const m=Objects.marks.find(m=>m.o.name===name);
                if(!m)return null;const k=W/cv.clientWidth,q=m.box.map(v=>v*k);for(let j=0;j<H;j++)for(let i=0;i<W;i++){const o=4*((H-1-j)*W+i);if(Math.abs(p[o]-r)+Math.abs(p[o+1]-g)+Math.abs(p[o+2]-h)<110&&i>q[0]-60&&i<q[2]+60&&j>q[1]-60&&j<q[3]+60){n++;x+=i;y+=j}}
                return[x/n-(q[0]+q[2])/2,y/n-(q[1]+q[3])/2,q[2]-q[0],q[3]-q[1],n]})""" % json.dumps({k: v for k, v in at.items()})
            def fits(name, **v):
                b.js(f"(k=>{{Object.assign(shot(),{{panini:!!k.panini,sphere:!!k.sphere}});shot().keys=[{{time:0,yaw:0,pitch:0,roll:0,fov:60,distance:0,move:'ease',speed:1,...k}}];refresh();fitCanvas()}})({json.dumps(v)})"); time.sleep(.35)
                dx, dy, w, h, n = b.js(f"new Promise(done=>requestAnimationFrame(()=>{{done({where}('{name}'))}}))"); assert max(abs(dx), abs(dy)) < 2 + .1 * max(w, h) and .5 < n / (w * h * .785) < 1.25, (name, v, dx, dy, w, h, n)
            b.js("seek(.5)"); b.wait("!video.seeking&&seen===15")
            for steady in ("flowstate", "unstabilised"):
                b.js(f"change(()=>setOpt(shot(),'flowstate',{json.dumps(steady == 'flowstate')}))"); b.wait(f"geometry.startsWith('{steady}')"); time.sleep(.6)
                fits("red", yaw=10, pitch=8, roll=20); fits("magenta", yaw=175, pitch=10)
                if steady == "flowstate": fits("yellow", yaw=70, fov=100); fits("cyan", yaw=-80, fov=75, distance=.8); fits("yellow", yaw=60, fov=80, distance=.6, panini=True); fits("cyan", sphere=True)
            b.js("change(()=>setOpt(shot(),'flowstate',true))"); b.wait("geometry.startsWith('flowstate')"); time.sleep(.5); fits("red", yaw=0)
            there = lambda t: b.js(f"(m=>m&&m.middle.map(x=>+x.toFixed(3)))(Objects.boundary({json.dumps(moving)},{t}))"); assert there(.05) is None and there(.5) is None and there(.9) is None and there(.7) == there(.65) == [-.087, .087, -.992]
            half = np.array(there(.2)); assert 25 < np.degrees(np.arctan2(half[0], -half[2])) < 33 and 9 < np.degrees(np.arcsin(half[1])) < 12                                         # half the way, on the sphere
            middle = b.middle("#gl"); keys = b.js("JSON.stringify(shot().keys)"); b.drag(middle, middle, 0); assert b.js("Objects.picked") == "red" and b.js("JSON.stringify(shot().keys)") == keys
            b.click("[data-tab=objects]"); assert b.js("document.querySelector('.thing.sel b').textContent") == "red" and b.js("document.querySelectorAll('.thing').length") == 5
            b.drag(middle, (middle[0] + 60, middle[1])); assert b.js("shot().keys.length") == 2 and b.js("Objects.picked") == "red"                                                   # a drag that begins on an object steers
            b.click(".thing:nth-child(2) button"); assert b.js("Objects.picked") == "yellow"; b.click("[data-style=off]"); b.wait("$('marks').hidden&&!Objects.marks.length&&store.get('marks')==='off'"); b.click("[data-style=box]")
            b.click("#play"); time.sleep(.4); assert b.js("Objects.marks.length") >= 0 and not b.errors
    finally:
        s.shutdown(); s.server_close(); app.close()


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
