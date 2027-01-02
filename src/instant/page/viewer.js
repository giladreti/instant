"use strict";
// The picture. It comes from one of two textures: the draft (the camera's small copy, both lenses side by side, laid out by a table for the
// clip and a rotation per frame, see draft.py) or the real stitch (a whole sphere that instant made). kernels/view.cl has the same projection.
const RAD=Math.PI/180,TURNS=["yaw","pitch","roll","fov","distance"],LIMITS={yaw:[-180,180,.5],pitch:[-90,90,.5],roll:[-180,180,.5],fov:[10,170,1],distance:[0,1.8,.01]};
const cv=$("gl"),gl=cv.getContext("webgl2",{antialias:false,preserveDrawingBuffer:true}),video=$("v"),v3=$("v3");
const VERTEX="#version 300 es\nin vec2 a;out vec2 q;void main(){q=a;gl_Position=vec4(a,0.,1.);}";
const FRAGMENT=`#version 300 es
precision highp float;in vec2 q;out vec4 o;uniform sampler2D pic,tab,more,soft,lattice;uniform vec2 part;uniform vec3 crisp;uniform bool table,screen,ready;uniform mat3 axes,turn;uniform vec2 reach;uniform float d;uniform bool whole,panini,real,thirds;
const float PI=3.141592653589793;
vec4 cell(ivec2 p,int plane){return texelFetch(tab,ivec2((p.x+200)%200,clamp(p.y,0,99)+100*plane),0);}
vec4 look(vec2 p,int plane){ivec2 i=ivec2(floor(p));vec2 f=fract(p);return mix(mix(cell(i,plane),cell(i+ivec2(1,0),plane),f.x),mix(cell(i+ivec2(0,1),plane),cell(i+1,plane),f.x),f.y);}
// the colour sliders, as kernels/adjust.cl: look_up in the lattice of adjust.table, tetrahedral, and definition
vec3 knot(vec3 p){return texelFetch(lattice,ivec2(int(p.r)+9*int(p.g),int(p.b)),0).rgb*255.;}
vec3 look_up(vec3 c){
 c=clamp(c*255.,0.,255.)/32.;vec3 p=min(floor(c),7.),f=c-p;
 vec3 one=f.r>f.g&&f.r>f.b?vec3(1,0,0):f.g>f.b?vec3(0,1,0):vec3(0,0,1),last=f.r<=f.g&&f.r<=f.b?vec3(1,0,0):f.g<=f.b?vec3(0,1,0):vec3(0,0,1);
 if(one==last)last=one.r>.5?vec3(0,1,0):vec3(1,0,0);
 vec3 two=1.-last,a=knot(p),b=knot(p+one),d=knot(p+two),e=knot(p+1.);
 return(a+(b-a)*dot(f,one)+(d-b)*dot(f,two-one)+(e-d)*dot(f,last))/255.;}
vec3 coloured(vec3 c,vec2 uv){
 float gain=1.;
 if(crisp.z>0.){float y=dot(c,vec3(.299,.587,.114))*255.,d=y-dot(texture(soft,uv).rg,part)*255.;gain=(d*(d>=0.?crisp.x:crisp.y)+y+1.)/(y+1.);}
 return clamp((table?look_up(c):c)*gain,0.,1.);}
void main(){
 vec3 c;vec2 p=q*reach,here=vec2(q.x*.5+.5,.5-q.y*.5);o=vec4(0.,0.,0.,1.);if(ready){o.rgb=textureLod(pic,here,0.).rgb;return;}
 if(whole){float t=q.x*PI,e=q.y*PI*.5;c=vec3(sin(t)*cos(e),sin(e),-cos(t)*cos(e));}
 else{
  if(panini){float k=p.x*p.x/((d+1.)*(d+1.)),r=1.+k*(1.-d*d);if(r<0.)return;float s=(sqrt(r)-k*d)/(k+1.),t=(d+s)/(d+1.);if(t<=0.)return;c=normalize(vec3(p*t,-s));}
  else{float a=dot(p,p)+1.,r=d*d-a*(d*d-1.);if(r<0.)return;float t=(d+sqrt(r))/a;c=vec3(p*t,d-t);}
  c=axes*c;}
 if(real){vec2 at=vec2(atan(c.x,-c.z)/(2.*PI)+.5,.5-asin(clamp(c.y,-1.,1.))/PI);o.rgb=textureLod(pic,at,0.).rgb;if(part.y>0.)o.rgb=o.rgb*part.x+textureLod(more,screen?here:at,0.).rgb*part.y;o.rgb=coloured(o.rgb,screen?here:at);}
 else{
  c=turn*c;float t=atan(-c.x,c.z);if(t<0.)t+=2.*PI;vec2 at=vec2(t/(2.*PI)*200.,acos(clamp(c.y,-1.,1.))/PI*99.);
  vec4 uv=look(at,0);float w=look(at,1).r;o.rgb=mix(textureLod(pic,uv.zw,0.).rgb,textureLod(pic,uv.xy,0.).rgb,w);o.rgb=coloured(o.rgb,vec2(0.));}
 if(thirds){vec2 l=abs(abs(q)-1./3.)/fwidth(q);if(min(l.x,l.y)<.7)o.rgb=mix(o.rgb,vec3(1.),.5);}
}`;
let program=null;const U={};
function texture(filter){
 const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);
 for(const[k,x]of[[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_MIN_FILTER,filter],[gl.TEXTURE_MAG_FILTER,filter]])gl.texParameteri(gl.TEXTURE_2D,k,x);
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([20,22,26,255]));return t}
// an eighth of a sphere's size, grey: the mean of the four pixels in the middle of each 8x8, for definition
const SHRINK=`#version 300 es
precision highp float;out vec4 o;uniform sampler2D pic;
float grey(ivec2 p){vec3 c=floor(texelFetch(pic,p,0).rgb*255.+.5);return floor((dot(c,vec3(9798.,19235.,3735.))+16384.)/32768.);}
void main(){ivec2 q=8*ivec2(gl_FragCoord.xy)+3;o=vec4(vec3(floor((grey(q)+grey(q+ivec2(1,0))+grey(q+ivec2(0,1))+grey(q+1)+2.)/4.)/255.),1.);}`;
let texSmall,texClean,texMore,texExact,texBefore,texSoft,texLattice,texTable,texThumb,shrinker;
if(gl){
 const build=(...both)=>{const p=gl.createProgram();
  for(const[t,s]of both){const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))console.error(gl.getShaderInfoLog(o));gl.attachShader(p,o)}
  gl.bindAttribLocation(p,0,"a");gl.linkProgram(p);return p};
 shrinker=build([gl.VERTEX_SHADER,VERTEX],[gl.FRAGMENT_SHADER,SHRINK]);program=build([gl.VERTEX_SHADER,VERTEX],[gl.FRAGMENT_SHADER,FRAGMENT]);gl.useProgram(program);
 for(const n of["pic","tab","axes","turn","reach","d","whole","panini","real","thirds","more","soft","lattice","part","crisp","table","screen","ready"])U[n]=gl.getUniformLocation(program,n);
 gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
 texSmall=texture(gl.LINEAR);texClean=texture(gl.LINEAR);texMore=texture(gl.LINEAR);texExact=texture(gl.LINEAR);texBefore=texture(gl.LINEAR);texSoft=texture(gl.LINEAR);texLattice=texture(gl.NEAREST);texThumb=texture(gl.LINEAR);texTable=texture(gl.NEAREST);gl.uniform1i(U.pic,0);gl.uniform1i(U.tab,1);gl.uniform1i(U.more,2);gl.uniform1i(U.soft,3);gl.uniform1i(U.lattice,4)}
function put(tex,source){gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,source)}

function putLattice(bytes){              // blue, green, red by blue, green, red
 const t=new Uint8Array(9*9*9*4);for(let i=0;i<729;i++){const b=Math.floor(i/81),g=Math.floor(i/9)%9,r=i%9,k=4*(81*b+9*g+r);for(let j=0;j<3;j++)t[k+j]=bytes[3*i+2-j];t[k+3]=255}
 gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,texLattice);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,81,9,0,gl.RGBA,gl.UNSIGNED_BYTE,t)}
// what definition compares each pixel with: shrink, blur_across and blur_down of kernels/adjust.cl. Of one sphere, or of the two that a look is mixed from
const softOf=new Map();
function shrunk(tex,W,H,blur,turned){
 const w=W/8,h=H/8,R=blur.length>>1,px=new Uint8Array(w*h*4),f=gl.createFramebuffer(),t=texture(gl.NEAREST);
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,w,h,0,gl.RGBA,gl.UNSIGNED_BYTE,null);gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);
 gl.viewport(0,0,w,h);gl.useProgram(shrinker);gl.bindTexture(gl.TEXTURE_2D,tex);gl.drawArrays(gl.TRIANGLES,0,3);gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,px);
 gl.useProgram(program);gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.deleteFramebuffer(f);gl.deleteTexture(t);
 const side=(i,n)=>{i=Math.abs(i);return i<n?i:2*(n-1)-i},across=new Uint32Array(w*h),out=new Uint8Array(w*h),row=new Uint8Array(w+2*R),sum=new Uint32Array(w);
 for(let y=0;y<h;y++){for(let x=-R;x<w+R;x++)row[x+R]=px[4*(y*w+side(x,w))];for(let x=0;x<w;x++){let s=0;for(let i=0;i<=2*R;i++)s+=blur[i]*row[x+i];across[y*w+x]=s}}
 for(let y=0;y<h;y++){sum.fill(32768);for(let i=-R;i<=R;i++){const k=blur[i+R],a=side(y+i,h)*w;for(let x=0;x<w;x++)sum[x]+=k*across[a+x]}for(let x=0;x<w;x++)out[(turned?h-1-y:y)*w+x]=sum[x]>>>16}
 return out}
let softSig="";
function putSoft(layers,W,H,blur){       // [{sig, tex or draw() that gives one, bottom row first}, ...]
 const sig=layers.map(l=>l.sig).join("|");if(sig===softSig)return;softSig=sig;
 gl.activeTexture(gl.TEXTURE0);const all=layers.map(l=>{if(!softOf.has(l.sig)){if(softOf.size>3)softOf.clear();softOf.set(l.sig,shrunk(l.tex?l.tex:l.draw(),W,H,blur,!l.tex))}return softOf.get(l.sig)}),n=W*H/64,t=new Uint8Array(4*n);
 for(let i=0;i<n;i++){t[4*i]=all[0][i];t[4*i+1]=(all[1]||all[0])[i]}
 gl.bindTexture(gl.TEXTURE_2D,texSoft);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,W/8,H/8,0,gl.RGBA,gl.UNSIGNED_BYTE,t)}

let flatFrame=null;
function flatPicture(tex,v,W,H){              // a view of a sphere, as large as it will be rendered
 if(!flatFrame){flatFrame=gl.createFramebuffer();flatFrame.tex=texture(gl.LINEAR)}
 gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,flatFrame.tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,W,H,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
 gl.bindFramebuffer(gl.FRAMEBUFFER,flatFrame);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,flatFrame.tex,0);gl.viewport(0,0,W,H);paint(tex,true,v,W/H,0,false);gl.bindFramebuffer(gl.FRAMEBUFFER,null);return flatFrame.tex}
const blurs=new Map();
function blurOf(radius){if(!blurs.has(radius)){blurs.set(radius,null);api("/api/blur/"+radius).then(b=>blurs.set(radius,b)).catch(()=>blurs.delete(radius))}return blurs.get(radius)}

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
function pointAt(v,r,x,y){               // the direction at a place of the picture, 0 to 1 from the left and the top; [yaw, pitch] in degrees
 if(v.whole)return[(x-.5)*360,(.5-y)*180];
 const m=axesOf(v),[rx,ry]=reachOf(v,r),d=v.distance,a=(2*x-1)*rx,b=(1-2*y)*ry;let c;
 if(paniniOn(v,r)){const k=a/(d+1),f=Math.asin(clamp(k*d/Math.hypot(1,k),-1,1))+Math.atan(k),t=b*(d+Math.cos(f))/(d+1),n=Math.hypot(1,t);c=[Math.sin(f)/n,t/n,-Math.cos(f)/n]}
 else{const q=a*a+b*b+1,u=(d+Math.sqrt(Math.max(0,d*d-q*(d*d-1))))/q;c=[a*u,b*u,d-u]}
 const w=[0,1,2].map(i=>c[0]*m[i]+c[1]*m[3+i]+c[2]*m[6+i]);return[Math.atan2(w[0],-w[2])/RAD,Math.asin(clamp(w[1]/Math.hypot(...w),-1,1))/RAD]}
const perPixel=(v,r,h)=>2*reachOf(v,r)[1]*(paniniOn(v,r)?1:1+v.distance)/h/RAD;       // degrees that one pixel is in the middle

// ---- drawing
let turns=null,tableReady=false;
const turnAt=n=>{if(!turns)return[1,0,0,0,1,0,0,0,1];const m=turns.subarray(9*n,9*n+9);return[m[0],m[3],m[6],m[1],m[4],m[7],m[2],m[5],m[8]]};
function frontAt(n){const m=turns?turns.subarray(9*n,9*n+9):[1,0,0,0,1,0,0,0,1],[x,y,z]=[-m[6],-m[7],-m[8]];return{yaw:Math.atan2(x,-z)/RAD,pitch:Math.asin(clamp(y,-1,1))/RAD}}    // draft.front
// look: {part: how much of texMore is mixed in, up and down: definition, table: whether the lattice counts}, or none
function paint(tex,real,v,r,frame,thirds,look){
 const k=look||{part:0,up:0,down:0,table:false};
 for(const[i,t]of[[2,texMore],[3,texSoft],[4,texLattice]]){gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,t)}
 gl.uniform2f(U.part,1-k.part,k.part);gl.uniform3f(U.crisp,k.up,k.down,k.up||k.down?1:0);gl.uniform1i(U.table,k.table);gl.uniform1i(U.screen,!!k.screen);gl.uniform1i(U.ready,!!k.ready);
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
  w.sig=[C.id,w.big||false,w.frame,w.ratio.toFixed(3),w.view.panini,w.view.whole,...TURNS.map(n=>w.view[n].toFixed(1))].join();w.img.dataset.sig=w.sig;
  if(small.has(w.sig))w.img.src=small.get(w.sig);else queue.push(w)}
 nextThumb()}
const tiles=new Map();let tileQueue=[];                    // the pictures above the timeline's bars, after those of the keyframes and never while it plays
function nextThumb(){
 if(!queue.length&&tileQueue.length&&!playing()&&!video.seeking&&!C.photo)queue.push(tileQueue.shift());
 if(busy||!queue.length||!gl||!turns||!tableReady)return;
 if(C.photo){if(!haveSmall)return;busy=queue.shift();drawThumb(texSmall);return}
 if(!v3.getAttribute("src")||v3.readyState<1)return;
 busy=queue.shift();const t=(busy.frame+.3)/C.fps;if(Math.abs(v3.currentTime-t)<1e-3&&v3.readyState>=2&&!v3.seeking)setTimeout(thumbSeeked,0);else v3.currentTime=t}
function thumbSeeked(){if(!busy)return;if(v3.readyState<2){v3.addEventListener("canplay",thumbSeeked,{once:true});return}try{put(texThumb,v3);drawThumb(texThumb)}catch{busy=null}}
v3.addEventListener("seeked",thumbSeeked);v3.addEventListener("loadeddata",()=>nextThumb());
const outside=v=>v.distance>1&&!v.whole&&!v.panini;       // seen from outside the sphere is a ball, and nothing round it
function ballEdge(g,v,w,h,clip=true){const r=Math.min(1e4,Math.tan(Math.asin(Math.min(1,1/v.distance)))/Math.tan(v.fov*RAD/2)*h/2);g.beginPath();g.arc(w/2,h/2,r,0,7);if(clip)g.clip()}
function drawThumb(tex){
 const j=busy,r=j.view.whole?2:j.ratio,most=j.done?150:j.big?368:184,W=r>=1?most:Math.round(most*r),H=r>=1?Math.round(most/r):most;busy=null;
 if(!target){target=gl.createFramebuffer();target.tex=texture(gl.LINEAR)}
 gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,target.tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,W,H,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
 gl.bindFramebuffer(gl.FRAMEBUFFER,target);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,target.tex,0);gl.viewport(0,0,W,H);
 paint(tex,false,j.view,r,j.frame,false);
 const px=new Uint8ClampedArray(W*H*4);gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,px);gl.bindFramebuffer(gl.FRAMEBUFFER,null);
 const c=el("canvas",{width:W,height:H}),im=new ImageData(W,H);for(let y=0;y<H;y++)im.data.set(px.subarray((H-1-y)*W*4,(H-y)*W*4),y*W*4);
 c.getContext("2d").putImageData(im,0,0);const ball=outside(j.view);if(ball){const g=c.getContext("2d");g.globalCompositeOperation="destination-in";ballEdge(g,j.view,W,H,false);g.fill()}if(j.done){j.done(c);setTimeout(nextThumb,0);return}
 if(small.size>400)small.delete(small.keys().next().value);
 small.set(j.sig,ball?c.toDataURL():c.toDataURL("image/jpeg",.8));for(const i of document.querySelectorAll("img[data-sig]"))if(i.dataset.sig===j.sig)i.src=small.get(j.sig);
 setTimeout(nextThumb,0)}
