"""Процедурная библиотека звуковых эффектов.

Все звуки синтезируются кодом (оригинальные, без лицензионных ограничений) и кэшируются
в assets/sounds/generated/. Свои звуки можно положить в assets/sounds/<тип>/*.wav — они
будут использоваться вместо синтезированных.
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from core.utils import SR, read_audio, write_wav

SFX_TYPES = ["whoosh", "pop", "impact", "click", "riser", "bass_hit", "transition", "glitch",
             "comedic", "comedic_down", "ambient", "cinematic_hit", "success", "flash"]


def _env(n: int, attack: float, decay_pow: float = 2.0) -> np.ndarray:
    a = max(1, int(attack * SR))
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, a)
    tail = np.linspace(1, 0, n - a) ** decay_pow
    e[a:] = tail
    return e


def _bandnoise(n: int, lo: float, hi: float, rng) -> np.ndarray:
    sos = butter(2, [lo, hi], btype="bandpass", fs=SR, output="sos")
    return sosfilt(sos, rng.standard_normal(n))


def _sweep_noise(n: int, f0: float, f1: float, rng, steps: int = 24) -> np.ndarray:
    """Шум с плавающей полосой — основа «вжуха»."""
    noise = rng.standard_normal(n)
    out = np.zeros(n)
    seg = n // steps
    for i in range(steps):
        f = f0 * (f1 / f0) ** (i / (steps - 1))
        sos = butter(2, [max(60, f * 0.6), min(SR / 2 - 100, f * 1.6)], btype="bandpass", fs=SR, output="sos")
        a, b = i * seg, n if i == steps - 1 else (i + 1) * seg
        pad = min(a, 2048)
        out[a:b] = sosfilt(sos, noise[a - pad:b])[pad:]
    return out


def _reverb(x: np.ndarray, length: float = 0.9, mix: float = 0.25, rng=None) -> np.ndarray:
    rng = rng or np.random.default_rng(1)
    n = int(length * SR)
    ir = rng.standard_normal(n) * np.exp(-np.linspace(0, 6, n))
    ir = sosfilt(butter(1, 3500, fs=SR, output="sos"), ir)
    wet = np.convolve(x, ir)
    wet = np.pad(wet, (0, max(0, len(x) + n - len(wet))))[: len(x) + n]
    wet /= np.max(np.abs(wet)) + 1e-9
    dry = np.concatenate([x, np.zeros(n)])
    return dry * (1 - mix) + wet * mix * np.max(np.abs(x))


def synth(kind: str, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = lambda d: np.arange(int(d * SR)) / SR  # noqa: E731
    if kind in ("whoosh", "transition"):
        d = 0.45 if kind == "whoosh" else 0.3
        n = int(d * SR)
        x = _sweep_noise(n, 400, 5000, rng) if rng.random() < 0.5 else _sweep_noise(n, 3500, 500, rng)
        env = np.sin(np.linspace(0, np.pi, n)) ** 1.5
        x = x * env
    elif kind == "pop":
        tt = t(0.12)
        f = 900 * np.exp(-tt * 25) + 300
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(tt), 0.002, 3)
    elif kind == "click":
        tt = t(0.05)
        x = (_bandnoise(len(tt), 2000, 8000, rng) + 0.5 * np.sin(2 * np.pi * 1800 * tt)) * _env(len(tt), 0.001, 6)
    elif kind in ("impact", "cinematic_hit", "flash"):
        d = 1.2 if kind == "cinematic_hit" else 0.6
        tt = t(d)
        f = 110 * np.exp(-tt * 6) + 38
        body = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(tt), 0.003, 2.5)
        crack = _bandnoise(len(tt), 800, 6000, rng) * _env(len(tt), 0.001, 12) * 0.6
        x = body + crack
        if kind == "cinematic_hit":
            x = _reverb(x, 1.6, 0.4, rng)
        if kind == "flash":
            x = 0.5 * x + 0.5 * _sweep_noise(len(x), 6000, 1500, rng) * _env(len(x), 0.002, 4)
    elif kind == "bass_hit":
        tt = t(0.9)
        f = 70 * np.exp(-tt * 4) + 35
        x = np.tanh(2.2 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * _env(len(tt), 0.004, 2)
    elif kind == "riser":
        tt = t(1.6)
        n = len(tt)
        x = _sweep_noise(n, 300, 7000, rng) * np.linspace(0, 1, n) ** 2
        f = 200 * (6 ** (tt / tt[-1]))
        x = x + 0.35 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.linspace(0, 1, n) ** 3
        x[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
    elif kind == "glitch":
        n = int(0.35 * SR)
        x = np.zeros(n)
        pos = 0
        while pos < n:
            L = rng.integers(int(0.01 * SR), int(0.05 * SR))
            if rng.random() < 0.5:
                seg = np.sign(np.sin(2 * np.pi * rng.uniform(200, 1500) * np.arange(L) / SR))
            else:
                seg = np.round(rng.standard_normal(L) * 3) / 3
            x[pos:pos + L] = seg[: n - pos] * rng.uniform(0.3, 1.0)
            pos += L
        x = sosfilt(butter(2, 7000, fs=SR, output="sos"), x)
    elif kind in ("comedic", "comedic_down"):
        tt = t(0.55)
        up = kind == "comedic"
        f = (350 + 500 * (tt / tt[-1])) if up else (700 - 450 * (tt / tt[-1]))
        f = f * (1 + 0.04 * np.sin(2 * np.pi * 14 * tt))  # «пружинка»
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(tt), 0.01, 1.2)
        x = x + 0.25 * np.sin(2 * np.pi * 2 * np.cumsum(f) / SR) * _env(len(tt), 0.01, 1.5)
    elif kind == "success":
        x = np.zeros(int(0.7 * SR))
        for i, fr in enumerate([523.25, 659.25, 783.99]):
            tt = t(0.4)
            tone = np.sin(2 * np.pi * fr * tt) * _env(len(tt), 0.005, 2) * 0.6
            a = int(i * 0.08 * SR)
            x[a:a + len(tt)] += tone[: len(x) - a]
    elif kind == "ambient":
        n = int(4.0 * SR)
        x = _bandnoise(n, 150, 900, rng) * 0.4
        x *= np.sin(np.linspace(0, np.pi, n))
    else:
        raise ValueError(f"неизвестный звук {kind}")
    x = np.asarray(x, dtype=np.float64)
    return (x / (np.max(np.abs(x)) + 1e-9) * 0.9).astype(np.float32)


class SoundLibrary:
    def __init__(self, assets_dir: Path):
        self.user_dir = assets_dir / "sounds"
        self.gen_dir = assets_dir / "sounds" / "generated"

    def get(self, kind: str, variant: int = 0) -> np.ndarray:
        user = sorted((self.user_dir / kind).glob("*.wav")) + sorted((self.user_dir / kind).glob("*.mp3")) \
            if (self.user_dir / kind).exists() else []
        if user:
            return read_audio(random.Random(variant).choice(user))
        path = self.gen_dir / f"{kind}_{variant % 3}.wav"
        if not path.exists():
            write_wav(path, synth(kind, seed=variant % 3 + 11))
        return read_audio(path)
