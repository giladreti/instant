"use strict";
// The editor of one clip or photo. A shot here: {name, start, end, cuts, keys, fade, options, sphere, panini}; its keys always have all five angles, move
// and speed. toProject and fromProject turn that into the project file of docs/projects.md and back; project.py checks and renders it.
let C=null,shots=[],P=null,sel=0,selK=-1,T=0;
let undoStack=[],redoStack=[],dirty=false,projectName="",free=false,looking={},zoomShot=true,mark=[null,null],rec=null;
const sessions=new Map();                                // clips that were opened: how they were left
const MOVES={ease:"ease out and in",linear:"linear, constant speed",smooth:"smooth through the keyframes",hold:"hold, then jump"};
const DEFAULTS={stitch:"optflow",accessory:"auto",fusion:true,denoise:true,defringe:50,deflicker:"","sdk-deflicker":false,enhance:"","enhance-strength":100,look:"","look-strength":100,"cooling-shell":false,flowstate:true,"direction-lock":false,"sdk-colorplus":false,"sdk-defringe":false,sound:"sdk","sound-level":100,"sound-voices":100,"sound-wind":100,"sound-rest":100};
const FILM=["codec","bitrate","10bit","crf","preset"],UNSEEN=[...FILM,"sound","sound-level","sound-voices","sound-wind","sound-rest","deflicker"];           // UNSEEN: without effect on a paused picture
const shot=()=>shots[sel],opt=(sh,k)=>sh.options[k]??DEFAULTS[k]??0;
function setOpt(sh,k,v){if(v===(DEFAULTS[k]??0))delete sh.options[k];else sh.options[k]=v}
const frameOf=t=>clamp(Math.round(t*C.fps),0,C.frames-1),timeOf=f=>f/C.fps,round3=x=>+x.toFixed(3);

// ---- the project file
function fullKeys(sh,given,start){
 let v={...start};
 return given.map(k=>{for(const n of TURNS)if(n in k)v[n]=k[n];return{time:C.photo?0:k.time,...Object.fromEntries(TURNS.map(n=>[n,v[n]])),move:k.move||"ease",speed:k.speed||1}})}
function fromProject(d){
 const all={...d.options},film={};for(const k of FILM)if(k in all){film[k]=all[k];delete all[k]}
 const list=(d.shots||[]).map((s,i)=>{
  const given=s.keys||[],view=s.view!==undefined?s.view:given.some(k=>TURNS.some(n=>n in k))?"perspective":null,start=mode(view||"perspective");
  const sh={name:s.name||`shot${i+1}`,start:s.start||0,end:Math.min(s.end??C.length,C.length),cuts:(s.cuts||[]).map(c=>[...c]),fade:s.fade?[...s.fade]:[0,0],options:{...all,...s.options},sphere:view===null,panini:view==="panini"};
  sh.keys=fullKeys(sh,given.length?given:[{time:sh.start}],start);return sh});
 const flat=list.some(s=>!s.sphere);
 return{shots:list,P:{size:d.size&&flat?d.size:"1920x1080",sphereSize:d.size&&!flat?d.size:"5760x2880",film,music:Sound.read(d.music)}}}
function toProject(list=shots){
 const kinds=new Set(list.map(s=>s.sphere)),out={instant:1,clip:C.path},common={};
 if(kinds.size===1)out.size=list[0].sphere?P.sphereSize:P.size;
 for(const k of Object.keys(list[0].options))if(list.every(s=>s.options[k]===list[0].options[k]))common[k]=list[0].options[k];
 out.options={...common,...P.film};if(list===shots&&P.music.length)out.music=Sound.written();
 out.shots=list.map(s=>{
  const view=s.sphere?null:s.panini?"panini":"perspective",own=Object.fromEntries(Object.entries(s.options).filter(([k])=>!(k in common)));
  let keys=s.keys.map(k=>({...(C.photo?{}:{time:round3(k.time)}),...(s.sphere?{}:Object.fromEntries(TURNS.map(n=>[n,round3(k[n])]))),...(!C.photo&&!s.sphere&&k.move!=="ease"?{move:k.move}:{}),...(!C.photo&&k.speed!==1?{speed:k.speed}:{})}));
  if(s.sphere)keys=C.photo?[]:keys.filter(k=>"speed"in k||s.keys.some(q=>q.speed!==1));
  return{name:s.name,...(C.photo?{}:{start:round3(s.start),end:round3(s.end)}),...(s.cuts.length?{cuts:s.cuts}:{}),view,...(keys.length?{keys}:{}),...(s.fade[0]||s.fade[1]?{fade:s.fade}:{}),...(Object.keys(own).length?{options:own}:{})}});
 return out}
function fresh(){
 const f=frontAt(0),k={...mode("perspective"),yaw:round3(f.yaw),pitch:Math.abs(f.pitch)>60?0:round3(f.pitch)};
 return fromProject({size:"1920x1080",shots:[{name:C.photo?"picture1":"shot1",start:0,end:C.length,view:"perspective",keys:[{time:0,yaw:k.yaw,pitch:k.pitch}]}]})}

// what project.py finds wrong has its place in front, "shots[0].keys[1].time: ...": go there and mark the control
const CONTROLS={name:"sname",start:"sstart",end:"send",cuts:"cuts",fade:"fin",view:"flatbtns",size:"size",codec:"codec",bitrate:"bitrate",crf:"crf",preset:"preset","10bit":"ten",stitch:"stitch",accessory:"accessory",flowstate:"steady","direction-lock":"steady",deflicker:"deflicker",defringe:"defringe",defog:"defogs",enhance:"autobtns",look:"lookbtns",sound:"sound"};
function showFaults(error,list,before){
 const lines=error.split("\n").map(l=>{const m=/^(?:shots\[(\d+)\])?\.?([^:]*): (.*)$/s.exec(l);return m?{shot:m[1]===undefined?null:list[+m[1]],place:m[2],text:m[3]}:{text:l}}),f=lines[0];
 if(f.shot){sel=shots.indexOf(f.shot);selK=-1;refresh();fitCanvas()}
 const song=/^music\[(\d+)\](?:\.(\w+))?/.exec(f.place||"");
 const key=/^keys\[(\d+)\](?:\.(\w+))?/.exec(f.place||""),word=(f.place||"").replace(/^options\./,"").replace(/\[.*/,"");
 let e=key?null:song?Sound.control(+song[1],song[2]):document.querySelector(`[data-opt="${CSS.escape(word)}"]`)||$(CONTROLS[word])||colourRow[word]||null;
 if(key){showTab("timeline");selK=+key[1];refreshKeys();e=key[2]in angleKey?angleKey[key[2]].row:$({time:"onetime",move:"oneway",speed:"onespeed"}[key[2]]||"onename")}
 if(e){const tab=e.closest(".tab"),fold=e.closest("details");if(tab)showTab(tab.id.slice(4));if(fold)fold.open=true;e.classList.add("wrong");e.scrollIntoView({block:"nearest"});setTimeout(()=>e.classList.remove("wrong"),8000)}
 say(before+lines.map(l=>(l.shot?l.shot.name+", ":"")+(l.place&&!l.text.startsWith(l.place.split(".").pop()+" ")?l.place.replace(/keys\[(\d+)\]/,(_,n)=>"keyframe "+(+n+1)).replace(/music\[(\d+)\]/,(_,n)=>"music "+(+n+1)).replace(/^options\./,"").replace("."," ")+": ":"")+l.text).join("\n"),12000)}

// ---- undo, saving, going to another clip
const snapshot=()=>JSON.stringify({shots,P});
function undoTo(before){if(before===snapshot())return;undoStack.push(before);if(undoStack.length>200)undoStack.shift();redoStack=[];setDirty(true)}
function change(fn){const before=snapshot();fn();undoTo(before);refresh()}
function restore(s){({shots,P}=JSON.parse(s));P.music??=[];sel=clamp(sel,0,shots.length-1);selK=-1;setDirty(true);refresh();fitCanvas()}
function doUndo(){if(undoStack.length){redoStack.push(snapshot());restore(undoStack.pop())}}
function doRedo(){if(redoStack.length){undoStack.push(snapshot());restore(redoStack.pop())}}
const draftKey=path=>"draft."+path;
let keeping;
function setDirty(d){
 dirty=d;$("dirty").textContent=d?"unsaved":"";document.title=(d?"* ":"")+C.name+" - instant";$("undo").disabled=!undoStack.length;$("redo").disabled=!redoStack.length;
 clearTimeout(keeping);if(d)keeping=setTimeout(keep,400);else store.set(draftKey(C.path),null)}
function keep(){clearTimeout(keeping);if(C&&dirty)store.set(draftKey(C.path),JSON.stringify({project:{shots,P},name:projectName,T,sel}))}
addEventListener("pagehide",keep);
const unsaved=c=>store.get(draftKey(c.path))!==null;
function leave(){
 if(!C)return;stopAll();Sound.leave();keep();sessions.set(C.id,{doc:snapshot(),undoStack,redoStack,dirty,name:projectName,T,sel});
 C=null;clearTimeout(stillTimer);if(wanted)wanted.stop.abort();wanted=null;queue=[];tileQueue=[];busy=null;for(const v of[video,v3]){v.removeAttribute("src");v.load()}}
function named(){$("title").textContent=(dirty&&!projectName?"New project: ":"Project: ")+(projectName||C.name.replace(/\.\w+$/,""))}
async function save(name){
 try{
  const j=await api("/api/project/"+C.id,{name,project:toProject()});projectName=j.name;setDirty(false);named();if(!C.projects.some(p=>p.name===j.name))C.projects.unshift({name:j.name});
  say("Saved "+j.file+(new Set(shots.map(s=>s.sphere)).size>1?"\nFlat shots and whole spheres together have no common size, so the file has none: 1920x1080 and 5760x2880.":""));info()
 }catch(e){showFaults(e.message,shots,"Not saved. ")}}
$("save").onclick=()=>save(projectName||C.name.replace(/\.\w+$/,""));
$("saveas").onclick=()=>{const n=prompt("Save the project under which name?",(projectName||C.name.replace(/\.\w+$/,""))+" 2");if(n)save(n.replace(/\.json$/,""))};
$("undo").onclick=doUndo;$("redo").onclick=doRedo;

// ---- opening
let geometry="",haveSmall=false,seen=-1,opening=0;
async function openClip(id){
 const me=++opening,mine=()=>me===opening&&location.hash==="#"+id;
 shots=[];haveSmall=tableReady=false;turns=null;seen=-1;clean=more=exact=original=NONE;geometry="";selK=-1;mark=[null,null];rec=null;undoStack=[];redoStack=[];setFree(false);Objects.clear();
 if(gl)blank();$("hud").textContent="";note("Reading the clip …");say("");document.body.classList.toggle("is-photo",!!(L.clips[id]||{}).photo);$("right").style.visibility=$("bar").style.visibility="hidden";
 let i;try{i=await api("/api/clip/"+id)}catch(e){if(mine()){note("");say(e.message,1e8)}return}
 if(!mine())return;
 const[a,b]=i.rate.split("/").map(Number);C={...i,id,fps:i.photo?1:a/(b||1)};C.length=i.photo?0:round3(C.frames/C.fps);
 const left=sessions.get(id);let kept=null;try{kept=JSON.parse(store.get(draftKey(C.path)))}catch{}
 try{
  const steady=C.steady="flowstate";await loadTurns(id,steady);if(!mine())return;
  geometry=steady+",";
 }catch(e){say("Without gyro data: "+e.message,8000)}
 let data=null;
 if(!left&&!kept&&C.projects.length)try{data=await api(`/api/project/${id}/${encodeURIComponent(C.projects[0].name)}`)}catch(e){say(e.message,8000)}
 if(!mine())return;
 if(left){({shots,P}=JSON.parse(left.doc));({undoStack,redoStack,sel,T}=left);projectName=left.name}
 else if(kept){({shots,P}=kept.project);({sel,T}=kept);projectName=kept.name}
 else{const d=data&&(data.shots||[]).length?fromProject(data):fresh();({shots,P}=d);projectName=data?C.projects[0].name:"";sel=0;T=shots[0].start}
 P.music??=[];setDirty(left?left.dirty:!!kept);named();
 $("right").style.visibility=$("bar").style.visibility="";
 cardStrip=null;tiles.clear();tileQueue=[];if(!C.photo){const i=new Image();i.onload=()=>{if(mine())cardStrip=i};i.src="/api/strip/"+id}
 buildAccessories();info();fitCanvas();refresh();loadSmall(id,mine);pollJobs();Objects.load();Sound.load()}
async function loadSmall(id,mine){
 if(C.photo){
  try{const b=await createImageBitmap(await(await ok(fetch("/api/small/"+id))).blob());if(mine()&&gl){put(texSmall,b);haveSmall=true;seen=0;nextThumb()}}catch(e){if(mine())say(e.message)}return}
 try{
  let s=C.small?{state:"ready"}:await api("/api/copy/"+id,{});
  while(mine()&&s.state==="running"){$("play").disabled=true;$("play").title=`The camera left no small copy (.lrv) of this clip. One is being made: ${s.done} of ${s.count} frames`;copying=Math.round(100*s.done/s.count);await new Promise(r=>setTimeout(r,1000));s=await api("/api/copy/"+id)}
  copying=null;if(!mine())return;if(s.state!=="ready")throw new Error("This clip cannot be played: "+s.error);
  $("play").disabled=false;$("play").title="Space";video.src=v3.src="/api/small/"+id
 }catch(e){copying=null;if(mine())say(e.message,8000)}}
let copying=null;
video.addEventListener("loadedmetadata",()=>{if(C)seek(T)});
video.addEventListener("error",()=>{if(C&&video.getAttribute("src"))say("The browser cannot play the small copy of this clip. Paused pictures still work.",8000)});
async function geometryFor(sh){          // the draft follows what was on the lenses and the stabilisation
 const steady=steadyOf(sh),front=opt(sh,"accessory"),want=steady+","+front;if(want===geometry)return;
 const had=geometry.split(","),id=C.id;geometry=want;
 try{await Promise.all([had[0]!==steady&&loadTurns(id,steady),had[1]!==front&&loadTable(id,front)])}catch(e){say(e.message)}
 if(C&&C.id===id)thumbList()}

// ---- the playhead: T while the picture stands still, the frame on the screen while it plays
let nextPlace=null,hop;
const playing=()=>!video.paused&&!!video.getAttribute("src");
const goal=()=>T;
function seek(t){
 T=timeOf(frameOf(clamp(t,0,C.length)));if(!video.getAttribute("src")||video.readyState<1)return;
 if(video.seeking||hop){nextPlace=T;return}
 nextPlace=null;const to=T+.3/C.fps;if(Math.abs(video.currentTime-to)>1e-4)video.currentTime=to}
function hopOn(){clearTimeout(hop);hop=null;if(nextPlace===null||video.seeking||!C)return;const t=nextPlace;nextPlace=null;seek(t)}
video.addEventListener("seeked",()=>{if(nextPlace!==null){clearTimeout(hop);hop=setTimeout(hopOn,90)}});      // unless its picture comes first
function newFrame(_,m){
 video.requestVideoFrameCallback(newFrame);if(!C||C.photo||!gl)return;
 const f=frameOf(m.mediaTime);if(playing()&&skipped(shot(),f))return;
 try{put(texSmall,video);seen=f;haveSmall=true}catch{return}
 if(playing()&&!video.seeking)T=timeOf(f);
 if(hop&&!video.seeking)hopOn()}
if(video.requestVideoFrameCallback)video.requestVideoFrameCallback(newFrame);else say("This browser is too old for the playing preview.",1e8);
const stopAll=()=>{video.pause()};
let cutSeen=null;                                        // a cut that playing began in is played, to look at it
const cutAt=(sh,f)=>sh.cuts.find(c=>f>=frameOf(c[0])&&f<frameOf(c[1]))||null;
function skipped(sh,f){const c=sh&&cutAt(sh,f);return c&&!(cutSeen&&cutSeen[0]===c[0]&&cutSeen[1]===c[1])?c:null}
function speedAt(sh,t){let v=1;for(const k of sh.keys)if(k.time<=t+1e-6)v=k.speed;return v}
function runOn(){                                        // while it plays: speeds, cuts, the end of the shot
 const sh=shot();if(!playing()||!sh)return;
 const rate=clamp(+$("rate").value*(T>=sh.start&&T<sh.end?speedAt(sh,T):1),.0625,16);if(Math.abs(video.playbackRate-rate)>1e-3)video.playbackRate=rate;
 if(video.seeking)return;
 if(cutSeen&&!cutAt(sh,frameOf(T)))cutSeen=null;
 const c=skipped(sh,frameOf(video.currentTime));
 if(c){cutSeen=null;video.currentTime=(frameOf(c[1])+.3)/C.fps;return}
 if($("loop").checked&&frameOf(video.currentTime)>=Math.round(sh.end*C.fps)){video.pause();seek(sh.end-1/C.fps)}}
function play(){
 if(C.photo||video.readyState<1)return;if(playing()){video.pause();return}
 const sh=shot(),last=timeOf(Math.round(sh.end*C.fps)-1);if($("loop").checked&&(T>=last-1e-6||T<sh.start-1e-6))seek(sh.start);
 cutSeen=cutAt(sh,frameOf(T));video.play().catch(e=>say(e.message))}
video.addEventListener("pause",()=>{if(!C)return;if(seen>=0&&nextPlace===null&&!video.seeking)T=timeOf(seen);refreshKeys()});

// ---- what the camera sees
function viewAt(t){
 const sh=shot();let v=rec&&rec.sel===sel&&!free?{...rec.v}:pathAt(sh.keys,t);
 if(free)v={...v,yaw:v.yaw+(looking.yaw||0),pitch:clamp(v.pitch+(looking.pitch||0),-90,90),fov:clamp(v.fov+(looking.fov||0),10,170)};
 return{...v,panini:sh.panini,whole:sh.sphere}}
const ratio=()=>{if(!P||!shot())return 16/9;if(shot().sphere)return 2;const[a,b]=P.size.split("x");return a/b};
function fitCanvas(){
 const s=$("stage"),r=ratio(),d=Math.min(2,devicePixelRatio||1),w=Math.min(s.clientWidth,s.clientHeight*r),h=w/r;
 cv.style.width=w+"px";cv.style.height=h+"px";cv.width=Math.max(2,Math.round(w*d));cv.height=Math.max(2,Math.round(h*d));
 const t=$("tl");t.width=Math.max(2,Math.round(t.clientWidth*d));t.height=Math.round(112*d)}
new ResizeObserver(()=>{if(C)fitCanvas()}).observe($("stage"));
function note(text,kind=""){const w=$("which");if(w.textContent!==text)w.textContent=text;w.className=kind}

// ---- the real stitch of the paused frame, asked for once the picture has stood still a moment. Up to three pictures of it: clean, without look and
// colour sliders; more, with natural or vivid at full strength; exact, with everything. Until the exact one is there the shader mixes and colours the others
const NONE={sig:""},COLOURS=()=>[...L.sliders,"enhance","enhance-strength","look","look-strength"],STYLED={natural:"natural",vivid:"vivid",hdr:"HDR",bw:"black and white"};
let clean=NONE,more=NONE,exact=NONE,original=NONE,split=null,wanted=null,stillTimer=null,failed={sig:"",text:""},stoodAt=0,lastSig="",sliding=false;
function wants(){                                        // which pictures these settings need
 const o=Object.fromEntries(Object.entries(shot().options).filter(([k])=>!UNSEEN.includes(k)&&!(k==="defog"&&(C.photo||C.fog||fog.sig===fogAt()&&fog.clear))).sort()),out=(o,flat=null)=>({options:o,flat,sig:JSON.stringify([C.id,frameOf(T),+$("pq").value,o,flat])});
 const base=Object.fromEntries(Object.entries(o).filter(([k])=>!COLOURS().includes(k))),part={enhance:o["enhance-strength"]??100,look:o["look-strength"]??100},on=["enhance","look"].filter(k=>o[k]&&part[k]);
 // one of the two at full strength is mixed here with what was before it; both together are made with their strengths
 const strength=on.length===1?part[on[0]]:100,style=on.map(k=>STYLED[o[k]]).join(" and "),named=full=>Object.assign({},...on.map(k=>({[k]:o[k],...(part[k]<100&&!full?{[k+"-strength"]:part[k]}:{})})));
 const all={...base,...Object.fromEntries(Object.entries(o).filter(([k,v])=>L.sliders.includes(k)&&v)),...named(false)};
 // these and definition go by what is in the picture that is rendered: a flat shot needs them made for its own view
 const v=viewAt(T),flat=!v.whole&&(style||o.definition)?{size:P.size,view:v.panini?"panini":"perspective",key:Object.fromEntries(TURNS.map(n=>[n,round3(v[n])]))}:null;
 const geometry=Object.fromEntries(Object.entries(base).filter(([k])=>["stitch","accessory","flowstate","direction-lock","cooling-shell"].includes(k)));
 return{before:split===null?null:out({...geometry,denoise:false,defringe:false,fusion:false}),clean:out(base),more:style?out({...base,...named(on.length===1)},flat):null,exact:out(all,flat),flat,style,strength}}
function loaded(k,sig){return k==="before"?original.sig===sig:k==="clean"?clean.sig===sig:k==="more"?more.sig===sig||clean.sig===sig:[exact,more,clean].some(p=>p.sig===sig)}
function wantStill(){
 const width=+$("pq").value,w=wants();
 if(!width||playing()||video.seeking||tlDrag){if(wanted){wanted.stop.abort();wanted=null}return}
 if(w.exact.sig!==lastSig){lastSig=w.exact.sig;stoodAt=performance.now()}
 const kind=["clean","more","exact","before"].find(k=>w[k]&&!loaded(k,w[k].sig));
 if(wanted&&(!kind||wanted.sig!==w[wanted.kind]?.sig)){wanted.stop.abort();wanted=null}
 if(!kind||wanted||failed.sig===w[kind].sig||kind==="exact"&&sliding||performance.now()-stoodAt<350)return;
 if(kind!=="before"&&!fogReady())return;
 const{sig,options,flat}=w[kind],me=wanted={kind,sig,stop:new AbortController(),since:performance.now()},id=C.id,frame=frameOf(T);
 (async()=>{
  try{
   const r=await fetch(`/api/frame/${id}?${new URLSearchParams({n:frame,width,options:JSON.stringify(options),flat:JSON.stringify(flat)})}`,{signal:me.stop.signal});
   if(!r.ok){const j=await r.json();if(r.status===409){await new Promise(q=>setTimeout(q,3000));return}throw new Error(j.error)}
   const b=await createImageBitmap(await r.blob());if(wanted!==me||!C)return;
   put({clean:texClean,more:texMore,exact:texExact,before:texBefore}[kind],b);b.close();const p={sig,flat,id,frame,width,seconds:(performance.now()-me.since)/1000};if(kind==="clean")clean=p;else if(kind==="more")more=p;else if(kind==="before")original=p;else exact=p
  }catch(e){if(e.name!=="AbortError"&&wanted===me)failed={sig,text:e.message}}
  finally{if(wanted===me)wanted=null}})()}
// the lenses are measured for fog once for every ten seconds of a clip, before the picture that shows it is asked for
let fog={sig:"",state:""};
const fogAt=()=>C.id+":"+Math.floor(frameOf(T)/C.fps/10),fogOn=()=>!C.photo&&!C.fog&&opt(shot(),"defog")>0,fogBusy=()=>fogOn()&&fog.sig===fogAt()&&fog.state==="running",fogPart=()=>fog.count?` ${Math.round(100*fog.done/fog.count)} %`:"";
function fogReady(){
 if(!fogOn())return true;const sig=fogAt();if(fog.sig===sig)return fog.state!=="running";
 fog={sig,state:"running"};const id=C.id,n=frameOf(T);
 (async()=>{while(fog.sig===sig){
  let j;try{j=await api(`/api/fog/${id}?n=${n}`)}catch(e){j={state:"failed",error:e.message}}
  if(fog.sig!==sig)return;fog={sig,...j};fogNote();if(j.state!=="running")return;await new Promise(r=>setTimeout(r,500))}})();
 return false}
function fogNote(){
 const here=C&&fog.sig===fogAt(),t=C.fog?`Not for this clip: ${C.fog}.`:!fogOn()||!here?"":fog.state==="running"?`Measuring where fog sits on the lenses …${fogPart()}`:fog.state==="failed"?"Measuring failed: "+fog.error:fog.clear?"Both lenses are clear around this moment: nothing changes here.":"";
 if($("fognote").textContent!==t)$("fognote").textContent=t;$("fognote").hidden=!t}
for(const e of["pointerup","keyup","blur"])addEventListener(e,()=>sliding=false);          // a slider that is back where it was sends no change
// the sliders in the shader: the table of adjust.py comes from the server, the newest settings first
let lattice="",asking=false;
function lookTable(){
 const s=shot(),values=Object.fromEntries(L.sliders.filter(k=>k!=="definition"&&opt(s,k)).map(k=>[k,opt(s,k)])),sig=JSON.stringify(values);
 if(sig==="{}")return false;
 if(sig!==lattice&&!asking){asking=true;(async()=>{try{putLattice(new Uint8Array(await(await ok(fetch("/api/look?values="+encodeURIComponent(sig)))).arrayBuffer()));lattice=sig}catch{}asking=false})()}
 return lattice!==""}
function setSplit(v){split=v;$("ba").className=v===null?"":"on";$("line").setAttribute("aria-valuenow",Math.round(100*(v||0)));if(v===null){original=NONE;if(gl)put(texBefore,new ImageData(1,1))}}
$("ba").onclick=()=>setSplit(split===null?.5:null);
$("line").onpointerdown=e=>{$("line").setPointerCapture(e.pointerId);$("line").onpointermove=e=>{const r=cv.getBoundingClientRect();setSplit(clamp((e.clientX-r.left)/r.width,0,1))}};$("line").onpointerup=$("line").onpointercancel=()=>$("line").onpointermove=null;
$("line").onkeydown=e=>{if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();e.stopPropagation();setSplit(clamp(split+(e.key==="ArrowLeft"?-.02:.02),0,1))}};
function draw(){
 requestAnimationFrame(draw);if(!C||!gl||!shots.length||!shot())return;
 runOn();record();Sound.tick();
 const t=video.seeking&&haveSmall&&seen>=0?timeOf(seen):T,v=viewAt(t),f=frameOf(t),sh=shot();
 wantStill();
 const w=wants(),still=!playing()&&!video.seeking&&+$("pq").value>0,secs=wanted?` ${Math.round((performance.now()-wanted.since)/1000)} s`:"",mine=still&&clean.id===C.id&&clean.frame===frameOf(T);
 const done=mine&&!sliding&&[[exact,texExact],[more,texMore],[clean,texClean]].find(([p])=>p.sig===w.exact.sig),mix=w.more&&more.sig===w.more.sig,def=opt(sh,"definition");
 const look={part:mine&&mix?w.strength/100:0,up:mine?def*.003:0,down:mine?def*.006:0,table:lookTable(),screen:!!w.flat},lacks=[!mine&&def&&"definition",!mine&&fogOn()&&"fog removal",w.style&&!(mine&&mix)&&w.style].filter(Boolean).join(" and "),coloured=w.exact.sig!==w.clean.sig;
 if(mine&&!done&&def){
  const[W,H]=w.flat?P.size.split("x").map(Number):[clean.width,clean.width/2],blur=blurOf(Math.floor(Math.min(W,H)/80));
  if(blur)putSoft([w.flat?{sig:clean.sig+JSON.stringify(w.flat),draw:()=>flatPicture(texClean,v,W,H)}:{sig:clean.sig,tex:texClean},...(mix?[{sig:more.sig,tex:texMore}]:[])],W,H,blur);else look.up=look.down=0}
 gl.viewport(0,0,cv.width,cv.height);
 if(done)paint(done[1],true,v,ratio(),f,$("grid").checked,done[0].flat?{part:0,up:0,down:0,ready:true}:null);
 else if(mine)paint(texClean,true,v,ratio(),f,$("grid").checked,look);
 else if(haveSmall&&tableReady&&turns)paint(texSmall,false,v,ratio(),C.photo?0:seen,$("grid").checked,look);
 else blank();
 const b4=mine&&w.before&&original.sig===w.before.sig;$("line").hidden=split===null;
 if(split!==null){
  const x=Math.round(split*cv.width);gl.enable(gl.SCISSOR_TEST);gl.scissor(0,0,x,cv.height);
  if(mine)paint(b4?texBefore:texClean,true,v,ratio(),f,$("grid").checked);else if(haveSmall&&tableReady&&turns)paint(texSmall,false,v,ratio(),C.photo?0:seen,$("grid").checked);
  gl.disable(gl.SCISSOR_TEST);const left=cv.offsetLeft+split*cv.clientWidth+"px";if($("line").style.left!==left)$("line").style.left=left}
 fogNote();const coming=fogBusy()?`measuring the lenses for fog …${fogPart()}`:"";
 const bad=!playing()&&[w.clean,w.more,w.exact,w.before].some(k=>k&&k.sig===failed.sig),less=lacks?`, without ${lacks} yet`:"",old=clean.sig!==w.clean.sig;
 if(done)note(`full quality, ${clean.width} wide`,"real");
 else if(bad)note((mine?"full quality with quick colours; the exact picture":"draft: full quality")+" failed. "+failed.text,"bad");
 else if(mine)note(old?"full quality with the settings from before; "+(coming||`the new one is coming …${secs}`):`full quality, quick colours${less}`+(sliding?"":"; "+(coming||`the exact ones are coming …${secs}`)),"draft");
 else note((haveSmall?"draft":copying!==null?`making a small copy for playing, ${copying}%`:"reading")+(haveSmall&&coloured?", quick colours"+(less&&playing()?`, without ${lacks}`:less):haveSmall&&fogOn()?", without fog removal":"")+(still?"; "+(coming||`full quality is coming …${secs}`):""),"draft");
 if(split!==null&&!b4)$("which").textContent+=still?"\nbefore | after: colours only so far, corrections follow":"\nbefore | after: colours only";
 const inside=C.photo||f>=frameOf(sh.start)&&f<Math.round(sh.end*C.fps);
 Objects.draw(t,v,ratio(),f);
 $("hud").textContent=(C.photo?"":`t ${t.toFixed(2)} s   frame ${f}   ${inside?`shot ${(t-sh.start).toFixed(2)} s in`+(cutAt(sh,f)?" (cut out)":""):"outside the shot"}\n`)+(sh.sphere?"whole sphere":`left/right ${wrap(v.yaw).toFixed(1)}   up/down ${v.pitch.toFixed(1)}   field ${v.fov.toFixed(1)}`+(v.distance>.005?`   distance ${v.distance.toFixed(2)}`:"")+(Math.abs(v.roll)>.05?`   roll ${v.roll.toFixed(1)}`:""));
 const text=playing()?"Pause":"Play";if($("play").textContent!==text)$("play").textContent=text;
 cv.classList.toggle("still",sh.sphere);angleValues(v);flatNote();if(!C.photo)drawTimeline(nextPlace??T)}
const wrap=a=>a-360*Math.round(a/360);

// ---- keyframes
function keyAt(t,create){
 const sh=shot();if(C.photo)return 0;
 const i=sh.keys.findIndex(k=>frameOf(k.time)===frameOf(t));if(i>=0||!create)return i;
 if(frameOf(t)<frameOf(sh.start)||frameOf(t)>Math.round(sh.end*C.fps)){say("The playhead is outside this shot: move it inside, or change the shot's start or end.");return-1}
 const before=[...sh.keys].reverse().find(k=>k.time<t),k={time:round3(t),...pathAt(sh.keys,t),move:(before||sh.keys[0]||{}).move||"ease",speed:speedAt(sh,t)};
 sh.keys.push(k);sh.keys.sort((a,b)=>a.time-b.time);return sh.keys.indexOf(k)}
function addKey(){if(C.photo)return;if(shot().sphere){say("A whole sphere has no camera to move. Choose a flat view under View first.");return}let k;change(()=>{k=keyAt(T,true);if(k>=0)selK=k});refreshKeys()}
function removeKey(i){if(C.photo)return;if(shot().keys.length<2){say("A shot needs at least one keyframe.");return}change(()=>{shot().keys.splice(i,1);selK=-1})}
function stepKey(d){const f=frameOf(T),ks=shot().keys,k=d>0?ks.find(k=>frameOf(k.time)>f):[...ks].reverse().find(k=>frameOf(k.time)<f);if(k){video.pause();selK=ks.indexOf(k);seek(k.time);refreshKeys()}}

// ---- aiming with the mouse
let drag=null,press=null,wheelAt=0;                       // press: on an object, which is a click until the mouse moves
cv.onpointerdown=e=>{if(!C||!shot()||e.button||Objects.down(e))return;const id=Objects.hit(e);if(id){press={id,e};cv.setPointerCapture(e.pointerId)}else grab(e)};
function grab(e){
 if(shot().sphere)return;cv.setPointerCapture(e.pointerId);cv.classList.add("drag");drag={x:e.clientX,y:e.clientY};
 if(free)return;
 if(playing()){if(startRec()){rec.held=true;drag.rec=true}else drag=null;return}
 drag.before=snapshot();drag.k=null}
cv.onpointermove=e=>{
 if(Objects.move(e))return;
 if(press){if(Math.hypot(e.clientX-press.e.clientX,e.clientY-press.e.clientY)<5)return;const p=press;press=null;grab(p.e)}
 else if(!e.buttons)cv.classList.toggle("over",!!C&&!!shot()&&!!Objects.hit(e));
 if(!drag||!C)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(!dx&&!dy)return;drag.x=e.clientX;drag.y=e.clientY;
 const v=viewAt(T),s=perPixel(v,ratio(),cv.clientHeight),r=v.roll*RAD,x=(dx*Math.cos(r)-dy*Math.sin(r))*s,y=(dy*Math.cos(r)+dx*Math.sin(r))*s,turn=k=>{k.yaw-=x;k.pitch=clamp(k.pitch+y,-90,90)};
 if(free){looking.yaw=(looking.yaw||0)-x;looking.pitch=clamp(v.pitch+y,-90,90)-pathAt(shot().keys,T).pitch;return}
 if(drag.rec){if(rec){turn(rec.v);rec.moved=true}return}
 if(drag.k===null){drag.k=keyAt(T,true);if(drag.k<0){drag=null;cv.classList.remove("drag");return}selK=drag.k;refreshKeys()}
 turn(shot().keys[drag.k]);keyRow(drag.k)};
cv.onpointerup=cv.onpointercancel=e=>{if(Objects.marking){Objects.up(e);return}if(press){Objects.pick(press.id);press=null;return}const d=drag;drag=null;cv.classList.remove("drag");if(!d)return;if(d.rec){if(rec)rec.held=false}else if(d.before&&d.k!==null){undoTo(d.before);refreshKeys()}};
cv.addEventListener("wheel",e=>{
 e.preventDefault();if(!C||!shot()||shot().sphere)return;const f=Math.exp(clamp(e.deltaY,-100,100)*.0004);
 if(free){const v=viewAt(T);looking.fov=(looking.fov||0)+clamp(v.fov*f,10,170)-v.fov;return}
 if(playing()){if(startRec()){rec.v.fov=clamp(rec.v.fov*f,10,170);rec.moved=true;rec.wheel=performance.now()+600}return}
 const before=snapshot(),k=keyAt(T,true);if(k<0)return;selK=k;const q=shot().keys[k];q.fov=clamp(q.fov*f,10,170);
 if(performance.now()-wheelAt>800)undoTo(before);else setDirty(true);wheelAt=performance.now();if(shot().keys.length!==$("kt").querySelectorAll(".kf").length)refreshKeys();else keyRow(k)},{passive:false});
function setFree(on){free=on;looking={};$("stick").checked=!on;$("look").className=on?"on":"";$("look").textContent=on?"Back to the shot":"Look around";$("keylook").hidden=!on;$("mode").hidden=!on;$("mode").textContent="looking around: nothing is changed"}
$("look").onclick=()=>setFree(!free);$("stick").onchange=()=>setFree(!$("stick").checked);
$("keylook").onclick=()=>{const v=viewAt(T);setFree(false);change(()=>{const k=keyAt(T,true);if(k<0)return;selK=k;for(const n of TURNS)shot().keys[k][n]=v[n]})};

// ---- steering while it plays: five samples a second, thinned to those that matter, in place of the old keyframes of that stretch
function startRec(){
 if(rec)return true;const sh=shot();if(T<sh.start-1e-6||T>=sh.end-.1){say("The playhead is outside this shot: steering needs it inside.");return false}
 const v=pathAt(sh.keys,T);rec={before:snapshot(),sel,start:T,v,samples:[{time:T,...v}],old:sh.keys.map(k=>({...k})),moved:false,held:false,wheel:0};$("mode").hidden=false;$("mode").textContent="steering: recorded until you let go";return true}
function record(){
 if(!rec)return;const last=rec.samples[rec.samples.length-1];
 if(rec.sel!==sel||!playing()||T<last.time-.05){endRec();return}
 if(T-last.time>=.2)rec.samples.push({time:T,...rec.v});if(!rec.held&&performance.now()>rec.wheel)endRec()}
function thin(a){
 const keep=new Set([0,a.length-1]),todo=[[0,a.length-1]];
 while(todo.length){const[i,j]=todo.pop();let worst=0,at;for(let k=i+1;k<j;k++){const u=(a[k].time-a[i].time)/(a[j].time-a[i].time),off=n=>Math.abs(a[k][n]-a[i][n]-(a[j][n]-a[i][n])*u),e=Math.max(off("yaw"),off("pitch"),off("fov")/2);if(e>worst){worst=e;at=k}}if(worst>1){keep.add(at);todo.push([i,at],[at,j])}}
 return a.filter((_,k)=>keep.has(k))}
function endRec(){
 const r=rec;rec=null;$("mode").hidden=!free;const sh=shots[r.sel];if(!sh||!r.moved)return;
 const last=r.samples[r.samples.length-1],t=clamp(T,last.time,sh.end);if(t-last.time>.03)r.samples.push({time:t,...r.v});else Object.assign(last,r.v);
 const end=r.samples[r.samples.length-1].time,was=pathAt(r.old,end),carry=$("carry").checked,e=.5/C.fps;
 const speed=t=>{let v=1;for(const k of r.old)if(k.time<=t+1e-6)v=k.speed;return v};
 let tail=r.old.filter(k=>k.time>end+(carry?e:.75));
 if(carry)tail=tail.map(k=>({...k,yaw:k.yaw+r.v.yaw-was.yaw,pitch:clamp(k.pitch+r.v.pitch-was.pitch,-90,90),fov:clamp(k.fov*r.v.fov/was.fov,10,170)}));
 sh.keys=[...r.old.filter(k=>k.time<r.start-e),...thin(r.samples).map(k=>({...k,time:round3(k.time),move:"smooth",speed:speed(k.time)})),...tail];selK=-1;undoTo(r.before);refresh()}

// ---- cuts: [from, to) in seconds, sorted, apart, inside the shot
const SHORT=.1;
function tidy(sh){                                      // false, and nothing changed, if nothing would be left
 const out=[];for(const[a,b]of sh.cuts.filter(c=>c[1]>sh.start&&c[0]<sh.end&&c[1]-c[0]>1e-3).sort((p,q)=>p[0]-q[0])){const l=out[out.length-1];if(l&&a<=l[1]+SHORT-1e-6)l[1]=Math.max(l[1],b);else out.push([a,b])}
 let{start,end}=sh;if(out.length&&out[0][0]<=start+SHORT-1e-6)start=out.shift()[1];if(out.length&&out[out.length-1][1]>=end-SHORT+1e-6)end=out.pop()[0];
 if(!(end-start>=SHORT-1e-6))return false;sh.start=round3(start);sh.end=round3(end);sh.cuts=out.map(c=>c.map(round3));return true}
function span(start,end,cuts){
 const sh=shot(),t={start,end,cuts:(cuts||sh.cuts).map(c=>[...c])};if(!Number.isFinite(start)||!Number.isFinite(end)||end-start<SHORT-1e-6||!tidy(t)){say("That would leave nothing of the shot.");refresh();return false}
 change(()=>Object.assign(sh,t));return true}
function setMark(i){const sh=shot();if(C.photo)return;if(T<sh.start-1e-6||T>sh.end+1e-6){say("The playhead is outside this shot.");return}mark[i]=round3(T);if(mark[0]!==null&&mark[1]!==null&&mark[1]<=mark[0])mark[1-i]=null;buildCuts()}
function marked(){if(mark[0]===null||mark[1]===null){say('Mark the stretch first: "from here" where it begins (I), "to here" where the picture comes back (O).',5000);return null}return mark}
function cutOut(){if(C.photo)return;const m=marked(),sh=shot();if(!m||!span(sh.start,sh.end,[...sh.cuts,m]))return;const t=m[1];mark=[null,null];seek(clamp(t,sh.start,sh.end));refresh()}
function keepOnly(){const m=marked();if(m&&span(m[0],m[1])){mark=[null,null];refresh()}}
const within=(sh,a,b)=>Math.max(0,b-a)-sh.cuts.reduce((s,c)=>s+Math.max(0,Math.min(b,c[1])-Math.max(a,c[0])),0);
function playLength(sh){let sum=0,at=sh.start,v=1;for(const k of sh.keys){const t=clamp(k.time,sh.start,sh.end);sum+=within(sh,at,t)/v;at=t;v=k.speed}return sum+within(sh,at,sh.end)/v}
const retimed=sh=>sh.keys.some(k=>k.speed!==1);
function buildCuts(){
 const sh=shot(),[a,b]=mark;$("tin").className=a!==null?"part":"";$("tout").className=b!==null?"part":"";
 $("tmark").textContent=a!==null&&b!==null?`marked ${a.toFixed(2)} to ${b.toFixed(2)} s`:a!==null?`from ${a.toFixed(2)} s; now go to where the picture comes back`:b!==null?`to ${b.toFixed(2)} s; now go to where the cut begins`:"";
 $("cuts").replaceChildren(...sh.cuts.map((c,i)=>{
  const field=j=>number(c[j],2,.01,v=>span(sh.start,sh.end,sh.cuts.map((q,n)=>n===i?(j?[q[0],v]:[v,q[1]]):q)),j?"The picture comes back (s)":"The cut begins (s)");
  return el("div",{className:"cut"},el("span",{className:"dim",textContent:"left out"}),field(0),"to",field(1),el("span",{className:"dim len",textContent:(c[1]-c[0]).toFixed(2)+" s"}),
   el("button",{textContent:"go",title:"To just before this cut",onclick:()=>{video.pause();seek(c[0]-1/C.fps)}}),el("button",{textContent:"x",title:"Put this stretch back",onclick:()=>change(()=>sh.cuts.splice(i,1))}))}))}
function number(value,digits,step,set,title){          // an emptied or wrong field goes back to what it was
 const i=el("input",{type:"number",step,value:value.toFixed(digits),title});i.setAttribute("aria-label",title);i.onchange=()=>{const v=parseFloat(i.value);if(Number.isFinite(v))set(v);else i.value=value.toFixed(digits)};return i}

// ---- timeline
let tlDrag=null;
function range(){const sh=shot();if(tlDrag&&tlDrag.range)return tlDrag.range;if(!zoomShot)return[0,C.length];const p=Math.max(.2,(sh.end-sh.start)*.04);return[Math.max(0,sh.start-p),Math.min(C.length,sh.end+p)]}
const STRIP=38;                                          // height of the pictures above the bars
let tileStep=0,tileAsked="",tileAt=0,cardStrip=null;
function drawTiles(g,w,d,a,b,X){                         // a picture for every so many seconds, in halves of the clip so that zooming finds them again
 const h=STRIP*d,per=w/(b-a),r=ratio(),wide=h*clamp(r,.6,2);let step=C.length;while(step*per>wide*1.5)step/=2;
 const sh=shot(),want=[];g.save();g.beginPath();g.rect(0,0,w,h-2*d);g.clip();
 for(let i=Math.floor(a/step);i*step<b;i++){
  const f=frameOf((i+.5)*step),x=X(i*step),l=step*per,at=C.id+":"+f,v={...pathAt(sh.keys,timeOf(f)),panini:sh.panini,whole:sh.sphere},sig=[r.toFixed(2),geometry,v.panini,v.whole,...TURNS.map(n=>Math.round(v[n]*(n==="distance"?50:1)))].join(),have=tiles.get(at);
  if(have){const c=have.canvas,k=Math.max(l/c.width,h/c.height);g.save();g.beginPath();g.rect(x,0,l-d,h);g.clip();g.drawImage(c,x+(l-c.width*k)/2,(h-c.height*k)/2,c.width*k,c.height*k);g.restore()}
  else if(cardStrip){const n=Math.min(L.thumbs-1,Math.floor((i+.5)*step/C.length*L.thumbs)),cw=cardStrip.width/L.thumbs,k=Math.max(l/cw,h/cardStrip.height),sw=l/k,sy=h/k;g.drawImage(cardStrip,n*cw+(cw-sw)/2,(cardStrip.height-sy)/2,sw,sy,x,0,l-d,h)}
  if(!have||have.sig!==sig)want.push({at,sig,frame:f,view:v,ratio:r})}
 g.fillStyle="rgba(8,9,11,.6)";const s0=X(sh.start),s1=X(sh.end);if(s0>0)g.fillRect(0,0,s0,h);if(s1<w)g.fillRect(s1,0,w-s1,h);g.restore();
 const sig=want.map(q=>q.at+q.sig).join("|"),now=performance.now();                                          // made afresh once the view has rested
 if(sig!==tileAsked){tileAsked=sig;tileAt=now;tileQueue=[]}
 else if(want.length&&tileAt&&now-tileAt>(tiles.size?500:0)){tileAt=0;tileQueue=want.map(q=>({...q,done:canvas=>{if(tiles.size>300)tiles.delete(tiles.keys().next().value);tiles.delete(q.at);tiles.set(q.at,{sig:q.sig,canvas})}}));nextThumb()}
 else if(!tileAt&&tileQueue.length&&!busy)nextThumb()}
function drawTimeline(t){
 const c=$("tl"),g=c.getContext("2d"),w=c.width,d=w/c.clientWidth,h=c.height-STRIP*d,[a,b]=range(),X=t=>(t-a)/Math.max(1e-6,b-a)*w,sh=shot();
 g.clearRect(0,0,w,c.height);drawTiles(g,w,d,a,b,X);g.save();g.translate(0,STRIP*d);let step=600;for(const s of[.1,.2,.5,1,2,5,10,20,30,60,120,300]){if((b-a)/s<=14){step=s;break}}
 g.font=`${10*d}px ui-monospace,monospace`;g.lineWidth=1;g.strokeStyle="#262a32";
 for(let i=Math.ceil(a/step);i*step<=b;i++){const s=i*step,x=Math.round(X(s))+.5;g.beginPath();g.moveTo(x,0);g.lineTo(x,h);g.stroke();g.fillStyle="#8a92a0";g.fillText(step<1?s.toFixed(1):clock(s),x+3*d,h-4*d)}
 [...shots.keys()].sort((p,q)=>(p===sel)-(q===sel)).forEach(i=>{
  const s=shots[i],x=X(s.start),l=Math.max(2,X(s.end)-x);g.fillStyle=i===sel?"#2f6fb5":"#3a404b";g.fillRect(x,6*d,l,16*d);g.save();g.beginPath();g.rect(x,6*d,l,16*d);g.clip();g.fillStyle="#e6e8ec";g.fillText(s.name,Math.max(x,0)+5*d,18*d);
  g.fillStyle="rgba(0,0,0,.45)";const per=(X(1)-X(0));if(s.fade[0]){g.beginPath();g.moveTo(x,6*d);g.lineTo(x+s.fade[0]*per,6*d);g.lineTo(x,22*d);g.fill()}if(s.fade[1]){g.beginPath();g.moveTo(x+l,6*d);g.lineTo(x+l-s.fade[1]*per,6*d);g.lineTo(x+l,22*d);g.fill()}g.restore();
  for(const q of s.cuts){const p=X(q[0]),n=Math.max(1.5*d,X(q[1])-p);g.fillStyle="#14161a";g.fillRect(p,5*d,n,18*d);g.strokeStyle=i===sel?"#ff8a8a":"#6b7280";g.strokeRect(p+.5,6*d+.5,n-1,16*d-1)}});
 for(const q of sh.cuts){g.fillStyle="rgba(8,9,11,.62)";g.fillRect(X(q[0]),24*d,X(q[1])-X(q[0]),h-24*d)}
 if(mark[0]!==null&&mark[1]!==null){g.fillStyle="rgba(255,93,93,.28)";g.fillRect(X(mark[0]),2*d,X(mark[1])-X(mark[0]),24*d)}
 g.fillStyle="#ff8a8a";mark.forEach((m,i)=>{if(m!==null){const x=X(m);g.fillRect(x-i*2*d,2*d,2*d,24*d);g.fillRect(x-i*6*d,2*d,6*d,2*d);g.fillRect(x-i*6*d,24*d,6*d,2*d)}});
 g.fillStyle="#e6e8ec";for(const s of[sh.start,sh.end])g.fillRect(X(s)-d,4*d,2*d,20*d);
 sh.keys.forEach((k,i)=>{
  const x=X(clamp(k.time,sh.start,sh.end)),n=X(i<sh.keys.length-1?clamp(sh.keys[i+1].time,sh.start,sh.end):sh.end)-x,v=k.speed;
  if(v!==1&&n>0){g.fillStyle=v>1?"rgba(255,159,67,.30)":"rgba(90,170,255,.30)";g.fillRect(x,30*d,n,16*d);const s=v+"x",l=g.measureText(s).width;if(n>l+16*d){g.fillStyle=v>1?"#ffb86b":"#8cc4ff";g.fillText(s,x+(n-l)/2,56*d)}}});
 if(!sh.sphere||retimed(sh))sh.keys.forEach((k,i)=>{const x=X(k.time),y=38*d,r=6*d;g.beginPath();g.moveTo(x,y-r);g.lineTo(x+r,y);g.lineTo(x,y+r);g.lineTo(x-r,y);g.closePath();g.fillStyle=i===selK?"#ffd166":"#9fb3c8";g.fill()});
 if(rec){g.fillStyle="#ff9f43";for(const k of rec.samples){g.beginPath();g.arc(X(k.time),38*d,2.5*d,0,7);g.fill()}}
 const x=Math.round(X(t))+.5;g.strokeStyle="#ff5d5d";g.lineWidth=2*d;g.restore();g.strokeStyle="#ff5d5d";g.lineWidth=2*d;g.beginPath();g.moveTo(x,0);g.lineTo(x,c.height);g.stroke()}
function tlAt(e){const r=$("tl").getBoundingClientRect(),[a,b]=range();return{x:e.clientX-r.left,y:e.clientY-r.top-STRIP,t:a+(e.clientX-r.left)/r.width*(b-a),px:r.width/(b-a)}}
function tlEdge(p){
 const sh=shot();if(p.y>26||p.y<0)return null;let best=null,near=6;const test=(t,what)=>{const d=Math.abs(t-p.t)*p.px;if(d<near){near=d;best=what}};
 sh.cuts.forEach((c,i)=>{test(c[0],{cut:i,j:0});test(c[1],{cut:i,j:1})});test(sh.start,{end:0});test(sh.end,{end:1});return best}
$("tl").onpointerdown=e=>{
 if(!C||e.button)return;const p=tlAt(e),sh=shot(),edge=tlEdge(p);$("tl").setPointerCapture(e.pointerId);video.pause();
 if(edge){tlDrag={edge,before:snapshot(),range:range()};return}
 if(p.y>28&&p.y<50){
  let i=-1,near=9;sh.keys.forEach((k,n)=>{const d=Math.abs(k.time-p.t)*p.px;if(d<near){near=d;i=n}});
  if(i>=0){selK=i;showTab("timeline");tlDrag={k:i,before:snapshot(),range:range()};seek(sh.keys[i].time);refreshKeys();return}}
 else if(p.y>=0&&p.y<26){const i=shots.findIndex(s=>p.t>=s.start&&p.t<=s.end);if(i>=0&&i!==sel&&!(p.t>=sh.start&&p.t<=sh.end)){sel=i;selK=-1;refresh();fitCanvas()}}
 if(selK>=0){selK=-1;refreshKeys()}
 tlDrag={range:range()};seek(p.t)};
$("tl").onpointermove=e=>{
 if(!C)return;const p=tlAt(e);if(!tlDrag){$("tl").style.cursor=tlEdge(p)?"ew-resize":"";return}
 const sh=shot(),one=1/C.fps,t=timeOf(Math.round(p.t*C.fps)),d=tlDrag.edge;
 if(d&&d.cut===undefined){
  const n=sh.cuts.length;if(d.end)sh.end=round3(clamp(t,(n?sh.cuts[n-1][1]:sh.start)+SHORT,C.length));else sh.start=round3(clamp(t,0,(n?sh.cuts[0][0]:sh.end)-SHORT));seek(d.end?sh.end-one:sh.start);shotForm()}
 else if(d){
  const c=sh.cuts[d.cut],lo=d.cut?sh.cuts[d.cut-1][1]:sh.start,hi=d.cut<sh.cuts.length-1?sh.cuts[d.cut+1][0]:sh.end;c[d.j]=round3(d.j?clamp(t,c[0]+one,hi-SHORT):clamp(t,lo+SHORT,c[1]-one));seek(d.j?c[1]:c[0]-one);buildCuts()}
 else if(tlDrag.k!==undefined){const k=sh.keys,i=tlDrag.k;k[i].time=round3(clamp(t,i?k[i-1].time+one:0,i<k.length-1?k[i+1].time-one:C.length));seek(k[i].time);keyRow(i)}
 else seek(p.t)};
$("tl").onpointerup=$("tl").onpointercancel=()=>{const d=tlDrag;tlDrag=null;if(d&&d.before&&d.before!==snapshot()){undoTo(d.before);refresh()}};

// ---- side panel: timeline
function buildShots(){
 $("shots").replaceChildren(...shots.map((s,i)=>el("button",{className:"shot"+(i===sel?" sel":""),onclick:()=>{sel=i;selK=-1;mark=[null,null];refresh();fitCanvas();if(!C.photo&&(T<s.start||T>=s.end)){video.pause();seek(s.start)}}},el("span",{textContent:s.name}),
  el("small",{textContent:C.photo?(s.sphere?"whole sphere":P.size.replace("x"," x ")):`${s.start.toFixed(1)} to ${s.end.toFixed(1)} s, ${s.sphere?"whole sphere":s.keys.length+(s.keys.length===1?" key":" keys")}`+(s.cuts.length?`, ${s.cuts.length} cut${s.cuts.length>1?"s":""}`:"")+(retimed(s)||s.cuts.length?`, plays ${playLength(s).toFixed(1)} s`:"")}))))}
function shotForm(){
 const s=shot();$("sname").value=s.name;if(C.photo)return;$("sstart").value=s.start.toFixed(2);$("send").value=s.end.toFixed(2);
 const ways=[...new Set(s.keys.slice(0,-1).map(k=>k.move))],rates=[...new Set([...(s.keys[0].time>s.start+1e-3?[1]:[]),...s.keys.map(k=>k.speed)])];
 $("fin").value=s.fade[0];$("fout").value=s.fade[1];$("sease").value=ways.length>1?"":ways[0]||s.keys[0].move;$("sspeed").value=rates.length===1?rates[0]:"";$("splays").textContent=retimed(s)||s.cuts.length?`plays ${playLength(s).toFixed(1)} s`:""}
$("sname").onchange=()=>{const n=$("sname").value.trim();if(!n||/[/\\]/.test(n)||n.startsWith(".")||shots.some((s,i)=>i!==sel&&s.name===n)){say(n?"This name cannot be used: every shot needs its own, one that can name a file.":"A shot needs a name.");shotForm();return}change(()=>shot().name=n)};
const seconds=(id,fn)=>()=>{const v=parseFloat($(id).value);if(Number.isFinite(v))fn(v,shot());else shotForm()};
$("sstart").onchange=seconds("sstart",(v,s)=>span(clamp(v,0,C.length),s.end));$("send").onchange=seconds("send",(v,s)=>span(s.start,clamp(v,0,C.length)));
$("sstartp").onclick=()=>span(T,shot().end);$("sendp").onclick=()=>span(shot().start,Math.min(C.length,T+1/C.fps));
$("tin").onclick=()=>setMark(0);$("tout").onclick=()=>setMark(1);$("tcut").onclick=cutOut;$("tkeep").onclick=keepOnly;
$("sease").onchange=()=>{const v=$("sease").value;if(v)change(()=>shot().keys.forEach(k=>k.move=v))};
$("sspeed").onchange=()=>{const v=parseFloat($("sspeed").value);if(!Number.isFinite(v)){shotForm();return}change(()=>{const s=shot();if(s.keys[0].time>s.start+1e-3)s.keys.unshift({...s.keys[0],time:s.start,move:"hold"});s.keys.forEach(k=>k.speed=rateOf(v))})};
const rateOf=v=>Math.round(clamp(v,.5,20)*100)/100;
$("zshot").onclick=()=>{zoomShot=true;refresh()};$("zclip").onclick=()=>{zoomShot=false;refresh()};
$("newshot").onclick=()=>{
 const s=shot(),v=viewAt(T);let n=shots.length+1;const base=C.photo?"picture":"shot";while(shots.some(q=>q.name===base+n))n++;
 let end=0;if(!C.photo){const next=Math.min(C.length,...shots.map(q=>q.start).filter(a=>a>T+.2));end=Math.min(next,T+30);if(end-T<.5){say("Not enough room after the playhead for a new shot.");return}}
 change(()=>{const q={name:base+n,start:round3(T),end:round3(end),cuts:[],fade:[0,0],options:{...s.options},sphere:s.sphere,panini:s.panini,keys:[{time:round3(T),...Object.fromEntries(TURNS.map(n=>[n,v[n]])),move:"ease",speed:1}]};
  shots.push(q);if(!C.photo)shots.sort((a,b)=>a.start-b.start);sel=shots.indexOf(q);selK=-1})};
$("delshot").onclick=()=>{if(shots.length<2){say(C.photo?"At least one picture has to stay.":"A project needs at least one shot.");return}change(()=>{shots.splice(sel,1);sel=clamp(sel,0,shots.length-1);selK=-1})};
const KEY=[["time",2,.01,"Time in seconds of the clip"],["yaw",1,1,"Left / right: more is to the right (yaw)"],["pitch",1,1,"Up / down: more is up (pitch)"],["fov",1,1,"Field of view, from top to bottom (fov)"]];
function keyRow(i){if(i===selK)oneKey();const r=$("kt").querySelectorAll(".kf")[i],k=shot().keys[i];if(r)r.querySelectorAll("input").forEach((f,j)=>{if(document.activeElement!==f)f.value=k[KEY[j][0]].toFixed(KEY[j][1])})}
const angleKey={};                                       // the sliders of the one keyframe
let oneShown=-1;
function oneKey(){
 const s=shot(),k=C.photo?null:s.keys[selK],n=s.keys.length;$("onekey").hidden=!k;$("theshot").hidden=!!k;$("allkeys").firstElementChild.textContent=k?`All ${n} keyframes of the shot`:n===1?"The keyframe of this shot":`All ${n} keyframes`;
 if(!k){oneShown=-1;return}
 if(oneShown!==selK){oneShown=selK;$("rmid").scrollTop=0}
 const last=selK===n-1,to=last?s.end:s.keys[selK+1].time;
 $("onename").textContent=`Keyframe ${selK+1} of ${n}`;$("oneprev").disabled=!selK;$("onenext").disabled=last;$("onedel").disabled=n<2;
 if(document.activeElement!==$("onetime"))$("onetime").value=k.time.toFixed(2);for(const a of TURNS){angleKey[a].set(a==="yaw"||a==="roll"?wrap(k[a]):k[a]);for(const i of angleKey[a].row.querySelectorAll("input"))i.disabled=s.sphere}
 $("onewayrow").hidden=last;$("oneway").value=k.move;$("oneway").disabled=s.sphere;$("onespeed").value=k.speed;$("onelen").textContent=`for ${Math.max(0,to-k.time).toFixed(1)} s, ${last?"to the end of the shot":"to the next keyframe"}`}
function retime(k,v){const s=shot();v=clamp(v,0,C.length);if(s.keys.some(q=>q!==k&&frameOf(q.time)===frameOf(v))){say("There is a keyframe at that moment already.");oneKey();return}change(()=>{k.time=round3(v);s.keys.sort((a,b)=>a.time-b.time);selK=s.keys.indexOf(k)});seek(v)}
function pickKey(i){selK=i;video.pause();seek(shot().keys[i].time);refreshKeys()}
function buildOneKey(names){
 for(const n of TURNS){const set=slider($("oneangles"),names[n][0],LIMITS[n],v=>{const k=shot().keys[selK];k[n]=n==="yaw"?k.yaw+wrap(v-k.yaw):v;if(frameOf(T)!==frameOf(k.time))seek(k.time)},names[n][1]);angleKey[n]={set,row:$("oneangles").lastChild}}
 $("oneway").append(...Object.entries(MOVES).map(([m,t])=>new Option(t,m)));$("oneway").onchange=()=>change(()=>shot().keys[selK].move=$("oneway").value);
 $("onespeed").onchange=()=>{const v=parseFloat($("onespeed").value);if(Number.isFinite(v))change(()=>shot().keys[selK].speed=rateOf(v));else oneKey()};
 $("onetime").onchange=()=>{const v=parseFloat($("onetime").value);if(Number.isFinite(v))retime(shot().keys[selK],v);else oneKey()};
 $("oneprev").onclick=()=>pickKey(selK-1);$("onenext").onclick=()=>pickKey(selK+1);$("onego").onclick=()=>pickKey(selK);$("onedel").onclick=()=>removeKey(selK);$("oneback").onclick=()=>{selK=-1;refreshKeys()}}
function refreshKeys(){
 const s=shot();if(!s||C.photo){if(s)oneKey();return}const rows=[];if(selK>=s.keys.length)selK=-1;oneKey();
 if(s.keys[0].time>s.start+1/C.fps){const e=el("div",{className:"tr first",title:"The camera stands still and the clip plays at normal speed until the first keyframe. For another speed put a keyframe at the start."},el("span",{className:"dim",textContent:"before the first keyframe: speed 1"}),el("span",{className:"dim len",textContent:(s.keys[0].time-s.start).toFixed(1)+" s"}));rows.push(e)}
 s.keys.forEach((k,i)=>{
  const go=()=>pickKey(i),last=i===s.keys.length-1;
  const fields=KEY.map(([n,d,step,tip])=>number(k[n],d,step,v=>n==="time"?retime(k,v):change(()=>{
   k[n]=n==="yaw"?v:clamp(v,LIMITS[n][0],LIMITS[n][1])}),tip));
  if(s.sphere)fields.slice(1).forEach(f=>f.disabled=true);
  rows.push(el("div",{className:"kf"+(i===selK?" sel":"")},el("img",{className:"kth",alt:"",title:"Go to this keyframe",onclick:go}),el("div",{},el("div",{className:"kl"},...fields),
   el("div",{className:"kl"},el("span",{className:"dim fill",textContent:`keyframe ${i+1}`}),el("button",{textContent:"go",title:"Go to this keyframe",onclick:go}),el("button",{textContent:"x",title:"Delete this keyframe",onclick:()=>removeKey(i)})))));
  const to=last?s.end:s.keys[i+1].time;if(last&&to-k.time<1/C.fps)return;
  const way=last?el("span",{className:"dim",textContent:"to the end of the shot"}):el("select",{title:"How the camera gets to the next keyframe",onchange:e=>change(()=>k.move=e.target.value)},...Object.entries(MOVES).map(([m,t])=>new Option(t,m,m===k.move,m===k.move)));
  if(!last)way.disabled=s.sphere;
  const r=el("div",{className:"tr"},way,number(k.speed,k.speed%1?1:0,.1,v=>change(()=>k.speed=rateOf(v)),"How fast this stretch plays, 0.5 to 20. A fast stretch takes as long to render as a normal one; above 4x it is silent"),el("span",{className:"dim",textContent:"x"}),el("span",{className:"dim len",textContent:(to-k.time).toFixed(1)+" s"}));
  rows.push(r)});
 $("kt").replaceChildren(...rows);thumbList()}
function thumbList(){
 if(!C||C.photo||!shot())return;const s=shot(),imgs=$("kt").querySelectorAll(".kth");
 const k=s.keys[selK],one=k?[{img:$("onepic"),big:true,frame:frameOf(k.time),ratio:ratio(),view:{...pathAt([k],0),panini:s.panini,whole:s.sphere}}]:[];
 thumbs([...one,...($("allkeys").open?s.keys:[]).map((k,i)=>({img:imgs[i],frame:frameOf(k.time),ratio:ratio(),view:{...pathAt([k],0),panini:s.panini,whole:s.sphere}}))].filter(w=>w.img))}

// ---- side panel: a row with a name, a slider and a number
function slider(box,label,[lo,hi,step],set,tip,back){
 const r=el("input",{type:"range",min:lo,max:hi,step}),n=el("input",{type:"number",min:lo,max:hi,step}),l=el("label",{textContent:label,title:(tip||"")+(back?"\nDouble-click: back to the start":"")});let before=null;
 r.setAttribute("aria-label",label);n.setAttribute("aria-label",label);
 r.oninput=()=>{sliding=true;before??=snapshot();n.value=r.value;set(+r.value)};r.onchange=()=>{sliding=false;if(before!==null)undoTo(before);before=null;refresh()};
 n.onchange=()=>{const v=parseFloat(n.value);if(Number.isFinite(v))change(()=>set(clamp(v,lo,hi)));else refresh()};if(back)l.ondblclick=()=>change(back);
 box.append(el("div",{className:"g"},l,r,n));return v=>{if(document.activeElement!==n)n.value=+v.toFixed(2);if(before===null)r.value=v}}
let angleSet={},shownAngles="";
function setAngles(o){const k=keyAt(T,true);if(k<0)return;selK=k;const q=shot().keys[k];for(const n in o)q[n]=n==="yaw"?q.yaw+wrap(o.yaw-q.yaw):o[n]}
function angleValues(v){const s=JSON.stringify(TURNS.map(n=>v[n].toFixed(2)));if(s===shownAngles)return;shownAngles=s;for(const n of TURNS)angleSet[n](n==="yaw"||n==="roll"?wrap(v[n]):v[n]);flatButtons(v)}
const FLATS=[["Flat","perspective"],["Fisheye","fisheye"],["Small world","small-world"],["Tunnel","tunnel"],["Magic ball","magic-ball"]];
const flatOf=n=>n==="tunnel"?{...mode("small-world"),pitch:90}:mode(n);
function flatButtons(v){const s=shot();[...$("flatbtns").children].forEach((b,i)=>{const m=flatOf(FLATS[i][1]);b.classList.toggle("on",!s.sphere&&!s.panini&&Math.abs(v.distance-m.distance)<.01&&(FLATS[i][1]==="perspective"||Math.abs(v.fov-m.fov)<1&&(!m.pitch||Math.abs(v.pitch-m.pitch)<30)))})}
function buildFlat(){
 const s=shot();$("panini").checked=s.panini;$("sphere").checked=s.sphere;$("panini").disabled=s.sphere;for(const i of $("angles").querySelectorAll("input"))i.disabled=s.sphere;
 flatNote();shownAngles=""}
function flatNote(){
 const s=shot(),k=keyAt(T,false),t=s.sphere?"This shows the whole sphere. Choose a view above to make a flat picture of it.":C.photo?"":k>=0?`Keyframe ${k+1} of ${s.keys.length} is at the playhead.`:"No keyframe at the playhead: a change adds one.";
 if($("flatnote").textContent!==t)$("flatnote").textContent=t}
$("front").onclick=()=>change(()=>{shot().sphere=false;const f=frontAt(frameOf(T));setAngles({yaw:f.yaw,pitch:clamp(f.pitch,-89,89)})});
$("flatall").onclick=()=>change(()=>{const v=viewAt(T);for(const k of shot().keys){k.fov=v.fov;k.distance=v.distance}});
$("sphere").onchange=()=>{change(()=>shot().sphere=$("sphere").checked);buildSizes();fitCanvas()};
$("panini").onchange=()=>change(()=>{const s=shot(),m=mode($("panini").checked?"panini":"perspective");s.panini=$("panini").checked;for(const k of s.keys){k.distance=m.distance;k.fov=m.fov}});

// ---- side panel: colour and corrections
let colourSet={},colourRow={},strengthSet,lookSet,defringeSet,defogSet;
function steadyOf(s){return!opt(s,"flowstate")?"unstabilised":opt(s,"direction-lock")?"lock":"flowstate"}
const forAll=(keys,what)=>()=>{if(shots.length<2){say("There is only one.");return}change(()=>{for(const s of shots)for(const k of keys)setOpt(s,k,opt(shot(),k))});say(`All ${shots.length} now have these ${what}.`)};
function buildLook(){
 const s=shot();for(const[box,k,row]of[["autobtns","enhance","strength"],["lookbtns","look","lookstrength"]]){for(const b of $(box).children)b.className=b.dataset.look===opt(s,k)?"on":"";$(row).hidden=!opt(s,k)}strengthSet(opt(s,"enhance-strength"));lookSet(opt(s,"look-strength"));
 for(const k of L.sliders)colourSet[k](opt(s,k));$("zero").disabled=!L.sliders.some(k=>opt(s,k))}
function buildFix(){
 const s=shot(),d=opt(s,"defringe");$("stitch").value=opt(s,"stitch");$("accessory").value=opt(s,"accessory");$("steady").value=steadyOf(s);$("deflicker").value=opt(s,"deflicker");
 for(const i of document.querySelectorAll("[data-opt]"))i.checked=!!opt(s,i.dataset.opt)&&!(i.dataset.opt==="sdk-deflicker"&&(opt(s,"deflicker")||!L.sdk));
 const sdks=opt(s,"sdk-defringe")&&!("defringe"in s.options);$("defringe").checked=!!d&&!sdks;$("defringes").hidden=!d||sdks;defringeSet(+d||0);defogSet(opt(s,"defog"));for(const i of $("defogs").querySelectorAll("input"))i.disabled=!!C.fog;fogNote();
 for(const i of document.querySelectorAll(".sdk"))i.disabled=!L.sdk||i.dataset.opt==="sdk-deflicker"&&!!opt(s,"deflicker")}
const choose=(id,k)=>$(id).onchange=()=>change(()=>setOpt(shot(),k,$(id).value));choose("stitch","stitch");choose("accessory","accessory");choose("deflicker","deflicker");
$("steady").onchange=()=>change(()=>{const v=$("steady").value;setOpt(shot(),"flowstate",v!=="unstabilised");setOpt(shot(),"direction-lock",v==="lock")});
$("defringe").onchange=()=>change(()=>{const s=shot();if($("defringe").checked){delete s.options["sdk-defringe"];delete s.options.defringe}else s.options.defringe=false});
for(const i of document.querySelectorAll("[data-opt]"))i.onchange=()=>change(()=>setOpt(shot(),i.dataset.opt,i.checked));
for(const[id,j]of[["fin",0],["fout",1]])$(id).onchange=()=>{const v=parseFloat($(id).value),s=shot(),f=[...s.fade];f[j]=v;if(!(v>=0)||f[0]+f[1]>playLength(s)){say("The fades have to fit into the shot.");shotForm();return}change(()=>s.fade=f)};
$("zero").onclick=()=>change(()=>L.sliders.forEach(k=>setOpt(shot(),k,0)));
const NAMES={"dive-case-air":"Dive case, in air","dive-case-water":"Dive case, in water","lens-guard-a":"Lens guard A","lens-guard-s":"Lens guard S","lens-guard-as":"Lens guard AS","nd-filter":"ND filter"};
const onLenses=()=>C.noted.name?`${NAMES[C.noted.name]}, ${C.noted.how}`:C.noted.lacks||"nothing found";
function buildAccessories(){$("accessory").title=C.noted.lacks?`Automatic: ${C.noted.lacks}`:"";$("accessory").replaceChildren(new Option("Automatic: "+(C.noted.lacks&&!C.noted.name?"not looked for":onLenses()),"auto"),new Option("None","none"),...C.accessories.map(a=>new Option(NAMES[a],a)))}
async function info(){
 const c=C,row=(a,b)=>[el("dt",{textContent:a}),el("dd",{},b)],box=(...r)=>el("dl",{className:"inf"},...r.flat());
 const list=c.projects.map(p=>el("div",{className:"row"},el("span",{className:"fill",textContent:p.name}),el("button",{textContent:p.name===projectName&&!dirty?"open":"Open",disabled:p.name===projectName&&!dirty,onclick:()=>openProject(p.name)})));
 $("info").replaceChildren(el("h3",{textContent:c.photo?"Photo":"Clip"}),box(row("File",c.path),row("Size",megabytes(c.mb)),row("Recorded",el("span",{},`${c.date} ${c.time}, as the file says `,el("button",{id:"redate",textContent:"Correct it ...",onclick:()=>askDate(false)}),...(c.undo?[" ",el("button",{id:"undate",textContent:"Take back the last correction ...",onclick:()=>askDate(true)})]:[]))),row("Camera","Insta360 "+c.camera),row("Firmware",c.firmware||"unknown"),row("Lenses",`2 x ${c.lens[0]}x${c.lens[1]}`),row("On the lenses",onLenses()),
  ...(c.photo?[]:[row("Length",`${clock(c.length)}, ${c.frames} frames`),row("Rate",+c.fps.toFixed(2)+" frames a second"),row("Depth",c.bits+" bit"),row("Sound",c.sound?"yes":"none"),row("Small copy",c.small||"none from the camera; one is made here")])),
  el("div",{className:"row"},el("button",{textContent:"Contact sheet",title:"The whole "+(c.photo?"photo":"clip")+" in one picture"+(c.photo?"":": time down, directions across"),onclick:()=>showSheet(c.id,c.name)})),
  el("h3",{textContent:"Projects of this "+(c.photo?"photo":"clip")}),...(list.length?list:[el("p",{className:"dim para",textContent:"None saved yet."})]),
  el("h3",{textContent:"Files of instant"}),box(row("Renders",L.out),row("Projects",L.out+"/projects"),row("Cache",`${megabytes(c.cache/1e6)} in ${c.cached}: card pictures and what the draft needs. It can be deleted at any time.`)))}
// ---- shots proposed where something moves: always a new project
let proposing=null;
$("suggest").onclick=async()=>{
 const c=C,me=proposing={since:performance.now()},note=t=>{$("suggestnote").textContent=t};video.pause();$("suggest").disabled=true;$("suggesting").hidden=$("suggeststop").hidden=false;
 const tick=()=>{if(proposing!==me)return;note(`Looking for movement … ${clock((performance.now()-me.since)/1000)}`);setTimeout(tick,500)};tick();let j=null,said="";
 try{j=await api("/api/suggest/"+c.id,{});if(j.stopped){j=null;said="Stopped."}}catch(e){said="No shots: "+e.message+"."}
 proposing=null;$("suggeststop").hidden=true;
 if(j){c.projects.unshift(j);if(C===c){await openProject(j.name);said=(projectName===j.name?`"${j.name}" is a new project`:`"${j.name}" is saved; open it under the round i`)+` with ${j.shots} shot${j.shots===1?"":"s"} where something moves. That is all it looks for: watch each one before you render.`}else said=`"${j.name}" was made for another clip.`}
 note(said);$("suggesting").hidden=!said;$("suggest").disabled=false};
$("suggeststop").onclick=()=>api("/api/suggest/stop",{}).catch(e=>say(e.message));

// ---- the recording date. What is written is what was shown: the server compares
let dating=null;                                         // {undo, plan, busy}
const dateWay=()=>dating.undo?{undo:true,small:true}:{set:$("dateto").value,small:dating.small&&$("datesmall").checked};
function dateShown(plan,said=""){dating.plan=plan;$("dateplan").hidden=$("datewrite").hidden=!plan;$("dateshow").hidden=!!plan||dating.undo;$("datenote").textContent=said}
async function askDate(undo){
 dating={undo,plan:null,busy:false,small:null,clip:C};$("datetitle").textContent=undo?"Take back the last correction of the date":"Correct the recording date";$("datenow").textContent=`${C.name}: recorded ${C.date} ${C.time}, as the file says.`;
 $("dateask").hidden=undo;$("dateto").value=`${C.date} ${C.time}`;$("datesmallrow").hidden=true;$("dateclose").textContent="Cancel";$("dateclose").disabled=false;dateShown(null);$("date").showModal();
 if(undo)showDate();else{$("dateto").select();try{const me=dating,j=await api(`/api/date/${C.id}?set=${encodeURIComponent("+0s")}`);if(dating===me&&j.small){me.small=j.small;$("datesmallrow").hidden=false;$("datesmallrow").querySelector("span").textContent=`the camera's small copy ${j.small}, too`}}catch(e){$("datenote").textContent=e.message}}}
async function showDate(){
 const me=dating,o=dateWay(),q=o.undo?"undo=1&small=1":`set=${encodeURIComponent(o.set)}${o.small?"&small=1":""}`;$("datenote").textContent="";
 try{
  const j=await api(`/api/date/${me.clip.id}?${q}`);if(dating!==me)return;const todo=j.files.filter(f=>f.places);if(!todo.length){dateShown(null,"That is the date it has already.");return}
  $("datefiles").replaceChildren(...j.files.map(f=>el("div",{className:"datefile"},el("b",{textContent:f.name}),el("div",{textContent:`${f.old}  →  ${f.new}`}),el("small",{className:"dim",textContent:`${f.bytes} bytes in ${f.places} places`}))));
  dateShown({...o,confirm:j.confirm});$("datewrite").textContent=`Write into ${todo.length===1?"this file":`these ${todo.length} files`}`;$("datewrite").disabled=false
 }catch(e){if(dating===me)dateShown(null,e.message)}}
$("dateshow").onclick=showDate;$("dateto").onkeydown=e=>{e.stopPropagation();if(e.key==="Enter"&&!dating.busy)showDate()};
$("dateto").oninput=$("datesmall").onchange=()=>dateShown(null);
$("datewrite").onclick=async()=>{
 const me=dating;if(!me||!me.plan||me.busy)return;me.busy=true;$("datewrite").disabled=$("dateclose").disabled=$("dateto").disabled=$("datesmall").disabled=true;$("datenote").textContent="Writing, and comparing all other bytes before and after. A long clip takes a while …";
 try{
  const j=await api("/api/date/"+me.clip.id,me.plan);Object.assign(me.clip,{date:j.date,time:j.time,undo:j.undo});dateShown(null,`Written into ${j.written.join(" and ")}; all other bytes are as before. The date is ${j.date} ${j.time} now.`);$("dateshow").hidden=true;$("dateask").hidden=true;$("datenow").textContent="";
 }catch(e){dateShown(null,e.message)}
 me.busy=false;$("dateclose").disabled=$("dateto").disabled=$("datesmall").disabled=false;$("dateclose").textContent="Close";if(C===me.clip)info()};
$("dateclose").onclick=()=>$("date").close();$("date").oncancel=e=>{if(dating&&dating.busy)e.preventDefault()};$("date").onclose=()=>dating=null;
async function openProject(name){
 if(dirty&&!confirm("Open "+name+" and drop the unsaved changes?"))return;
 try{const d=fromProject(await api(`/api/project/${C.id}/${encodeURIComponent(name)}`));({shots,P}=d);projectName=name;sel=0;selK=-1;undoStack=[];redoStack=[];setDirty(false);named();seek(shots[0].start);refresh();fitCanvas();info();Objects.load()}catch(e){say(e.message,6000)}}

// ---- output size and render
const SHAPES=[["Landscape 16:9",16,9,[2160,1440,1080,720]],["Portrait 9:16",9,16,[2160,1080]],["Square",1,1,[2160,1080]],["Landscape 4:3",4,3,[2160,1080]],["Portrait 3:4",3,4,[2160,1080]],["Portrait 4:5",4,5,[2160,1080]]];
function buildSizes(){
 const s=shot(),four=x=>Math.round(x/4)*4,box=$("size"),now=(s.sphere?"sphere:":"flat:")+(s.sphere?P.sphereSize:P.size);
 const groups=SHAPES.map(([t,a,b,levels])=>el("optgroup",{label:t},...levels.map(l=>{const w=a>=b?four(l*a/b):l,h=a>=b?l:four(l*b/a);return new Option(`${w} x ${h}`+(a===16?` (${l===2160?"4K":l+"p"})`:""),`flat:${w}x${h}`)})));
 groups.push(el("optgroup",{label:"Whole sphere, 360°"},...L.sizes.map(w=>new Option(`${w} x ${w/2} (360°)`,`sphere:${w}x${w/2}`))));box.replaceChildren(...groups);
 if(![...box.options].some(o=>o.value===now))box.prepend(new Option(now.split(":")[1].replace("x"," x ")+" (as in the project)",now));box.value=now;
 const[w,h]=P.size.split("x");for(const b of $("shapes").children){const[x,y]=b.dataset.shape.split(":"),on=!s.sphere&&Math.abs(w/h*y/x-1)<.01;b.classList.toggle("on",on);b.setAttribute("aria-pressed",on)}}
function setSize(k,v){change(()=>{
 if(k==="flat"){                         // what is seen along the shorter side stays, as if a phone were turned. fov is from top to bottom
  const short=z=>{const[w,h]=z.split("x");return Math.min(1,w/h)},q=short(P.size)/short(v);
  if(Math.abs(q-1)>1e-6)for(const s of shots)for(const n of s.keys)n.fov=clamp(2/RAD*Math.atan(Math.tan(n.fov*RAD/2)*q),10,170)}
 shot().sphere=k==="sphere";P[k==="sphere"?"sphereSize":"size"]=v});fitCanvas();thumbList()}
for(const b of $("shapes").children)b.onclick=()=>{          // the shorter side stays, and with it how fine the picture is
 const[x,y]=b.dataset.shape.split(":").map(Number),n=Math.min(...P.size.split("x")),f=v=>Math.round(v/4)*4;setSize("flat",x>=y?`${f(n*x/y)}x${n}`:`${n}x${f(n*y/x)}`)};
$("size").onchange=()=>setSize(...$("size").value.split(":"));
let copySound=false;
function buildFilm(){
 const f=P.film,own="crf"in f||"preset"in f;$("codec").value=f.codec||"libx264";$("encoder").value=own?"own":"sdk";$("crf").value=f.crf??18;$("preset").value=f.preset||"fast";$("bitrate").value=f.bitrate||"";$("ten").checked=!!f["10bit"];
 $("tenbox").hidden=C.bits!==10;$("sound").value=copySound?"copy":opt(shot(),"sound");for(const e of document.querySelectorAll(".own"))e.hidden=!own;for(const e of document.querySelectorAll(".sdkrate"))e.hidden=own;
 $("filmsum").textContent=$("make").value==="frames"?"Single frames (PNG)":`Codec, bit depth, sound: ${f["10bit"]?"10 bit H.265":f.codec==="libx265"?"H.265":"H.264"}, ${own?"own quality":f.bitrate||"as the MediaSDK"}${$("sound").value==="none"?", silent":copySound?", sound copied":""}`}
const film=(k,v,none)=>change(()=>{if(v===none)delete P.film[k];else P.film[k]=v});
$("codec").onchange=()=>film("codec",$("codec").value,"libx264");$("ten").onchange=()=>film("10bit",$("ten").checked,false);$("bitrate").onchange=()=>{const v=$("bitrate").value.trim();if(v&&!/^\d+(\.\d+)?[kM]?$/.test(v)){say("A bitrate is a number such as 60M.");buildFilm()}else film("bitrate",v,"")};$("preset").onchange=()=>film("preset",$("preset").value);
$("crf").onchange=()=>{const v=parseInt($("crf").value,10);if(v>=0&&v<=51)film("crf",v);else buildFilm()};
$("encoder").onchange=()=>change(()=>{delete P.film.crf;delete P.film.preset;if($("encoder").value==="own"){delete P.film.bitrate;P.film.crf=18;P.film.preset="fast"}});
$("sound").onchange=()=>{const v=$("sound").value;copySound=v==="copy";change(()=>{for(const s of shots)setOpt(s,"sound",v==="none"?"none":"sdk")})};$("make").onchange=buildFilm;
async function render(make,list,more={}){
 // with music the server has to know the whole film, to find the place of each shot in it
 const whole=P.music.length&&(make==="film"||make==="shots"),some=whole&&make==="shots"?{shots:list.map(s=>s.name),size:list[0].sphere?P.sphereSize:P.size}:{};
 try{await api("/api/jobs",{clip:C.id,name:projectName||C.name.replace(/\.\w+$/,""),project:toProject(whole?shots:list),make,copy:copySound,...some,...more});pollJobs()}catch(e){showFaults(e.message,whole?shots:list,"Not started. ")}}
$("rshot").onclick=()=>render(!C.photo&&$("make").value==="frames"?"frames":"shots",[shot()]);
$("rall").onclick=async()=>{
 const frames=!C.photo&&$("make").value==="frames";
 if(!C.photo&&!frames&&$("join").checked&&shots.length>1){if(copySound){say("Copied sound cannot be joined: choose another sound, or uncheck \"one film\".",6000);return}return render("film",shots)}
 for(const sphere of[false,true]){const l=shots.filter(s=>s.sphere===sphere);if(l.length)await render(frames?"frames":"shots",l)}};
$("rframe").onclick=()=>{
 const s=shot(),f=frameOf(T);if(f<frameOf(s.start)||f>=Math.round(s.end*C.fps)||cutAt(s,f)){say("The playhead is outside this shot, or in a cut.");return}
 video.pause();render("picture",[s],{frame:f})};
let polling,shownJobs="";
async function pollJobs(){
 clearTimeout(polling);let l;try{l=await api("/api/jobs")}catch{polling=setTimeout(pollJobs,5000);return}
 const live=l.some(j=>j.state==="waiting"||j.state==="running"),sig=JSON.stringify(l);
 if(sig!==shownJobs){shownJobs=sig;$("jobs").replaceChildren(...l.reverse().filter((j,i)=>i<2||j.state==="waiting"||j.state==="running").map(jobRow))}
 if(live)polling=setTimeout(pollJobs,1000)}
function jobRow(j){
 const e=el("div",{className:"job"}),cancel=()=>el("button",{textContent:"Cancel",onclick:async()=>{await api(`/api/jobs/${j.id}/cancel`,{}).catch(x=>say(x.message));pollJobs()}});
 if(j.state!=="done")e.append(el("b",{textContent:j.name}));
 if(j.state==="running"){
  const u=j.done/j.count,left=j.done>3&&j.seconds>3?`, about ${clock(j.seconds/j.done*(j.count-j.done))} left`:"",bar=el("i");bar.style.width=100*u+"%";
  e.append(el("div",{className:"row"},el("div",{className:"pbar"},bar,el("span",{textContent:j.done>=j.count?"finishing the file":j.done?`${Math.floor(100*u)}%, frame ${j.done} of ${j.count}${left}`:"starting"})),cancel()))}
 else if(j.state==="waiting")e.append(el("div",{className:"row"},el("span",{className:"dim fill",textContent:"waiting"}),cancel()));
 else if(j.state==="done"){
  const links=j.files.flatMap((f,k)=>[/\.(mp4|png|jpg)$/.test(f)?el("a",{textContent:"open "+f,href:`/api/file/${j.id}/${k}`,target:"_blank"}):el("span",{textContent:"folder "+f+" "}),...(j.sphere&&f.endsWith(".mp4")?[el("a",{textContent:"play as a sphere",title:"Drag to look around, wheel to zoom out to a small world",href:`/sphere/${j.id}/${k}/`,target:"_blank"})]:[])]);
  e.append(el("p",{title:j.name},...links,el("span",{className:"dim",title:"In "+j.folder,textContent:`done in ${clock(j.seconds)}`})));for(const n of j.notes)if(!n.includes("--accessory none"))e.append(el("p",{className:"dim",textContent:n}))}
 else{const[first,...rest]=j.error.split("\n"),p=j.state==="cancelled"?el("p",{textContent:"cancelled"}):rest.length?el("details",{},el("summary",{textContent:"failed: "+first,style:"color:inherit"}),el("p",{textContent:rest.join("\n")})):el("p",{textContent:"failed: "+first});p.style.color=j.state==="failed"?"var(--bad)":"var(--dim)";e.append(p)}
 return e}

// ---- everything on the page that follows the project
function refresh(){if(!C||!shots.length)return;buildShots();shotForm();if(!C.photo)buildCuts();refreshKeys();buildFlat();buildLook();buildFix();buildSizes();buildFilm();Sound.build();$("zshot").className=zoomShot?"on":"";$("zclip").className=zoomShot?"":"on";geometryFor(shot())}
function showTab(n){for(const t of document.querySelectorAll(".tab"))t.classList.toggle("on",t.id==="tab-"+n);for(const b of document.querySelectorAll("[data-tab]"))b.classList.toggle("on",b.dataset.tab===n);$("rmid").scrollTop=0;$("infobtn").setAttribute("aria-pressed",n==="info");if(n!=="info")store.set("tab",n);Sound.show()}
function buildEditor(){
 for(const b of document.querySelectorAll("[data-tab]"))b.onclick=()=>{showTab(b===$("infobtn")&&b.classList.contains("on")?store.get("tab")||"timeline":b.dataset.tab);if(C&&b.dataset.tab==="objects")Objects.load()};showTab(document.getElementById("tab-"+store.get("tab"))?store.get("tab"):"timeline");
 $("sease").append(...Object.entries(MOVES).map(([k,t])=>new Option(t,k)),new Option("mixed: set per keyframe below",""));$("sease").lastChild.disabled=true;
 const names={yaw:["Left / right","Degrees, more is to the right. In project files and on the command line: yaw"],pitch:["Up / down","Degrees, more is up. In project files and on the command line: pitch"],roll:["Roll","The camera turned to the left, in degrees (roll)"],fov:["Field of view","Degrees from top to bottom. In project files and on the command line: fov"],distance:["Distance","How far the camera stands behind the centre: more squeezes more of the world in (distance)"]};
 for(const n of TURNS)angleSet[n]=slider($("angles"),names[n][0],LIMITS[n],v=>setAngles({[n]:v}),names[n][1]);
 buildOneKey(names);
 $("flatbtns").append(...FLATS.map(([t,n])=>el("button",{textContent:t,title:n==="tunnel"?"In project files: view small-world, pitch 90":"In project files: view "+n,onclick:()=>{change(()=>{const s=shot(),m=flatOf(n);if(s.panini||s.sphere){s.panini=s.sphere=false}const v=viewAt(T),pitch=m.pitch||(Math.abs(v.pitch)>60?0:v.pitch);setAngles({pitch,fov:m.fov,distance:m.distance})});fitCanvas()}})));
 for(const[box,name,l]of[["autobtns","enhance",[["Off",""],["Natural","natural"],["Vivid","vivid"]]],["lookbtns","look",[["None",""],["HDR","hdr"],["Black and white","bw"]]]])for(const[t,k]of l){const b=el("button",{textContent:t,onclick:()=>change(()=>setOpt(shot(),name,k))});b.dataset.look=k;$(box).append(b)}
 lookSet=slider($("lookstrength"),"Strength",[0,100,1],v=>setOpt(shot(),"look-strength",v),"Of the look",()=>setOpt(shot(),"look-strength",100));
 strengthSet=slider($("strength"),"Strength",[0,100,1],v=>setOpt(shot(),"enhance-strength",v),"Of enhance",()=>setOpt(shot(),"enhance-strength",100));
 const shown=k=>({blackpoint:"Black point"})[k]||k[0].toUpperCase()+k.slice(1);
 for(const k of L.sliders)colourSet[k]=slider($("sliders"),shown(k),[k==="definition"?0:-100,100,1],v=>setOpt(shot(),k,v),k==="definition"?"Local contrast":"",()=>setOpt(shot(),k,0)),colourRow[k]=$("sliders").lastChild;
 defringeSet=slider($("defringes"),"Strength",[1,100,1],v=>setOpt(shot(),"defringe",v),"50 is the usual one",()=>setOpt(shot(),"defringe",50));
 defogSet=slider($("defogs"),"Lens fog",[0,100,1],v=>setOpt(shot(),"defog",v),"Takes off the grey veil of a fogged or smeared lens: a milky patch that stays put while the camera moves. Try 100 and compare, take less if shaded ground gets too dark. Not a default: a clear lens can be taken for a fogged one. In project files: defog",()=>setOpt(shot(),"defog",0));
 $("lookall").onclick=forAll([...L.sliders,"enhance","enhance-strength","look","look-strength","sdk-colorplus"],"colours");$("fixall").onclick=forAll(["stitch","accessory","fusion","flowstate","direction-lock","denoise","defringe","defog","deflicker","sdk-deflicker","sdk-defringe","cooling-shell"],"corrections");Sound.start();
 $("preset").append(...L.presets.map(p=>new Option("speed: "+p,p)));for(const o of document.querySelectorAll(".nosdk"))o.hidden=L.sdk;
 $("stitch").querySelector("[value=sdk-ai]").disabled=!L.sdk;$("stitch").querySelector("[value=parallax]").disabled=!L.parallax;
 const q=store.get("pq");if(q&&[...$("pq").options].some(o=>o.value===q))$("pq").value=q;$("pq").onchange=()=>{store.set("pq",$("pq").value);failed={sig:""}};
 if(!gl)say("This browser has no WebGL 2, so there is no picture. Renders still work.",1e8);draw()}
$("play").onclick=play;$("back").onclick=()=>{video.pause();seek(T-1/C.fps)};$("fwd").onclick=()=>{video.pause();seek(T+1/C.fps)};$("pk").onclick=()=>stepKey(-1);$("nk").onclick=()=>stepKey(1);$("addk").onclick=addKey;
addEventListener("keydown",e=>{
 if(document.querySelector("dialog[open]"))return;
 if(!C||$("app").hidden)return;const t=e.target,typing=t.tagName==="SELECT"||t.tagName==="INPUT"&&!["range","checkbox"].includes(t.type),k=e.key.toLowerCase();
 if(e.ctrlKey||e.metaKey){if(k==="s"){e.preventDefault();$("save").click()}else if(k==="z"&&!typing){e.preventDefault();e.shiftKey?doRedo():doUndo()}return}
 if(typing||e.altKey)return;
 if(k==="l")setFree(!free);else if(k==="b"){if(!e.repeat)$("ba").click()}else if(C.photo)return;
 else if(k===" "){if(t.tagName!=="SUMMARY"){e.preventDefault();if(!e.repeat)play()}}
 else if(k==="arrowleft"||k==="arrowright"){if(t.type==="range")return;e.preventDefault();video.pause();seek(T+(k==="arrowleft"?-1:1)*(e.shiftKey?1:1/C.fps))}
 else if(k==="escape"){if($("menu").open)$("menu").open=false;else if(Objects.marking)Objects.endMarking();else if(selK>=0){selK=-1;refreshKeys()}}
 else if(k==="[")stepKey(-1);else if(k==="]")stepKey(1);else if(k==="k")addKey();else if(k==="i")setMark(0);else if(k==="o")setMark(1);else if(k==="x")cutOut();
 else if(k==="delete"||k==="backspace"){const i=selK>=0?selK:keyAt(T,false);if(i>=0)removeKey(i)}});
addEventListener("keyup",e=>{if(e.key===" "&&e.target.tagName==="BUTTON"&&C&&!C.photo)e.preventDefault()});
addEventListener("pointerdown",e=>{if($("menu").open&&!$("menu").contains(e.target))$("menu").open=false});$("allkeys").ontoggle=thumbList;
