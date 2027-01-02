"use strict";
// The room takes its tint from the clip: the hue of the sky overhead, and for what is pressed the strongest other hue near the horizon. Taken from a small picture
// of the whole sphere that the server makes with the card's. The page with all clips keeps the light of the clip last seen, and takes that of the one pointed at. Under Color & effects (style.css) it is neutral
function lightOf(image){
 const c=el("canvas",{width:96,height:48}),g=c.getContext("2d",{willReadFrequently:true});g.drawImage(image,0,0,96,48);const d=g.getImageData(0,0,96,48).data,hue=e=>(Math.atan2(e[2],e[1])/RAD+360)%360;
 const bins=(from,to)=>{                                 // 24 hues in oklab, each with its chroma summed up
  const b=Array.from({length:24},()=>[0,0,0]);
  for(let i=4*96*from;i<4*96*to;i+=4){
   const[r,G,B]=[0,1,2].map(k=>(d[i+k]/255)**2.2),l=Math.cbrt(.4122*r+.5363*G+.0515*B),m=Math.cbrt(.2119*r+.6807*G+.1074*B),s=Math.cbrt(.0883*r+.2817*G+.63*B),p=1.978*l-2.4286*m+.4506*s,q=.0259*l+.7828*m-.8087*s,e=b[Math.floor((Math.atan2(q,p)/RAD+360)%360/15)%24];
   e[0]+=Math.hypot(p,q);e[1]+=p;e[2]+=q}
  return b};
 const top=hue(bins(3,14).sort((a,b)=>b[0]-a[0])[0]),sky=top>190&&top<330?top:250,far=h=>Math.abs((h-sky+540)%360-180),weight=e=>e[0]*(far(hue(e))>70?1:.12),rim=bins(17,30).filter(e=>e[0]>0).sort((a,b)=>weight(b)-weight(a))[0];
 return[sky,rim?hue(rim):(sky+165)%360]}
const shade={};                                          // the same colours for what is drawn on a canvas
function shades(h,a){Object.assign(shade,{ink:`oklch(.96 .008 ${h})`,acc:`oklch(.84 .1 ${a})`,cut:"#ff6a5c",wave:`oklch(.72 .07 ${a})`,ground:()=>getComputedStyle(document.body).backgroundColor})}
shades(250,55);
function tint(image){
 const r=document.documentElement.style;if(!image){r.removeProperty("--h");r.removeProperty("--ha");shades(250,55);return}
 const[h,a]=lightOf(image);r.setProperty("--h",Math.round(h));r.setProperty("--ha",Math.round(a));shades(Math.round(h),Math.round(a))}
