"""Scene 10: the real editor, used by a mouse and drawn step by step, one step for each picture of 30 a second: seq/editor/0.jpg ... 359.jpg, 3200x1800, and cursor.json, what is pressed when.

`instant web` runs in this process on a free port of this computer and ends with it. It sees a folder of links to some clips; its cache, stars, exports and projects are in FILM_DATA/web, so
nothing is written beside the clips. The video cannot play in time while pictures are taken: <video> is told frame by frame where it is, and the page's own code for playing does the rest.
The arrow of the mouse is drawn into the page, as a headless Chrome has none. The outlines of the objects are switched off."""
import base64
import sys
import threading
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parents[2] / "tests"))
from common import *
from instant import objects, web
import browser

PLAIN = browser.subprocess.Popen                        # the tests draw without a graphics card; so many pictures would take an hour
browser.subprocess.Popen = lambda a, *b, **k: PLAIN([x.replace("swiftshader", "gl-egl") for x in a if "unsafe-swiftshader" not in x] + ["--ignore-gpu-blocklist", "--disable-accelerated-video-decode"] if a[0] == browser.CHROME else a, *b, **k)

NUMBER, START, END, WHO = "026", 18., 40., "Person 1"
SHOWN = "075", "026", "029", "031", "011", "025", "038", "086", "063", "039", "058", "089"
FROM, COUNT = 18.1, 360                               # second of the clip where the editor opens; pictures
OPEN, PLAY, DRAG, MARKS, TAB, SLIDE = 66, 90, (110, 166), (186, 226, 240), 268, (296, 340)      # the pictures in which it happens
FAKE = """(()=>{let on=false;const S=Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype,'seeking').get;Object.defineProperty(video,'paused',{get:()=>!on});Object.defineProperty(video,'seeking',{get:()=>!on&&S.call(video)});video.play=()=>{on=true;return Promise.resolve()};
 const pause=video.pause.bind(video);video.pause=()=>{pause();if(on){on=false;video.dispatchEvent(new Event('pause'))}};window.__next=()=>new Promise(ok=>{if(!on){requestAnimationFrame(()=>requestAnimationFrame(ok));return}
 const f=Math.floor(video.currentTime*C.fps+.01)+1,c=skipped(shot(),f),to=c?frameOf(c[1]):f,end=setTimeout(ok,4000);
 const look=()=>{if(seen===to){clearTimeout(end);requestAnimationFrame(()=>requestAnimationFrame(ok))}else setTimeout(look,10)};video.addEventListener('seeked',look,{once:true});video.currentTime=(to+.3)/C.fps})})()"""
ARROW = """(()=>{const d=document.createElement('div');d.id='film-arrow';d.style.cssText='position:fixed;left:0;top:0;z-index:99999;pointer-events:none;will-change:transform';
 d.innerHTML='<svg width=34 height=44 viewBox="0 0 17 22" style="position:absolute;left:0;top:0;filter:drop-shadow(0 2px 3px #000a)"><path d="M1 1v16l4-3.6 2.7 6.3 2.8-1.2-2.7-6.1H13z" fill="#fff" stroke="#111" stroke-width="1.2"/></svg><i style="position:absolute;border:3px solid #ffd27a;border-radius:50%;transform:translate(-50%,-50%);opacity:0"></i>';
 document.body.append(d);window.__arrow=(x,y,k)=>{d.style.transform=`translate(${x}px,${y}px)`;const r=d.querySelector('i').style;r.width=r.height=20+70*k+'px';r.opacity=k>0&&k<1?1-k:0}})()"""


def eased(k):
    k = min(max(k, 0.), 1.)
    return k * k * (3 - 2 * k)


if __name__ == "__main__":
    home = DATA / "web"
    os.environ.setdefault("INSTANT_MODELS", str(Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant/models"))
    os.environ.update(XDG_CACHE_HOME=str(home / "cache"), XDG_CONFIG_HOME=str(home / "config"))
    clips, exports, to = home / "Madeira", home / "exports", DATA / "seq/editor"
    for d in (clips, exports / "projects", to):
        d.mkdir(parents=True, exist_ok=True)
    for k in SHOWN:
        link = clips / Path(path(k)).name
        link.is_symlink() or link.symlink_to(path(k))
    file = clips / Path(path(NUMBER)).name
    objs = [objects.Object.of(o) for o in json.loads((DATA / "people.json").read_text())["objects"]]
    keys = next(o for o in objs if o.name == WHO).keys(START, END)
    plan = {"instant": 1, "clip": str(file), "size": "1920x1080", "options": {"stitch": "optflow"}, "shots": [
        {"name": "along the ridge", "start": START, "end": END, "view": "perspective", "keys": [{**k, "fov": 62} if not i else k for i, k in enumerate(keys)], "fade": [.5, 1]},
        {"name": "small world", "start": 44, "end": 52, "view": "small-world"}]}
    (exports / "projects/ridge.json").write_text(json.dumps(plan))
    s, app = web.server(clips, exports, 0)
    app.prepare()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/", (1600, 900)) as b:
            b.call("Emulation.setDeviceMetricsOverride", width=1600, height=900, deviceScaleFactor=2, mobile=False)
            b.wait("L.clips.every(c=>c.strip)&&document.querySelector('.card .strip[style*=url]')", 400)
            b.js("localStorage.setItem('marks','\"off\"');$('where').hidden=true")                       # the path of this temporary folder
            card = b.js(f"(()=>{{const i=L.clips.findIndex(c=>c.name==={json.dumps(file.name)}),e=[...document.querySelectorAll('.card')].find(e=>e.textContent.includes({json.dumps(file.name)}))||document.querySelectorAll('.card')[i];const r=(e.querySelector('.strip')||e).getBoundingClientRect();return[r.x,r.y,r.width,r.height]}})()")
            b.js(ARROW)
            mouse, pressed, told = (1230., 640.), -99, {"card": card, "presses": []}

            def go(points, n):
                """The place on a way [(picture, x, y), ...] in picture n"""
                for (a, *p), (c, *q) in zip(points, points[1:]):
                    if n <= c:
                        return tuple(u + (v - u) * eased((n - a) / (c - a)) for u, v in zip(p, q))
                return tuple(points[-1][1:])

            def press(what=None):
                global pressed
                pressed = n
                told["presses"].append([n, *map(round, mouse)])
            way = [(0, 1230, 640), (14, 1230, 640), (58, card[0] + card[2] * .55, card[1] + card[3] * .55), (OPEN + 6, card[0] + card[2] * .55, card[1] + card[3] * .55)]
            began = time.time()
            for n in range(COUNT):
                if n == OPEN:
                    press()
                if n == OPEN + 5:                                                 # the ring is still seen on the folder's page
                    b.mouse("mouseMoved", *mouse), b.mouse("mousePressed", *mouse, button="left", buttons=1, clickCount=1), b.mouse("mouseReleased", *mouse, button="left", clickCount=1)
                    b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0", 400)
                    b.js("$('pq').value='0';$('pq').onchange&&$('pq').onchange();[...$('markstyle').children].find(e=>e.dataset.style==='off').click();document.querySelector('[data-tab=timeline],[data-tab=shots]')?.click()")
                    b.js(f"seek({FROM})"), b.wait("!video.seeking&&!hop&&frameOf(T)===seen", 60), b.js(FAKE)
                    at = lambda q: b.js(f"(r=>[r.x+r.width/2,r.y+r.height/2])(document.querySelector({json.dumps(q)}).getBoundingClientRect())")
                    pic = b.js("(r=>[r.x,r.y,r.width,r.height])(cv.getBoundingClientRect())")
                    A, B = (pic[0] + pic[2] * .68, pic[1] + pic[3] * .60), (pic[0] + pic[2] * .40, pic[1] + pic[3] * .46)
                    line, tab = at("#tl"), at("[data-tab=color]")
                    way = [(n, *mouse), (PLAY - 4, *at("#play")), (PLAY + 4, *at("#play")), (DRAG[0] - 2, *A), (DRAG[0], *A), (DRAG[1] - 10, *B), (DRAG[1], *B), (MARKS[0] - 4, 420, line[1] - 8), (MARKS[2] + 6, 520, line[1] - 8), (TAB - 2, *tab), (TAB + 6, *tab)]
                    told["editor"] = n
                mouse = go(way, n)
                held = DRAG[0] <= n < DRAG[1] or SLIDE[0] <= n < SLIDE[1]
                b.mouse("mouseMoved", *mouse, **({"button": "left", "buttons": 1} if held else {}))
                if n == PLAY:
                    press(), b.mouse("mousePressed", *mouse, button="left", buttons=1, clickCount=1), b.mouse("mouseReleased", *mouse, button="left", clickCount=1)
                if n in (DRAG[0], SLIDE[0]):
                    press(), b.mouse("mousePressed", *mouse, button="left", buttons=1, clickCount=1)
                if n in (DRAG[1], SLIDE[1]):
                    b.mouse("mouseReleased", *mouse, button="left", clickCount=1)
                if n in MARKS:
                    b.key("iox"[MARKS.index(n)])
                if n == TAB:
                    press(), b.mouse("mousePressed", *mouse, button="left", buttons=1, clickCount=1), b.mouse("mouseReleased", *mouse, button="left", clickCount=1)
                    b.js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    x, y, w = b.js("(()=>{const e=[...document.querySelectorAll('#sliders input[type=range]')].find(e=>/saturation/i.test((e.closest('.row')||e.parentElement).textContent)),r=e.getBoundingClientRect();return[r.x+r.width/2,r.y+r.height/2,r.width]})()")
                    way = [(n, *mouse), (n + 6, *mouse), (SLIDE[0] - 4, x, y), (SLIDE[0], x, y), (SLIDE[1] - 8, x + w * .36, y), (SLIDE[1], x + w * .36, y), (COUNT, x + w * .30, y + 60)]
                b.js(f"__arrow({mouse[0]:.2f},{mouse[1]:.2f},{min(max((n - pressed) / 12, 0), 1) if n >= pressed else 0})")
                b.js("window.__next?__next():new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                (to / f"{n}.jpg").write_bytes(base64.b64decode(b.call("Page.captureScreenshot", format="jpeg", quality=88)["data"]))
                if n % 30 == 0:
                    print(n, round(time.time() - began), "s", b.js("typeof T==='undefined'?0:[T,seen,gl.getError()]"), flush=True)
            note("cursor.json", told)
            print("errors", b.errors)
    finally:
        s.shutdown(), app.close()
