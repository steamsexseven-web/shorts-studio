"""Фоновая музыка.

1) Если в assets/music/<настроение>/ есть свои/лицензированные треки — берём оттуда.
2) Иначе генерируем оригинальный трек под настроение и под структуру ролика:
   вступление → основная часть → «провал» (затишье) на повороте → возвращение → финальный удар.
Каждый ролик получает свой вариант (тональность/рисунок зависят от seed).
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from core.utils import SR, read_audio

MOODS = {
    #            bpm  лад      инструменты
    "comedic": (112, "major", {"pluck": 1.0, "bass": 0.8, "kick": 0.7, "hat": 0.5, "pad": 0.3}),
    "curious": (96, "minor", {"pluck": 0.9, "bass": 0.7, "kick": 0.5, "hat": 0.4, "pad": 0.6}),
    "mystery": (78, "minor", {"pluck": 0.5, "bass": 0.6, "kick": 0.3, "hat": 0.2, "pad": 1.0}),
    "tense": (120, "minor", {"pluck": 0.4, "bass": 1.0, "kick": 0.8, "hat": 0.6, "pad": 0.7}),
    "epic": (90, "minor", {"pluck": 0.3, "bass": 0.9, "kick": 1.0, "hat": 0.3, "pad": 1.0}),
}
PROGRESSIONS = {
    "major": [[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]],      # I V vi IV
    "minor": [[0, 3, 7], [8, 12, 15], [3, 7, 10], [10, 14, 17]],     # i VI III VII
}


def _note(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _lp(x: np.ndarray, cutoff: float) -> np.ndarray:
    return sosfilt(butter(2, cutoff, fs=SR, output="sos"), x)


def generate_music(duration: float, mood: str, seed: int, dip: tuple[float, float] | None = None) -> np.ndarray:
    """Стерео-трек нужной длины. dip — участок затишья (поворот сюжета)."""
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    bpm, mode, mix = MOODS.get(mood, MOODS["curious"])
    bpm += rng.choice([-6, -3, 0, 3, 6])
    root = 45 + rng.choice([0, 2, 3, 5, 7])  # A2..E3
    prog = PROGRESSIONS[mode][:]
    if rng.random() < 0.5:
        prog = prog[2:] + prog[:2]
    beat = 60.0 / bpm
    n = int((duration + 1.0) * SR)
    L = np.zeros(n)
    R = np.zeros(n)

    def add(sig: np.ndarray, at: float, pan: float = 0.0, gain: float = 1.0):
        a = int(at * SR)
        if a >= n:
            return
        sig = sig[: n - a] * gain
        L[a:a + len(sig)] += sig * (1 - max(0, pan))
        R[a:a + len(sig)] += sig * (1 + min(0, pan))

    bars = int(duration / (beat * 4)) + 2
    arp_pattern = rng.choice([[0, 1, 2, 1], [0, 2, 1, 2], [0, 1, 2, 0, 2, 1, 2, 1]])
    for bar in range(bars):
        chord = prog[bar % len(prog)]
        t_bar = bar * beat * 4
        # пэд
        if mix["pad"] > 0:
            d = beat * 4
            tt = np.arange(int(d * SR)) / SR
            pad = sum(np.sin(2 * np.pi * _note(root + 12 + c) * tt * (1 + det)) for c in chord for det in (-0.003, 0.003))
            env = np.minimum(1, tt / 0.4) * np.minimum(1, (d - tt) / 0.4)
            add(_lp(pad * env, 1800) * 0.06 * mix["pad"], t_bar, pan=rng.uniform(-0.3, 0.3))
        # бас
        for k in range(4 if mood != "mystery" else 2):
            d = beat * (1 if mood != "mystery" else 2) * 0.9
            tt = np.arange(int(d * SR)) / SR
            f = _note(root + chord[0] - (12 if k % 2 == 0 else 0) + 12)
            b = np.tanh(1.5 * np.sin(2 * np.pi * f * tt)) * np.exp(-tt * 3)
            add(_lp(b, 700) * 0.18 * mix["bass"], t_bar + k * d / 0.9)
        # арпеджио-пиццикато
        steps = 8
        for k in range(steps):
            if rng.random() < 0.15:
                continue
            d = beat / 2
            tt = np.arange(int(d * 1.6 * SR)) / SR
            note = root + 24 + chord[arp_pattern[k % len(arp_pattern)]] + (12 if rng.random() < 0.15 else 0)
            f = _note(note)
            p = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)) * np.exp(-tt * (9 if mood == "comedic" else 5))
            add(p * 0.07 * mix["pluck"], t_bar + k * d, pan=0.35 if k % 2 else -0.35)
        # ударные
        for k in range(4):
            tb = t_bar + k * beat
            if mix["kick"] > 0 and (k % 2 == 0 or mood in ("tense", "comedic")):
                tt = np.arange(int(0.3 * SR)) / SR
                kk = np.sin(2 * np.pi * np.cumsum(50 + 110 * np.exp(-tt * 30)) / SR) * np.exp(-tt * 9)
                add(kk * 0.32 * mix["kick"], tb)
            if mix["hat"] > 0:
                for off in (0.5,) if mood != "tense" else (0.25, 0.5, 0.75):
                    hh = sosfilt(butter(2, 7000, btype="highpass", fs=SR, output="sos"), nrng.standard_normal(int(0.05 * SR)))
                    hh *= np.exp(-np.arange(len(hh)) / SR * 70)
                    add(hh * 0.05 * mix["hat"], tb + off * beat, pan=0.2)

    stereo = np.stack([L, R], axis=1)[: int(duration * SR)]
    # структура: мягкое вступление, затишье на повороте, затухание в конце
    env = np.ones(len(stereo))
    fade_in = int(0.8 * SR)
    env[:fade_in] = np.linspace(0.35, 1, fade_in)
    if dip:
        a, b = int(dip[0] * SR), int(dip[1] * SR)
        a, b = max(0, a), min(len(env), b)
        if b > a:
            ramp = min(int(0.25 * SR), (b - a) // 2)
            seg = np.full(b - a, 0.35)
            seg[:ramp] = np.linspace(1, 0.35, ramp)
            seg[-ramp:] = np.linspace(0.35, 1, ramp)
            env[a:b] *= seg
    fade_out = int(1.2 * SR)
    env[-fade_out:] *= np.linspace(1, 0, fade_out)
    stereo *= env[:, None]
    peak = np.max(np.abs(stereo)) + 1e-9
    return (stereo / peak * 0.8).astype(np.float32)


def pick_music(assets_dir: Path, mood: str, duration: float, seed: int, dip=None) -> tuple[np.ndarray, str]:
    folder = assets_dir / "music" / mood
    files = sorted(list(folder.glob("*.mp3")) + list(folder.glob("*.wav")) + list(folder.glob("*.ogg"))) \
        if folder.exists() else []
    if files:
        f = random.Random(seed).choice(files)
        music = read_audio(f, channels=2)
        if len(music) < duration * SR:
            reps = int(duration * SR / max(1, len(music))) + 1
            music = np.concatenate([music] * reps)
        music = music[: int(duration * SR)].copy()
        fo = int(1.2 * SR)
        music[-fo:] *= np.linspace(1, 0, fo)[:, None]
        return music, f"assets/music/{mood}/{f.name}"
    return generate_music(duration, mood, seed, dip), f"generated:{mood}:{seed}"
