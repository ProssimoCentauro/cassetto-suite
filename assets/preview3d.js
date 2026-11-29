/* A 3D model turned around in a small three.js view: glTF / GLB and OBJ (three.js r187, Plastico's copy).
 * mount(box, key, ext) draws the asset `key` into `box` and returns a function that takes the view down again.
 * A glTF's own files (its .bin, its textures) are asked for next to it, in the same place and folder. */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';

const fileUrl = (key) => `/api/assets/file?key=${encodeURIComponent(key)}`;

export function mount(box, key, ext, onInfo) {
  const canvas = document.createElement('canvas'); canvas.className = 'three'; box.append(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 1000);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 2.4); sun.position.set(3, 5, 4); scene.add(sun);
  const controls = new OrbitControls(camera, canvas); controls.enableDamping = true; controls.autoRotate = true; controls.autoRotateSpeed = 1.2;
  controls.addEventListener('start', () => { controls.autoRotate = false; });
  const dir = key.slice(0, key.lastIndexOf('/') + 1);
  const manager = new THREE.LoadingManager();
  manager.setURLModifier((url) => {
    if (/^(data:|blob:)/.test(url) || url.includes('/api/assets/file?')) return url;
    const name = decodeURIComponent(url.replace(/^.*\/api\/assets\//, '').replace(/^\.\//, ''));
    return fileUrl(dir + name);
  });
  let stopped = false;
  const fit = (obj) => {
    const b = new THREE.Box3().setFromObject(obj); const size = b.getSize(new THREE.Vector3()); const c = b.getCenter(new THREE.Vector3());
    const r = Math.max(size.x, size.y, size.z) || 1;
    obj.position.sub(c);
    camera.near = r / 100; camera.far = r * 100; camera.updateProjectionMatrix();
    camera.position.set(r * 1.5, r * 1.0, r * 1.9); controls.target.set(0, 0, 0); controls.update();
    let tris = 0, meshes = 0;
    obj.traverse((o) => { if (o.isMesh) { meshes++; const g = o.geometry; tris += g.index ? g.index.count / 3 : (g.attributes.position ? g.attributes.position.count / 3 : 0); } });
    if (onInfo) onInfo({ meshes, triangles: Math.round(tris), size: [size.x, size.y, size.z].map((v) => +v.toFixed(3)) });
  };
  const fail = (e) => { if (onInfo) onInfo({ error: (e && e.message) || String(e) }); };
  if (ext === '.glb' || ext === '.gltf') {
    const l = new GLTFLoader(manager);
    l.load(fileUrl(key), (g) => { if (stopped) return; scene.add(g.scene); fit(g.scene); }, undefined, fail);
  } else if (ext === '.obj') {
    new OBJLoader(manager).load(fileUrl(key), (o) => {
      if (stopped) return;
      o.traverse((m) => { if (m.isMesh) m.material = new THREE.MeshStandardMaterial({ color: 0xb8c4cc, roughness: 0.7 }); });
      scene.add(o); fit(o);
    }, undefined, fail);
  }
  const size = () => { const w = canvas.clientWidth || 300, h = canvas.clientHeight || 260; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); };
  const ro = new ResizeObserver(size); ro.observe(canvas); size();
  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
  return () => {
    stopped = true; ro.disconnect(); renderer.setAnimationLoop(null); controls.dispose();
    scene.traverse((o) => { if (o.geometry) o.geometry.dispose(); const ms = o.material ? (Array.isArray(o.material) ? o.material : [o.material]) : []; for (const m of ms) { for (const v of Object.values(m)) if (v && v.isTexture) v.dispose(); m.dispose(); } });
    renderer.dispose(); canvas.remove();
  };
}
