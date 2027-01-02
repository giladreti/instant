// The stage: one clock, one camera whose plane z = 0 is the screen in pixels, pictures and spheres, two drawing boards (one that glows), captions.
// Everything is a function of the second it is asked for; nothing is kept from one picture to the next.
import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
export { THREE };

export const Q = new URLSearchParams(location.search), W = 1920, H = 1080, FPS = +Q.get('fps') || 60, SCALE = +Q.get('scale') || 1, D2R = Math.PI / 180;
export const log = m => fetch('/log?id=' + (Q.get('id') || 'x'), { method: 'POST', body: String(m) });
console.error = (...a) => log('CON ' + a.join(' ').slice(0, 1800));
addEventListener('error', e => log('ERR ' + (e.error?.stack || e.error || e.message) + ' ' + e.filename + ':' + e.lineno));
addEventListener('unhandledrejection', e => log('ERR ' + (e.reason?.stack || e.reason)));

// --- numbers
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), lerp = (a, b, u) => a + (b - a) * u;
export const E = (t, a, b) => { const x = clamp((t - a) / (b - a)); return x * x * x * (x * (6 * x - 15) + 10); };
export const pulse = (t, a, b, c, d) => E(t, a, b) * (1 - E(t, c, d));
export const rand = i => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
export const dir = (yaw, pitch) => [Math.sin(yaw * D2R) * Math.cos(pitch * D2R), Math.sin(pitch * D2R), -Math.cos(yaw * D2R) * Math.cos(pitch * D2R)];
export const COOL = '#8fc7ff', WARM = '#ffb27a', GOLD = '#ffd9a0', WHITE = '#ffffff';

// --- the stage
export const renderer = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
renderer.setSize(W * SCALE, H * SCALE, false); document.body.appendChild(renderer.domElement);
renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
export const scene = new THREE.Scene(), FAR = 2600;
export const camera = new THREE.PerspectiveCamera(2 * Math.atan(H / 2 / FAR) / D2R, W / H, 4, 20000);
// where the viewer stands and looks to; without anything, where a pixel of the screen is a pixel at z = 0
export const eye = (x = 0, y = 0, z = FAR, tx = x, ty = y, tz = 0, roll = 0) => { camera.position.set(x, y, z); camera.up.set(Math.sin(roll * D2R), Math.cos(roll * D2R), 0); camera.lookAt(tx, ty, tz); camera.updateMatrixWorld(); };
// how large it is seen: as from `f` pixels before the screen. FAR is the lens of the film, less is wider
export const zoom = (f = FAR) => { camera.fov = 2 * Math.atan(H / 2 / f) / D2R; camera.updateProjectionMatrix(); };
zoom(); eye();
const time = { value: 0 }, night = { value: 1 }, glowAt = { value: new THREE.Vector4(0, 0, .5, 1) };

const full = (material, order) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material); m.frustumCulled = false; m.renderOrder = order; scene.add(m); return m; };
const flatVS = `varying vec2 q; void main(){ q = uv; gl_Position = vec4(position.xy, 0., 1.); }`;
full(new THREE.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: { uT: time, uN: night, uG: glowAt }, vertexShader: flatVS, fragmentShader: `
  varying vec2 q; uniform float uT, uN; uniform vec4 uG;
  float h(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  void main(){ vec2 p = (q * 2. - 1.) * vec2(1.7778, 1.);
    vec3 c = mix(vec3(.0050, .0036, .0060), vec3(.0050, .0068, .0170), smoothstep(-1., 1., p.y));
    c += vec3(.012, .017, .040) * uG.w * exp(-dot(p - uG.xy, p - uG.xy) * uG.z * 2.2);
    c += vec3(.020, .009, .006) * exp(-pow((p.y + 1.05) * 2., 2.));
    for (int k = 0; k < 2; k++) { float s = k == 0 ? 34. : 61.; vec2 g = p * s + float(k) * 7.3, i = floor(g); float r = h(i);
      if (r > .972) { vec2 o = vec2(h(i + 3.1), h(i + 9.7)) * .7 + .15; float d = length(fract(g) - o) / s * 540.; float b = pow(h(i + 5.), 5.);
        c += mix(vec3(1., .84, .7), vec3(.7, .84, 1.), h(i + 2.)) * (.05 + .75 * b) * (.75 + .25 * sin(uT * (.5 + r * 9.) + r * 90.)) * smoothstep(1.5 + b, .2, d); } }
    gl_FragColor = vec4(c * uN, 1.); }` }), -100);

export const dark = v => { night.value = v; };                       // how much of the night is there
export const halo = (x, y, size, much) => glowAt.value.set(x / 540, y / 540, 1 / size, much);

// --- drawing boards, in pixels from the upper left corner
const board = () => { const c = new OffscreenCanvas(W * SCALE, H * SCALE), t = new THREE.CanvasTexture(c); t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; t.colorSpace = THREE.NoColorSpace; t.premultiplyAlpha = true; const x = c.getContext('2d'); x.scale(SCALE, SCALE); return { ctx: x, tex: t }; };
const lit = board(), top = board();
export const glow = lit.ctx, ink = top.ctx;                           // what is drawn with `glow` shines, `ink` lies over everything
full(new THREE.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
  uniforms: { m: { value: lit.tex } }, vertexShader: flatVS, fragmentShader: `varying vec2 q; uniform sampler2D m; void main(){ vec4 c = texture2D(m, q); vec3 k = c.a > 0. ? pow(c.rgb / c.a, vec3(2.2)) : vec3(0.); gl_FragColor = vec4(k * c.a * 1.9, c.a * .85); }` }), 900);

// the lens of the film: each picture is the mean of several moments (motion blur), then out of focus round the edge, darker corners, grain. `film` sets them, off where a picture is to be judged
const RW = W * SCALE, RH = H * SCALE, target = () => new THREE.WebGLRenderTarget(RW, RH, { type: THREE.HalfFloatType, depthBuffer: false });
const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(RW, RH, { type: THREE.HalfFloatType, samples: 4 })); composer.renderToScreen = false;
composer.addPass(new RenderPass(scene, camera)); composer.addPass(new UnrealBloomPass(new THREE.Vector2(RW, RH), .42, .55, 1.0));
const sum = target(), quad = (material) => { const c = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1), m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material); m.frustumCulled = false; const s = new THREE.Scene(); s.add(m); return to => { const a = renderer.autoClear; renderer.autoClear = false; renderer.setRenderTarget(to); renderer.render(s, c); renderer.autoClear = a; }; };
const part = { m: { value: null }, k: { value: 1 } }, add = quad(new THREE.ShaderMaterial({ depthTest: false, transparent: true, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, uniforms: part, vertexShader: flatVS, fragmentShader: 'varying vec2 q; uniform sampler2D m; uniform float k; void main(){ gl_FragColor = vec4(clamp(texture2D(m, q).rgb, 0., 4.) * k, 1.); }' }));
const post = { m: { value: sum.texture }, uTop: { value: top.tex }, uT: time, uFade: { value: 1 }, uSoft: { value: 0 }, uAt: { value: new THREE.Vector3(0, 0, .5) }, uZoom: { value: 0 }, uGrain: { value: 1 }, uFlash: { value: 0 } };
const finish = quad(new THREE.ShaderMaterial({ depthTest: false, uniforms: post, vertexShader: flatVS, fragmentShader: `
  varying vec2 q; uniform sampler2D m, uTop; uniform float uT, uFade, uSoft, uZoom, uGrain, uFlash; uniform vec3 uAt;
  float h(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
  void main(){ vec2 p = (q * 2. - 1.) * vec2(1.7778, 1.); float away = smoothstep(uAt.z, uAt.z + 1.1, length(p - uAt.xy)) * uSoft; vec3 c = vec3(0.); float n = 0., j = h(q * 531. + fract(uT));
    if (away > .0004 || uZoom > .0004) { for (int i = 0; i < 24; i++) { float r = sqrt((float(i) + .5) / 24.), f = float(i) * 2.39996 + j * 6.28; vec2 o = vec2(cos(f), sin(f) * 1.7778) * r * away, z = (q - .5) * uZoom * (float(i) + j) / 24.; c += texture2D(m, q + o - z).rgb; n += 1.; } c /= n; } else c = texture2D(m, q).rgb;
    c *= mix(1., 1. - .34 * smoothstep(.75, 2.1, length(p)), uGrain); c += uFlash * (vec3(1., .82, .62) * exp(-dot(p, p) * 5.) + c * exp(-dot(p, p) * .8));
    c = clamp(c, 0., 1.); c = mix(c * 12.92, 1.055 * pow(max(c, vec3(.0031308)), vec3(1. / 2.4)) - .055, step(.0031308, c)); float l = dot(c, vec3(.3, .6, .1));
    c += (h(floor(q * vec2(1920., 1080.)) + fract(uT) * 91.) - .5) * .035 * uGrain * (1. - .6 * l);
    vec4 o = texture2D(uTop, q); c = c * (1. - o.a) + o.rgb; gl_FragColor = vec4(c * uFade + (j - .5) / 255., 1.); }` }));
export const fade = v => { post.uFade.value = v; }, flash = v => { post.uFlash.value = v; }, clean = v => { post.uGrain.value = 1 - v; };
export const soft = (much, x = 0, y = 0, sharp = .5) => { post.uSoft.value = much; post.uAt.value.set(x / 540, y / 540, sharp); }, rush = v => { post.uZoom.value = v; };        // out of focus outside of a circle; drawn out from the middle

// --- pictures
const loader = new THREE.ImageBitmapLoader(); loader.setOptions({ imageOrientation: 'none', premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
const kept = new Map();
export const jpg = async (name, o = {}) => {                          // a texture; {data: true} leaves the numbers as they are, {sharp: true} shows the pixels
  if (!kept.has(name)) kept.set(name, loader.loadAsync('/data/' + name).then(b => { const t = new THREE.Texture(b); t.flipY = false; t.colorSpace = o.data ? THREE.NoColorSpace : THREE.SRGBColorSpace;
    t.anisotropy = 8; t.magFilter = o.sharp ? THREE.NearestFilter : THREE.LinearFilter; t.minFilter = o.sharp ? THREE.LinearFilter : THREE.LinearMipmapLinearFilter; t.generateMipmaps = !o.sharp;
    if (o.around) t.wrapS = THREE.RepeatWrapping; t.needsUpdate = true; return t; }));
  return kept.get(name);
};
// moving footage: seq/NAME/FRAME.jpg. `await m.to(n)` puts that frame into m.tex; beyond the ends the first and last stay
export const movie = (name, first, count, o = {}) => { const t = new THREE.Texture(); t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; t.minFilter = THREE.LinearMipmapLinearFilter; if (o.around) t.wrapS = THREE.RepeatWrapping; let now = -1; movies.add(t);
  return { tex: t, async to(n) { n = clamp(Math.floor(n), first, first + count - 1); if (n === now) return; const old = t.image, b = await loader.loadAsync('/data/' + (typeof name === 'function' ? name(n) : `${o.around && Q.get('full') ? 'full' : 'seq'}/${name}${n}.jpg`)); if (old && (old.width !== b.width)) t.dispose(); t.image = b; t.needsUpdate = true; renderer.initTexture(t); old?.close?.(); now = n; } }; };
const movies = new Set();
export const json = name => fetch('/data/' + name).then(r => r.json());
export const clear = () => { for (const p of kept.values()) p.then(t => { t.image.close?.(); t.dispose(); }); kept.clear(); for (const t of movies) { t.image?.close?.(); t.dispose(); } movies.clear(); };

const COMMON = `
  float box(vec2 p, vec2 b, float r){ vec2 a = abs(p) - b + r; return length(max(a, 0.)) + min(max(a.x, a.y), 0.) - r; }
  vec3 look(vec2 v, float d){ float k = dot(v, v) / ((d + 1.) * (d + 1.)); float c = (sqrt(max(0., 1. + k * (1. - d * d))) - k * d) / (1. + k); return vec3(v * (d + c) / (d + 1.), -c); }
  vec2 onMap(vec3 v){ return vec2(atan(v.x, -v.z) / 6.2831853 + .5, .5 - asin(clamp(v.y, -1., 1.)) / 3.14159265); }
  vec4 atMap(sampler2D m, vec3 v){ vec2 p = onMap(v); vec2 a = dFdx(p), b = dFdy(p); a.x -= floor(a.x + .5); b.x -= floor(b.x + .5); return textureGrad(m, p, a, b); }`;

// a flat thing in space: w x h pixels at (x, y, z) from the middle of the screen, y up. `code` gives vec4 c from vec2 p (0 to 1, from the upper left corner), `px` is p in pixels
export function sheet(code, uniforms = {}, o = {}) {
  const u = { uSize: { value: new THREE.Vector2(100, 100) }, uA: { value: 1 }, uRound: { value: 14 }, uEdge: { value: .5 }, uTint: { value: new THREE.Vector3(1, 1, 1) }, uShow: { value: new THREE.Vector2(-9, 9) }, uT: time, ...uniforms };
  const m = new THREE.Mesh(o.geometry || new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({ transparent: true, depthWrite: false, depthTest: false, side: THREE.DoubleSide, uniforms: u, blending: o.add ? THREE.AdditiveBlending : THREE.NormalBlending,
    vertexShader: `varying vec2 q; void main(){ q = vec2(uv.x, 1. - uv.y); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`,
    fragmentShader: COMMON + `varying vec2 q; uniform vec2 uSize; uniform float uA, uRound, uEdge, uT; uniform vec3 uTint; uniform vec2 uShow; ${o.head || ''}
      void main(){ vec2 p = q, px = q * uSize; vec4 c = vec4(0.); { ${code} }
        float s = box((q - .5) * uSize, uSize * .5, uRound), w = max(fwidth(s), .001); c.rgb = mix(c.rgb * uTint, vec3(1.), uEdge * smoothstep(-2.2 * w, -1. * w, s));
        gl_FragColor = vec4(c.rgb, c.a * uA * smoothstep(0., -w, s) * step(uShow.x, q.x + (q.y - .5) * .12) * step(q.x + (q.y - .5) * .12, uShow.y)); }` }));
  m.renderOrder = o.order ?? 10; m.frustumCulled = false; m.u = u; m.visible = false; scene.add(m);
  m.put = (x, y, w, h, a = 1, z = 0, ry = 0, rx = 0) => { m.position.set(x, y, z); m.scale.set(w, h, 1); m.rotation.set(rx, ry, 0); u.uSize.value.set(w, h); u.uA.value = a; m.visible = a > .002; return m; };
  return m;
}
// a picture, or a part of it: crop is (x, y, w, h) from 0 to 1
export const picture = (tex, o) => sheet('c = texture2D(m, uCrop.xy + p * uCrop.zw); c.a = 1.; c.rgb *= uGain;', { m: { value: tex }, uCrop: { value: new THREE.Vector4(0, 0, 1, 1) }, uGain: { value: 1 } }, { head: 'uniform sampler2D m; uniform vec4 uCrop; uniform float uGain;', ...o });

const matrix = (yaw, pitch, roll = 0) => new THREE.Matrix3().setFromMatrix4(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(pitch * D2R, -yaw * D2R, roll * D2R, 'YXZ')));
export { matrix };
// what a virtual camera sees in a panorama. fov is from top to bottom, d how far it stands behind the middle (0 flat, 1 small world)
export function lens(tex, o) {
  const m = sheet('vec2 v = (p * 2. - 1.) * vec2(uSize.x / uSize.y, -1.) * uX; c = vec4(atMap(m, uV * look(v, uD)).rgb, 1.);',
    { m: { value: tex }, uV: { value: new THREE.Matrix3() }, uX: { value: 1 }, uD: { value: 0 } }, { head: 'uniform sampler2D m; uniform mat3 uV; uniform float uX, uD;', ...o });
  m.aim = (yaw, pitch, fov, d = 0, roll = 0) => { m.view = { yaw, pitch, fov, d, roll }; m.u.uV.value.copy(matrix(yaw, pitch, roll)); m.u.uD.value = d; m.u.uX.value = half(fov, d); return m; };
  return m;
}
export const half = (fov, d) => { const a = fov * Math.PI / 360; return (d + 1) * Math.sin(a) / (d + Math.cos(a)); };
// where a direction is in such a view: x, y from -1 to 1 (y up), and whether it is in front
export function seenAt(v, view, aspect) {
  const m = matrix(view.yaw, view.pitch, view.roll || 0).transpose(), p = new THREE.Vector3(...v).applyMatrix3(m), k = (view.d + 1) / Math.max(1e-6, view.d - p.z) / half(view.fov, view.d);
  return [p.x * k / aspect, p.y * k, -p.z > (view.d ? -.6 : .02)];
}

// a glass ball that shows a panorama on its inside. turn is a Quaternion. From its middle it is the flat picture of lens(); uGlass 0 takes the shine and the near side away
export function ball(tex, o = {}) {
  const g = new THREE.Group(), u = { m: { value: tex }, uA: { value: 1 }, uOut: { value: .16 }, uGlass: { value: 1 }, uGrid: { value: 0 }, uDim: { value: 1 }, uT: time, uSeen: { value: 0 }, uMark: { value: 0 }, uV: { value: new THREE.Matrix3() }, uS: { value: new THREE.Vector2(1, 1) }, uD: { value: 0 }, ...(o.uniforms || {}) }, geo = new THREE.SphereGeometry(1, 128, 64);
  for (const side of [THREE.BackSide, THREE.FrontSide]) {
    const m = new THREE.Mesh(geo, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, depthTest: false, side, uniforms: u,
      vertexShader: `varying vec3 d, e, n; void main(){ d = position; n = normalMatrix * normal; vec4 v = modelViewMatrix * vec4(position, 1.); e = v.xyz; gl_Position = projectionMatrix * v; }`,
      fragmentShader: COMMON + `varying vec3 d, e, n; uniform sampler2D m; uniform float uA, uOut, uGlass, uGrid, uDim, uT, uSeen, uMark, uD; uniform mat3 uV; uniform vec2 uS; ${o.head || ''}
        void main(){ vec3 v = normalize(d), N = normalize(n), V = normalize(-e); float f = pow(max(0., 1. - abs(dot(N, V))), 3.); vec4 c = vec4(atMap(m, v).rgb * uDim, 1.); { ${o.code || ''} }
          if (uSeen > 0.) { vec3 P = v * uV; float q = uD - P.z; vec2 s = abs(P.xy) / max(q, 1e-4) / uS; float k = step(1e-4, q) * smoothstep(1.01, .99, max(s.x, s.y)); float h = smoothstep(.35, .5, abs(fract(gl_FragCoord.x * .022 + gl_FragCoord.y * .022) - .5));
            c.rgb *= mix(1., mix(.16, 1.08, k), uSeen); c.rgb = mix(c.rgb, mix(vec3(.05, .06, .09) + h * vec3(.16, .18, .24), c.rgb * vec3(.82, .72, .52) + vec3(.07, .045, .0), k), uMark); }
          vec2 g = vec2(atan(v.x, -v.z), asin(v.y)) * 57.29578, w = fwidth(g); if (w.x > 20.) w.x = .2; vec2 l = 1. - smoothstep(vec2(0.), w * 1.4, abs(g - floor(g / 30. + .5) * 30.)); l.x *= step(abs(g.y), 81.);
          c.rgb = mix(c.rgb, vec3(1.), uGrid * .5 * max(l.x, l.y));
          ${side === THREE.BackSide ? 'gl_FragColor = vec4(c.rgb + vec3(.10, .16, .34) * f * uGlass, uA * c.a);' : `vec3 L = normalize(vec3(-.45, .75, .5)); float s = pow(max(dot(reflect(-L, N), V), 0.), 60.);
          gl_FragColor = vec4(c.rgb * mix(.55, 1., smoothstep(.2, .85, uOut)) + vec3(.30, .44, .95) * f * .9 + s * .5, uA * uGlass * c.a * clamp(uOut + f * .55 + s * .4, 0., 1.));`} }` }));
    m.renderOrder = (o.order ?? 5) + (side === THREE.FrontSide ? 1 : 0); m.frustumCulled = false; g.add(m);
  }
  g.u = u; g.visible = false; scene.add(g);
  g.put = (x, y, r, turn, a = 1) => { g.position.set(x, y, 0); g.scale.setScalar(r); g.quaternion.copy(turn); u.uA.value = a; g.visible = a > .002; g.updateMatrixWorld(); return g; };
  g.sees = (view, aspect, much, mark = 0) => { u.uMark.value = mark; u.uV.value.copy(matrix(view.yaw, view.pitch, view.roll || 0)); const t = Math.tan(view.fov * D2R / 2); u.uS.value.set(t * aspect, t); u.uD.value = view.distance || 0; u.uSeen.value = much; };        // what the view leaves out gets dark; mark: that is hatched, and what is in the view lies in warm light
  g.where = v => { const p = new THREE.Vector3(...v).applyMatrix4(g.matrixWorld), z = p.z - g.position.z; return [...screen(p), z < 0]; };        // pixels on the boards, and whether it is on the far side
  return g;
}
// --- the program's own view (src/instant/view.py): fov is seen from the camera, which stands `distance` behind the middle
export const middle = (fov, d) => { const a = fov * D2R / 2; return 2 * (Math.asin(clamp(Math.sin(a) * d, -1, 1)) + a) / D2R; };        // the same angle seen from the middle, as aim() wants it (_turn)
// the directions along the edge of such a picture (kernels/view.cl, view_ray), n to a side
export function rim(view, aspect = 16 / 9, n = 24) {
  const m = matrix(view.yaw, view.pitch, view.roll || 0), t = Math.tan(view.fov * D2R / 2), d = view.distance || 0, out = [];
  for (const [a, b, c, e] of [[-1, 1, 1, 1], [1, 1, 1, -1], [1, -1, -1, -1], [-1, -1, -1, 1]]) for (let i = 0; i < n; i++) { const x = lerp(a, c, i / n) * t * aspect, y = lerp(b, e, i / n) * t, k = x * x + y * y + 1, s = (d + Math.sqrt(Math.max(0, d * d - k * (d * d - 1)))) / k;
    const w = new THREE.Vector3(x * s, y * s, d - s).applyMatrix3(m); out.push([w.x, w.y, w.z]); }
  return out;
}
// Move.at of view.py for keys [{time, yaw, pitch, ...}]: `linear`, `ease` (the default: at rest at every key) or `smooth`, Fritsch and Carlson's monotone cubic
export function glide(keys, t, names, how = 'smooth') {
  const T = keys.map(k => k.time), i = clamp(T.findLastIndex(a => a <= t), 0, T.length - 2), h = T.slice(1).map((b, j) => b - T[j]), x = clamp((t - T[i]) / h[i]);
  return Object.fromEntries(names.map(n => { const v = keys.map(k => k[n]), a = v[i], b = v[i + 1]; if (how !== 'smooth') return [n, a + (b - a) * (how === 'ease' ? (Math.cos((x + 1) * Math.PI) + 1) / 2 : x)];
    const d = h.map((w, j) => (v[j + 1] - v[j]) / w), m = v.map((_, j) => j && j < v.length - 1 && d[j - 1] * d[j] > 0 ? 3 * (h[j - 1] + h[j]) / ((2 * h[j] + h[j - 1]) / d[j - 1] + (h[j] + 2 * h[j - 1]) / d[j]) : 0);
    return [n, a + (b - a) * x * x * (3 - 2 * x) + h[i] * x * (1 - x) * ((1 - x) * m[i] - x * m[i + 1])]; }));
}

// the ball that unrolls into the map of all directions: flat goes from 0 to 1, yaw is the direction in the middle
export function unroll(tex) {
  const g = new THREE.Group(), u = { m: { value: tex }, uFlat: { value: 0 }, uA: { value: 1 }, uYaw: { value: 0 }, uGrid: { value: 0 } }, geo = new THREE.PlaneGeometry(2, 1, 400, 200);
  for (const [side, near] of [[THREE.FrontSide, 0], [THREE.BackSide, 1]]) { const m = new THREE.Mesh(geo, new THREE.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, side, uniforms: u,
    vertexShader: `varying vec2 ll; varying vec3 vp; uniform float uFlat; void main(){ ll = position.xy * 3.14159265; float k = max(1. - uFlat, 1e-3), R = 1. / k, a = ll.x * k, b = ll.y * k, s = mix(1., .70, uFlat) * (1. - .34 * sin(3.14159 * uFlat));
      vec3 q = vec3(sin(a) * R * mix(cos(b), 1., uFlat * uFlat), sin(b) * R, -(1. - R * (1. - cos(a) * cos(b)))); q.xy *= s; vec4 m = modelViewMatrix * vec4(q, 1.); vp = m.xyz; gl_Position = projectionMatrix * m; }`,
    fragmentShader: `varying vec2 ll; varying vec3 vp; uniform sampler2D m; uniform float uFlat, uA, uYaw, uGrid; void main(){ vec2 s = vec2(1. / 6.2831853, -1. / 3.14159265); vec3 c = textureGrad(m, vec2(ll.x * s.x + uYaw / 360. + .5, .5 + ll.y * s.y), dFdx(ll) * s, dFdy(ll) * s).rgb;
      vec3 nn = cross(dFdx(vp), dFdy(vp)); float f = pow(max(0., 1. - abs(dot(nn / max(length(nn), 1e-9), normalize(-vp)))), 2.6) * (1. - uFlat); vec2 d = ll * 57.29578, w = max(fwidth(d), vec2(1e-3)), l = 1. - smoothstep(vec2(0.), w * 1.5, abs(d - floor(d / 30. + .5) * 30.)); l.x *= step(.12, cos(ll.y));
      c = mix(c, vec3(1.), uGrid * max(l.x, l.y) * .45); ${near ? 'c = c * mix(.55, 1., uFlat) + vec3(.30, .44, .95) * f * .9; gl_FragColor = vec4(c, uA * min(1., mix(.16, 1., uFlat) + f * .5));' : 'gl_FragColor = vec4(c + vec3(.10, .16, .34) * f, uA);'} }` })); m.frustumCulled = false; m.renderOrder = 5 + near; g.add(m); }
  scene.add(g); g.visible = false;
  g.put = (x, y, r, flat, yaw, grid, a = 1) => { g.position.set(x, y, 0); g.scale.setScalar(r); u.uFlat.value = flat; u.uYaw.value = yaw; u.uGrid.value = grid; u.uA.value = a; g.visible = a > .002; };
  return g;
}

export const turned = (yaw, pitch, roll = 0) => new THREE.Quaternion().setFromEuler(new THREE.Euler(pitch * D2R, -yaw * D2R, roll * D2R, 'XYZ'));
export const screen = p => { const v = p.clone().project(camera); return [(v.x + 1) * W / 2, (1 - v.y) * H / 2]; };
export const at = (x, y) => [W / 2 + x, H / 2 - y];                   // from the middle of the screen to the boards

// --- lines and words
export function line(c, points, color, width = 2, alpha = 1, closed = false) {
  if (alpha <= .003 || points.length < 2) return;
  c.save(); c.globalAlpha = alpha; c.strokeStyle = color; c.lineWidth = width; c.lineJoin = c.lineCap = 'round'; c.beginPath(); points.forEach((p, i) => i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1])); if (closed) c.closePath(); c.stroke(); c.restore();
}
export function arrow(c, x0, y0, x1, y1, color, width = 2, alpha = 1, head = 7) {
  const a = Math.atan2(y1 - y0, x1 - x0), l = Math.hypot(x1 - x0, y1 - y0), h = Math.min(head, l * .6); if (l < 1) return;
  line(c, [[x0, y0], [x1, y1]], color, width, alpha); line(c, [[x1 - h * Math.cos(a - .5), y1 - h * Math.sin(a - .5)], [x1, y1], [x1 - h * Math.cos(a + .5), y1 - h * Math.sin(a + .5)]], color, width, alpha);
}
export function disc(c, x, y, r, color, alpha = 1) { if (alpha <= .003) return; c.save(); c.globalAlpha = alpha; c.fillStyle = color; c.beginPath(); c.arc(x, y, r, 0, 7); c.fill(); c.restore(); }
export const font = (size, weight = 500) => `${weight} ${size}px ${size >= 30 ? 'Disp' : 'Txt'}`;
export function text(s, x, y, size, o = {}) {
  const c = o.on || ink; c.save(); c.globalAlpha = o.a ?? 1; c.font = font(size, o.weight); c.textAlign = o.align || 'center'; c.textBaseline = 'middle'; c.fillStyle = o.color || WHITE; c.letterSpacing = (o.space ?? (size >= 30 ? -.01 : .005)) * size + 'px';
  if (o.shadow !== false) { c.shadowColor = 'rgba(0,0,0,.75)'; c.shadowBlur = size * .45 * SCALE; } if (c.globalAlpha > .003) c.fillText(s, x, y); const w = c.measureText(s).width; c.restore(); return w;
}
export function pill(s, x, y, o = {}) {                               // a small label on dark glass
  const a = o.a ?? 1, z = o.size || 22, c = ink; if (a <= .003) return; c.save(); c.font = font(z); c.letterSpacing = .005 * z + 'px'; const dot = o.dot ? 20 : 0, w = c.measureText(s).width + z * 1.5 + dot, h = z * 1.85, l = o.align === 'left' ? x : o.align === 'right' ? x - w : x - w / 2;
  c.globalAlpha = a; c.fillStyle = 'rgba(9,11,18,.80)'; c.beginPath(); c.roundRect(l, y - h / 2, w, h, h / 2); c.fill(); c.strokeStyle = o.edge || 'rgba(255,255,255,.20)'; c.lineWidth = 1.2; c.stroke(); c.restore();
  if (dot) disc(ink, l + z * .75 + 5, y, 5.5, o.dot, a); text(s, l + z * .75 + dot, y + 1, z, { align: 'left', a, color: o.color || '#eef1f8', shadow: false }); return w;
}
export const note = (s, a = 1, y = 1040) => text(s, W / 2, y, 28, { a: a * .85, color: '#c9d0e0' });             // what the picture does not say by itself: a scale, a source
// a command typed into a white pill: it is there from `from`, typed until `done`
export function typed(s, t, from, done, to, y = 540) {
  const a = E(t, from, from + .5) * (1 - E(t, to - .4, to)); if (a < .003) return; const c = ink, z = 34, n = Math.round(clamp((t - from - .4) / (done - from - .4)) * s.length); c.save(); c.font = `500 ${z}px "DejaVu Sans Mono", monospace`; const w = c.measureText(s).width + 110, h = 92, x = W / 2 - w / 2, g = lerp(.94, 1, E(t, from, from + .6));
  c.translate(W / 2, y); c.scale(g, g); c.translate(-W / 2, -y); c.globalAlpha = a; c.shadowColor = 'rgba(150,190,255,.55)'; c.shadowBlur = 60 * SCALE; c.fillStyle = '#f7f8fb'; c.beginPath(); c.roundRect(x, y - h / 2, w, h, h / 2); c.fill(); c.shadowBlur = 0; c.fillStyle = '#12141c'; c.textBaseline = 'middle'; c.fillText(s.slice(0, n), x + 55, y + 2);
  if (t < done + .3 || Math.floor(t * 2) % 2) { c.fillStyle = '#e8894a'; c.fillRect(x + 57 + c.measureText(s.slice(0, n)).width, y - 21, 3.5, 42); } c.restore();
}
// a caption comes word by word out of a blur, and goes as a whole
export function caption(s, t, from, to, y = 968) {
  if (t < from || t > to) return; const c = ink, z = 60, words = s.split(' '); c.save(); c.font = font(z); c.letterSpacing = -.012 * z + 'px'; const gap = c.measureText(' ').width, w = words.map(v => c.measureText(v).width); let x = W / 2 - (w.reduce((a, b) => a + b) + gap * (w.length - 1)) / 2; c.restore();
  words.forEach((v, i) => { const u = E(t, from + i * .09, from + i * .09 + .7), a = u * (1 - E(t, to - .5, to)); c.save(); if (u < .999) c.filter = `blur(${(1 - u) * 9 * SCALE}px)`; text(v, x, y + (1 - u) * 8, z, { a, align: 'left' }); c.restore(); x += w[i] + gap; });
}

// --- stars to fly through: travel is how far, streak how long each is drawn, in pixels
const flight = (() => { const n = 1500, p = new Float32Array(n * 6), k = new Float32Array(n * 2); for (let i = 0; i < n; i++) { const a = rand(i) * 6.2832, r = 160 + 2300 * Math.sqrt(rand(i + .5)), z = rand(i + .25) * 9000; for (const j of [0, 1]) { p.set([r * Math.cos(a), r * Math.sin(a), z], i * 6 + j * 3); k[i * 2 + j] = j; } }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(p, 3)); g.setAttribute('k', new THREE.BufferAttribute(k, 1)); const u = { uGo: { value: 0 }, uLong: { value: 0 }, uA: { value: 0 } };
  const m = new THREE.LineSegments(g, new THREE.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: u, vertexShader: 'attribute float k; varying vec4 c; uniform float uGo, uLong, uA; void main(){ float z = mod(position.z + uGo, 9000.); c = vec4(mix(vec3(1., .80, .58), vec3(.62, .80, 1.), step(.5, fract(position.x * .37))) * 1.8, uA * smoothstep(0., 2500., z) * (1. - k * .9)); gl_Position = projectionMatrix * viewMatrix * vec4(position.xy, z - 6500. - k * uLong, 1.); }', fragmentShader: 'varying vec4 c; void main(){ gl_FragColor = c; }' })); m.frustumCulled = false; m.renderOrder = 3; scene.add(m); m.visible = false;
  return (go, long, a) => { u.uGo.value = go; u.uLong.value = long; u.uA.value = a; m.visible = a > .003; }; })();
// a flight whose fastest moment is at `peak`; long seconds from start to end
export const fly = (t, peak, long = 1.4, much = 1) => { const x = (t - peak) / (long / 2); if (Math.abs(x) >= 1) return 0; const v = (1 - x * x) ** 2; flight(5200 * E(x, -1, 1), 1500 * v, v * much); dark(1 - .5 * v); rush(.10 * v * much); return v; };

// --- a picture: the mean of `parts` moments, spread over half the time to the next one
export async function show(draw, t, parts = 1) {
  renderer.setRenderTarget(sum); renderer.setClearColor(0, 0); renderer.clear();
  for (let i = 0; i < parts; i++) {
    const s = t + (i / parts - .25) * (parts > 1 ? .5 / FPS : 0); time.value = s; night.value = 1; halo(0, 0, .6, 0); fade(1); flash(0); clean(0); soft(0); rush(0); zoom(); eye(); scene.traverse(o => { if (o.parent === scene && o.renderOrder > -100 && o.renderOrder < 900 || o.isGroup) o.visible = false; });
    for (const c of [glow, ink]) c.clearRect(0, 0, W, H);
    await draw(s); lit.tex.needsUpdate = true; composer.render(); part.m.value = composer.readBuffer.texture; part.k.value = 1 / parts; add(sum);
  }
  top.tex.needsUpdate = true; finish(null);
}
export const shot = async (name, type = 'image/png') => { const b = await new Promise(r => renderer.domElement.toBlob(r, type, .96)); await fetch('/' + name, { method: 'POST', body: b }); };
for (const [f, n, w] of [['InterDisplay-Medium', 'Disp', 500], ['InterDisplay-SemiBold', 'Disp', 600], ['Inter-Medium', 'Txt', 500], ['Inter-SemiBold', 'Txt', 600]]) document.fonts.add(await new FontFace(n, `url(/fonts/${f}.otf)`, { weight: w }).load());
