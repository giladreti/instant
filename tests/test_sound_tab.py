"""Music on the web page: which files the server takes and gives out, and the Sound tab with its strip in a browser"""
import http.client
import io
import json
import shutil
import threading
import time
import wave

import numpy as np
import pytest

import browser
from instant import project, web
from test_music import heard, stereo, ticks, tune, write
from test_project import at
from test_web import X, film, site, wait          # noqa: F401, film and site are fixtures


def send(port, name, data, headers=X):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20); c.request("POST", "/api/song?name=" + name, data, headers); r = c.getresponse(); got = r.status, json.loads(r.read()); c.close(); return got


@pytest.fixture
def port(site): return site.__closure__[[*site.__code__.co_freevars].index("s")].cell_contents.server_address[1]


def test_a_song_is_sent_and_kept_beside_the_projects(site, port, tmp_path):
    data = write(tmp_path / "a.wav", ticks(1)).read_bytes(); home = site.out / "projects/music"
    code, s = send(port, "..%2F..%2Fmy%20song.wav", data); assert code == 200 and s["name"] == "_.._my song.wav" and s["file"] == "music/_.._my song.wav" and [p.name for p in home.iterdir()] == [s["name"]] and not list(tmp_path.glob("*song*"))
    assert send(port, "..%2F..%2Fmy%20song.wav", data)[1] == s                                      # the same once more
    assert send(port, "..%2F..%2Fmy%20song.wav", write(tmp_path / "b.wav", ticks(2)).read_bytes())[1]["name"] == "_.._my song 2.wav"
    about = json.loads(site("GET", "/api/song/0")[1]); assert about["seconds"] == 1 and len(about["peaks"]) == 100 and max(about["peaks"]) > 100
    with wave.open(io.BytesIO(site("GET", "/api/samples/0")[1])) as f: assert (f.getframerate(), f.getnchannels(), f.getnframes()) == (48000, 2, 48000)
    assert site("GET", "/api/samples/0", Range="bytes=4-7")[0] == 206


def test_only_what_was_chosen_is_given_out(site, port, tmp_path):
    """No request can name a file: neither for its bytes nor for its sound"""
    secret = write(tmp_path / "secret.wav", ticks(1)); text = tmp_path / "secret.txt"; text.write_text("x")
    for path in ("/api/song/0", "/api/samples/0", "/api/samples/-1", "/api/samples/..%2Fa", f"/api/samples/{secret}", f"/api/samples?file={secret}", f"/api/song?name={secret}"): assert site("GET", path)[0] in (400, 404), path
    assert site("GET", "/api/songs") == (200, b"[]")
    for file in (str(secret), "../../secret.wav", "music/../../../secret.wav", str(text), "/etc/passwd"):
        for path, body in (("/api/project/0", {"name": "p", "project": {"shots": [{}], "music": [{"file": file}]}}), ("/api/jobs", {"clip": 0, "project": {"shots": [{}], "music": [{"file": file}]}})):
            code, said = site("POST", path, body, **X); assert code == 400 and b"was not chosen here" in said, (file, said)
    assert site("GET", "/api/songs") == (200, b"[]") and not site.seen
    assert send(port, "a.wav", secret.read_bytes(), {})[0] == 403 and send(port, "notes.txt", b"hello")[0] == 400 and not list((site.out / "projects/music").iterdir())          # no sound in it: not kept
    (site.out / "projects/agent.json").write_text(json.dumps({"instant": 1, "clip": str(tmp_path / "a.insv"), "shots": [{}], "music": [{"file": "../../secret.wav"}, {"file": 5}]}))          # but a person or an agent may write one on the disk
    [s] = json.loads(site("GET", "/api/songs")[1]); assert s["file"] == str(secret) and json.loads(site("GET", "/api/project/0/agent")[1])["music"][0]["file"] == str(secret) and site("GET", "/api/samples/0")[0] == 200


def test_render_with_music(site, port, tmp_path, monkeypatch):
    plans = []; begin = web.App._begin; monkeypatch.setattr(web.App, "_begin", lambda self, j: (plans.append(j), begin(self, j))[1])
    send(port, "s.wav", write(tmp_path / "s.wav", ticks(1)).read_bytes()); two = {"shots": [{"name": "a", "end": 1}, {"name": "b", "view": "perspective", "start": 2, "end": 3}], "music": [{"file": "music/s.wav", "repeat": True}]}
    code, said = site("POST", "/api/jobs", {"clip": 0, "project": two, "make": "shots", "shots": ["b"], "size": "640x360"}, **X); assert code == 200, said
    wait(site, "done"); assert plans[0]["words"] == ["shots", "b", "--size=640x360"] and plans[0]["plan"]["music"] == [{"file": str(site.out / "projects/music/s.wav"), "repeat": True}]
    for o in (two, {"shots": [{"options": {"sound-level": 50}}]}, {"shots": [{"options": {"sound-wind": 0}}]}): code, said = site("POST", "/api/jobs", {"clip": 0, "project": o, "copy": True}, **X); assert code == 400 and b"copied sound" in said
    assert site("POST", "/api/jobs", {"clip": 0, "project": two, "size": "wide"}, **X)[0] == 400
    p = project.check({"instant": 1, "clip": str(tmp_path / "a.insv"), **two}, site.out / "projects", (640, 360), only=["b"]); assert p.shots[0].size == (640, 360) and p.shots[0].before == 30 and p.frames == 60


def test_in_the_browser(film, monkeypatch, tmp_path):
    """Choose a song, drag and trim it, undo, hear it in time with the picture, save, come back, render"""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache")); monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config")); monkeypatch.setenv("INSTANT_MODELS", str(tmp_path)); folder = tmp_path / "clips"; folder.mkdir(); shutil.copy(film, folder / "a.insv")
    song, _ = tune(120, 8); write(tmp_path / "tune.wav", song); write(tmp_path / "ticks.wav", ticks(4))
    s, app = web.server(folder, tmp_path / "out", 0); threading.Thread(target=s.serve_forever, daemon=True).start()
    def choose(b, file):
        b.call("DOM.setFileInputFiles", files=[str(file)], objectId=b.call("Runtime.evaluate", expression="$('songfile')")["result"]["objectId"])
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/#0") as b:
            b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0", 40); b.js("store.set('pq','0')||($('pq').value='0')"); assert not b.js("$('mt').hidden") and b.js("toProject().music===undefined"); b.click("[data-tab=sound]")
            b.js("change(()=>{const s=shot();s.end=.6;s.cuts=[[.2,.4]];s.keys=[{...s.keys[0],speed:.5},{...s.keys[0],time:.5,speed:1}];for(let i=2;i<9;i++)shots.push({...structuredClone(s),name:'s'+i,cuts:i%2?[]:[[.3,.45]],start:i%3?0:.1})})")
            # the page's film is the one that is rendered, frame for frame
            plan = app.check(0, b.js("toProject()")); told = b.js("Sound.film().all.map(s=>[s.at,s.frames,s.list.map(q=>[q.first,q.many,q.speed,q.frames])])")
            assert told == [[x.before, x.frames, [[q.first, q.many, float(q.speed), len(q.shown)] for p in x.pieces for q in p]] for x in plan.shots] and b.js("Sound.film().frames") == plan.frames > 100
            for n in (0, 7, plan.frames - 1): assert b.js(f"(q=>[q.shot,Math.round(q.t*C.fps)])(Sound.clipAt({n}/C.fps))") == next([i, [f for p in x.pieces for q in p for f in q.shown][n - x.before]] for i, x in enumerate(plan.shots) if n < x.before + x.frames)
            choose(b, tmp_path / "tune.wav"); b.wait("P.music.length&&[...Sound.data.values()][0].seconds"); end = plan.frames / 30
            assert b.js("JSON.stringify(toProject().music)") == '[{"file":"music/tune.wav","fade":[0,1]}]' and b.js("Sound.hearing&&undoStack.length") == 2
            r = b.js("(r=>[r.x,r.y,r.width])($('mt').getBoundingClientRect())"); X_ = lambda t: r[0] + t / end * r[2]; y = r[1] + 14; near = .06; get = lambda: b.js("(m=>[m.at,m.from,m.length])(P.music[0])")
            b.drag((X_(1), y), (X_(1.7), y)); assert get() == [pytest.approx(.7, abs=near), 0, None]                                                                       # moved
            b.drag((X_(.7) + 2, y), (X_(1.3) + 2, y)); assert get() == [pytest.approx(1.3, abs=near), pytest.approx(.6, abs=near), None]                                       # its beginning trimmed: the song stays where it is
            b.drag((X_(end) - 2, y), (X_(end - 1) - 2, y)); m = get(); assert m[2] == pytest.approx(end - 1 - m[0], abs=near) and b.js("toProject().music[0].length") == m[2]                      # its end
            b.click("#undo"); assert get()[2] is None; b.click("#undo"); b.click("#undo"); assert get() == [0, 0, None]; b.click("#redo"); assert get()[0] == pytest.approx(.7, abs=near)
            b.js("seek(0)"); x = b.js("Sound.clipAt(2)"); b.click("#songhere"); assert get()[0] == 0; b.drag((X_(2), r[1] + 8), (X_(2), r[1] + 8), 0); assert b.js("sel") == x["shot"] and abs(b.js("frameOf(T)") - x["t"] * 30) < 2           # a click goes to that moment
            b.click("#songmore summary"); b.choose("#songfrom", "0.5"); b.choose("#songlength", "3"); b.choose("#songat", "0.25"); b.choose("#songlevel input[type=number]", "60"); b.choose("#songin", "0.2"); b.click("#songrepeat"); b.click("#songduck")
            want = {"file": "music/tune.wav", "at": .25, "from": .5, "length": 3, "level": 60, "fade": [.2, 1], "repeat": True, "duck": 70}; assert b.js("toProject().music") == [want]
            b.choose("#ownlevel input[type=number]", "30"); b.click("#soundall"); assert b.js("toProject().options['sound-level']") == 30; b.js("showTab('timeline')"); assert not b.js("$('mt').hidden")
            # the parts of the clip's own sound: how to get the network, and then the levels
            b.click("[data-tab=sound]"); b.wait("$('cleannote').textContent.includes('tools/sound/model.py')"); assert b.js("[...$('cleanup').querySelectorAll('input')].map(i=>i.disabled)") == [True] * 6
            monkeypatch.setattr(web.soundclean, "missing", lambda: ""); b.js("Sound.load()"); b.wait("$('cleannote').textContent.includes('taken apart, once')"); b.choose("#cleanup div:nth-child(2) input[type=number]", "0"); b.choose("#cleanup div:nth-child(1) input[type=number]", "150")
            assert b.js("(o=>[o['sound-wind'],o['sound-voices'],o['sound-rest']])(shot().options)") == [0, 150, None]; b.wait("$('cleannote').textContent.includes('sound apart')"); b.click("#soundall"); assert b.js("toProject().options['sound-wind']") == 0 and app.check(0, b.js("toProject()")).shots[1].options.sound_voices == 150
            b.js("change(()=>{for(const s of shots)for(const k of ['sound-wind','sound-voices'])delete s.options[k]})")
            # playing through the whole film: the song is where the picture is
            b.js("change(()=>{P.music[0]={...P.music[0],at:0,from:0,length:null,repeat:false,duck:0,fade:[0,0]};shots.splice(1);shots[0].cuts=[];shots[0].end=C.length;shots[0].keys=[{...shots[0].keys[0],time:0,speed:.5}];sel=0})"); b.choose("#rate", "0.25"); b.js("seek(0)"); b.wait("!video.seeking&&seen===0"); b.click("#play"); b.wait("Sound.players[0]&&!Sound.players[0].paused&&video.volume<.31"); off = []
            while b.js("playing()"): off.append(b.js("(t=>t===null?null:Sound.players[0].currentTime-t)(Sound.filmAt(0,video.currentTime-.01))")); time.sleep(.03)
            off = [abs(x) for x in off if x is not None]; assert len(off) > 10 and np.median(off[len(off) // 2:]) < .04, off; b.choose("#rate", "1"); b.wait("Sound.players[0].paused")
            # saved, and there again; the same song a second time from the list
            b.click("#save"); b.wait("!dirty"); saved = json.loads((tmp_path / "out/projects/a.json").read_text()); assert saved["music"] == [{"file": "music/tune.wav", "level": 60}] and project.check(saved, tmp_path / "out/projects").music[0].song.samples == 8 * 48000
            b.js("store.set('gone',null)||location.reload()"); time.sleep(.5); b.wait("C&&shots.length&&haveSmall&&P.music.length&&[...Sound.data.values()][0]?.seconds", 30); b.click("[data-tab=sound]"); assert b.js("toProject().music") == saved["music"] and not b.js("dirty")
            assert b.js("!$('songmore').open&&!$('songs').children.length"); b.click("#songmore summary"); b.click("#addmenu summary"); b.click("#oldsongs button"); assert b.js("P.music[1].file") == "music/tune.wav"; assert b.js("[P.music.length,$('songs').children.length]") == [2, 2]; b.click("#songdel"); assert b.js("P.music.length") == 1
            (tmp_path / "x.mp3").write_bytes(b"no song"); choose(b, tmp_path / "x.mp3"); b.wait("$('songnote').textContent.includes('no sound')"); assert b.js("P.music.length") == 1
            b.js("P.music[0].at=90"); b.click("#save"); b.wait("$('msg').textContent.includes('music 1 at: 90 is not before the end of the film')"); assert b.js("$('songat').classList.contains('wrong')"); b.js("P.music[0].at=0")
            # and rendered
            choose(b, tmp_path / "ticks.wav"); b.wait("P.music.length===2&&[...Sound.data.values()].every(d=>d.seconds)"); b.js("change(()=>{P.music.shift();Object.assign(P.music[0],{at:.25,fade:[0,0]});P.size='512x256';for(const s of shots)Object.assign(s.options,{plain:true,stitch:'template',sound:'none'})})")
            b.click("#render summary"); b.click("#rall"); b.wait("document.querySelector('.job a')", 90); got = heard(stereo(next((tmp_path / "out").glob("a/*.mp4")))); assert [k for _, k in got][:3] == [0, 1, 2] and all(abs(i - (k + 1) * 12000) < 30 for i, k in got), got
            assert not b.errors
    finally:
        s.shutdown(); s.server_close(); app.close()


def test_speakers(film, monkeypatch, tmp_path):
    """One at each volume and one under the picture: a click silences, another brings back what it was. Projects say it as before"""
    for k in "CACHE", "CONFIG": monkeypatch.setenv(f"XDG_{k}_HOME", str(tmp_path / k))
    monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setattr(web.soundclean, "missing", lambda: ""); monkeypatch.setattr(web.App, "take_apart", lambda self, n, pieces: {"ready": [], "left": 1, "of": 2}); folder = tmp_path / "clips"; folder.mkdir(); shutil.copy(film, folder / "a.insv")
    s, app = web.server(folder, tmp_path / "out", 0); threading.Thread(target=s.serve_forever, daemon=True).start(); app.add_song("t.wav", open(write(tmp_path / "t.wav", ticks(1)), "rb"), (tmp_path / "t.wav").stat().st_size)
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/#0") as b:
            b.wait("C&&haveSmall&&seen>=0", 40); b.js("store.set('pq','0')||($('pq').value='0')"); b.click("[data-tab=sound]"); b.wait("$('loud').getBoundingClientRect().y>600"); crossed = lambda q: b.js(f"(e=>[e.classList.contains('off'),e.getAttribute('aria-pressed'),getComputedStyle(e.querySelector('.line')).display!=='none'])(document.querySelector('{q}'))")
            assert crossed("#loud") == [True, "false", True] and b.js("video.muted"); b.click("#loud"); assert crossed("#loud") == [False, "true", False] and b.js("Sound.hearing"); b.wait("!video.muted"); b.js("$('loud').focus()"); b.key("Enter"); assert not b.js("Sound.hearing") and not b.js("undoStack.length")
            b.wait("$('oldsongs').children.length"); b.click("#addmenu summary"); b.click("#oldsongs button"); assert b.js("P.music[0].file") == "music/t.wav"; told = lambda: b.js("toProject()"); own = lambda k: b.js(f"shot().options['{k}']??null")
            for box, get, name in (("#cleanup div:nth-child(1)", lambda: own("sound-voices"), "Mute the voices"), ("#cleanup div:nth-child(2)", lambda: own("sound-wind"), "Mute the wind"), ("#cleanup div:nth-child(3)", lambda: own("sound-rest"), "Mute everything else"), ("#songlevel div", lambda: b.js("P.music[0].level"), "Mute the music")):
                q = f"{box} .spk"; assert b.js(f"document.querySelector('{q}').getAttribute('aria-label')") == name and crossed(q) == [False, "false", False]
                b.click(q); assert get() == 0 and crossed(q) == [True, "true", True] and b.js(f"document.querySelector('{box} input').value") == "0"; b.click(q); assert get() in (None, 100) and crossed(q)[0] is False
                b.choose(f"{box} input[type=number]", "60"); b.click(q); b.click(q); assert get() == 60; b.choose(f"{box} input", "0"); assert crossed(q)[0] and get() == 0; b.js(f"document.querySelector('{q}').focus()"); b.key("Enter"); assert get() == 60          # from the slider and the keyboard too
                b.click("#undo"); assert get() == 0 and crossed(q)[0]; b.click("#undo"); assert get() == 60 and not crossed(q)[0]
                b.js(f"(e=>{{e.value=0;e.dispatchEvent(new Event('input'))}})(document.querySelector('{box} input'))"); assert crossed(q)[0]; b.js(f"document.querySelector('{box} input').dispatchEvent(new Event('change'))")
            # the clip's own: muted is sound none, and the level stays in the project
            q = "#ownlevel .spk"; b.choose("#ownlevel input[type=number]", "40"); b.click(q); assert told()["options"]["sound"] == "none" and told()["options"]["sound-level"] == 40 and crossed(q)[0] and b.js("$('ownlevel').querySelector('input').value") == "0" and b.js("$('cleanup').querySelector('button').disabled")
            b.click("#save"); b.wait("!dirty"); b.js("location.reload()"); time.sleep(.5); b.wait("C&&haveSmall&&shots.length&&!dirty", 30); assert crossed(q)[0]; b.click(q); assert "sound" not in told()["options"] and told()["options"]["sound-level"] == 40
            b.click(q); b.choose("#ownlevel input[type=number]", "70"); assert own("sound") is None and own("sound-level") == 70 and not crossed(q)[0]; b.choose("#ownlevel input[type=number]", "0"); assert own("sound") is None and own("sound-level") == 0 and crossed(q)[0]; b.click(q); assert own("sound-level") == 70 and not b.errors
    finally: s.shutdown(), app.close()
