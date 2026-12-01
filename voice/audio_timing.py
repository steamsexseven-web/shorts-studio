"""Таймкоды слов: сопоставление слов из TTS со словами сценария и разбиение на фрагменты."""
from __future__ import annotations

import re


def _norm(w: str) -> str:
    return re.sub(r"[^\wё]", "", w.lower()).replace("ё", "е")


def align_words(script_text: str, tts_words: list[dict]) -> list[dict]:
    """Привязывает пунктуацию и исходное написание к словам с таймкодами.

    edge-tts возвращает слова без знаков препинания; нам они нужны для разбиения субтитров
    и пауз. Сопоставление идёт последовательно с запасом на пропуски.
    """
    tokens = re.findall(r"\S+", script_text)
    out: list[dict] = []
    ti = 0
    for w in tts_words:
        target = _norm(w["text"])
        if not target:
            continue
        found = None
        for j in range(ti, min(ti + 6, len(tokens))):
            nt = _norm(tokens[j])
            if not nt:
                continue
            if nt.startswith(target[:4]) or target.startswith(nt[:4]):
                found = j
                break
        if found is None:
            out.append({"text": w["text"], "start": w["start"], "end": w["end"], "punct": ""})
            continue
        tok = tokens[found]
        # числа вида «10 000» TTS может вернуть одним словом — склеиваем токены
        if re.fullmatch(r"\d+", _norm(tok)) and found + 1 < len(tokens) and re.fullmatch(r"\d{3}\W*", tokens[found + 1]) \
                and len(target) > len(_norm(tok)):
            tok = tok + "\u00a0" + tokens[found + 1]
            found += 1
        punct = re.sub(r"^.*?([^\w\s]*)$", r"\1", tok)
        clean = re.sub(r"^[^\w]+", "", tok)
        clean = re.sub(r"[^\w\u00a0%]+$", "", clean)
        out.append({"text": clean or w["text"], "start": w["start"], "end": w["end"], "punct": punct})
        ti = found + 1
    return out


def shift(words: list[dict], offset: float) -> list[dict]:
    return [{**w, "start": round(w["start"] + offset, 3), "end": round(w["end"] + offset, 3)} for w in words]


def find_word_time(words: list[dict], trigger: str, default: float | None = None) -> float | None:
    """Время начала первого слова, совпадающего с триггером (учёт падежей по основе)."""
    if not trigger:
        return default
    trig_tokens = [_norm(t) for t in trigger.split() if _norm(t)]
    if not trig_tokens:
        return default
    first = trig_tokens[0]
    for w in words:
        n = _norm(w["text"])
        if n == first:
            return w["start"]
    for w in words:  # совпадение по общей основе (падежи, формы глагола)
        n = _norm(w["text"])
        common = 0
        for a, b in zip(n, first):
            if a != b:
                break
            common += 1
        if common >= max(4, int(min(len(n), len(first)) * 0.6)):
            return w["start"]
    return default
