// A* pathfinding on the 0.6 m sub-cell grid with clearance cost and path smoothing.
import { SS } from './config.js';

export class Nav {
  constructor(world) {
    this.w = world; this.W = world.subW; this.H = world.subH;
    const n = this.W * this.H;
    this.g = new Float32Array(n); this.f = new Float32Array(n); this.from = new Int32Array(n);
    this.stamp = new Uint32Array(n); this.closed = new Uint32Array(n); this.run = 1;
    // clearance penalty: cells next to static obstacles cost more, so the Watcher keeps off walls
    this.pen = new Float32Array(n);
    for (let y = 0; y < this.H; y++) for (let x = 0; x < this.W; x++) {
      let c = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const nx = x + dx, ny = y + dy;
        if (nx < 0 || ny < 0 || nx >= this.W || ny >= this.H || world.grid[ny * this.W + nx]) c++;
      }
      this.pen[y * this.W + x] = c * 0.6;
    }
  }
  free(sx, sy) { return !this.w.blockedMove(sx, sy, 'enemy'); }
  nearestFree(sx, sy) {
    if (this.free(sx, sy)) return [sx, sy];
    for (let r = 1; r < 6; r++) for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++)
      if (this.free(sx + dx, sy + dy)) return [sx + dx, sy + dy];
    return null;
  }
  // returns array of {x,z} world points or null
  find(x0, z0, x1, z1, maxIter = 12000) {
    const s = this.nearestFree(Math.floor(x0 / SS), Math.floor(z0 / SS));
    const t = this.nearestFree(Math.floor(x1 / SS), Math.floor(z1 / SS));
    if (!s || !t) return null;
    const W = this.W, start = s[1] * W + s[0], goal = t[1] * W + t[0];
    const run = ++this.run, heap = [start];
    const h = (i) => { const dx = Math.abs((i % W) - t[0]), dy = Math.abs(((i / W) | 0) - t[1]); return Math.max(dx, dy) + 0.414 * Math.min(dx, dy); };
    this.stamp[start] = run; this.g[start] = 0; this.f[start] = h(start); this.from[start] = -1;
    const less = (a, b) => this.f[a] < this.f[b];
    const push = (i) => { heap.push(i); let k = heap.length - 1; while (k > 0) { const p = (k - 1) >> 1; if (less(heap[k], heap[p])) { [heap[k], heap[p]] = [heap[p], heap[k]]; k = p; } else break; } };
    const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let k = 0; for (;;) { const l = 2 * k + 1, r = l + 1; let m = k; if (l < heap.length && less(heap[l], heap[m])) m = l; if (r < heap.length && less(heap[r], heap[m])) m = r; if (m === k) break; [heap[k], heap[m]] = [heap[m], heap[k]]; k = m; } } return top; };
    let iter = 0, found = false;
    while (heap.length && iter++ < maxIter) {
      const cur = pop();
      if (cur === goal) { found = true; break; }
      if (this.closed[cur] === run) continue;
      this.closed[cur] = run;
      const cx = cur % W, cy = (cur / W) | 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        if (!dx && !dy) continue;
        const nx = cx + dx, ny = cy + dy;
        if (!this.free(nx, ny)) continue;
        if (dx && dy && (!this.free(cx + dx, cy) || !this.free(cx, cy + dy))) continue; // no corner cutting
        const ni = ny * W + nx; if (this.closed[ni] === run) continue;
        const ng = this.g[cur] + (dx && dy ? 1.414 : 1) + this.pen[ni];
        if (this.stamp[ni] !== run || ng < this.g[ni]) {
          this.stamp[ni] = run; this.g[ni] = ng; this.f[ni] = ng + h(ni); this.from[ni] = cur; push(ni);
        }
      }
    }
    if (!found) return null;
    const cells = []; for (let i = goal; i !== -1; i = this.from[i]) cells.push(i);
    cells.reverse();
    const pts = cells.map((i) => ({ x: ((i % W) + 0.5) * SS, z: (((i / W) | 0) + 0.5) * SS }));
    return this.smooth(pts);
  }
  walkable(a, b, r = 0.3) {
    const dx = b.x - a.x, dz = b.z - a.z, len = Math.hypot(dx, dz); if (len < 1e-3) return true;
    const px = -dz / len * r, pz = dx / len * r, steps = Math.ceil(len / (SS * 0.35));
    for (let i = 0; i <= steps; i++) {
      const t = i / steps, x = a.x + dx * t, z = a.z + dz * t;
      for (const k of [-1, 0, 1]) if (!this.free(Math.floor((x + px * k) / SS), Math.floor((z + pz * k) / SS))) return false;
    }
    return true;
  }
  smooth(pts) {
    if (pts.length <= 2) return pts;
    const out = [pts[0]]; let i = 0;
    while (i < pts.length - 1) {
      let j = pts.length - 1;
      while (j > i + 1 && !this.walkable(pts[i], pts[j])) j--;
      out.push(pts[j]); i = j;
    }
    return out;
  }
}
