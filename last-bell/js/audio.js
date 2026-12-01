// All sound is synthesised in real time with the Web Audio API (no audio files).
// Positional sounds use PannerNodes; listener follows the camera.
const SURF = { '.': 900, c: 600, l: 520, k: 1500, t: 1100, h: 1700, g: 650, m: 1600, d: 380, v: 1700, s: 900, b: 1000 };

export class AudioSys {
  constructor() { this.ctx = null; this.vol = { master: 0.9, music: 0.6, fx: 0.9 }; this.hbT = 0; this.ambT = 8; this.chase = 0; }
  init() {
    if (this.ctx) { if (this.ctx.state === 'suspended') this.ctx.resume(); return; }
    const C = window.AudioContext || window.webkitAudioContext; if (!C) return;
    const ctx = this.ctx = new C();
    this.comp = ctx.createDynamicsCompressor(); this.comp.connect(ctx.destination);
    this.master = ctx.createGain(); this.master.connect(this.comp);
    this.music = ctx.createGain(); this.music.connect(this.master);
    this.fx = ctx.createGain(); this.fx.connect(this.master);
    const len = ctx.sampleRate * 2;
    this.white = ctx.createBuffer(1, len, ctx.sampleRate);
    const w = this.white.getChannelData(0); for (let i = 0; i < len; i++) w[i] = Math.random() * 2 - 1;
    this.brown = ctx.createBuffer(1, len, ctx.sampleRate);
    const b = this.brown.getChannelData(0); let last = 0;
    for (let i = 0; i < len; i++) { last = (last + 0.02 * (Math.random() * 2 - 1)) / 1.02; b[i] = last * 3.5; }
    this.applyVolumes();
  }
  setVolumes(m, mu, fx) { this.vol = { master: m, music: mu, fx }; this.applyVolumes(); }
  applyVolumes() { if (!this.ctx) return; this.master.gain.value = this.vol.master; this.music.gain.value = this.vol.music; this.fx.gain.value = this.vol.fx; }
  get now() { return this.ctx.currentTime; }

  out(pos) {
    if (!pos) return this.fx;
    const p = this.ctx.createPanner();
    p.panningModel = 'equalpower'; p.distanceModel = 'inverse'; p.refDistance = 1.5; p.maxDistance = 60; p.rolloffFactor = 1.3;
    if (p.positionX) { p.positionX.value = pos.x; p.positionY.value = pos.y ?? 1; p.positionZ.value = pos.z; } else p.setPosition(pos.x, pos.y ?? 1, pos.z);
    p.connect(this.fx); return p;
  }
  burst({ dur = 0.1, freq = 800, q = 1, type = 'bandpass', vol = 0.5, pos = null, attack = 0.004, rate = 1, at = 0, dest = null }) {
    if (!this.ctx) return;
    const c = this.ctx, t = c.currentTime + at, s = c.createBufferSource(); s.buffer = this.white; s.playbackRate.value = rate;
    const f = c.createBiquadFilter(); f.type = type; f.frequency.value = freq; f.Q.value = q;
    const g = c.createGain(); g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + attack); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    s.connect(f); f.connect(g); g.connect(dest || this.out(pos)); s.start(t, Math.random() * 1.5); s.stop(t + dur + 0.05);
  }
  tone({ type = 'sine', f0 = 440, f1 = null, dur = 0.2, vol = 0.3, pos = null, at = 0, filter = null, dest = null }) {
    if (!this.ctx) return;
    const c = this.ctx, t = c.currentTime + at, o = c.createOscillator(); o.type = type; o.frequency.setValueAtTime(f0, t);
    if (f1) o.frequency.exponentialRampToValueAtTime(f1, t + dur);
    const g = c.createGain(); g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    let n = o; if (filter) { const fl = c.createBiquadFilter(); fl.type = 'lowpass'; fl.frequency.value = filter; o.connect(fl); n = fl; }
    n.connect(g); g.connect(dest || this.out(pos)); o.start(t); o.stop(t + dur + 0.05);
  }
  setListener(cam, dir) {
    if (!this.ctx) return; const L = this.ctx.listener, p = cam.position;
    if (L.positionX) {
      L.positionX.value = p.x; L.positionY.value = p.y; L.positionZ.value = p.z;
      L.forwardX.value = dir.x; L.forwardY.value = dir.y; L.forwardZ.value = dir.z; L.upX.value = 0; L.upY.value = 1; L.upZ.value = 0;
    } else { L.setPosition(p.x, p.y, p.z); L.setOrientation(dir.x, dir.y, dir.z, 0, 1, 0); }
  }

  footstep(surf, loud) {
    const f = SURF[surf] || 900;
    this.burst({ dur: 0.07 + loud * 0.05, freq: f * (0.85 + Math.random() * 0.3), q: 1.2, vol: 0.12 + loud * 0.3 });
    this.burst({ dur: 0.05, freq: 160, type: 'lowpass', vol: 0.1 + loud * 0.25, at: 0.005 });
    if (surf === 'c' || surf === 'l' || surf === 'g' || surf === 'd') if (Math.random() < 0.12) this.creak(null, 0.08);
  }
  enemyStep(pos, run) {
    const p = { x: pos.x, y: 0.2, z: pos.z };
    this.burst({ dur: 0.14, freq: 130, type: 'lowpass', vol: run ? 1.0 : 0.75, pos: p });
    this.burst({ dur: 0.08, freq: 700, q: 1.5, vol: run ? 0.5 : 0.35, pos: p, at: 0.01 });
    if (Math.random() < 0.15) this.creak(p, 0.25);
  }
  creak(pos, vol = 0.2) {
    if (!this.ctx) return;
    const f = 140 + Math.random() * 120;
    this.tone({ type: 'sawtooth', f0: f, f1: f * (0.6 + Math.random() * 0.5), dur: 0.35 + Math.random() * 0.4, vol, pos, filter: 900 });
  }
  door(pos, open) {
    const p = { x: pos.x, y: 1.2, z: pos.z };
    this.burst({ dur: 0.06, freq: 2400, q: 3, vol: 0.5, pos: p });           // latch
    this.creak(p, 0.35);                                                      // hinge
    if (!open) this.burst({ dur: 0.25, freq: 120, type: 'lowpass', vol: 0.9, pos: p, at: 0.45 }); // slam
  }
  locked(pos) {
    const p = pos ? { x: pos.x, y: 1.1, z: pos.z } : null;
    for (let i = 0; i < 3; i++) this.burst({ dur: 0.05, freq: 3000, q: 4, vol: 0.35, pos: p, at: i * 0.07 });
  }
  pickup() { this.tone({ f0: 520, f1: 780, dur: 0.12, vol: 0.12 }); this.burst({ dur: 0.05, freq: 3000, q: 2, vol: 0.15 }); }
  click() { this.burst({ dur: 0.03, freq: 2500, q: 3, vol: 0.3 }); }
  beep(ok) { this.tone({ type: 'square', f0: ok ? 1200 : 300, dur: ok ? 0.12 : 0.35, vol: 0.12, filter: 3000 }); if (ok) this.tone({ type: 'square', f0: 1600, dur: 0.12, vol: 0.12, at: 0.13, filter: 3000 }); }
  drop(pos) { this.burst({ dur: 0.18, freq: 1800, q: 2, vol: 0.6, pos: { x: pos.x, y: 0.1, z: pos.z } }); this.burst({ dur: 0.12, freq: 3200, q: 6, vol: 0.3, pos: { x: pos.x, y: 0.1, z: pos.z }, at: 0.12 }); }
  stinger() {
    if (!this.ctx) return;
    this.tone({ type: 'sawtooth', f0: 55, dur: 2.2, vol: 0.5, filter: 400, dest: this.music });
    this.tone({ type: 'sawtooth', f0: 58.3, dur: 2.2, vol: 0.4, filter: 500, dest: this.music });
    for (const f of [1244, 1318, 1975]) this.tone({ type: 'sine', f0: f, f1: f * 0.97, dur: 1.6, vol: 0.06, dest: this.music });
    this.burst({ dur: 1.4, freq: 300, type: 'lowpass', vol: 0.6, attack: 0.3, dest: this.music });
  }
  caught() {
    this.burst({ dur: 0.8, freq: 600, q: 0.7, vol: 1.0, attack: 0.01 });
    this.tone({ type: 'sawtooth', f0: 90, f1: 40, dur: 1.4, vol: 0.6, filter: 700 });
  }
  alarm(pos) {
    if (!this.ctx) return;
    for (let i = 0; i < 16; i++) this.tone({ type: 'square', f0: i % 2 ? 660 : 880, dur: 0.38, vol: 0.18, at: i * 0.4, filter: 2500, pos: { x: pos.x, y: 2.5, z: pos.z } });
  }
  powerOn() {
    this.burst({ dur: 0.4, freq: 200, type: 'lowpass', vol: 0.8 });
    this.tone({ type: 'sawtooth', f0: 50, dur: 2.5, vol: 0.12, filter: 300 });
    for (let i = 0; i < 6; i++) this.burst({ dur: 0.04, freq: 4000, q: 5, vol: 0.2, at: 0.3 + i * 0.12 + Math.random() * 0.1 });
  }
  win() { for (const [f, at] of [[392, 0], [523, 0.25], [659, 0.5]]) this.tone({ type: 'triangle', f0: f, dur: 1.5, vol: 0.15, at, dest: this.music }); }

  startAmbience() {
    if (!this.ctx || this.amb) return;
    const c = this.ctx, src = c.createBufferSource(); src.buffer = this.brown; src.loop = true;
    const lp = c.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 320;
    const g = c.createGain(); g.gain.value = 0.22; src.connect(lp); lp.connect(g); g.connect(this.music); src.start();
    const lfo = c.createOscillator(), lg = c.createGain(); lfo.frequency.value = 0.05; lg.gain.value = 140; lfo.connect(lg); lg.connect(lp.frequency); lfo.start();
    const drones = [43.6, 44.1, 87.3].map((f, i) => { const o = c.createOscillator(); o.type = 'sine'; o.frequency.value = f; const og = c.createGain(); og.gain.value = i === 2 ? 0.015 : 0.035; o.connect(og); og.connect(this.music); o.start(); return o; });
    // chase layer: pulsing low saw, faded in when chased
    const co = c.createOscillator(); co.type = 'sawtooth'; co.frequency.value = 41.2;
    const cf = c.createBiquadFilter(); cf.type = 'lowpass'; cf.frequency.value = 260;
    const cg = c.createGain(); cg.gain.value = 0; co.connect(cf); cf.connect(cg); cg.connect(this.music); co.start();
    const pl = c.createOscillator(), pg = c.createGain(); pl.frequency.value = 2.2; pg.gain.value = 0; pl.connect(pg); pg.connect(cg.gain); pl.start();
    this.amb = { src, lfo, drones, co, cg, pl, pg, g };
  }
  stopAmbience() {
    if (!this.amb) return; const a = this.amb;
    try { a.src.stop(); a.lfo.stop(); a.co.stop(); a.pl.stop(); a.drones.forEach((o) => o.stop()); } catch { /* already stopped */ }
    this.amb = null;
  }
  // per-frame: heartbeat + chase layer + random distant sounds
  update(dt, threat, chased, listenerPos) {
    if (!this.ctx || !this.amb) return;
    this.chase += ((chased ? 1 : 0) - this.chase) * Math.min(1, dt * (chased ? 2 : 0.5));
    this.amb.cg.gain.value = this.chase * 0.12; this.amb.pg.gain.value = this.chase * 0.1;
    if (threat > 0.05) {
      this.hbT -= dt;
      if (this.hbT <= 0) {
        this.hbT = 1.1 - 0.55 * threat;
        this.tone({ f0: 62, f1: 40, dur: 0.14, vol: 0.25 * threat + 0.05, dest: this.music });
        this.tone({ f0: 55, f1: 38, dur: 0.12, vol: 0.18 * threat + 0.04, at: 0.2, dest: this.music });
      }
    }
    this.ambT -= dt;
    if (this.ambT <= 0 && listenerPos) {
      this.ambT = 10 + Math.random() * 25;
      const a = Math.random() * 6.28, r = 8 + Math.random() * 14, p = { x: listenerPos.x + Math.cos(a) * r, y: 2, z: listenerPos.z + Math.sin(a) * r };
      const k = Math.random();
      if (k < 0.35) for (let i = 0; i < 3; i++) this.burst({ dur: 0.12, freq: 180, type: 'lowpass', vol: 0.5, pos: p, at: i * 0.35 });
      else if (k < 0.65) this.creak(p, 0.3);
      else if (k < 0.85) this.burst({ dur: 2.5, freq: 500, q: 0.5, vol: 0.12, attack: 0.8, pos: p });
      else this.tone({ type: 'triangle', f0: 1046, dur: 2.5, vol: 0.03, pos: p }); // distant bell
    }
  }
}
