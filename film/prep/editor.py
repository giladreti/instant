"""Scene 10: the real editor, used by a mouse and drawn step by step, one step for each picture of 30 a second: seq/editor/0.jpg ... 359.jpg, 3200x1800, and cursor.json, what is pressed when and where.
editor.py picture: the picture of the README instead, editor.jpg, to look at and then to go into docs/media.

`instant web` runs in this process on a free port of this computer and ends with it. It sees a folder of links to some clips; its cache, stars, exports and projects are in FILM_DATA/web, so
nothing is written beside the clips. The page cannot run in time while pictures are taken, so its clock is ours: what moves by itself (CLOCK) goes on by 1/30 s for each picture, and stands while a clip is read.
<video> is told frame by frame where it is, and the page's own code for playing does the rest (FAKE). The arrow of the mouse is drawn into the page, as a headless Chrome has none.
Two things are quicker than in life: reading the clip, a few seconds, and the 2.5 s without a touch after which the picture grows."""
import base64
import sys
import threading
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parents[2] / "tests"))
from common import *
from instant import draft, objects, web
import browser

PLAIN = browser.subprocess.Popen                        # the tests draw without a graphics card; so many pictures would take an hour
browser.subprocess.Popen = lambda a, *b, **k: PLAIN([x.replace("swiftshader", "gl-egl") for x in a if "unsafe-swiftshader" not in x] + ["--ignore-gpu-blocklist", "--disable-accelerated-video-decode"] if a[0] == browser.CHROME else a, *b, **k)

NUMBER, START, END, WHO = "026", 18., 40., "Person 1"
DAWN = "037"                                          # the clip of the README's picture
SHOWN = "024", "025", "026", "029", "031", "037", "038", "040", "058", "063", "075", "078", "084", "090"        # no face near the camera in any small world
FROM, COUNT = 18.1, 360                               # second of the clip where the editor opens; pictures
OPEN, PLAY, DRAG, BEGIN, BACK, CUT, TAB, SLIDE, GROW = 66, 96, (112, 170), 186, 220, 240, 268, (286, 314), 322      # the pictures in which it happens
CLOCK = """(()=>{const P=performance,now=P.now.bind(P),wait=window.__wait=setTimeout.bind(window),stop=clearTimeout.bind(window),begun=new WeakMap(),later=new Map();let film=0,base=now(),from=null,id=1e9;
 P.now=()=>base+film+(from===null?0:now()-from);window.setTimeout=(f,ms=0,...a)=>{if(ms<20||from!==null&&ms!==900)return wait(f,ms,...a);later.set(++id,[film+ms,f,a]);return id};window.clearTimeout=i=>{later.delete(i);stop(i)};
 window.__moves=()=>{for(const a of document.getAnimations()){if(!begun.has(a)){a.pause();a.currentTime=0;begun.set(a,film);continue}const t=film-begun.get(a);if(t>=a.effect.getComputedTiming().endTime)a.finish();else a.currentTime=t}};
 window.__reading=on=>{if(on){from=now();const hold=()=>{if(from!==null){__moves();requestAnimationFrame(hold)}};hold()}else{base+=now()-from;from=null}};
 window.__tick=ms=>{film+=ms;for(const[i,[t,f,a]]of[...later])if(t<=film){later.delete(i);f(...a)}__moves()};window.__drawn=()=>new Promise(ok=>{__moves();requestAnimationFrame(()=>requestAnimationFrame(ok))})})()"""
FAKE = """(()=>{let on=false;const S=Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype,'seeking').get;Object.defineProperty(video,'paused',{get:()=>!on});Object.defineProperty(video,'seeking',{get:()=>!on&&S.call(video)});video.play=()=>{on=true;return Promise.resolve()};
 const pause=video.pause.bind(video);video.pause=()=>{pause();if(on){on=false;video.dispatchEvent(new Event('pause'))}};window.__next=()=>new Promise(ok=>{if(!on){requestAnimationFrame(()=>requestAnimationFrame(ok));return}
 const f=Math.floor(video.currentTime*C.fps+.01)+1,c=skipped(shot(),f),to=c?frameOf(c[1]):f,end=__wait(ok,4000);
 const look=()=>{if(seen===to){clearTimeout(end);requestAnimationFrame(()=>requestAnimationFrame(ok))}else __wait(look,10)};video.addEventListener('seeked',look,{once:true});video.currentTime=(to+.3)/C.fps})})()"""
ARROW = """(()=>{const d=document.createElement('div');d.id='film-arrow';d.style.cssText='position:fixed;left:0;top:0;z-index:99999;pointer-events:none;will-change:transform';
 d.innerHTML='<svg width=34 height=44 viewBox="0 0 17 22" style="position:absolute;left:0;top:0;filter:drop-shadow(0 2px 3px #000a)"><path d="M1 1v16l4-3.6 2.7 6.3 2.8-1.2-2.7-6.1H13z" fill="#fff" stroke="#111" stroke-width="1.2"/></svg><i style="position:absolute;border:3px solid #ffd27a;border-radius:50%;transform:translate(-50%,-50%);opacity:0"></i>';
 document.body.append(d);window.__arrow=(x,y,k)=>{d.hidden=document.body.classList.contains('away');d.style.transform=`translate(${x}px,${y}px)`;const r=d.querySelector('i').style;r.width=r.height=20+70*k+'px';r.opacity=k>0&&k<1?1-k:0}})()"""
SATURATION = "[...document.querySelectorAll('#sliders .g')].find(e=>/^saturation/i.test(e.textContent)).querySelector('input[type=range]')"
READY = "C&&haveSmall&&tableReady&&turns&&seen>=0&&!document.body.classList.contains('loading')&&tiles.size>5&&!busy&&!tileQueue.length"


def eased(k):
    k = min(max(k, 0.), 1.)
    return k * k * (3 - 2 * k)


def box(b, what):
    """x, y, width and height of what a selector or an expression finds"""
    return b.js(f"(r=>[r.x,r.y,r.width,r.height])(({what if '(' in what else f'document.querySelector({json.dumps(what)})'}).getBoundingClientRect())")


def inside(b, what, x=.5, y=.5):
    r = box(b, what)
    return r[0] + r[2] * x, r[1] + r[3] * y


def front(number):
    """Where the small world on the clip's card has its upper edge: as draft.planet"""
    c = render.Clip.open(path(number))
    n = draft.moment(c, int((draft.REST + .5) / draft.THUMBS * c.frames), draft.small(c))[1]
    return float(draft.front(np.load(draft.saved_turns(c), mmap_mode="r")[n])[0])


def film(b, name, to):
    card = f"[...document.querySelectorAll('.card')].find(e=>L.clips[e.dataset.id].name==={json.dumps(name)})"
    b.wait(f"L.clips.every(c=>c.strip&&c.planet)&&({card}).classList.contains('planet')", 400)
    b.js("$('where').hidden=true;[...$('markstyle').children].find(e=>e.dataset.style==='off').click()"), b.js(ARROW), b.js(CLOCK)                        # where: the path of this temporary folder
    pic = card + ".querySelector('.pic')"
    told = {"planet": box(b, pic), "yaw": front(NUMBER), "presses": []}
    shown = lambda x, y: lambda: inside(b, "#gl", x, y)
    # when the mouse leaves, when it is there, and where that is; asked for when it leaves, as the page changes
    way = [(30, 54, lambda: inside(b, pic, .12, .55)), (54, 64, lambda: inside(b, pic, .68, .5)), (OPEN + 12, PLAY - 2, lambda: inside(b, "#play")), (PLAY + 4, DRAG[0] - 2, shown(.70, .56)), (DRAG[0], DRAG[1] - 6, shown(.36, .40)),
           (DRAG[1] + 1, BEGIN - 2, lambda: inside(b, "#tin")), (BEGIN + 8, BACK - 8, lambda: inside(b, "#tout")), (BACK + 2, CUT - 2, lambda: inside(b, "#tcut")), (CUT + 8, TAB - 2, lambda: inside(b, "[data-tab=color]")),
           (TAB + 3, SLIDE[0] - 1, lambda: inside(b, SATURATION)), (SLIDE[0], SLIDE[1] - 4, lambda: inside(b, SATURATION, .84))]
    lands = {OPEN: pic, PLAY: "#play", DRAG[0]: "#gl", BEGIN: "#tin", BACK: "#tout", CUT: "#tcut", TAB: "[data-tab=color]", SLIDE[0]: SATURATION}
    mouse, leg, pressed, began = (700., 489.), None, -99, time.time()
    for n in range(COUNT):
        b.js("__tick(1000/30)")
        for a, c, where in way:
            if n == a:
                leg = a, c, mouse, where()
        if leg:
            a, c, p, q = leg
            mouse = tuple(u + (v - u) * eased((n - a) / (c - a)) for u, v in zip(p, q))
        held = DRAG[0] <= n < DRAG[1] or SLIDE[0] <= n < SLIDE[1]
        b.mouse("mouseMoved", *mouse, **({"button": "left", "buttons": 1} if held else {}))
        if n in lands:
            what = lands[n] if "(" in lands[n] else f"document.querySelector({json.dumps(lands[n])})"
            hit = b.js(f"((e,t)=>e.contains(t)||t.contains(e)&&t.matches('.open'))({what},document.elementFromPoint({mouse[0]},{mouse[1]}))")
            assert hit, f"picture {n}: the mouse is not on {lands[n]}"
            pressed = n
            told["presses"].append([n, *map(round, mouse)])
            if n != OPEN:
                b.mouse("mousePressed", *mouse, button="left", buttons=1, clickCount=1)
        if n in (PLAY, BEGIN, BACK, CUT, TAB, DRAG[1], SLIDE[1]):
            b.mouse("mouseReleased", *mouse, button="left", clickCount=1)
        if n == OPEN + 4:                                                         # the ring is still seen on the folder's page
            b.js("__reading(true)")
            b.mouse("mousePressed", *mouse, button="left", buttons=1, clickCount=1), b.mouse("mouseReleased", *mouse, button="left", clickCount=1)
            b.wait("C&&tableReady&&turns", 400), b.js("$('pq').value='0',$('pq').onchange&&$('pq').onchange()"), b.js(f"seek({FROM})")
            b.wait(f"{READY}&&!video.seeking&&!hop&&frameOf(T)===seen", 400), b.js(FAKE), b.js("__reading(false)")
            told["editor"] = n
        if n == GROW:
            b.js("touched=-1e9")
        b.js(f"__arrow({mouse[0]:.2f},{mouse[1]:.2f},{min(max((n - pressed) / 12, 0), 1) if n >= pressed else 0})")
        b.js("window.__next?__next():0"), b.js("__drawn()")
        (to / f"{n}.jpg").write_bytes(base64.b64decode(b.call("Page.captureScreenshot", format="jpeg", quality=88)["data"]))
        if n % 30 == 0:
            print(n, round(time.time() - began), "s", b.js("typeof T==='undefined'?0:[T,seen,gl&&gl.getError()]"), flush=True)
        if n == PLAY - 1:
            told["places"] = {k: box(b, k) for k in ("#gl", "#globe", "#tl", "#bar", "#right", "#tabs")}
    told["cuts"] = b.js("shot().cuts")
    assert told["cuts"] and b.js("opt(shot(),'saturation')") > 20 and b.js("rested"), "the mouse did not do what it should"
    note("cursor.json", told)


def picture(b, name):
    """One look at a project of several shots, in full quality, 1600x900"""
    b.wait(f"L.clips.some(c=>c.name==={json.dumps(name)})", 60), b.js(f"location.hash='#'+L.clips.find(c=>c.name==={json.dumps(name)}).id")
    b.wait("C&&tableReady&&turns", 400), b.js("$('zclip').click()"), b.js("seek(4.6)")
    b.wait("document.getElementById('which').classList.contains('real')&&tiles.size>5&&!busy&&!tileQueue.length", 400)
    time.sleep(6)                                         # the last small pictures of the timeline
    shot = cv2.imdecode(np.frombuffer(base64.b64decode(b.call("Page.captureScreenshot", format="png")["data"]), np.uint8), cv2.IMREAD_COLOR)
    cv2.imwrite(out("editor.jpg"), cv2.resize(shot, (1600, 900), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 90])


if __name__ == "__main__":
    still = sys.argv[1:] == ["picture"]
    home = DATA / "web"
    os.environ.setdefault("INSTANT_MODELS", str(Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant/models"))
    os.environ.update(XDG_CACHE_HOME=str(home / "cache"), XDG_CONFIG_HOME=str(home / "config"))
    clips, exports, to = home / "Madeira", home / "exports", DATA / "seq/editor"
    for d in (clips, exports / "projects", to):
        d.mkdir(parents=True, exist_ok=True)
    for old in clips.iterdir():
        old.is_symlink() and old.unlink()
    for k in SHOWN:
        link = clips / Path(path(k)).name
        link.symlink_to(path(k))
    file = clips / Path(path(NUMBER)).name
    objs = [objects.Object.of(o) for o in json.loads((DATA / "people.json").read_text())["objects"]]
    keys = next(o for o in objs if o.name == WHO).keys(START, END)
    plan = {"instant": 1, "clip": str(file), "size": "1920x1080", "options": {"stitch": "optflow"}, "shots": [
        {"name": "along the ridge", "start": START, "end": END, "view": "perspective", "keys": [{**k, "fov": 62} if not i else k for i, k in enumerate(keys)], "fade": [.5, 1]},
        {"name": "small world", "start": 44, "end": 52, "view": "small-world"}]}
    (exports / "projects/ridge.json").write_text(json.dumps(plan))
    dawn = clips / Path(path(DAWN)).name
    keys = lambda *l, **k: [dict(zip(("time", "yaw", "pitch", "fov"), v), move="smooth", **k) for v in l]
    (exports / "projects/dawn.json").write_text(json.dumps({"instant": 1, "clip": str(dawn), "size": "1920x1080", "options": {"stitch": "optflow"}, "shots": [
        {"name": "the path ahead", "start": 1, "end": 8.5, "view": "perspective", "keys": keys((1, -112, 4, 80), (3.2, -78, 2, 84), (4.6, -48, 0, 88), (6.4, -20, 1, 80), (8.5, 12, 0, 74)), "fade": [.5, 0]},
        {"name": "over the clouds", "start": 9, "end": 16, "cuts": [[11.6, 12.8]], "view": "fisheye", "keys": keys((9, 64, 2, 105), (11, 40, 0, 110), (14, -8, 2, 110), (16, -40, 0, 105))},
        {"name": "small world", "start": 16.5, "end": 21, "view": "small-world", "keys": keys((16.5, -60, -90, 132), (18.6, 20, -90, 132), (21, 110, -90, 132)), "fade": [0, 1]}]}))
    s, app = web.server(clips, exports, 0)
    app.prepare()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/", (1600, 900)) as b:
            b.call("Emulation.setDeviceMetricsOverride", width=1600, height=900, deviceScaleFactor=2, mobile=False)
            picture(b, dawn.name) if still else film(b, file.name, to)
            print("errors", b.errors)
    finally:
        s.shutdown(), app.close()
