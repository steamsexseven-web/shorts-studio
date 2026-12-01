"""Сведение: голос + звуковые эффекты + музыка с «пригибанием» под голос + нормализация громкости."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from core.utils import SR, db_to_gain, run, write_wav

SFX_LEVEL_DB = {
    "whoosh": -12, "transition": -13, "pop": -12, "click": -14, "impact": -9, "flash": -11, "bass_hit": -8,
    "riser": -15, "glitch": -14, "comedic": -11, "comedic_down": -11, "ambient": -22, "cinematic_hit": -8,
    "success": -12,
}


def ducking_envelope(voice: np.ndarray, under_db: float, gap_db: float) -> np.ndarray:
    """Громкость музыки: тише, пока звучит голос; плавные атака/отпускание."""
    hop = int(0.01 * SR)
    frames = len(voice) // hop + 1
    pad = np.pad(np.abs(voice), (0, frames * hop - len(voice)))
    rms = np.sqrt(np.mean(pad.reshape(frames, hop) ** 2, axis=1))
    active = (rms > 0.02).astype(np.float64)
    # отпускание 350 мс, атака 60 мс
    sm = np.zeros_like(active)
    v = 0.0
    for i, a in enumerate(active):
        coef = 0.35 if a > v else 0.03
        v += (a - v) * coef
        sm[i] = v
    gain_db = gap_db + (under_db - gap_db) * sm
    g = 10 ** (gain_db / 20)
    return np.repeat(g, hop)[: len(voice)]


def mix(voice: np.ndarray, music: np.ndarray | None, sfx_events: list[dict], library, settings,
        out_path: Path, music_gain_offset_db: float = 0.0) -> dict:
    n = len(voice)
    out = np.zeros((n, 2), dtype=np.float64)
    out += voice[:, None] * 0.95
    if music is not None:
        m = np.zeros((n, 2))
        L = min(n, len(music))
        m[:L] = music[:L]
        env = ducking_envelope(voice, settings.music_gain_db + music_gain_offset_db,
                               settings.music_gap_gain_db + music_gain_offset_db)
        out += m * env[:, None]
    for i, ev in enumerate(sfx_events):
        snd = library.get(ev["type"], variant=i)
        a = int(ev["time"] * SR)
        if ev.get("align") == "end":  # «райзер» должен закончиться в момент события
            a -= len(snd)
        if a < 0:
            snd = snd[-a:]
            a = 0
        if a >= n:
            continue
        snd = snd[: n - a]
        gain = db_to_gain(SFX_LEVEL_DB.get(ev["type"], -12) + settings.sfx_gain_db + 9 + ev.get("gain_db", 0))
        pan = ev.get("pan", 0.0)
        out[a:a + len(snd), 0] += snd * gain * (1 - max(0, pan))
        out[a:a + len(snd), 1] += snd * gain * (1 + min(0, pan))
    peak = np.max(np.abs(out)) + 1e-9
    if peak > 0.98:
        out *= 0.98 / peak
    raw = out_path.with_name(out_path.stem + "_raw.wav")
    write_wav(raw, out.astype(np.float32))
    stats = loudnorm(raw, out_path, settings.target_lufs, settings.true_peak)
    raw.unlink(missing_ok=True)
    return stats


def loudnorm(src: Path, dst: Path, lufs: float, tp: float) -> dict:
    """Двухпроходная нормализация EBU R128 (как требует YouTube: около -14 LUFS, без клиппинга)."""
    p1 = run(["ffmpeg", "-hide_banner", "-i", str(src), "-af",
              f"loudnorm=I={lufs}:TP={tp}:LRA=11:print_format=json", "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p1.stderr, re.S)
    meas = json.loads(m.group(0)) if m else {}
    if meas:
        af = (f"loudnorm=I={lufs}:TP={tp}:LRA=11:measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:"
              f"measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}:"
              f"offset={meas['target_offset']}:linear=true")
    else:
        af = f"loudnorm=I={lufs}:TP={tp}:LRA=11"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", af, "-ar", str(SR), "-ac", "2", str(dst)])
    return {"measured_input": meas}
