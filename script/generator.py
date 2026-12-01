"""Генератор сценариев.

Режимы:
- LLM (Gemini / OpenAI-совместимый) — основной, пишет живую историю по проверенным фактам;
- импорт готового сценария (--script file.json) — сценарий всё равно проходит все проверки;
- офлайн-запасной — собирает простой сценарий из фактов без LLM (качество ниже).

Формат сценария (script.json):
{
  "title": "...", "mood": "comedic|epic|mystery|tense|curious",
  "scenes": [
    {"role": "hook|setup|detail|escalation|twist|punchline|ending",
     "narration": "текст диктора",
     "emphasis": ["ключевые", "слова"],
     "visual": {"type": "photo|map|text_card|number_card", "queries": ["english query"],
                "card_text": "для карточек", "card_sub": "подпись"},
     "camera": "quick_zoom|zoom_in|zoom_out|pan_left|pan_right|tilt|parallax|focus_shift|smooth_zoom",
     "transition_in": "flash|whip|zoom|glitch|mask|cut|motion_blur|directional_blur",
     "meme": {"category": "fail", "trigger": "слово", "reason": "почему здесь"} | null,
     "accent": {"type": "text_pop|arrow|highlight", "text": "10 000 ПАТРОНОВ", "trigger": "слово"} | null,
     "fact_ids": [0, 2]}
  ]
}
"""
from __future__ import annotations

import re

from core.utils import log
from script.hook_engine import check_ending, check_hook, hook_score
from script.humor_engine import MEME_CATEGORIES, suggest_category, validate_memes

ROLES = ["hook", "setup", "detail", "escalation", "twist", "punchline", "ending"]
CAMERAS = ["quick_zoom", "zoom_in", "zoom_out", "smooth_zoom", "pan_left", "pan_right", "tilt",
           "parallax", "focus_shift", "shake"]
TRANSITIONS = ["cut", "flash", "whip", "zoom", "glitch", "mask", "motion_blur", "directional_blur", "speed"]
MOODS = ["comedic", "epic", "mystery", "tense", "curious"]

STYLE_GUIDE = """
СТИЛЬ (общие принципы динамичных научно-познавательных Shorts; сценарий полностью оригинальный):
- Первые 1–2 предложения — крючок: неожиданный факт, парадокс, вопрос или сравнение. Без приветствий,
  без «в этом видео», без представления канала.
- Разговорная живая речь, как будто рассказываешь другу. Короткие фразы. Ирония и самоирония уместны.
- Каждые 3–5 секунд — новая деталь, цифра или поворот. Не список фактов, а история с нарастанием.
- Сравнения, которые легко представить. Конкретика: имена, даты, числа — только из проверенных фактов.
- Ближе к концу — поворот или неожиданный вывод. Финал — ироничная развязка или последний сильный факт.
- Никаких призывов подписаться/лайкнуть.
- Числа пиши цифрами (1932, 10 000), чтобы диктор читал их правильно.
- Мемы: только там, где они реально усиливают момент (глупое решение, огромная цифра, провал, абсурд).
  Не больше одного мема на 9–10 секунд. Для каждого мема укажи причину.
"""

SCHEMA_HINT = """
Верни JSON строго такого вида:
{"title": "короткое название", "mood": "comedic|epic|mystery|tense|curious",
 "scenes": [{"role": "hook|setup|detail|escalation|twist|punchline|ending",
   "narration": "текст", "emphasis": ["1-2 ключевых слова из narration"],
   "visual": {"type": "photo|map|text_card|number_card",
              "queries": ["2-3 поисковых запроса НА АНГЛИЙСКОМ для Wikimedia Commons, конкретные"],
              "card_text": "крупный текст для карточек", "card_sub": "подпись"},
   "camera": "%s", "transition_in": "%s",
   "meme": null или {"category": "%s", "trigger": "слово из narration", "reason": "почему"},
   "accent": null или {"type": "text_pop|arrow|highlight", "text": "КОРОТКО", "trigger": "слово из narration"},
   "fact_ids": [номера использованных фактов]}]}
""" % ("|".join(CAMERAS), "|".join(TRANSITIONS), "|".join(MEME_CATEGORIES))


def words_per_second() -> float:
    return 2.55  # средний темп русской разговорной озвучки edge-tts при rate +6%


class ScriptGenerator:
    def __init__(self, llm=None):
        self.llm = llm

    # ------------------------------------------------------------------ LLM
    def generate(self, topic: str, facts: list[dict], duration: int, angle: str = "") -> dict:
        if self.llm is not None and self.llm.available:
            return self._generate_llm(topic, facts, duration, angle)
        log.warning("LLM не подключён — использую офлайн-генератор (качество ниже). См. .env.example")
        return self.offline(topic, facts, duration)

    def _generate_llm(self, topic: str, facts: list[dict], duration: int, angle: str) -> dict:
        target_words = int(duration * words_per_second())
        fact_lines = "\n".join(f"[{i}] {f['text']}" for i, f in enumerate(facts) if f.get("status") != "unsupported")
        system = ("Ты — сценарист и режиссёр вирусных познавательно-развлекательных YouTube Shorts на русском языке. "
                  "Пишешь оригинальные истории, опираясь только на проверенные факты." + STYLE_GUIDE)
        user = (f"ТЕМА: {topic}\nУГОЛ ПОДАЧИ: {angle or 'выбери сам самый интересный'}\n"
                f"ДЛИТЕЛЬНОСТЬ: ~{duration} c, это примерно {target_words} слов озвучки (±10%).\n"
                f"СЦЕН: 8–12, каждая 1–3 предложения.\n\nПРОВЕРЕННЫЕ ФАКТЫ (используй только их, "
                f"не добавляй новых цифр, имён и дат):\n{fact_lines}\n\n{SCHEMA_HINT}")
        best, best_score = None, -1e9
        for attempt in range(2):
            data = self.llm.complete_json(system, user + ("" if attempt == 0 else "\nСделай крючок сильнее."),
                                          temperature=0.9 if attempt == 0 else 1.0)
            script = normalize_script(data, topic)
            problems = validate_script(script, duration)
            score = hook_score(script["scenes"][0]["narration"]) - len(problems)
            if score > best_score:
                best, best_score = script, score
            if not problems:
                break
            user += "\nИСПРАВЬ ПРОБЛЕМЫ ПРОШЛОЙ ВЕРСИИ:\n- " + "\n- ".join(problems)
        return best

    def revise_for_facts(self, script: dict, problems: list[str], facts: list[dict]) -> dict:
        """Просит LLM убрать непроверенные числа/утверждения."""
        if not (self.llm and self.llm.available):
            return script
        import json
        fact_lines = "\n".join(f"[{i}] {f['text']}" for i, f in enumerate(facts))
        system = "Ты редактор-фактчекер. Исправь сценарий: убери или замени всё, что не подтверждается фактами. " \
                 "Сохрани стиль, структуру и JSON-формат."
        user = f"ПРОБЛЕМЫ:\n- " + "\n- ".join(problems) + f"\n\nФАКТЫ:\n{fact_lines}\n\nСЦЕНАРИЙ:\n" \
               + json.dumps(script, ensure_ascii=False)
        return normalize_script(self.llm.complete_json(system, user, temperature=0.3), script.get("topic", ""))

    # ------------------------------------------------------------------ офлайн
    def offline(self, topic: str, facts: list[dict], duration: int) -> dict:
        good = [f for f in facts if f.get("status") in ("verified", "weak")] or facts
        target_words = int(duration * words_per_second())
        scenes: list[dict] = []
        if good:
            first = good[0]["text"]
            scenes.append({"role": "hook", "narration": f"{topic.rstrip('?')}? Ответ удивляет сильнее, чем кажется.",
                           "visual": {"type": "photo", "queries": [topic]}, "camera": "quick_zoom",
                           "transition_in": "cut"})
        words = sum(len(s["narration"].split()) for s in scenes)
        roles = ["setup", "detail", "escalation", "detail", "twist", "detail", "punchline"]
        for i, f in enumerate(good):
            if words >= target_words:
                break
            role = roles[min(i, len(roles) - 1)]
            text = f["text"]
            cat = suggest_category(text)
            meme = {"category": cat, "trigger": text.split()[min(3, len(text.split()) - 1)],
                    "reason": "автоподбор по ключевым словам"} if cat and i % 3 == 1 else None
            scenes.append({"role": role, "narration": text, "visual": {"type": "photo", "queries": f.get("queries") or [topic]},
                           "camera": CAMERAS[i % len(CAMERAS)], "transition_in": TRANSITIONS[(i + 1) % len(TRANSITIONS)],
                           "meme": meme, "fact_ids": [i]})
            words += len(text.split())
        scenes.append({"role": "ending", "narration": "Вот так история, которая звучит как шутка, оказалась правдой.",
                       "visual": {"type": "text_card", "card_text": "ЭТО ПРАВДА", "queries": []},
                       "camera": "smooth_zoom", "transition_in": "flash"})
        return normalize_script({"title": topic, "mood": "curious", "scenes": scenes}, topic)


# ---------------------------------------------------------------------- нормализация и проверки
def normalize_script(data: dict, topic: str) -> dict:
    scenes_in = data.get("scenes") or []
    scenes = []
    for i, s in enumerate(scenes_in):
        narration = re.sub(r"\s+", " ", str(s.get("narration", ""))).strip()
        if not narration:
            continue
        role = s.get("role") if s.get("role") in ROLES else ("hook" if i == 0 else "detail")
        visual = s.get("visual") or {}
        vtype = visual.get("type") if visual.get("type") in ("photo", "map", "text_card", "number_card", "video") else "photo"
        queries = [q for q in (visual.get("queries") or []) if isinstance(q, str) and q.strip()][:4]
        meme = s.get("meme")
        if isinstance(meme, dict) and meme.get("category") in MEME_CATEGORIES:
            meme = {"category": meme["category"], "trigger": str(meme.get("trigger", "")),
                    "reason": str(meme.get("reason", "")), "caption": meme.get("caption")}
        else:
            meme = None
        accent = s.get("accent") if isinstance(s.get("accent"), dict) and s["accent"].get("text") else None
        scenes.append({
            "id": len(scenes) + 1,
            "role": role,
            "narration": narration,
            "emphasis": [e for e in (s.get("emphasis") or []) if isinstance(e, str)][:3],
            "visual": {"type": vtype, "queries": queries, "card_text": visual.get("card_text", ""),
                       "card_sub": visual.get("card_sub", ""), "files": visual.get("files", [])},
            "camera": s.get("camera") if s.get("camera") in CAMERAS else None,
            "transition_in": s.get("transition_in") if s.get("transition_in") in TRANSITIONS else None,
            "meme": meme,
            "accent": accent,
            "fact_ids": s.get("fact_ids") or [],
            "voice": s.get("voice") or {},
        })
    if scenes:
        scenes[0]["role"] = "hook"
        if scenes[-1]["role"] not in ("ending", "punchline"):
            scenes[-1]["role"] = "ending"
    mood = data.get("mood") if data.get("mood") in MOODS else "curious"
    return {"title": data.get("title") or topic, "topic": topic, "mood": mood, "scenes": scenes,
            "description": data.get("description", ""), "hashtags": data.get("hashtags", [])}


def validate_script(script: dict, duration: int) -> list[str]:
    problems: list[str] = []
    scenes = script["scenes"]
    if len(scenes) < 5:
        problems.append("слишком мало сцен (нужно 8–12)")
        return problems
    problems += check_hook(scenes[0]["narration"])
    problems += check_ending(scenes[-1]["narration"])
    words = sum(len(s["narration"].split()) for s in scenes)
    est = words / words_per_second()
    if est < duration * 0.75:
        problems.append(f"текст короткий: ~{est:.0f} c вместо {duration} c")
    if est > duration * 1.25:
        problems.append(f"текст длинный: ~{est:.0f} c вместо {duration} c")
    problems += validate_memes(scenes, est)
    if not any(s["role"] == "twist" for s in scenes):
        problems.append("нет сцены-поворота (role=twist)")
    return problems


def script_to_text(script: dict) -> str:
    lines = [f"# {script['title']}", f"Настроение: {script['mood']}", ""]
    for s in script["scenes"]:
        lines.append(f"[{s['id']:02d}] ({s['role']}) {s['narration']}")
        v = s["visual"]
        lines.append(f"      визуал: {v['type']} {', '.join(v['queries']) or v.get('card_text', '')}")
        if s.get("meme"):
            lines.append(f"      мем: {s['meme']['category']} на «{s['meme']['trigger']}» — {s['meme']['reason']}")
        if s.get("accent"):
            lines.append(f"      акцент: {s['accent']['type']} «{s['accent']['text']}»")
    return "\n".join(lines) + "\n"
