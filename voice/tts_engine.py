"""Синтез речи.

Основной движок — edge-tts (нейросетевые голоса Microsoft, бесплатно, без ключа, CPU не нужен):
он отдаёт точные таймкоды каждого слова, что нужно для синхронизации монтажа и субтитров.
Запасной — gTTS (таймкоды слов оцениваются по слогам).
Каждый фрагмент кэшируется.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from config import FALLBACK_VOICES, Settings
from core.utils import SR, load_json, log, read_audio, save_json, stable_hash, write_wav


@dataclass
class TTSResult:
    audio: np.ndarray            # float32 mono SR
    words: list[dict]            # [{"text", "start", "end"}] в секундах относительно начала audio
    voice: str
    engine: str


class TTSEngine:
    # голоса, которые в этом запуске не ответили — не тратим время на повторные попытки
    _dead_voices: set[str] = set()

    def __init__(self, settings: Settings):
        self.s = settings
        self.cache: Path = settings.cache_dir / "tts"

    def synth(self, text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz") -> TTSResult:
        key = stable_hash(text, voice, rate, pitch, self.s.tts_provider)
        wav, meta = self.cache / f"{key}.wav", self.cache / f"{key}.json"
        if wav.exists() and meta.exists():
            m = load_json(meta)
            return TTSResult(read_audio(wav), m["words"], m["voice"], m["engine"])

        result: TTSResult | None = None
        if self.s.tts_provider == "edge":
            voices = [voice] + [v for v in FALLBACK_VOICES if v != voice]
            voices = [v for v in voices if v not in self._dead_voices] or voices
            for v in voices:
                for attempt in range(3):
                    try:
                        result = self._edge(text, v, rate, pitch)
                        break
                    except Exception as e:  # сетевые сбои / временная блокировка
                        log.warning(f"edge-tts ({v}) попытка {attempt + 1}: {type(e).__name__}")
                        time.sleep(1.5 * (attempt + 1))
                if result:
                    if v != voice:
                        log.warning(f"Голос {voice} недоступен, использую {v}")
                    break
                self._dead_voices.add(v)
        if result is None:
            result = self._gtts(text)
        self.cache.mkdir(parents=True, exist_ok=True)
        write_wav(wav, result.audio)
        save_json(meta, {"words": result.words, "voice": result.voice, "engine": result.engine})
        return result

    # ------------------------------------------------------------------ edge-tts
    def _edge(self, text: str, voice: str, rate: str, pitch: str) -> TTSResult:
        import edge_tts

        async def run() -> tuple[bytes, list[dict]]:
            comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
            audio = bytearray()
            words: list[dict] = []
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / 1e7
                    words.append({"text": chunk["text"], "start": start, "end": start + chunk["duration"] / 1e7})
            return bytes(audio), words

        mp3, words = asyncio.run(run())
        if not mp3 or not words:
            raise RuntimeError("пустой ответ edge-tts")
        tmp = self.cache / "_tmp_edge.mp3"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(mp3)
        audio = read_audio(tmp)
        return TTSResult(audio, words, voice, "edge-tts")

    # ------------------------------------------------------------------ gTTS
    def _gtts(self, text: str) -> TTSResult:
        from gtts import gTTS

        tmp = self.cache / "_tmp_gtts.mp3"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        gTTS(text, lang="ru").save(str(tmp))
        audio = read_audio(tmp)
        log.warning("Использован запасной gTTS — таймкоды слов оценены приблизительно")
        return TTSResult(audio, estimate_word_times(text, audio), "gtts-ru", "gtts")


_VOWELS = set("аеёиоуыэюяaeiouy")


def estimate_word_times(text: str, audio: np.ndarray) -> list[dict]:
    """Оценка таймкодов слов по числу гласных внутри области речи."""
    env = np.abs(audio)
    thr = max(0.02, float(env.max()) * 0.05)
    idx = np.where(env > thr)[0]
    if len(idx) == 0:
        return []
    t0, t1 = idx[0] / SR, idx[-1] / SR
    words = re.findall(r"[\w\-]+[^\w\s]*", text)
    weights = [max(1, sum(ch.lower() in _VOWELS for ch in w)) + (0.8 if re.search(r"[,.!?;:—]$", w) else 0) for w in words]
    total = sum(weights)
    out, t = [], t0
    for w, wt in zip(words, weights):
        d = (t1 - t0) * wt / total
        out.append({"text": re.sub(r"[^\w\-]", "", w), "start": t, "end": t + d * 0.9})
        t += d
    return out
