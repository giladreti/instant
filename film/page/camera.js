// The camera of the user's older film (look360, source_v3/film.js), lit the same way: a rounded body, an orange band, and two domes that show what each lens sees.
import { THREE, scene, renderer } from '/page/engine.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

// what is seen in the glass at q, -1 to 1 over the dome. free goes from 0 to 1 when the picture leaves it: what belongs to the glass (its bend, the dark rim, the lights on it) stays behind, and the circle is there as the clip has it. lit: 0 on the inner side, which has no lights
const GLASS = `vec3 inGlass(sampler2D m, vec2 q, float flip, vec3 N, vec3 V, float wake, float free, float lit){ float f = pow(max(0., 1. - max(dot(N, V), 0.)), 3.);
  vec2 r = q * mix(.40 * (1. + .12 * dot(q, q)), .488, free) + N.xy * .02 * (1. - free); vec3 c = texture2D(m, vec2(.5 + flip * r.x, .5 + flip * r.y)).rgb;
  c *= mix(smoothstep(1., .62, length(q)) * .85, 1., free) * wake; vec3 g = vec3(.25, .38, .9) * f * mix(1.1, .35, wake); vec3 L = normalize(vec3(-.4, .8, .5)); g += vec3(1.3) * pow(max(dot(reflect(-L, N), V), 0.), 180.);
  g += vec3(.55, .35, .9) * .10 * pow(max(dot(reflect(-normalize(vec3(.7, -.3, .6)), N), V), 0.), 20.); return c + g * (1. - free) * lit; }`;

// front and rear are textures of the two lens pictures. put(x, y, size, turn): pixels from the middle of the screen to the lenses; size is about 0.8 of its height; turn in degrees,
// 180 has the front lens look at us, 90 has it look to the left
export function cameraBody(front, rear) {
  const wake = { value: 1 }, g = new THREE.Group(), env = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), .03).texture;
  const metal = o => new THREE.MeshPhysicalMaterial({ envMap: env, envMapIntensity: .35, ...o }), add = m => { g.add(m); return m; };
  const shell = metal({ color: 0x14161b, roughness: .42, metalness: .55, clearcoat: .5, clearcoatRoughness: .3 }), trim = metal({ color: 0x05060a, roughness: .22, metalness: .85, clearcoat: 1 });
  add(new THREE.Mesh(new RoundedBoxGeometry(.46, 1.22, .26, 8, .075), shell)).position.y = -.26;
  add(new THREE.Mesh(new RoundedBoxGeometry(.462, .007, .262, 4, .0034), new THREE.MeshBasicMaterial({ color: new THREE.Color(1.15, .5, .3) }))).position.y = -.30;
  for (const s of [-1, 1]) {
    add(new THREE.Mesh(new THREE.TorusGeometry(.178, .016, 24, 96), trim)).position.z = s * .134;
    const base = add(new THREE.Mesh(new THREE.CylinderGeometry(.178, .19, .03, 96), trim)); base.rotation.x = Math.PI / 2; base.position.z = s * .125;
    const dome = add(new THREE.Mesh(new THREE.SphereGeometry(.172, 96, 48, 0, 2 * Math.PI, 0, Math.PI / 2), new THREE.ShaderMaterial({ uniforms: { m: { value: s < 0 ? front : rear }, uFlip: { value: s < 0 ? -1 : 1 }, uWake: wake },
      vertexShader: 'varying vec3 n, e; varying vec2 q; void main(){ q = position.xz / .172; vec4 m = modelViewMatrix * vec4(position * vec3(1., .72, 1.), 1.); e = m.xyz; n = normalMatrix * normal; gl_Position = projectionMatrix * m; }',
      fragmentShader: `varying vec3 n, e; varying vec2 q; uniform sampler2D m; uniform float uFlip, uWake; ${GLASS} void main(){ gl_FragColor = vec4(inGlass(m, q, uFlip, normalize(n), normalize(-e), uWake, 0., 1.), 1.); }` })));
    dome.rotation.x = s * Math.PI / 2; dome.position.z = s * .135;
  }
  const lamps = new THREE.Group(); for (const [c, k, p] of [[0xffd9c2, 3.2, [-3, 3, 4]], [0x6f9bff, 4, [4, 1.5, -3]]]) { const l = new THREE.DirectionalLight(c, k); l.position.set(...p); lamps.add(l); }        // a warm one before it, a blue one behind
  scene.add(lamps); scene.add(g); g.visible = false;
  g.put = (x, y, size, turn, tilt = 0) => { g.position.set(x, y, 0); g.scale.setScalar(size); g.rotation.set(tilt * Math.PI / 180, turn * Math.PI / 180, 0); lamps.visible = g.visible = size > 1; g.updateMatrixWorld(); return g; };
  g.wake = v => { wake.value = v; };                 // how much of the picture is in the domes
  return g;
}

// The picture of one lens as a skin of light that comes off its dome; s: -1 front, 1 rear. At way 0 it lies on the glass and looks the same, at way 1 it is the flat circle of size pixels round (x, y), turned by `turn` (radians).
// way: along the path, which begins on the lens's axis; grow, face, flat, free: how far it has its final size, looks where it will look, is flat, and is rid of the glass; tie: the light between the rim of the glass and its own
export function skin(tex, s) {
  const u = { m: { value: tex }, uFlip: { value: s }, uBulge: { value: 1 }, uFree: { value: 0 }, uR: { value: 1 } }, R = .172, dome = new THREE.SphereGeometry(1, 96, 48, 0, 2 * Math.PI, 0, Math.PI / 2).rotateX(Math.PI / 2);
  const m = new THREE.Mesh(dome, new THREE.ShaderMaterial({ transparent: true, side: THREE.DoubleSide, uniforms: u,
    vertexShader: `varying vec3 n, e; varying vec2 a; varying float h; uniform float uBulge, uFree; void main(){ a = position.xy * (1. + .004 * uFree); h = position.z * .72 * uBulge; vec4 v = modelViewMatrix * vec4(a, h, 1.); e = v.xyz; n = mat3(modelViewMatrix) * mix(vec3(0., 0., 1.), position, uBulge); gl_Position = projectionMatrix * v; }`,
    fragmentShader: `varying vec3 n, e; varying vec2 a; varying float h; uniform sampler2D m; uniform float uFlip, uFree, uR; ${GLASS}
      void main(){ vec3 c = inGlass(m, uFlip * vec2(a.x, -a.y), uFlip, normalize(n), normalize(-e), 1., uFree, gl_FrontFacing ? 1. : 0.); if (!gl_FrontFacing) c *= .55; float d = (length(a) - 1. - h) * uR, w = max(fwidth(d), .001);
        gl_FragColor = vec4(mix(c, vec3(1.), .6 * uFree * smoothstep(-2.2 * w, -w, d)), mix(1., smoothstep(0., -w, d), uFree)); }` }));
  const t = { m: { value: tex }, uFlip: { value: s }, uFrom: { value: new THREE.Matrix4() }, uTo: { value: m.matrixWorld }, uA: { value: 0 } }, tube = new THREE.CylinderGeometry(1, 1, 1, 128, 24, true);
  const cone = new THREE.Mesh(tube, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: t,
    vertexShader: `varying vec3 e; varying vec2 a; varying float k; uniform mat4 uFrom, uTo; void main(){ a = position.xz; k = position.y + .5; vec4 v = viewMatrix * mix(uFrom * vec4(a, 0., 1.), uTo * vec4(a, 0., 1.), k); e = v.xyz; gl_Position = projectionMatrix * v; }`,
    fragmentShader: `varying vec3 e; varying vec2 a; varying float k; uniform sampler2D m; uniform float uFlip, uA; void main(){ vec3 N = normalize(cross(dFdx(e), dFdy(e))); float thick = abs(dot(N, normalize(e)));
      vec3 c = textureLod(m, .5 + normalize(a) * vec2(1., -1.) * .36, 5.).rgb; gl_FragColor = vec4((c * .8 + vec3(.10, .16, .30)) * uA * thick * mix(1., .25, k), 1.); }` }));
  for (const o of [m, cone]) { o.frustumCulled = false; o.visible = false; scene.add(o); } m.renderOrder = 10; cone.renderOrder = 11;
  const mix = (a, b, k) => a + (b - a) * k, V = (...a) => new THREE.Vector3(...a);
  m.leave = (body, [x, y, size, turn], { way, grow, face, flat, free, tie }) => {
    const k = body.scale.x, from = V(0, 0, s * .135).applyMatrix4(body.matrixWorld), axis = V(0, 0, s).transformDirection(body.matrixWorld), to = V(x, y, 0), near = from.clone().addScaledVector(axis, .55 * k), a = body.rotation.y - (s < 0 ? Math.PI : 0);
    t.uFrom.value.compose(from, new THREE.Quaternion().setFromEuler(new THREE.Euler(body.rotation.x, a, 0)), V(R * k, R * k, R * k));
    m.position.copy(from).multiplyScalar((1 - way) ** 2).addScaledVector(near, 2 * way * (1 - way)).addScaledVector(to, way * way);
    m.rotation.set(body.rotation.x * (1 - face), mix(a, turn, face), 0); m.scale.setScalar(mix(R * k, size / 2, grow)); m.updateMatrixWorld();
    u.uBulge.value = 1 - flat; u.uFree.value = free; u.uR.value = m.scale.x; t.uA.value = tie; m.visible = true; cone.visible = tie > .002; };
  return m;
}
