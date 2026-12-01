"""Обработка голоса: обрезка тишины, паузы между сценами, фильтры и выравнивание громкости."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from core.utils import SR, read_audio, run, write_wav


def trim_to_words(audio: np.ndarray, words: list[dict], head: float = 0.04, tail: float = 0.16
                  ) -> tuple[np.ndarray, list[dict]]:
    """Обрезает тишину до первого и после последнего слова, сдвигая таймкоды."""
    if not words:
        return audio, words
    start = max(0.0, words[0]["start"] - head)
    end = min(len(audio) / SR, words[-1]["end"] + tail)
    seg = audio[int(start * SR): int(end * SR)].copy()
    fade = int(0.008 * SR)
    if len(seg) > 2 * fade:
        seg[:fade] *= np.linspace(0, 1, fade)
        seg[-fade:] *= np.linspace(1, 0, fade)
    return seg, [{**w, "start": w["start"] - start, "end": w["end"] - start} for w in words]


def enhance(audio: np.ndarray) -> np.ndarray:
    """Срез низа (гул), лёгкий «присутствие»-подъём и мягкая компрессия."""
    sos_hp = butter(2, 75, btype="highpass", fs=SR, output="sos")
    x = sosfilt(sos_hp, audio)
    sos_pr = butter(2, [2500, 6000], btype="bandpass", fs=SR, output="sos")
    x = x + 0.18 * sosfilt(sos_pr, x)
    # простой компрессор по огибающей
    env = np.abs(x)
    win = int(0.01 * SR)
    env = np.convolve(env, np.ones(win) / win, mode="same")
    thr = 0.18
    gain = np.where(env > thr, (thr + (env - thr) / 3.0) / np.maximum(env, 1e-6), 1.0)
    x = x * gain
    peak = np.max(np.abs(x)) + 1e-9
    return (x / peak * 0.89).astype(np.float32)


def loudnorm_file(src: Path, dst: Path, lufs: float = -16.0) -> None:
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", f"loudnorm=I={lufs}:TP=-2:LRA=9",
         "-ar", str(SR), "-ac", "1", str(dst)])


def concat_segments(segments: list[tuple[np.ndarray, float]]) -> tuple[np.ndarray, list[float]]:
    """segments: [(audio, pause_before)] → общий трек и времена начала каждого сегмента."""
    parts, starts, t = [], [], 0.0
    for audio, pause in segments:
        if pause > 0:
            parts.append(np.zeros(int(pause * SR), dtype=np.float32))
            t += pause
        starts.append(t)
        parts.append(audio.astype(np.float32))
        t += len(audio) / SR
    parts.append(np.zeros(int(0.6 * SR), dtype=np.float32))  # хвост для финального звука
    return np.concatenate(parts), starts


def load_voice(path: Path) -> np.ndarray:
    return read_audio(path)


def save_voice(path: Path, audio: np.ndarray) -> None:
    write_wav(path, audio)
