"use strict";
const $=id=>document.getElementById(id),clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const el=(tag,props={},...kids)=>{const e=Object.assign(document.createElement(tag),props);e.append(...kids);return e};
const store={get(k){try{return localStorage.getItem("instant."+k)}catch{return null}},set(k,v){try{v===null?localStorage.removeItem("instant."+k):localStorage.setItem("instant."+k,v)}catch{}}};
async function api(path,body){
 let r;
 try{r=await fetch(path,body===undefined?{}:{method:"POST",headers:{"X-Insv":"1"},body:JSON.stringify(body)})}catch{throw new Error("The server does not answer. Is instant web still running?")}
 const j=await r.json().catch(()=>({error:"bad answer from the server"}));
 if(!r.ok){const e=new Error(j.error);e.status=r.status;throw e}return j}
const clock=s=>{s=Math.max(0,Math.round(s));const h=Math.floor(s/3600),m=Math.floor(s/60)%60;return(h?h+":"+String(m).padStart(2,"0"):m)+":"+String(s%60).padStart(2,"0")};
const megabytes=mb=>mb>=1000?(mb/1000).toFixed(1)+" GB":Math.round(mb)+" MB";
function say(text,ms=3500){const m=$("msg");m.textContent=text;m.hidden=!text;m.classList.toggle("middle",ms>1e7);clearTimeout(say.t);if(text&&ms<1e7)say.t=setTimeout(()=>m.hidden=true,ms)}
let L=null;                              // what /api/clips says: the clips and what the server can do
// the contact sheet: the server draws it once
async function showSheet(id,name){
 const d=$("sheet"),pic=$("sheetpic"),mine=()=>d.open&&d.dataset.id===String(id);d.dataset.id=id;$("sheetname").textContent=name;$("sheetnote").textContent="Drawing the sheet …";pic.hidden=$("sheetsave").hidden=true;if(!d.open)d.showModal();
 try{const r=await fetch("/api/sheet/"+id);if(!r.ok)throw new Error((await r.json()).error);const url=URL.createObjectURL(await r.blob());if(!mine()){URL.revokeObjectURL(url);return}
  if(pic.src)URL.revokeObjectURL(pic.src);pic.src=$("sheetsave").href=url;$("sheetsave").download=name.replace(/\.\w+$/,"")+" sheet.jpg";pic.hidden=$("sheetsave").hidden=false;$("sheetnote").textContent="Seconds at the left, directions at the top, as in keyframes. Quick and rough: not to judge sharpness or the seam by."
 }catch(e){if(mine())$("sheetnote").textContent=e.message}}
$("sheetclose").onclick=()=>$("sheet").close();

// a tooltip in the page's own look, for the mouse and the keyboard. The words stay in title, which is lent out while it is shown, so that the browser does not show its own
const tip=el("div",{id:"tip"});tip.setAttribute("aria-hidden","true");document.body.append(tip);
let tipped=null,tipTimer;
function tipOff(){clearTimeout(tipTimer);tip.classList.remove("on");if(tipped){if(!tipped.title)tipped.title=tipped.words;tipped=null}}
function hint(e,text){if((e===tipped&&!e.title?e.words:e.title)===text)return;if(e===tipped)tipOff();e.title=text}        // for a canvas, which says different things in different places
let pointer=[0,0];
function tipFor(e){
 const b=e.target.closest?.("[title],#tip");if(b&&b===tipped)return;tipOff();if(!b||!b.title||b.closest("dialog"))return;tipped=b;b.words=b.title;b.title="";
 tipTimer=setTimeout(()=>{let r=b.getBoundingClientRect();if(b.matches("canvas")&&b.matches(":hover"))r=new DOMRect(pointer[0],pointer[1]-8,1,16);if(!r.width||!b.isConnected)return;tip.textContent=b.title||b.words;tip.style.left=tip.style.top="0";const w=tip.offsetWidth,h=tip.offsetHeight,up=r.top>h+12;tip.style.left=clamp(r.left+r.width/2-w/2,8,innerWidth-w-8)+"px";tip.style.top=(up?r.top-h-8:r.bottom+8)+"px";tip.classList.add("on")},350)}
addEventListener("pointerover",e=>{if(tipped&&tipped.contains(e.target))return;tipFor(e)});addEventListener("pointermove",e=>{pointer=[e.clientX,e.clientY];if(e.target.matches?.("canvas")&&!e.buttons&&!tipped&&e.target.title)tipFor(e)});addEventListener("focusin",e=>{if(e.target.matches(":focus-visible"))tipFor(e)});for(const n of["focusout","pointerdown","keydown","scroll"])addEventListener(n,tipOff,true);
