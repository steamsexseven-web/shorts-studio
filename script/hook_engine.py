"""Правила для первых 3 секунд: никаких приветствий, сразу крючок."""
from __future__ import annotations

import re

BANNED_OPENERS = [
    "привет", "всем привет", "здравствуйте", "добро пожаловать", "в этом видео", "сегодня мы",
    "сегодня я", "сегодня поговорим", "дорогие зрители", "подпишись", "подписывайтесь", "ставьте лайк",
]
HOOK_TYPES = ["факт", "вопрос", "парадокс", "событие", "сравнение"]


def check_hook(text: str, max_words: int = 18) -> list[str]:
    problems = []
    low = text.lower().strip()
    for b in BANNED_OPENERS:
        if low.startswith(b) or f" {b}" in low[:60]:
            problems.append(f"крючок содержит приветствие/шаблон: «{b}»")
    words = re.findall(r"\w+", text)
    if len(words) > max_words:
        problems.append(f"крючок слишком длинный ({len(words)} слов, нужно ≤ {max_words})")
    if len(words) < 4:
        problems.append("крючок слишком короткий")
    return problems


def check_ending(text: str) -> list[str]:
    low = text.lower()
    return [f"финал содержит призыв «{b}»" for b in ("подпишись", "подписывайтесь", "ставьте лайк", "пишите в комментариях")
            if b in low]


def hook_score(text: str) -> float:
    """Грубая оценка силы крючка: вопрос, число, контраст, обращение «представь»."""
    low = text.lower()
    score = 0.0
    if "?" in text:
        score += 1
    if re.search(r"\d", text):
        score += 1
    if any(w in low for w in ("но ", "однако", "хотя", "вместо", "проиграл", "никто не")):
        score += 1
    if any(w in low for w in ("представь", "знаешь", "что если", "как ")):
        score += 0.5
    score -= 0.5 * len(check_hook(text))
    return score
