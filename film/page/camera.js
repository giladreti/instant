// The camera of the user's older film (look360, source_v3/film.js), lit the same way: a rounded body, an orange band, and two domes that show what each lens sees.
import { THREE, scene, renderer } from '/page/engine.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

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
      fragmentShader: `varying vec3 n, e; varying vec2 q; uniform sampler2D m; uniform float uFlip, uWake; void main(){ vec3 N = normalize(n), V = normalize(-e); float f = pow(max(0., 1. - max(dot(N, V), 0.)), 3.);
        vec2 r = q * .40 * (1. + .12 * dot(q, q)) + N.xy * .02; vec3 c = texture2D(m, vec2(.5 + uFlip * r.x, .5 + uFlip * r.y)).rgb;
        c *= smoothstep(1., .62, length(q)) * .85 * uWake; c += vec3(.25, .38, .9) * f * mix(1.1, .35, uWake); vec3 L = normalize(vec3(-.4, .8, .5)); c += vec3(1.3) * pow(max(dot(reflect(-L, N), V), 0.), 180.);
        c += vec3(.55, .35, .9) * .10 * pow(max(dot(reflect(-normalize(vec3(.7, -.3, .6)), N), V), 0.), 20.); gl_FragColor = vec4(c, 1.); }` })));
    dome.rotation.x = s * Math.PI / 2; dome.position.z = s * .135;
  }
  const lamps = new THREE.Group(); for (const [c, k, p] of [[0xffd9c2, 3.2, [-3, 3, 4]], [0x6f9bff, 4, [4, 1.5, -3]]]) { const l = new THREE.DirectionalLight(c, k); l.position.set(...p); lamps.add(l); }        // a warm one before it, a blue one behind
  scene.add(lamps); scene.add(g); g.visible = false;
  g.put = (x, y, size, turn, tilt = 0) => { g.position.set(x, y, 0); g.scale.setScalar(size); g.rotation.set(tilt * Math.PI / 180, turn * Math.PI / 180, 0); lamps.visible = g.visible = size > 1; g.updateMatrixWorld(); return g; };
  g.wake = v => { wake.value = v; };                 // how much of the picture is in the domes
  g.lens = s => new THREE.Vector3(0, 0, s * .2).applyMatrix4(g.matrixWorld);          // -1 front, 1 rear
  return g;
}
