// Entry point: renderer, menus, settings, session lifecycle, main loop, adaptive resolution.
import * as THREE from 'three';
import { GFX, DIFFICULTY } from './config.js';
import { loadSettings, saveSettings, loadProgress, clearProgress } from './save.js';
import { setTextureSize } from './textures.js';
import { AudioSys } from './audio.js';
import { Input } from './input.js';
import { UI } from './ui.js';
import { Net } from './net.js';
import { Game } from './game.js';
import { newSeed } from './rng.js';

const $ = (id) => document.getElementById(id);
const INTRO = 'Вы очнулись за партой. За окнами ночь, двери в коридор приоткрыты.\nГде-то внизу звенят ключи и скрипят шаги — Смотритель делает обход.\n\nНайдите способ выбраться из школы.\nДвигайтесь тихо: он слышит бег, хлопанье дверей и брошенные вещи. Если он вас заметил — бегите и прячьтесь в шкафчик.';

class App {
  constructor() {
    this.settings = loadSettings();
    this.canvas = $('gl');
    this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: false, powerPreference: 'high-performance' });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping; this.renderer.toneMappingExposure = 1.35;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.scene = new THREE.Scene(); this.scene.background = new THREE.Color(0x030304);
    this.scene.fog = new THREE.FogExp2(0x030304, 0.06);
    this.camera = new THREE.PerspectiveCamera(72, 1, 0.05, 70); this.scene.add(this.camera);
    this.audio = new AudioSys(); this.input = new Input(this.canvas); this.ui = new UI();
    this.ui.onSlot = (i) => this.input.push('slot' + i);
    this.net = null; this.game = null; this.paused = false; this.dyn = 1; this.fpsAcc = 0; this.fpsN = 0; this.fps = 60; this.settingsBack = 's-menu';
    this.applySettings();
    this.bindMenus();
    addEventListener('resize', () => this.resize()); this.resize();
    document.addEventListener('visibilitychange', () => { if (document.hidden && this.game && !this.net) this.pause(); });
    document.addEventListener('pointerlockchange', () => {
      if (!document.pointerLockElement && this.game && !this.paused && !this.ui.anyModal() && !this.game.flags.over) this.pause();
    });
    this.last = performance.now();
    this.renderer.setAnimationLoop(() => this.frame());
    this.toMenu();
  }
  gfxCfg() { return GFX[this.settings.gfx] || GFX.medium; }
  resize() {
    const w = innerWidth, h = innerHeight;
    this.renderer.setSize(w, h, false); this.camera.aspect = w / h;
    this.camera.fov = w / h < 1 ? 85 : 72; this.camera.updateProjectionMatrix(); this.applyGfx();
  }
  applyGfx() {
    const g = this.gfxCfg();
    this.renderer.setPixelRatio(Math.max(0.35, Math.min(g.cap, devicePixelRatio * g.pr) * this.dyn));
    this.scene.fog.density = g.fog;
  }
  applySettings() {
    const s = this.settings;
    document.documentElement.style.setProperty('--ui-scale', s.ui);
    this.audio.setVolumes(s.vm, s.vmu, s.vfx);
    this.applyGfx(); saveSettings(s);
  }

  // ---------- menus ----------
  bindMenus() {
    document.querySelectorAll('[data-go]').forEach((b) => b.addEventListener('click', () => { this.audio.init(); this.go(b.dataset.go); }));
    document.querySelectorAll('[data-diff]').forEach((b) => b.addEventListener('click', () => { this.audio.init(); this.startSolo(b.dataset.diff, null); }));
    $('desktop-hint').textContent = this.input.touch ? 'Лучше играть в наушниках и в полноэкранном режиме.' : 'Клавиатура: WASD, мышь, Shift — бег, C — присесть, E — действие, F — фонарь, R — использовать, Q — бросить, 1–6 — слоты, Esc — пауза.';
    // settings
    const s = this.settings;
    const seg = () => document.querySelectorAll('[data-gfx]').forEach((b) => b.classList.toggle('on', b.dataset.gfx === s.gfx));
    document.querySelectorAll('[data-gfx]').forEach((b) => b.addEventListener('click', () => { s.gfx = b.dataset.gfx; setTextureSize(this.gfxCfg().tex); seg(); this.applySettings(); }));
    seg(); setTextureSize(this.gfxCfg().tex);
    const bindR = (id, key, num = true) => { const el = $(id); if (el.type === 'checkbox') el.checked = !!s[key]; else el.value = s[key];
      el.addEventListener('input', () => { s[key] = el.type === 'checkbox' ? el.checked : (num ? Number(el.value) : el.value); this.applySettings(); }); };
    bindR('set-sens', 'sens'); bindR('set-invert', 'invert'); bindR('set-ui', 'ui'); bindR('set-fps', 'fps');
    bindR('set-vm', 'vm'); bindR('set-vmu', 'vmu'); bindR('set-vfx', 'vfx');
    $('btn-settings-back').addEventListener('click', () => { if (this.settingsBack === 's-pause') { this.ui.show('s-hud'); this.ui.modal('s-pause', true); } else this.ui.show('s-menu'); });
    // pause
    $('btn-resume').addEventListener('click', () => this.resume());
    $('btn-save').addEventListener('click', () => { if (this.game && !this.net) { this.game.autosave(); $('pause-hint').textContent = 'Прогресс сохранён.'; } });
    $('btn-pause-settings').addEventListener('click', () => { this.settingsBack = 's-pause'; this.ui.show('s-settings'); });
    $('btn-quit').addEventListener('click', () => { if (this.game && !this.net) this.game.autosave(); this.toMenu(); });
    $('btn-end-menu').addEventListener('click', () => this.toMenu());
    // coop
    $('inp-name').value = s.name || '';
    $('btn-host').addEventListener('click', () => this.hostCoop());
    $('btn-join').addEventListener('click', () => this.joinCoop());
    $('btn-leave').addEventListener('click', () => { this.net?.close(); this.net = null; this.ui.show('s-coop'); });
    document.querySelectorAll('[data-ldiff]').forEach((b) => b.addEventListener('click', () => {
      this.lobbyDiff = b.dataset.ldiff; document.querySelectorAll('[data-ldiff]').forEach((x) => x.classList.toggle('on', x === b)); }));
    this.lobbyDiff = 'normal';
    $('btn-start').addEventListener('click', () => this.startCoopHost());
  }
  go(where) {
    if (where === 'continue') { const sv = loadProgress(); if (sv) this.startSolo(sv.diff, sv); return; }
    if (where === 'exit') { window.close(); this.ui.show('s-menu'); $('desktop-hint').textContent = 'Браузер не даёт сайту закрыть вкладку сам — просто закройте её.'; return; }
    if (where === 'settings') this.settingsBack = 's-menu';
    this.ui.show({ menu: 's-menu', newgame: 's-newgame', coop: 's-coop', settings: 's-settings', credits: 's-credits' }[where]);
  }
  toMenu() {
    this.endSession();
    $('btn-continue').classList.toggle('hidden', !loadProgress());
    this.ui.show('s-menu');
  }
  playerName() { const n = ($('inp-name').value || '').trim() || 'Игрок'; this.settings.name = n; saveSettings(this.settings); return n; }
  coopErr(t) { $('coop-err').textContent = t || ''; }

  // ---------- coop ----------
  wireNet(net) {
    net.on('roster', (r) => { if (!this.game) this.ui.lobby(net.code, r, net.isHost); });
    net.on('msg', (from, m) => {
      if (m.t === 'start' && !net.isHost) { this.startSession({ mode: 'client', seed: m.seed, diff: m.diff, roster: m.roster, localId: net.myId, net }); return; }
      this.game?.onNet(from, m);
    });
    net.on('left', (pid) => this.game?.playerLeft(pid));
    net.on('hostlost', () => {
      if (this.net !== net) return;
      if (this.game && !this.game.flags.over) this.endScreen('СВЯЗЬ ПОТЕРЯНА', 'Хост отключился. Сессия завершена.');
      else if (!this.game) { this.net = null; this.ui.show('s-coop'); this.coopErr('Хост закрыл комнату.'); }
    });
  }
  async hostCoop() {
    this.audio.init(); this.coopErr('Создаём комнату...');
    const net = new Net();
    try {
      const code = await net.hostRoom(this.playerName());
      this.net = net; this.wireNet(net); this.coopErr('');
      this.ui.lobby(code, net.roster, true); this.ui.show('s-lobby');
    } catch (e) { net.close(); this.coopErr(e.message || 'Не удалось создать комнату.'); }
  }
  async joinCoop() {
    this.audio.init();
    const code = ($('inp-code').value || '').replace(/\D/g, '');
    if (code.length !== 4) { this.coopErr('Введите 4-значный код комнаты.'); return; }
    this.coopErr('Подключаемся...');
    const net = new Net(); this.wireNet(net);
    try {
      await net.join(code, this.playerName());
      net.code = code; this.net = net; this.coopErr('');
      this.ui.lobby(code, net.roster, false); this.ui.show('s-lobby');
    } catch (e) { net.close(); this.coopErr((e.message || 'Ошибка подключения.') + ' Можно попробовать ещё раз.'); }
  }
  startCoopHost() {
    const net = this.net; if (!net || !net.isHost) return;
    net.started = true;
    const seed = newSeed(), diff = this.lobbyDiff;
    net.broadcast({ t: 'start', seed, diff, roster: net.roster });
    this.startSession({ mode: 'host', seed, diff, roster: net.roster, localId: 'p0', net });
  }

  // ---------- sessions ----------
  startSolo(diff, save) {
    if (!save) clearProgress();
    this.net?.close(); this.net = null;
    this.startSession({ mode: 'solo', seed: save ? save.seed : newSeed(), diff: diff || 'normal', save, localId: 'p0' });
  }
  startSession(opts) {
    this.audio.init();
    if (this.game) { this.game.dispose(); this.game = null; }
    this.ui.show('s-loading'); $('loading-text').textContent = 'Школа №13. Ночь. ' + (DIFFICULTY[opts.diff]?.label || '');
    setTimeout(() => {
      const g = this.gfxCfg();
      setTextureSize(g.tex);
      this.renderer.shadowMap.enabled = g.shadows;
      try {
        this.game = new Game(this, opts);
      } catch (e) {
        console.error(e); $('loading-text').textContent = 'Ошибка загрузки уровня: ' + e.message; return;
      }
      this.paused = false; this.input.reset(); this.input.enabled = true;
      this.ui.show('s-hud'); this.ui.toggleInvPanel(false); this.ui.renderJournal(this.game.journalList());
      if (!opts.save) this.ui.openNote('LAST BELL', INTRO);
      else this.ui.toast('Игра загружена.');
    }, 60);
  }
  endSession() {
    if (this.game) { this.game.dispose(); this.game = null; }
    if (this.net) { this.net.close(); this.net = null; }
    this.input.enabled = false; this.paused = false;
    if (document.pointerLockElement) document.exitPointerLock();
  }
  pause() {
    if (!this.game || this.paused || this.game.flags.over) return;
    this.paused = true; this.ui.modal('s-pause', true);
    $('btn-save').classList.toggle('hidden', !!this.net);
    $('pause-hint').textContent = this.net ? 'Кооператив: мир не останавливается, пока вы в меню.' : '';
    if (document.pointerLockElement) document.exitPointerLock();
  }
  resume() { this.paused = false; this.ui.modal('s-pause', false); this.input.reset(); }
  endScreen(title, text) {
    $('end-title').textContent = title; $('end-text').textContent = text;
    const game = this.game; this.game = null; game?.dispose();
    if (this.net) { this.net.close(); this.net = null; }
    this.input.enabled = false; if (document.pointerLockElement) document.exitPointerLock();
    this.ui.show('s-end');
  }

  frame() {
    const now = performance.now(), dt = Math.min(0.05, (now - this.last) / 1000); this.last = now;
    if (this.game) {
      const modal = this.ui.anyModal();
      if (this.paused) { for (const a of this.input.consume()) if (a === 'pause') this.resume(); }
      else if (modal) { this.input.consume(); if (document.pointerLockElement) document.exitPointerLock(); }
      this.game.update(dt, this.paused || modal);
      this.renderer.render(this.scene, this.camera);
      // adaptive resolution: keep ~30+ FPS on weak phones
      this.fpsAcc += dt; this.fpsN++;
      if (this.fpsAcc >= 2) {
        this.fps = Math.round(this.fpsN / this.fpsAcc); this.fpsAcc = 0; this.fpsN = 0;
        if (this.fps < 27 && this.dyn > 0.55) { this.dyn -= 0.1; this.applyGfx(); }
        else if (this.fps > 55 && this.dyn < 1) { this.dyn = Math.min(1, this.dyn + 0.05); this.applyGfx(); }
      }
      this.ui.setFps(this.fps, this.settings.fps);
    } else {
      this.renderer.clear();
    }
  }
}

window.__lastbell = new App();
