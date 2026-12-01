"""Проверка фактов.

Два уровня:
1. Механический: каждая цифра/год и цитата из факта обязаны найтись в тексте источника.
2. Смысловой (если подключён LLM): модель сверяет утверждение с фрагментом источника.

Неподтверждённые утверждения не попадают в сценарий.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from research.sources import Source

_NUM_WORDS = {
    "тысяч": 1000, "тысячи": 1000, "тысяча": 1000, "млн": 1_000_000, "миллион": 1_000_000,
    "миллиона": 1_000_000, "миллионов": 1_000_000, "млрд": 1_000_000_000, "миллиард": 1_000_000_000,
    "миллиарда": 1_000_000_000, "миллиардов": 1_000_000_000,
    "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000,
}


def extract_numbers(text: str) -> list[float]:
    """Находит числа: «10 000», «10,000», «2,5 млн», «1932». Возвращает значения."""
    nums: list[float] = []
    pattern = re.compile(
        r"(?<![\w.])(\d{1,3}(?:[ \u00a0\u202f,]\d{3})+|\d+(?:[.,]\d+)?)\s*"
        r"(тысяч[аи]?|млн|миллион(?:а|ов)?|млрд|миллиард(?:а|ов)?|thousand|million|billion)?",
        re.I,
    )
    for m in pattern.finditer(text):
        raw, mult = m.group(1), (m.group(2) or "").lower()
        if re.fullmatch(r"\d{1,3}(?:[ \u00a0\u202f,]\d{3})+", raw):
            val = float(re.sub(r"[ \u00a0\u202f,]", "", raw))
        else:
            val = float(raw.replace(",", "."))
        if mult:
            val *= _NUM_WORDS.get(mult, 1)
        nums.append(val)
    return nums


def _number_supported(value: float, source_nums: set[float]) -> bool:
    if value in source_nums:
        return True
    # допускаем округление: «почти 1000» при 986 в источнике (±3%)
    return any(abs(value - s) <= max(1.0, 0.03 * abs(s)) for s in source_nums if s)


_SMALL = {float(i) for i in range(0, 11)}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-zа-яё0-9]+", text.lower())


def quote_supported(quote: str, text: str, threshold: float = 0.7) -> bool:
    """Цитата считается найденной, если ≥70% её слов идут в источнике в одном окне."""
    q = [t for t in _tokens(quote) if len(t) > 2]
    if not q:
        return True
    if quote.lower() in text.lower():
        return True
    src = _tokens(text)
    qset = set(q)
    win = max(len(q) * 2, 12)
    best = 0.0
    for i in range(0, max(1, len(src) - win + 1), max(1, win // 3)):
        window = set(src[i : i + win])
        # совпадение по основе слова (первые 5 букв) — устойчиво к падежам
        stems = {w[:5] for w in window}
        hit = sum(1 for t in qset if t in window or t[:5] in stems)
        best = max(best, hit / len(qset))
        if best >= threshold:
            return True
    return False


@dataclass
class CheckResult:
    status: str               # verified | weak | unsupported
    problems: list[str]


class FactChecker:
    def __init__(self, sources: list[Source], llm=None):
        self.sources = {s.id: s for s in sources}
        self.llm = llm
        self.all_nums: set[float] = set()
        self.nums_by_source: dict[str, set[float]] = {}
        for s in sources:
            n = set(extract_numbers(s.text))
            self.nums_by_source[s.id] = n
            self.all_nums |= n

    def check_fact(self, fact: dict) -> CheckResult:
        problems: list[str] = []
        src = self.sources.get(fact.get("source_id", ""))
        text = src.text if src else ""
        nums_pool = self.nums_by_source.get(src.id, set()) if src else self.all_nums
        for n in extract_numbers(fact.get("text", "")):
            if n in _SMALL:
                continue
            if not _number_supported(n, nums_pool) and not _number_supported(n, self.all_nums):
                problems.append(f"число {n:g} не найдено в источниках")
        quote = fact.get("quote", "")
        if quote and text and not quote_supported(quote, text):
            problems.append("цитата не найдена в источнике")
        if not src:
            problems.append("нет ссылки на источник")
        if not problems:
            return CheckResult("verified", [])
        if len(problems) == 1 and problems[0] == "нет ссылки на источник":
            return CheckResult("weak", problems)
        return CheckResult("unsupported", problems)

    def check_narration(self, narration: str) -> list[str]:
        """Возвращает проблемы с числами в готовом тексте озвучки."""
        problems = []
        for n in extract_numbers(narration):
            if n in _SMALL:
                continue
            if not _number_supported(n, self.all_nums):
                problems.append(f"в тексте есть число {n:g}, которого нет в источниках")
        return problems

    def llm_verify(self, facts: list[dict]) -> list[dict]:
        """Смысловая проверка через LLM (если доступен). Помечает спорные факты."""
        if not self.llm or not getattr(self.llm, "available", False) or not facts:
            return facts
        blocks = []
        for i, f in enumerate(facts):
            src = self.sources.get(f.get("source_id", ""))
            excerpt = _excerpt_around(src.text, f.get("quote") or f.get("text", "")) if src else ""
            blocks.append(f"#{i}\nУТВЕРЖДЕНИЕ: {f['text']}\nФРАГМЕНТ ИСТОЧНИКА: {excerpt}")
        system = ("Ты строгий фактчекер. Для каждого утверждения реши, подтверждает ли его фрагмент источника. "
                  "Отвечай JSON: {\"results\": [{\"i\": номер, \"verdict\": \"supported|partly|unsupported\", "
                  "\"note\": \"коротко\"}]}")
        try:
            res = self.llm.complete_json(system, "\n\n".join(blocks), temperature=0.0)
            for r in res.get("results", []):
                i = int(r.get("i", -1))
                if 0 <= i < len(facts):
                    facts[i]["llm_verdict"] = r.get("verdict")
                    facts[i]["llm_note"] = r.get("note", "")
                    if r.get("verdict") == "unsupported":
                        facts[i]["status"] = "unsupported"
                    elif r.get("verdict") == "partly" and facts[i].get("status") == "verified":
                        facts[i]["status"] = "weak"
        except Exception as e:  # проверка LLM не должна ронять конвейер
            facts.append({"text": f"[LLM-проверка не выполнена: {e}]", "status": "note"})
        return facts


def _excerpt_around(text: str, query: str, width: int = 700) -> str:
    toks = [t for t in _tokens(query) if len(t) > 3]
    low = text.lower()
    best, best_pos = 0, 0
    for t in toks:
        pos = low.find(t[:6])
        if pos >= 0:
            score = sum(1 for u in toks if u[:6] in low[max(0, pos - width): pos + width])
            if score > best:
                best, best_pos = score, pos
    start = max(0, best_pos - width // 2)
    return text[start : start + width]
