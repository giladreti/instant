"use strict";
// Plays voices, wind and the rest of the clip's own sound, each at a level that can change at any moment, in time with the picture. sound.js sends the pieces of 5 s and says where the picture is.
// Samples go out as they are, one after the other. Where the sound gets away from the picture, by a speed, a cut or a slow clock, it jumps to where it should be, to the place nearby that fits best, and
// fades over within 10 ms. So speeds keep their pitch, as in a render.
const RATE=48000,STEP=5*RATE,FADE=480,NEAR=480,THIN=4;
class Parts extends AudioWorkletProcessor{
 constructor(){
  super();this.pieces=new Map();this.gain=[0,0,0];this.levels=[0,0,0];this.pos=this.old=0;this.left=0;this.loud=0;this.clock=null;this.a=[new Float32Array(FADE*3),new Float32Array(FADE*3)];
  this.port.onmessage=({data:m})=>{
   if(m.piece!==undefined)this.pieces.set(m.piece,{data:m.data,wide:m.data.length/STEP/3});
   if(m.drop)for(const k of m.drop)this.pieces.delete(k);
   if(m.levels)this.levels=m.levels;if(m.clock!==undefined)this.clock=m.clock}}
 has(pos){return this.pieces.has(Math.floor(pos/STEP))}
 read(pos,n,out){                                          // n samples of the three at their levels, which take 10 ms to change
  const g=this.gain,step=this.levels.map((v,i)=>Math.max(-2/FADE,Math.min(2/FADE,(v-g[i])/n)));let k=NaN,p=null;
  for(let i=0;i<n;i++){
   const at=pos+i,q=Math.floor(at/STEP);if(q!==k){k=q;p=this.pieces.get(k)}
   if(!p){out[0][i]=out[1][i]=0;continue}
   const d=p.data,j=at-k*STEP,s=STEP*p.wide,a=g[0]+step[0]*i,b=g[1]+step[1]*i,c=g[2]+step[2]*i;
   out[0][i]=a*d[j]+b*d[s+j]+c*d[2*s+j];out[1][i]=p.wide===1?out[0][i]:a*d[STEP+j]+b*d[s+STEP+j]+c*d[2*s+STEP+j]}
  return step}
 thin(pos,n){                                              // every 4th sample in mono, to compare by
  const out=new Float32Array(n),g=this.gain;for(let i=0;i<n;i++){const at=pos+i*THIN,k=Math.floor(at/STEP),p=this.pieces.get(k);if(p){const j=at-k*STEP,s=STEP*p.wide;out[i]=g[0]*p.data[j]+g[1]*p.data[s+j]+g[2]*p.data[2*s+j]}}return out}
 fits(want){                                               // the place within 10 ms of `want` that goes on most like the sound goes on now
  const n=FADE/THIN,m=2*NEAR/THIN,x=this.thin(this.pos,n),y=this.thin(want-NEAR,n+m);let best=-Infinity,at=m/2,power=1e-9;for(let i=0;i<n;i++)power+=y[i]*y[i];
  for(let d=0;d<=m;d++){let s=0;for(let i=0;i<n;i++)s+=x[i]*y[d+i];s/=Math.sqrt(power);if(s>best+1e-9){best=s;at=d}if(d<m)power=Math.max(1e-9,power+y[d+n]*y[d+n]-y[d]*y[d])}
  return want-NEAR+at*THIN}
 process(_,[out]){
  const n=out[0].length,c=this.clock;if(out.length<2)return true;
  const want=c?Math.round((c.pos+(currentTime-c.at)*c.speed)*RATE):0,slack=.02*RATE*Math.max(1,c?c.speed:1),on=!!c&&this.has(want)&&this.has(want+slack);
  if(on&&!this.loud){this.pos=want;this.left=0;this.gain=[...this.levels]}
  else if(on&&!this.left&&Math.abs(this.pos-want)>slack){
   const v=c.speed,to=Math.round(want+(v>1.001?slack*.9:v<.999?-slack*.9:0)),far=Math.abs(this.pos-want)>RATE/4;
   this.old=this.pos;this.pos=Math.max(0,far?to:this.fits(to));this.left=FADE}
  const next=Math.max(0,Math.min(1,this.loud+(on?1:-1)*n/FADE));
  if(!this.loud&&!next)return true;
  const step=this.read(this.pos,n,out);
  if(this.left){const b=this.a;this.read(this.old,n,b);for(let i=0;i<n;i++){const k=Math.min(1,(FADE-this.left+i)/FADE);for(let j=0;j<2;j++)out[j][i]=out[j][i]*k+b[j][i]*(1-k)}this.old+=n;this.left=Math.max(0,this.left-n)}
  if(this.loud<1||next<1)for(let i=0;i<n;i++){const k=this.loud+(next-this.loud)*i/n;out[0][i]*=k;out[1][i]*=k}
  for(let i=0;i<3;i++)this.gain[i]=Math.abs(this.levels[i]-this.gain[i]-step[i]*n)<1e-9?this.levels[i]:this.gain[i]+step[i]*n;
  this.pos+=n;this.loud=next;return true}}
registerProcessor("parts",Parts);
