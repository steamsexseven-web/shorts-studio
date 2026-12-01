// One play session: world, players, Watcher, puzzles, inventory, networking glue, saves.
// Authority model: every world change goes through request() -> apply() on the authority
// (solo player or host) -> emit(event) -> handle(event) on every peer. Clients never mutate
// shared state directly, so there is exactly one Watcher and one truth.
import * as THREE from 'three';
import { DIFFICULTY, ITEM_DEFS, PLAYER_SPAWNS, DOOR_LOCK } from './config.js';
import { makeRng } from './rng.js';
import { World, c2w } from './world.js';
import { Nav } from './nav.js';
import { Player } from './player.js';
import { Enemy, makeHumanoid, animateHumanoid } from './enemy.js';
import { saveProgress, clearProgress } from './save.js';

const LOCK_TEXT = { key_red: 'Заперто. Нужен красный ключ.', key_blue: 'Заперто. Нужен синий ключ.', keycard: 'Электронный замок. Нужна карта доступа.', power: 'Электрозамок без питания. Восстановите электричество в щитовой.' };
const PLAYER_COLORS = [0x3b4a5c, 0x5c3b3b, 0x3b5c45, 0x5c553b];

export class Game {
  constructor(app, opts) {
    this.app = app; this.scene = app.scene; this.camera = app.camera; this.audio = app.audio; this.ui = app.ui;
    this.input = app.input; this.settings = app.settings; this.net = opts.net || null; this.gfx = app.gfxCfg();
    this.mode = opts.mode; this.authority = opts.mode !== 'client'; this.localId = opts.localId || 'p0';
    this.diff = opts.diff || 'normal'; this.diffCfg = DIFFICULTY[this.diff]; this.seed = opts.seed;
    this.roster = opts.roster || [{ id: this.localId, name: 'Игрок' }];
    this.flags = { power: false, fuses: 0, safeOpen: false, gateUnlocked: false, lives: this.diffCfg.lives, over: false };
    this.journal = new Set(); this.dropN = 0; this.time = 0; this.netT = 0; this.saveT = 0;
    this.raycaster = new THREE.Raycaster(); this.raycaster.far = 2.4; this.focus = null;

    this.world = new World(this.scene, makeRng(this.seed), this.gfx);
    this.nav = new Nav(this.world);
    const myIndex = Math.max(0, this.roster.findIndex((r) => r.id === this.localId));
    this.spawn = PLAYER_SPAWNS[myIndex % PLAYER_SPAWNS.length];
    this.local = new Player(this, this.spawn);
    this.enemy = new Enemy(this);
    if (!this.authority) this.enemy.grace = 999;
    this.remotes = new Map();
    this.roster.forEach((r, i) => { if (r.id !== this.localId) this.addRemote(r, i); });
    if (opts.save) this.restore(opts.save);
    this.ui.setLives(this.flags.lives);
    this.ui.renderInv(this.local.inv, this.local.sel);
    this.audio.startAmbience();
  }

  // ---------- players ----------
  addRemote(r, i) {
    const h = makeHumanoid({ coat: PLAYER_COLORS[i % 4], hair: 0x2a1d12 });
    this.scene.add(h.root);
    const sp = PLAYER_SPAWNS[i % PLAYER_SPAWNS.length];
    const label = this.ui.nameSprite(r.name); label.position.y = 2.15; h.root.add(label);
    this.remotes.set(r.id, { id: r.id, name: r.name, h, x: c2w(sp[0]), z: c2w(sp[1]), yaw: 0, crouch: false, hidden: null, lit: true, alive: true, run: false, net: null, speed: 0 });
  }
  removeRemote(id) { const r = this.remotes.get(id); if (!r) return; this.scene.remove(r.h.root); this.remotes.delete(id);
    for (const L of this.world.lockers) if (L.occupant === id) L.occupant = null; }
  allPlayers() {
    const p = this.local, out = [{ id: this.localId, x: p.pos.x, z: p.pos.z, crouch: p.crouch, hidden: p.hidden, lit: p.lit, alive: !this.flags.over }];
    for (const r of this.remotes.values()) out.push({ id: r.id, x: r.x, z: r.z, crouch: r.crouch, hidden: r.hidden, lit: r.lit, alive: r.alive });
    return out;
  }

  // ---------- authority pipeline ----------
  request(a) {
    a.pid = this.localId;
    if (this.authority) this.apply(a); else this.net.send({ t: 'req', a });
  }
  apply(a) {
    const f = this.flags, w = this.world;
    if (f.over) return;
    switch (a.type) {
      case 'door': {
        const d = w.doors[a.id]; if (!d || d.ch === 'E') return;
        if (d.locked) {
          if (d.lock !== 'power' && a.key) this.emit({ t: 'door', id: d.id, open: true, locked: false });
          else this.emit({ t: 'locked', id: d.id, by: a.pid });
        } else this.emit({ t: 'door', id: d.id, open: !d.open });
        break;
      }
      case 'take': { const it = w.items.get(a.id); if (it) this.emit({ t: 'take', id: it.id, type: it.type, by: a.pid }); break; }
      case 'drop': this.emit({ t: 'drop', id: 'd' + (this.dropN++) + a.pid, type: a.itemType, x: a.x, z: a.z }); break;
      case 'fuse': {
        if (f.power) return;
        const n = Math.min(3, f.fuses + a.count), used = n - f.fuses;
        this.emit({ t: 'fuses', n, used, by: a.pid });
        if (n >= 3) this.emit({ t: 'power' });
        break;
      }
      case 'safe':
        if (f.safeOpen) return;
        if (String(a.code) === String(w.year)) this.emit({ t: 'safe', by: a.pid }); else this.emit({ t: 'safebad', by: a.pid });
        break;
      case 'panel':
        if (!f.power) { this.emit({ t: 'msg', by: a.pid, text: 'Пульт мёртв — нет питания.' }); return; }
        if (f.gateUnlocked) { this.emit({ t: 'msg', by: a.pid, text: 'Ворота уже открыты. Бегите!' }); return; }
        this.emit({ t: 'gate' });
        break;
      case 'exit': if (f.gateUnlocked) this.emit({ t: 'win', how: 'main', by: a.pid }); break;
      case 'grate': this.emit({ t: 'win', how: 'sewer', by: a.pid }); break;
      case 'hide': {
        const L = w.lockers[a.id]; if (!L) return;
        if (L.occupant !== null && L.occupant !== a.pid) this.emit({ t: 'msg', by: a.pid, text: 'Шкафчик занят.' });
        else this.emit({ t: 'hide', id: a.id, pid: a.pid });
        break;
      }
      case 'unhide': this.emit({ t: 'unhide', id: a.id, pid: a.pid }); break;
      case 'noise': this.enemy.hear(a.x, a.z, a.r); break;
    }
  }
  emit(ev) {
    if (!this.authority) return;
    this.handle(ev);
    if (this.net) this.net.broadcast({ t: 'ev', ev });
  }
  handle(ev) {
    const w = this.world, f = this.flags, me = this.localId, p = this.local, ui = this.ui, au = this.audio;
    switch (ev.t) {
      case 'door': {
        const d = w.doors[ev.id]; const wasLocked = d.locked;
        w.setDoor(ev.id, ev.open, ev.locked);
        au.door(d, ev.open);
        if (wasLocked && ev.locked === false) ui.toast('Замок открыт.');
        if (this.authority && !ev.byEnemy) this.enemy.hear(d.x, d.z, ev.open ? 6 : 9);
        break;
      }
      case 'locked': { const d = w.doors[ev.id]; au.locked(d); if (ev.by === me) ui.toast(LOCK_TEXT[d.lock] || 'Заперто.'); break; }
      case 'take': {
        w.removeItem(ev.id);
        if (ev.by === me) {
          if (!p.addItem(ev.type)) { ui.toast('Инвентарь полон.'); this.request({ type: 'drop', itemType: ev.type, x: p.pos.x, z: p.pos.z }); }
          else { au.pickup(); ui.toast('Подобрано: ' + ITEM_DEFS[ev.type].name); ui.renderInv(p.inv, p.sel); }
          this.autosave();
        }
        break;
      }
      case 'drop': {
        const [x, z] = w.nearestFree(ev.x, ev.z); w.addItem(ev.id, ev.type, x, z, Math.random() * 6);
        au.drop({ x, z }); if (this.authority) this.enemy.hear(x, z, 7);
        break;
      }
      case 'fuses': {
        f.fuses = ev.n; w.fixtures.fusebox.slots.forEach((s, i) => { s.visible = i < ev.n; });
        au.click();
        if (ev.by === me) { p.removeItem('fuse', ev.used); ui.renderInv(p.inv, p.sel); if (ev.n < 3) ui.toast(`Предохранители: ${ev.n} из 3`); }
        this.autosave();
        break;
      }
      case 'power': {
        f.power = true; w.setPower(true); w.fixtures.fusebox.lamp.material = w.mats.fuselampOn;
        au.powerOn(); ui.toast('Питание восстановлено. Электрозамки разблокированы.');
        this.autosave();
        break;
      }
      case 'safe': {
        f.safeOpen = true; const sd = w.fixtures.safe.door; sd.rotation.y = -1.6; sd.position.x -= 0.3; sd.position.z += 0.3;
        au.beep(true);
        if (ev.by === me) { ui.closeKeypad(); if (!p.addItem('keycard')) this.request({ type: 'drop', itemType: 'keycard', x: p.pos.x, z: p.pos.z }); ui.renderInv(p.inv, p.sel); ui.toast('Сейф открыт. Внутри — карта доступа охраны.'); }
        this.autosave();
        break;
      }
      case 'safebad': if (ev.by === me) { au.beep(false); ui.keypadBad(); } break;
      case 'gate': {
        f.gateUnlocked = true; const gd = w.doors.find((d) => d.ch === 'E'); gd.locked = false;
        w.fixtures.panel.btn.material = w.mats.btnGreen;
        au.alarm(w.fixtures.panel.grp.position);
        ui.toast('СИРЕНА! Главные ворота открыты — он идёт на звук. Бегите в вестибюль!');
        if (this.authority) { this.enemy.hearRaw(w.fixtures.panel.grp.position.x, w.fixtures.panel.grp.position.z); }
        this.autosave();
        break;
      }
      case 'win': this.finish(true, ev); break;
      case 'gameover': this.finish(false, ev); break;
      case 'caught': {
        f.lives = ev.lives; ui.setLives(f.lives);
        for (const L of w.lockers) if (L.occupant === ev.pid) L.occupant = null;
        if (ev.pid === me) {
          au.caught(); ui.flash();
          if (p.hidden !== null) this.leaveLocker(false);
          p.pos.set(c2w(this.spawn[0]), 0, c2w(this.spawn[1])); p.vel.set(0, 0, 0); p.yaw = Math.PI; p.pitch = 0;
          p.runToggle = false; p.stamina = 1;
          if (f.lives > 0) ui.toast(`Смотритель поймал вас. Вы очнулись в классе. Осталось попыток: ${f.lives}`);
        } else {
          const r = this.remotes.get(ev.pid); if (r) { r.hidden = null; r.h.root.visible = true; }
          const name = (this.roster.find((x) => x.id === ev.pid) || {}).name || 'Игрок';
          ui.toast(`${name} пойман! Осталось попыток: ${f.lives}`);
        }
        this.autosave();
        break;
      }
      case 'hide': {
        const L = w.lockers[ev.id]; L.occupant = ev.pid; au.door({ x: L.x, z: L.z }, false);
        if (ev.pid === me) this.enterLocker(ev.id);
        else { const r = this.remotes.get(ev.pid); if (r) { r.hidden = ev.id; r.h.root.visible = false; } }
        break;
      }
      case 'unhide': {
        const L = w.lockers[ev.id]; if (L.occupant === ev.pid) L.occupant = null; au.door({ x: L.x, z: L.z }, true);
        if (ev.pid === me) this.leaveLocker(true);
        else { const r = this.remotes.get(ev.pid); if (r) { r.hidden = null; r.h.root.visible = true; } }
        break;
      }
      case 'spotted': if (ev.pid === me) { au.stinger(); ui.toast('Он вас заметил!'); } break;
      case 'msg': if (ev.by === me) ui.toast(ev.text); break;
    }
  }

  // ---------- events triggered by the Watcher (authority only) ----------
  enemyOpenDoor(id) { this.emit({ t: 'door', id, open: true, byEnemy: true }); }
  catchPlayer(pid) {
    if (this.flags.over) return;
    const lives = this.flags.lives - 1;
    this.emit({ t: 'caught', pid, lives });
    this.enemy.catchDone();
    if (lives <= 0) this.emit({ t: 'gameover' });
  }
  makeNoise(x, z, r) {
    if (this.authority) this.enemy.hear(x, z, r);
    else this.net.send({ t: 'req', a: { type: 'noise', x, z, r, pid: this.localId } });
  }

  // ---------- lockers ----------
  enterLocker(id) {
    const p = this.local, L = this.world.lockers[id];
    p.hidden = id; p.crouch = false; p.pos.set(L.x + L.nx * 0.05, 0, L.z + L.nz * 0.05);
    p.yaw = Math.atan2(-L.nx, -L.nz); p.pitch = 0; this.ui.locker(true);
  }
  leaveLocker(placeOutside) {
    const p = this.local, L = this.world.lockers[p.hidden];
    if (placeOutside && L) { p.pos.set(L.x + L.nx * 0.8, 0, L.z + L.nz * 0.8); this.world.collide(p.pos, 0.3); }
    p.hidden = null; this.ui.locker(false);
  }

  // ---------- interaction ----------
  findFocus() {
    if (this.local.hidden !== null) return { kind: 'unhide' };
    this.raycaster.setFromCamera({ x: 0, y: 0 }, this.camera);
    const hits = this.raycaster.intersectObjects(this.world.interactables, false);
    for (const h of hits) {
      const ia = h.object.userData.ia;
      if (ia.kind === 'door') {
        const d = this.world.doors[ia.id];
        // ignore an already-open door when something else is behind it
        if (d.open && hits.length > 1 && h !== hits[hits.length - 1]) continue;
      }
      return ia;
    }
    return null;
  }
  promptFor(ia) {
    if (!ia) return '';
    const w = this.world, p = this.local, f = this.flags;
    switch (ia.kind) {
      case 'unhide': return 'Выйти из шкафчика';
      case 'door': {
        const d = w.doors[ia.id];
        if (d.ch === 'E') return f.gateUnlocked ? 'Выбраться наружу' : 'Главные ворота (заперты)';
        if (d.locked) { if (d.lock !== 'power' && p.has(d.lock)) return 'Отпереть'; return 'Заперто'; }
        return d.open ? 'Закрыть дверь' : 'Открыть дверь';
      }
      case 'item': { const it = w.items.get(ia.id); return it ? 'Взять: ' + ITEM_DEFS[it.type].name : ''; }
      case 'note': return 'Читать';
      case 'locker': return w.lockers[ia.id].occupant ? 'Шкафчик занят' : 'Спрятаться в шкафчик';
      case 'fusebox': return f.power ? 'Щит работает' : `Электрощит: ${f.fuses}/3 — вставить предохранители`;
      case 'safe': return f.safeOpen ? 'Сейф пуст' : 'Сейф с кодовым замком';
      case 'panel': return f.gateUnlocked ? 'Ворота открыты' : 'Пульт главного выхода';
      case 'grate': return p.has('crowbar') ? 'Поддеть решётку ломом' : 'Ржавая решётка коллектора';
      case 'plaque': return 'Осмотреть табличку';
    }
    return '';
  }
  interact() {
    const ia = this.focus, w = this.world, p = this.local, f = this.flags, ui = this.ui;
    if (!ia) return;
    switch (ia.kind) {
      case 'unhide': this.request({ type: 'unhide', id: p.hidden }); break;
      case 'door': {
        const d = w.doors[ia.id];
        if (d.ch === 'E') { if (f.gateUnlocked) this.request({ type: 'exit' }); else { this.audio.locked(d); ui.toast('Ворота держит электромагнитный замок. Пульт управления — на посту охраны.'); } break; }
        this.request({ type: 'door', id: d.id, key: d.locked && d.lock !== 'power' && p.has(d.lock) });
        break;
      }
      case 'item': {
        const it = w.items.get(ia.id); if (!it) break;
        if (it.type !== 'flashlight' && p.freeSlots() === 0) { ui.toast('Инвентарь полон. Выбросьте что-нибудь.'); break; }
        this.request({ type: 'take', id: it.id });
        break;
      }
      case 'note': { const n = w.notes.get(ia.id); this.journal.add(n.id); ui.openNote(n.title, n.text); ui.renderJournal(this.journalList()); this.autosave(); break; }
      case 'locker': this.request({ type: 'hide', id: ia.id }); break;
      case 'fusebox': {
        if (f.power) { ui.toast('Щит работает.'); break; }
        const c = p.count('fuse');
        if (!c) { ui.toast(`В щите не хватает предохранителей: ${3 - f.fuses}. Найдите их.`); break; }
        this.request({ type: 'fuse', count: c });
        break;
      }
      case 'safe': if (f.safeOpen) ui.toast('Сейф пуст.'); else ui.openKeypad((code) => this.request({ type: 'safe', code })); break;
      case 'panel': this.request({ type: 'panel' }); break;
      case 'grate':
        if (p.has('crowbar')) this.request({ type: 'grate' });
        else { this.audio.locked(w.fixtures.grate.grp.position); ui.toast('Решётка приржавела намертво. Нужно чем-то поддеть.'); }
        break;
      case 'plaque': ui.openNote('Латунная табличка', `СРЕДНЯЯ ШКОЛА №13\n\n${w.year}\n\nГОД ОСНОВАНИЯ`); break;
    }
  }
  journalList() { return [...this.journal].map((id) => this.world.notes.get(id)).filter(Boolean); }
  useSelected() {
    const p = this.local, t = p.selected(), ui = this.ui;
    if (!t) { ui.toast('Слот пуст.'); return; }
    if (t === 'battery') {
      if (!p.hasFlashlight) { ui.toast('Сначала найдите фонарик.'); return; }
      p.battery = 1; p.removeItem('battery'); p.flashlightOn = true; this.audio.click(); ui.toast('Фонарик заряжен.'); ui.renderInv(p.inv, p.sel); return;
    }
    ui.toast(ITEM_DEFS[t].desc + ' Подойдите к нужному месту и нажмите «ДЕЙСТВИЕ».');
  }
  dropSelected() {
    const p = this.local, t = p.selected(); if (!t || p.hidden !== null) return;
    p.inv[p.sel] = null; this.ui.renderInv(p.inv, p.sel);
    const fx = -Math.sin(p.yaw) * 0.8, fz = -Math.cos(p.yaw) * 0.8;
    this.request({ type: 'drop', itemType: t, x: p.pos.x + fx, z: p.pos.z + fz });
  }

  handleActions(actions) {
    const p = this.local, ui = this.ui;
    for (const a of actions) {
      if (a === 'pause') { this.app.pause(); continue; }
      if (this.flags.over) continue;
      if (a === 'interact') this.interact();
      else if (a === 'run') { p.runToggle = !p.runToggle; if (p.runToggle) p.crouch = false; }
      else if (a === 'crouch') { if (p.hidden === null) { p.crouch = !p.crouch; if (p.crouch) p.runToggle = false; } }
      else if (a === 'light') { if (!p.hasFlashlight) ui.toast('У вас нет фонарика.'); else if (p.battery <= 0) ui.toast('Батарея села.'); else { p.flashlightOn = !p.flashlightOn; this.audio.click(); } }
      else if (a === 'use') this.useSelected();
      else if (a === 'drop') this.dropSelected();
      else if (a === 'inv') ui.toggleInvPanel();
      else if (a.startsWith('slot')) { p.sel = Number(a.slice(4)); ui.renderInv(p.inv, p.sel); ui.showItem(p.selected()); }
    }
  }

  objective() {
    const f = this.flags, p = this.local, w = this.world;
    if (!p.hasFlashlight) return 'Найдите фонарик в классе';
    if (!f.power) {
      const red = w.doors.find((d) => d.lock === 'key_red');
      if (red.locked && !p.has('key_red')) return 'Найдите ключ от щитовой';
      return `Восстановите питание: предохранители ${f.fuses + (f.fuses < 3 ? 0 : 0)}/3`;
    }
    if (!f.gateUnlocked) return 'Откройте главный выход с поста охраны — или найдите другой путь из подвала';
    return 'Бегите к главным воротам в вестибюле!';
  }

  // ---------- main tick ----------
  update(dt, paused) {
    this.time += dt;
    const p = this.local;
    if (!paused || this.net) {
      if (!paused) { this.handleActions(this.input.consume()); p.update(dt, this.input, this.settings); }
      if (this.authority) { if (!this.flags.over) this.enemy.update(dt); } else this.enemy.updateRemote(dt);
      this.world.update(dt);
      this.updateRemotes(dt);
      this.netTick(dt);
    }
    this.world.updateLights(dt, p.pos);
    // interaction focus + HUD
    this.focus = paused ? null : this.findFocus();
    const pr = this.promptFor(this.focus);
    this.ui.setPrompt(pr, !!this.focus);
    this.ui.setBars(p.battery, p.stamina, p.hasFlashlight);
    this.ui.setObjective(this.objective());
    this.ui.setToggles(p.runToggle, p.crouch, p.flashlightOn);
    // audio
    const dir = new THREE.Vector3(); this.camera.getWorldDirection(dir);
    this.audio.setListener(this.camera, dir);
    const d = Math.hypot(this.enemy.pos.x - p.pos.x, this.enemy.pos.z - p.pos.z);
    const chased = this.enemy.state === 'CHASE' && this.enemy.target === this.localId;
    const threat = chased ? 1 : Math.max(0, 1 - d / 12) * (this.world.lineOfSight(p.pos.x, p.pos.z, this.enemy.pos.x, this.enemy.pos.z) ? 1 : 0.4);
    this.audio.update(dt, threat, chased, p.pos);
    this.ui.setThreat(threat);
    if (this.mode === 'solo') { this.saveT += dt; if (this.saveT > 20) this.autosave(); }
  }
  updateRemotes(dt) {
    for (const r of this.remotes.values()) {
      if (r.net) {
        const k = Math.min(1, dt * 10), ox = r.x, oz = r.z;
        r.x += (r.net.x - r.x) * k; r.z += (r.net.z - r.z) * k;
        let dy = r.net.yaw - r.yaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); r.yaw += dy * k;
        r.crouch = r.net.crouch; r.lit = r.net.lit;
        r.speed += (Math.hypot(r.x - ox, r.z - oz) / Math.max(dt, 1e-3) - r.speed) * Math.min(1, dt * 8);
      }
      r.h.root.position.set(r.x, 0, r.z); r.h.root.rotation.y = r.yaw + Math.PI;
      animateHumanoid(r.h, dt, r.speed, { crouch: r.crouch });
    }
  }
  netTick(dt) {
    if (!this.net) return;
    this.netT += dt; if (this.netT < 1 / 12) return; this.netT = 0;
    const p = this.local;
    const me = { id: this.localId, x: +p.pos.x.toFixed(2), z: +p.pos.z.toFixed(2), yaw: +p.yaw.toFixed(2), crouch: p.crouch, lit: p.lit };
    if (this.authority) {
      const players = [me, ...[...this.remotes.values()].map((r) => ({ id: r.id, x: +r.x.toFixed(2), z: +r.z.toFixed(2), yaw: +r.yaw.toFixed(2), crouch: r.crouch, lit: r.lit }))];
      this.net.broadcast({ t: 'snap', p: players, e: this.enemy.sync() });
    } else this.net.send({ t: 'pos', ...me });
  }
  onNet(from, m) {
    if (m.t === 'req' && this.authority) { m.a.pid = from; this.apply(m.a); }
    else if (m.t === 'pos' && this.authority) { const r = this.remotes.get(from); if (r) r.net = m; }
    else if (m.t === 'ev' && !this.authority) this.handle(m.ev);
    else if (m.t === 'snap' && !this.authority) {
      this.enemy.applySnapshot(m.e);
      for (const s of m.p) { if (s.id === this.localId) continue; const r = this.remotes.get(s.id); if (r) r.net = s; }
    }
  }
  playerLeft(id) {
    const name = (this.roster.find((r) => r.id === id) || {}).name || 'Игрок';
    this.removeRemote(id); this.ui.toast(name + ' отключился.');
    if (this.authority && this.enemy.target === id) this.enemy.catchDone();
  }

  // ---------- end / save ----------
  finish(won, ev) {
    if (this.flags.over) return; this.flags.over = true;
    if (this.mode === 'solo') clearProgress();
    if (won) {
      this.audio.win();
      const who = ev.by === this.localId ? 'Вы выбрались' : ((this.roster.find((r) => r.id === ev.by) || {}).name || 'Команда') + ' выбрался — команда спасена';
      const how = ev.how === 'sewer' ? 'через старый ливнёвый коллектор под подвалом.' : 'через главные ворота, под вой сирены.';
      setTimeout(() => this.app.endScreen('ВЫ СБЕЖАЛИ', `${who} ${how}\nВремя: ${Math.floor(this.time / 60)} мин ${Math.floor(this.time % 60)} с.`), 900);
    } else {
      setTimeout(() => this.app.endScreen('ПОСЛЕДНИЙ ЗВОНОК', 'Смотритель больше никого не отпустит. Попыток не осталось.'), 1500);
    }
  }
  autosave() {
    this.saveT = 0;
    if (this.mode !== 'solo' || this.flags.over) return;
    const p = this.local;
    saveProgress({
      seed: this.seed, diff: this.diff, time: this.time,
      flags: { ...this.flags, over: false },
      doors: this.world.doors.map((d) => [d.open ? 1 : 0, d.locked ? 1 : 0]),
      items: [...this.world.items.values()].map((it) => [it.id, it.type, +it.x.toFixed(2), +it.z.toFixed(2)]),
      inv: p.inv, battery: p.battery, hasFlashlight: p.hasFlashlight, journal: [...this.journal],
      pos: [+p.pos.x.toFixed(2), +p.pos.z.toFixed(2), +p.yaw.toFixed(2)], dropN: this.dropN,
    });
  }
  restore(s) {
    const w = this.world, f = this.flags;
    Object.assign(f, s.flags, { over: false });
    this.time = s.time || 0; this.dropN = s.dropN || 0;
    s.doors.forEach(([o, l], i) => { const d = w.doors[i]; if (!d) return; d.open = !!o; d.locked = !!l; d.angle = d.open ? d.openAngle : 0; d.pivot.rotation.y = d.angle; });
    for (const id of [...w.items.keys()]) w.removeItem(id);
    for (const [id, type, x, z] of s.items) w.addItem(id, type, x, z);
    if (f.power) { w.setPower(true); w.fixtures.fusebox.lamp.material = w.mats.fuselampOn; }
    w.fixtures.fusebox.slots.forEach((sl, i) => { sl.visible = i < f.fuses; });
    if (f.safeOpen) { const sd = w.fixtures.safe.door; sd.rotation.y = -1.6; sd.position.x -= 0.3; sd.position.z += 0.3; }
    if (f.gateUnlocked) { w.doors.find((d) => d.ch === 'E').locked = false; w.fixtures.panel.btn.material = w.mats.btnGreen; }
    const p = this.local; p.inv = s.inv.slice(0, p.inv.length); while (p.inv.length < 6) p.inv.push(null);
    p.battery = s.battery; p.hasFlashlight = s.hasFlashlight; p.flashlightOn = s.hasFlashlight && s.battery > 0;
    p.pos.set(s.pos[0], 0, s.pos[1]); p.yaw = s.pos[2];
    for (const id of s.journal || []) this.journal.add(id);
    this.ui.renderJournal(this.journalList());
    for (const d of w.doors) if (d.lock === 'power') d.locked = !f.power;
  }
  dispose() {
    this.audio.stopAmbience();
    this.enemy.dispose();
    for (const id of [...this.remotes.keys()]) this.removeRemote(id);
    this.camera.remove(this.local.spot, this.local.spot.target, this.local.fill, this.local.viewModel);
    this.world.dispose();
  }
}
