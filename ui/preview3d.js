/* 3D head preview of the Appearance section (Main tab). The game's own models are read by core/preview.py from the
   player's install; this only draws them. three.js (MIT, ui/vendor/three) is bundled, nothing is loaded from the web.
   Ordinary scripts, not ES modules (tools/three_classic.py): the page is opened as a file, with no local web server.
   window.HeadPreview.show(el, look): look = {woman, face, hair, beard, skinColor, hairColor,
   tattoo, tattooColor, warpaint, warpaintColor} (save values).
   War horses (look.horse + the save's coat values) and ponies (look.pony + tex) are drawn whole by show().
   window.HeadPreview.portrait(look): a small WebP data URL of the head, for the troop list. */
(() => {
'use strict';
const {OrbitControls} = THREE;

const pieces = {}, textures = {};
let R = null;   // {renderer, scene, camera, controls, group, el}
let seq = 0;

// The game's 3D space is left handed (h3d.Camera.rightHanded is never set) and three.js is right handed: drawn as they
// are, the models come out as in a mirror (a scar on the wrong cheek). The group is turned
// over across the body (x; z for the pony, whose model faces +x), so every head still faces the same way on screen.
const mirror = (group, look) => group.scale.set(look.pony ? 1 : -1, 1, look.pony ? -1 : 1);

const rgb = v => [(v >> 16) & 255, (v >> 8) & 255, v & 255];

async function call(name, ...args) {
  const r = await window.pywebview.api[name](...args);
  if (r && r.ok === false) throw new Error(r.error);
  return r;
}
function piece(kind, woman, n, face = null) {
  const k = `${kind}:${woman ? 'W' : 'M'}:${n}:${face}`;
  if (!pieces[k]) pieces[k] = call('preview_piece', kind, woman, n, face).catch(e => { delete pieces[k]; throw e; });
  return pieces[k];
}
// Textures come as the game ships them (DXT1 / DXT5 with their smaller copies) and go straight to the graphics card.
function readDDS(url) {
  const bin = atob(url.slice(url.indexOf(',') + 1)), b = new Uint8Array(bin.length);
  for (let i = 0; i < b.length; i++) b[i] = bin.charCodeAt(i);
  const v = new DataView(b.buffer), dxt5 = b[87] === 53, block = dxt5 ? 16 : 8, mips = [];
  let h = v.getUint32(12, true), w = v.getUint32(16, true), at = 128;
  for (let n = Math.max(1, v.getUint32(28, true)); n > 0; n--) {
    const size = Math.max(1, w + 3 >> 2) * Math.max(1, h + 3 >> 2) * block;
    if (at + size > b.length) break;
    mips.push({data: b.subarray(at, at + size), width: w, height: h});
    at += size; w = Math.max(1, w >> 1); h = Math.max(1, h >> 1);
  }
  const t = new THREE.CompressedTexture(mips, mips[0].width, mips[0].height,
    dxt5 ? THREE.RGBA_S3TC_DXT5_Format : THREE.RGBA_S3TC_DXT1_Format);
  t.minFilter = mips.length > 1 ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter;
  return t;
}
let packed = null;   // can this graphics card read DXT textures?
function canDXT() {
  if (packed === null) {
    const gl = document.createElement('canvas').getContext('webgl2');
    packed = !!(gl && gl.getExtension('WEBGL_compressed_texture_s3tc'));
    if (gl) { const x = gl.getExtension('WEBGL_lose_context'); if (x) x.loseContext(); }
  }
  return packed;
}
// Every texture is read as plain numbers: the game mixes its colours before they turn linear.
function texture(path) {
  if (!path) return Promise.resolve(null);
  if (!textures[path]) textures[path] = call('preview_texture', path, !canDXT()).then(url => {
    if (!url) return null;
    const done = t => { t.colorSpace = THREE.NoColorSpace; t.flipY = false; t.anisotropy = 8; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.needsUpdate = true; return t; };
    if (url.startsWith('data:image/vnd-ms.dds')) return done(readDDS(url));
    return new Promise(ok => new THREE.TextureLoader().load(url, t => ok(done(t)), undefined, () => ok(null)));
  });
  return textures[path];
}

// tattoo / war paint: black and white masks in the face's UVs (ent.UnitView.applySkin), painted over the tinted skin
async function faceMarks(look) {
  const s = look.woman ? 'W' : 'M', marks = [];
  for (const [path, n, c] of [['Tattoo/Tattoo', look.tattoo, look.tattooColor], ['Warpaint/', look.warpaint, look.warpaintColor]]) {
    const t = n > 0 ? await texture(`chars/Face/${path}${n}_${s}.png`) : null;
    if (t) marks.push([t, new THREE.Vector3(...rgb(c).map(v => v / 255))]);
  }
  return marks;
}

/* The game's own shaders, read from hlboot.dat:
   gfx.shader.ColorizeShader  colour = mix(texture * chosen colour, texture, alpha of the gloss texture): the alpha
                              keeps eyes, teeth and jewellery as they are
   prefab.TattooShader        mix(pixel, colour, length(mask))
   h3d.shader.pbr.PropsTexture  metalness = r, roughness = 1 - g * g, occlusion = b
   and the colour turns linear as its square. Light through the skin (prefab.SSSFleshLightingShader) is a simpler
   version here: the edge of the shadow turns soft and warm. */
function gameMaterial({map, normal, props, tint, marks = [], alpha, skin}) {
  const mat = new THREE.MeshStandardMaterial({map, normalMap: normal, roughness: 0.75, metalness: 0});
  if (alpha) { mat.side = THREE.DoubleSide; }
  mat.onBeforeCompile = sh => {
    sh.uniforms.propsMap = {value: props}; sh.uniforms.tint = {value: tint || new THREE.Vector3(1, 1, 1)};
    marks.forEach(([t, c], i) => { sh.uniforms['markMap' + i] = {value: t}; sh.uniforms['markColor' + i] = {value: c}; });
    const put = (a, b) => { sh.fragmentShader = sh.fragmentShader.replace(`#include <${a}>`, b); };
    put('map_fragment', `
      vec4 gProps = ${props ? 'texture2D(propsMap, vMapUv)' : 'vec4(0.0, 0.5, 1.0, 0.0)'};
      ${map ? `vec4 gTex = texture2D(map, vMapUv${alpha ? ', -0.7' : ''});` : 'vec4 gTex = vec4(1.0);'}
      vec3 gCol = ${tint ? 'mix(gTex.rgb * tint, gTex.rgb, gProps.a)' : 'gTex.rgb'};
      ${marks.map((_, i) => `gCol = max(mix(gCol, markColor${i}, length(texture2D(markMap${i}, vMapUv).rgb)), 0.0);`).join('\n')}
      diffuseColor.rgb = gCol * gCol;
      ${alpha ? 'if (gTex.a < 0.45) discard;' : ''}`);
    put('roughnessmap_fragment', 'float roughnessFactor = clamp(1.0 - gProps.g * gProps.g, 0.05, 1.0);');
    put('metalnessmap_fragment', 'float metalnessFactor = gProps.r;');
    put('aomap_fragment', `reflectedLight.indirectDiffuse *= gProps.b; reflectedLight.indirectSpecular *= gProps.b;`);
    // hair shines in its own colour, along the strand (ent.UnitView.addAnisotropy), so it stays dark from every side:
    // here without the white gloss an ordinary surface gets at its edges, which turned dark hair grey
    if (alpha) put('lights_physical_fragment', `#include <lights_physical_fragment>
      material.specularColor *= ${tint ? 'tint * tint' : 'vec3(1.0)'} * gProps.b * PREVIEW_HAIR; material.specularF90 = ${tint ? 'dot(tint * tint, vec3(0.3333)) * 0.1' : '0.1'}; material.roughness = max(material.roughness, 0.6);`.replace('PREVIEW_HAIR', (window.PREVIEW_LIGHT.hair).toFixed(2)));
    if (skin) put('lights_fragment_end', `#include <lights_fragment_end>
      { float gN = dot(normal, directionalLights[0].direction);
        float gW = clamp((gN + 0.4) / 1.4, 0.0, 1.0) - clamp(gN, 0.0, 1.0);
        reflectedLight.directDiffuse += max(gW, 0.0) * directionalLights[0].color * diffuseColor.rgb * RECIPROCAL_PI * vec3(0.6, 0.27, 0.2); }`);
    sh.fragmentShader = 'uniform sampler2D propsMap;\nuniform vec3 tint;\n' +
      marks.map((_, i) => `uniform sampler2D markMap${i};\nuniform vec3 markColor${i};\n`).join('') + sh.fragmentShader;
  };
  mat.customProgramCacheKey = () => ['game', !!map, !!props, !!tint, marks.length, !!alpha, !!skin].join();
  return mat;
}

// the game's filmic curve (h3d.shader.pbr.ToneMapping) with the numbers of its character creation scene
THREE.ShaderChunk.tonemapping_pars_fragment = THREE.ShaderChunk.tonemapping_pars_fragment.replace(
  'vec3 CustomToneMapping( vec3 color ) { return color; }',
  'vec3 CustomToneMapping( vec3 color ) { color *= toneMappingExposure; return saturate((color * (3.64 * color + 0.03)) / (color * (1.21 * color + 1.63) + 0.04)); }');

const LIGHT = window.PREVIEW_LIGHT = {key: 3.4, fill: 0.9, rim: 1.3, env: 0.55, exposure: 0.62, hair: 0.5};
function lights(scene, renderer) {
  const dir = (c, i, x, y, z) => { const l = new THREE.DirectionalLight(c, i); l.position.set(x, y, z); scene.add(l, l.target); return l; };
  const key = dir(0xfffaf6, LIGHT.key, 1.1, 1.5, 2.0);   // warm, from the front
  key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.normalBias = 0.004; key.shadow.bias = -0.0006; key.shadow.radius = 3;
  dir(0xf4ecec, LIGHT.fill, -1.8, 0.3, 1.2);
  dir(0xc4e2ff, LIGHT.rim, -1.0, 1.4, -2.0);             // cold, from behind, as in the game's scene
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.CustomToneMapping; renderer.toneMappingExposure = LIGHT.exposure;
  // soft light all around, for the gloss: a dim room with a bright ceiling
  const room = new THREE.Scene(), pm = new THREE.PMREMGenerator(renderer);
  const wall = (c, x, y, z, w, h) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({color: c, side: THREE.DoubleSide})); m.position.set(x, y, z); m.lookAt(0, 0, 0); room.add(m); };
  room.background = new THREE.Color(0.32, 0.32, 0.34);
  wall(new THREE.Color(2.4, 2.4, 2.45), 0, 5, 1, 7, 7); wall(new THREE.Color(1.6, 1.55, 1.5), 4, 2, 4, 3, 4); wall(new THREE.Color(0.10, 0.09, 0.08), 0, -4, 0, 12, 12);
  scene.environment = pm.fromScene(room, 0.04).texture; pm.dispose();
  scene.userData = {key, dir: key.position.clone()};
  return key;
}
// the shadow covers just what is drawn
function aim(scene, group) {
  const box = new THREE.Box3().setFromObject(group), c = box.getCenter(new THREE.Vector3()), r = box.getSize(new THREE.Vector3()).length() / 2;
  for (const l of scene.children) if (l.isDirectionalLight) {
    if (!l.userData.from) l.userData.from = l.position.clone().normalize();
    l.target.position.copy(c); l.position.copy(c).addScaledVector(l.userData.from, r * 3); l.target.updateMatrixWorld();
  }
  const cam = scene.userData.key.shadow.camera;
  cam.left = cam.bottom = -r; cam.right = cam.top = r; cam.near = r; cam.far = r * 5; cam.updateProjectionMatrix();
}

function setup(el) {
  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
  renderer.setPixelRatio((window.devicePixelRatio || 1) * 2);   // thin strands of hair: drawn at twice the size
  const scene = new THREE.Scene();
  lights(scene, renderer);
  const camera = new THREE.PerspectiveCamera(28, 1, 0.05, 20);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false; controls.minDistance = 0.35; controls.maxDistance = 1.0;
  // turn around only: the body is cut under the neck, looking from above or below would show the cut
  controls.addEventListener('change', () => renderer.render(scene, camera));
  const group = new THREE.Group(); scene.add(group);
  R = {renderer, scene, camera, controls, group, el: null, head: null};
}

function attach(el) {
  if (!R) setup(el);
  if (R.el !== el) {
    el.innerHTML = '';
    el.appendChild(R.renderer.domElement);
    R.el = el;
  }
  const w = el.clientWidth || 260, h = el.clientHeight || 300;
  R.renderer.setSize(w, h);
  R.camera.aspect = w / h; R.camera.updateProjectionMatrix();
}

async function buildMeshes(data, tint, look, offset) {
  const out = [];
  for (const m of data.meshes) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(m.positions, 3));
    if (m.normals.length) g.setAttribute('normal', new THREE.Float32BufferAttribute(m.normals, 3)); else g.computeVertexNormals();
    if (m.uvs.length) g.setAttribute('uv', new THREE.Float32BufferAttribute(m.uvs, 2));
    g.setIndex(m.indexes);
    const [map, normal, props] = await Promise.all([texture(m.texture), texture(m.normal), texture(m.props)]);
    const c = m.tint === 'skin' ? look.skinColor : m.tint === 'hair' ? look.hairColor : null;
    const mat = gameMaterial({map, normal, props, alpha: m.alpha, skin: m.tint === 'skin',
      tint: c === null ? null : new THREE.Vector3(...rgb(c).map(v => v / 255)),
      marks: m.tint === 'skin' && /Face/.test(m.texture || '') ? await faceMarks(look) : []});
    const mesh = new THREE.Mesh(g, mat);
    mesh.castShadow = mesh.receiveShadow = true;
    if (m.alpha) mesh.customDepthMaterial = new THREE.MeshDepthMaterial({depthPacking: THREE.RGBADepthPacking, map, alphaTest: 0.5});
    if (offset) mesh.position.set(...offset);
    out.push(mesh);
  }
  return out;
}

async function headMeshes(look) {
  const [face, hair, beard] = await Promise.all([
    piece('face', look.woman, look.face),
    look.hair >= 0 ? piece('hair', look.woman, look.hair, look.face) : null,   // the face's prefab places the hair
    !look.woman && look.beard >= 0 ? piece('beard', false, look.beard, look.face) : null   // the face's joints place the beard
  ]);
  const meshes = [...await buildMeshes(face, 'skin', look),
    ...(hair ? await buildMeshes(hair, 'hair', look, face.head) : []),
    ...(beard ? await buildMeshes(beard, 'hair', look) : [])];
  return {face, meshes};
}

// troop list portraits: one small renderer of its own, the models and textures shared with the preview
const PORTRAIT_SIZE = 96;   // pixels drawn (shown at 32)
// camera: [offset from the head joint looked at], [camera position relative to that point]
const CAM_HUMAN = {look: [0, 0.045, 0], from: [0.2, 0.025, 0.84]};
const CAM_HORSE = {look: [0, -0.06, 0.16], from: [2.4, 0.35, 1.45]};   // left profile, ears to muzzle
const CAM_PONY = {look: [0.10, -0.05, 0], from: [1.0, 0.25, -1.65]};    // the pony model faces +x
window.PORTRAIT_CAM = {human: CAM_HUMAN, horse: CAM_HORSE, pony: CAM_PONY};   // tuning from the dev console
let PR = null;
const animals = {};
// war horse / pony with its coat (core/preview.py animal): head only, or the whole animal (body)
async function animalMeshes(look, body = false) {
  const k = [look.pony ? 'P' + look.tex : 'H', look.coatColor, look.coatPattern, look.patternColor, look.faceMark,
    look.legMark, body ? 1 : 0].join('_');
  if (!animals[k]) animals[k] = call('preview_animal', look, body).catch(e => { delete animals[k]; throw e; });
  const data = await animals[k];
  return {face: data, meshes: await buildMeshes(data, null, look)};
}
async function portrait(look) {
  if (!PR) {
    const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true, preserveDrawingBuffer: true});
    renderer.setPixelRatio(1); renderer.setSize(PORTRAIT_SIZE * 4, PORTRAIT_SIZE * 4);
    const scene = new THREE.Scene(); lights(scene, renderer);
    const group = new THREE.Group(); scene.add(group);
    PR = {renderer, scene, group, camera: new THREE.PerspectiveCamera(20, 1, 0.05, 20)};
  }
  const {face, meshes} = look.horse || look.pony ? await animalMeshes(look) : await headMeshes(look);
  for (const c of [...PR.group.children]) { PR.group.remove(c); c.geometry.dispose(); c.material.dispose(); }
  meshes.forEach(m => PR.group.add(m)); mirror(PR.group, look); aim(PR.scene, PR.group);
  const cam = window.PORTRAIT_CAM[look.horse ? 'horse' : look.pony ? 'pony' : 'human'];
  const t = face.head.map((v, i) => v * PR.group.scale.getComponent(i) + cam.look[i]);
  PR.camera.position.set(t[0] + cam.from[0], t[1] + cam.from[1], t[2] + cam.from[2]); PR.camera.lookAt(...t);
  PR.renderer.render(PR.scene, PR.camera);
  // drawn four times larger and brought down by halves, for clean hair
  let from = PR.renderer.domElement;
  for (const k of [2, 1]) {
    const c = document.createElement('canvas'); c.width = c.height = PORTRAIT_SIZE * k;
    const g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(from, 0, 0, c.width, c.height);
    from = c;
  }
  return from.toDataURL('image/webp', 0.85);
}

async function show(el, look) {
  const my = ++seq;
  attach(el);
  el.classList.add('loading');
  try {
    const animal = look.horse || look.pony;
    const {face, meshes} = animal ? await animalMeshes(look, true) : await headMeshes(look);
    if (my !== seq) return;   // a newer look was asked meanwhile
    for (const c of [...R.group.children]) { R.group.remove(c); c.geometry.dispose(); c.material.dispose(); }
    meshes.forEach(m => R.group.add(m)); mirror(R.group, look); aim(R.scene, R.group);
    if (animal) {   // the whole animal from its left side, a little from above; turns around like the head
      const [a, b] = face.box, c = a.map((v, i) => (v + b[i]) / 2 * R.group.scale.getComponent(i));
      const size = Math.max(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
      const key = (look.pony ? 'pony' : 'horse') + size.toFixed(2);
      if (R.head !== key) {
        R.head = key;
        const d = size * 2.3, side = look.pony ? [0, 0, -1] : [1, 0, 0];
        R.controls.minDistance = size * 1.2; R.controls.maxDistance = size * 3.5;
        R.controls.target.set(...c);
        R.camera.position.set(c[0] + side[0] * d, c[1] + d * 0.25, c[2] + side[2] * d);
        R.controls.minPolarAngle = R.controls.maxPolarAngle = Math.acos(0.25 / Math.hypot(1, 0.25));
      }
    } else {
      const y = face.head[1] + 0.05;
      if (typeof R.head !== 'number' || Math.abs(R.head - y) > 0.001) {   // keep the angle while editing the same head
        R.head = y;
        R.controls.minDistance = 0.35; R.controls.maxDistance = 1.0;
        R.controls.target.set(0, y, 0);
        R.camera.position.set(0.20, y + 0.03, 0.80);
        R.controls.minPolarAngle = R.controls.maxPolarAngle = Math.acos(0.03 / Math.hypot(0.20, 0.03, 0.80));
      }
    }
    R.controls.update();
    R.renderer.render(R.scene, R.camera);
  } catch (e) {
    el.innerHTML = `<div class="dim" style="padding:10px;font-size:12px">Preview unavailable: ${String(e.message || e)}</div>`;
    R.el = null;
  } finally {
    el.classList.remove('loading');
  }
}

window.HeadPreview = {show, portrait};
window.dispatchEvent(new Event('headpreviewready'));
})();
