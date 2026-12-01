// Settings and single-player progress in localStorage.
// Progress is written to a temp key first, then committed, so a crash mid-write never corrupts the slot.
const SET_KEY = 'lastbell.settings.v1', SAVE_KEY = 'lastbell.save.v1', TMP_KEY = 'lastbell.save.v1.tmp';

export const DEFAULT_SETTINGS = { gfx: 'medium', sens: 1, invert: false, ui: 1, fps: false, vm: 0.9, vmu: 0.6, vfx: 0.9, name: '', diff: 'normal' };

export function loadSettings() {
  try { return { ...DEFAULT_SETTINGS, ...(JSON.parse(localStorage.getItem(SET_KEY)) || {}) }; }
  catch { return { ...DEFAULT_SETTINGS }; }
}
export function saveSettings(s) { try { localStorage.setItem(SET_KEY, JSON.stringify(s)); } catch { /* storage full or disabled */ } }

function valid(o) { return o && o.v === 1 && typeof o.seed === 'number' && Array.isArray(o.inv) && o.flags; }
export function loadProgress() {
  for (const k of [SAVE_KEY, TMP_KEY]) {
    try { const o = JSON.parse(localStorage.getItem(k)); if (valid(o)) return o; } catch { /* try the next slot */ }
  }
  return null;
}
export function saveProgress(data) {
  try {
    const s = JSON.stringify({ ...data, v: 1, savedAt: Date.now() });
    localStorage.setItem(TMP_KEY, s);
    localStorage.setItem(SAVE_KEY, s);
    localStorage.removeItem(TMP_KEY);
    return true;
  } catch { return false; }
}
export function clearProgress() { try { localStorage.removeItem(SAVE_KEY); localStorage.removeItem(TMP_KEY); } catch { /* ignore */ } }
