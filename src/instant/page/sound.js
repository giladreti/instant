"use strict";
// The Sound tab, the whole film with its music at the foot of the timeline, and the music while the clip plays. Music is in seconds of the film, P.music:
// [{file, at, from, length (null: to the end), level, fade, repeat, duck}]; docs/projects.md explains them. The server makes the real mix, music.py
const Sound=(()=>{
const RATE=48000,BLOCK=1024,PIECE=5,LEAST=.5,LANE=24,TOPS=2;
let songs=[],listed=false,data=new Map(),chosen=0,drag=null,drawn="",talk=null,talkOf=-1,players=[];     // songs: what the server has, by number. data: what it knows of each, by file
const idOf=file=>songs.find(s=>s.file===file)?.id,nameOf=m=>m.file.split(/[\\/]/).pop(),of=m=>data.get(m.file)||{};

// ---- the project file
const read=list=>(Array.isArray(list)?list:[]).map(m=>({file:String(m.file),at:m.at||0,from:m.from||0,length:m.length??null,level:m.level??100,fade:[...(m.fade||[0,0])],repeat:!!m.repeat,duck:m.duck||0}));
function written(){
 const end=film().seconds;
 return P.music.map(m=>({file:m.file,...(m.at?{at:round3(m.at)}:{}),...(m.from?{from:round3(m.from)}:{}),...(m.length!==null&&m.at+m.length<end-.03?{length:round3(m.length)}:{}),...(m.level!==100?{level:m.level}:{}),
  ...(m.fade[0]||m.fade[1]?{fade:m.fade}:{}),...(m.repeat?{repeat:true}:{}),...(m.duck?{duck:m.duck}:{})}))}

// ---- from seconds of the clip to seconds of the film: the frames that project.pieces finds
function parts(sh){
 const F=t=>Math.min(C.frames,Math.round(t*C.fps)),a=F(sh.start),b=F(sh.end),spans=[],out=[];let p=a;
 for(const c of sh.cuts){if(F(c[0])>p)spans.push([p,Math.min(F(c[0]),b)]);p=Math.max(p,F(c[1]));if(p>=b)break}if(p<b)spans.push([p,b]);
 const ways=[[a,1],...sh.keys.map(k=>[F(k.time),k.speed])];let at=0;
 for(const[s,e]of spans){let last=null;ways.forEach(([from,speed],i)=>{const x=Math.max(s,from),y=Math.min(e,i+1<ways.length?ways[i+1][0]:b);if(y<=x)return;if(last&&last.speed===speed)last.many+=y-x;else out.push(last={first:x,many:y-x,speed})})}
 for(const q of out){q.frames=Math.ceil(q.many/q.speed-1e-9);q.at=at;at+=q.frames}
 return{list:out,frames:at}}
function film(){let at=0;const all=shots.map(s=>{const p=parts(s),q={at,...p};at+=p.frames;return q});return{all,frames:at,seconds:at/C.fps}}
function filmAt(i,t,f=film()){                            // null where the clip's second t is not in the film
 const n=t*C.fps+1e-6,s=f.all[i],q=s&&s.list.find(q=>n>=q.first&&n<q.first+q.many);return q?(s.at+q.at+(n-q.first)/q.speed)/C.fps:null}
function clipAt(t,f=film()){
 const n=clamp(Math.floor(t*C.fps+1e-6),0,f.frames-1),i=f.all.findIndex(s=>n<s.at+s.frames),s=f.all[i],q=s.list.find(q=>n<s.at+q.at+q.frames);return{shot:i,t:(q.first+Math.min(q.many-1,Math.floor((n-s.at-q.at)*q.speed)))/C.fps}}
function endOf(m,end){const d=of(m),all=m.repeat||!d.seconds?end:Math.min(end,m.at+d.seconds-m.from);return m.length===null?all:Math.min(all,m.at+m.length)}
const loopOf=m=>{const d=of(m);return d.seconds?d.seconds-m.from:Infinity};

// ---- what the server knows
async function load(){
 const id=C.id,mine=()=>C&&C.id===id;api("/api/clean").then(j=>{lacking=j.missing;if(mine())build()}).catch(()=>{});try{songs=await api("/api/songs")}catch(e){if(mine())say(e.message);return}
 for(const[k,d]of data)if(d.error)data.delete(k);listed=true;if(mine())build()}
function fetchSongs(){
 if(listed)for(const m of P.music)if(!data.has(m.file)){
  const n=idOf(m.file),d={};data.set(m.file,d);if(n===undefined){d.error="this song is not there";continue}
  api("/api/song/"+n).then(j=>Object.assign(d,j)).catch(e=>{d.error=e.message;setTimeout(()=>data.delete(m.file),5000)}).finally(()=>{drawn="";if(C)build()})}
 if(C&&talkOf!==C.id&&P.music.some(m=>m.duck)){
  const id=talkOf=C.id;talk=null;fetch("/api/talk/"+id).then(ok).then(r=>r.arrayBuffer()).then(b=>{if(talkOf===id)talk=new Uint8Array(b)}).catch(e=>say("Whether people talk is not known: "+e.message,6000))}}
const ok=async r=>{if(!r.ok)throw new Error((await r.json()).error);return r};
function put(file){
 const f=film(),here=filmAt(sel,T,f);if(P.music.length&&here!==null){const lasts=P.music.some(m=>endOf(m,f.seconds)>f.seconds-.1);if(lasts&&here<.05){say("There is music from the start to the end already. Move the playhead to where this one should begin, or shorten the other.",6000)}}
 change(()=>{P.music.push({file,at:P.music.length&&here!==null?round3(here):0,from:0,length:null,level:100,fade:[0,Math.min(2,Math.floor(f.seconds/4))],repeat:false,duck:0});chosen=P.music.length-1});
 if(!hearing){hear(true);say("Sound while playing is on now.")}}
async function send(f){
 $("addsong").disabled=true;$("songnote").textContent=`Reading ${f.name} …`;const id=C.id;
 try{const s=await(await ok(await fetch("/api/song?name="+encodeURIComponent(f.name),{method:"POST",headers:{"X-Insv":"1"},body:f}))).json();songs=await api("/api/songs");$("songnote").textContent="";if(C&&C.id===id)put(s.file)}
 catch(e){$("songnote").textContent=e.message==="Failed to fetch"?"The song could not be sent. Is instant web still running?":e.message}
 $("addsong").disabled=false;$("songfile").value=""}

// ---- a speaker beside each volume: a click silences it, another brings back what it was
const SPEAKER='<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 8v4h2.8l3.7 3.2V4.8L5.8 8z"/><path class="waves" d="M12.5 7.5a3.6 3.6 0 0 1 0 5M14.8 5.2a6.8 6.8 0 0 1 0 9.6"/><path class="line" d="M3 2.5l14 15"/></svg>';
const volumes=new Map();                                 // the last one that was heard, by what it is of
let hearing=false;
function hear(on){hearing=on;$("loud").classList.toggle("off",!on);$("loud").setAttribute("aria-pressed",on)}
function volume(box,label,what,most,key,get,set,tip,silence=()=>set(0),back=()=>0){  // what: in "Mute the ..."
 const b=el("button",{className:"spk",innerHTML:SPEAKER}),mark=v=>{b.classList.toggle("off",!v);b.setAttribute("aria-pressed",!v);b.title=v?`Mute ${what}`:`${what[0].toUpperCase()+what.slice(1)}: muted. Click for the volume from before`};
 const show=slider(box,label,[0,most,1],v=>{set(v);mark(v)},tip,()=>set(100));box.lastChild.classList.add("heard");box.lastChild.prepend(b);b.setAttribute("aria-label",`Mute ${what}`);
 b.onclick=()=>change(()=>{if(get())silence();else set(back()||volumes.get(key())||100)});
 return()=>{const v=get();if(v)volumes.set(key(),v);show(v);mark(v)}}

// ---- the tab
let setOwn,setLevel,setParts={},lacking="";
const PARTS=[["sound-voices","Voices","People talking","the voices"],["sound-wind","Wind","Wind and other rumble, such as motors","the wind"],["sound-rest","Everything else","Water, steps, music and so on","everything else"]];
function start(){
 $("loud").innerHTML=SPEAKER;$("loud").onclick=()=>hear(!hearing);hear(false);
 const silent=()=>opt(shot(),"sound")==="none";
 setOwn=volume($("ownlevel"),"Level","the clip's own sound",100,()=>shot().name+" own",()=>silent()?0:opt(shot(),"sound-level"),v=>{if(v)setOpt(shot(),"sound","sdk");if(v||!silent())setOpt(shot(),"sound-level",v)},"Of the sound the camera recorded. In project files: sound-level, and sound none for muted",
  ()=>setOpt(shot(),"sound","none"),()=>silent()&&opt(shot(),"sound-level"));
 for(const[k,name,tip,what]of PARTS)setParts[k]=volume($("cleanup"),name,what,200,()=>shot().name+" "+k,()=>opt(shot(),k),v=>{setOpt(shot(),k,v);note();ask()},`${tip}. 100 is as recorded, 0 takes it out. In project files: ${k}`);
 setLevel=volume($("songlevel"),"Level","the music",100,()=>"music "+P.music[chosen].file,()=>P.music[chosen].level,v=>P.music[chosen].level=v,"In project files: level");
 $("songduck").onchange=()=>change(()=>P.music[chosen].duck=$("songduck").checked?70:0);
 $("soundall").onclick=forAll(["sound","sound-level",...PARTS.map(p=>p[0])],"sound settings");
 $("addsong").onclick=()=>{$("addmenu").open=false;$("songfile").click()};$("songfile").onchange=()=>{const f=$("songfile").files[0];if(f)send(f)};

 const field=(id,fn)=>$(id).onchange=()=>{const v=parseFloat($(id).value),m=P.music[chosen];if(Number.isFinite(v)||id==="songlength"&&!$(id).value)change(()=>fn(m,Math.max(0,v)));else build()};
 field("songat",(m,v)=>m.at=round3(Math.min(v,film().seconds-LEAST)));field("songfrom",(m,v)=>{m.from=round3(Math.min(v,(of(m).seconds||1e9)-LEAST));if(m.length!==null&&!m.repeat&&m.length>=loopOf(m))m.length=null});
 field("songlength",(m,v)=>m.length=Number.isFinite(v)&&(m.repeat||v<loopOf(m)-.01)?round3(Math.max(LEAST,v)):null);
 for(const[id,j]of[["songin",0],["songout",1]])field(id,(m,v)=>{const long=endOf(m,film().seconds)-m.at;m.fade[j]=round3(Math.min(v,Math.max(0,long-m.fade[1-j])))});
 $("songhere").onclick=()=>{const t=filmAt(sel,T);if(t===null)say("The playhead is not in the film here.");else change(()=>P.music[chosen].at=round3(t))};
 $("songrepeat").onchange=()=>change(()=>{const m=P.music[chosen];m.repeat=$("songrepeat").checked;if(!m.repeat&&m.length!==null&&m.length>=loopOf(m))m.length=null});$("songdel").onclick=()=>change(()=>P.music.splice(chosen,1));
 const c=$("mt");c.onpointerdown=down;c.onpointermove=move;c.onpointerup=c.onpointercancel=up}
function build(){
 if(C.photo)return;fetchSongs();chosen=clamp(chosen,0,Math.max(0,P.music.length-1));const s=shot(),none=opt(s,"sound")==="none",m=P.music[chosen],f=film();
 setOwn();for(const i of $("ownlevel").querySelectorAll("input,button"))i.disabled=!C.sound;
 $("songs").replaceChildren(...(P.music.length>1?P.music:[]).map((m,i)=>el("button",{className:"song"+(i===chosen?" sel":""),title:m.file,onclick:()=>{chosen=i;build()}},el("span",{textContent:nameOf(m)}),el("small",{textContent:clock(m.at)}))));
 PARTS.forEach(([k],n)=>{setParts[k]();for(const i of $("cleanup").children[n].querySelectorAll("input,button"))i.disabled=none||!C.sound||!!lacking&&opt(s,k)===100});
 note();ask();
 $("oldsongs").replaceChildren(...songs.filter(s=>s.file).map(s=>el("button",{textContent:s.name,title:"Used before",onclick:()=>{$("addmenu").open=false;put(s.file)}})));
 $("onesong").hidden=!m;show();if(!m)return;
 const d=of(m),set=(id,v)=>{if(document.activeElement!==$(id)||drag)$(id).value=v};$("songname").textContent=nameOf(m);$("songname").title=d.error||(d.seconds?`The song has ${clock(d.seconds)}`:"");set("songat",+m.at.toFixed(2));set("songfrom",+m.from.toFixed(2));set("songlength",m.length===null?"":+m.length.toFixed(2));
 set("songin",m.fade[0]);set("songout",m.fade[1]);setLevel();$("songduck").checked=m.duck>0;$("songrepeat").checked=m.repeat;}
function control(i,name){if(i<P.music.length){chosen=i;showTab("sound");build();if(["from","length","repeat"].includes(name))$("songmore").open=true}return $({at:"songat",from:"songfrom",length:"songlength",fade:"songin",repeat:"songrepeat",level:"songlevel",duck:"songduck"}[name]||"songname")}

// the song in the tab, from where it begins to its end
function wave(m,d){
 const c=$("song"),r=Math.min(2,devicePixelRatio||1),w=c.clientWidth,h=c.clientHeight;if(!w)return;c.width=w*r;c.height=h*r;const g=c.getContext("2d");g.scale(r,r);g.fillStyle=shade.wave;if(!d.peaks)return;
 const from=Math.floor(m.from*100),many=(m.length===null||m.repeat?d.peaks.length-from:Math.min(d.peaks.length-from,m.length*100))/(w/3);
 for(let x=0;x<w;x+=3){const l=Math.max(1,loudest(d.peaks,from+x/3*many,many)*(h-4));g.beginPath();g.roundRect(x,(h-l)/2,2,l,1);g.fill()}}
function loudest(peaks,from,many){let top=0;for(let i=Math.floor(from);i<Math.min(peaks.length,Math.floor(from+Math.max(1,many)));i++)if(peaks[i]>top)top=peaks[i];return top/255}

// ---- the lane at the foot of the timeline: the whole film, and the music under it
function show(){const c=$("mt"),hidden=!C||C.photo;if(c.hidden!==hidden){c.hidden=hidden;drawn=""}}
function lanes(f){                                       // music that overlaps lies one below the other
 const ends=[];return P.music.map(m=>{let i=ends.findIndex(e=>e<=m.at+.001);if(i<0)i=ends.length;ends[i]=endOf(m,f.seconds);return i})}
function draw(now){
 const c=$("mt");if(c.hidden||!c.clientWidth)return;const f=film(),lane=lanes(f),d=Math.min(2,devicePixelRatio||1),w=Math.round(c.clientWidth*d),at=now===null?-1:Math.round(now/f.seconds*w),tab=document.body.dataset.tab;
 const{ink,acc}=shade,sig=JSON.stringify([C.id,w,at,chosen,tab,P.music,f.all,P.music.map(m=>[of(m).seconds,!!of(m).peaks]),shade]);if(sig===drawn)return;drawn=sig;if(tab==="sound"&&P.music.length)wave(P.music[chosen],of(P.music[chosen]));
 c.width=w;c.height=c.clientHeight*d;const g=c.getContext("2d"),X=t=>t/f.seconds*w,top=TOPS*d,all=LANE*d,h=all/Math.max(1,...lane.map(n=>n+1)),name=`film ${clock(f.seconds)}`;g.font=`${11*d}px ${getComputedStyle(document.body).fontFamily}`;
 const block=(x,y,l,h,r)=>{g.beginPath();g.roundRect(x,y,Math.max(1,l),h,Math.min(r,Math.max(1,l)/3,h/2))};
 if(!P.music.length){g.fillStyle=acc;g.globalAlpha=.06;const x=g.measureText(name).width+12*d;block(x,top,w-x,all,8*d);g.fill();g.globalAlpha=1}
 P.music.forEach((m,i)=>{
  const a=X(m.at),b=X(endOf(m,f.seconds)),y=top+lane[i]*h,o=of(m),loop=loopOf(m),on=i===chosen&&tab==="sound";if(b<=a)return;
  g.save();block(a,y,b-a,h,8*d);g.globalAlpha=.15;g.fillStyle=acc;g.fill();g.clip();g.globalAlpha=tab==="sound"?.95:.55;
  if(o.peaks)for(let x=a+3*d;x<b;x+=4*d){let t=x/w*f.seconds-m.at;if(m.repeat)t%=loop;const l=Math.max(d,loudest(o.peaks,(t+m.from)*100,4*d/w*f.seconds*100)*m.level/100*(h-6*d));block(x,y+(h-l)/2,2*d,l,d);g.fill()}
  g.globalAlpha=.5;g.fillStyle=shade.ground();for(const[x,v]of[[a,m.fade[0]],[b,-m.fade[1]]])if(v){g.beginPath();g.moveTo(x,y);g.lineTo(x+X(v),y);g.lineTo(x,y+h);g.fill()}
  g.restore();if(on&&P.music.length>1){g.strokeStyle=acc;g.lineWidth=1.5*d;block(a+d,y+d,b-a-2*d,h-2*d,8*d);g.stroke()}});
 g.fillStyle=shade.ground();f.all.forEach((s,i)=>s.list.forEach((q,j)=>{const p=j&&s.list[j-1];if(j?q.first!==p.first+p.many:i)g.fillRect(X((s.at+q.at)/C.fps)-d,top,2*d,all)}));
 if(!P.music.some(m=>X(m.at)<g.measureText(name).width+4*d)){g.fillStyle=ink;g.globalAlpha=.6;g.fillText(name,2*d,top+all/2+4*d);g.globalAlpha=1}
 if(at>=0){g.fillStyle=ink;g.globalAlpha=.6;g.fillRect(clamp(at,d,w-d)-d,0,2*d,c.height);g.globalAlpha=1}}
function place(e){
 const r=$("mt").getBoundingClientRect(),f=film(),px=r.width/f.seconds,t=(e.clientX-r.left)/px,lane=lanes(f),row=Math.floor((e.clientY-r.top-TOPS)/LANE*Math.max(1,...lane.map(n=>n+1)));let hit=null;
 P.music.forEach((m,i)=>{if(lane[i]!==row)return;const a=m.at,b=endOf(m,f.seconds),near=Math.min(7/px,(b-a)/4);if(t<a-4/px||t>b+4/px)return;hit={i,edge:t<a+near?0:t>b-near?1:null}});
 return{t,px,f,hit}}
function down(e){
 if(!C||e.button)return;const p=place(e);$("mt").setPointerCapture(e.pointerId);video.pause();
 if(!p.hit){drag={seek:true};go(p);return}
 if(chosen!==p.hit.i){chosen=p.hit.i;build()}const m=P.music[chosen];drag={...p.hit,x:e.clientX,t:p.t,was:{...m,fade:[...m.fade]},end:endOf(m,p.f.seconds),before:snapshot(),moved:false}}
function go(p){const q=clipAt(clamp(p.t,0,p.f.seconds-1e-3),p.f);if(q.shot!==sel){sel=q.shot;selK=-1;mark=[null,null];refresh();fitCanvas()}seek(q.t)}
function move(e){
 if(!C)return;const p=place(e);if(!drag){const o=p.hit&&of(P.music[p.hit.i]),t=p.hit?nameOf(P.music[p.hit.i])+(o.error?": "+o.error:"")+"\nDrag to move it, its ends to trim it":"The whole film"+(P.music.length?"":". Music that you add under Sound lies here");hint($("mt"),t);$("mt").style.cursor=!p.hit?"":p.hit.edge===null?"grab":"ew-resize";return}
 if(drag.seek){go(p);return}if(!drag.moved&&Math.abs(e.clientX-drag.x)<3)return;drag.moved=true;
 const m=P.music[drag.i],o=drag.was,all=p.f.seconds,near=v=>{const t=[0,...p.f.all.map(s=>(s.at+s.frames)/C.fps)].reduce((a,b)=>Math.abs(b-v)<Math.abs(a-v)?b:a);return Math.abs(t-v)*p.px<7?t:v};
 if(drag.edge===1){
  const end=near(clamp(o.at+drag.end-o.at+p.t-drag.t,o.at+LEAST,all)),most=o.repeat?all:Math.min(all,o.at+loopOf(o));m.length=end>=most-.01?null:round3(end-o.at)}
 else if(drag.edge===0){
  const at=clamp(near(o.at+p.t-drag.t),Math.max(0,o.at-o.from),drag.end-LEAST),by=at-o.at;m.at=round3(at);m.from=round3(o.from+by);m.length=o.length===null?null:round3(o.length-by)}
 else m.at=round3(clamp(near(o.at+p.t-drag.t),0,Math.max(0,all-LEAST)));
 const long=endOf(m,all)-m.at;m.fade=[Math.min(o.fade[0],round3(long/2)),Math.min(o.fade[1],round3(long/2))];build()}
function up(e){const d=drag;drag=null;if(d&&!d.seek&&!d.moved&&e.type==="pointerup")go(place(e));if(d&&d.before&&d.moved){undoTo(d.before);refresh()}}

// ---- the parts of the clip's own sound, for playing: the server takes the shot apart once, in pieces of 5 s, and parts.js plays those round the playhead. Until they are there the video is heard
let ready=new Set(),held=new Set(),fetching=false,asking=null,told="",mixer=null,mixing=false,beat=null;       // ready: pieces the server has. held: those the player has
const changed=s=>PARTS.some(([k])=>opt(s,k)!==100),parted=s=>changed(s)&&opt(s,"sound")!=="none"&&C.sound&&!lacking;
function shotPieces(s){                                  // those round the playhead first
 const out=new Set();for(const q of parts(s).list)if(q.speed<=4)for(let k=Math.floor(q.first/C.fps/PIECE);k<=Math.floor((q.first+q.many-1)/C.fps/PIECE);k++)out.add(k);
 const all=[...out].sort((a,b)=>a-b),now=Math.floor(T/PIECE);return[...all.filter(k=>k>=now),...all.filter(k=>k<now).reverse()]}
async function ask(){
 if(asking||!C||C.photo||!parted(shot()))return;const id=C.id,want=shotPieces(shot());if(want.every(k=>ready.has(k))){tell("You hear these levels while playing.");return}
 const mine=asking={};let j,wait=true;
 try{j=await api("/api/parts/"+id,{pieces:want});if(asking!==mine)return;for(const k of j.ready)ready.add(k);if(j.error)throw new Error(j.error);
  tell(j.left?`Taking this shot's sound apart: ${(j.of-j.left)*PIECE} of ${j.of*PIECE} s. What is not done yet plays as recorded.`:"You hear these levels while playing.");wait=j.left>0}
 catch(e){if(asking!==mine)return;tell("The sound could not be taken apart: "+e.message);wait=false}
 if(wait)await new Promise(r=>setTimeout(r,700));if(asking===mine){asking=null;if(wait)ask()}}
function tell(text){told=text;note()}
function note(){
 $("cleannote").title=C&&C.sound&&!lacking&&!changed(shot())?"That takes about as long as the shot.":"";$("cleannote").textContent=!C||!C.sound?"":lacking?lacking[0].toUpperCase()+lacking.slice(1)+".":!changed(shot())?"The first change has the sound taken apart, once.":opt(shot(),"sound")==="none"?"":told}
async function player(){                                  // the player, when it is first needed
 mixer={};try{const ctx=new AudioContext({sampleRate:RATE,latencyHint:"interactive"});await ctx.audioWorklet.addModule("parts.js");const node=new AudioWorkletNode(ctx,"parts",{numberOfInputs:0,outputChannelCount:[2]});node.connect(ctx.destination);mixer={ctx,node}}
 catch(e){mixer={failed:true};say("This browser cannot play the levels of the parts; a render has them. "+e.message,8000)}}
async function feed(t,v){                                // the next 10 s of playing, over cuts
 const s=shot(),last=Math.floor((C.frames-1)/C.fps/PIECE),want=[];let at=t;
 for(let i=0;i<=10;i++){const c=s.cuts.find(c=>at>=c[0]-1e-6&&at<c[1]-1e-6);if(c)at=c[1];const k=Math.floor(at/PIECE);if(k<=last&&!want.includes(k))want.push(k);at+=Math.max(1,v)}
 const gone=[...held].filter(k=>!want.includes(k)&&k!==want[0]-1);if(held.size>6&&gone.length){for(const k of gone)held.delete(k);mixer.node.port.postMessage({drop:gone})}
 const k=want.find(k=>ready.has(k)&&!held.has(k));if(fetching||k===undefined)return;const id=C.id;fetching=true;
 try{const r=await fetch(`/api/parts/${id}/${k}`);if(r.ok){const data=new Float32Array(await r.arrayBuffer());if(C&&C.id===id){held.add(k);mixer.node.port.postMessage({piece:k,data},[data.buffer])}}
  else if(C&&C.id===id){ready.delete(k);if(r.status===404)ask()}}                      // the cache was emptied
 catch{}finally{fetching=false}}
function mix(on,t,v,level){                              // whether the parts are heard instead of the video
 const s=shot();if(!mixing&&!parted(s)){if(beat)hush();return false}
 if(!hearing){hush();return false}if(!mixer)player();if(!mixer.node)return false;
 feed(t,v);const k=x=>Math.min(Math.floor(x/PIECE),Math.floor((C.frames-1)/C.fps/PIECE)),ok=held.has(k(t))&&held.has(k(t+.3*v));
 if(!on||!ok){hush();mixing=ok&&parted(s);return false}
 const ctx=mixer.ctx;clearTimeout(mixer.rest);if(ctx.state!=="running"){ctx.resume();return false}
 const now=ctx.currentTime,rate=video.playbackRate,far=beat?t-(beat.pos+(now-beat.at)*beat.speed):1;                        // the video's clock comes in steps: followed softly, but for jumps
 beat={pos:!beat||beat.speed!==rate||Math.abs(far)>.08?t:t-far*.95,at:now,speed:rate};
 mixer.node.port.postMessage({clock:{...beat,pos:beat.pos+((ctx.outputLatency||0)+(ctx.baseLatency||0))*rate},levels:PARTS.map(([k])=>opt(s,k)/100*level)});return mixing=true}
function hush(){if(!beat)return;beat=null;mixer.node.port.postMessage({clock:null});mixer.rest=setTimeout(()=>mixer.ctx.suspend(),1000)}
function forget(){ready.clear();asking=null;told="";mixing=false;if(mixer?.node){hush();mixer.node.port.postMessage({drop:[...held]})}held.clear()}

// ---- while it plays. The clip's frames lead; the music runs by itself and is put right when it gets away from them
function spoken(t){if(!talk)return 0;const c=Math.round(t*RATE/BLOCK);let n=0;for(let i=c-12;i<=c+12;i++)n+=talk[i]||0;return n/25}
let lastAt=null;
function faded(s,now,f){if(now===null||!f||!(s.fade[0]||s.fade[1]))return 1;const q=f.all[sel],x=now-q.at/C.fps,all=q.frames/C.fps;return clamp(Math.min(s.fade[0]?x/s.fade[0]:1,s.fade[1]?(all-x)/s.fade[1]:1),0,1)}      // as project.loudness
function tick(){
 if(C.photo)return;const on=playing(),loud=hearing,s=shot(),f=film(),t=on?video.currentTime-.3/C.fps:T;let now=f?filmAt(sel,t,f):null;
 const v=speedAt(s,t),silent=!loud||opt(s,"sound")==="none"||v>4,level=opt(s,"sound-level")/100*faded(s,now,f),apart=mix(on&&!silent&&!video.seeking,on?video.currentTime:T,v,level);
 if(video.muted!==(silent||apart))video.muted=silent||apart;if(Math.abs(video.volume-level)>.001)video.volume=level;
 if(on&&f&&(video.seeking||now===null)&&lastAt)now=Math.min(f.seconds,lastAt.now+(performance.now()-lastAt.when)/1000*lastAt.rate);else if(on&&now!==null)lastAt={now,when:performance.now(),rate:+$("rate").value};else if(!on)lastAt=null;
 draw(now);play(on&&loud&&now!==null?now:null,f,t,s,v)}
function play(now,f,t,s,v){
 const rate=+$("rate").value;
 P.music.forEach((m,i)=>{
  let p=players[i];const n=idOf(m.file),end=f?endOf(m,f.seconds):0,on=now!==null&&now>=m.at&&now<end&&n!==undefined&&!of(m).error;
  if(!on){if(p&&!p.paused)p.pause();return}
  if(!p||p.song!==n){if(p)quiet(p);p=players[i]=new Audio("/api/samples/"+n);p.song=n;p.preload="auto"}
  const into=now-m.at,talks=m.duck&&opt(s,"sound")!=="none"&&opt(s,"sound-level")&&opt(s,"sound-voices")&&v<=4?spoken(t):0;let want=m.from+(m.repeat?into%loopOf(m):into);
  p.volume=clamp(m.level/100*(m.fade[0]?Math.min(1,into/m.fade[0]):1)*(m.fade[1]?Math.min(1,(end-now)/m.fade[1]):1)*(1-m.duck/100*talks),0,1);
  if(p.readyState<1)return;
  const jump=()=>{p.put=performance.now();p.currentTime=want+p.late*rate};                    // late: how long a browser takes to go there, learnt below
  if(p.paused){p.late??=.05;p.fresh=true;p.playbackRate=rate;if(!p.seeking)jump();p.play().catch(()=>{});return}if(p.seeking)return;
  const off=p.currentTime-want,since=performance.now()-p.put;if(since>350&&(Math.abs(off)>.25||p.fresh&&Math.abs(off)>.05)){p.late=clamp(p.late-off/rate,0,.5);p.fresh=false;jump();return}
  const r=rate*(Math.abs(off)<.012?1:1-clamp(off,-.08,.08)*.75);if(Math.abs(p.playbackRate-r)>.002)p.playbackRate=r});
 for(const p of players.splice(P.music.length))quiet(p)}
function quiet(p){p.pause();p.removeAttribute("src");p.load()}
function leave(){forget();volumes.clear();for(const p of players)quiet(p);players=[];talk=null;talkOf=-1;lastAt=null;drawn="";$("mt").hidden=true}
return{read,written,load,start,build,show,control,tick,leave,film,filmAt,clipAt,get players(){return players},get data(){return data},get mixer(){return mixer},get mixing(){return !!beat},get held(){return held},get hearing(){return hearing},choose:i=>{chosen=i;build()}}})();
