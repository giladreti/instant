"""How the web page looks, in a real browser: every button has a name, and no line of buttons breaks into two"""
import json, shutil, threading
import pytest
import browser
from instant import synthetic, web

pytestmark = pytest.mark.skipif(not browser.CHROME, reason="needs Chrome")
TABS = ("timeline", "flat", "objects", "color", "sound", "fix", "info", "help")
NAMELESS = """[...document.querySelectorAll('button,summary,input:not([type=file]),select,[role=slider]')].filter(e=>{
 if(e.closest('[hidden],dialog:not([open])'))return false;
 const words=e.getAttribute('aria-label')||e.matches('button,summary')&&e.textContent.trim()||e.labels&&[...e.labels].map(l=>l.textContent.trim()).join('');
 return !words||words.length<2&&!/^[SML]$/.test(e.textContent)||e.matches('.ib')&&!e.title}).map(e=>e.outerHTML.slice(0,120))"""

# what is wrong with the lines of controls: [what, where]. A line is broken when its parts do not lie beside each other
BROKEN = """(where=>{const out=[],seen=e=>e.offsetWidth>0&&e.checkVisibility()&&getComputedStyle(e).position!=='absolute',box=e=>e.getBoundingClientRect(),name=e=>(e.id||e.className)+' '+e.textContent.trim().slice(0,30);
 for(const e of document.querySelectorAll(where)){if(!seen(e))continue;const kids=[...e.children].filter(seen),r=box(e);
  for(let i=1;i<kids.length;i++){const a=box(kids[i-1]),b=box(kids[i]);if(b.top>=a.bottom-1)out.push(['broken',name(e)]);else if(b.left<a.right-1)out.push(['overlaps',name(kids[i])])}
  for(const k of kids)if(box(k).right>r.right+1)out.push(['sticks out',name(k)])}
 for(const b of document.querySelectorAll('button,summary'))if(seen(b)&&!b.closest('.open,.shot')&&(b.scrollWidth>b.clientWidth+1||!b.closest('#tabs,.kinds,.face')&&!b.matches('.face')&&b.offsetHeight>46))out.push(['does not fit',name(b)]);
 if(document.documentElement.scrollWidth>innerWidth)out.push(['page','wider than the window']);return out})"""
SIZES = ((1280, 720), (1440, 900), (1920, 1080))


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    """The page in a browser, with two clips"""
    tmp = tmp_path_factory.mktemp("look"); film = synthetic.make(tmp / "film.insv"); folder = tmp / "clips"; folder.mkdir()
    for n in "ab": shutil.copy(film, folder / f"{n}.insv")
    with pytest.MonkeyPatch.context() as m:
        for k in "CACHE", "CONFIG", "STATE": m.setenv(f"XDG_{k}_HOME", str(tmp / k))
        m.setenv("INSTANT_DECODE", "cpu"); m.setenv("INSTANT_MODELS", str(tmp / "none"))
        s, app = web.server(folder, tmp / "out", 0); app.prepare(); threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            with browser.Browser(f"http://127.0.0.1:{s.server_address[1]}/") as b:
                b.wait("document.querySelectorAll('.card .strip[style*=url]').length===2", 60); b.js("store.set('pq','0')||($('pq').value='0')"); yield b
                assert not b.errors
        finally:
            s.shutdown(); s.server_close(); app.close()


DRAWN = "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(1))))"                      # the offer has moved to its place


def edit(b):
    b.js("location.hash='#0'"); b.wait("C&&haveSmall&&tableReady&&turns&&seen>=0&&!document.body.classList.contains('loading')", 60)
    b.js("change(()=>{const s=shot();if(s.keys.length<2){s.keys.push({...s.keys[0],time:.3,yaw:40},{...s.keys[0],time:.5,speed:2});s.cuts=[[.1,.2]]}})")


def test_names(page):
    """What has an icon alone is read out, and says what it is when the mouse rests on it"""
    page.js("location.hash=''"); page.wait("!$('clips').hidden&&document.querySelector('.card')"); assert page.js(NAMELESS) == []
    edit(page); page.js("$('allkeys').open=true;selK=1;refreshKeys()"); assert page.js("document.querySelectorAll('.kf').length") == 3 and page.js(NAMELESS) == []
    page.js("selK=-1;refreshKeys()")


def test_planets(page):
    """A clip is a small world; the mouse or the keyboard opens it into its pictures, and both go through them"""
    page.js("location.hash=''"); page.wait("document.querySelectorAll('.card.planet .world[style*=url]').length===2"); assert page.js("L.clips.every(c=>c.strip&&c.planet)")
    look = "(c=>[getComputedStyle(c.querySelector('.seen')).clipPath.includes('16.667%'),+getComputedStyle(c.querySelector('.world')).opacity,c.querySelector('.strip').style.backgroundPosition])(document.querySelector('.card[data-id=\"0\"]'))"
    move = lambda x, y: page.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y); move(2, 2); page.js("document.activeElement.blur()"); page.wait(f"(l=>l[0]&&l[1]===1)({look})"); rest = page.js(look)[2]
    x, y = page.middle(".card[data-id='0'] .pic"); move(x + 60, y); page.wait(f"(l=>!l[0]&&l[1]===0)({look})"); assert page.js(look)[2] != rest; move(2, 2); page.wait(f"(l=>l[0]&&l[1]===1)({look})"); assert page.js(look)[2] == rest
    page.js("$('sizes').lastElementChild.focus()"); page.key("Tab"); page.wait(f"document.activeElement.matches('.open')&&(l=>!l[0]&&l[1]===0)({look})"); page.wait(f"{look}[2]!=='{rest}'"); page.js("document.activeElement.blur()"); page.wait(f"(l=>l[0]&&l[2]==='{rest}')({look})")
    text = page.js("document.querySelector('.card[data-id=\"0\"]').textContent"); assert "a.insv" in text and page.js("L.clips[0].camera") in text and "0:0" in text


def sized(b, w, h):
    b.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False); b.wait(f"innerWidth==={w}")


def test_lines_do_not_break(page):
    """From 1280 pixels on, on every tab and on the page with all clips"""
    page.js("location.hash=''"); page.wait("!$('clips').hidden&&document.querySelector('.card')"); page.js("ticked.add(0);showPicked()")
    for s in SIZES: sized(page, *s); assert page.js(BROKEN + "('header,#pick .row')") == [], s
    page.js("ticked.clear();showPicked()"); edit(page); page.js("projectName='A project with a name that is longer than others';named();$('render').open=true")
    for s in SIZES:
        sized(page, *s); assert page.js("$('render').open&&getComputedStyle($('tabs')).flexDirection") == "column"
        for tab in TABS: page.js(f"showTab('{tab}')"); assert page.js(BROKEN + "('#top,#doc,#bar,#render :is(.row,.box,.pair)')") == [], (s, tab)
    page.js("$('render').open=false;showTab('timeline')"); sized(page, 1440, 900)


PANEL = "('#rmid :is(.hd,.pair,.tri,.acts,.line,.seg,.box,.kl,.tr,.cut,.row,.name,.songname)')"
SHORT = "[...document.querySelectorAll('.shot b,.shot small,#rmid label')].filter(e=>e.offsetWidth&&e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).display!=='inline').map(e=>e.textContent)"     # words that are cut off


def test_lines_in_the_panels(page):
    """Every tab, with all that can be open in it: many shots, a keyframe, an object, music"""
    edit(page); page.js("showTab('timeline');change(()=>{const s=shot();s.keys.length>3||s.keys.push({...s.keys[0],time:.6});shots.push({...structuredClone(s),name:'Second'});P.music=[{file:'a song with a long name for a file.mp3',at:0,from:0,length:.5,level:80,fade:[0,0],repeat:false,duck:false}]});document.querySelectorAll('#rmid details').forEach(d=>d.open=true)")
    page.js("$('omarking').hidden=$('oback').hidden=$('obusy').hidden=$('suggesting').hidden=false;$('suggestnote').textContent='Looking for movement'")
    try:
        for s in SIZES:
            sized(page, *s)
            for tab in TABS:
                for key in (-1, 1) if tab == "timeline" else (-1,):
                    page.js(f"showTab('{tab}');selK={key};refreshKeys()"); page.js("document.querySelectorAll('#rmid details').forEach(d=>d.open=true)"); assert page.js(BROKEN + PANEL) == [] and page.js(SHORT) == [], (s, tab, key)
            page.js("document.body.classList.add('is-photo')")
            for tab in TABS: page.js(f"showTab('{tab}')"); assert page.js(BROKEN + PANEL) == [], (s, tab, "photo")
            page.js("document.body.classList.remove('is-photo')")
    finally:
        page.js("selK=-1;$('omarking').hidden=$('oback').hidden=$('obusy').hidden=$('suggesting').hidden=true;document.querySelectorAll('#rmid details').forEach(d=>d.open=false);undoStack.length&&$('undo').click();showTab('timeline')"); sized(page, 1440, 900)


def test_a_cut_by_the_buttons(page):
    """The stretch is marked under the picture, and what to do with it is offered above it on the timeline"""
    edit(page); page.js("cv.style.width=cv.style.height='1600px'"); page.middle("#tin"); page.middle("#loud"); page.js("fitCanvas()")       # for a moment after the window got smaller: the picture still has its old size, and covers nothing
    page.js("change(()=>{shot().cuts=[]});seek(.1)"); page.wait("!video.seeking"); assert page.js("$('chip').hidden"); page.click("#tin"); assert page.js("[$('tcut').hidden,$('tkeep').hidden,$('tmark').textContent]") == [True, True, "now go to where the picture comes back"]
    page.js("seek(.3)"); page.wait("!video.seeking"); page.click("#tout"); assert page.js("$('tmark').textContent") == "0.20 s"; page.js(DRAWN); page.click("#tclear"); assert page.js("mark") == [None, None] and page.js("[$('chip').hidden,shot().cuts]") == [True, []]
    page.key("o"); page.js("seek(.1)"); page.wait("!video.seeking"); page.key("i"); page.js(DRAWN); page.click("#tcut"); assert page.js("shot().cuts") == [[.1, .3]] and page.js("$('chip').hidden"); page.click("#undo"); assert page.js("shot().cuts") == []
    page.js("mark=[.1,.4];buildCuts()"); page.js(DRAWN); page.click("#tkeep"); assert page.js("[shot().start,shot().end]") == [.1, .4]; page.click("#undo")


def test_one_timeline(page):
    """Shots, keyframes and cuts are taken where they are drawn; the globe turns the camera; only the playhead is drawn while nothing changes"""
    edit(page); page.js("showTab('timeline');change(()=>{shots.splice(1);const s=shot();s.start=0;s.end=.4;s.cuts=[[.1,.2]];s.keys=[0,.3].map((t,i)=>({...s.keys[0],time:t,yaw:40*i,pitch:0,speed:1}));shots.push({...structuredClone(s),name:'next',start:.45,end:.65,cuts:[],keys:[{...s.keys[0],time:.5}]})});zoomShot=false;refresh()")
    spot = lambda t, y: page.js(f"(r=>{{const[a,b]=range();return[r.x+({t}-a)/(b-a)*r.width,r.y+{y}]}})($('tl').getBoundingClientRect())"); film = "rows().top+rows().film/2"
    low, high = page.js("[keySpot(0),keySpot(1)]"); assert low["y"] - high["y"] == pytest.approx(page.js("(rows().way-18)*40/360")) and high["y"] < page.js("rows().top")                                # further to the right is higher up
    shown = "$('tip').classList.contains('on')&&$('tip').textContent"; move = lambda at: page.call("Input.dispatchMouseEvent", type="mouseMoved", x=at[0], y=at[1]); move(spot(.1, 30)); page.wait(f"({shown}||'').startsWith('Where the camera looks')"); move(spot(.1, film)); page.wait(f"!({shown})")      # what the line is
    page.drag(spot(.3, high["y"]), spot(.35, high["y"])); assert page.js("[selK,shot().keys[1].time]") == [1, pytest.approx(.35, abs=.04)]; page.click("#undo"); assert page.js("shot().keys[1].time") == .3
    page.drag(spot(.2, film), spot(.25, film)); assert page.js("shot().cuts[0][1]") == pytest.approx(.25, abs=.04); page.click("#undo")
    page.drag(spot(.6, film), spot(.6, film), 0); assert page.js("[sel,shot().name,selK]") == [1, "next", -1]; page.drag(spot(.05, film), spot(.05, film), 0); assert page.js("sel") == 0
    page.wait("!video.seeking&&tiles.size&&tileAsked===''"); page.js("window.count=0;window.old=drawKept;drawKept=(...a)=>{count++;old(...a)};seek(.3)"); page.wait("!video.seeking&&seen===9"); page.js(DRAWN); assert page.js("count") == 0; page.js("mark[0]=.1"); page.js(DRAWN); assert page.js("count") == 1; page.js("mark[0]=null;drawKept=old")
    page.wait("$('globe').width>100"); before = page.js("shot().keys[1].yaw"); x, y = page.middle("#globe"); page.drag((x, y), (x - 20, y)); assert page.js("shot().keys[1].yaw") == pytest.approx(before + 22, abs=1) and page.js("undoStack.length") > 0
    page.js(DRAWN); assert page.js("$('aim').textContent") == f"{round(before + 22)}° right · {round(page.js('shot().keys[1].fov'))}° wide"; page.click("#undo")


def test_the_way_of_the_camera(page):
    """Its height is a direction within one turn, the same for every shot; straight behind, the line goes on at the other edge"""
    edit(page); page.js("showTab('timeline');zoomShot=false"); way = lambda keys: page.js(f"wayLines({{keys:{json.dumps([dict(pitch=0, roll=0, fov=60, distance=0, speed=1, move=m, time=t, yaw=y) for t, y, m in keys])}}},0,1,.01)"); y = lambda v, before=0: page.js(f"wayAt(turnOf({v},{before}))")
    for to, times in ((1440, 4), (-1440, 4), (170, 0), (190, 1), (180, 0), (-180, 0)):
        for how in "linear", "ease", "smooth":
            runs = way([(0, 0, how), (1, to, how)]); up = 1 if to > 0 else -1; assert len(runs) == times + 1 and all(abs(v) <= 180 + 1e-5 for r in runs for _, v in r), (to, how)
            assert all(a[-1] == [b[0][0], up * 180] and b[0][1] == -up * 180 for a, b in zip(runs, runs[1:])) and all((q[1] - p[1]) * up >= -1e-5 for r in runs for p, q in zip(r, r[1:])), (to, how)      # no stroke across the picture
    assert [r[-1][0] for r in way([(0, 0, "linear"), (1, 1440, "linear")])[:-1]] == pytest.approx([.125, .375, .625, .875]); fast = way([(0, 0, "linear"), (.005, 1440, "linear"), (1, 1440, "linear")]); assert len(fast) == 5         # between two places that are looked at
    assert len(way([(0, 0, "hold"), (.5, 1000, "linear"), (1, 1000, "linear")])) == 2                                                          # a jump
    assert y(10) == y(370) == y(-350) and y(0) == page.js("TOP+10+(rows().way-18)/2") and y(90) < y(0) < y(-90)
    top, foot = page.js("[wayAt(180),wayAt(-180)]"); assert {y(v) for v in (179.999, 180, 180.001, 540)} == {top} and {y(v, 400) for v in (-179.999, -180, -180.001)} == {foot} and top - 7 > 0 and foot + 7 < page.js("rows().top")
    page.js("change(()=>{shots.splice(1);const s=shot();Object.assign(s,{start:0,end:.3,cuts:[],keys:[0,.2].map((t,i)=>({...s.keys[0],time:t,yaw:180*i,speed:1}))});shots.push({...structuredClone(s),name:'next',start:.35,end:.65,keys:[{...s.keys[0],time:.4,yaw:360},{...s.keys[0],time:.6,yaw:540}]})});refresh()")
    spots = lambda: page.js("[keySpot(0),keySpot(1)].map(p=>p.y)"); one = spots(); page.js("sel=1;refresh()"); assert spots() == one == [y(0), top]
    at = page.js("(r=>(s=>[r.x+s.x,r.y+s.y])(keySpot(1)))($('tl').getBoundingClientRect())"); page.drag(at, at, 0); assert page.js("selK") == 1; page.js("selK=-1;sel=0;refresh()")      # taken at the edge, too


def test_more_room_while_it_plays(page):
    """Untouched, the picture takes the window and keeps its shape; the mouse, a key and a pause bring the controls back where they were"""
    edit(page); page.js("showTab('timeline');selK=-1;$('loop').checked=true;change(()=>{shots.splice(1);Object.assign(shot(),{start:0,end:.6,cuts:[],keys:[{...shot().keys[0],speed:1}]})})"); where = "['stage','play','tl','rmid'].map(i=>{const r=$(i).getBoundingClientRect();return[r.x,r.y,r.width,r.height]})"
    box = "(r=>[r.x,r.y,r.width,r.height])(cv.getBoundingClientRect())"; still = "![$('stage'),$('bar')].some(e=>e.getAnimations().length)"; page.wait(still); before, small = page.js(where), page.js(box)
    page.js("seek(.05)"); page.wait("!video.seeking"); page.click("#play"); page.wait("playing()"); page.js("video.pause()"); page.wait("!playing()"); page.js("window.runs=false;Object.defineProperty(video,'paused',{configurable:true,get:()=>!runs})")       # the clip is shorter than a second
    def play(): page.js('runs=true;touched=-1e5'); page.wait(f"rested&&{still}"); x, y, w, h = page.js(box); assert w == pytest.approx(1440, abs=2) and h == pytest.approx(810, abs=2) and y == pytest.approx(45, abs=2); assert page.js("getComputedStyle($('bar')).opacity") == "0"
    play(); assert page.js(where)[1:] == before[1:] and page.js("cv.width") == pytest.approx(1440, abs=2)
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=700, y=300); assert page.js("!rested&&playing()"); page.wait(still); assert page.js(where) == before and page.js(box) == small; page.middle("#play")
    play(); page.key("g"); assert page.js("!rested"); play(); page.js("runs=false"); page.wait(f"!rested&&{still}"); assert page.js(where) == before
    page.js("$('menu').open=true;runs=true;touched=-1e5"); page.js(DRAWN); assert page.js("!rested"); page.js("runs=false;delete video.paused;$('menu').open=false;$('loop').checked=false")       # not while something is open


# the words on the page that are hard to read: their contrast with what lies behind them, without what is switched off or written on a picture
FAINT = """(()=>{const c=document.createElement('canvas');c.width=c.height=1;const g=c.getContext('2d',{willReadFrequently:true}),rgba=s=>{g.clearRect(0,0,1,1);g.fillStyle=s;g.fillRect(0,0,1,1);const d=g.getImageData(0,0,1,1).data;return[d[0],d[1],d[2],d[3]/255]},
 light=a=>{const f=a.map(v=>(v/=255)<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*f[0]+.7152*f[1]+.0722*f[2]},over=(f,b)=>b.map((v,i)=>v*(1-f[3])+f[i]*f[3]),
 behind=e=>{const l=[];for(;e;e=e.parentElement)l.unshift(rgba(getComputedStyle(e).backgroundColor));return l.reduce((b,f)=>over(f,b),[0,0,0])},out=[],w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 while(w.nextNode()){const e=w.currentNode.parentElement,t=w.currentNode.textContent.trim();if(!t||!e.offsetWidth||!e.checkVisibility()||e.closest('[disabled],#stage'))continue;
  const b=behind(e),l=[light(b),light(over(rgba(getComputedStyle(e).color),b))].sort((a,b)=>b-a),r=(l[0]+.05)/(l[1]+.05);if(r<4.5)out.push([t.slice(0,30),r])}return out})()"""


def test_words_can_be_read(page):
    """On every tab and in every tint, as the guidelines for accessible pages ask for small text"""
    page.js("location.hash=''"); page.wait("!$('clips').hidden&&document.querySelector('.card')"); assert page.js(FAINT) == []
    edit(page); settled = "!document.body.getAnimations().length"
    for hue in range(0, 360, 60):
        page.js(f"document.body.style.setProperty('--h',{hue});document.body.style.setProperty('--ha',{(hue + 180) % 360})")
        for tab in TABS: page.js(f"showTab('{tab}');$('render').open=true"); page.wait(settled); page.js(DRAWN); assert page.js(FAINT) == [], (hue, tab)
    page.js("$('render').open=false;showTab('timeline');tint(null)")
