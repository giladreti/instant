"use strict";
// The clips of the folder as cards, and which of the two pages is open: the address ends in #N for clip N.
const cards=new Map(),ticked=new Set();
// pictures are only loaded for cards that are in sight, or nearly
const eye=new IntersectionObserver(l=>{for(const e of l)if(e.isIntersecting){e.target.near=true;e.target.paint();if(e.target.painted&&e.target.round)eye.unobserve(e.target)}},{rootMargin:"300px"});
function card(c){
 const strip=el("div",{className:"strip"}),world=el("div",{className:"world"}),none=el("div",{className:"none"}),bar=el("i"),pic=el("div",{className:"pic"},el("div",{className:"seen"},strip,world,el("span",{className:"pos"},bar)),none);
 const name=el("b"),line=el("small"),tags=el("span",{className:"tags"}),open=el("button",{className:"open",onclick:()=>{fly(b);location.hash="#"+c.id}},pic,el("div",{className:"meta"},name," ",tags,line));
 const sheet=iconButton("sheet","Contact sheet: "+c.name,()=>showSheet(c.id,b.clip.name),{className:"sheetbtn",title:"Contact sheet: all of it in one picture"});
 const tick=el("input",{type:"checkbox",onchange:()=>{tick.checked?ticked.add(c.id):ticked.delete(c.id);showPicked()}}),star=el("button",{className:"star",innerHTML:icon("star"),onclick:async()=>{
  const on=!b.clip.favourite;b.clip.favourite=on;b.fill(b.clip);try{await api("/api/favourite/"+c.id,{on})}catch(e){b.clip.favourite=!on;b.fill(b.clip);$("count").textContent=e.message;return}if($("stars").classList.contains("on"))showCards()}});
 const b=el("div",{className:"card"},open,el("label",{className:"tick",title:"Tick to render its projects together with others"},tick),sheet,star),at=k=>strip.style.backgroundPosition=100*k/(L.thumbs-1)+"% 0";
 b.dataset.id=c.id;
 // the mouse across the picture runs through the clip, or looks round a photo
 open.onmousemove=e=>{const r=strip.parentNode.getBoundingClientRect(),u=clamp((e.clientX-r.left)/r.width,0,.999);at(Math.floor(u*L.thumbs));bar.style.width=100*u+"%"};
 open.onmouseleave=()=>{at(b.clip.photo?0:2);bar.style.width="0"};
 // the keyboard has no place across the picture: it runs by itself
 let run;open.onfocus=()=>{if(!open.matches(":focus-visible")||matchMedia("(prefers-reduced-motion:reduce)").matches)return;let k=b.clip.photo?0:2;clearInterval(run);run=setInterval(()=>at(k=(k+1)%L.thumbs),700)};
 open.onblur=()=>{clearInterval(run);at(b.clip.photo?0:2)};
 b.paint=()=>{if(b.near&&!b.round&&b.clip.planet){b.round=true;const img=new Image();img.onload=()=>{world.style.backgroundImage=`url(${img.src})`;b.classList.add("planet")};img.src=`/api/planet/${c.id}`}
  if(b.near&&!b.painted&&b.clip.strip){b.painted=true;strip.style.backgroundImage=`url(/api/strip/${c.id})`;at(b.clip.photo?0:2)}};
 b.fill=c=>{
  b.clip=c;const day=/^(long|short)$/.test($("sort").value)&&c.date?c.date+" ":"";
  const tag=(t,k,title="")=>el("span",{className:"tag "+(k||""),textContent:t,title}),p=c.projects,n=p.length===1&&p[0].shots;
  line.parentNode.title=c.error||[c.name,c.camera,megabytes(c.mb)].filter(Boolean).join(", ");open.setAttribute("aria-label",["Open "+c.name,c.time&&day+c.time.slice(0,5),c.photo?"photo":c.seconds&&clock(c.seconds),c.camera,c.error&&"cannot be read",p.length&&plural(p.length,"project"),unsaved(c)&&"unsaved changes"].filter(Boolean).join(", "));name.textContent=c.time?day+c.time.slice(0,5):c.name;
  line.textContent=[c.time?c.name:"",c.camera].filter(Boolean).join(", ");
  b.paint();none.textContent=c.error?"no picture":c.bad?"no pictures: "+c.bad:c.strip?"":"making pictures …";none.hidden=!none.textContent;
  tags.replaceChildren(...[c.photo?"photo":c.seconds?clock(c.seconds):"",c.error&&tag("cannot be read","bad"),p.length&&tag(plural(p.length,"project"),"plan",n?plural(n,c.photo?"picture":"shot"):""),unsaved(c)&&tag("unsaved changes","warn")].filter(Boolean).flatMap((x,i)=>i?[" · ",x]:[x]));
  tick.checked=ticked.has(c.id);tick.setAttribute("aria-label","Tick "+c.name);b.classList.toggle("ticked",tick.checked);
  star.className="star"+(c.favourite?" on":"");star.title=c.favourite?"A favourite: click to take the star away":"Make it a favourite";star.setAttribute("aria-label","Favourite: "+c.name);star.setAttribute("aria-pressed",!!c.favourite);
  b.classList.toggle("now",!!C&&C.id===c.id)};
 return b}
// the room takes the light of the clip that is pointed at
let glow;$("days").addEventListener("pointerover",e=>{const k=e.target.closest(".card");if(!k||k.contains(e.relatedTarget))return;clearTimeout(glow);const c=cards.get(+k.dataset.id).clip;if(c.planet)glow=setTimeout(()=>{const i=new Image();i.onload=()=>{if(!$("clips").hidden&&k.matches(":hover"))tint(i)};i.src="/api/around/"+c.id},250)});
// the chosen one grows into the picture of the editor
function fly(b){
 const strip=b.querySelector(".strip"),r=strip.parentNode.getBoundingClientRect();if(!b.clip.planet||matchMedia("(prefers-reduced-motion:reduce)").matches)return;
 const f=el("div",{id:"fly"});Object.assign(f.style,{left:r.x+"px",top:r.y+"px",width:r.width+"px",height:r.height+"px",backgroundImage:strip.style.backgroundImage,backgroundSize:"600% 100%",backgroundPosition:strip.style.backgroundPosition});document.body.append(f);
 requestAnimationFrame(()=>requestAnimationFrame(()=>{const s=$("stage").getBoundingClientRect(),h=Math.min(s.height,s.width*9/16),w=h*16/9;if(!s.width){f.remove();return}Object.assign(f.style,{left:s.x+(s.width-w)/2+"px",top:s.y+(s.height-h)/2+"px",width:w+"px",height:h+"px",opacity:0})}));setTimeout(()=>f.remove(),900)}
const plural=(n,one,many=one+"s")=>`${n} ${n===1?one:many}`;
let shownCards=[],layout="";
function showCards(){
 const q=$("filter").value.trim().toLowerCase(),stars=$("stars").classList.contains("on"),sort=$("sort").value,byTime=sort==="old"||sort==="new",turn=sort==="new"||sort==="long"?-1:1;
 const all=L.clips.filter(c=>(!stars||c.favourite)&&(!q||[c.name,c.folder,c.date,c.time,c.camera,c.photo?"photo":"clip video"].join(" ").toLowerCase().includes(q))),list=shownCards=all.filter(c=>!c.error),broken=all.filter(c=>c.error);
 const photos=list.filter(c=>c.photo).length,when=c=>(c.date||"9")+(c.time||"")+c.name,text=(a,b)=>a<b?-1:a>b?1:0;
 $("count").textContent=`${plural(list.length-photos,"clip")}, ${plural(photos,"photo")}`+(all.length<L.clips.length?` of ${L.clips.length} files`:"");
 // what has no date or length yet, or none at all, stays at the end
 list.sort((a,b)=>byTime?!a.date-!b.date||turn*text(when(a),when(b)):!a.seconds-!b.seconds||turn*((a.seconds||0)-(b.seconds||0))||text(when(a),when(b)));
 const parts=new Map();
 for(const c of[...list,...broken])if(!cards.has(c.id)){cards.set(c.id,card(c));eye.observe(cards.get(c.id))}
 for(const c of broken)cards.get(c.id).fill(c);
 for(const c of list){
  const head=byTime?c.date||"Reading …":c.seconds?"Clips by length":c.photo?"Photos":"Reading …";if(!parts.has(head))parts.set(head,[]);
  cards.get(c.id).fill(c);parts.get(head).push(c.id)}
 const years=new Set(list.map(c=>(c.date||"").slice(0,4))).size>1,now=JSON.stringify([[...parts],years,broken.map(c=>c.id)]);if(now!==layout||!all.length){layout=now;                        // otherwise the page would lose its focus while cards fill
  $("days").replaceChildren(...all.length?[...parts].flatMap(([d,l])=>[el("h2",{textContent:/^\d/.test(d)?new Date(d+"T12:00").toLocaleDateString("en-GB",{weekday:"long",day:"numeric",month:"long",...(years?{year:"numeric"}:{})}).replace(",",""):d,title:/^\d/.test(d)?d:""}),el("div",{className:"grid"},...l.map(i=>cards.get(i)))]).concat(broken.length?[brokenBox(broken)]:[]):[el("p",{className:"dim",textContent:stars&&!q&&!L.clips.some(c=>c.favourite)?"No favourites yet: click the star of a card.":"No clip matches."})])}
 showPicked()}
let brokenOpen=false;
function brokenBox(l){                                   // such as the camera's own small pictures in its folder MISC
 const d=el("details",{open:brokenOpen,ontoggle:()=>brokenOpen=d.open},el("summary",{textContent:`${plural(l.length,"file")} that cannot be read`}),el("div",{className:"grid"},...l.map(c=>cards.get(c.id))));return d}
$("stars").onclick=()=>{const on=$("stars").classList.toggle("on");$("stars").setAttribute("aria-pressed",on);showCards()};
$("sort").value=store.get("sort")||"old";if(!$("sort").value)$("sort").value="old";$("sort").onchange=()=>{store.set("sort",$("sort").value);showCards()};
function cardSize(k){$("days").style.setProperty("--card",({s:160,l:320}[k]||220)+"px");for(const b of $("sizes").children)b.classList.toggle("on",b.dataset.size===k);store.set("cards",k)}
for(const b of $("sizes").children)b.onclick=()=>cardSize(b.dataset.size);cardSize(["s","l"].includes(store.get("cards"))?store.get("cards"):"m");

// a card that gets the focus must not lie under the bars
const clear=()=>document.documentElement.style.scrollPadding=`70px 0 ${$("foot").offsetHeight+10}px`;

// ---- the projects of several clips, one after another
function showPicked(){
 const list=L.clips.filter(c=>ticked.has(c.id)),none=list.filter(c=>!c.projects.length),n=list.reduce((n,c)=>n+c.projects.length,0),names=l=>l.slice(0,4).map(c=>c.name).join(", ")+(l.length>4?` and ${l.length-4} more`:"");
 for(const b of cards.values())b.classList.toggle("ticked",ticked.has(+b.dataset.id));
 $("pick").hidden=!list.length;$("foot").hidden=!list.length&&$("batch").hidden;const away=list.filter(c=>!shownCards.includes(c)).length;
 $("picked").textContent=`${list.length} ticked`+(away?`, ${away} of them not shown`:"");$("renderall").textContent=n?`Render ${plural(n,"project")}`:"Render projects";$("renderall").disabled=!n;
 const open=list.filter(c=>unsaved(c)&&c.projects.length);
 $("picknote").textContent=[none.length&&(n?`Without a project, so left out: ${names(none)}.`:"None of them has a project yet: open a clip and save one."),open.length&&`Only what is saved is rendered: ${names(open)} ${open.length===1?"has":"have"} unsaved changes.`].filter(Boolean).join(" ");clear()}
$("untick").onclick=()=>{ticked.clear();showCards()};
$("tickall").onclick=()=>{for(const c of shownCards)ticked.add(c.id);showCards()};$("tickplans").onclick=()=>{for(const c of shownCards)if(c.projects.length)ticked.add(c.id);showCards()};
const answer=text=>new Promise(done=>{const d=$("ask");$("asktext").textContent=text;for(const b of d.querySelectorAll("button"))b.onclick=()=>d.close(b.value);d.returnValue="";d.onclose=()=>done(d.returnValue);d.showModal()});
$("renderall").onclick=async()=>{
 const o={clips:shownOrder(),join:$("joinall").checked};$("renderall").disabled=true;
 try{
  let r=await api("/api/batch",o);
  if(r.ask){const how=await answer(`Rendered before: ${r.ask.join(", ")}.\n\nNothing is replaced. Rendered again, the new files get a number and lie beside the old ones.`);if(!how)return;r=await api("/api/batch",{...o,earlier:how})}
  store.set("batch",null);ticked.clear();showCards();pollBatch()}catch(e){$("picknote").textContent=e.message}finally{$("renderall").disabled=false}};
const shownOrder=()=>[...shownCards,...L.clips.filter(c=>!shownCards.includes(c))].filter(c=>ticked.has(c.id)).map(c=>c.id);
let batching,shownBatch="";
async function pollBatch(){
 clearTimeout(batching);if($("clips").hidden)return;let rows;try{rows=await api("/api/batch")}catch{batching=setTimeout(pollBatch,4000);return}
 const jobs=rows.flatMap(r=>r.jobs),is=s=>jobs.filter(j=>j.state===s).length,left=is("waiting")+is("running"),made=is("done"),bad=is("failed")+rows.filter(r=>r.failed).length,out=rows.filter(r=>r.skipped).length,id=JSON.stringify(rows.map(r=>[r.id,r.project,r.jobs.map(j=>j.id)]));
 $("batch").hidden=!rows.length||!left&&store.get("batch")===id;$("foot").hidden=$("batch").hidden&&$("pick").hidden;
 $("batchsum").textContent=(left?`Rendering ${Math.min(jobs.length-left+1,jobs.length)} of ${jobs.length}`:"Finished")+": "+[plural(made,"render")+" made",bad&&bad+" failed",is("cancelled")&&is("cancelled")+" cancelled",out&&out+" left out"].filter(Boolean).join(", ");
 $("batchstop").hidden=!left;$("batchclose").hidden=!!left;$("batchclose").onclick=()=>{store.set("batch",id);pollBatch()};
 const now=JSON.stringify(rows);if(now!==shownBatch){shownBatch=now;const top=$("batchrows").scrollTop;
  $("batchrows").replaceChildren(...rows.map(r=>{
   const p=(t,c)=>el("p",{textContent:t,className:"dim",style:c?`color:var(${c})`:""}),say=r.failed?[p("failed: "+r.failed,"--bad")]:r.skipped?[p("left out: "+r.skipped)]:[];
   return el("div",{className:"plan-row"},el("div",{},el("b",{textContent:r.project||"no project"}),el("small",{textContent:r.clip})),el("div",{},...say,...(r.note?[p(r.note)]:[]),...r.jobs.map(j=>jobRow({...j,name:r.jobs.length>1?j.name.slice(j.name.indexOf(": ")+2):""}))))}));$("batchrows").scrollTop=top}
 clear();
 if(left)batching=setTimeout(pollBatch,1000)}
$("batchstop").onclick=async()=>{await api("/api/batch/cancel",{}).catch(e=>$("batchsum").textContent=e.message);pollBatch()};
let again,asked="";const unmade=c=>!c.strip||c.planet===undefined;
function wantPictures(){                                  // what is in sight and has none yet is made first
 const l=[...cards.values()].filter(b=>unmade(b.clip)&&!b.clip.bad&&!b.clip.error).map(b=>[b.getBoundingClientRect(),b]).filter(([r])=>r.width&&r.bottom>0&&r.top<innerHeight).sort((a,b)=>a[0].top-b[0].top||a[0].left-b[0].left).map(([,b])=>b.clip.id),now=JSON.stringify(l);
 if(l.length&&now!==asked){asked=now;api("/api/want",{clips:l}).catch(()=>{})}}

async function readFolder(){
 clearTimeout(again);
 try{L=await api("/api/clips")}catch(e){$("count").textContent=e.message;again=setTimeout(readFolder,3000);return}
 if($("clips").hidden)return;
 showCards();wantPictures();if(L.clips.some(c=>!c.error&&!c.bad&&unmade(c)))again=setTimeout(readFolder,1200)}
$("filter").oninput=showCards;
async function route(){
 const n=/^#(\d+)$/.exec(location.hash);
 if(!n&&L.one){location.replace("#0");return}
 leave();$("clips").hidden=!!n;$("app").hidden=!n;
 if(n)await openClip(+n[1]);else{document.title="instant";document.body.classList.remove("is-photo");await readFolder();pollBatch()}}
$("lib").onclick=()=>{location.hash=""};
(async()=>{
 try{L=await api("/api/clips")}catch(e){$("clips").hidden=false;$("count").textContent=e.message;return}
 $("where").textContent=L.folder;document.querySelector("h1").title=L.folder;$("lib").hidden=L.one;
 buildEditor();addEventListener("hashchange",route);route()})();
