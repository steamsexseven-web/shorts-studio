// Builds the school: walls, floors, doors, furniture, lockers, items, puzzle fixtures, lamps.
// Also owns the collision / navigation grid (0.6 m sub-cells) shared by players and the Watcher.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import {
  CELL, SUB, SS, WALL_H, MAP, W, H, FLOOR_TEX, DOOR_CHARS, DOOR_LOCK, ITEM_PLAN, NOTES, LOCKERS, FIXED,
  PLAYER_SPAWNS, PATROL, ENEMY_SPAWN,
} from './config.js';
import { surface, textTexture } from './textures.js';

export const c2w = (c) => (c + 0.5) * CELL;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const SIDE = { n: [0, 1], s: [0, -1], w: [1, 0], e: [-1, 0] }; // inward normal of a wall side

export class World {
  constructor(scene, rng, gfx) {
    this.scene = scene; this.rng = rng; this.gfx = gfx;
    this.group = new THREE.Group(); this.group.name = 'world'; scene.add(this.group);
    this.subW = W * SUB; this.subH = H * SUB;
    this.grid = new Uint8Array(this.subW * this.subH);     // 0 free, 1 wall, 2 prop
    this.reserved = new Uint8Array(this.subW * this.subH); // keep free of random props
    this.doorAt = new Int16Array(this.subW * this.subH).fill(-1);
    this.doors = []; this.items = new Map(); this.interactables = []; this.lamps = [];
    this.lockers = []; this.notes = new Map(); this.fixtures = {}; this.mats = {}; this.buckets = new Map();
    this.animated = []; this.power = false; this.year = 1950 + rng.int(0, 29);
    this.lightTimer = 0; this.t = 0;
    this.build();
  }

  ch(x, y) { return (x < 0 || y < 0 || x >= W || y >= H) ? '#' : MAP[y][x]; }
  regionAt(x, z) { return this.ch(Math.floor(x / CELL), Math.floor(z / CELL)); }

  // ---------- materials & geometry buckets ----------
  mat(key, o = {}) {
    if (this.mats[key]) return this.mats[key];
    const lambert = this.gfx.lambert && !o.basic;
    const M = o.basic ? THREE.MeshBasicMaterial : (lambert ? THREE.MeshLambertMaterial : THREE.MeshStandardMaterial);
    const p = {};
    if (o.tex) { const s = surface(o.tex, o.rep || [1, 1]); p.map = s.map; if (!o.basic) { p.bumpMap = s.bump; p.bumpScale = o.bump ?? 1.5; } }
    if (o.map) p.map = o.map;
    if (o.color !== undefined) p.color = new THREE.Color(o.color);
    if (!o.basic && !lambert) { p.roughness = o.rough ?? 0.88; p.metalness = o.metal ?? 0; }
    if (o.emissive !== undefined && !o.basic) { p.emissive = new THREE.Color(o.emissive); p.emissiveIntensity = o.ei ?? 1; }
    if (o.transparent) { p.transparent = true; p.opacity = o.opacity ?? 1; p.depthWrite = false; }
    if (o.side) p.side = o.side;
    const m = new M(p); this.mats[key] = m; return m;
  }
  addGeo(matKey, g) { if (!this.buckets.has(matKey)) this.buckets.set(matKey, []); this.buckets.get(matKey).push(g); }
  flush() {
    for (const [key, list] of this.buckets) {
      const geo = mergeGeometries(list.map((g) => (g.index ? g : g)), false);
      list.forEach((g) => g.dispose());
      const mesh = new THREE.Mesh(geo, this.mats[key]);
      mesh.receiveShadow = true; mesh.castShadow = false; mesh.matrixAutoUpdate = false; mesh.updateMatrix();
      this.group.add(mesh);
    }
    this.buckets.clear();
  }

  // ---------- grid helpers ----------
  idx(sx, sy) { return sy * this.subW + sx; }
  inside(sx, sy) { return sx >= 0 && sy >= 0 && sx < this.subW && sy < this.subH; }
  blockedMove(sx, sy, who = 'player') {
    if (!this.inside(sx, sy)) return true;
    const i = this.idx(sx, sy);
    if (this.grid[i]) return true;
    const d = this.doorAt[i];
    if (d < 0) return false;
    const door = this.doors[d];
    if (door.open) return false;
    if (who === 'enemy') return door.locked || door.ch === 'E';
    return true;
  }
  blocksSight(sx, sy) {
    if (!this.inside(sx, sy)) return true;
    const i = this.idx(sx, sy);
    if (this.grid[i] === 1) return true;
    const d = this.doorAt[i];
    return d >= 0 && !this.doors[d].open;
  }
  lineOfSight(x0, z0, x1, z1) {
    const dx = x1 - x0, dz = z1 - z0, len = Math.hypot(dx, dz), steps = Math.ceil(len / (SS * 0.4));
    for (let i = 1; i < steps; i++) {
      const t = i / steps, x = x0 + dx * t, z = z0 + dz * t;
      if (this.blocksSight(Math.floor(x / SS), Math.floor(z / SS))) return false;
    }
    return true;
  }
  collide(pos, r) {
    for (let it = 0; it < 3; it++) {
      let moved = false;
      const x0 = Math.floor((pos.x - r) / SS), x1 = Math.floor((pos.x + r) / SS);
      const z0 = Math.floor((pos.z - r) / SS), z1 = Math.floor((pos.z + r) / SS);
      for (let sz = z0; sz <= z1; sz++) for (let sx = x0; sx <= x1; sx++) {
        if (!this.blockedMove(sx, sz, 'player')) continue;
        const mnx = sx * SS, mxx = mnx + SS, mnz = sz * SS, mxz = mnz + SS;
        const qx = clamp(pos.x, mnx, mxx), qz = clamp(pos.z, mnz, mxz);
        const dx = pos.x - qx, dz = pos.z - qz, d2 = dx * dx + dz * dz;
        if (d2 >= r * r) continue;
        if (d2 > 1e-9) { const d = Math.sqrt(d2); pos.x += (dx / d) * (r - d); pos.z += (dz / d) * (r - d); }
        else { // centre inside the block: leave through the closest face
          const pen = [pos.x - mnx + r, mxx - pos.x + r, pos.z - mnz + r, mxz - pos.z + r], m = Math.min(...pen);
          if (m === pen[0]) pos.x -= pen[0]; else if (m === pen[1]) pos.x += pen[1]; else if (m === pen[2]) pos.z -= pen[2]; else pos.z += pen[3];
        }
        moved = true;
      }
      if (!moved) break;
    }
  }
  // footprint (axis-aligned rect centred at x,z) helpers
  forRect(x, z, fw, fd, fn) {
    const sx0 = Math.floor((x - fw / 2) / SS), sx1 = Math.floor((x + fw / 2 - 1e-4) / SS);
    const sz0 = Math.floor((z - fd / 2) / SS), sz1 = Math.floor((z + fd / 2 - 1e-4) / SS);
    for (let sz = sz0; sz <= sz1; sz++) for (let sx = sx0; sx <= sx1; sx++) if (this.inside(sx, sz)) fn(sx, sz);
  }
  canPlace(x, z, fw, fd) {
    let ok = true;
    this.forRect(x, z, fw, fd, (sx, sz) => { const i = this.idx(sx, sz); if (this.grid[i] || this.reserved[i] || this.doorAt[i] >= 0) ok = false; });
    return ok;
  }
  markRect(x, z, fw, fd) {
    let any = false;
    this.forRect(x, z, fw, fd, (sx, sz) => {
      const cxs = (sx + 0.5) * SS, czs = (sz + 0.5) * SS;
      if (Math.abs(cxs - x) <= fw / 2 + 0.05 && Math.abs(czs - z) <= fd / 2 + 0.05) { const i = this.idx(sx, sz); if (!this.grid[i]) this.grid[i] = 2; any = true; }
    });
    if (!any) { const i = this.idx(Math.floor(x / SS), Math.floor(z / SS)); if (!this.grid[i]) this.grid[i] = 2; }
  }
  reserve(x, z, rad) { this.forRect(x, z, rad * 2, rad * 2, (sx, sz) => { this.reserved[this.idx(sx, sz)] = 1; }); }

  // primitive props (merged later)
  box(mk, w, h, d, x, y, z, rot = 0, block = true) {
    const g = new THREE.BoxGeometry(w, h, d); if (rot) g.rotateY(rot); g.translate(x, y, z); this.addGeo(mk, g);
    if (block) { const q = Math.abs(Math.sin(rot)) > 0.7; this.markRect(x, z, q ? d : w, q ? w : d); }
  }
  cyl(mk, rt, rb, h, x, y, z, seg = 12, block = true, rx = 0, rz = 0) {
    const g = new THREE.CylinderGeometry(rt, rb, h, seg); if (rx) g.rotateX(rx); if (rz) g.rotateZ(rz); g.translate(x, y, z); this.addGeo(mk, g);
    if (block) this.markRect(x, z, Math.max(rt, rb) * 2, Math.max(rt, rb) * 2);
  }
  // place a prop only if its footprint is free; returns success
  tryBox(mk, w, h, d, x, y, z, rot = 0) {
    const q = Math.abs(Math.sin(rot)) > 0.7, fw = q ? d : w, fd = q ? w : d;
    if (!this.canPlace(x, z, fw, fd)) return false;
    this.box(mk, w, h, d, x, y, z, rot, true); return true;
  }
  wallPlane(mat, w, h, cx, cy, side, y, inset = 0.02, along = 0) {
    const [nx, nz] = SIDE[side];
    const x = c2w(cx) - nx * (CELL / 2 - inset) + (nz !== 0 ? along : 0);
    const z = c2w(cy) - nz * (CELL / 2 - inset) + (nx !== 0 ? along : 0);
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), mat);
    m.position.set(x, y, z); m.rotation.y = Math.atan2(nx, nz); this.group.add(m); return m;
  }
  hitProxy(w, h, d, x, y, z, ia) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), this.mat('proxy', { basic: true }));
    this.mats.proxy.visible = false; m.position.set(x, y, z); m.userData.ia = ia; this.group.add(m); this.interactables.push(m); return m;
  }

  // ---------- build ----------
  build() {
    const g = this.gfx;
    this.mat('wall', { tex: 'wall', bump: 2 });
    this.mat('ceiling', { tex: 'ceiling', rep: [W * 2, H * 2] });
    this.mat('wood', { tex: 'wood', rough: 0.75 });
    this.mat('darkwood', { tex: 'darkwood' });
    this.mat('metal', { tex: 'metal', rough: 0.5, metal: 0.6 });
    this.mat('locker', { tex: 'locker', rough: 0.6, metal: 0.4 });
    this.mat('fabric', { tex: 'fabric' });
    this.mat('books', { tex: 'books' });
    this.mat('paper', { tex: 'paper' });
    this.mat('plastic', { color: 0x2c2f33, rough: 0.6 });
    this.mat('white', { color: 0xb9b5aa, rough: 0.6 });
    this.mat('rust', { tex: 'metal', color: 0x8a5a3a, rough: 0.7, metal: 0.4 });
    this.mat('black', { color: 0x050505, basic: true });
    this.mat('doorpanel', { tex: 'door', rough: 0.7 });
    this.mat('gate', { tex: 'metal', color: 0x777a7d, rough: 0.45, metal: 0.8 });

    // walls (instanced) + doors + floors
    const wallCells = [], floors = {};
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const c = MAP[y][x];
      if (c === '#') {
        wallCells.push([x, y]);
        for (let ly = 0; ly < SUB; ly++) for (let lx = 0; lx < SUB; lx++) this.grid[this.idx(x * SUB + lx, y * SUB + ly)] = 1;
      } else {
        const ft = DOOR_CHARS.includes(c) ? FLOOR_TEX['.'] : FLOOR_TEX[c];
        (floors[ft] = floors[ft] || []).push([x, y]);
        if (DOOR_CHARS.includes(c)) this.addDoor(x, y, c);
      }
    }
    const wg = new THREE.BoxGeometry(CELL, WALL_H, CELL); wg.translate(0, WALL_H / 2, 0);
    const walls = new THREE.InstancedMesh(wg, this.mats.wall, wallCells.length);
    const mtx = new THREE.Matrix4();
    wallCells.forEach(([x, y], i) => { mtx.makeTranslation(c2w(x), 0, c2w(y)); walls.setMatrixAt(i, mtx); });
    walls.receiveShadow = true; walls.castShadow = g.shadows; this.group.add(walls);

    const pg = new THREE.PlaneGeometry(CELL, CELL); pg.rotateX(-Math.PI / 2);
    for (const [tex, cells] of Object.entries(floors)) {
      const m = new THREE.InstancedMesh(pg, this.mat('floor_' + tex, { tex, rough: tex === 'marble' || tex === 'tile' ? 0.45 : 0.85 }), cells.length);
      cells.forEach(([x, y], i) => { mtx.makeTranslation(c2w(x), 0, c2w(y)); m.setMatrixAt(i, mtx); });
      m.receiveShadow = true; this.group.add(m);
    }
    const ceil = new THREE.Mesh(new THREE.PlaneGeometry(W * CELL, H * CELL), this.mats.ceiling);
    ceil.rotation.x = Math.PI / 2; ceil.position.set(W * CELL / 2, WALL_H, H * CELL / 2); this.group.add(ceil);

    // keep doorways, spawns and patrol points clear of furniture
    for (const d of this.doors) {
      if (d.axis === 'x') { this.reserve(d.x, d.z - CELL, 0.9); this.reserve(d.x, d.z + CELL, 0.9); }
      else { this.reserve(d.x - CELL, d.z, 0.9); this.reserve(d.x + CELL, d.z, 0.9); }
    }
    for (const [x, y] of [...PLAYER_SPAWNS, ...PATROL, ENEMY_SPAWN]) this.reserve(c2w(x), c2w(y), 0.6);

    this.rooms = this.findRooms();
    this.buildFixtures();
    this.buildLockers();
    this.buildNotes();
    this.buildItems();
    for (const r of this.rooms) this.furnish(r);
    this.buildCorridorDressing();
    this.buildWindows();
    this.buildLamps();
    this.flush();
    this.validate();
  }

  findRooms() {
    const seen = new Uint8Array(W * H), rooms = [];
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const c = MAP[y][x];
      if (seen[y * W + x] || !/[a-z]/.test(c)) continue;
      const q = [[x, y]], r = { ch: c, x0: x, y0: y, x1: x, y1: y };
      seen[y * W + x] = 1;
      while (q.length) {
        const [a, b] = q.pop();
        r.x0 = Math.min(r.x0, a); r.x1 = Math.max(r.x1, a); r.y0 = Math.min(r.y0, b); r.y1 = Math.max(r.y1, b);
        for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
          const nx = a + dx, ny = b + dy;
          if (this.ch(nx, ny) === c && !seen[ny * W + nx]) { seen[ny * W + nx] = 1; q.push([nx, ny]); }
        }
      }
      r.X0 = r.x0 * CELL; r.X1 = (r.x1 + 1) * CELL; r.Z0 = r.y0 * CELL; r.Z1 = (r.y1 + 1) * CELL;
      r.cx = (r.X0 + r.X1) / 2; r.cz = (r.Z0 + r.Z1) / 2;
      rooms.push(r);
    }
    return rooms;
  }

  addDoor(cx, cy, ch) {
    const axis = (this.ch(cx - 1, cy) === '#' && this.ch(cx + 1, cy) === '#') ? 'x' : 'z';
    const id = this.doors.length, x = c2w(cx), z = c2w(cy);
    for (let ly = 0; ly < SUB; ly++) for (let lx = 0; lx < SUB; lx++) {
      const l = axis === 'x' ? lx : ly, i = this.idx(cx * SUB + lx, cy * SUB + ly);
      if (l === 0 || l === SUB - 1) this.grid[i] = 1; else this.doorAt[i] = id;
    }
    const op = CELL - 2 * SS, top = WALL_H - 2.2;
    if (axis === 'x') {
      this.box('wall', SS, WALL_H, CELL, x - CELL / 2 + SS / 2, WALL_H / 2, z, 0, false);
      this.box('wall', SS, WALL_H, CELL, x + CELL / 2 - SS / 2, WALL_H / 2, z, 0, false);
      this.box('wall', op, top, CELL, x, 2.2 + top / 2, z, 0, false);
      this.box('darkwood', op + 0.12, 0.08, CELL + 0.04, x, 2.2, z, 0, false);
    } else {
      this.box('wall', CELL, WALL_H, SS, x, WALL_H / 2, z - CELL / 2 + SS / 2, 0, false);
      this.box('wall', CELL, WALL_H, SS, x, WALL_H / 2, z + CELL / 2 - SS / 2, 0, false);
      this.box('wall', CELL, top, op, x, 2.2 + top / 2, z, 0, false);
      this.box('darkwood', CELL + 0.04, 0.08, op + 0.12, x, 2.2, z, 0, false);
    }
    const pivot = new THREE.Group();
    const isGate = ch === 'E';
    const pgeo = axis === 'x' ? new THREE.BoxGeometry(op, 2.2, isGate ? 0.12 : 0.06) : new THREE.BoxGeometry(isGate ? 0.12 : 0.06, 2.2, op);
    if (axis === 'x') { pgeo.translate(op / 2, 1.1, 0); pivot.position.set(x - op / 2, 0, z); }
    else { pgeo.translate(0, 1.1, op / 2); pivot.position.set(x, 0, z - op / 2); }
    const panel = new THREE.Mesh(pgeo, isGate ? this.mats.gate : this.mats.doorpanel);
    panel.castShadow = this.gfx.shadows; panel.receiveShadow = true; pivot.add(panel);
    // handle
    const hg = new THREE.BoxGeometry(axis === 'x' ? 0.12 : 0.16, 0.03, axis === 'x' ? 0.16 : 0.12);
    const handle = new THREE.Mesh(hg, this.mats.metal);
    if (axis === 'x') handle.position.set(op - 0.12, 1.0, 0); else handle.position.set(0, 1.0, op - 0.12);
    pivot.add(handle);
    // colour-coded lock sign above the door (both sides)
    const lock = DOOR_LOCK[ch];
    if (lock) {
      const col = { key_red: 0xa02020, key_blue: 0x2040a0, power: 0xc9a227, keycard: 0xdddddd, gate: 0x20a050 }[lock];
      const sm = this.mat('sign_' + lock, { color: col, emissive: col, ei: 0.25 });
      for (const s of [-1, 1]) {
        const sg = new THREE.BoxGeometry(axis === 'x' ? 0.5 : 0.02, 0.16, axis === 'x' ? 0.02 : 0.5);
        const m = new THREE.Mesh(sg, sm);
        if (axis === 'x') m.position.set(x, 2.45, z + s * (CELL / 2 + 0.01)); else m.position.set(x + s * (CELL / 2 + 0.01), 2.45, z);
        this.group.add(m);
      }
    }
    this.group.add(pivot);
    panel.userData.ia = { kind: 'door', id };
    this.interactables.push(panel);
    const door = {
      id, ch, cx, cy, x, z, axis, lock, locked: !!lock, open: false, angle: 0, pivot,
      openAngle: axis === 'x' ? -Math.PI / 2 : Math.PI / 2,
    };
    this.doors.push(door);
  }
  setDoor(id, open, locked) {
    const d = this.doors[id]; if (!d) return;
    if (locked !== undefined) d.locked = locked;
    if (open !== undefined) d.open = open;
  }
  setPower(on) {
    this.power = on;
    for (const d of this.doors) if (d.lock === 'power') d.locked = !on;
    if (this.fixtures.monitors) this.fixtures.monitors.material = on ? this.mats.screenOn : this.mats.screenOff;
    this.refreshFixtureColors(true);
  }

  // ---------- fixed puzzle objects ----------
  wallPos(cx, cy, side, off) { const [nx, nz] = SIDE[side]; return [c2w(cx) - nx * (CELL / 2 - off), c2w(cy) - nz * (CELL / 2 - off), nx, nz]; }
  buildFixtures() {
    // fuse box
    {
      const [cx, cy, side] = FIXED.fusebox, [x, z, nx, nz] = this.wallPos(cx, cy, side, 0.12), rot = Math.atan2(nx, nz);
      const grp = new THREE.Group(); grp.position.set(x, 1.35, z); grp.rotation.y = rot;
      const body = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.9, 0.22), this.mats.metal); grp.add(body);
      const inner = new THREE.Mesh(new THREE.PlaneGeometry(0.56, 0.7), this.mat('fuseinner', { color: 0x1a1a1a })); inner.position.z = 0.112; grp.add(inner);
      const slots = [];
      for (let i = 0; i < 3; i++) {
        const s = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.14, 10), this.mat('fuseslot', { color: 0xe8e2d0, emissive: 0x332200, ei: 0.4 }));
        s.rotation.z = Math.PI / 2; s.position.set(0, 0.2 - i * 0.2, 0.15); s.visible = false; grp.add(s); slots.push(s);
      }
      const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.03, 8, 6), this.mat('fuselampOff', { color: 0x401010, basic: true }));
      lamp.position.set(0.25, 0.36, 0.13); grp.add(lamp);
      this.mat('fuselampOn', { color: 0x40ff60, basic: true });
      this.group.add(grp);
      this.markRect(x, z, Math.abs(nx) > 0 ? 0.3 : 0.7, Math.abs(nz) > 0 ? 0.3 : 0.7);
      this.hitProxy(0.9, 1.1, 0.5, x, 1.35, z, { kind: 'fusebox' });
      this.reserve(x + nx * 0.8, z + nz * 0.8, 0.7);
      this.fixtures.fusebox = { grp, slots, lamp };
    }
    // safe
    {
      const [cx, cy] = FIXED.safe, x = c2w(cx) + 0.5, z = c2w(cy) + 0.55;
      const grp = new THREE.Group(); grp.position.set(x, 0, z); grp.rotation.y = Math.PI;
      const body = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.8, 0.6), this.mat('safe', { tex: 'metal', color: 0x3b3f44, metal: 0.7, rough: 0.4 })); body.position.y = 0.4; grp.add(body);
      const door = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.7, 0.04), this.mats.safe); door.position.set(0, 0.4, 0.31); grp.add(door);
      const kp = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.18, 0.02), this.mat('kp', { color: 0x111111, emissive: 0x0a2a0a, ei: 1 })); kp.position.set(0.18, 0.5, 0.34); grp.add(kp);
      this.group.add(grp); this.markRect(x, z, 0.7, 0.6);
      this.hitProxy(0.9, 1.0, 0.9, x, 0.5, z, { kind: 'safe' });
      this.reserve(x, z - 0.9, 0.6);
      this.fixtures.safe = { grp, door };
    }
    // security exit panel
    {
      const [cx, cy, side] = FIXED.panel, [x, z, nx, nz] = this.wallPos(cx, cy, side, 0.08), rot = Math.atan2(nx, nz);
      const grp = new THREE.Group(); grp.position.set(x, 1.3, z); grp.rotation.y = rot;
      grp.add(new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.55, 0.14), this.mats.metal));
      const btn = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.05, 16), this.mat('btnRed', { color: 0x8a1010, emissive: 0x300000, ei: 1 }));
      btn.rotation.x = Math.PI / 2; btn.position.set(0, 0, 0.09); grp.add(btn);
      this.mat('btnGreen', { color: 0x10a030, emissive: 0x10a030, ei: 0.8 });
      this.group.add(grp);
      this.hitProxy(0.9, 0.8, 0.5, x, 1.3, z, { kind: 'panel' });
      this.reserve(x + nx * 0.8, z + nz * 0.8, 0.7);
      this.fixtures.panel = { grp, btn };
    }
    // basement grate (alternative exit)
    {
      const [cx, cy] = FIXED.grate, x = c2w(cx), z = c2w(cy);
      const hole = new THREE.Mesh(new THREE.PlaneGeometry(1.1, 1.1), this.mats.black); hole.rotation.x = -Math.PI / 2; hole.position.set(x, 0.005, z); this.group.add(hole);
      const grp = new THREE.Group(); grp.position.set(x, 0.02, z);
      for (let i = 0; i < 7; i++) { const b = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.04, 1.2), this.mats.rust); b.position.x = -0.5 + i * (1 / 6); grp.add(b); }
      for (const s of [-0.6, 0.6]) { const b = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.05, 0.06), this.mats.rust); b.position.z = s; grp.add(b); }
      this.group.add(grp);
      this.hitProxy(1.2, 0.5, 1.2, x, 0.2, z, { kind: 'grate' });
      this.reserve(x, z, 1.3);
      this.fixtures.grate = { grp };
    }
    // founding plaque (code clue)
    {
      const [cx, cy, side] = FIXED.plaque;
      const tex = textTexture('plaque', ['СРЕДНЯЯ ШКОЛА №13', String(this.year), 'ГОД ОСНОВАНИЯ'], 512, 320);
      const m = this.wallPlane(new THREE.MeshStandardMaterial({ map: tex, roughness: 0.35, metalness: 0.6 }), 1.0, 0.62, cx, cy, side, 1.65, 0.03);
      const [x, z] = this.wallPos(cx, cy, side, 0.2);
      this.hitProxy(1.2, 0.9, 0.4, x, 1.65, z, { kind: 'plaque' });
      this.reserve(x, z + 0.6, 0.7);
      this.fixtures.plaque = m;
    }
  }

  buildLockers() {
    LOCKERS.forEach(([cx, cy, side], id) => {
      const [x, z, nx, nz] = this.wallPos(cx, cy, side, 0.3), rot = Math.atan2(nx, nz);
      const grp = new THREE.Group(); grp.position.set(x, 0, z); grp.rotation.y = rot;
      const body = new THREE.Mesh(new THREE.BoxGeometry(0.8, 2.0, 0.55), this.mats.locker); body.position.y = 1.0;
      body.castShadow = this.gfx.shadows; body.receiveShadow = true; grp.add(body);
      this.group.add(grp);
      this.markRect(x, z, Math.abs(nx) > 0.5 ? 0.55 : 0.8, Math.abs(nz) > 0.5 ? 0.55 : 0.8);
      this.reserve(x + nx * 0.9, z + nz * 0.9, 0.6);
      this.hitProxy(0.9, 2.0, 0.7, x, 1.0, z, { kind: 'locker', id });
      this.lockers.push({ id, x, z, nx, nz, rot, occupant: null, grp });
    });
  }

  buildNotes() {
    for (const n of NOTES) {
      const x = c2w(n.cell[0]) + this.rng.range(-0.3, 0.3), z = c2w(n.cell[1]) + this.rng.range(-0.3, 0.3);
      const m = new THREE.Mesh(new THREE.PlaneGeometry(0.21, 0.3), this.mat('notepaper', { tex: 'paper', emissive: 0x2a2620, ei: 0.6 }));
      m.rotation.x = -Math.PI / 2; m.rotation.z = this.rng.range(-1, 1); m.position.set(x, 0.012, z); this.group.add(m);
      this.hitProxy(0.6, 0.35, 0.6, x, 0.15, z, { kind: 'note', id: n.id });
      this.reserve(x, z, 0.6);
      this.notes.set(n.id, n);
    }
  }

  // ---------- items ----------
  makeItemMesh(type) {
    const g = new THREE.Group(), add = (geo, mat, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) => {
      const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); m.castShadow = false; g.add(m); return m; };
    const M = (k, o) => this.mat(k, o);
    switch (type) {
      case 'flashlight':
        add(new THREE.CylinderGeometry(0.03, 0.03, 0.2, 12), M('flbody', { color: 0x24272a, metal: 0.6, rough: 0.4 }), 0, 0.03, 0, 0, 0, Math.PI / 2);
        add(new THREE.CylinderGeometry(0.048, 0.034, 0.07, 12), M('flbody'), 0.13, 0.03, 0, 0, 0, Math.PI / 2);
        add(new THREE.CircleGeometry(0.042, 12), M('lens', { color: 0xfff3c0, basic: true }), 0.166, 0.03, 0, 0, Math.PI / 2, 0); break;
      case 'battery':
        add(new THREE.CylinderGeometry(0.018, 0.018, 0.06, 10), M('batt', { color: 0xc06a10, rough: 0.5 }), 0, 0.018, 0, 0, 0, Math.PI / 2);
        add(new THREE.CylinderGeometry(0.0185, 0.0185, 0.02, 10), M('battb', { color: 0x111111 }), 0.035, 0.018, 0, 0, 0, Math.PI / 2); break;
      case 'fuse':
        add(new THREE.CylinderGeometry(0.022, 0.022, 0.08, 10), M('fuse', { color: 0xe8e2d0, rough: 0.4 }), 0, 0.022, 0, 0, 0, Math.PI / 2);
        for (const s of [-1, 1]) add(new THREE.CylinderGeometry(0.025, 0.025, 0.02, 10), this.mats.metal, s * 0.045, 0.022, 0, 0, 0, Math.PI / 2);
        break;
      case 'key_red': case 'key_blue': {
        const col = type === 'key_red' ? 0xb02020 : 0x2040b0;
        add(new THREE.TorusGeometry(0.022, 0.006, 6, 14), M('brass', { color: 0xb08d3a, metal: 0.9, rough: 0.35 }), 0, 0.006, 0, Math.PI / 2, 0, 0);
        add(new THREE.BoxGeometry(0.07, 0.006, 0.012), M('brass'), 0.055, 0.006, 0);
        add(new THREE.BoxGeometry(0.05, 0.004, 0.035), M('tag_' + type, { color: col, emissive: col, ei: 0.3 }), -0.05, 0.004, 0.01, 0, 0.4, 0); break;
      }
      case 'keycard':
        add(new THREE.BoxGeometry(0.086, 0.004, 0.054), M('card', { color: 0xe8e8e8, rough: 0.3 }), 0, 0.003, 0);
        add(new THREE.BoxGeometry(0.086, 0.0045, 0.012), M('cardstripe', { color: 0x1050a0 }), 0, 0.003, -0.015); break;
      case 'crowbar':
        add(new THREE.BoxGeometry(0.8, 0.025, 0.025), M('crowbar', { color: 0x8a1a12, metal: 0.6, rough: 0.5 }), 0, 0.015, 0);
        add(new THREE.BoxGeometry(0.1, 0.025, 0.025), M('crowbar'), 0.43, 0.04, 0, 0, 0, 0.9); break;
    }
    g.scale.setScalar(1.6);
    return g;
  }
  glowSprite() {
    if (!this._glowTex) {
      const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d');
      const gr = x.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, 'rgba(255,240,200,.9)'); gr.addColorStop(1, 'rgba(255,240,200,0)');
      x.fillStyle = gr; x.fillRect(0, 0, 64, 64); this._glowTex = new THREE.CanvasTexture(c);
    }
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: this._glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.3 }));
    s.scale.set(0.35, 0.35, 0.35); s.position.y = 0.08; return s;
  }
  addItem(id, type, x, z, rotY = 0) {
    const grp = this.makeItemMesh(type); grp.position.set(x, 0, z); grp.rotation.y = rotY;
    const glow = this.glowSprite(); glow.position.set(x, 0.1, z);
    this.group.add(grp); this.group.add(glow);
    const proxy = this.hitProxy(0.55, 0.4, 0.55, x, 0.2, z, { kind: 'item', id });
    this.items.set(id, { id, type, x, z, grp, glow, proxy });
  }
  removeItem(id) {
    const it = this.items.get(id); if (!it) return null;
    this.group.remove(it.grp); this.group.remove(it.glow); this.group.remove(it.proxy);
    this.interactables = this.interactables.filter((m) => m !== it.proxy);
    this.items.delete(id); return it;
  }
  buildItems() {
    ITEM_PLAN.forEach((plan, i) => {
      const [cx, cy] = this.rng.pick(plan.spots);
      const x = c2w(cx) + this.rng.range(-0.4, 0.4), z = c2w(cy) + this.rng.range(-0.4, 0.4);
      this.reserve(x, z, 0.7);
      this.addItem('i' + i, plan.type, x, z, this.rng.range(0, 6.28));
    });
  }

  // ---------- furniture ----------
  desk(x, z, rot) {
    if (!this.canPlace(x, z, 1.2, 0.6)) return;
    const r = this.rng.range(-0.12, 0.12);
    this.box('wood', 1.2, 0.04, 0.6, x, 0.74, z, rot + r, true);
    for (const [a, b] of [[-0.55, -0.25], [0.55, -0.25], [-0.55, 0.25], [0.55, 0.25]]) this.box('metal', 0.03, 0.72, 0.03, x + a, 0.36, z + b, 0, false);
    this.box('wood', 1.1, 0.12, 0.02, x, 0.6, z - 0.28, rot + r, false);
  }
  chair(x, z, rot) {
    if (!this.canPlace(x, z, 0.45, 0.45)) return;
    const fallen = this.rng.chance(0.15);
    if (fallen) { this.box('wood', 0.42, 0.42, 0.04, x, 0.06, z, rot + 0.8, true); this.box('wood', 0.42, 0.04, 0.42, x + 0.1, 0.24, z, rot + 0.8, false); return; }
    this.box('wood', 0.42, 0.04, 0.42, x, 0.45, z, rot, true);
    this.box('wood', 0.42, 0.4, 0.03, x + Math.sin(rot) * 0.2, 0.68, z + Math.cos(rot) * 0.2, rot, false);
    for (const [a, b] of [[-0.18, -0.18], [0.18, -0.18], [-0.18, 0.18], [0.18, 0.18]]) this.box('metal', 0.025, 0.45, 0.025, x + a, 0.225, z + b, 0, false);
  }
  shelf(x, z, rot, h = 2.1) {
    const q = Math.abs(Math.sin(rot)) > 0.7;
    if (!this.canPlace(x, z, q ? 0.4 : 1.8, q ? 1.8 : 0.4)) return false;
    this.box('darkwood', 1.8, h, 0.4, x, h / 2, z, rot, true);
    const g = new THREE.PlaneGeometry(1.7, h - 0.15); g.rotateY(rot); const off = 0.205;
    g.translate(x + Math.sin(rot) * off, h / 2, z + Math.cos(rot) * off); this.addGeo('books', g); return true;
  }
  poster(r, lines) {
    const tex = textTexture('poster', lines, 256, 360);
    const side = this.rng.pick(['n', 's', 'w', 'e']);
    const cx = side === 'w' ? r.x0 : side === 'e' ? r.x1 : this.rng.int(r.x0, r.x1);
    const cy = side === 'n' ? r.y0 : side === 's' ? r.y1 : this.rng.int(r.y0, r.y1);
    const [nx, nz] = SIDE[side]; if (this.ch(cx - nx, cy - nz) !== '#') return;
    const m = this.wallPlane(this.mat('poster' + lines[0], { map: tex, rough: 0.9 }), 0.6, 0.85, cx, cy, side, 1.7, 0.025);
    m.rotation.z = this.rng.range(-0.06, 0.06);
  }
  furnish(r) {
    const rng = this.rng, cx = r.cx, cz = r.cz;
    switch (r.ch) {
      case 'c': {
        const lines = r.x0 < 5 ? ['Тема урока:', 'Правила поведения', 'НЕ БЕГАТЬ В КОРИДОРАХ'] : ['Домашнее задание:', '§ 13, упр. 4', 'После звонка не задерживаться'];
        const bm = this.mat('board' + r.x0, { map: textTexture('board', lines, 1024, 300), rough: 0.95 });
        const b = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 1.25), bm); b.position.set(cx, 1.55, r.Z0 + 0.03); this.group.add(b);
        this.box('darkwood', 4.3, 0.06, 0.1, cx, 0.9, r.Z0 + 0.06, 0, false);
        if (this.canPlace(cx, r.Z0 + 1.7, 1.6, 0.8)) { this.box('wood', 1.6, 0.06, 0.8, cx, 0.76, r.Z0 + 1.7, 0, true); this.box('wood', 1.5, 0.7, 0.05, cx, 0.4, r.Z0 + 1.35, 0, false); this.chair(cx, r.Z0 + 1.0, Math.PI); }
        for (const dz of [3.7, 6.1]) for (const dx of [-4.2, -2.1, 0, 2.1, 4.2]) {
          if (Math.abs(dx) === 2.1) continue;
          this.desk(cx + dx - 0.35, r.Z0 + dz, 0); this.chair(cx + dx - 0.35, r.Z0 + dz + 0.55, 0);
          if (rng.chance(0.6)) { this.desk(cx + dx + 0.95, r.Z0 + dz, 0); this.chair(cx + dx + 0.95, r.Z0 + dz + 0.55, 0); }
        }
        for (let i = 0; i < 2; i++) this.poster(r, rng.pick([['ЗНАНИЕ —', 'СИЛА'], ['ТАБЛИЦА', 'УМНОЖЕНИЯ'], ['ГЕОГРАФИЯ'], ['БЕРЕГИ', 'ПРИРОДУ']]));
        this.shelf(r.X1 - 0.25, cz, -Math.PI / 2, 1.6);
        break;
      }
      case 'l': {
        for (let x = r.X0 + 1.2; x < r.X1 - 1; x += 1.9) this.shelf(x, r.Z0 + 0.22, 0);
        for (const z of [r.Z0 + 3.4, r.Z0 + 5.6]) for (let x = r.X0 + 2.4; x < r.X1 - 3; x += 2.3) this.shelf(x, z, 0);
        if (this.canPlace(cx, r.Z1 - 1.8, 3, 1)) { this.box('wood', 3, 0.06, 1, cx, 0.76, r.Z1 - 1.8, 0, true); for (const dx of [-1, 0, 1]) { this.chair(cx + dx, r.Z1 - 1.0, 0); } }
        for (let i = 0; i < 6; i++) { const x = rng.range(r.X0 + 1, r.X1 - 1), z = rng.range(r.Z0 + 1, r.Z1 - 1); if (this.canPlace(x, z, 0.3, 0.3)) this.box('books', 0.25, 0.05, 0.18, x, 0.025, z, rng.range(0, 3), false); }
        this.poster(r, ['ЧИТАЙ!', 'КНИГА —', 'ЛУЧШИЙ ДРУГ']);
        break;
      }
      case 'k': {
        if (this.canPlace(cx, r.Z0 + 0.6, 6, 0.8)) { this.box('metal', 6, 0.95, 0.8, cx - 1, 0.475, r.Z0 + 0.6, 0, true); }
        for (const z of [r.Z0 + 3.4, r.Z0 + 6.2]) for (const x of [r.X0 + 3.4, r.X0 + 9.6, r.X0 + 15.8]) {
          if (!this.canPlace(x, z, 3.2, 1.9)) continue;
          this.box('wood', 3.2, 0.06, 0.9, x, 0.75, z, 0, true);
          for (const s of [-1, 1]) { this.box('metal', 0.05, 0.72, 0.6, x + s * 1.4, 0.36, z, 0, false); this.box('wood', 3.0, 0.05, 0.3, x, 0.45, z + s * 0.75, 0, true); }
        }
        this.poster(r, ['ПРИЯТНОГО', 'АППЕТИТА']);
        break;
      }
      case 't': {
        for (let z = r.Z0 + 0.9; z < r.Z1 - 0.8; z += 1.6) this.tryBox('metal', 0.6, 2.0, 1.2, r.X0 + 0.32, 1.0, z);
        for (let i = 0; i < 3; i++) this.cyl('rust', 0.08, 0.08, r.X1 - r.X0, cx, WALL_H - 0.25 - i * 0.22, r.Z1 - 0.3 - i * 0.25, 10, false, 0, Math.PI / 2);
        this.tryBox('wood', 1.0, 0.6, 0.8, r.X1 - 1.5, 0.3, r.Z1 - 0.8);
        break;
      }
      case 'h': {
        for (const [px, pz] of [[12, 11], [12, 14], [24, 11], [24, 14]]) { const x = c2w(px), z = c2w(pz); if (this.canPlace(x, z, 0.8, 0.8)) { this.box('wall', 0.8, WALL_H, 0.8, x, WALL_H / 2, z, 0, true); } }
        if (this.canPlace(cx, cz + 2.4, 3.4, 1)) { this.box('darkwood', 3.4, 1.05, 0.9, cx, 0.525, cz + 2.4, 0, true); }
        for (const x of [r.X0 + 2, r.X1 - 2]) for (const z of [r.Z0 + 3, r.Z1 - 3]) this.tryBox('wood', 1.8, 0.45, 0.45, x, 0.225, z);
        if (this.canPlace(r.X1 - 0.3, cz, 0.5, 2)) { this.box('darkwood', 0.5, 1.8, 2, r.X1 - 0.3, 0.9, cz, 0, true); this.box('books', 0.02, 1.4, 1.8, r.X1 - 0.56, 1.0, cz, 0, false); }
        this.poster(r, ['ДОСКА ПОЧЁТА']); this.poster(r, ['РАСПИСАНИЕ', 'ЗВОНКОВ']);
        break;
      }
      case 'g': {
        for (let z = r.Z0 + 1.2; z < r.Z1 - 1; z += 2.4) this.tryBox('wood', 0.4, 0.45, 2.0, r.X0 + 0.4, 0.225, z);
        for (let z = r.Z0 + 0.8; z < r.Z1 - 1; z += 1.1) this.box('wood', 0.06, 2.6, 1.0, r.X1 - 0.05, 1.3, z, 0, false);
        const hx = cx, hz = r.Z1 - 0.3;
        this.box('white', 1.8, 1.05, 0.04, hx, 2.6, hz - 0.1, 0, false);
        this.cyl('crowbar', 0.23, 0.23, 0.02, hx, 2.2, hz - 0.45, 16, false);
        for (let i = 0; i < 3; i++) this.tryBox('fabric', 1.0, 0.08, 2.0, rng.range(r.X0 + 2, r.X1 - 2), 0.04, rng.range(r.Z0 + 2, r.Z1 - 3), rng.range(-0.3, 0.3));
        break;
      }
      case 'm': {
        for (let z = r.Z0 + 1.4; z < r.Z1 - 1.5; z += 2.6) {
          if (!this.canPlace(r.X0 + 1.1, z, 2.0, 0.95)) continue;
          this.box('metal', 2.0, 0.08, 0.9, r.X0 + 1.1, 0.6, z, 0, true); this.box('white', 1.9, 0.14, 0.85, r.X0 + 1.1, 0.71, z, 0, false); this.box('white', 0.5, 0.1, 0.6, r.X0 + 0.35, 0.82, z, 0, false);
          for (const [a, b] of [[-0.9, -0.4], [0.9, -0.4], [-0.9, 0.4], [0.9, 0.4]]) this.box('metal', 0.04, 0.6, 0.04, r.X0 + 1.1 + a, 0.3, z + b, 0, false);
        }
        this.tryBox('white', 1.0, 1.9, 0.45, r.X1 - 0.3, 0.95, r.Z0 + 1.3, Math.PI / 2);
        this.tryBox('white', 0.6, 0.9, 0.5, r.X1 - 0.35, 0.45, r.Z1 - 1.3, Math.PI / 2);
        this.poster(r, ['МОЙТЕ', 'РУКИ']);
        break;
      }
      case 'd': {
        if (this.canPlace(cx, cz - 0.6, 2.2, 1.0)) { this.box('darkwood', 2.2, 0.8, 1.0, cx, 0.4, cz - 0.6, 0, true); this.chair(cx, cz - 1.5, Math.PI); }
        this.shelf(r.X0 + 1.2, r.Z0 + 0.22, 0); this.shelf(r.X0 + 3.1, r.Z0 + 0.22, 0);
        this.tryBox('fabric', 2.0, 0.45, 0.8, r.X0 + 1.4, 0.225, r.Z1 - 0.6);
        break;
      }
      case 'v': {
        for (const x of [r.X0 + 0.5, r.X1 - 0.5]) for (let z = r.Z0 + 1.6; z < r.Z1 - 2; z += 2.2) this.cyl('metal', 0.03, 0.03, 1.8, x, 0.9, z, 8, true);
        this.poster(r, ['ОБЪЯВЛЕНИЕ', 'Школа закрыта', 'до особого', 'распоряжения']);
        break;
      }
      case 's': {
        if (this.canPlace(cx - 0.6, r.Z0 + 0.7, 3.0, 0.9)) {
          this.box('metal', 3.0, 0.8, 0.9, cx - 0.6, 0.4, r.Z0 + 0.7, 0, true);
          this.mat('screenOff', { color: 0x050807 }); this.mat('screenOn', { color: 0x9fd8c0, basic: true });
          const mon = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 0.5), this.mats.screenOff); mon.position.set(cx - 0.6, 1.3, r.Z0 + 0.32); this.group.add(mon);
          this.box('plastic', 2.6, 0.6, 0.3, cx - 0.6, 1.3, r.Z0 + 0.15, 0, false);
          this.fixtures.monitors = mon; this.chair(cx - 0.6, r.Z0 + 1.6, Math.PI);
        }
        this.tryBox('metal', 0.6, 1.9, 0.5, r.X0 + 0.35, 0.95, r.Z1 - 1.0, Math.PI / 2);
        break;
      }
      case 'b': {
        this.cyl('rust', 0.8, 0.8, 2.4, r.X0 + 1.4, 1.2, r.Z0 + 1.6, 18, true);
        for (let i = 0; i < 4; i++) this.cyl('rust', 0.1, 0.1, r.X1 - r.X0, cx, WALL_H - 0.3 - (i % 2) * 0.25, r.Z0 + 0.4 + i * 0.5, 10, false, 0, Math.PI / 2);
        for (let i = 0; i < 6; i++) { const s = rng.range(0.6, 1.0); this.tryBox('wood', s, s, s, rng.range(r.X0 + 1, r.X1 - 1), s / 2, rng.range(r.Z0 + 3, r.Z1 - 0.8), rng.range(0, 1.5)); }
        break;
      }
    }
  }
  buildCorridorDressing() {
    // scattered papers & debris in corridors (no collision)
    for (let i = 0; i < 40; i++) {
      const x = this.rng.range(CELL * 1.2, CELL * (W - 1.2)), z = this.rng.range(CELL, CELL * (H - 1));
      if (this.regionAt(x, z) !== '.' || !this.canPlace(x, z, 0.3, 0.3)) continue;
      const g = new THREE.PlaneGeometry(0.21, 0.3); g.rotateX(-Math.PI / 2); g.rotateY(this.rng.range(0, 6)); g.translate(x, 0.006 + i * 0.0002, z); this.addGeo('paper', g);
    }
    // benches along corridors
    for (const [x, y, side] of [[10, 6, 'n'], [23, 6, 'n'], [20, 19, 's'], [30, 18, 'n']]) {
      const [px, pz, nx] = this.wallPos(x, y, side, 0.3);
      this.tryBox('wood', 1.8, 0.45, 0.45, px, 0.225, pz, Math.abs(nx) > 0.5 ? Math.PI / 2 : 0);
    }
    // fallen ceiling tiles
    for (let i = 0; i < 6; i++) {
      const x = this.rng.range(CELL * 2, CELL * (W - 2)), z = this.rng.range(CELL * 2, CELL * (H - 2));
      if (this.regionAt(x, z) === '#' || !this.canPlace(x, z, 0.6, 0.6)) continue;
      const g = new THREE.BoxGeometry(0.6, 0.02, 0.6); g.rotateY(this.rng.range(0, 3)); g.rotateZ(this.rng.range(-0.15, 0.15)); g.translate(x, 0.03, z); this.addGeo('ceilingtile', g);
    }
    this.mat('ceilingtile', { tex: 'ceiling' });
  }
  buildWindows() {
    const wm = this.mat('window', { tex: 'window', basic: true });
    wm.color = new THREE.Color(0x9aa4b8);
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      const c = MAP[y][x]; if (!/[a-z]/.test(c) || c === 'c' || c === 'b' || c === 't') continue;
      for (const [side, ox, oy] of [['n', 0, -1], ['s', 0, 1], ['w', -1, 0], ['e', 1, 0]]) {
        const wx = x + ox, wy = y + oy; if (wx !== 0 && wy !== 0 && wx !== W - 1 && wy !== H - 1) continue;
        if (this.ch(wx, wy) !== '#' || !this.rng.chance(0.55)) continue;
        this.wallPlane(wm, 1.5, 1.3, x, y, side, 1.75, 0.02);
      }
    }
  }
  buildLamps() {
    const fix = [];
    for (const r of this.rooms) for (let y = r.y0; y <= r.y1; y++) for (let x = r.x0; x <= r.x1; x++) {
      if ((x - r.x0) % 3 === 1 && (y - r.y0) % 2 === 1) fix.push({ x: c2w(x), z: c2w(y), emergency: false });
    }
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      if (MAP[y][x] !== '.') continue;
      if (x % 4 === 2 && (y === 6 || y === 18 || (y === 9 && false))) fix.push({ x: c2w(x), z: c2w(y) + CELL / 2, emergency: x % 8 === 2 });
    }
    // an emergency lamp near each locked door so players see where to go
    for (const d of this.doors) fix.push({ x: d.x, z: d.z, emergency: true, small: true });
    this.lamps = fix.map((f) => ({ ...f, flicker: this.rng.chance(0.18), phase: this.rng.range(0, 100), on: 0 }));
    const geo = new THREE.BoxGeometry(1.1, 0.06, 0.28);
    this.fixtureMesh = new THREE.InstancedMesh(geo, new THREE.MeshBasicMaterial({ color: 0xffffff }), this.lamps.length);
    const m = new THREE.Matrix4();
    this.lamps.forEach((l, i) => { m.makeTranslation(l.x, WALL_H - 0.04 - (l.small ? 0.25 : 0), l.z); if (l.small) m.scale(new THREE.Vector3(0.25, 1, 0.6)); this.fixtureMesh.setMatrixAt(i, m); this.fixtureMesh.setColorAt(i, new THREE.Color(0x222222)); });
    this.group.add(this.fixtureMesh);
    this.pool = [];
    for (let i = 0; i < this.gfx.lights; i++) {
      const L = new THREE.PointLight(0xffffff, 0, 10, 2); L.castShadow = false; this.group.add(L); this.pool.push(L);
    }
    this.hemi = new THREE.HemisphereLight(0x7d8aa9, 0x2a2018, 0.9); this.group.add(this.hemi);
    this.refreshFixtureColors(true);
  }
  lampLevel(l) {
    if (this.power && !l.small) {
      if (!l.flicker) return 1;
      const t = this.t + l.phase, f = Math.sin(t * 13) + Math.sin(t * 7.3) + Math.sin(t * 2.1);
      return f > 1.3 ? 0.08 : 1;
    }
    if (!this.power && l.emergency) return 0.55 + 0.45 * (Math.sin((this.t + l.phase) * 1.4) > -0.6 ? 1 : 0.2);
    return 0;
  }
  refreshFixtureColors(force) {
    if (!this.fixtureMesh) return;
    const c = new THREE.Color(); let dirty = false;
    this.lamps.forEach((l, i) => {
      const v = this.lampLevel(l), key = Math.round(v * 10);
      if (!force && key === l.on) return; l.on = key; dirty = true;
      if (v <= 0) c.set(0x1c1c1c);
      else if (this.power && !l.small) c.setRGB(1.0 * v + 0.1, 0.96 * v + 0.1, 0.86 * v + 0.1);
      else c.setRGB(0.9 * v + 0.1, 0.12 * v, 0.08 * v);
      this.fixtureMesh.setColorAt(i, c);
    });
    if (dirty || force) this.fixtureMesh.instanceColor.needsUpdate = true;
  }
  updateLights(dt, pos) {
    this.t += dt;
    this.refreshFixtureColors(false);
    this.lightTimer -= dt;
    if (this.lightTimer <= 0) {
      this.lightTimer = 0.25;
      const cand = this.lamps.filter((l) => (this.power ? !l.small : l.emergency))
        .map((l) => ({ l, d: (l.x - pos.x) ** 2 + (l.z - pos.z) ** 2 })).filter((o) => o.d < 22 * 22)
        .sort((a, b) => a.d - b.d).slice(0, this.pool.length);
      this.assigned = cand.map((o) => o.l);
    }
    const as = this.assigned || [];
    this.pool.forEach((L, i) => {
      const l = as[i];
      if (!l) { L.intensity = 0; return; }
      const v = this.lampLevel(l);
      L.position.set(l.x, WALL_H - 0.35, l.z);
      if (this.power) { L.color.setHex(0xffe2b8); L.intensity = 9 * v; L.distance = 11; }
      else { L.color.setHex(0xff2a18); L.intensity = 3.2 * v; L.distance = 7; }
    });
    this.hemi.intensity = this.power ? 1.6 : 0.9;
  }
  update(dt) {
    for (const d of this.doors) {
      const target = d.open ? d.openAngle : 0;
      if (Math.abs(d.angle - target) > 0.001) {
        d.angle += Math.sign(target - d.angle) * Math.min(Math.abs(target - d.angle), dt * 3.2);
        d.pivot.rotation.y = d.angle;
      }
    }
    const pulse = 0.22 + 0.12 * Math.sin(this.t * 3);
    for (const it of this.items.values()) it.glow.material.opacity = pulse;
  }

  // ---------- utilities ----------
  nearestFree(x, z) {
    let sx = Math.floor(x / SS), sz = Math.floor(z / SS);
    if (!this.blockedMove(sx, sz)) return [x, z];
    for (let r = 1; r < 8; r++) for (let dz = -r; dz <= r; dz++) for (let dx = -r; dx <= r; dx++) {
      if (!this.blockedMove(sx + dx, sz + dz)) return [(sx + dx + 0.5) * SS, (sz + dz + 0.5) * SS];
    }
    return [x, z];
  }
  // reachability self-check: every item, note and puzzle object must be reachable from the start
  validate() {
    const seen = new Uint8Array(this.subW * this.subH), q = [];
    const [sx0, sz0] = PLAYER_SPAWNS[0].map((c) => Math.floor(c2w(c) / SS));
    q.push(sz0 * this.subW + sx0); seen[q[0]] = 1;
    while (q.length) {
      const i = q.pop(), sx = i % this.subW, sz = (i / this.subW) | 0;
      for (const [dx, dz] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const nx = sx + dx, nz = sz + dz; if (!this.inside(nx, nz)) continue;
        const j = this.idx(nx, nz); if (seen[j] || this.grid[j]) continue; // doors treated as passable
        seen[j] = 1; q.push(j);
      }
    }
    const near = (x, z) => { const sx = Math.floor(x / SS), sz = Math.floor(z / SS);
      for (let r = 0; r <= 2; r++) for (let dz = -r; dz <= r; dz++) for (let dx = -r; dx <= r; dx++) if (this.inside(sx + dx, sz + dz) && seen[this.idx(sx + dx, sz + dz)]) return true; return false; };
    const problems = [];
    for (const it of this.items.values()) if (!near(it.x, it.z)) problems.push('item ' + it.type);
    for (const m of this.interactables) { const ia = m.userData.ia; if (ia.kind === 'door' || ia.kind === 'item') continue; if (!near(m.position.x, m.position.z)) problems.push(ia.kind + (ia.id ?? '')); }
    for (const [x, y] of PATROL) if (!near(c2w(x), c2w(y))) problems.push('patrol ' + x + ',' + y);
    this.problems = problems;
    if (problems.length) console.warn('[LAST BELL] unreachable:', problems.join(', '));
  }
  dispose() {
    this.group.traverse((o) => { if (o.geometry) o.geometry.dispose(); });
    for (const m of Object.values(this.mats)) m.dispose();
    this.scene.remove(this.group);
  }
}
