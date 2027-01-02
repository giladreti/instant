"use strict";
// Boundaries round the objects of a clip, on a canvas above the picture: they are never part of a render. docs/tracking.md describes the file and
// what to draw between two sights; the first part is from there.
const Objects=(()=>{
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const dir=(yaw,pitch)=>[Math.sin(yaw*RAD)*Math.cos(pitch*RAD),Math.sin(pitch*RAD),-Math.cos(yaw*RAD)*Math.cos(pitch*RAD)];
const angle=(a,b)=>Math.atan2(Math.hypot(...cross(a,b)),dot(a,b));
function way(a,b,k){                     // the part k of the way from a to b, also beyond b
 const w=angle(a,b);if(w<1e-6||w>3.1)return a;const x=Math.sin((1-k)*w)/Math.sin(w),y=Math.sin(k*w)/Math.sin(w);return a.map((v,i)=>x*v+y*b[i])}
function carry(v,a,b){                   // v turned as a is to get to b
 const c=cross(a,b),d=dot(a,b),e=dot(c,v)/(1+d),f=cross(c,v);return d<-.999?v:v.map((x,i)=>d*x+f[i]+e*c[i])}
function boundary(o,t){                  // {middle, pieces: [[direction, ...], ...], other: those of the farther sight, k: how far it is from the first to the second}, or null while it is out of sight
 const near=1e-3+.5/(typeof C!=="undefined"&&C?C.fps:1e3),s=o.seen.find(s=>s[0]-near<=t&&t<=s[1]+near);if(!s)return null;
 const there=o.sights.filter(x=>s[0]<=x.time&&x.time<=s[1]);if(!there.length)return null;
 let p=there.filter(x=>x.time<=t).pop(),q=there.find(x=>x.time>t);p=p||q;q=q||p;
 const k=p===q?0:(t-p.time)/(q.time-p.time),size=x=>Math.max(x.width,x.height),middle=way(dir(p.yaw,p.pitch),dir(q.yaw,q.pitch),k);
 const here=n=>{const at=dir(n.yaw,n.pitch),grow=size(p)**(1-k)*size(q)**k/size(n);return[n.outline,...(n.more||[])].map(l=>l.map(c=>way(middle,carry(dir(...c),at,middle),grow)))};
 const own=fine.get(o.id),made=own&&typeof C!=="undefined"&&C&&own.get(frameOf(t));
 if(made)return{middle,k:0,other:null,pieces:made.map(l=>{const out=[];for(let i=0;i<l.length;i+=2)out.push(dir(l[i]/100,l[i+1]/100));return out})};
 return{middle,k,pieces:here(k<.5?p:q),other:p===q?null:here(k<.5?q:p)}}
// outlines for every frame between two sights, made in the background (between.py): object -> frame -> its pieces, or null where the sight itself is of that frame
const fine=new Map();

// ---- from directions to the picture: viewer.js the other way round. 0 to 1 from the left and from the top, or null behind the camera
function placer(v,r){
 if(v.whole)return c=>[Math.atan2(c[0],-c[2])/(2*Math.PI)+.5,.5-Math.asin(clamp(c[1],-1,1))/Math.PI];
 const m=axesOf(v),[rx,ry]=reachOf(v,r),d=v.distance,bent=paniniOn(v,r);
 return c=>{
  let[x,y,z]=[0,3,6].map(i=>dot(c,m.slice(i,i+3)));
  if(bent){const h=Math.hypot(x,z)||1e-9,s=d-z/h;if(s<.02)return null;x*=(d+1)/s/h;y*=(d+1)/s/h}
  else{if(d-z<.02||d*z>=1)return null;x/=d-z;y/=d-z}
  return[(x/rx+1)/2,(1-y/ry)/2]}}
// a closed line as runs of places; edges are parts of great circles
function runs(piece,place,whole){
 const fine=piece.flatMap((a,i)=>{const b=piece[(i+1)%piece.length];return[0,.25,.5,.75].map(k=>{const c=a.map((x,j)=>x+(b[j]-x)*k),n=Math.hypot(...c);return c.map(x=>x/n)})});
 const out=[];let run=null,was=null;
 for(const c of[...fine,fine[0]]){
  const p=place(c);if(!p){run=null;continue}
  if(whole&&was)p[0]-=Math.round(p[0]-was);was=p[0];                 // on past the side of the sphere, not back across it
  if(!run)out.push(run=[]);run.push(p)}
 return out}

let file={objects:[]},from="",other=null,otherFor="",picked="",marks=[],style=store.get("marks");if(!["outline","box","off"].includes(style))style="outline";
const page=$("marks"),pen=page.getContext("2d"),same=(a,b)=>a.every((x,i)=>x===b[i]);
const steady=k=>!k||k.flowstate===false?"unstabilised":k.lock?"lock":"flowstate";
// directions belong to the stabilisation they were found with; a shot with another one shows the same things elsewhere
function turner(f){
 const own=steady(file.looked),now=steadyOf(shot());if(own===now)return c=>c;
 const sig=C.id+own;if(otherFor!==sig){otherFor=sig;other=null;fetch(`/api/turns/${C.id}?steady=${own}`).then(r=>r.ok?r.arrayBuffer():null).then(b=>{if(b&&otherFor===sig)other=new Float32Array(b)}).catch(()=>{})}
 if(!other||!turns)return null;
 const a=other.subarray(9*f,9*f+9),b=turns.subarray(9*f,9*f+9);
 return c=>{const m=[0,3,6].map(i=>a[i]*c[0]+a[i+1]*c[1]+a[i+2]*c[2]);return[0,1,2].map(i=>b[i]*m[0]+b[i+3]*m[1]+b[i+6]*m[2])}}
function marked(t,v,r,f,W,H){             // [{o, lines: [[x, y], ...] in pixels, box}] of what is in the picture
 const turn=turner(f),place=placer(v,r),out=[];if(!turn)return out;
 for(const o of file.objects){
  const b=boundary(o,t);if(!b)continue;
  const seen=l=>l.flatMap(l=>runs(l.map(turn),place,v.whole)).map(l=>l.map(([x,y])=>[x*W,y*H])),lines=seen(b.pieces),round=edges(lines);if(!round)continue;
  const far=b.other&&edges(seen(b.other)),k=Math.min(b.k,1-b.k),turnBy=v.whole&&far?W*Math.round((round[0]+round[2]-far[0]-far[2])/2/W):0;
  const box=far?round.map((x,i)=>x*(1-k)+(far[i]+(i%2?0:turnBy))*k):round;                             // its sides go evenly from those of one sight to those of the next
  for(const by of v.whole?[-W,0,W]:[0]){
   const x0=clamp(box[0]+by,0,W),x1=clamp(box[2]+by,0,W),y0=clamp(box[1],0,H),y1=clamp(box[3],0,H);
   if(x1-x0>.5&&y1-y0>.5)out.push({o,lines:lines.map(l=>l.map(([x,y])=>[x+by,y])),box:[x0,y0,x1,y1]})}}
 return out}
function edges(lines){const p=lines.flat(),xs=p.map(p=>p[0]),ys=p.map(p=>p[1]);return p.length<2?null:[Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)]}
// Between two sights only a box moves evenly, the shape jumps from one to the next. So while the picture moves there are boxes, and outlines where every frame has its own
const parts=new Map();let moved=-1e9,drawnAt=0,last="";      // object -> how much of its outline is there: 1 all of it, 0 the box
function settle(now,sig,f){
 if(sig!==last||playing()||video.seeking||drag||tlDrag){moved=now;last=sig}
 const step=Math.min(100,now-drawnAt)/150,still=style==="off"||now-moved>250;drawnAt=now;
 for(const o of file.objects){
  const own=fine.get(o.id),to=style!=="box"&&(still||own&&own.has(f))?1:0,part=parts.get(o.id)??to;parts.set(o.id,to>part?Math.min(to,part+step):Math.max(to,part-step))}
 return file.objects.map(o=>parts.get(o.id)).join()}
let drawn="";
function draw(t,v,r,f){
 const W=cv.clientWidth,H=cv.clientHeight,dpr=devicePixelRatio||1,on=style!=="off"&&file.objects.length>0||!!marking,line=settle(performance.now(),[t,v.whole,v.panini,r,W,H,...TURNS.map(n=>v[n])].join(),f);if(!on){page.hidden=true;drawn="";marks=[];return}
 const sig=[line,made,!!marking,marking&&marking.clicks.length,t,W,H,cv.offsetLeft,cv.offsetTop,style,picked,from,r,v.whole,v.panini,!!other,turns?turns[9*f]:0,steadyOf(shot()),...TURNS.map(n=>v[n])].join();if(sig===drawn)return;drawn=sig;
 if(page.width!==Math.round(W*dpr)||page.height!==Math.round(H*dpr)){page.width=Math.round(W*dpr);page.height=Math.round(H*dpr)}
 Object.assign(page.style,{left:cv.offsetLeft+"px",top:cv.offsetTop+"px",width:W+"px",height:H+"px"});
 pen.setTransform(dpr,0,0,dpr,0,0);pen.clearRect(0,0,W,H);pen.lineJoin=pen.lineCap="round";pen.font="600 12px system-ui,sans-serif";
 marks=(style==="off"?marked(t,v,r,f,W,H).filter(m=>m.o.id===marking.id):marked(t,v,r,f,W,H)).sort((a,b)=>(a.o.id===picked)-(b.o.id===picked));const taken=[];
 page.hidden=!marks.length&&!marking;                     // Chrome may show a canvas that was only cleared as it was before
 for(const m of marks){
  const mine=m.o.id===picked,line=parts.get(m.o.id),box=new Path2D(),own=new Path2D(),[x0,y0,x1,y1]=m.box;
  box.rect(x0,y0,x1-x0,y1-y0);for(const l of m.lines)l.forEach(([x,y],i)=>i?own.lineTo(x,y):own.moveTo(x,y));m.path=line<.5?box:own;
  for(const[p,there]of[[box,1-line],[own,line]])if(there>0){pen.globalAlpha=there;pen.strokeStyle="rgba(0,0,0,.55)";pen.lineWidth=mine?5.5:4;pen.stroke(p);pen.strokeStyle=mine?"#fff3b0":"#e0a83a";pen.lineWidth=mine?3:1.8;pen.stroke(p)}
  pen.globalAlpha=1}
 if(marking){
  const place=placer(v,r);if(frameOf(t)===marking.frame)for(const[yaw,pitch,on]of marking.clicks){const p=place(dir(yaw,pitch));if(!p)continue;pen.beginPath();pen.arc(p[0]*W,p[1]*H,5,0,7);pen.fillStyle=on?"#7ee081":"#ff7a6b";pen.fill();pen.strokeStyle="#000";pen.lineWidth=1.5;pen.stroke()}
  if(marking.drag){const[[a,b],[c,d]]=marking.drag;pen.setLineDash([6,4]);pen.strokeStyle="#fff";pen.lineWidth=1.5;pen.strokeRect(Math.min(a,c)*W,Math.min(b,d)*H,Math.abs(c-a)*W,Math.abs(d-b)*H);pen.setLineDash([])}}
 for(const m of[...marks].reverse()){     // names last, the selected one first; each moves up until it covers none before it
  const mine=m.o.id===picked,w=pen.measureText(m.o.name).width+12,x=clamp((m.box[0]+m.box[2]-w)/2,0,Math.max(0,W-w));let y=Math.max(0,m.box[1]-25);
  for(let i=0;i<8;i++){const o=taken.find(o=>x<o[0]+o[2]&&o[0]<x+w&&y<o[1]+22&&o[1]<y+22);if(!o)break;y=o[1]>=24?o[1]-23:o[1]+23}
  taken.push(m.tag=[x,y,w]);pen.fillStyle=mine?"#ffe08a":"rgba(0,0,0,.65)";pen.beginPath();pen.roundRect(x,y,w,20,4);pen.fill();pen.fillStyle=mine?"#14161a":"#ffe7b0";pen.fillText(m.o.name,x+6,y+14.5)}}
function hit(e){                          // the object at the mouse: its name, its line or inside it, the smallest first
 const r=cv.getBoundingClientRect(),k=cv.clientWidth/r.width,x=(e.clientX-r.left)*k,y=(e.clientY-r.top)*k,area=m=>(m.box[2]-m.box[0])*(m.box[3]-m.box[1]),dpr=devicePixelRatio||1;pen.lineWidth=14;
 const tag=marks.find(m=>m.tag&&x>=m.tag[0]&&x<=m.tag[0]+m.tag[2]&&y>=m.tag[1]&&y<=m.tag[1]+20);if(tag)return tag.o.id;
 const m=marks.filter(m=>m.path&&(pen.isPointInPath(m.path,x*dpr,y*dpr)||pen.isPointInStroke(m.path,x*dpr,y*dpr))).sort((a,b)=>area(a)-area(b))[0];return m?m.o.id:null}
function pick(id,show){picked=id===picked&&!show?"":id;rows();const r=$("things").querySelector(".thing.sel");if(r)r.scrollIntoView({block:"nearest"})}

// ---- the list in the tab
const span=([a,b])=>b-a<.3?`${a.toFixed(1)} s`:`${a.toFixed(1)}-${b.toFixed(1)} s`,name=()=>encodeURIComponent(projectName||C.name.replace(/\.\w+$/,"")),byId=id=>file.objects.find(o=>o.id===id);
let busy=null,missing="",removed=[],faces=new Map(),facing=false;
const tell=t=>{$("thingnote").textContent=t};
function rows(){
 for(const b of $("markstyle").children){const on=b.dataset.style===style;b.classList.toggle("on",on);b.setAttribute("aria-pressed",on)}
 $("oclear").hidden=!file.objects.some(o=>o.suggested);$("oback").hidden=!removed.length;
 for(const b of["osuggest","oshot","omark"])$(b).disabled=!!busy||!!missing;$("omark").classList.toggle("on",!!marking);$("omarking").hidden=!marking;$("obusy").hidden=!busy||busy.do==="mark";
 $("things").replaceChildren(...file.objects.map(o=>{
  const b=(t,title,f)=>el("button",{textContent:t,title,onclick:f,disabled:!!busy&&t!=="Aim"}),field=el("input",{type:"text",value:o.name,maxLength:80,title:"Name"});field.setAttribute("aria-label","Name");
  field.onchange=()=>field.value.trim()?edit({rename:o.id,name:field.value}):field.value=o.name;field.onkeydown=e=>{if(e.key==="Enter")field.blur()};
  const img=el("img",{alt:"",hidden:true}),url=faces.get(faceKey(o));if(url){img.src=url;img.hidden=false}
  const all=o.seen.map(span).join(", "),face=el("button",{className:"face",title:"Show it brighter in the picture",onclick:()=>pick(o.id)},img);face.setAttribute("aria-label",o.name);
  return el("div",{className:"thing"+(o.id===picked?" sel":"")},face,el("div",{},
   field,
   ...(C.photo?[]:[el("small",{title:"In sight "+all,textContent:o.seen.length>1?`${span([o.seen[0][0],o.seen[o.seen.length-1][1]])}, in ${o.seen.length} parts`:all})]),
   el("div",{className:"acts"},b("Aim","Point the camera at it here: one keyframe",()=>aim(o)),
    ...(C.photo?[]:[b("Follow","Keep the camera on it from the playhead until it goes out of sight",()=>steer(o,"follow")),b("Track shot","Keep the camera on it for the whole shot",()=>steer(o,"track"))]))),more(o))}));
 nextFace()}
function more(o){                          // the "…" at the end of a row
 const d=el("details",{className:"pop"}),s=el("summary",{className:"ib",innerHTML:icon("more"),title:"Go to it, rename, remove"}),shut=f=>()=>{d.open=false;f()};s.setAttribute("aria-label","More for "+o.name);
 const field=()=>d.parentElement.querySelector("input");
 d.append(s,el("div",{className:"menu"},...(C.photo?[]:[el("button",{textContent:"Go to it",title:"Go to where it is seen",onclick:shut(()=>{video.pause();if(!boundary(o,T))seek(o.sights[0].time);pick(o.id,true)})})]),el("button",{textContent:"Rename",onclick:shut(()=>{field().focus();field().select()})}),el("button",{textContent:"Remove",title:"Remove it from this list",disabled:!!busy,onclick:shut(()=>edit({remove:[o.id]}))})));return d}
const faceKey=o=>C.id+o.id+o.sights.length+","+o.sights[0].yaw+","+o.sights[0].width;
async function nextFace(){                 // one after the other, and none while something is looked for
 if(facing||busy||!C)return;const o=file.objects.find(o=>!faces.has(faceKey(o)));if(!o)return;
 facing=true;const key=faceKey(o),c=C;let url="";
 try{const r=await fetch(`/api/thing/${c.id}/${name()}/${encodeURIComponent(o.id)}`);if(r.ok)url=URL.createObjectURL(await r.blob());else if(r.status===409)url=null}catch{}
 facing=false;if(url===null){setTimeout(nextFace,1000);return}
 faces.set(key,url);if(C===c){const i=file.objects.findIndex(o=>faceKey(o)===key),img=i>=0&&$("things").children[i]&&$("things").children[i].querySelector("img");if(img&&url){img.src=url;img.hidden=false}nextFace()}}
async function load(){
 const c=C;let j;
 try{j=await api(`/api/objects/${c.id}/${name()}`);j.objects.forEach(o=>o.seen.length&&boundary(o,o.seen[0][0]))}catch(e){j={objects:[],error:"The file of objects cannot be used: "+e.message}}
 if(C!==c)return;take(j);if(j.error)tell(j.error);
 try{const s=await api("/api/find");if(C!==c)return;missing=s.missing;if(missing&&!j.error)tell("Finding is not set up: "+missing[0].toUpperCase()+missing.slice(1)+".");
  if(s.finding&&!busy){busy={...s.finding,other:s.finding.clip!==c.id};watch()}rows()}catch{}}
function take(j){const now=JSON.stringify(j);if(now===from)return;from=now;file=j;if(!byId(picked))picked="";rows();refill()}
async function edit(o){
 const c=C,gone=o.remove?file.objects.filter(x=>o.remove.includes(x.id)):[];
 try{const j=await api(`/api/objects/${c.id}/${name()}`,o);if(C!==c)return;removed=gone;tell(gone.length?`Removed ${gone.map(x=>x.name).join(", ")}.`:"");take(j)}catch(e){if(C===c)tell(e.message)}rows()}
$("oclear").onclick=()=>edit({remove:file.objects.filter(o=>o.suggested).map(o=>o.id)});
$("oback").onclick=()=>edit({add:removed});

// ---- looking for things. The answer to the request comes when it is done; how far it is is asked meanwhile
const DOING={suggest:"Looking in this frame",shot:"Looking through the shot",mark:"Finding its outline",follow:"Working out its path",track:"Working out its path"};
async function watch(){
 const me=busy,bar=$("obusy");
 while(busy===me){
  const n=me.of?Math.round(100*me.done/me.of):0,what=me.other?"Looking in another clip":DOING[me.do];bar.querySelector("i").style.width=n+"%";bar.querySelector("span").textContent=what+(me.of?` … ${n} %`:" …");
  await new Promise(r=>setTimeout(r,400));if(busy!==me)return;
  try{const s=(await api("/api/find")).finding;if(s)Object.assign(me,{done:s.done,of:s.of});else if(!me.mine){busy=null;load();return}}catch{}}}
async function find(o){                   // null if it failed or was stopped, which is said
 if(busy)return null;const c=C,s=shot(),me=busy={...o,done:0,of:0,mine:true};tell("");rows();watch();let j=null;
 try{j=await api(`/api/find/${c.id}/${name()}`,{at:T,start:s.start,end:s.end,steady:steadyOf(s),accessory:opt(s,"accessory"),...o});if(j.stopped){j=null;if(C===c)tell("Stopped.")}}catch(e){if(C===c)tell(e.message)}
 if(busy===me)busy=null;if(C!==c)return null;const said=$("thingnote").textContent;await load();if(said)tell(said);return j}
$("ostop").onclick=()=>api("/api/find/stop",{}).catch(e=>tell(e.message));
const names=ids=>ids.map(byId).filter(Boolean).map(o=>o.name).join(", ");
$("osuggest").onclick=async()=>{video.pause();endMarking();removed=[];const j=await find({do:"suggest"});if(j)tell(j.objects.length?`Found ${j.objects.length}: ${names(j.objects)}.`:"Nothing new in this frame. Mark it yourself if something is missing.")};
$("oshot").onclick=async()=>{endMarking();removed=[];const j=await find({do:"shot"});if(j)tell(j.objects.length?`Found ${j.objects.length}, each with its path through the shot: ${names(j.objects)}.`:"Nothing new in this shot.")};

// ---- marking: clicks, or a box
let marking=null,belongs=true;             // {frame, clicks, box, id, drag}
const fresh=()=>({frame:-1,clicks:[],box:null,id:null,drag:null});
function endMarking(){marking=null;cv.classList.remove("pick");rows()}
$("omark").onclick=()=>{if(marking){endMarking();return}video.pause();marking=fresh();belongs=true;cv.classList.add("pick");cv.classList.remove("over");adds();tell("");rows()};
$("odone").onclick=endMarking;$("onext").onclick=()=>{marking=fresh();belongs=true;adds();tell("");picked="";rows()};
function adds(){for(const b of $("oadds").children)b.className=!!b.dataset.on===belongs?"on":""}
for(const b of $("oadds").children)b.onclick=()=>{belongs=!!b.dataset.on;adds()};
const placeOf=e=>{const r=cv.getBoundingClientRect();return[clamp((e.clientX-r.left)/r.width,0,1),clamp((e.clientY-r.top)/r.height,0,1)]};
function down(e){if(!marking)return false;if(playing())video.pause();if(!busy){marking.drag=[placeOf(e),placeOf(e)];cv.setPointerCapture(e.pointerId)}return true}
function move(e){if(!marking)return false;if(marking.drag){marking.drag[1]=placeOf(e);drawn=""}return true}
async function up(e){
 const m=marking;if(!m||!m.drag)return;const[[x0,y0],[x1,y1]]=m.drag;m.drag=null;drawn="";if(e.type==="pointercancel")return;
 const f=frameOf(T),v=viewAt(T),at=(x,y)=>pointAt(v,ratio(),x,y),big=Math.hypot((x1-x0)*cv.clientWidth,(y1-y0)*cv.clientHeight)>8;
 if(m.frame!==f&&m.frame>=0)Object.assign(m,fresh());m.frame=f;                          // another picture, another thing
 const before={clicks:m.clicks,box:m.box};
 if(big){m.box=[at(x0,y0),at(x1,y0),at(x1,y1),at(x0,y1)];m.clicks=[]}
 else{const on=belongs&&!e.altKey;if(!on&&!m.id){tell("First click the thing itself, then what does not belong to it.");return}m.clicks=[...m.clicks,[...at(x1,y1),on]]}
 const j=await find({do:"mark",clicks:m.clicks,box:m.box,id:m.id});
 if(!j){Object.assign(m,before);if(m.frame===f&&!m.id)m.frame=-1;return}
 m.id=j.objects[0];if(marking===m){picked=m.id;drawn="";rows();const o=byId(m.id);if(o)tell(`${o.name} is marked. Click more of it, or what does not belong to it; Done keeps it.`)}}

// ---- the camera
function spot(o){                          // [yaw, pitch] to aim at, as this shot is stabilised: the middle, or the head of whoever holds the camera
 const b=boundary(o,T),turn=turner(frameOf(T));if(!b||!turn)return null;
 let c=b.middle;if(o.holder){const p=o.sights.reduce((a,x)=>Math.abs(x.time-T)<Math.abs(a.time-T)?x:a),h=Math.asin(clamp(c[1],-1,1))+.36*p.height*RAD,a=Math.atan2(c[0],-c[2]);c=[Math.sin(a)*Math.cos(h),Math.sin(h),-Math.cos(a)*Math.cos(h)]}
 c=turn(c);return[Math.atan2(c[0],-c[2])/RAD,Math.asin(clamp(c[1],-1,1))/RAD]}
const about=(yaw,by)=>yaw+360*Math.round((by-yaw)/360);
function flat(){if(shot().sphere){tell("A whole sphere has no camera to aim. Choose a flat view under View first.");return false}setFree(false);return true}
function aim(o){
 if(!flat())return;video.pause();const a=spot(o);if(!a){tell(`${o.name} is out of sight here: choose Go to it under the dots first.`);return}
 change(()=>{const k=keyAt(T,true);if(k<0)return;selK=k;const q=shot().keys[k];q.yaw=about(a[0],q.yaw);q.pitch=a[1]});picked=o.id;refreshKeys();rows()}
async function steer(o,how){
 if(!flat())return;video.pause();const s=shot(),v=viewAt(T),keep=$("ocentre").checked?null:{...Object.fromEntries(TURNS.map(n=>[n,v[n]])),panini:v.panini};
 if(how==="follow"&&(T<s.start-1e-6||T>s.end+1e-6)){tell("The playhead is outside this shot.");return}
 picked=o.id;endMarking();const j=await find({do:how,id:o.id,keep});if(!j)return;picked=j.objects[0];rows();
 if(!shots.includes(s)){tell("The shot was changed meanwhile: its keyframes are as they were.");return}
 change(()=>{
  const old=s.keys.map(k=>({...k})),e=.5/C.fps,whole=how==="track",speed=t=>{let v=1;for(const k of old)if(k.time<=t+1e-6)v=k.speed;return v};
  const first=pathAt(old,j.start),by=360*Math.round((first.yaw-j.keys[0].yaw)/360),made=j.keys.map(k=>({...pathAt(old,k.time),yaw:k.yaw+by,pitch:k.pitch,time:round3(clamp(k.time,s.start,s.end)),move:"smooth",speed:speed(k.time)}));
  const kept=whole?[]:old.filter(k=>k.time<j.start-e||k.time>j.end+e);
  // where the clip runs at another speed from there on stays where it is
  const way=[...made];for(const k of old)if(!kept.includes(k)&&speed(k.time-e)!==k.speed&&!made.some(m=>Math.abs(m.time-k.time)<e))made.push({...k,...Object.fromEntries(TURNS.map(n=>[n,pathAt(way,k.time)[n]])),move:"smooth"});
  s.keys=[...kept,...made].sort((a,b)=>a.time-b.time);selK=-1});
 refresh();const n=byId(j.objects[0])||o;tell(`The camera keeps ${n.name} in view from ${j.start.toFixed(1)} to ${j.end.toFixed(1)} s, with ${j.keys.length} keyframes.${how==="follow"&&j.end<s.end-.1?" There it goes out of sight.":""}`)}
// ---- the outlines between the looks: asked for while the page has nothing else to do, the ones near the playhead first
let made=0,filling=0,looksOf="",fillNote="";
const looks=()=>JSON.stringify([C.id,file.looked,file.objects.map(o=>[o.id,o.sights])]);
function refill(){                        // the objects changed: those with other looks lose theirs
 if(!C||C.photo)return;const now=looks();if(now===looksOf)return;looksOf=now;fine.clear();made++;tellFill("");
 if(file.objects.some(o=>o.sights.length>1))fill(++filling);else filling++}
function tellFill(t){if(t!==fillNote){fillNote=t;$("fillnote").textContent=t}}
async function fill(me){
 const c=C;let run="",since=0,range="",all=false;
 while(me===filling&&C===c){
  const s=shot();let wait=1000;
  if(s&&haveSmall&&style!=="off"&&!busy&&!document.hidden){
   const now=[s.start,s.end].join();if(now!==range){range=now;all=false}
   if(!all)try{
    const j=await api(`/api/between/${c.id}/${name()}`,{at:T,start:s.start,end:s.end,run,since});if(me!==filling||C!==c)return;
    if(j.gaps)for(const g of j.gaps){
     let own=fine.get(g.id);if(!own)fine.set(g.id,own=new Map());
     own.set(g.from,null);own.set(g.to,null);g.frames.forEach((x,i)=>{if(x)own.set(g.from+1+i,x)});made++}
    if(j.run){run=j.run;since=j.next}
    tellFill(j.state==="running"&&j.of?`Outlines for playing … ${Math.round(100*j.done/j.of)} %`:j.state==="waiting"?"Outlines for playing wait until the render is done.":j.state==="failed"?"Outlines for playing could not be made: "+j.error:"");
    if(j.state==="failed")return;all=j.state==="done";wait=j.state==="running"?j.gaps.length>=60?50:700:3000
   }catch{wait=5000}}
  await new Promise(r=>setTimeout(r,wait))}}
function clear(){if(looksOf)api("/api/between/0/x",{stop:true}).catch(()=>{});filling++;fine.clear();parts.clear();looksOf="";tellFill("");file={objects:[]};from=picked=drawn="";marks=[];removed=[];busy=null;marking=null;cv.classList.remove("pick");page.hidden=true;tell("")}
for(const[k,t,title]of[["outline","Outline","The outline. While the picture moves, a box where the outlines between two looks are not made yet"],["box","Box","Always a box"],["off","Off","No lines"]]){const b=el("button",{textContent:t,title,onclick:()=>{style=k;store.set("marks",k);rows()}});b.dataset.style=k;$("markstyle").append(b)}
return{place:(v,r,yaw,pitch)=>placer(v,r)(dir(yaw,pitch)),down,move,up,endMarking,get marking(){return!!marking},aim,draw,hit,pick,load,clear,boundary,marked,get marks(){return marks},get picked(){return picked},get outlined(){return Math.max(0,...file.objects.map(o=>parts.get(o.id)||0))},fine}})();
