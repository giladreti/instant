"use strict";
// The picture. It comes from one of two textures: the draft (the camera's small copy, both lenses side by side, laid out by a table for the
// clip and a rotation per frame, see draft.py) or the real stitch (a whole sphere that insv made). kernels/view.cl has the same projection.
const RAD=Math.PI/180,TURNS=["yaw","pitch","roll","fov","distance"],LIMITS={yaw:[-180,180,.5],pitch:[-90,90,.5],roll:[-180,180,.5],fov:[10,170,1],distance:[0,1.8,.01]};
const cv=$("gl"),gl=cv.getContext("webgl2",{antialias:false,preserveDrawingBuffer:true}),video=$("v"),v3=$("v3");
const VERTEX="#version 300 es\nin vec2 a;out vec2 q;void main(){q=a;gl_Position=vec4(a,0.,1.);}";
const FRAGMENT=`#version 300 es
precision highp float;in vec2 q;out vec4 o;uniform sampler2D pic,tab;uniform mat3 axes,turn;uniform vec2 reach;uniform float d;uniform bool whole,panini,real,thirds;
const float PI=3.141592653589793;
vec4 cell(ivec2 p,int plane){return texelFetch(tab,ivec2((p.x+200)%200,clamp(p.y,0,99)+100*plane),0);}
vec4 look(vec2 p,int plane){ivec2 i=ivec2(floor(p));vec2 f=fract(p);return mix(mix(cell(i,plane),cell(i+ivec2(1,0),plane),f.x),mix(cell(i+ivec2(0,1),plane),cell(i+1,plane),f.x),f.y);}
void main(){
 vec3 c;vec2 p=q*reach;o=vec4(0.,0.,0.,1.);
 if(whole){float t=q.x*PI,e=q.y*PI*.5;c=vec3(sin(t)*cos(e),sin(e),-cos(t)*cos(e));}
 else{
  if(panini){float k=p.x*p.x/((d+1.)*(d+1.)),r=1.+k*(1.-d*d);if(r<0.)return;float s=(sqrt(r)-k*d)/(k+1.),t=(d+s)/(d+1.);if(t<=0.)return;c=normalize(vec3(p*t,-s));}
  else{float a=dot(p,p)+1.,r=d*d-a*(d*d-1.);if(r<0.)return;float t=(d+sqrt(r))/a;c=vec3(p*t,d-t);}
  c=axes*c;}
 if(real)o.rgb=textureLod(pic,vec2(atan(c.x,-c.z)/(2.*PI)+.5,.5-asin(clamp(c.y,-1.,1.))/PI),0.).rgb;
 else{
  c=turn*c;float t=atan(-c.x,c.z);if(t<0.)t+=2.*PI;vec2 at=vec2(t/(2.*PI)*200.,acos(clamp(c.y,-1.,1.))/PI*99.);
  vec4 uv=look(at,0);float w=look(at,1).r;o.rgb=mix(textureLod(pic,uv.zw,0.).rgb,textureLod(pic,uv.xy,0.).rgb,w);}
 if(thirds){vec2 l=abs(abs(q)-1./3.)/fwidth(q);if(min(l.x,l.y)<.7)o.rgb=mix(o.rgb,vec3(1.),.5);}
}`;
let program=null;const U={};
function texture(filter){
 const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);
 for(const[k,x]of[[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_MIN_FILTER,filter],[gl.TEXTURE_MAG_FILTER,filter]])gl.texParameteri(gl.TEXTURE_2D,k,x);
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([20,22,26,255]));return t}
let texSmall,texReal,texTable,texThumb;
if(gl){
 program=gl.createProgram();
 for(const[t,s]of[[gl.VERTEX_SHADER,VERTEX],[gl.FRAGMENT_SHADER,FRAGMENT]]){const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))console.error(gl.getShaderInfoLog(o));gl.attachShader(program,o)}
 gl.bindAttribLocation(program,0,"a");gl.linkProgram(program);gl.useProgram(program);
 for(const n of["pic","tab","axes","turn","reach","d","whole","panini","real","thirds"])U[n]=gl.getUniformLocation(program,n);
 gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
 texSmall=texture(gl.LINEAR);texReal=texture(gl.LINEAR);texThumb=texture(gl.LINEAR);texTable=texture(gl.NEAREST);gl.uniform1i(U.pic,0);gl.uniform1i(U.tab,1)}
function put(tex,source){gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,source)}

// ---- the camera of view.py
const mode=n=>L.modes[n];
function smoothSlopes(t,v){             // view._slopes
 const n=t.length,h=[],d=[],out=[0];for(let i=0;i<n-1;i++){h.push(t[i+1]-t[i]);d.push((v[i+1]-v[i])/h[i])}
 for(let i=1;i<n-1;i++)out.push(d[i-1]*d[i]>0?3*(h[i-1]+h[i])/((2*h[i]+h[i-1])/d[i-1]+(h[i]+2*h[i-1])/d[i]):0);
 return[...out,0]}
function pathAt(keys,t){                // view.Move.at
 const angles=k=>Object.fromEntries(TURNS.map(n=>[n,k[n]]));
 if(!keys.length)return angles(mode("perspective"));
 if(t<=keys[0].time)return angles(keys[0]);
 const i=keys.findIndex((k,i)=>i&&t<k.time)-1;if(i<0)return angles(keys[keys.length-1]);
 const a=keys[i],b=keys[i+1],w=b.time-a.time,x=(t-a.time)/w,out={};
 if(a.move==="hold")return angles(a);
 if(a.move==="smooth"){
  let f=i,l=i+1;while(f&&keys[f-1].move==="smooth")f--;while(l<keys.length-1&&keys[l].move==="smooth")l++;
  const run=keys.slice(f,l+1),k=x*x*(3-2*x);
  for(const n of TURNS){const m=smoothSlopes(run.map(q=>q.time),run.map(q=>q[n]));out[n]=a[n]+(b[n]-a[n])*k+w*x*(1-x)*((1-x)*m[i-f]-x*m[i-f+1])}
  return out}
 const k=a.move==="linear"?x:(Math.cos((x+1)*Math.PI)+1)/2;
 for(const n of TURNS)out[n]=a[n]+(b[n]-a[n])*k;return out}
const turned=(h,d)=>Math.asin(clamp(Math.sin(h)*d,-1,1))+h,far=(h,d)=>Math.sin(h)*(d+1)/(Math.cos(h)+d);
function fits(v,r){                     // view.fits
 const f=v.fov*RAD,d=v.distance,l=179*RAD,a=2*Math.atan(Math.tan(f/2)*r);
 if(a>l||2*Math.atan(far(turned(a/2,d),d)/r)>=135*RAD)return false;return d<1?a<l:Math.max(a,f)<2*Math.asin(1/d)}
const paniniOn=(v,r)=>v.panini&&v.distance>=.0125&&fits(v,r);
function reachOf(v,r){const up=Math.tan(v.fov*RAD/2);if(!paniniOn(v,r))return[up*r,up];const x=far(turned(Math.atan(up*r),v.distance),v.distance);return[x,x/r]}
function axesOf(v){                     // view.rotation, column by column
 const[sy,cy,sp,cp,sr,cr]=[-v.yaw,v.pitch,v.roll].flatMap(a=>[Math.sin(a*RAD),Math.cos(a*RAD)]);
 return[cy*cr+sy*sp*sr,cp*sr,cy*sp*sr-sy*cr,sy*sp*cr-cy*sr,cp*cr,sy*sr+cy*sp*cr,sy*cp,-sp,cy*cp]}
const perPixel=(v,r,h)=>2*reachOf(v,r)[1]*(paniniOn(v,r)?1:1+v.distance)/h/RAD;       // degrees that one pixel is in the middle

// ---- drawing
let turns=null,tableReady=false;
const turnAt=n=>{if(!turns)return[1,0,0,0,1,0,0,0,1];const m=turns.subarray(9*n,9*n+9);return[m[0],m[3],m[6],m[1],m[4],m[7],m[2],m[5],m[8]]};
function frontAt(n){const m=turns?turns.subarray(9*n,9*n+9):[1,0,0,0,1,0,0,0,1],[x,y,z]=[-m[6],-m[7],-m[8]];return{yaw:Math.atan2(x,-z)/RAD,pitch:Math.asin(clamp(y,-1,1))/RAD}}    // draft.front
function paint(tex,real,v,r,frame,thirds){
 gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,texTable);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);
 gl.uniform1i(U.real,real);gl.uniform1i(U.whole,v.whole);gl.uniform1i(U.panini,paniniOn(v,r));gl.uniform1i(U.thirds,thirds);gl.uniform1f(U.d,v.distance);
 gl.uniform2f(U.reach,...reachOf(v,r));gl.uniformMatrix3fv(U.axes,false,axesOf(v));gl.uniformMatrix3fv(U.turn,false,turnAt(frame));gl.drawArrays(gl.TRIANGLES,0,3)}
function blank(){gl.clearColor(0,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT)}
async function loadTable(id,accessory){
 const a=new Float32Array(await(await ok(fetch(`/api/table/${id}?accessory=${accessory}`))).arrayBuffer());if(!C||C.id!==id||!gl)return;
 const t=new Float32Array(200*200*4);
 for(let i=0;i<20000;i++){for(let k=0;k<4;k++)t[4*i+k]=a[5*i+k];t[4*(20000+i)]=a[5*i+4]}
 gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,texTable);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA32F,200,200,0,gl.RGBA,gl.FLOAT,t);gl.activeTexture(gl.TEXTURE0);tableReady=true}
async function loadTurns(id,steady){
 const a=new Float32Array(await(await ok(fetch(`/api/turns/${id}?steady=${steady}`))).arrayBuffer());if(C&&C.id===id)turns=a}
async function ok(request){const r=await request;if(!r.ok)throw new Error((await r.json()).error);return r}

// ---- small pictures of the keyframes, drawn from the draft
const small=new Map();let queue=[],busy=null,target=null;
function thumbs(wanted){                // [{img, frame, view, ratio}]
 queue=[];
 for(const w of wanted){
  w.sig=[C.id,w.frame,w.ratio.toFixed(3),w.view.panini,w.view.whole,...TURNS.map(n=>w.view[n].toFixed(1))].join();w.img.dataset.sig=w.sig;
  if(small.has(w.sig))w.img.src=small.get(w.sig);else queue.push(w)}
 nextThumb()}
function nextThumb(){
 if(busy||!queue.length||!gl||!turns||!tableReady)return;
 if(C.photo){if(!haveSmall)return;busy=queue.shift();drawThumb(texSmall);return}
 if(!v3.getAttribute("src")||v3.readyState<1)return;
 busy=queue.shift();const t=(busy.frame+.3)/C.fps;if(Math.abs(v3.currentTime-t)<1e-3&&v3.readyState>=2&&!v3.seeking)setTimeout(thumbSeeked,0);else v3.currentTime=t}
function thumbSeeked(){if(!busy)return;if(v3.readyState<2){v3.addEventListener("canplay",thumbSeeked,{once:true});return}try{put(texThumb,v3);drawThumb(texThumb)}catch{busy=null}}
v3.addEventListener("seeked",thumbSeeked);v3.addEventListener("loadeddata",()=>nextThumb());
function drawThumb(tex){
 const j=busy,r=j.view.whole?2:j.ratio,W=r>=1?184:Math.round(184*r),H=r>=1?Math.round(184/r):184;busy=null;
 if(!target){target=gl.createFramebuffer();target.tex=texture(gl.LINEAR)}
 gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,target.tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,W,H,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
 gl.bindFramebuffer(gl.FRAMEBUFFER,target);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,target.tex,0);gl.viewport(0,0,W,H);
 paint(tex,false,j.view,r,j.frame,false);
 const px=new Uint8ClampedArray(W*H*4);gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,px);gl.bindFramebuffer(gl.FRAMEBUFFER,null);
 const c=el("canvas",{width:W,height:H}),im=new ImageData(W,H);for(let y=0;y<H;y++)im.data.set(px.subarray((H-1-y)*W*4,(H-y)*W*4),y*W*4);
 c.getContext("2d").putImageData(im,0,0);if(small.size>400)small.delete(small.keys().next().value);
 small.set(j.sig,c.toDataURL("image/jpeg",.8));for(const i of document.querySelectorAll("img[data-sig]"))if(i.dataset.sig===j.sig)i.src=small.get(j.sig);
 setTimeout(nextThumb,0)}
