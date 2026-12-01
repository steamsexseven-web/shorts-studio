"""Правила юмора: мем появляется только с причиной, в нужный момент и не чаще разумного."""
from __future__ import annotations

MEME_CATEGORIES = {
    "surprise": "удивление", "disbelief": "недоверие", "disappointment": "разочарование",
    "laugh": "смех", "awkward": "неловкость", "absurd": "абсурд", "unexpected": "неожиданность",
    "irony": "ирония", "fail": "провал", "success": "успех",
}

# Подсказки: какие ситуации к каким реакциям подходят (используется в промпте и офлайн-режиме).
SITUATIONS = {
    "fail": ["провал", "проиграл", "неудач", "ошибк", "не получилось", "отступ", "сбежал", "промах"],
    "surprise": ["миллион", "миллиард", "огромн", "тысяч", "рекорд", "крупнейш"],
    "absurd": ["абсурд", "войн", "объявил", "официально", "серьёзно"],
    "disbelief": ["утверждал", "заявил", "якобы", "оказалось", "на самом деле"],
    "irony": ["гениальн", "блестящ", "отличн", "идеальн", "медал"],
    "unexpected": ["внезапно", "вдруг", "неожиданно", "поворот"],
    "success": ["победил", "выиграл", "получилось", "удалось", "победа"],
    "awkward": ["неловк", "стыд", "пришлось признать", "отчёт"],
    "disappointment": ["зря", "напрасно", "бесполезн", "не помог"],
    "laugh": ["смешн", "шутк", "смеял"],
}


def suggest_category(text: str) -> str | None:
    low = text.lower()
    best, best_hits = None, 0
    for cat, keys in SITUATIONS.items():
        hits = sum(1 for k in keys if k in low)
        if hits > best_hits:
            best, best_hits = cat, hits
    return best


def validate_memes(scenes: list[dict], duration_hint: float) -> list[str]:
    problems = []
    memes = [(i, s["meme"]) for i, s in enumerate(scenes) if s.get("meme")]
    max_memes = max(2, int(duration_hint // 9))
    if len(memes) > max_memes:
        problems.append(f"слишком много мемов ({len(memes)}), максимум {max_memes}")
    for i, m in memes:
        if m.get("category") not in MEME_CATEGORIES:
            problems.append(f"сцена {i + 1}: неизвестная категория мема {m.get('category')}")
        if not m.get("reason"):
            problems.append(f"сцена {i + 1}: у мема нет причины появления")
        trig = (m.get("trigger") or "").lower()
        if trig and trig not in scenes[i].get("narration", "").lower():
            problems.append(f"сцена {i + 1}: слово-триггер «{trig}» не найдено в тексте")
    for (i, _), (j, _) in zip(memes, memes[1:]):
        if j - i < 2:
            problems.append(f"мемы в сценах {i + 1} и {j + 1} слишком близко")
    return problems
