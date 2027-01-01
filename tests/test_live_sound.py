"""The parts of the clip's own sound while a clip plays: what the server gives, and what is heard in a browser. A made-up network takes the place of the real one"""
import base64
import json
import sys
import threading
import time

import numpy as np
import pytest

import browser
from instant import export, render, soundclean, synthetic, web
from instant.soundclean import RATE, STEP
from test_soundclean import options, written
from test_web import X

LONG = 17                                      # seconds: pieces 0 to 3
T = np.arange(LONG * RATE) / RATE
TONE = .25 * np.sin(2 * np.pi * (400 * T + 50 * T * T))                   # 400 Hz at first and 100 more every second, so it tells the time
SOUND = TONE + .1 * np.sin(2 * np.pi * 60 * T) + np.random.default_rng(3).normal(0, .003, len(T))
NET = """
import sys, time, numpy as np
from instant import soundclean, web
class Net:
    def __call__(self, x):
        f = np.fft.rfft(x); f[:len(x) * 300 // 48000] = 0; time.sleep(.15); return (.7 * np.fft.irfft(f, len(x))).astype("f4")
soundclean.Network = Net
"""


@pytest.fixture(scope="module")
def long_film(tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:
        m.setattr(synthetic, "SIDE", 240); few = list(synthetic._frames(False)); m.setattr(synthetic, "FRAMES", LONG * synthetic.RATE); m.setattr(synthetic, "_frames", lambda _: few * (LONG * 3 // 2) + few[:20 * (LONG % 2)])
        d = tmp_path_factory.mktemp("long"); return synthetic.make(d / "a.insv", moving=False, sound=written(d / "a.wav", SOUND, .5 * SOUND).path)


@pytest.fixture
def served(long_film, monkeypatch, tmp_path):
    for k, v in (("XDG_CACHE_HOME", "cache"), ("XDG_CONFIG_HOME", "config")): monkeypatch.setenv(k, str(tmp_path / v))
    monkeypatch.setenv("INSTANT_DECODE", "cpu"); monkeypatch.setattr(soundclean, "missing", lambda: ""); spawn, begun = web.system.spawn, []
    def helper(words, *a, **k):
        if "voices" in words: begun.append(words); words = [sys.executable, "-c", NET + "web.main(['voices'])"]
        return spawn(words, *a, **k)
    monkeypatch.setattr(web.system, "spawn", helper)
    s, app = web.server(long_film.parent, tmp_path / "out", 0); app.begun = begun; threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s, app, f"http://127.0.0.1:{s.server_address[1]}/"
    s.shutdown(), app.close()


def ask(url, path, body=None, head=X):
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), head)) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()


def as_rendered(film, tmp_path, n, **levels):
    c = render.Clip.open(film); tmp_path.mkdir(exist_ok=True)
    return np.concatenate(list(export.raw_sound(soundclean.heard(c, options(**levels), [(0, c.frames)], tmp_path), 0, n // 1024 * 1024)))


def test_the_server_takes_the_sound_apart(served, long_film, tmp_path):
    s, app, url = served; look = lambda pieces: json.loads(ask(url, "api/parts/0", {"pieces": pieces})[1])
    assert ask(url, "api/parts/0/2")[0] == 404 and not app.begun                                      # nothing is begun by looking
    first = look([2, 1]); assert first["ready"] == [] and first["left"] == first["of"] == 4
    end = time.time() + 30
    while (now := look([2, 1, 0]))["left"]: assert time.time() < end and "error" not in now; time.sleep(.05)
    assert now == {"ready": [2, 1, 0], "left": 0, "of": 4} and len(app.begun) == 1
    for bad in ([4], [-1], ["1"], [True], "1", None): assert ask(url, "api/parts/0", {"pieces": bad})[0] == 400, bad
    assert ask(url, "api/parts/0", {"pieces": [0]}, {})[0] == 403 and [ask(url, f"api/parts/{p}")[0] for p in ("0/3", "0/9", "1/0", "0/-1")] == [404] * 4 and ask(url, "api/parts/0/..%2Fa")[0] == 400
    got = [np.frombuffer(ask(url, f"api/parts/0/{k}")[1], "<f4").reshape(3, 2, STEP) for k in range(3)]; whole = np.concatenate(got, 2)
    want = as_rendered(long_film, tmp_path / "r", 15 * RATE, voices=130, wind=20, rest=60); assert abs(np.tensordot([1.3, .2, .6], whole[..., :len(want)], 1) - want.T).max() < 1e-6
    assert whole[1, 0].std() > .05 and whole[0, 0].std() > .1                                                 # the rumble is the wind


def test_a_helper_that_fails_is_told_once(served, monkeypatch):
    s, app, url = served; spawn = web.system.spawn; monkeypatch.setattr(web.system, "spawn", lambda words, *a, **k: spawn([sys.executable, "-c", "raise SystemExit('no such thing')"], *a, **k)); look = lambda: json.loads(ask(url, "api/parts/0", {"pieces": [0]})[1]); end = time.time() + 20; look()
    while "error" not in (now := look()): assert time.time() < end; time.sleep(.05)
    assert "no such thing" in now["error"] and now["ready"] == []


OFFLINE = """(async(seconds,steps,side=0,mono=false)=>{                    // the player on its own. steps: [second, message], sent while the time stands still
 const ctx=new OfflineAudioContext(2,seconds*48000,48000);await ctx.audioWorklet.addModule("parts.js");const node=new AudioWorkletNode(ctx,"parts",{numberOfInputs:0,outputChannelCount:[2]});node.connect(ctx.destination);
 const pieces=await Promise.all([0,1,2].map(async k=>{const a=new Float32Array(await(await fetch("/api/parts/0/"+k)).arrayBuffer()),n=240000;if(!mono)return a;const b=new Float32Array(3*n);for(let i=0;i<3;i++)b.set(a.subarray(2*i*n,(2*i+1)*n),i*n);return b}));
 for(const[at,m]of steps)ctx.suspend(at).then(async()=>{if(!at)pieces.forEach((data,piece)=>node.port.postMessage({piece,data}));node.port.postMessage(m);await new Promise(r=>setTimeout(r,300));ctx.resume()});
 const b=await ctx.startRendering(),a=new Uint8Array(b.getChannelData(side).buffer);let s="";for(let i=0;i<a.length;i+=32768)s+=String.fromCharCode(...a.subarray(i,i+32768));return btoa(s)})"""


def when(x):
    """The second of the clip that is heard in these samples, by the pitch of TONE"""
    x = x * np.hanning(len(x)); f = abs(np.fft.rfft(x, 1 << 17)); return (f[500:].argmax() + 500) * RATE / (1 << 17) / 100 - 4


def test_in_the_browser(served, long_film, tmp_path):
    s, app, url = served
    with browser.Browser(url + "#0") as b:
        b.wait("C&&haveSmall&&seen>=0", 90); b.js("store.set('pq','0')||($('pq').value='0')"); b.click("[data-tab=sound]"); time.sleep(1); assert not app.begun and b.js("Sound.mixer===null") and "taken apart, once" in b.js("$('cleannote').textContent")
        b.choose("#cleanup div:nth-child(2) input[type=number]", "0"); b.wait("/^Taking .* of 25 s/.test($('cleannote').textContent)"); b.wait("$('cleannote').textContent.includes('while playing')", 40); assert len(app.begun) == 1 and not b.js("video.muted") is None
        # what the player gives is what a render has, sample for sample, also where pieces meet and after a level has changed
        give = lambda *a: np.frombuffer(base64.b64decode(b.js(f"{OFFLINE}({','.join(map(json.dumps, a))})")), "<f4"); clock = lambda pos, at, speed=1: {"pos": pos, "at": at, "speed": speed}
        got = give(12, [[0, {"levels": [1.3, 0, .5], "clock": clock(1, 0)}], [5.12, {"levels": [.4, 1, 1]}]]); a, c = (as_rendered(long_film, tmp_path / "r", 15 * RATE, **v)[RATE:13 * RATE] for v in ({"voices": 130, "wind": 0, "rest": 50}, {"voices": 40, "wind": 100, "rest": 100}))
        n = round(5.12 * RATE); assert abs(got[600:n] - a[600:n, 0]).max() < 1e-6 and abs(got[n + 2048:] - c[n + 2048:, 0]).max() < 1e-6 and abs(np.diff(got, 2)).max() < 1.5 * max(abs(np.diff(a[:, 0], 2)).max(), abs(np.diff(c[:, 0], 2)).max())
        same = [[0, {"levels": [1.3, 0, .5], "clock": clock(1, 0)}]]; assert abs(give(5, same, 1) - a[:5 * RATE, 1])[600:].max() < 1e-6 and np.array_equal(give(5, same, 1, True), got[:5 * RATE])
        # speeds keep the pitch, a cut jumps: at the right moment, and without a click
        for speed in (.5, 2, 4):
            got = give(3, [[0, {"levels": [1, 0, 0], "clock": clock(1, 0, speed)}]]); assert abs(np.diff(got[960:], 2)).max() < .05
            for t in (.5, 1, 2, 2.8): assert when(got[round(t * RATE):][:2400]) == pytest.approx(1 + (t + .025) * speed if speed < 3 else 1 + (t + .025) * speed, abs=.035 * max(1, speed)), (speed, t)
        got = give(3, [[0, {"levels": [1, 0, 0], "clock": clock(1, 0)}], [1.024, {"clock": clock(9, 1.024)}], [2.048, {"clock": None}]]); assert when(got[round(.9 * RATE):][:2400]) == pytest.approx(1.925, abs=.01) and when(got[round(1.1 * RATE):][:2400]) == pytest.approx(9.1, abs=.012) and not got[round(2.07 * RATE):].any()
        assert abs(np.diff(got[960:], 2)).max() < .05
        # and on the page: the video is silent, the parts are heard, and they are where the picture is; over a cut and at a speed
        b.js("""change(()=>{const s=shot();s.cuts=[[3,11]];setOpt(s,'sound-wind',0);setOpt(s,'sound-level',50)})""")
        b.js("""window.tap=()=>{if(!window.an){const c=Sound.mixer.ctx;an=new AnalyserNode(c,{fftSize:4096});Sound.mixer.node.connect(an)}const d=new Float32Array(4096),t=video.currentTime;an.getFloatTimeDomainData(d);return[t+video.playbackRate*(Sound.mixer.ctx.outputLatency+Sound.mixer.ctx.baseLatency),video.seeking,video.muted,Sound.mixing,[...d]]}""")
        def play(at, seconds, rate="1"):
            b.choose("#rate", rate); b.js(f"seek({at})"); b.wait("!video.seeking"); b.wait(f"Sound.mixer&&Sound.mixer.node&&Sound.held.has({int(at // 5)})"); b.js("play()"); b.wait("Sound.mixing&&video.muted"); out, end = [], time.time() + seconds
            while time.time() < end: out.append(b.js("tap()")); time.sleep(.05)
            b.js("video.pause()"); return out
        b.click("#loud")                                   # with what the sound card still holds taken into account, see tap
        for rate in ("1", "2"):
            off, peaks = [], []
            for t, seeking, muted, mixing, d in play(1, 3, rate):
                d = np.array(d); off.append(None if seeking or not mixing or abs(d).max() < .01 else when(d) - t + 2048 / RATE * float(rate)); peaks.append(abs(d).max())
            print(rate, off); good = [x for x in off if x is not None]; assert len(good) > 10 and np.median(np.abs(good)) < .05 * float(rate), off
            assert max(peaks) < .5 * .7 * .25 * 1.3
        assert b.js("video.currentTime") > 11
        b.js("change(()=>setOpt(shot(),'sound','none'))"); b.js("seek(1)"); b.js("play()"); time.sleep(.5); assert b.js("video.muted&&!Sound.mixing") and not np.any(b.js("tap()")[4]); b.js("video.pause()")
        b.js("change(()=>{delete shot().options.sound;delete shot().options['sound-wind']})"); b.js("seek(1)"); time.sleep(.3); b.js("play()"); time.sleep(.5); assert b.js("!video.muted&&!Sound.mixing&&video.volume") == .5; b.js("video.pause()"); assert not b.errors
