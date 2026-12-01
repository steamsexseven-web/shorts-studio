"""Расписание мемов: точный момент (по слову-триггеру), длительность, звук и проверка частоты."""
from __future__ import annotations

import random

from memes.reaction_library import REACTIONS
from script.humor_engine import suggest_category
from voice.audio_timing import find_word_time

MIN_GAP = 5.5        # секунд между мемами
NO_MEME_START = 1.8  # не перебиваем крючок


def schedule_memes(scenes: list[dict], total: float, seed: int = 3) -> list[dict]:
    rng = random.Random(seed)
    out: list[dict] = []
    max_count = max(2, int(total // 9))
    for sc in scenes:
        m = sc.get("meme")
        if not m:
            continue
        cat = m["category"] if m["category"] in REACTIONS else (suggest_category(sc["narration"]) or "surprise")
        t = find_word_time(sc["words"], m.get("trigger", ""), default=None)
        if t is None:  # триггер не найден — ставим на последнюю треть сцены
            t = sc["start"] + (sc["end"] - sc["start"]) * 0.6
        t = max(t, NO_MEME_START)
        spec = REACTIONS[cat]
        dur = min(spec["duration"], max(0.9, total - t - 0.3))
        if out and t - out[-1]["start"] < MIN_GAP:
            continue
        if len(out) >= max_count:
            break
        caption = m.get("caption") or rng.choice(spec["captions"])
        out.append({
            "scene_id": sc["id"], "category": cat, "caption": caption, "start": round(t, 3),
            "end": round(t + dur, 3), "anim": spec["anim"], "sfx": spec["sfx"],
            "position": rng.choice(["upper_right", "upper_left"]),
            "reason": m.get("reason", ""), "trigger": m.get("trigger", ""),
            "exit": "pop_out",
        })
    return out
