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
function boundary(o,t){                  // {middle, pieces: [[direction, ...], ...]}, or null while it is out of sight
 const s=o.seen.find(s=>s[0]<=t&&t<=s[1]);if(!s)return null;
 const there=o.sights.filter(x=>s[0]<=x.time&&x.time<=s[1]);if(!there.length)return null;
 let p=there.filter(x=>x.time<=t).pop(),q=there.find(x=>x.time>t);p=p||q;q=q||p;
 const k=p===q?0:(t-p.time)/(q.time-p.time),n=k<.5?p:q,size=x=>Math.max(x.width,x.height);
 const at=dir(n.yaw,n.pitch),middle=way(dir(p.yaw,p.pitch),dir(q.yaw,q.pitch),k),grow=size(p)**(1-k)*size(q)**k/size(n);
 return{middle,pieces:[n.outline,...(n.more||[])].map(l=>l.map(c=>way(middle,carry(dir(...c),at,middle),grow)))}}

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
  const lines=b.pieces.flatMap(l=>runs(l.map(turn),place,v.whole)).map(l=>l.map(([x,y])=>[x*W,y*H]));
  for(const by of v.whole?[-W,0,W]:[0]){
   const l=lines.map(l=>l.map(([x,y])=>[x+by,y])),p=l.flat(),xs=p.map(p=>p[0]),ys=p.map(p=>p[1]);if(p.length<2)continue;
   const x0=clamp(Math.min(...xs),0,W),x1=clamp(Math.max(...xs),0,W),y0=clamp(Math.min(...ys),0,H),y1=clamp(Math.max(...ys),0,H);
   if(x1-x0>.5&&y1-y0>.5)out.push({o,lines:l,box:[x0,y0,x1,y1]})}}
 return out}
let drawn="";
function draw(t,v,r,f){
 const W=cv.clientWidth,H=cv.clientHeight,dpr=devicePixelRatio||1,on=style!=="off"&&file.objects.length>0;page.hidden=!on;if(!on){marks=[];return}
 const sig=[t,W,H,cv.offsetLeft,cv.offsetTop,style,picked,from,r,v.whole,v.panini,!!other,turns?turns[9*f]:0,steadyOf(shot()),...TURNS.map(n=>v[n])].join();if(sig===drawn)return;drawn=sig;
 if(page.width!==Math.round(W*dpr)||page.height!==Math.round(H*dpr)){page.width=Math.round(W*dpr);page.height=Math.round(H*dpr)}
 Object.assign(page.style,{left:cv.offsetLeft+"px",top:cv.offsetTop+"px",width:W+"px",height:H+"px"});
 pen.setTransform(dpr,0,0,dpr,0,0);pen.clearRect(0,0,W,H);pen.lineJoin=pen.lineCap="round";pen.font="600 12px system-ui,sans-serif";
 marks=marked(t,v,r,f,W,H).sort((a,b)=>(a.o.id===picked)-(b.o.id===picked));const taken=[];
 for(const m of marks){
  const mine=m.o.id===picked,p=m.path=new Path2D(),[x0,y0,x1,y1]=m.box;
  if(style==="box")p.rect(x0,y0,x1-x0,y1-y0);else for(const l of m.lines)l.forEach(([x,y],i)=>i?p.lineTo(x,y):p.moveTo(x,y));
  pen.strokeStyle="rgba(0,0,0,.55)";pen.lineWidth=mine?5.5:4;pen.stroke(p);pen.strokeStyle=mine?"#fff3b0":"#e0a83a";pen.lineWidth=mine?3:1.8;pen.stroke(p)}
 for(const m of[...marks].reverse()){     // names last, the selected one first; each moves up until it covers none before it
  const mine=m.o.id===picked,w=pen.measureText(m.o.name).width+12,x=clamp((m.box[0]+m.box[2]-w)/2,0,Math.max(0,W-w));let y=Math.max(0,m.box[1]-25);
  for(let i=0;i<8;i++){const o=taken.find(o=>x<o[0]+o[2]&&o[0]<x+w&&y<o[1]+22&&o[1]<y+22);if(!o)break;y=o[1]>=24?o[1]-23:o[1]+23}
  taken.push(m.tag=[x,y,w]);pen.fillStyle=mine?"#ffe08a":"rgba(0,0,0,.65)";pen.beginPath();pen.roundRect(x,y,w,20,4);pen.fill();pen.fillStyle=mine?"#14161a":"#ffe7b0";pen.fillText(m.o.name,x+6,y+14.5)}}
function hit(e){                          // the object at the mouse: its name, its line or inside it, the smallest first
 const r=cv.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,area=m=>(m.box[2]-m.box[0])*(m.box[3]-m.box[1]),dpr=devicePixelRatio||1;pen.lineWidth=14;
 const tag=marks.find(m=>m.tag&&x>=m.tag[0]&&x<=m.tag[0]+m.tag[2]&&y>=m.tag[1]&&y<=m.tag[1]+20);if(tag)return tag.o.id;
 const m=marks.filter(m=>m.path&&(pen.isPointInPath(m.path,x*dpr,y*dpr)||pen.isPointInStroke(m.path,x*dpr,y*dpr))).sort((a,b)=>area(a)-area(b))[0];return m?m.o.id:null}
function pick(id,show){picked=id===picked&&!show?"":id;rows();const r=$("things").querySelector(".thing.sel");if(r)r.scrollIntoView({block:"nearest"})}

// ---- the list in the tab
const span=([a,b])=>`${a.toFixed(1)} to ${b.toFixed(1)} s`;
function rows(){
 for(const b of $("markstyle").children)b.className=b.dataset.style===style?"on":"";
 $("things").replaceChildren(...file.objects.map(o=>el("div",{className:"thing"+(o.id===picked?" sel":"")},
  el("button",{className:"fill",onclick:()=>pick(o.id),title:"Show it brighter in the picture"},el("b",{textContent:o.name}),el("small",{textContent:C.photo?o.kind:`${o.kind}, in sight ${o.seen.slice(0,3).map(span).join(", ")}${o.seen.length>3?" …":""}`})),
  ...(C.photo?[]:[el("button",{textContent:"go",title:"To where it is seen first",onclick:()=>{video.pause();seek(o.sights[0].time);pick(o.id,true)}})]))));
 $("nothings").hidden=file.objects.length>0}
async function load(){
 const c=C,name=projectName||C.name.replace(/\.\w+$/,"");let j;
 try{j=await api(`/api/objects/${c.id}/${encodeURIComponent(name)}`);j.objects.forEach(o=>o.seen.length&&boundary(o,o.seen[0][0]))}catch(e){j={objects:[],error:"The file of objects cannot be used: "+e.message}}
 if(C!==c)return;const now=JSON.stringify(j);if(now===from)return;from=now;file=j;if(!file.objects.some(o=>o.id===picked))picked="";$("thingnote").textContent=j.error||"";rows()}
function clear(){file={objects:[]};from=picked=drawn="";marks=[];page.hidden=true;$("thingnote").textContent=""}
for(const[k,t]of[["outline","Outline"],["box","Box"],["off","Off"]]){const b=el("button",{textContent:t,onclick:()=>{style=k;store.set("marks",k);rows()}});b.dataset.style=k;$("markstyle").append(b)}
return{draw,hit,pick,load,clear,boundary,marked,get marks(){return marks},get picked(){return picked}}})();
