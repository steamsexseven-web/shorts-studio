// DOM-based HUD, menus, modals and item icons.
import * as THREE from 'three';
import { ITEM_DEFS } from './config.js';

const $ = (id) => document.getElementById(id);
const BASE = ['s-loading', 's-menu', 's-newgame', 's-coop', 's-lobby', 's-settings', 's-credits', 's-hud', 's-end'];
const MODAL = ['s-pause', 's-note', 's-keypad'];

function icon(type) {
  const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d');
  x.lineCap = 'round'; x.lineJoin = 'round';
  switch (type) {
    case 'battery': x.fillStyle = '#c06a10'; x.fillRect(14, 24, 32, 16); x.fillStyle = '#222'; x.fillRect(40, 24, 8, 16); x.fillStyle = '#aaa'; x.fillRect(48, 29, 4, 6); break;
    case 'fuse': x.fillStyle = '#e8e2d0'; x.fillRect(18, 24, 28, 16); x.fillStyle = '#999'; x.fillRect(10, 22, 8, 20); x.fillRect(46, 22, 8, 20); break;
    case 'key_red': case 'key_blue': {
      const col = type === 'key_red' ? '#c03030' : '#3060d0';
      x.strokeStyle = '#c9a54a'; x.lineWidth = 5; x.beginPath(); x.arc(20, 32, 9, 0, 7); x.stroke();
      x.beginPath(); x.moveTo(29, 32); x.lineTo(54, 32); x.moveTo(46, 32); x.lineTo(46, 40); x.moveTo(52, 32); x.lineTo(52, 39); x.stroke();
      x.fillStyle = col; x.fillRect(8, 42, 16, 12); break;
    }
    case 'keycard': x.fillStyle = '#eee'; x.fillRect(10, 18, 44, 28); x.fillStyle = '#1050a0'; x.fillRect(10, 24, 44, 6); x.fillStyle = '#c9a54a'; x.fillRect(16, 34, 10, 8); break;
    case 'crowbar': x.strokeStyle = '#9a1c14'; x.lineWidth = 6; x.beginPath(); x.moveTo(12, 52); x.lineTo(46, 18); x.quadraticCurveTo(54, 10, 56, 20); x.stroke(); break;
    default: x.fillStyle = '#888'; x.fillRect(20, 20, 24, 24);
  }
  return c.toDataURL();
}

export class UI {
  constructor() {
    this.icons = {}; for (const t of Object.keys(ITEM_DEFS)) this.icons[t] = icon(t);
    this.toastT = null; this.kpCode = ''; this.kpCb = null; this.noteCb = null; this.onSlot = null;
    this.cache = {};
    $('btn-note-close').addEventListener('click', () => this.closeNote());
    document.querySelectorAll('[data-k]').forEach((b) => b.addEventListener('click', () => this.keypadKey(b.dataset.k)));
    $('btn-kp-close').addEventListener('click', () => this.closeKeypad());
  }
  show(id) {
    for (const s of BASE) $(s).classList.toggle('show', s === id);
    for (const m of MODAL) $(m).classList.remove('show');
  }
  modal(id, on) { $(id).classList.toggle('show', on); }
  anyModal() { return MODAL.some((m) => $(m).classList.contains('show')); }
  set(id, key, val, fn) { if (this.cache[key] === val) return; this.cache[key] = val; fn($(id), val); }

  toast(msg) {
    const t = $('hud-toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(this.toastT); this.toastT = setTimeout(() => t.classList.remove('show'), 3200 + msg.length * 25);
  }
  setPrompt(text, active) {
    this.set('hud-prompt', 'prompt', text, (e, v) => { e.textContent = v; });
    this.set('crosshair', 'cross', active, (e, v) => e.classList.toggle('active', v));
    this.set('b-interact', 'ready', active, (e, v) => e.classList.toggle('ready', v));
  }
  setObjective(t) { this.set('hud-obj', 'obj', t, (e, v) => { e.textContent = v; }); }
  setLives(n) { $('hud-lives').textContent = n; }
  setBars(battery, stamina, hasLight) {
    this.set('hud-battery', 'bat', hasLight ? Math.round(battery * 100) : -1, (e, v) => { e.style.width = Math.max(0, v) + '%'; e.style.background = v < 15 ? '#c0392b' : ''; });
    this.set('hud-stamina', 'sta', Math.round(stamina * 100), (e, v) => { e.style.width = v + '%'; });
  }
  setToggles(run, crouch, light) {
    this.set('b-run', 'run', run, (e, v) => e.classList.toggle('on', v));
    this.set('b-crouch', 'crouch', crouch, (e, v) => e.classList.toggle('on', v));
    this.set('b-light', 'light', light, (e, v) => e.classList.toggle('on', v));
  }
  setThreat(t) { this.set('vignette', 'threat', Math.round(t * 10), (e, v) => { e.style.background = `radial-gradient(ellipse at center, rgba(0,0,0,0) ${55 - v * 2}%, rgba(${Math.round(v * 9)},0,0,${0.65 + v * 0.02}) 100%)`; }); }
  setFps(fps, on) { $('hud-fps').textContent = on ? fps + ' FPS' : ''; }
  flash() { const f = $('flash'); f.classList.add('on'); setTimeout(() => f.classList.remove('on'), 120); }
  locker(on) { $('lockerview').classList.toggle('on', on); }

  renderInv(inv, sel) {
    const bar = $('invbar'); bar.innerHTML = '';
    inv.forEach((t, i) => {
      const s = document.createElement('div'); s.className = 'slot' + (i === sel ? ' sel' : '');
      if (t) { const im = document.createElement('img'); im.src = this.icons[t]; im.alt = ITEM_DEFS[t].name; s.appendChild(im); }
      s.addEventListener('pointerdown', (e) => { e.preventDefault(); e.stopPropagation(); this.onSlot?.(i); });
      bar.appendChild(s);
    });
    this.showItem(inv[sel]);
  }
  showItem(t) {
    $('inv-name').textContent = t ? ITEM_DEFS[t].name : 'Пустой слот';
    $('inv-desc').textContent = t ? ITEM_DEFS[t].desc : 'Выберите предмет на панели снизу.';
  }
  toggleInvPanel(force) { const p = $('invpanel'); p.classList.toggle('hidden', force === undefined ? !p.classList.contains('hidden') : !force); }
  renderJournal(notes) {
    const ul = $('journal'); ul.innerHTML = '';
    if (!notes.length) { const li = document.createElement('li'); li.textContent = 'Пока ничего не найдено.'; ul.appendChild(li); return; }
    for (const n of notes) { const li = document.createElement('li'); li.textContent = n.title; li.addEventListener('click', () => this.openNote(n.title, n.text)); ul.appendChild(li); }
  }
  openNote(title, text) { $('note-title').textContent = title; $('note-text').textContent = text; this.modal('s-note', true); }
  closeNote() { this.modal('s-note', false); }
  openKeypad(cb) { this.kpCode = ''; this.kpCb = cb; this.drawKp(); this.modal('s-keypad', true); }
  closeKeypad() { this.modal('s-keypad', false); this.kpCb = null; }
  drawKp(bad) { const d = $('kp-display'); d.textContent = (this.kpCode + '____').slice(0, 4); d.classList.toggle('bad', !!bad); }
  keypadKey(k) {
    if (k === 'C') this.kpCode = '';
    else if (k === 'OK') { if (this.kpCode.length === 4 && this.kpCb) this.kpCb(this.kpCode); return; }
    else if (this.kpCode.length < 4) this.kpCode += k;
    this.drawKp();
  }
  keypadBad() { this.drawKp(true); setTimeout(() => { this.kpCode = ''; this.drawKp(); }, 700); }

  nameSprite(name) {
    const c = document.createElement('canvas'); c.width = 256; c.height = 64; const x = c.getContext('2d');
    x.font = '28px sans-serif'; x.textAlign = 'center'; x.fillStyle = 'rgba(0,0,0,.5)'; x.fillRect(28, 12, 200, 40);
    x.fillStyle = '#e6dfcf'; x.fillText(name, 128, 42);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: true, transparent: true }));
    s.scale.set(0.8, 0.2, 1); return s;
  }
  lobby(code, roster, isHost) {
    $('lobby-code').textContent = code;
    const ul = $('lobby-list'); ul.innerHTML = '';
    roster.forEach((r, i) => { const li = document.createElement('li'); li.textContent = `${i + 1}. ${r.name}${r.id === 'p0' ? '  (хост)' : ''}`; ul.appendChild(li); });
    $('btn-start').classList.toggle('hidden', !isHost);
    $('lobby-diff').classList.toggle('hidden', !isHost);
    $('lobby-hint').textContent = isHost ? 'Сообщите код друзьям. Когда все подключатся — START GAME.' : 'Ждём, пока хост начнёт игру...';
  }
}
