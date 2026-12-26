"use strict";
// The clips of the folder as cards, and which of the two pages is open: the address ends in #N for clip N.
const cards=new Map();
function card(c){
 const strip=el("div",{className:"strip"}),none=el("div",{className:"none"}),len=el("span",{className:"len"}),pos=el("span",{className:"pos"}),pic=el("div",{className:"pic"},strip,none,len,pos);
 const name=el("b"),line=el("small"),tags=el("div",{className:"tags"}),b=el("button",{className:"card"},pic,el("div",{className:"meta"},name,line,tags));
 const at=k=>strip.style.backgroundPosition=100*k/(L.thumbs-1)+"% 0";
 b.dataset.id=c.id;b.onclick=()=>{location.hash="#"+c.id};
 // the mouse across the picture runs through the clip, or looks round a photo
 b.onmousemove=e=>{const r=pic.getBoundingClientRect(),u=clamp((e.clientX-r.left)/r.width,0,.999);at(Math.floor(u*L.thumbs));pos.style.width=100*u+"%"};
 b.onmouseleave=()=>{at(b.photo?0:2);pos.style.width="0"};
 b.fill=c=>{
  b.photo=c.photo;b.title=c.name;name.textContent=c.time?c.time.slice(0,5)+(c.photo?" photo":""):c.name;
  line.textContent=[c.time?c.name:"",c.camera,c.error?"":megabytes(c.mb)].filter(Boolean).join(", ");len.textContent=c.photo?"photo":c.seconds?clock(c.seconds):"";len.hidden=!len.textContent;
  if(c.strip&&!strip.style.backgroundImage){strip.style.backgroundImage=`url(/api/strip/${c.id})`;at(c.photo?0:2)}
  none.textContent=c.error?"no picture":c.bad?"no pictures: "+c.bad:c.strip?"":"making pictures …";none.hidden=!none.textContent;
  const tag=(t,k)=>el("span",{className:"tag "+(k||""),textContent:t}),n=c.project&&c.project.shots;
  tags.replaceChildren(...[c.error&&tag("cannot be read","bad"),unsaved(c)&&tag("unsaved changes","warn"),c.project&&tag(`project: ${n} ${c.photo?"picture":"shot"}${n===1?"":"s"}`,"plan")].filter(Boolean));
  if(c.error)b.title=c.error;b.classList.toggle("now",!!C&&C.id===c.id)};
 return b}
function showCards(){
 const q=$("filter").value.trim().toLowerCase(),list=L.clips.filter(c=>!q||[c.name,c.folder,c.date,c.time,c.camera,c.photo?"photo":"clip video"].join(" ").toLowerCase().includes(q));
 const photos=list.filter(c=>c.photo).length;
 $("count").textContent=`${list.length-photos} clip${list.length-photos===1?"":"s"}, ${photos} photo${photos===1?"":"s"}`+(list.length<L.clips.length?` of ${L.clips.length}`:"");
 const days=new Map();
 for(const c of[...list].sort((a,b)=>(a.date||"9")+(a.time||"")+a.name<(b.date||"9")+(b.time||"")+b.name?-1:1)){
  const day=c.error?"Not readable":c.date||"Reading …";if(!days.has(day))days.set(day,[]);
  if(!cards.has(c.id))cards.set(c.id,card(c));
  const b=cards.get(c.id);b.fill(c);days.get(day).push(b)}
 $("days").replaceChildren(...list.length?[...days].flatMap(([d,b])=>[el("h2",{textContent:d}),el("div",{className:"grid"},...b)]):[el("p",{className:"dim",textContent:"No clip matches."})])}
let again;
async function readFolder(){
 clearTimeout(again);
 try{L=await api("/api/clips")}catch(e){$("count").textContent=e.message;again=setTimeout(readFolder,3000);return}
 if($("clips").hidden)return;
 showCards();if(L.clips.some(c=>!c.error&&!c.strip&&!c.bad))again=setTimeout(readFolder,1200)}
$("filter").oninput=showCards;
async function route(){
 const n=/^#(\d+)$/.exec(location.hash);
 if(!n&&L.one){location.replace("#0");return}
 leave();$("clips").hidden=!!n;$("app").hidden=!n;
 if(n)await openClip(+n[1]);else{document.title="insv";document.body.classList.remove("is-photo");await readFolder()}}
$("lib").onclick=()=>{location.hash=""};
(async()=>{
 try{L=await api("/api/clips")}catch(e){$("clips").hidden=false;$("count").textContent=e.message;return}
 $("where").textContent=L.folder;$("lib").hidden=L.one;
 buildEditor();addEventListener("hashchange",route);route()})();
