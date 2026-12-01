// The Watcher: procedural humanoid model + perception (sight cone, line of sight, light, noise)
// + state machine PATROL / INVESTIGATE / SEARCH / CHASE / LOST_TARGET / RETURN_TO_PATROL.
// Runs only on the authority (solo or host); clients interpolate network snapshots.
import * as THREE from 'three';
import { PATROL, ENEMY_SPAWN, SS } from './config.js';
import { c2w } from './world.js';

const SPEED = { walk: 1.45, fast: 2.5, run: 3.75 };

export function makeHumanoid(opt = {}) {
  const std = (c, r = 0.85, m = 0) => new THREE.MeshStandardMaterial({ color: c, roughness: r, metalness: m });
  const coat = std(opt.coat ?? 0x2f332b), pants = std(opt.pants ?? 0x1e1f22), skin = std(opt.skin ?? 0xa48a76, 0.7);
  const boots = std(0x0f0e0d, 0.6), dark = std(0x111111), hatM = std(opt.hat ?? 0x1c1d1a);
  const cast = (m) => { m.castShadow = true; return m; };
  const root = new THREE.Group();
  const hips = new THREE.Group(); hips.position.y = 0.98; root.add(hips);
  const torso = new THREE.Group(); hips.add(torso);
  const chest = cast(new THREE.Mesh(new THREE.CapsuleGeometry(0.19, 0.42, 4, 12), coat)); chest.position.y = 0.36; chest.scale.set(1.28, 1, 0.78); torso.add(chest);
  const skirt = cast(new THREE.Mesh(new THREE.CylinderGeometry(0.25, opt.watcher ? 0.34 : 0.26, opt.watcher ? 0.66 : 0.25, 14, 1, true), coat));
  skirt.material = coat.clone(); skirt.material.side = THREE.DoubleSide; skirt.position.y = opt.watcher ? -0.14 : 0.02; torso.add(skirt);
  for (let i = 0; i < 4; i++) { const b = new THREE.Mesh(new THREE.SphereGeometry(0.014, 6, 4), dark); b.position.set(0, 0.55 - i * 0.14, 0.155); torso.add(b); }
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.052, 0.06, 0.12, 8), skin); neck.position.y = 0.74; torso.add(neck);
  const head = new THREE.Group(); head.position.y = 0.88; torso.add(head);
  const skull = cast(new THREE.Mesh(new THREE.SphereGeometry(0.115, 16, 12), skin)); skull.scale.set(0.92, 1.12, 1.02); head.add(skull);
  const jaw = new THREE.Mesh(new THREE.SphereGeometry(0.085, 12, 8), skin); jaw.scale.set(1, 0.7, 1); jaw.position.set(0, -0.07, 0.025); head.add(jaw);
  const nose = new THREE.Mesh(new THREE.ConeGeometry(0.018, 0.05, 6), skin); nose.rotation.x = Math.PI / 2; nose.position.set(0, -0.005, 0.115); head.add(nose);
  for (const s of [-1, 1]) {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.019, 8, 6), opt.watcher ? new THREE.MeshBasicMaterial({ color: 0x1a0a06 }) : dark);
    eye.position.set(s * 0.04, 0.025, 0.098); head.add(eye);
    const brow = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.012, 0.02), dark); brow.position.set(s * 0.04, 0.055, 0.104); brow.rotation.z = s * -0.25; head.add(brow);
    const ear = new THREE.Mesh(new THREE.SphereGeometry(0.025, 6, 6), skin); ear.scale.set(0.5, 1, 0.8); ear.position.set(s * 0.108, 0.0, 0); head.add(ear);
  }
  if (opt.watcher) {
    const crown = cast(new THREE.Mesh(new THREE.CylinderGeometry(0.115, 0.125, 0.09, 16), hatM)); crown.position.y = 0.1; head.add(crown);
    const brim = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.13, 0.012, 16), hatM); brim.position.set(0, 0.06, 0.06); brim.scale.set(1, 1, 1.25); head.add(brim);
  } else {
    const hair = new THREE.Mesh(new THREE.SphereGeometry(0.12, 12, 8, 0, Math.PI * 2, 0, Math.PI / 2), std(opt.hair ?? 0x2a1d12)); hair.position.y = 0.02; head.add(hair);
  }
  const arms = [], legs = [];
  for (const s of [-1, 1]) {
    const sh = new THREE.Group(); sh.position.set(s * 0.26, 0.6, 0); torso.add(sh);
    const up = cast(new THREE.Mesh(new THREE.CapsuleGeometry(0.058, 0.24, 4, 8), coat)); up.position.y = -0.15; sh.add(up);
    const el = new THREE.Group(); el.position.y = -0.3; sh.add(el);
    const fo = cast(new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.22, 4, 8), coat)); fo.position.y = -0.13; el.add(fo);
    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.045, 8, 6), skin); hand.scale.set(0.8, 1.1, 0.6); hand.position.y = -0.29; el.add(hand);
    arms.push({ sh, el, hand });
    const hp = new THREE.Group(); hp.position.set(s * 0.11, 0, 0); hips.add(hp);
    const th = cast(new THREE.Mesh(new THREE.CapsuleGeometry(0.078, 0.34, 4, 8), pants)); th.position.y = -0.21; hp.add(th);
    const kn = new THREE.Group(); kn.position.y = -0.44; hp.add(kn);
    const sn = cast(new THREE.Mesh(new THREE.CapsuleGeometry(0.066, 0.34, 4, 8), pants)); sn.position.y = -0.2; kn.add(sn);
    const bt = cast(new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.09, 0.27), boots)); bt.position.set(0, -0.48, 0.05); kn.add(bt);
    legs.push({ hp, kn });
  }
  return { root, hips, torso, head, arms, legs, phase: 0, look: 0 };
}

export function animateHumanoid(h, dt, speed, o = {}) {
  const run = Math.min(1, Math.max(0, (speed - 2) / 1.8)), moving = Math.min(1, speed / 1.2);
  h.phase += dt * (speed * 2.6 + (speed > 0.05 ? 1.2 : 0));
  const amp = (0.32 + 0.38 * run) * moving, s = Math.sin(h.phase);
  h.legs[0].hp.rotation.x = s * amp; h.legs[1].hp.rotation.x = -s * amp;
  h.legs[0].kn.rotation.x = Math.max(0, Math.sin(h.phase + Math.PI / 2)) * amp * 1.5;
  h.legs[1].kn.rotation.x = Math.max(0, Math.sin(h.phase - Math.PI / 2)) * amp * 1.5;
  const armAmp = amp * 0.85;
  h.arms[0].sh.rotation.x = -s * armAmp; h.arms[0].el.rotation.x = -0.2 - run * 0.9;
  if (!o.lantern) { h.arms[1].sh.rotation.x = s * armAmp; h.arms[1].el.rotation.x = -0.2 - run * 0.9; }
  else { h.arms[1].sh.rotation.x = -0.25 + s * armAmp * 0.25; h.arms[1].el.rotation.x = -0.9; }
  h.hips.position.y = 0.98 + Math.abs(Math.cos(h.phase)) * 0.035 * moving - (o.crouch ? 0.35 : 0);
  const lean = (o.lean ?? 0) + run * 0.22 + (o.crouch ? 0.35 : 0);
  h.torso.rotation.x += (lean - h.torso.rotation.x) * Math.min(1, dt * 6);
  h.look += ((o.look ?? 0) - h.look) * Math.min(1, dt * 4);
  h.head.rotation.y = h.look;
  if (speed < 0.05) { const br = Math.sin(performance.now() * 0.0015) * 0.01; h.torso.position.y = br; }
}

export class Enemy {
  constructor(game) {
    this.game = game; this.world = game.world; this.nav = game.nav; this.diff = game.diffCfg;
    this.model = makeHumanoid({ watcher: true });
    this.model.root.scale.setScalar(1.06);
    // lantern in the right hand
    const lan = new THREE.Group();
    lan.add(new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.16, 0.11), new THREE.MeshStandardMaterial({ color: 0x1a1a1a, metalness: 0.7, roughness: 0.4, wireframe: false })));
    const glass = new THREE.Mesh(new THREE.BoxGeometry(0.085, 0.12, 0.085), new THREE.MeshBasicMaterial({ color: 0xffb060 })); lan.add(glass);
    lan.position.set(0, -0.42, 0.04); this.model.arms[1].el.add(lan);
    this.lantern = new THREE.PointLight(0xff9a40, 4, 8, 2); this.lantern.position.set(0, -0.42, 0.12); this.model.arms[1].el.add(this.lantern);
    this.glass = glass;
    game.scene.add(this.model.root);
    this.pos = new THREE.Vector3(c2w(ENEMY_SPAWN[0]), 0, c2w(ENEMY_SPAWN[1]));
    this.yaw = 0; this.state = 'PATROL'; this.path = null; this.pi = 0; this.goal = null;
    this.timer = 0; this.wait = 0; this.replanT = 0; this.waitDoor = 0; this.grace = 3;
    this.target = null; this.lastKnown = null; this.lastSeenT = -99; this.sees = false; this.lockerTarget = null;
    this.susp = {}; this.speed = 0; this.look = 0; this.stepAcc = 0; this.t = 0;
    this.stuckT = 0; this.stuckPos = this.pos.clone(); this.lastPatrol = -1; this.searchCenter = null; this.searchDur = 8;
    this.net = { x: this.pos.x, z: this.pos.z, yaw: 0 };
    this.sync();
  }
  setState(s) { if (this.state === s) return; this.state = s; this.timer = 0; this.path = null; this.wait = 0; }
  planTo(x, z) {
    this.goal = { x, z };
    const p = this.nav.find(this.pos.x, this.pos.z, x, z);
    this.path = p; this.pi = p ? 1 : 0; return !!p;
  }
  pathDone() { return !this.path || this.pi >= this.path.length; }

  // ---------- perception ----------
  perceive(dt) {
    const fx = Math.sin(this.yaw), fz = Math.cos(this.yaw), cosFov = Math.cos(THREE.MathUtils.degToRad(58));
    const eyeY = 1.75; let best = null, bestD = 1e9; this.sees = false;
    for (const p of this.game.allPlayers()) {
      if (!p.alive) continue;
      if (p.hidden !== null) {
        if (this.state === 'CHASE' && this.target === p.id && this.t - this.lastSeenT < 1.2 && Math.hypot(p.x - this.pos.x, p.z - this.pos.z) < 9) this.lockerTarget = p.hidden;
        this.susp[p.id] = 0; continue;
      }
      const dx = p.x - this.pos.x, dz = p.z - this.pos.z, d = Math.hypot(dx, dz);
      let view = 15 * this.diff.view; if (!p.lit) view *= 0.55; if (p.crouch) view *= 0.7;
      let seen = false;
      if (this.grace <= 0 && d < view) {
        const inCone = d < 1.7 || ((dx * fx + dz * fz) / (d || 1)) > cosFov;
        if (inCone) seen = this.world.lineOfSight(this.pos.x, this.pos.z, p.x, p.z);
      }
      let s = this.susp[p.id] || 0;
      if (seen) { s += dt * (1.0 + 7 / (d + 0.5)) * (this.state === 'CHASE' ? 5 : 1) * (p.lit ? 1.3 : 0.8); if (d < 2.6) s = 1; }
      else s -= dt * 0.22;
      s = Math.max(0, Math.min(1.2, s)); this.susp[p.id] = s;
      if (seen && s >= 1 && d < bestD) { best = p; bestD = d; }
      if (seen && this.state === 'CHASE' && this.target === p.id) { this.sees = true; this.lastKnown = { x: p.x, z: p.z }; this.lastSeenT = this.t; }
    }
    if (best && (this.state !== 'CHASE' || !this.sees)) {
      if (this.state !== 'CHASE') this.game.emit({ t: 'spotted', pid: best.id });
      this.target = best.id; this.lastKnown = { x: best.x, z: best.z }; this.lastSeenT = this.t; this.sees = true; this.lockerTarget = null;
      this.setState('CHASE');
    }
    // suspicion without full detection makes him glance / step toward the player
    if (this.state === 'PATROL' || this.state === 'RETURN_TO_PATROL') {
      for (const p of this.game.allPlayers()) if ((this.susp[p.id] || 0) > 0.45) { this.hearRaw(p.x, p.z); break; }
    }
  }
  hear(x, z, radius) {
    if (this.grace > 0) return;
    let r = radius; if (!this.world.lineOfSight(this.pos.x, this.pos.z, x, z)) r *= 0.6;
    if (Math.hypot(x - this.pos.x, z - this.pos.z) > r) return;
    this.hearRaw(x, z);
  }
  hearRaw(x, z) {
    if (this.state === 'CHASE') { if (!this.sees) { this.lastKnown = { x, z }; this.path = null; } return; }
    this.look = Math.atan2(x - this.pos.x, z - this.pos.z) - this.yaw;
    this.setState('INVESTIGATE'); this.planTo(x, z); this.game.emit({ t: 'enemyHeard' });
  }
  catchDone() {
    this.grace = 5; this.target = null; this.lockerTarget = null; this.susp = {}; this.sees = false;
    this.setState('RETURN_TO_PATROL');
  }

  // ---------- AI tick (authority) ----------
  update(dt) {
    this.t += dt; this.timer += dt; this.grace = Math.max(0, this.grace - dt);
    this.perceive(dt);
    let speed = 0, look = 0;
    const sp = this.diff.speed;
    switch (this.state) {
      case 'PATROL': {
        speed = SPEED.walk * sp;
        if (this.pathDone()) {
          if (this.path) { this.path = null; this.wait = 1 + Math.random() * 2.5; }
          if (this.wait > 0) { this.wait -= dt; speed = 0; look = Math.sin(this.t * 1.3) * 0.9; }
          else for (let k = 0; k < 6; k++) {
            let i; do i = Math.floor(Math.random() * PATROL.length); while (i === this.lastPatrol);
            this.lastPatrol = i; if (this.planTo(c2w(PATROL[i][0]), c2w(PATROL[i][1]))) break;
          }
        }
        break;
      }
      case 'INVESTIGATE': {
        speed = SPEED.fast * sp;
        if (!this.path) { if (!this.goal || !this.planTo(this.goal.x, this.goal.z)) { this.startSearch(this.pos.x, this.pos.z); break; } }
        if (this.pathDone() || Math.hypot(this.goal.x - this.pos.x, this.goal.z - this.pos.z) < 1.0) this.startSearch(this.goal.x, this.goal.z);
        if (this.timer > 25) this.setState('RETURN_TO_PATROL');
        break;
      }
      case 'SEARCH': {
        speed = SPEED.walk * sp; look = Math.sin(this.t * 2.1) * 1.0;
        if (this.timer > this.searchDur) { this.setState('RETURN_TO_PATROL'); break; }
        if (this.pathDone()) {
          if (this.path) { this.path = null; this.wait = 0.8 + Math.random(); }
          if (this.wait > 0) { this.wait -= dt; speed = 0; }
          else for (let k = 0; k < 6; k++) {
            const a = Math.random() * 6.28, r = 1.5 + Math.random() * 4.5;
            const [x, z] = this.world.nearestFree(this.searchCenter.x + Math.cos(a) * r, this.searchCenter.z + Math.sin(a) * r);
            if (this.planTo(x, z)) break;
          }
        }
        break;
      }
      case 'CHASE': {
        speed = SPEED.run * sp;
        const tp = this.game.allPlayers().find((p) => p.id === this.target);
        if (!tp || !tp.alive) { this.setState('LOST_TARGET'); break; }
        if (this.lockerTarget !== null) {
          const L = this.world.lockers[this.lockerTarget], fx = L.x + L.nx * 0.8, fz = L.z + L.nz * 0.8;
          if (!this.path || this.replanT <= 0) { this.planTo(fx, fz); this.replanT = 1; }
          if (Math.hypot(fx - this.pos.x, fz - this.pos.z) < 1.0) {
            if (L.occupant !== null) this.game.catchPlayer(L.occupant, true); else this.setState('LOST_TARGET');
          }
        } else if (this.sees) {
          if (this.replanT <= 0 || !this.path) { this.planTo(tp.x, tp.z); this.replanT = 0.35; }
          if (Math.hypot(tp.x - this.pos.x, tp.z - this.pos.z) < 0.95) this.game.catchPlayer(tp.id, false);
        } else {
          if (!this.path && this.lastKnown) this.planTo(this.lastKnown.x, this.lastKnown.z);
          if (!this.lastKnown || this.pathDone() || Math.hypot(this.lastKnown.x - this.pos.x, this.lastKnown.z - this.pos.z) < 0.9 || this.t - this.lastSeenT > 12) this.setState('LOST_TARGET');
        }
        break;
      }
      case 'LOST_TARGET': {
        speed = 0; look = Math.sin(this.timer * 2.4) * 1.2;
        if (this.timer > 2.5) this.startSearch(this.lastKnown ? this.lastKnown.x : this.pos.x, this.lastKnown ? this.lastKnown.z : this.pos.z, 9);
        break;
      }
      case 'RETURN_TO_PATROL': {
        speed = SPEED.walk * sp;
        if (!this.path) {
          let best = null, bd = 1e9;
          PATROL.forEach(([x, y], i) => { const d = Math.hypot(c2w(x) - this.pos.x, c2w(y) - this.pos.z); if (d < bd && d > 2) { bd = d; best = i; } });
          if (best === null || !this.planTo(c2w(PATROL[best][0]), c2w(PATROL[best][1]))) this.setState('PATROL');
        } else if (this.pathDone()) this.setState('PATROL');
        break;
      }
    }
    this.replanT -= dt;
    this.follow(dt, speed);
    if (Math.abs(look) > 0.01) this.look = look; else this.look *= Math.max(0, 1 - dt * 2);
    this.animate(dt);
  }
  startSearch(x, z, dur = 8) { this.searchCenter = { x, z }; this.searchDur = dur; this.setState('SEARCH'); }

  follow(dt, speed) {
    let move = 0;
    if (this.waitDoor > 0) { this.waitDoor -= dt; }
    else if (!this.pathDone() && speed > 0) {
      const tgt = this.path[this.pi], dx = tgt.x - this.pos.x, dz = tgt.z - this.pos.z, d = Math.hypot(dx, dz);
      if (d < 0.25) this.pi++;
      else {
        // door ahead?
        const ax = this.pos.x + (dx / d) * 0.75, az = this.pos.z + (dz / d) * 0.75;
        const sx = Math.floor(ax / SS), sz = Math.floor(az / SS);
        const di = this.world.inside(sx, sz) ? this.world.doorAt[sz * this.world.subW + sx] : -1;
        const door = di >= 0 ? this.world.doors[di] : null;
        if (door && !door.open) {
          if (door.locked || door.ch === 'E') this.path = null;
          else { this.waitDoor = 0.55; this.game.enemyOpenDoor(door.id); }
        } else {
          const want = Math.atan2(dx, dz);
          let dy = want - this.yaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy));
          this.yaw += Math.sign(dy) * Math.min(Math.abs(dy), dt * 6);
          const align = Math.max(0.25, Math.cos(dy));
          move = speed * align;
          const step = Math.min(d, move * dt);
          this.pos.x += (dx / d) * step; this.pos.z += (dz / d) * step;
          this.world.collide(this.pos, 0.3);
        }
      }
    }
    this.speed += (move - this.speed) * Math.min(1, dt * 6);
    // stuck detection
    this.stuckT += dt;
    if (this.stuckT > 1.5) {
      if (move > 0.6 && this.pos.distanceTo(this.stuckPos) < 0.2) { this.path = null; this.pos.x += (Math.random() - 0.5) * 0.3; this.pos.z += (Math.random() - 0.5) * 0.3; this.world.collide(this.pos, 0.3); }
      this.stuckT = 0; this.stuckPos.copy(this.pos);
    }
  }
  animate(dt) {
    this.model.root.position.copy(this.pos);
    this.model.root.rotation.y = this.yaw;
    animateHumanoid(this.model, dt, this.speed, { lantern: true, look: Math.max(-1.1, Math.min(1.1, this.look)), lean: this.state === 'SEARCH' ? 0.08 : 0 });
    this.lantern.intensity = 3.6 + Math.sin(this.t * 17) * 0.25 + Math.sin(this.t * 5.3) * 0.35;
    this.stepAcc += this.speed * dt;
    const stride = this.speed > 2.8 ? 1.9 : 1.35;
    if (this.stepAcc > stride) { this.stepAcc = 0; this.game.audio.enemyStep(this.pos, this.speed > 2.8); }
  }
  // ---------- networking ----------
  sync() { return { x: +this.pos.x.toFixed(2), z: +this.pos.z.toFixed(2), y: +this.yaw.toFixed(2), s: this.state, t: this.target, l: +this.look.toFixed(2), v: +this.speed.toFixed(2) }; }
  applySnapshot(s) { this.net = s; this.state = s.s; this.target = s.t; }
  updateRemote(dt) {
    this.t += dt;
    const n = this.net, k = Math.min(1, dt * 10);
    this.pos.x += (n.x - this.pos.x) * k; this.pos.z += (n.z - this.pos.z) * k;
    let dy = n.y - this.yaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); this.yaw += dy * k;
    this.speed += ((n.v ?? 0) - this.speed) * k; this.look = n.l ?? 0;
    this.animate(dt);
  }
  dispose() { this.game.scene.remove(this.model.root); }
}
