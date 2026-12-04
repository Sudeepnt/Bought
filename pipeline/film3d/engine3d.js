// Bought films in real 3D (three.js). draw(t) paints the frame for time t; everything is a pure function of t, so any frame can be rendered alone.
'use strict';
(() => {
const T = window.THREE, D = window.DATA, W = D.size[0], H = D.size[1], PORT = W < H;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const ease = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
const easeOut = (x) => 1 - Math.pow(1 - clamp(x), 3);
const lerp = (a, b, k) => a + (b - a) * k;
const rnd = (n) => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
const win = (p, a, b) => clamp((p - a) / (b - a));          // 0..1 as p goes a..b
const ACC = new T.Color(D.accent), ACC2 = new T.Color(D.accent2 || '#ffffff');
const R = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
R.setSize(W, H); R.setPixelRatio(1); R.toneMapping = T.ACESFilmicToneMapping; R.toneMappingExposure = 1.3; R.setClearColor(0x06080c, 1);
R.shadowMap.enabled = false;
R.domElement.style.cssText = 'position:absolute;left:0;top:0;z-index:0';
document.body.appendChild(R.domElement);
const hud = document.getElementById('hud');
const cam = new T.PerspectiveCamera(PORT ? 54 : 40, W / H, 0.05, 400);
const V3 = (x, y, z) => new T.Vector3(x, y, z);
const K = PORT ? 1.0 : 0;                                  // portrait flag as a number
const Z = PORT ? 1.3 : 1;                                 // camera distance factor: portrait needs to stand further back
const std = (color, o = {}) => new T.MeshStandardMaterial({ color, roughness: 0.5, metalness: 0.25, ...o });
const glow = (color, o = {}) => new T.MeshBasicMaterial({ color, ...o });
const dummy = new T.Object3D();

// ---------- one world: dark, fogged, one accent light ----------
function stage(opts = {}) {
  const s = new T.Scene(); s.background = new T.Color(0x06080c); s.fog = new T.FogExp2(0x06080c, opts.fog ?? 0.028);
  s.add(new T.HemisphereLight(0xb4c6e6, 0x1a2030, 1.0));
  const key = new T.DirectionalLight(0xdfe9ff, 2.4); key.position.set(6, 12, 8); s.add(key);
  const rim = new T.PointLight(ACC.getHex(), opts.rim ?? 30, 40, 1.6); rim.position.set(-4, 3, -3); s.add(rim);
  if (opts.floor !== false) {
    const fl = new T.Mesh(new T.PlaneGeometry(400, 400), std(0x0a0d13, { roughness: 0.35, metalness: 0.6 })); fl.rotation.x = -Math.PI / 2; fl.position.y = -0.001; s.add(fl);
    const gr = new T.GridHelper(400, 200, 0x1b2434, 0x0f1520); gr.position.y = 0.002; s.add(gr);
  }
  const N = 500, pos = new Float32Array(N * 3); for (let i = 0; i < N; i++) { pos[i * 3] = (rnd(i) - 0.5) * 60; pos[i * 3 + 1] = rnd(i + 99) * 14; pos[i * 3 + 2] = (rnd(i + 199) - 0.5) * 60; }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(pos, 3));
  const dust = new T.Points(g, new T.PointsMaterial({ color: 0x8fa0b8, size: 0.045, transparent: true, opacity: 0.55, depthWrite: false })); s.add(dust);
  s.userData.dust = dust; s.userData.dustBase = pos.slice();
  return s;
}
function driftDust(s, t) { const d = s.userData.dust, a = d.geometry.attributes.position, b = s.userData.dustBase; for (let i = 0; i < a.count; i++) { a.array[i * 3 + 1] = (b[i * 3 + 1] + t * (0.12 + rnd(i) * 0.2)) % 14; a.array[i * 3] = b[i * 3] + Math.sin(t * 0.3 + i) * 0.15; } a.needsUpdate = true; }

// ---------- DOM labels that follow a 3D point ----------
function mkLabel(text, cls = '') { const e = document.createElement('div'); e.className = 'l3 ' + cls; e.innerHTML = text; e.style.opacity = 0; hud.appendChild(e); return e; }
function place(L, v, a) {                                                  // v: Vector3, a: opacity
  const q = v.clone().project(cam); const vis = q.z < 1 && Math.abs(q.x) < 1.15 && Math.abs(q.y) < 1.15;
  L.style.opacity = vis ? clamp(a) : 0; L.style.transform = `translate(-50%,-100%) translate(${(q.x + 1) / 2 * W}px,${(1 - q.y) / 2 * H}px)`;
}
const fmtN = (v, d = 0) => v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });

// ---------- kinds: each returns { s: Scene, f(p, t): moves the camera and things } ----------
const KINDS = {};

KINDS.type = (S) => {           // a statement in space: rings, shards, dust
  const s = stage({ floor: false, fog: 0.02 }); const rings = [];
  for (let i = 0; i < 5; i++) { const m = new T.Mesh(new T.TorusGeometry(2 + i * 1.3, 0.012 + i * 0.004, 8, 160), glow(i % 2 ? ACC2 : ACC, { transparent: true, opacity: 0.55 - i * 0.07 })); m.position.z = -3 - i * 1.5; s.add(m); rings.push(m); }
  const shards = []; for (let i = 0; i < 22; i++) { const m = new T.Mesh(new T.IcosahedronGeometry(0.1 + rnd(i) * 0.28, 0), std(i % 3 ? 0x3a4a68 : ACC, { roughness: 0.3, metalness: 0.7, flatShading: true })); m.position.set((rnd(i + 3) - 0.5) * 12, (rnd(i + 8) - 0.5) * 7, -2 - rnd(i + 5) * 8); s.add(m); shards.push(m); }
  return { s, f(p, t) { rings.forEach((m, i) => { m.rotation.z = t * (0.12 + i * 0.05) * (i % 2 ? -1 : 1); m.rotation.x = Math.sin(t * 0.2 + i) * 0.25; m.scale.setScalar(1 + p * 0.25); });
    shards.forEach((m, i) => { m.rotation.x = t * (0.3 + rnd(i) * 0.5); m.rotation.y = t * (0.2 + rnd(i + 4) * 0.5); m.position.y += Math.sin(t * 0.6 + i) * 0.0015; });
    cam.position.set(Math.sin(t * 0.18) * 0.9, 0.2 + Math.cos(t * 0.15) * 0.4, 7.5 * Z - p * 1.2); cam.lookAt(0, 0, -4); } };
};

KINDS.grid = (S) => {           // rows of people; some are different
  const cols = S.cols || 40, rows = S.rows || 25, n = cols * rows, hi = S.hi || 1, gap = 0.55;
  const s = stage({ rim: 22 }); const body = new T.InstancedMesh(new T.CapsuleGeometry(0.13, 0.26, 4, 10), std(0x5b6a82, { roughness: 0.6 }), n), head = new T.InstancedMesh(new T.SphereGeometry(0.115, 14, 10), std(0x7b8aa2, { roughness: 0.55 }), n);
  const hot = new T.InstancedMesh(new T.CapsuleGeometry(0.17, 0.34, 4, 10), glow(ACC), hi), hh = new T.InstancedMesh(new T.SphereGeometry(0.15, 14, 10), glow(ACC), hi);
  const pick = new Set(); let k = 0; while (pick.size < Math.min(hi, n)) { pick.add(Math.floor(rnd(k++ * 3.7 + 1) * n)); if (k > 99999) break; }
  const hotIdx = [...pick]; s.add(body, head, hot, hh);
  const cell = (i) => { const c = i % cols, r = Math.floor(i / cols); return [(c - cols / 2) * gap, -r * gap]; };
  return { s, f(p, t) { let h = 0;
    for (let i = 0; i < n; i++) { const [x, z] = cell(i); const d = Math.hypot(x, z * 0.5) * 0.012 + rnd(i) * 0.06; const g = easeOut((p * 1.5 - d) * 3), isHot = pick.has(i);
      const sc = isHot ? 0.0001 : g; dummy.position.set(x, 0.26 * sc + 0.0, z); dummy.scale.setScalar(Math.max(sc, 0.0001)); dummy.rotation.set(0, 0, 0); dummy.updateMatrix(); body.setMatrixAt(i, dummy.matrix);
      dummy.position.set(x, 0.62 * sc, z); dummy.updateMatrix(); head.setMatrixAt(i, dummy.matrix); }
    hotIdx.forEach((i, j) => { const [x, z] = cell(i); const g = easeOut(win(p, 0.45 + j * 0.01, 0.62)) * (1 + 0.12 * Math.sin(t * 5 + j)); dummy.position.set(x, 0.34 * g, z); dummy.scale.setScalar(Math.max(g, 0.0001)); dummy.updateMatrix(); hot.setMatrixAt(j, dummy.matrix); dummy.position.set(x, 0.82 * g, z); dummy.updateMatrix(); hh.setMatrixAt(j, dummy.matrix); });
    [body, head, hot, hh].forEach((m) => (m.instanceMatrix.needsUpdate = true));
    const a = win(p, 0.5, 1), z0 = -rows * gap * 0.35 + 3; cam.position.set(lerp(-1.8, 0.4, p) * (PORT ? 1.2 : 1), lerp(0.55, 7.5 * Z * 0.8, ease(a)), lerp(z0 + 3 * Z, z0 + 4 * Z * 1.3, ease(a)) - p * 2.2);
    cam.lookAt(0, 0.1, z0 - 3 - a * 2); } };
};

KINDS.bars = (S) => {           // extruded bars with numbers
  const it = S.items, mx = Math.max(...it.map((x) => x[1])), s = stage({ rim: 26 }), bars = [], lab = [], top = [];
  const gap = PORT ? 1.15 : 1.6, w = PORT ? 0.8 : 1.1, hmax = PORT ? 5.2 : 4.4;
  it.forEach((x, i) => { const hot = x[2] ?? i === it.length - 1; const m = new T.Mesh(new T.BoxGeometry(w, 1, w), hot ? std(ACC, { emissive: ACC, emissiveIntensity: 0.55, roughness: 0.3 }) : std(0x8493ad, { roughness: 0.4, metalness: 0.3 }));
    m.position.x = (i - (it.length - 1) / 2) * gap; s.add(m); bars.push(m); lab.push(mkLabel(x[0], 'lb')); top.push(mkLabel(S.fmt ? S.fmt(x[1]) : x[3] || fmtN(x[1]), 'lv' + (hot ? ' hot' : ''))); });
  return { s, labels: [...lab, ...top], f(p, t) { const ang = lerp(-0.55, 0.45, p); const r = 9.6 * Z * (PORT ? 0.82 : 1);
    bars.forEach((m, i) => { const g = easeOut(win(p, 0.06 + i * 0.16, 0.5 + i * 0.16)); const hgt = Math.max(0.001, it[i][1] / mx * hmax * g); m.scale.y = hgt; m.position.y = hgt / 2;
      place(lab[i], V3(m.position.x, 0.02, w / 2 + 0.05), g); place(top[i], V3(m.position.x, hgt + 0.55, 0), g); });
    cam.position.set(Math.sin(ang) * r, 2.6 + p * 0.8, Math.cos(ang) * r); cam.lookAt(0, hmax * 0.45, 0); } };
};

KINDS.racks = (S) => {          // aisles of servers; some get flagged
  const rowsN = S.rows || 10, flag = S.flag || 3, s = stage({ fog: 0.05, rim: 40 });
  const racks = [], N = rowsN * 4, rk = new T.InstancedMesh(new T.BoxGeometry(0.75, 2.3, 1.0), std(0x252d3e, { roughness: 0.4, metalness: 0.6 }), N);
  const leds = new T.InstancedMesh(new T.BoxGeometry(0.5, 0.03, 0.02), glow(0xffffff), N * 14), flagged = new Set(); let q = 0; while (flagged.size < flag) flagged.add(Math.floor(rnd(q++ * 5.3 + 2) * N * 0.5 + N * 0.3));
  for (let i = 0; i < N; i++) { const row = Math.floor(i / 4), side = i % 4 < 2 ? -1 : 1, col = i % 2; racks.push({ x: side * (1.7 + col * 0.95), z: -row * 1.35, ry: side * -Math.PI / 2 }); }
  s.add(rk, leds); const col = new T.Color(), gc = new T.Color(0x2fe0a0), ac = new T.Color(0xffb02e), rc = ACC;
  racks.forEach((r, i) => { dummy.position.set(r.x, 1.15, r.z); dummy.rotation.set(0, 0, 0); dummy.scale.setScalar(1); dummy.updateMatrix(); rk.setMatrixAt(i, dummy.matrix); });
  const lab = [...flagged].slice(0, 2).map((i, j) => mkLabel(`SERVER ${String(i + 1).padStart(2, '0')} · FLAGGED`, 'lb hot')); const fl = [...flagged];
  return { s, labels: lab, f(p, t) { const cz = lerp(3, -rowsN * 1.35 + 5, p);
    racks.forEach((r, i) => { const isF = flagged.has(i), lit = isF && r.z > cz - 8 ? 1 : 0; for (let k = 0; k < 14; k++) { const id = i * 14 + k; dummy.position.set(r.x + (r.x < 0 ? 0.39 : -0.39), 0.2 + k * 0.15, r.z); dummy.rotation.set(0, Math.PI / 2, 0); dummy.scale.set(1, 1, 1); dummy.updateMatrix(); leds.setMatrixAt(id, dummy.matrix);
        const blink = rnd(i * 31 + k + Math.floor(t * (1 + rnd(i) * 2))) > 0.55; (isF && lit ? col.copy(rc).multiplyScalar(blink ? 1 : 0.55) : blink ? col.copy(gc) : col.copy(ac).multiplyScalar(0.25)); leds.setColorAt(id, col); } });
    leds.instanceMatrix.needsUpdate = true; leds.instanceColor.needsUpdate = true;
    cam.position.set(Math.sin(t * 0.4) * 0.12, 1.35 + Math.sin(t * 0.7) * 0.04, cz); cam.lookAt(Math.sin(p * 3) * 0.4, 1.2, cz - 6);
    fl.slice(0, 2).forEach((i, j) => { const r = racks[i]; place(lab[j], V3(r.x, 2.6, r.z), win(p, 0.25 + j * 0.25, 0.4 + j * 0.25) * (r.z < cz && r.z > cz - 7 ? 1 : 0.0)); }); } };
};

// rough continent outlines (lon, lat), enough to read as land when drawn in dots
const LAND = [
  [[-168, 66], [-140, 70], [-95, 72], [-62, 60], [-55, 50], [-70, 42], [-76, 34], [-81, 25], [-90, 29], [-97, 26], [-105, 20], [-95, 16], [-85, 10], [-78, 8], [-90, 14], [-110, 25], [-118, 34], [-124, 42], [-125, 50], [-140, 58], [-152, 58], [-165, 62]],
  [[-80, 9], [-72, 12], [-60, 8], [-50, 0], [-36, -6], [-40, -22], [-52, -33], [-58, -38], [-68, -52], [-73, -45], [-72, -20], [-81, -5]],
  [[-10, 36], [-9, 43], [-2, 48], [5, 52], [10, 56], [20, 55], [30, 60], [28, 70], [15, 68], [5, 62], [-8, 58], [-6, 52], [-10, 44]],
  [[-17, 21], [-10, 31], [10, 37], [32, 31], [43, 12], [51, 11], [40, -10], [35, -24], [20, -35], [14, -23], [9, -2], [-9, 5], [-17, 14]],
  [[30, 60], [45, 68], [80, 74], [120, 74], [160, 68], [178, 66], [140, 52], [130, 40], [122, 30], [120, 22], [108, 12], [104, 2], [98, 8], [92, 22], [80, 10], [72, 20], [60, 25], [50, 30], [36, 36], [28, 41], [28, 52]],
  [[114, -22], [122, -17], [136, -12], [142, -11], [153, -27], [146, -39], [135, -34], [115, -34]],
  [[-52, 60], [-45, 82], [-20, 82], [-20, 70], [-42, 60]],
  [[95, 5], [106, -6], [115, -8], [120, 1], [109, 2]], [[130, 31], [141, 41], [142, 45], [135, 35]],
];
const inPoly = (x, y, poly) => { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const [xi, yi] = poly[i], [xj, yj] = poly[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; };
const ll = (lat, lon, r) => { const a = lat * Math.PI / 180, b = lon * Math.PI / 180; return V3(r * Math.cos(a) * Math.sin(b), r * Math.sin(a), r * Math.cos(a) * Math.cos(b)); };

KINDS.globe = (S) => {          // a dotted earth with pins and routes
  const s = stage({ floor: false, fog: 0.012, rim: 18 }), g = new T.Group(); s.add(g); const RAD = 2.3;
  const pts = []; const n = 26000; for (let i = 0; i < n; i++) { const y = 1 - 2 * (i + 0.5) / n, rr = Math.sqrt(1 - y * y), th = i * 2.399963; const lat = Math.asin(y) * 180 / Math.PI, lon = ((th * 180 / Math.PI + 540) % 360) - 180;
    const land = LAND.some((pl) => inPoly(lon, lat, pl)); if (land || rnd(i * 1.7) < 0.07) pts.push([lat, lon, land]); }
  const pa = new Float32Array(pts.length * 3), ca = new Float32Array(pts.length * 3); pts.forEach(([la, lo, ld], i) => { const v = ll(la, lo, RAD); pa.set([v.x, v.y, v.z], i * 3); const c = ld ? [0.82, 0.9, 1.0] : [0.16, 0.2, 0.3]; ca.set(c, i * 3); });
  const geo = new T.BufferGeometry(); geo.setAttribute('position', new T.BufferAttribute(pa, 3)); geo.setAttribute('color', new T.BufferAttribute(ca, 3));
  g.add(new T.Points(geo, new T.PointsMaterial({ size: 0.034, vertexColors: true, transparent: true, opacity: 0.95 })));
  g.add(new T.Mesh(new T.SphereGeometry(RAD * 0.995, 48, 32), glow(0x080b11)));
  const pins = S.pins.map((x, i) => { const v = ll(x[1], x[2], RAD); const m = new T.Mesh(new T.SphereGeometry(0.055, 12, 8), glow(x[3] ? ACC : 0xdfe9ff)); m.position.copy(v); g.add(m);
    const ring = new T.Mesh(new T.RingGeometry(0.08, 0.1, 32), glow(x[3] ? ACC : 0xdfe9ff, { transparent: true, side: T.DoubleSide })); ring.position.copy(v.clone().multiplyScalar(1.002)); ring.lookAt(v.clone().multiplyScalar(2)); g.add(ring); return { v, m, ring, lab: mkLabel(x[0], 'lb' + (x[3] ? ' hot' : '')), hot: x[3] }; });
  const arcs = (S.arcs || []).map(([a, b]) => { const A = pins[a].v, B = pins[b].v, mid = A.clone().add(B).multiplyScalar(0.5).normalize().multiplyScalar(RAD * (1.28 + A.distanceTo(B) * 0.07));
    const curve = new T.QuadraticBezierCurve3(A, mid, B), pr = curve.getPoints(80); const gm = new T.BufferGeometry().setFromPoints(pr); const ln = new T.Line(gm, new T.LineBasicMaterial({ color: ACC, transparent: true, opacity: 0.95 })); g.add(ln);
    const bead = new T.Mesh(new T.SphereGeometry(0.045, 10, 8), glow(0xffffff)); g.add(bead); return { curve, ln, bead, n: pr.length }; });
  const focus = S.focus || [pins[0]]; return { s, labels: pins.map((x) => x.lab), f(p, t) {
    const a = S.pins[S.focusFrom ?? 0], b = S.pins[S.focusTo ?? S.pins.length - 1]; const lon = lerp(a[2], b[2], ease(p)), lat = lerp(a[1], b[1], ease(p));
    g.rotation.set(lat * Math.PI / 360, -lon * Math.PI / 180, 0); g.updateMatrixWorld(true);
    arcs.forEach((r, i) => { const k = ease(win(p, 0.12 + i * 0.22, 0.55 + i * 0.22)); r.ln.geometry.setDrawRange(0, Math.max(2, Math.floor(r.n * k))); const bp = r.curve.getPoint(clamp(((t * 0.35 + i * 0.3) % 1) * k)); r.bead.position.copy(bp); r.bead.visible = k > 0.02; });
    pins.forEach((x, i) => { const sc = 1 + (x.hot ? 0.5 : 0.15) * Math.sin(t * 4 + i); x.ring.scale.setScalar(sc * (1 + ((t * 0.8 + i * 0.3) % 1))); x.ring.material.opacity = 1 - ((t * 0.8 + i * 0.3) % 1); const wv = x.v.clone().applyMatrix4(g.matrixWorld);
      const facing = wv.clone().normalize().dot(cam.position.clone().normalize()) > 0.1; place(x.lab, wv.clone().multiplyScalar(1.07), facing ? win(p, 0.04 + i * 0.1, 0.18 + i * 0.1) : 0); });
    const r = 8.2 * Z; cam.position.set(0, 0.4, r); cam.lookAt(0, 0.2, 0); } };
};

KINDS.flow = (S) => {           // boxes joined by lines with things travelling along them
  const s = stage({ rim: 30 }), nodes = S.nodes, edges = S.edges || [], nb = [], lab = [], sx = PORT ? 0.7 : 1;
  const hotSet = new Set(S.hot || []);
  nodes.forEach((n, i) => { const hot = hotSet.has(i); const m = new T.Mesh(new T.BoxGeometry(1.5, 0.7, 0.7), std(hot ? ACC : 0x72829f, { emissive: hot ? ACC : 0x1c2638, emissiveIntensity: hot ? 0.5 : 0.7, roughness: 0.35, metalness: 0.4 })); m.position.set(n[1] * sx, n[2] + 0.35, n[3]); s.add(m); nb.push(m);
    const e = new T.LineSegments(new T.EdgesGeometry(m.geometry), new T.LineBasicMaterial({ color: hot ? 0xffffff : 0x6e86b0, transparent: true, opacity: 0.55 })); m.add(e); lab.push(mkLabel(n[0], 'lb' + (hot ? ' hot' : ''))); });
  const links = edges.map(([a, b]) => { const A = nb[a].position, B = nb[b].position; const c = new T.CatmullRomCurve3([A, A.clone().lerp(B, 0.5).add(V3(0, 0.9, 0)), B]); const pr = c.getPoints(60);
    const ln = new T.Line(new T.BufferGeometry().setFromPoints(pr), new T.LineBasicMaterial({ color: ACC, transparent: true, opacity: 0.8 })); s.add(ln);
    const dots = new T.Points(new T.BufferGeometry().setFromPoints([V3(0, 0, 0), V3(0, 0, 0), V3(0, 0, 0)]), new T.PointsMaterial({ color: 0xffffff, size: 0.12 })); s.add(dots); return { c, ln, dots, n: pr.length, a, b }; });
  return { s, labels: lab, f(p, t) { nb.forEach((m, i) => { const g = easeOut(win(p, i * 0.09, i * 0.09 + 0.22)); m.scale.setScalar(Math.max(g, 0.001)); place(lab[i], V3(m.position.x, m.position.y + (0.75 + (i % 3) * 0.6) * g, m.position.z), g); });
    links.forEach((l, i) => { const k = ease(win(p, 0.15 + i * 0.1, 0.4 + i * 0.1)); l.ln.geometry.setDrawRange(0, Math.max(2, Math.floor(l.n * k))); const a = l.dots.geometry.attributes.position; for (let j = 0; j < 3; j++) { const q = ((t * 0.4 + j / 3 + i * 0.17) % 1) * k; const v = l.c.getPoint(clamp(q)); a.setXYZ(j, v.x, v.y, v.z); } a.needsUpdate = true; l.dots.visible = k > 0.05; });
    const ang = lerp(-0.2, 0.2, p), r = 15.5 * Z * (PORT ? 0.8 : 1); cam.position.set(Math.sin(ang) * r, 4.4 + p * 1.0, Math.cos(ang) * r); cam.lookAt(0, 0.6, 0); } };
};

KINDS.ring = (S) => {           // a semicircle of pillars; some are lit
  const n = S.n || 10, hi = S.hi || 1, s = stage({ rim: 26 }), pil = [], rad = PORT ? 3.3 : 4.6, lab = [];
  for (let i = 0; i < n; i++) { const a = Math.PI * (i / (n - 1)) + Math.PI; const hot = i < hi; const m = new T.Mesh(new T.CylinderGeometry(0.26, 0.3, 1, 24), hot ? std(ACC, { emissive: ACC, emissiveIntensity: 0.6, roughness: 0.3 }) : std(0x7d8da8, { roughness: 0.4, metalness: 0.3 }));
    m.position.set(Math.cos(a) * rad, 0, Math.sin(a) * rad * 0.8); s.add(m); pil.push(m); const cap = new T.Mesh(new T.SphereGeometry(0.3, 20, 14), hot ? glow(0xffffff) : std(0xa5b4cc, { roughness: 0.3 })); m.userData.cap = cap; s.add(cap); }
  (S.names || []).forEach((x) => lab.push(mkLabel(x, 'lb')));
  return { s, labels: lab, f(p, t) { pil.forEach((m, i) => { const g = easeOut(win(p, i * 0.05, i * 0.05 + 0.3)); const h = Math.max(0.001, (S.heights ? S.heights[i] : 1.4 + 0.3 * Math.sin(i * 1.3)) * g); m.scale.y = h; m.position.y = h / 2; m.userData.cap.position.set(m.position.x, h + 0.34, m.position.z); m.userData.cap.scale.setScalar(Math.max(g, 0.001)); if (S.names && S.names[i]) place(lab[i], V3(m.position.x, h + 0.9, m.position.z), g); });
    const ang = lerp(-0.2, 0.55, p); cam.position.set(Math.sin(ang) * 14 * Z * 0.8, 5 + p, -Math.cos(ang) * 14 * Z * 0.8 - 0.5); cam.lookAt(0, 0.7, -1.4); } };
};

KINDS.ribbon = (S) => {         // a value moving over time, built from columns
  const v = S.values, N = 70, s = stage({ rim: 28 }), cols = new T.InstancedMesh(new T.BoxGeometry(0.17, 1, 0.9), std(0x7f90ad, { roughness: 0.35, metalness: 0.4, emissive: 0x1a2438 }), N);
  s.add(cols); const tip = new T.Mesh(new T.SphereGeometry(0.17, 18, 12), glow(ACC)); s.add(tip); const lv = mkLabel('', 'lv hot'), lt = mkLabel(S.fromLabel || '', 'lb'); const mn = Math.min(...v), mx = Math.max(...v), span = (mx - mn) || 1, wid = PORT ? 6 : 9, hh = PORT ? 4.8 : 4;
  const val = (u) => { const x = u * (v.length - 1), i = Math.min(v.length - 2, Math.floor(x)); return lerp(v[i], v[i + 1], ease(x - i)); };
  return { s, labels: [lv, lt], f(p, t) { const k = easeOut(win(p, 0.04, 0.88)); let last = null; for (let i = 0; i < N; i++) { const u = i / (N - 1), on = u <= k; const h = on ? 0.15 + (val(u) - mn) / span * hh : 0.0001; dummy.position.set((u - 0.5) * wid, h / 2, 0); dummy.scale.set(1, h, 1); dummy.rotation.set(0, 0, 0); dummy.updateMatrix(); cols.setMatrixAt(i, dummy.matrix); if (on) last = [dummy.position.x, h]; }
    cols.instanceMatrix.needsUpdate = true; if (last) { tip.position.set(last[0], last[1] + 0.2, 0); tip.visible = true; place(lv, V3(last[0], last[1] + 0.7, 0), 1); lv.innerHTML = (S.pre || '') + fmtN(val(k), S.dec ?? 2) + (S.post || ''); place(lt, V3(-wid / 2, 0.02, 0.6), 1); }
    const ang = lerp(-0.7, 0.25, ease(p)); cam.position.set(Math.sin(ang) * 14 * Z * 0.85, 3.2, Math.cos(ang) * 14 * Z * 0.85); cam.lookAt(0, hh * 0.42, 0); } };
};

KINDS.stack = (S) => {          // towers of blocks; each block is a fixed amount
  const tw = S.towers, s = stage({ rim: 30 }), per = tw.map((x) => x[1]), mx = Math.max(...per), all = per.reduce((a, b) => a + b, 0), blocks = new T.InstancedMesh(new T.BoxGeometry(1, 0.3, 1), std(0x8798b4, { roughness: 0.35, metalness: 0.35 }), all), lab = [];
  const hotB = new T.InstancedMesh(new T.BoxGeometry(1, 0.3, 1), std(ACC, { emissive: ACC, emissiveIntensity: 0.55, roughness: 0.3 }), all); s.add(blocks, hotB); const gap = PORT ? 1.8 : 2.4;
  tw.forEach((x) => lab.push(mkLabel(x[0], 'lb' + (x[2] ? ' hot' : '')), mkLabel(x[3] || '', 'lv' + (x[2] ? ' hot' : ''))));
  return { s, labels: lab, f(p, t) { let bi = 0, hi_ = 0;
    tw.forEach((x, ti) => { const cx = (ti - (tw.length - 1) / 2) * gap; for (let j = 0; j < x[1]; j++) { const g = easeOut(win(p, 0.04 + ti * 0.12 + j / mx * 0.5, 0.2 + ti * 0.12 + j / mx * 0.5)); const y = 0.15 + j * 0.32 + (1 - g) * 6; dummy.position.set(cx, y, 0); dummy.scale.set(1, 1, 1); dummy.rotation.set(0, 0, 0); dummy.updateMatrix();
        if (x[2]) hotB.setMatrixAt(hi_++, dummy.matrix); else blocks.setMatrixAt(bi++, dummy.matrix); if (g <= 0.001) { /* still far above; fine */ } }
      const topY = x[1] * 0.32 + 0.4; place(lab[ti * 2], V3(cx, 0.02, 0.9), win(p, 0.15, 0.3)); place(lab[ti * 2 + 1], V3(cx, topY + 0.5, 0), win(p, 0.45 + ti * 0.1, 0.65 + ti * 0.1)); });
    for (let j = bi; j < all; j++) { dummy.position.set(0, -50, 0); dummy.updateMatrix(); blocks.setMatrixAt(j, dummy.matrix); } for (let j = hi_; j < all; j++) { dummy.position.set(0, -50, 0); dummy.updateMatrix(); hotB.setMatrixAt(j, dummy.matrix); }
    blocks.instanceMatrix.needsUpdate = true; hotB.instanceMatrix.needsUpdate = true;
    const ang = lerp(-0.45, 0.4, p), r = (14 + mx * 0.5 + tw.length * 1.5) * Z * 0.8; cam.position.set(Math.sin(ang) * r, 1.8 + p * mx * 0.1, Math.cos(ang) * r); cam.lookAt(0, mx * 0.14 + 0.8, 0); } };
};

KINDS.strata = (S) => {         // a cut through the ground with a beam going down
  const L = S.layers, s = stage({ rim: 34, fog: 0.04 }), slabs = [], cols = [0x5a4a42, 0x6b574a, 0x7e6554, 0x96654a, 0xb4623f, 0xd2552e], lab = [];
  let y = 0; const tot = L.reduce((a, l) => a + l[1], 0), sc = 7 / tot;
  L.forEach((l, i) => { const h = l[1] * sc; const m = new T.Mesh(new T.BoxGeometry(5, h - 0.03, 3), std(cols[Math.min(i, cols.length - 1)], { roughness: 0.75, metalness: 0.1, transparent: true, opacity: 0.42, depthWrite: false })); m.add(new T.LineSegments(new T.EdgesGeometry(m.geometry), new T.LineBasicMaterial({ color: 0xd9c0a8, transparent: true, opacity: 0.5 }))); m.position.y = -(y + h / 2); s.add(m); slabs.push(m); lab.push(mkLabel(l[0], 'lb')); y += h; });
  const hole = new T.Mesh(new T.CylinderGeometry(0.045, 0.045, 7, 12), glow(0x000000)); hole.position.y = -3.5; s.add(hole);
  const beam = new T.Mesh(new T.CylinderGeometry(0.1, 0.1, 1, 14), glow(ACC)); s.add(beam); const tipL = new T.PointLight(ACC.getHex(), 40, 8, 1.4); s.add(tipL);
  const rig = new T.Mesh(new T.BoxGeometry(0.9, 1.2, 0.9), std(0x2a3550, { roughness: 0.4, metalness: 0.6 })); rig.position.set(0, 0.6, 0); s.add(rig); const dl = mkLabel('', 'lv hot');
  return { s, labels: [...lab, dl], f(p, t) { const d = easeOut(win(p, 0.1, 0.9)) * 7; beam.scale.y = Math.max(d, 0.001); beam.position.y = -d / 2 + 0.05; tipL.position.set(0, -d, 0.4);
    let acc = 0; L.forEach((l, i) => { const h = l[1] * sc; place(lab[i], V3(2.65, -(acc + h / 2) + 0.2, 1.5), win(p, 0.05, 0.2)); acc += h; });
    dl.innerHTML = S.depthFmt ? S.depthFmt(d / 7) : ''; place(dl, V3(0.5, -d, 1.5), p > 0.12 ? 1 : 0);
    const ang = lerp(-0.6, 0.5, p), r = 15 * Z * 0.85; cam.position.set(Math.sin(ang) * r, lerp(2.2, -d * 0.5, ease(p)), Math.cos(ang) * r); cam.lookAt(0, lerp(0.2, -d * 0.55, ease(p)), 0); } };
};

KINDS.terrain = (S) => {        // ground with craters or a front line, with things on it
  const moon = S.variant === 'moon', s = stage({ floor: false, fog: moon ? 0.018 : 0.026, rim: moon ? 12 : 26 }); const seg = 90, size = 60;
  const h = (x, z) => { let y = Math.sin(x * 0.21) * Math.cos(z * 0.17) * 0.35 + Math.sin(x * 0.53 + z * 0.31) * 0.12;
    if (moon) [[-3, -6, 3.2], [6, -14, 4.5], [-9, -20, 5], [3, -28, 3.6]].forEach(([cx, cz, r]) => { const d = Math.hypot(x - cx, z - cz); if (d < r * 1.35) y += -Math.max(0, 1 - (d / r) ** 2) * 1.3 + (d > r * 0.85 && d < r * 1.3 ? 0.35 : 0); }); return y; };
  const geo = new T.PlaneGeometry(size, size, seg, seg); geo.rotateX(-Math.PI / 2); const pa = geo.attributes.position; for (let i = 0; i < pa.count; i++) pa.setY(i, h(pa.getX(i), pa.getZ(i) - 20)); geo.computeVertexNormals();
  const mat = std(moon ? 0x6d7078 : 0x2a3a2c, { roughness: 0.95, metalness: 0, flatShading: true }); const tr = new T.Mesh(geo, mat); tr.position.z = -20; s.add(tr);
  const wire = new T.Mesh(geo, new T.MeshBasicMaterial({ color: moon ? 0x9aa0b0 : 0x4a6a4c, wireframe: true, transparent: true, opacity: 0.1 })); wire.position.copy(tr.position); s.add(wire);
  const nR = S.count || 36, bots = new T.InstancedMesh(new T.BoxGeometry(0.5, 0.22, 0.34), moon ? std(0xdadada) : glow(ACC), nR), lights = new T.InstancedMesh(new T.BoxGeometry(0.12, 0.06, 0.12), glow(0xffffff), nR); s.add(bots, lights);
  const lander = new T.Group(); if (moon) { const b = new T.Mesh(new T.BoxGeometry(0.9, 0.6, 0.9), std(0xcfc9b8, { metalness: 0.6, roughness: 0.35 })); b.position.y = 0.6; lander.add(b); [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, c]) => { const l = new T.Mesh(new T.CylinderGeometry(0.03, 0.03, 0.9, 6), std(0x999999)); l.position.set(a * 0.55, 0.3, c * 0.55); l.rotation.z = -a * 0.3; lander.add(l); }); const panel = new T.Mesh(new T.BoxGeometry(1.4, 0.03, 0.8), glow(0x1d3f7a)); panel.position.set(1.1, 1.0, 0); lander.add(panel); s.add(lander); }
  const lab = S.tags ? S.tags.map((x) => mkLabel(x, 'lb hot')) : [];
  return { s, labels: lab, f(p, t) {
    for (let i = 0; i < nR; i++) { const lane = (i % 9 - 4) * 1.3 + rnd(i) * 0.5, sp = 0.6 + rnd(i + 7) * 0.5, z = ((t * sp * 1.1 + rnd(i + 3) * 30) % 34) * -1 + 3; const g = easeOut(win(p, rnd(i) * 0.4, rnd(i) * 0.4 + 0.2)); dummy.position.set(lane, h(lane, z - 20) + 0.14 + 0.02, z); dummy.rotation.set(0, Math.sin(t + i) * 0.05, 0); dummy.scale.setScalar(Math.max(g, 0.001)); dummy.updateMatrix(); bots.setMatrixAt(i, dummy.matrix); dummy.position.y += 0.16; dummy.updateMatrix(); lights.setMatrixAt(i, dummy.matrix); }
    bots.instanceMatrix.needsUpdate = true; lights.instanceMatrix.needsUpdate = true; bots.visible = lights.visible = !moon || S.bots;
    if (moon) { const lx = -3 + 0.1, lz = -6; lander.position.set(lx, h(lx, lz - 20) + 0.0, lz); lander.rotation.z = S.tip ? ease(win(p, 0.45, 0.75)) * 1.25 : 0; lander.rotation.y = 0.4; }
    const z0 = 4 - p * (moon ? 6 : 10); cam.position.set(Math.sin(t * 0.25) * 1.1 + lerp(-2, 2, p), moon ? 1.6 + p * 0.8 : 1.15 + p * 0.6, z0 + 2 * Z); cam.lookAt(lerp(-1, 0.5, p), 0.3, z0 - 10);
    lab.forEach((L, i) => place(L, moon ? V3(-3.2, 2.0, -6) : V3(0, 1.5, z0 - 7 - i * 3), win(p, 0.3 + i * 0.2, 0.45 + i * 0.2))); } };
};

KINDS.end = (S) => {
  const s = stage({ floor: false, fog: 0.015 }), rings = []; for (let i = 0; i < 7; i++) { const m = new T.Mesh(new T.TorusGeometry(1.6 + i * 0.7, 0.01, 8, 140), glow(i % 2 ? ACC2 : ACC, { transparent: true, opacity: 0.6 - i * 0.07 })); m.position.z = -2 - i; s.add(m); rings.push(m); }
  return { s, f(p, t) { rings.forEach((m, i) => { m.rotation.z = t * 0.15 * (i % 2 ? -1 : 1); m.rotation.x = Math.sin(t * 0.3 + i) * 0.3; }); cam.position.set(0, 0, 7 * Z - p * 0.8); cam.lookAt(0, 0, -4); } };
};

// ---------- the film ----------
const el = (id) => document.getElementById(id);
const scenes = D.scenes.map((sc) => { const k = KINDS[sc.kind](sc); k.sc = sc; return k; });
let shown = -1;
function setHud(sc, p, t, idx) {
  const tag = el('tag'), big = el('big'), sub = el('sub'), card = el('card'), hook = el('hook');
  const fin = clamp(p * D.scenes[idx].len / 0.5), fout = clamp((1 - p) * D.scenes[idx].len / 0.35);
  tag.textContent = sc.kind === 'end' ? '' : (sc.tag || ''); tag.style.opacity = sc.tag ? fin : 0;
  if (shown !== idx) { shown = idx; hook.innerHTML = ''; (sc.text || '').split(' ').forEach((w) => { const s = document.createElement('span'); s.textContent = w + ' '; hook.appendChild(s); });
    big.textContent = sc.big || ''; sub.textContent = sc.sub || ''; card.innerHTML = (sc.card || []).map((l) => `<div>${l}</div>`).join(''); card.style.display = sc.card ? 'block' : 'none'; hook.className = sc.kind === 'type' ? 'hl' : 'cap'; el('end').style.display = sc.kind === 'end' ? 'flex' : 'none'; el('endsrc').textContent = sc.src || ''; }
  const words = hook.children, nW = words.length; for (let i = 0; i < nW; i++) { const a = easeOut((p * D.scenes[idx].len - 0.15 - i * 0.11) / 0.5); words[i].style.opacity = a; words[i].style.transform = `translateY(${(1 - a) * 28}px) rotateX(${(1 - a) * 50}deg)`; words[i].style.filter = `blur(${(1 - a) * 8}px)`; }
  hook.style.transform = `perspective(900px) rotateY(${Math.sin(t * 0.3) * 5}deg) rotateX(${Math.cos(t * 0.25) * 2.5}deg)`;
  const bg = easeOut((p * D.scenes[idx].len - (sc.bigAt ?? 0.5)) / 0.55); big.style.opacity = (sc.big || sc.counter) ? bg : 0; big.style.transform = `translateY(${(1 - bg) * 36}px) scale(${0.94 + 0.06 * bg})`; sub.style.opacity = (sc.big || sc.counter) ? bg : 0;
  const cg = easeOut((p * D.scenes[idx].len - (sc.cardAt ?? 1.0)) / 0.5); card.style.opacity = cg; card.style.transform = `translateY(${(1 - cg) * 24}px)`;
  const out = clamp((1 - p) * D.scenes[idx].len / 0.3); hud.style.opacity = 1; el('stagefade').style.opacity = 1 - Math.min(clamp(p * D.scenes[idx].len / 0.25), 1);
  if (sc.counter) { const c = sc.counter, k2 = easeOut(win(p, 0.15, 0.75)); big.textContent = (c.pre || '') + fmtN(lerp(c.from, c.to, k2), c.dec || 0) + (c.post || ''); }
}
window.draw = (t) => {
  let idx = D.scenes.findIndex((s) => t >= s.start && t < s.end); if (idx < 0) idx = t < D.scenes[0].start ? 0 : D.scenes.length - 1;
  const SC = D.scenes[idx], k = scenes[idx], p = clamp((t - SC.start) / (SC.end - SC.start)), lt = t;
  scenes.forEach((x, i) => (x.labels || []).forEach((l) => { if (i !== idx) l.style.opacity = 0; }));
  const dust = k.s.userData.dust; if (dust) driftDust(k.s, t);
  k.f(p, lt); cam.updateMatrixWorld(); setHud(SC, p, t, idx); R.render(k.s, cam);
};
window.ready = (async () => { await Promise.all([`800 90px Fraunces`, `italic 700 90px Fraunces`, `500 24px Geist`, `600 22px 'Geist Mono'`, `500 22px 'Geist Mono'`].map((f) => document.fonts.load(f))); await document.fonts.ready; })();
})();
