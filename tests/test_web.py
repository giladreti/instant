"""The web server without rendering, and the page in a browser with a made-up clip"""
import http.client
import json
import math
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
from instant import draft, project, render, sdknet, view, web
from instant.photo import Photo
from test_redate import dated           # noqa: F401, the fixture

X = {"X-Insv": "1"}
PLAN = {"shots": [{"start": 1, "end": 2, "keys": [{"time": 1, "yaw": 5}]}]}

@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INSTANT_SDK", raising=False)
    (tmp_path / "a.insv").write_bytes(b"x")
    clip = render.Clip(tmp_path / "a.insv", {}, "X4", (2880, 2880), "30/1", True, "yuvj420p", 100, 0, 0, 0)
    monkeypatch.setattr(render.Clip, "open", classmethod(lambda cls, p: clip))
    monkeypatch.setattr(draft, "about", lambda c: {"date": "2026-01-02", "time": "03:04:05"})
    # stands in for the renderer: reports a frame and writes the files, or waits for ever for a shot named "slow"
    seen = []
    def spawn(args, module="instant", **env):
        seen.append(args)
        out = str(Path(args[1]).with_name(f"{args[3] if len(args) > 3 else 'film'}.mp4")) if module != "instant" else args[2]
        return web.subprocess.Popen(["sh", "-c", 'case "$1" in *slow*) sleep 60;; esac; echo frame 3 >&2; echo instant: a note >&2; printf 0123456789 > "$1"', "sh", out],
                                    stderr=web.subprocess.PIPE, text=True, start_new_session=True)
    monkeypatch.setattr(web, "_spawn", spawn); monkeypatch.setattr(web.App, "_show", lambda self, file, args: seen.append(args) or file)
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
    for f in ("style.css", "icons.js", "common.js", "viewer.js", "sound.js", "editor.js", "clips.js"):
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
    """What instant render has no word for goes to instant video and instant frames, with the options of the shot"""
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
    site("POST", "/api/favourite/0", {"on": True}, **X); assert star() and (tmp_path / "config/instant/favourites.json").is_file() and {p.name for p in tmp_path.iterdir()} - before <= {"config", "out", "cache"}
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
    monkeypatch.setenv("INSTANT_SDK", str(tmp_path / "sdk")); assert says()["sdk"] and ask(**{"sdk-defringe": True})[0] == 200

def test_paused_picture(site):
    """The options of the project go to the program that draws, without those that only a film has; the look is put on afterwards"""
    q = web.urllib.parse.urlencode({"n": 7, "width": 1920, "options": json.dumps({"stitch": "dynamic", "fusion": False, "crf": 20, "deflicker": "50", "enhance": "vivid"})})
    site("GET", "/api/frame/0?" + q); a = site.seen[0]
    assert a[0] == "still" and a[a.index("--start") + 1] == "7" and a[-2:] == ["--stitch=dynamic", "--no-fusion"]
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
    monkeypatch.setenv("INSTANT_DECODE", "cpu"); look = {"enhance": "vivid", "enhance-strength": 60, "exposure": 30, "definition": 40}; seen = []; spawn, show = web._spawn, web.App._show
    monkeypatch.setattr(web.App, "_show", lambda self, file, args: seen.append(args[0]) or show(self, file, args))
    app = web.App(film, tmp_path / "out")
    try:
        one = app.picture(0, 3, 1024, {}); two = app.picture(0, 3, 1024, look); assert seen == ["still", "colour"] and one.suffix == ".bmp"
        assert app.picture(0, 3, 1024, look) == two and seen == ["still", "colour"]
        spawn(["frames", str(film), str(tmp_path / "all"), "--size", "1024x512", "--start", "3", *web._words(look)]).communicate()
        a, b, c = (cv2.imread(str(f)) for f in (one, two, tmp_path / "all" / "3.png")); assert (b == c).all() and (a != b).any()
        view_, key = ["--view", "perspective", "--yaw=20", "--fov=70"], {"yaw": 20, "fov": 70}                       # a flat view gets the look that its own render has
        spawn(["frames", str(film), str(tmp_path / "flat"), "--size", "640x480", "--start", "3", *view_, *web._words(look)]).communicate()
        d, e, f = (cv2.imread(str(f)).astype(int) for f in (app.picture(0, 3, 2880, look, {"size": "640x480", "view": "perspective", "key": key}), tmp_path / "flat" / "3.png", app.picture(0, 3, 2880, {}, None)))
        assert d.shape == e.shape == (480, 640, 3) and abs(d - e).mean() < 3 and abs((d - e).mean()) < .5
    finally:
        app.close()

def test_a_process_waits_for_the_next_picture(film, tmp_path):
    """It is there before it is asked, ends with the page, and a newer request ends the one before"""
    app = web.App(film, tmp_path / "out")
    try:
        app.picture(0, 1, 1024, {"plain": True}); waits = app.spare; assert waits.poll() is None
        with pytest.raises(ValueError): app.picture(0, 10 ** 6, 1024, {})
        app.picture(0, 2, 1024, {"plain": True}); assert waits.poll() == 0 and app.spare is not waits
        ended = []
        def slow():
            try: app.picture(0, 4, 5760, {})
            except InterruptedError: ended.append(True)
        t = threading.Thread(target=slow); t.start(); time.sleep(.15); app.picture(0, 5, 1024, {"plain": True}); t.join(); assert ended
        waits = app.spare
    finally:
        app.close()
    assert waits.poll() is not None

def test_fog_is_measured_once(site, monkeypatch, tmp_path):
    """Each map of a clip is kept, one that found nothing too; a render takes the same ones"""
    a, asked = np.full((60, 60), .1, np.float32), []
    monkeypatch.setattr(web.fog, "measure", lambda clip, nodes, progress=None: asked.append(list(nodes)) or {(k, i): a * k if i and k else None for k in nodes for i in (0, 1)}); web._keep_fog()
    clip = render.Clip.open(0); first = web.fog.measure(clip, range(2)); again = web.fog.measure(clip, range(1, 3)); assert asked == [[0, 1], [2]]
    assert first[0, 0] is first[0, 1] is again[1, 0] is None and (again[1, 1] == first[1, 1]).all() and (again[2, 1] == 2 * a).all()
    assert json.loads(site("GET", "/api/clip/0")[1])["fog"].startswith("it takes a clip of") and site("GET", "/api/fog/0?n=3")[0] == 400                    # 100 frames are too short
    monkeypatch.setattr(web.fog, "lacks", lambda c: None); assert json.loads(site("GET", "/api/fog/0?n=3")[1]) == {"state": "ready", "clear": False}
    q = web.urllib.parse.urlencode({"n": 7, "options": json.dumps({"defog": 60})}); site("GET", "/api/frame/0?" + q); assert "--defog=60" in site.seen[0] and web._program({"defog": 60}) == "instant.web" and web._program({"defog": 0}) == "instant"

def test_look(site):
    code, table = site("GET", "/api/look?values=%7B%22exposure%22:50%7D"); assert code == 200 and table == web.adjust.table({"exposure": 50}).tobytes() and len(table) == 2187
    for bad in ("[1]", "%7B%22exposure%22:101%7D", "x"): assert site("GET", "/api/look?values=" + bad)[0] == 400

@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_in_the_browser(film, monkeypatch, tmp_path):
    """Open the folder, a clip, aim, two keyframes, save, come back: they are there"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); folder = tmp_path / "clips"; folder.mkdir(); shutil.copy(film, folder / "a.insv"); (folder / "bad.insv").write_bytes(b"x")
    s, app = web.server(folder, tmp_path / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
            b.wait("document.querySelectorAll('.card .strip[style*=url]').length===1&&document.querySelector('.tag.bad')", 40)
            b.click(".card .star"); b.wait("L.clips[0].favourite"); b.click("#stars"); assert b.js("shownCards.length") == 1; b.click(".star.on"); b.wait("!shownCards.length"); b.click("#stars")
            b.choose("#sort", "long"); assert b.js("document.querySelector('h2').textContent") == "Clips by length"; b.choose("#sort", "old")
            b.click(".tick"); assert b.js("[!$('foot').hidden,$('renderall').disabled,$('picknote').textContent.startsWith('None')]") == [True] * 3; b.click("#untick"); assert b.js("$('foot').hidden")
            b.js("store.set('pq','0')||($('pq').value='0')"); b.click(".card[data-id='0']"); b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0", 40)
            assert b.js("[$('which').textContent,P.size,shot().sphere,shot().keys.length]") == ["Draft", "1920x1080", False, 1]
            yaw = b.js("shot().keys[0].yaw"); b.drag((400, 300), (520, 300)); assert b.js("shot().keys[0].yaw") < yaw - 5
            b.js("seek(.4)"); b.wait("!video.seeking&&seen===12"); b.click("#addk"); b.drag((400, 300), (300, 340)); assert b.js("[shot().keys.length,dirty]") == [2, True]
            b.key("ArrowLeft"); assert b.js("frameOf(T)") == 11
            for tab in ("flat", "color", "sound", "fix", "info", "help", "objects", "timeline"): b.click(f"[data-tab={tab}]"); assert b.js(f"$('tab-{tab}').offsetHeight") > 0
            assert b.js("[$('tabs').children.length,...['x','y'].map(k=>new Set([...$('tabs').children].map(e=>e.getBoundingClientRect()[k])).size)]") == [6, 1, 6]                  # one under the other; the i is no tab: it opens and closes
            b.click("[data-tab=fix]"); b.click("#infobtn"); assert b.js("[$('tab-info').offsetHeight>0,$('infobtn').getAttribute('aria-pressed'),store.get('tab')]") == [True, "true", "fix"]; b.js("$('infobtn').focus()"); b.key("Enter"); assert b.js("[$('tab-fix').offsetHeight>0,$('tab-info').offsetHeight,$('infobtn').getAttribute('aria-pressed')]") == [True, 0, "false"]; b.click("[data-tab=timeline]")
            assert b.js("$('fognote').textContent").startswith("Not for this clip") and b.js("$('defogs').querySelector('input').disabled")
            path = [{"time": t, "yaw": y, "pitch": -y / 3, "roll": 0, "fov": 60 + y / 2, "distance": 0, "move": m} for t, y, m in ((0, 0, "ease"), (.1, 20, "smooth"), (.2, 50, "smooth"), (.35, 40, "smooth"), (.4, 70, "linear"), (.5, 10, "hold"), (.6, 0, "ease"))]
            move = view.path(path); times = [i / 90 for i in range(60)]
            for t, seen in zip(times, b.js(f"{json.dumps(times)}.map(t=>pathAt({json.dumps(path)},t))")): assert all(abs(seen[k] - getattr(move.at(t), k)) < 1e-9 for k in seen), t       # the page has view.Move once more
            colour = "(gl.finish(),[...(p=>(gl.readPixels(cv.width>>1,cv.height>>1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p),p))(new Uint8Array(4))])"      # a slider shows at once, on the draft too
            before = b.js(colour); b.js("change(()=>setOpt(shot(),'exposure',-100))"); b.wait("lattice.includes('exposure')"); time.sleep(.3); after = b.js(colour); assert after[1] < .7 * before[1] and "quick colours" in b.js("$('which').textContent")
            b.click("#undo"); b.wait(f"{colour}.join()==='{','.join(map(str, before))}'")                                       # as long as a busy computer needs
            b.wait("tiles.size&&!tileQueue.length&&!busy"); x, y = b.js("(r=>(s=>[r.x+s.x,r.y+s.y])(keySpot(1)))($('tl').getBoundingClientRect())")                                     # pictures in the timeline
            b.drag((x, y), (x, y), steps=1)                                               # a keyframe clicked there is alone in the panel
            assert b.js("[selK,$('onekey').offsetHeight>0,$('theshot').offsetHeight,$('onename').textContent]") == [1, True, 0, "Keyframe 2 of 2"]
            b.key("Escape"); assert b.js("[selK,$('onekey').offsetHeight,$('theshot').offsetHeight>0]") == [-1, 0, True]
            side = lambda x: (f"(p=>(gl.readPixels(cv.width*{x},cv.height>>1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p),p[1]))(new Uint8Array(4))"); b.wait("!video.seeking&&seen===12"); left = b.js(side(.4))
            b.js("change(()=>setOpt(shot(),'exposure',-100))"); b.wait("lattice.includes('exposure')&&lookTable()"); b.wait(f"{side(.4)}<{.93 * left}"); b.key("b"); b.wait(f"{side(.4)}>{.97 * left}")
            b.js("setSplit(.2)"); b.wait(f"{side(.4)}<{.93 * left}"); assert not b.js("$('line').hidden"); b.key("b"); b.click("#undo"); assert b.js("split===null&&$('line').hidden||null") is not None
            assert b.js("(l=>$('bar').scrollWidth<=$('bar').clientWidth&&Math.max(...l.map(r=>r.top))<Math.min(...l.map(r=>r.bottom)))([...$('bar').children].filter(e=>e.offsetWidth&&e.offsetHeight).map(e=>e.getBoundingClientRect()))")      # one line
            keys = b.js("JSON.stringify(toProject().shots[0].keys)")
            b.click("#lib"); b.wait("document.querySelector('.tag.warn')"); b.js("location.hash='#0'"); b.wait("C&&shots.length"); assert b.js("[dirty,shot().keys.length]") == [True, 2]     # left without saving
            b.click("#save"); b.wait("!dirty"); b.js("store.set('gone',null)||location.reload()"); time.sleep(.5); b.wait("C&&shots.length&&haveSmall", 20)
            assert b.js("JSON.stringify(toProject().shots[0].keys)") == keys and b.js("[dirty,projectName]") == [False, "a"]
            b.js("location.hash='#1'"); b.wait("$('msg').textContent.includes('cannot be read')")
            assert not b.errors and all(u.startswith((f"http://127.0.0.1:{s.server_address[1]}/", "data:", "blob:")) for u in b.requests)
    finally:
        s.shutdown(); s.server_close(); app.close()


def test_planets_are_made(film, monkeypatch, tmp_path):
    """The small world of a card comes with its strip, or after all strips where those were there before; straight down is its middle"""
    import subprocess, sys
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path)); other = tmp_path / "b.insv"; shutil.copy(film, other); files = [str(film), str(other)]
    cards = lambda: [json.loads(l) for l in subprocess.run([sys.executable, "-m", "instant.draft", "cards", *files], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True, text=True).stdout.splitlines()]
    said = lambda: [(d["n"], k) for d in cards() for k in ("strip", "planet", "bad") if k in d]
    assert said() == [(0, "strip"), (0, "planet"), (1, "strip"), (1, "planet")]; clip = draft.readable(film); made = draft.planet_file(clip); picture = cv2.imread(str(made)); assert picture.shape == (draft.PLANET, draft.PLANET, 3)
    both, n = draft.moment(clip, int((draft.REST + .5) / draft.THUMBS * clip.frames), None); flat = draft.picture(both, draft.table(clip), draft.turns(clip)[n], draft.view.View(pitch=-90., fov=132., distance=1.), (draft.PLANET, draft.PLANET))
    m = draft.PLANET // 2; assert abs(picture[m - 4:m + 4, m - 4:m + 4].mean((0, 1)) - flat[m - 4:m + 4, m - 4:m + 4].mean((0, 1))).max() < 40
    for f in (made, draft.planet_file(draft.readable(other))): f.unlink()
    assert said() == [(0, "strip"), (1, "strip"), (0, "planet"), (1, "planet")] and made.is_file()


def test_around(film, monkeypatch, tmp_path):
    """The small whole sphere for the page's tint: the front is its middle, up is at the top, and it is made once"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path)); clip = draft.readable(film); made = draft.around(clip); all_round = cv2.imread(str(made)); assert all_round.shape == (96, 192, 3)
    both, n = draft.moment(clip, int((draft.REST + .5) / draft.THUMBS * clip.frames), None); turn = draft.turns(clip)[n]
    for yaw, pitch in ((0, 0), (90, 0), (-90, 0), (0, 45), (0, -45)):
        flat = draft.picture(both, draft.table(clip), turn, draft.view.View(yaw=yaw, pitch=pitch, fov=40.), (64, 64)); x, y = 96 + yaw * 192 // 360, 48 - pitch * 96 // 180
        assert abs(flat.mean((0, 1)) - all_round[y - 10:y + 10, x - 10:x + 10].mean((0, 1))).max() < 15, (yaw, pitch)
    at = made.stat().st_mtime_ns; assert draft.around(clip) == made and made.stat().st_mtime_ns == at



@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_small_pictures_after_leaving(film, monkeypatch, tmp_path):
    """A clip left while one of its small pictures is being made: when it is opened again they are made as before"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); folder = tmp_path / "clips"; folder.mkdir()
    for n in "ab": shutil.copy(film, folder / f"{n}.insv")
    s, app = web.server(folder, tmp_path / "out", 0); threading.Thread(target=s.serve_forever, daemon=True).start(); there = "C&&haveSmall&&tableReady&&turns&&seen>=0&&tiles.size&&!tileQueue.length&&!queue.length&&!busy"
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/#0") as b:
            b.wait("C&&shots.length", 40); b.js("store.set('pq','0')||($('pq').value='0')"); b.wait(there, 40)
            assert b.js("tileQueue=[{frame:v3.currentTime<.3?15:3,view:viewAt(T),ratio:ratio(),done(){}}];nextThumb();const at_work=!!busy;leave();location.hash='';at_work"); b.wait("!$('clips').hidden"); b.js("location.hash='#0'"); b.wait(there, 30); assert not b.errors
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

@pytest.fixture
def real(film, monkeypatch, tmp_path):
    """The server on the made-up clip, everything real but that nothing is written outside tmp_path"""
    for k in ("CACHE", "CONFIG", "STATE"): monkeypatch.setenv(f"XDG_{k}_HOME", str(tmp_path / k.lower()))
    monkeypatch.setenv("INSTANT_DECODE", "cpu"); apps = []
    def start(path=film):
        app = web.App(path, tmp_path / "out"); apps.append(app); return app
    yield start
    for a in apps: a.close()

def test_sheet_and_suggestions(real, monkeypatch, tmp_path):
    """Both are the command line's own; a project that is there is never written over"""
    app = real(); f = app.sheet(0); assert web.cv2.imread(str(f)).shape[1] > 1500; at = f.stat().st_mtime_ns; assert app.sheet(0) == f and f.stat().st_mtime_ns == at
    made = []
    def help(args, module):
        made.append(Path(args[3])); assert args[0] == "suggest" and not made[-1].exists(); made[-1].write_text(json.dumps({"instant": 1, "clip": args[1], "shots": [{}, {}]})); return web.subprocess.Popen(["true"], stderr=web.subprocess.PIPE, text=True)
    monkeypatch.setattr(app, "_help", help); assert app.propose(0) == {"name": "a movement", "shots": 2} and app.propose(0)["name"] == "a movement 2" and len(set(made)) == 2 and len(app.projects(0)) == 2

def test_suggestions_when_nothing_moves(real):
    app = real()
    with pytest.raises(ValueError, match="no direction stands out"): app.propose(0)
    assert not app.projects(0) and not app.proposing.locked()

def test_date_is_written_only_as_shown(dated, real, tmp_path):
    """On a copy of a made-up clip"""
    clip = Path(shutil.copy2(dated, tmp_path / dated.name)); small = tmp_path / "LRV_20181006_223138_01_001.lrv"; shutil.copy2(dated, small); before = clip.read_bytes(); app = real(clip); same = lambda: clip.read_bytes() == before == small.read_bytes()
    shown = app.date(0, {"set": "2026", "small": True}); assert [f["new"] for f in shown["files"]] == ["2026-10-06 22:31:38"] * 2 and shown["small"] == small.name and same()
    for o in ({"set": "2026", "small": True}, {"set": "2026", "small": True, "confirm": "x"}, {"set": "2025", "small": True, "confirm": shown["confirm"]}, {"set": "2026", "confirm": shown["confirm"]}, {"set": "2026", "undo": True, "confirm": shown["confirm"]}, {"confirm": shown["confirm"]}):
        with pytest.raises(ValueError): app.redate(0, o)
        assert same()
    yes = {"set": "2026", "small": True, "confirm": shown["confirm"]}
    for state in ("waiting", "running"):
        app.jobs[1] = {"state": state, "source": clip.resolve(), "process": None}
        with pytest.raises(ValueError, match="a render uses this file"): app.redate(0, yes)
        assert same()
    app.jobs.clear(); app.dating = clip.resolve()
    with pytest.raises(ValueError, match="being written"): app.add({"clip": 0, "project": {"shots": [{"start": 0, "end": .3}]}})
    app.dating = None; r = app.redate(0, yes); assert (r["date"], r["time"], r["undo"], len(r["written"])) == ("2026-10-06", "22:31:38", True, 2) and app.cards[0]["date"] == "2026-10-06" and app.about(0)["date"] == "2026-10-06" and app.dating is None and not app.writing.locked()
    with pytest.raises(ValueError, match="not the change that was shown"): app.redate(0, yes)                             # the same once more is another change
    back = app.date(0, {"undo": True, "small": True}); assert len(back["files"]) == 2; r = app.redate(0, {"undo": True, "small": True, "confirm": back["confirm"]}); assert same() and not r["undo"]

def test_sphere_page(site):
    f = site.out / "b.mp4"; f.parent.mkdir(exist_ok=True)
    def render_(view):
        site("POST", "/api/jobs", {"clip": 0, "name": "b", "make": "film", "project": {"shots": [{"name": "x", "start": 0, "end": 1, "view": view}]}}, **X); return wait(site, "done")
    j = render_(None); assert j["sphere"]; code, page = site("GET", f"/sphere/{j['id']}/0/"); name = j["files"][0]; assert code == 200 and f'NAME="{name}"'.encode() in page
    assert site("GET", f"/sphere/{j['id']}/0/{name}")[1] == b"0123456789" and site("GET", f"/sphere/{j['id']}/0/other.mp4")[0] == 404
    j = render_("perspective"); assert not j["sphere"] and site("GET", f"/sphere/{j['id']}/0/")[0] == 404

class Networks:
    """Stands in for finding.py: what it was asked, and answers"""
    def __init__(self, *answers): self.asked, self.answers = [], list(answers)
    def __call__(self, task):
        self.asked.append(task); a = self.answers.pop(0)
        if isinstance(a, type): raise a
        return {"looked": {"flowstate": True, "lock": False, "accessory": None, "plain": False}, **a}

def test_finding(site, monkeypatch):
    """The file is written when a search ends; a path is worked out once; renamed and used ones are no suggestions"""
    app = lambda name, *body: json.loads(site(*(("POST",) if body else ("GET",)), f"/api/{name}", *body, **(X if body else {}))[1])
    a, b = thing("a", sight(1, 10, 0)), thing("b", sight(1, 50, 5)); path = {**a, "name": "old", "seen": [[0, 2]], "sights": [sight(0, 5, 0), sight(2, 20, 0)]}
    key = [{"time": 0, "yaw": 5, "pitch": 0, "move": "smooth"}]; net = Networks({"objects": [a, b]}, {"objects": [path]}, {"keys": key}, {"keys": key}, web.Stopped)
    monkeypatch.setattr(web.App, "_ask", net); stretch = {"at": 1, "start": 0, "end": 2, "id": "a"}
    assert app("find/0/p", {"do": "suggest", "at": 1}) == {"objects": ["a", "b"]} and [o["suggested"] for o in app("objects/0/p")["objects"]] == [True, True]
    app("objects/0/p", {"rename": "a", "name": " Mia "}); assert [(o["name"], o.get("suggested")) for o in app("objects/0/p")["objects"]] == [("Mia", None), ("b", True)]
    r = app("find/0/p", {"do": "track", **stretch}); assert r["keys"] == key and [t["do"] for t in net.asked] == ["suggest", "follow", "keys"] and [o["name"] for o in app("objects/0/p")["objects"]] == ["Mia", "b"]
    r = app("find/0/p", {"do": "follow", **stretch, "keep": {"yaw": 3, "fov": 80}}); assert (r["start"], r["end"]) == (1, 2) and net.asked[-1]["do"] == "keys" and net.asked[-1]["keep"]["yaw"] == 3       # known by now
    assert app("find/0/p", {"do": "suggest", "at": 1}) == {"stopped": True} and app("find")["finding"] is None
    gone = app("objects/0/p")["objects"][1]; assert len(app("objects/0/p", {"remove": ["b"]})["objects"]) == 1 and len(app("objects/0/p", {"add": [gone]})["objects"]) == 2
    for body in ({"do": "x"}, {"do": "suggest", "at": 99}, {"do": "track", **stretch, "id": "none"}, {"do": "mark", "at": 1, "clicks": [["a", 1]]}): assert site("POST", "/api/find/0/p", body, **X)[0] == 400
    (site.out / "projects/q.objects.json").write_text(json.dumps(objects_of("other.insv"))); assert site("POST", "/api/objects/0/q", {"remove": []}, **X)[0] == 400

def test_finding_process(film, monkeypatch, tmp_path):
    """The real process: it says what is missing, makes pictures without networks, and is started again when it has gone"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_MODELS", str(tmp_path)); app = web.App(film, tmp_path / "out")
    try:
        with pytest.raises(ValueError, match="models.py|--extra track"): app.find(0, "p", {"do": "suggest", "at": 0})
        assert app.found is None; app.change_things(0, "p", {"add": [thing("a", sight(0, 10, 0))]}); first = app.finder
        f = app.thing_picture(0, "p", "a"); assert web.cv2.imread(str(f)).shape == (160, 160, 3) and app.finder is first
        first.stdin.close(); first.wait(10); f.unlink(); assert app.thing_picture(0, "p", "a").is_file() and app.finder is not first
    finally: app.close()

def test_outlines_between_looks(film, monkeypatch, tmp_path):
    """Made by a process of its own, kept, and stopped for a search, a render or by the page"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); app = web.App(film, tmp_path / "out"); at = synthetic.MARKS["red"][:2]; ask = {"at": .5, "start": 0, "end": 1}
    try:
        assert app.between(0, "p", ask) == {"state": "none"}                                                     # no small copy yet
        c = app.clip(0); web.draft.make(c); last = (c.frames - 1) / 30; app.change_things(0, "p", {"add": [thing("a", sight(0, *at), sight(round(last, 3), *at), seen=((0, 1),)), thing("b", sight(0, 9, 9))]})
        def whole():
            got, r = [], {}
            for _ in range(600):
                r = app.between(0, "p", {**ask, "run": r.get("run"), "since": r.get("next", 0)}); got += r["gaps"]
                if r["state"] != "running": return r, got
                time.sleep(.1)
        r, [g] = whole(); assert (r["state"], r["done"], r["of"], g["id"], g["from"], g["to"], len(g["frames"])) == ("done", 1, 1, "a", 0, c.frames - 1, c.frames - 2)
        for f in g["frames"]:
            v = np.reshape(f[0], (-1, 2)) / 100; assert abs(v.min(0) + v.max(0) - 2 * np.array(at)).max() < 2 and 5 < np.ptp(v[:, 1]) < 11                # it stands still
        app.fill = None; files = list((tmp_path / "cache").rglob("between-*.json")); when = files[0].stat().st_mtime_ns; assert len(files) == 1 and whole()[1] == [g] and files[0].stat().st_mtime_ns == when
        files[0].unlink(); app.fill = None; app.between(0, "p", ask); p = app.fill["process"]; app.found = {"clip": 0}; assert app.between(0, "p", ask)["state"] == "waiting" and p.wait(10) and not files[0].exists(); app.found = None
        app.between(0, "p", ask); p = app.fill["process"]; assert app.between(0, "p", {"stop": True}) == {"state": "stopped"} and p.wait(10)
        app.jobs[9] = {"state": "running", "process": None}; assert app.between(0, "p", ask)["state"] == "waiting"; app.jobs.clear()
    finally: app.close()

def test_other_stabilisation():
    """An object lands where the same place of the camera's picture is with the other stabilisation"""
    from instant import finding, objects, sphere
    turn = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float); a, b = np.broadcast_to(np.eye(3), (9, 3, 3)), np.broadcast_to(turn, (9, 3, 3))
    o = objects.Object.of(thing("a", sight(.1, 20, 10))); [t] = finding.turned([o], a, b, 30)
    assert np.allclose(t.sights[0][1].aim @ turn.T, o.sights[0][1].aim, atol=1e-6) and np.allclose(finding.turned([t], b, a, 30)[0].sights[0][1].outline, o.sights[0][1].outline)

@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_boundaries_in_the_browser(film, monkeypatch, tmp_path):
    """The lines lie round the marks of the made-up clip in every view, whatever the stabilisation; a click selects"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); at = synthetic.MARKS
    (tmp_path / "out/projects").mkdir(parents=True); still = [thing(n, sight(0, *at[n][:2]), sight(.6, *at[n][:2])) for n in ("red", "yellow", "magenta", "cyan")]
    moving = thing("moving", sight(.1, 20, 0), sight(.3, 40, 20), sight(.7, -5, 5), seen=((.1, .4), (.6, .8)))
    changing = thing("changing", *({**sight(t, 0, -40), "width": w, "height": h, "outline": [[-w / 2, -40 - h / 2], [w / 2, -40 - h / 2], [w / 2, -40 + h / 2], [-w / 2, -40 + h / 2]]} for t, w, h in ((.1, 4, 20), (.9, 20, 8))), seen=((.1, .9),))
    (tmp_path / "out/projects/a.objects.json").write_text(json.dumps(objects_of("a.insv", *still, moving, changing)))
    s, app = web.server(film, tmp_path / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        between, app.between = app.between, lambda *a: {"state": "waiting"}                     # first as it is before the outlines for playing are made
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
            b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0&&Objects.marks.length", 40); b.choose("#pq", "0")
            where = """(name=>{const [r,g,h]=%s[name][2],W=cv.width,H=cv.height,p=new Uint8Array(4*W*H);gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,p);let n=0,x=0,y=0;const m=Objects.marks.find(m=>m.o.name===name);
                if(!m)return null;const k=W/cv.clientWidth,q=m.box.map(v=>v*k);for(let j=0;j<H;j++)for(let i=0;i<W;i++){const o=4*((H-1-j)*W+i);if(Math.abs(p[o]-r)+Math.abs(p[o+1]-g)+Math.abs(p[o+2]-h)<110&&i>q[0]-60&&i<q[2]+60&&j>q[1]-60&&j<q[3]+60){n++;x+=i;y+=j}}
                return[x/n-(q[0]+q[2])/2,y/n-(q[1]+q[3])/2,q[2]-q[0],q[3]-q[1],n]})""" % json.dumps({k: v for k, v in at.items()})
            def fits(name, **v):
                b.js(f"(k=>{{Object.assign(shot(),{{panini:!!k.panini,sphere:!!k.sphere}});shot().keys=[{{time:0,yaw:0,pitch:0,roll:0,fov:60,distance:0,move:'ease',speed:1,...k}}];refresh();fitCanvas()}})({json.dumps(v)})"); time.sleep(.35)
                dx, dy, w, h, n = b.js(f"new Promise(done=>requestAnimationFrame(()=>{{done({where}('{name}'))}}))"); assert max(abs(dx), abs(dy)) < 2 + .1 * max(w, h) and .5 < n / (w * h * .785) < 1.25, (name, v, dx, dy, w, h, n)
            def steadied(how):                                                    # the page names the new one first and then loads its turns
                new = not b.js("geometry").startswith(how); b.js("window.before=turns"); b.js(f"change(()=>setOpt(shot(),'flowstate',{json.dumps(how == 'flowstate')}))")
                b.wait(f"geometry.startsWith('{how}')&&turns&&({json.dumps(not new)}||turns!==before)"); time.sleep(.5)
            b.js("seek(.5)"); b.wait("!video.seeking&&seen===15")
            for steady in ("flowstate", "unstabilised"):
                steadied(steady)
                fits("red", yaw=10, pitch=8, roll=20); fits("magenta", yaw=175, pitch=10)
                if steady == "flowstate": fits("yellow", yaw=70, fov=100); fits("cyan", yaw=-80, fov=75, distance=.8); fits("yellow", yaw=60, fov=80, distance=.6, panini=True); fits("cyan", sphere=True)
            steadied("flowstate"); fits("red", yaw=0)
            there = lambda t: b.js(f"(m=>m&&m.middle.map(x=>+x.toFixed(3)))(Objects.boundary({json.dumps(moving)},{t}))"); assert there(.05) is None and there(.5) is None and there(.9) is None and there(.7) == there(.65) == [-.087, .087, -.992]
            half = np.array(there(.2)); assert 25 < np.degrees(np.arctan2(half[0], -half[2])) < 33 and 9 < np.degrees(np.arcsin(half[1])) < 12                                         # half the way, on the sphere
            box = lambda t, whole="false": b.js(f"(m=>m&&[m.box[2]-m.box[0],m.box[3]-m.box[1]])(Objects.marked({t},{{...viewAt(T),pitch:-40,whole:{whole}}},ratio(),15,1600,900).find(m=>m.o.name==='changing'))")      # its sides, at any time
            for whole in ("false", "true"):
                sides = np.array([box(t, whole) for t in np.linspace(.1, .9, 33)]); assert abs(np.diff(sides, axis=0)).max() < 1.6 * abs(sides[-1] - sides[0]).max() / 32 and sides[0][1] > 2 * sides[-1][1] and sides[-1][0] > 3 * sides[0][0]      # no jump half-way
            assert box(.05) is None and box(.95) is None and b.js("Objects.outlined") == 1
            b.js("window.least=[1,1];(function look(){const i=playing()?0:1;least[i]=Math.min(least[i],Objects.outlined);requestAnimationFrame(look)})()"); b.choose("#rate", "0.25"); b.js("seek(.1)"); b.wait("!video.seeking&&seen===3"); b.click("#play"); b.wait("least[0]===0")            # boxes while it plays,
            b.js("video.pause()"); b.wait("!playing()&&Objects.outlined===1"); b.js("least[1]=1;seek(T>.3?.1:.4)"); b.wait("least[1]<.7&&Objects.outlined===1"); b.js("seek(.5)"); b.wait("!video.seeking&&seen===15&&Objects.outlined===1")
            app.between = between; b.wait("Objects.fine.size===6&&Objects.fine.get('red').has(15)", 60); assert box(.05) is None and b.js("Objects.fine.get('moving').has(15)") is False and there(.5) is None                # none where it is out of sight
            fits("red", yaw=10, pitch=8, roll=20); b.js("least[0]=1;most=0;(function look(){if(playing())most=Math.max(most,Objects.outlined);requestAnimationFrame(look)})()"); b.js("seek(.1)"); b.wait("!video.seeking&&seen===3"); b.click("#play"); b.wait("most===1"); b.js("video.pause()"); b.js("seek(.5)"); b.wait("!video.seeking&&seen===15&&Objects.outlined===1"); fits("red", yaw=0)      # now they play, too
            middle = b.middle("#gl"); keys = b.js("JSON.stringify(shot().keys)"); b.drag(middle, middle, 0); assert b.js("Objects.picked") == "red" and b.js("JSON.stringify(shot().keys)") == keys
            b.click("[data-tab=objects]"); assert b.js("document.querySelector('.thing.sel input').value") == "red" and b.js("document.querySelectorAll('.thing').length") == 6
            b.drag(middle, (middle[0] + 60, middle[1])); assert b.js("shot().keys.length") == 2 and b.js("Objects.picked") == "red"                                                   # a drag that begins on an object steers
            b.click(".thing:nth-child(2) button"); assert b.js("Objects.picked") == "yellow"; b.click("[data-style=off]"); b.wait("$('marks').hidden&&!Objects.marks.length&&store.get('marks')==='off'"); b.click("[data-style=box]")
            b.click("#play"); time.sleep(.4); assert b.js("Objects.marks.length") >= 0 and not b.errors
    finally:
        s.shutdown(); s.server_close(); app.close()


@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_objects_tab(film, monkeypatch, tmp_path):
    """Marking by clicks and a box, aiming, tracking, undo; only the networks are stood in for"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); at = synthetic.MARKS["red"][:2]
    made = {**thing("m", sight(.5, *at), seen=((.5, .5),)), "by": "marked"}; path = {**made, "seen": [[0, 1]], "sights": [sight(0, *at), sight(1, *at)]}; real, asked = web.App._ask, []
    def ask(app, task):
        asked.append(task); done = {"mark": [made], "follow": [path]}.get(task["do"])
        return real(app, task) if not done else {"objects": done, "looked": {"flowstate": True, "lock": False, "accessory": None, "plain": False}}
    monkeypatch.setattr(web.App, "_ask", ask); monkeypatch.setattr(web.finder, "missing", lambda: "")
    s, app = web.server(film, tmp_path / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
            b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0", 40); b.choose("#pq", "0"); b.js("seek(.5)"); b.wait("!video.seeking&&seen===15"); b.click("[data-tab=objects]"); b.wait("!$('omark').disabled")
            b.js(f"change(()=>Object.assign(shot().keys[0],{{yaw:{at[0] - 15},pitch:{at[1] + 5}}}))"); time.sleep(.3); before = b.js("JSON.stringify(shot().keys)")
            x, y = b.js(f"(p=>{{const r=cv.getBoundingClientRect();return[r.left+p[0]*r.width,r.top+p[1]*r.height]}})(Objects.place(viewAt(T),ratio(),{at[0]},{at[1]}))"); idle = "!$('osuggest').disabled"
            b.click("#omark"); b.drag((x, y), (x, y), 0); b.wait(f"document.querySelectorAll('.thing').length===1&&{idle}"); [c] = asked[0]["clicks"]; assert abs(c[0] - at[0]) < .3 and abs(c[1] - at[1]) < .3 and c[2] is True and asked[0]["id"] is None
            b.click("#oadds button:nth-child(2)"); b.drag((x + 90, y), (x + 90, y), 0); time.sleep(.3); b.wait(idle); assert [c[2] for c in asked[-1]["clicks"]] == [True, False] and asked[-1]["id"] == "m"
            b.click("#onext"); b.drag((x - 50, y - 50), (x + 50, y + 50)); time.sleep(.3); b.wait(idle); assert len(asked[-1]["box"]) == 4 and not asked[-1]["clicks"]; b.click("#odone"); assert b.js("JSON.stringify(shot().keys)") == before
            press = lambda what: b.js(f"[...document.querySelectorAll('.thing button')].find(b=>(b.textContent||b.ariaLabel)==='{what}').click()"); off = lambda: b.js(f"(k=>Math.hypot(k.yaw-{at[0]},k.pitch-{at[1]}))(viewAt(T))")
            assert off() > 10; press("Aim"); assert off() < .2 and b.js("shot().keys.length") == 2; b.click("#undo"); assert b.js("JSON.stringify(shot().keys)") == before
            press("Track shot"); b.wait(f"$('thingnote').textContent.startsWith('The camera keeps')&&{idle}"); assert [t["do"] for t in asked if t["do"] in ("follow", "keys")] == ["follow", "keys"] and off() < 1
            b.wait("[...document.querySelectorAll('.thing img')].every(i=>!i.hidden)"); b.click("#undo"); assert b.js("JSON.stringify(shot().keys)") == before; press("Remove"); b.wait("!document.querySelector('.thing')"); b.click("#oback"); b.wait("document.querySelector('.thing')"); assert not b.errors
    finally:
        s.shutdown(); s.server_close(); app.close()


def test_address_through_a_pipe(tmp_path):
    """A script that starts the server reads the address from it"""
    import select, subprocess, sys
    (tmp_path / "a.insv").touch()
    p = subprocess.Popen([sys.executable, "-m", "instant.cli", "web", str(tmp_path), "--out", str(tmp_path / "out"), "--port", "0"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        assert select.select([p.stdout], [], [], 20)[0] and p.stdout.readline().startswith(b"http://127.0.0.1:")
    finally:
        p.terminate()
        p.wait(10)
        p.stdout.close()


@pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
def test_shape_buttons(film, monkeypatch, tmp_path):
    """The picture takes the shape of the output and keeps the shorter side; one undo takes it back"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    s, app = web.server(film, tmp_path / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
            b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0", 40); b.choose("#pq", "0")
            state = "[P.size,$('size').value,cv.clientWidth/cv.clientHeight,[...$('shapes').children].filter(x=>x.classList.contains('on')).map(x=>x.textContent).join()]"
            def is_(size, on):
                got = b.js(state); w, h = map(int, size.split("x")); assert got[:2] == [size, f"flat:{size}"] and abs(got[2] - w / h) < .01 and got[3] == on, got
            fov = lambda: b.js("shots[0].keys[0].fov"); first = fov(); wide = 2 * math.degrees(math.atan(math.tan(math.radians(first / 2)) * 16 / 9))
            is_("1920x1080", "16:9"); b.click("[data-shape='9:16']"); is_("1080x1920", "9:16"); assert abs(fov() - wide) < 1e-6          # as wide now as it was high
            b.click("[data-shape='16:9']"); assert abs(fov() - first) < 1e-6; b.click("[data-shape='9:16']"); assert b.js("toProject().size") in ("1080x1920", [1080, 1920]); b.shot(tmp_path / "tall.png")
            b.click("[data-shape='1:1']"); is_("1080x1080", "1:1"); b.choose("#size", "flat:2160x3840"); is_("2160x3840", "9:16"); b.click("[data-shape='16:9']"); is_("3840x2160", "16:9")
            b.click("[data-shape='4:3']"); is_("2880x2160", "4:3"); b.click("[data-shape='3:4']"); is_("2160x2880", "3:4"); b.click("[data-shape='16:9']"); b.choose("#size", "flat:1080x1352"); is_("1080x1352", ""); b.click("#undo"); is_("3840x2160", "16:9")
            b.click("[data-shape='1:1']"); b.choose("#size", "sphere:5760x2880"); assert b.js(state)[3] == "" and b.js("shot().sphere"); b.click("[data-shape='9:16']"); is_("2160x3840", "9:16"); assert not b.js("shot().sphere")
    finally: s.shutdown(); s.server_close(); app.close()
