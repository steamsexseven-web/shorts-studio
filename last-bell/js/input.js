// Touch-first input: floating left joystick, right-side camera drag, on-screen buttons.
// Keyboard + mouse are supported as a fallback for testing on a computer.
export class Input {
  constructor(canvas) {
    this.canvas = canvas;
    this.move = { x: 0, y: 0 }; this.look = { x: 0, y: 0 };
    this.runHeld = false; this.actions = []; this.keys = {}; this.enabled = false;
    this.touch = ('ontouchstart' in window) || navigator.maxTouchPoints > 0;
    this.joy = { id: null, ox: 0, oy: 0 }; this.lookPtr = { id: null, x: 0, y: 0 };
    this.R = 55;
    this.bindTouch(); this.bindKeys();
  }
  push(a) { if (this.enabled) this.actions.push(a); }
  consume() { const a = this.actions; this.actions = []; return a; }
  takeLook() { const l = { x: this.look.x, y: this.look.y }; this.look.x = this.look.y = 0; return l; }

  bindTouch() {
    const jz = document.getElementById('joyzone'), lz = document.getElementById('lookzone');
    const base = document.getElementById('joybase'), knob = document.getElementById('joyknob');
    const rest = () => { base.style.left = ''; base.style.top = ''; knob.style.transform = ''; base.style.opacity = ''; };
    jz.addEventListener('pointerdown', (e) => {
      if (this.joy.id !== null) return;
      e.preventDefault(); jz.setPointerCapture(e.pointerId);
      this.joy.id = e.pointerId; this.joy.ox = e.clientX; this.joy.oy = e.clientY;
      base.style.left = e.clientX + 'px'; base.style.top = e.clientY + 'px'; base.style.opacity = '0.9';
    });
    jz.addEventListener('pointermove', (e) => {
      if (e.pointerId !== this.joy.id) return;
      let dx = e.clientX - this.joy.ox, dy = e.clientY - this.joy.oy; const d = Math.hypot(dx, dy);
      if (d > this.R) { dx *= this.R / d; dy *= this.R / d; }
      knob.style.transform = `translate(${dx}px,${dy}px)`;
      const dead = 0.12, nx = dx / this.R, ny = dy / this.R, m = Math.hypot(nx, ny);
      if (m < dead) { this.move.x = 0; this.move.y = 0; } else { const k = (m - dead) / (1 - dead) / m; this.move.x = nx * k; this.move.y = ny * k; }
    });
    const jend = (e) => { if (e.pointerId !== this.joy.id) return; this.joy.id = null; this.move.x = this.move.y = 0; rest(); };
    jz.addEventListener('pointerup', jend); jz.addEventListener('pointercancel', jend);

    lz.addEventListener('pointerdown', (e) => {
      if (this.lookPtr.id !== null) return;
      e.preventDefault(); lz.setPointerCapture(e.pointerId);
      this.lookPtr.id = e.pointerId; this.lookPtr.x = e.clientX; this.lookPtr.y = e.clientY;
    });
    lz.addEventListener('pointermove', (e) => {
      if (e.pointerId !== this.lookPtr.id) return;
      this.look.x += e.clientX - this.lookPtr.x; this.look.y += e.clientY - this.lookPtr.y;
      this.lookPtr.x = e.clientX; this.lookPtr.y = e.clientY;
    });
    const lend = (e) => { if (e.pointerId === this.lookPtr.id) this.lookPtr.id = null; };
    lz.addEventListener('pointerup', lend); lz.addEventListener('pointercancel', lend);

    document.querySelectorAll('#touch [data-act]').forEach((b) => {
      b.addEventListener('pointerdown', (e) => { e.preventDefault(); e.stopPropagation(); this.push(b.dataset.act); b.classList.add('pressed'); });
      b.addEventListener('pointerup', () => b.classList.remove('pressed'));
    });
    if (!this.touch) document.getElementById('touch').classList.add('off');
  }
  bindKeys() {
    const map = { KeyE: 'interact', KeyF: 'light', KeyQ: 'drop', KeyR: 'use', KeyC: 'crouch', Tab: 'inv', KeyI: 'inv', Escape: 'pause', KeyP: 'pause' };
    addEventListener('keydown', (e) => {
      if (e.target && e.target.tagName === 'INPUT') return;
      this.keys[e.code] = true;
      if (e.code === 'Tab') e.preventDefault();
      if (e.repeat) return;
      if (map[e.code]) this.push(map[e.code]);
      if (/^Digit[1-6]$/.test(e.code)) this.push('slot' + (Number(e.code.slice(5)) - 1));
      if (e.code === 'ShiftLeft' || e.code === 'ShiftRight') this.runHeld = true;
    });
    addEventListener('keyup', (e) => {
      this.keys[e.code] = false;
      if (e.code === 'ShiftLeft' || e.code === 'ShiftRight') this.runHeld = false;
    });
    this.canvas.addEventListener('click', () => { if (this.enabled && !this.touch && document.pointerLockElement !== this.canvas) this.canvas.requestPointerLock?.(); });
    addEventListener('mousemove', (e) => { if (document.pointerLockElement === this.canvas) { this.look.x += e.movementX; this.look.y += e.movementY; } });
    addEventListener('blur', () => { this.keys = {}; this.runHeld = false; });
  }
  // movement vector combining joystick and keys (x = strafe, y = forward(-)/back(+))
  moveVec() {
    let x = this.move.x, y = this.move.y;
    if (this.keys.KeyW || this.keys.ArrowUp) y -= 1;
    if (this.keys.KeyS || this.keys.ArrowDown) y += 1;
    if (this.keys.KeyA || this.keys.ArrowLeft) x -= 1;
    if (this.keys.KeyD || this.keys.ArrowRight) x += 1;
    const m = Math.hypot(x, y); if (m > 1) { x /= m; y /= m; }
    return { x, y };
  }
  reset() { this.move.x = this.move.y = 0; this.look.x = this.look.y = 0; this.actions = []; this.runHeld = false; this.joy.id = null; this.lookPtr.id = null; }
}
