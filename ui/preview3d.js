/* 3D head preview of the Appearance section (Main tab). The game's own models are read by core/preview.py from the
   player's install; this only draws them. three.js (MIT, ui/vendor/three) is bundled, nothing is loaded from the web.
   Ordinary scripts, not ES modules (tools/three_classic.py): the page is opened as a file, with no local web server.
   window.HeadPreview.show(el, look): look = {woman, face, hair, beard, skinColor, hairColor} (save values).
   War horses (look.horse + the save's coat values) and ponies (look.pony + tex) are drawn whole by show().
   window.HeadPreview.portrait(look): a small WebP data URL of the head, for the troop list. */
(() => {
'use strict';
const {OrbitControls} = THREE;

const pieces = {}, textures = {};
let R = null;   // {renderer, scene, camera, controls, group, el}
let seq = 0;

// skin textures already carry a skin tone: the chosen colour is applied relative to this average tone
const SKIN_REF = [196, 156, 144];
const HAIR_GAIN = 2.2;   // hair / beard textures are dark grey: brighten so the colour reads like in game
const HAIR_ALPHA = 2.5, HAIR_CUT = 0.45;   // hair density: alpha x2.5, pixels under 0.45 dropped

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
function texture(path) {
  if (!path) return Promise.resolve(null);
  if (!textures[path]) textures[path] = call('preview_texture', path).then(url => new Promise(ok => {
    if (!url) return ok(null);
    new THREE.TextureLoader().load(url, t => { t.colorSpace = THREE.SRGBColorSpace; t.flipY = false; ok(t); }, undefined, () => ok(null));
  }));
  return textures[path];
}

function lights(scene) {
  scene.add(new THREE.HemisphereLight(0xfff4e8, 0x40342c, 1.6));
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(0.6, 2.4, 1.6); scene.add(key);
  const fill = new THREE.DirectionalLight(0xc8d4ff, 0.6); fill.position.set(-1.2, 1.6, 0.4); scene.add(fill);
}

function setup(el) {
  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  const scene = new THREE.Scene();
  lights(scene);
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
    const mat = new THREE.MeshStandardMaterial({map: await texture(m.texture), roughness: 0.75, metalness: 0});
    if (m.tint === 'skin') {
      const c = rgb(look.skinColor);
      mat.color.setRGB(...c.map((v, i) => Math.min(1.6, v / SKIN_REF[i])), THREE.SRGBColorSpace);
    } else if (m.tint === 'hair') {
      const c = rgb(look.hairColor);
      mat.color.setRGB(...c.map(v => Math.min(4, v / 255 * HAIR_GAIN)), THREE.SRGBColorSpace);
    }
    if (m.alpha) {
      // hair and beard are cards with thin, soft-edged strands: drawn as is they look see-through. Strengthen the
      // texture's alpha and cut it (no blending), so the hair reads as a solid mass like in game
      mat.side = THREE.DoubleSide; mat.alphaTest = HAIR_CUT;
      mat.onBeforeCompile = sh => { sh.fragmentShader = sh.fragmentShader.replace('#include <alphatest_fragment>',
        `diffuseColor.a = clamp(diffuseColor.a * ${HAIR_ALPHA.toFixed(2)}, 0.0, 1.0);\n#include <alphatest_fragment>`); };
      mat.customProgramCacheKey = () => 'hair-opaque';
    }
    const mesh = new THREE.Mesh(g, mat);
    if (offset) mesh.position.set(...offset);
    out.push(mesh);
  }
  return out;
}

async function headMeshes(look) {
  const [face, hair, beard] = await Promise.all([
    piece('face', look.woman, look.face),
    look.hair >= 0 ? piece('hair', look.woman, look.hair, look.face) : null,   // the face's prefab places the hair
    !look.woman && look.beard >= 0 ? piece('beard', false, look.beard) : null]);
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
    renderer.setPixelRatio(1); renderer.setSize(PORTRAIT_SIZE, PORTRAIT_SIZE);
    const scene = new THREE.Scene(); lights(scene);
    const group = new THREE.Group(); scene.add(group);
    PR = {renderer, scene, group, camera: new THREE.PerspectiveCamera(20, 1, 0.05, 20)};
  }
  const {face, meshes} = look.horse || look.pony ? await animalMeshes(look) : await headMeshes(look);
  for (const c of [...PR.group.children]) { PR.group.remove(c); c.geometry.dispose(); c.material.dispose(); }
  meshes.forEach(m => PR.group.add(m)); mirror(PR.group, look);
  const cam = window.PORTRAIT_CAM[look.horse ? 'horse' : look.pony ? 'pony' : 'human'];
  const t = face.head.map((v, i) => v * PR.group.scale.getComponent(i) + cam.look[i]);
  PR.camera.position.set(t[0] + cam.from[0], t[1] + cam.from[1], t[2] + cam.from[2]); PR.camera.lookAt(...t);
  PR.renderer.render(PR.scene, PR.camera);
  return PR.renderer.domElement.toDataURL('image/webp', 0.85);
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
    meshes.forEach(m => R.group.add(m)); mirror(R.group, look);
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
        R.camera.position.set(0.18, y + 0.03, 0.70);
        R.controls.minPolarAngle = R.controls.maxPolarAngle = Math.acos(0.03 / Math.hypot(0.18, 0.03, 0.70));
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
