"use strict";
const $=id=>document.getElementById(id),clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const el=(tag,props={},...kids)=>{const e=Object.assign(document.createElement(tag),props);e.append(...kids);return e};
const store={get(k){try{return localStorage.getItem("insv."+k)}catch{return null}},set(k,v){try{v===null?localStorage.removeItem("insv."+k):localStorage.setItem("insv."+k,v)}catch{}}};
async function api(path,body){
 let r;
 try{r=await fetch(path,body===undefined?{}:{method:"POST",headers:{"X-Insv":"1"},body:JSON.stringify(body)})}catch{throw new Error("The server does not answer. Is insv web still running?")}
 const j=await r.json().catch(()=>({error:"bad answer from the server"}));
 if(!r.ok){const e=new Error(j.error);e.status=r.status;throw e}return j}
const clock=s=>{s=Math.max(0,Math.round(s));const h=Math.floor(s/3600),m=Math.floor(s/60)%60;return(h?h+":"+String(m).padStart(2,"0"):m)+":"+String(s%60).padStart(2,"0")};
const megabytes=mb=>mb>=1000?(mb/1000).toFixed(1)+" GB":Math.round(mb)+" MB";
function say(text,ms=3500){const m=$("msg");m.textContent=text;m.hidden=!text;m.classList.toggle("middle",ms>1e7);clearTimeout(say.t);if(text&&ms<1e7)say.t=setTimeout(()=>m.hidden=true,ms)}
let L=null;                              // what /api/clips says: the clips and what the server can do
