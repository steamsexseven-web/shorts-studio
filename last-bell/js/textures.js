// Procedural textures (no external image files). Every surface is painted on a canvas
// with layered noise, stains and wear so the school looks old without downloading assets.
import * as THREE from 'three';

let SIZE = 512;
const cache = new Map();
export function setTextureSize(s) { SIZE = s; cache.clear(); }

function cv(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
function rnd(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }

// value noise layer
function noise(ctx, w, h, scale, alpha, r, light = true) {
  const img = ctx.getImageData(0, 0, w, h), d = img.data;
  const gw = Math.ceil(w / scale) + 2, gh = Math.ceil(h / scale) + 2, g = new Float32Array(gw * gh);
  for (let i = 0; i < g.length; i++) g[i] = r();
  const sm = (t) => t * t * (3 - 2 * t);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const fx = x / scale, fy = y / scale, ix = fx | 0, iy = fy | 0, tx = sm(fx - ix), ty = sm(fy - iy);
    const a = g[iy * gw + ix], b = g[iy * gw + ix + 1], c = g[(iy + 1) * gw + ix], e = g[(iy + 1) * gw + ix + 1];
    const v = (a + (b - a) * tx) + ((c + (e - c) * tx) - (a + (b - a) * tx)) * ty;
    const k = (light ? (v - 0.5) : -v) * 255 * alpha, o = (y * w + x) * 4;
    d[o] += k; d[o + 1] += k; d[o + 2] += k;
  }
  ctx.putImageData(img, 0, 0);
}
function grain(ctx, w, h, amt, r) {
  const img = ctx.getImageData(0, 0, w, h), d = img.data;
  for (let i = 0; i < d.length; i += 4) { const k = (r() - 0.5) * amt; d[i] += k; d[i + 1] += k; d[i + 2] += k; }
  ctx.putImageData(img, 0, 0);
}
function stains(ctx, w, h, n, color, r, maxR = 0.25) {
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = r() * h, rad = (0.04 + r() * maxR) * w;
    const g = ctx.createRadialGradient(x, y, 0, x, y, rad);
    g.addColorStop(0, color); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g; ctx.fillRect(x - rad, y - rad, rad * 2, rad * 2);
  }
}
function cracks(ctx, w, h, n, r) {
  ctx.strokeStyle = 'rgba(30,25,20,.55)'; ctx.lineWidth = 1;
  for (let i = 0; i < n; i++) {
    let x = r() * w, y = r() * h; ctx.beginPath(); ctx.moveTo(x, y);
    for (let k = 0; k < 8; k++) { x += (r() - 0.5) * w * 0.08; y += r() * h * 0.05; ctx.lineTo(x, y); }
    ctx.stroke();
  }
}
function toTex(canvas, rep = [1, 1], color = true) {
  const t = new THREE.CanvasTexture(canvas);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rep[0], rep[1]);
  if (color) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter;
  return t;
}
// grayscale bump from a color canvas
function bumpFrom(canvas, contrast = 1.4) {
  const c = cv(canvas.width, canvas.height), x = c.getContext('2d');
  x.filter = `grayscale(1) contrast(${contrast})`; x.drawImage(canvas, 0, 0);
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
}

const painters = {
  wall(ctx, w, h, r) { // old school wall: green oil paint panel, beige plaster above
    const split = h * 0.58;
    ctx.fillStyle = '#9c968a'; ctx.fillRect(0, 0, w, split);
    ctx.fillStyle = '#3f5a4c'; ctx.fillRect(0, split, w, h - split);
    noise(ctx, w, h, 48, 0.18, r); noise(ctx, w, h, 9, 0.07, r);
    ctx.fillStyle = '#2c2a26'; ctx.fillRect(0, split - 3, w, 6);
    ctx.fillStyle = '#26221d'; ctx.fillRect(0, h - 14, w, 14);
    stains(ctx, w, h * 0.6, 6, 'rgba(90,70,40,.22)', r);
    stains(ctx, w, h, 4, 'rgba(20,20,15,.25)', r, 0.15);
    // water streaks
    for (let i = 0; i < 5; i++) { const x = r() * w, g = ctx.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, 'rgba(70,55,30,.35)'); g.addColorStop(1, 'rgba(70,55,30,0)'); ctx.fillStyle = g; ctx.fillRect(x, 0, 3 + r() * 8, h * (0.3 + r() * 0.5)); }
    // paint peel
    for (let i = 0; i < 14; i++) { ctx.fillStyle = `rgba(${150 + r() * 30},${140 + r() * 25},${120 + r() * 20},.85)`;
      const x = r() * w, y = split + r() * (h - split - 20); ctx.beginPath(); ctx.ellipse(x, y, 3 + r() * 10, 2 + r() * 6, r() * 3, 0, 7); ctx.fill(); }
    cracks(ctx, w, h * 0.55, 5, r); grain(ctx, w, h, 14, r);
  },
  linoleum(ctx, w, h, r) {
    ctx.fillStyle = '#6a5b4a'; ctx.fillRect(0, 0, w, h);
    for (let y = 0; y < 2; y++) for (let x = 0; x < 2; x++) { ctx.fillStyle = (x + y) % 2 ? '#7b6a55' : '#5f5243'; ctx.fillRect(x * w / 2, y * h / 2, w / 2, h / 2); }
    noise(ctx, w, h, 30, 0.12, r); noise(ctx, w, h, 4, 0.06, r);
    stains(ctx, w, h, 5, 'rgba(25,20,15,.3)', r); grain(ctx, w, h, 10, r);
    ctx.strokeStyle = 'rgba(0,0,0,.35)'; ctx.strokeRect(0, 0, w, h); ctx.beginPath(); ctx.moveTo(w / 2, 0); ctx.lineTo(w / 2, h); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();
  },
  parquet(ctx, w, h, r) { planks(ctx, w, h, r, '#6e4a2c', 8, true); },
  darkwood(ctx, w, h, r) { planks(ctx, w, h, r, '#3f2a1b', 6, false); },
  gymwood(ctx, w, h, r) { planks(ctx, w, h, r, '#a07443', 10, false); ctx.fillStyle = 'rgba(180,40,30,.6)'; ctx.fillRect(0, h * 0.48, w, 6); },
  tile(ctx, w, h, r) { tiles(ctx, w, h, r, ['#8d8a80', '#77746b'], 6, '#3b3933'); },
  whitetile(ctx, w, h, r) { tiles(ctx, w, h, r, ['#b9b7ae', '#aeaca3'], 8, '#6d6b65'); },
  marble(ctx, w, h, r) {
    tiles(ctx, w, h, r, ['#8e877c', '#6e675d'], 2, '#2e2a25');
    ctx.strokeStyle = 'rgba(230,225,215,.18)';
    for (let i = 0; i < 14; i++) { ctx.lineWidth = 0.5 + r() * 1.5; ctx.beginPath(); let x = r() * w, y = r() * h; ctx.moveTo(x, y);
      for (let k = 0; k < 6; k++) { x += (r() - 0.5) * w * 0.25; y += (r() - 0.5) * h * 0.25; ctx.lineTo(x, y); } ctx.stroke(); }
  },
  concrete(ctx, w, h, r) {
    ctx.fillStyle = '#5d5b57'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 64, 0.2, r); noise(ctx, w, h, 12, 0.1, r); noise(ctx, w, h, 3, 0.08, r);
    stains(ctx, w, h, 8, 'rgba(20,18,15,.35)', r); cracks(ctx, w, h, 4, r); grain(ctx, w, h, 18, r);
  },
  carpet(ctx, w, h, r) {
    ctx.fillStyle = '#5a1c1a'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 2, 0.18, r); noise(ctx, w, h, 40, 0.12, r);
    ctx.strokeStyle = 'rgba(190,150,70,.35)'; ctx.lineWidth = 6; ctx.strokeRect(w * 0.08, h * 0.08, w * 0.84, h * 0.84);
    stains(ctx, w, h, 5, 'rgba(10,5,5,.35)', r);
  },
  ceiling(ctx, w, h, r) {
    ctx.fillStyle = '#8b887f'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 6, 0.08, r);
    ctx.strokeStyle = '#4a4740'; ctx.lineWidth = 4;
    for (let i = 0; i <= 2; i++) { ctx.beginPath(); ctx.moveTo(i * w / 2, 0); ctx.lineTo(i * w / 2, h); ctx.moveTo(0, i * h / 2); ctx.lineTo(w, i * h / 2); ctx.stroke(); }
    stains(ctx, w, h, 4, 'rgba(100,75,35,.4)', r, 0.2);
    if (r() < 0.5) { ctx.fillStyle = '#121110'; ctx.fillRect(w / 2 + 4, h / 2 + 4, w / 2 - 8, h / 2 - 8); }
  },
  wood(ctx, w, h, r) { planks(ctx, w, h, r, '#5b3b22', 3, false, true); },
  door(ctx, w, h, r) {
    ctx.fillStyle = '#5a3d27'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 3, 0.07, r);
    for (let i = 0; i < 40; i++) { ctx.strokeStyle = `rgba(30,18,10,${0.1 + r() * 0.2})`; ctx.beginPath(); const x = r() * w; ctx.moveTo(x, 0); ctx.bezierCurveTo(x + 10, h * 0.3, x - 10, h * 0.6, x + 4, h); ctx.stroke(); }
    ctx.strokeStyle = 'rgba(15,10,5,.6)'; ctx.lineWidth = 6;
    ctx.strokeRect(w * 0.15, h * 0.06, w * 0.7, h * 0.36); ctx.strokeRect(w * 0.15, h * 0.52, w * 0.7, h * 0.4);
    ctx.fillStyle = 'rgba(160,190,200,.25)'; ctx.fillRect(w * 0.2, h * 0.09, w * 0.6, h * 0.3);
    grain(ctx, w, h, 12, r);
  },
  metal(ctx, w, h, r) { ctx.fillStyle = '#5c6063'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 2, 0.06, r); noise(ctx, w, h, 50, 0.2, r); stains(ctx, w, h, 10, 'rgba(110,55,20,.4)', r, 0.12); grain(ctx, w, h, 12, r); },
  locker(ctx, w, h, r) {
    ctx.fillStyle = '#3d5249'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 40, 0.15, r);
    ctx.fillStyle = '#1c2420'; for (let i = 0; i < 6; i++) ctx.fillRect(w * 0.3, h * 0.08 + i * h * 0.03, w * 0.4, h * 0.012);
    ctx.strokeStyle = '#1b201d'; ctx.lineWidth = 4; ctx.strokeRect(4, 4, w - 8, h - 8);
    ctx.fillStyle = '#999'; ctx.fillRect(w * 0.78, h * 0.45, w * 0.06, h * 0.1);
    stains(ctx, w, h, 8, 'rgba(110,55,20,.45)', r, 0.1); grain(ctx, w, h, 14, r);
  },
  fabric(ctx, w, h, r) { ctx.fillStyle = '#2f3a44'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 2, 0.2, r); noise(ctx, w, h, 30, 0.1, r); },
  paper(ctx, w, h, r) { ctx.fillStyle = '#d8cfb8'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 20, 0.08, r);
    ctx.fillStyle = 'rgba(40,40,60,.55)'; for (let i = 0; i < 14; i++) ctx.fillRect(w * 0.1, h * 0.1 + i * h * 0.06, w * (0.5 + r() * 0.3), 2); },
  books(ctx, w, h, r) {
    ctx.fillStyle = '#1a120c'; ctx.fillRect(0, 0, w, h);
    const rows = 4;
    for (let k = 0; k < rows; k++) { let x = 0; const y0 = k * h / rows + 6, bh = h / rows - 14;
      while (x < w) { const bw = 6 + r() * 16, hh = bh * (0.7 + r() * 0.3); ctx.fillStyle = `hsl(${r() * 360},${20 + r() * 30}%,${15 + r() * 22}%)`; ctx.fillRect(x, y0 + bh - hh, bw - 1, hh); x += bw; }
      ctx.fillStyle = '#3a2717'; ctx.fillRect(0, (k + 1) * h / rows - 8, w, 8); }
    grain(ctx, w, h, 14, r);
  },
  window(ctx, w, h, r) {
    const g = ctx.createLinearGradient(0, 0, 0, h); g.addColorStop(0, '#2b3a55'); g.addColorStop(1, '#0d1320');
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(200,215,255,.18)'; ctx.beginPath(); ctx.arc(w * 0.7, h * 0.25, w * 0.07, 0, 7); ctx.fill();
    ctx.fillStyle = '#0a0a0a'; ctx.fillRect(0, h * 0.7, w, h * 0.3);
    for (let i = 0; i < 9; i++) { ctx.fillStyle = '#0a0a0a'; ctx.fillRect(r() * w, h * 0.45 + r() * h * 0.25, 10 + r() * 30, h); }
    ctx.strokeStyle = '#1a1814'; ctx.lineWidth = 10; ctx.strokeRect(0, 0, w, h); ctx.beginPath(); ctx.moveTo(w / 2, 0); ctx.lineTo(w / 2, h); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();
    // boards
    for (let i = 0; i < 3; i++) { ctx.save(); ctx.translate(w / 2, h * (0.25 + i * 0.25)); ctx.rotate((r() - 0.5) * 0.4);
      ctx.fillStyle = '#4a3423'; ctx.fillRect(-w * 0.55, -h * 0.05, w * 1.1, h * 0.1); ctx.fillStyle = '#222'; ctx.fillRect(-w * 0.45, -2, 5, 5); ctx.fillRect(w * 0.42, -2, 5, 5); ctx.restore(); }
    grain(ctx, w, h, 12, r);
  },
};
function planks(ctx, w, h, r, base, n, herring, vertical) {
  ctx.fillStyle = base; ctx.fillRect(0, 0, w, h);
  const ph = h / n;
  for (let i = 0; i < n; i++) {
    let x = -r() * w * 0.5;
    while (x < w) { const pw = w * (0.35 + r() * 0.4); const l = (r() - 0.5) * 28;
      ctx.fillStyle = `rgba(${l > 0 ? 255 : 0},${l > 0 ? 230 : 0},${l > 0 ? 200 : 0},${Math.abs(l) / 255})`;
      ctx.fillRect(x, i * ph, pw, ph); ctx.fillStyle = 'rgba(0,0,0,.45)'; ctx.fillRect(x, i * ph, 2, ph); x += pw; }
    ctx.fillStyle = 'rgba(0,0,0,.5)'; ctx.fillRect(0, i * ph, w, 2);
  }
  for (let i = 0; i < 120; i++) { ctx.strokeStyle = `rgba(20,10,5,${0.05 + r() * 0.12})`; const y = r() * h; ctx.beginPath(); ctx.moveTo(0, y); ctx.bezierCurveTo(w * 0.3, y + (r() - .5) * 8, w * 0.6, y + (r() - .5) * 8, w, y + (r() - .5) * 6); ctx.stroke(); }
  noise(ctx, w, h, 40, 0.12, r); stains(ctx, w, h, 4, 'rgba(10,8,5,.3)', r); grain(ctx, w, h, 12, r);
  if (vertical) { const c = ctx.canvas, t = cv(w, h), tx = t.getContext('2d'); tx.translate(w, 0); tx.rotate(Math.PI / 2); tx.drawImage(c, 0, 0); ctx.drawImage(t, 0, 0); }
}
function tiles(ctx, w, h, r, cols, n, grout) {
  ctx.fillStyle = grout; ctx.fillRect(0, 0, w, h); const s = w / n;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    ctx.fillStyle = cols[(x + y) % cols.length]; ctx.fillRect(x * s + 2, y * s + 2, s - 4, s - 4);
    if (r() < 0.06) { ctx.strokeStyle = 'rgba(0,0,0,.5)'; ctx.beginPath(); ctx.moveTo(x * s + r() * s, y * s); ctx.lineTo(x * s + r() * s, y * s + s); ctx.stroke(); }
  }
  noise(ctx, w, h, 50, 0.15, r); stains(ctx, w, h, 6, 'rgba(30,25,15,.3)', r); grain(ctx, w, h, 10, r);
}

// Returns { map, bump } for a named surface.
export function surface(name, repeat = [1, 1]) {
  const key = name + repeat.join('x');
  if (cache.has(key)) return cache.get(key);
  const h = name === 'wall' ? Math.round(SIZE * 1.25) : (name === 'door' ? SIZE * 2 : SIZE);
  const w = name === 'door' ? SIZE : SIZE;
  const c = cv(w, h), ctx = c.getContext('2d', { willReadFrequently: true });
  const r = rnd(name.split('').reduce((a, ch) => a * 31 + ch.charCodeAt(0), 7));
  (painters[name] || painters.concrete)(ctx, w, h, r);
  const out = { map: toTex(c, repeat), bump: bumpFrom(c) };
  out.bump.repeat.set(repeat[0], repeat[1]);
  cache.set(key, out);
  return out;
}

// Text-bearing textures (chalkboard, plaque, posters).
export function textTexture(kind, lines, w = 512, h = 256) {
  const c = cv(w, h), ctx = c.getContext('2d', { willReadFrequently: true }), r = rnd(lines.join('').length * 97 + w);
  if (kind === 'board') {
    ctx.fillStyle = '#1f2b24'; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 30, 0.1, r);
    stains(ctx, w, h, 8, 'rgba(200,200,190,.08)', r, 0.3);
    ctx.fillStyle = 'rgba(225,225,215,.75)'; ctx.font = `${Math.round(h / 9)}px "Comic Sans MS", cursive, sans-serif`;
    lines.forEach((l, i) => ctx.fillText(l, w * 0.06, h * 0.22 + i * h * 0.16));
    ctx.strokeStyle = '#4a3523'; ctx.lineWidth = 12; ctx.strokeRect(0, 0, w, h);
  } else if (kind === 'plaque') {
    const g = ctx.createLinearGradient(0, 0, w, h); g.addColorStop(0, '#7a6534'); g.addColorStop(0.5, '#b39a5a'); g.addColorStop(1, '#6b5629');
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 20, 0.12, r); stains(ctx, w, h, 6, 'rgba(30,60,40,.35)', r);
    ctx.strokeStyle = '#3b2f15'; ctx.lineWidth = 8; ctx.strokeRect(10, 10, w - 20, h - 20);
    ctx.fillStyle = '#2a210e'; ctx.textAlign = 'center';
    lines.forEach((l, i) => { ctx.font = `${i === 1 ? 'bold ' : ''}${Math.round(h / (i === 1 ? 6 : 9))}px Georgia, serif`; ctx.fillText(l, w / 2, h * 0.3 + i * h * 0.24); });
  } else { // poster
    ctx.fillStyle = `hsl(${r() * 360},25%,55%)`; ctx.fillRect(0, 0, w, h); noise(ctx, w, h, 30, 0.2, r);
    ctx.fillStyle = 'rgba(20,20,20,.8)'; ctx.font = `bold ${Math.round(h / 8)}px sans-serif`; ctx.textAlign = 'center';
    lines.forEach((l, i) => ctx.fillText(l, w / 2, h * 0.25 + i * h * 0.18));
    ctx.fillStyle = 'rgba(0,0,0,.2)'; ctx.fillRect(w * 0.2, h * 0.6, w * 0.6, h * 0.3);
    stains(ctx, w, h, 5, 'rgba(60,45,20,.4)', r); grain(ctx, w, h, 20, r);
  }
  return toTex(c);
}
