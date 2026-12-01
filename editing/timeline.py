"""Монтажный план (timeline.json): планы, субтитры, мемы, акценты, звуковые события и музыка.

Всё привязано к реальным таймкодам озвучки — сначала голос, потом монтаж.
"""
from __future__ import annotations

from editing.subtitles import build_chunks
from editing.transitions import duration as tr_duration
from voice.audio_timing import find_word_time

TRANSITION_SFX = {
    "flash": "flash", "whip": "whoosh", "motion_blur": "whoosh", "directional_blur": "transition",
    "speed": "whoosh", "zoom": "transition", "glitch": "glitch", "mask": "transition",
}
PRIORITY = {"impact": 5, "cinematic_hit": 5, "bass_hit": 5, "riser": 4, "glitch": 3, "comedic": 4,
            "comedic_down": 4, "success": 4, "pop": 3, "flash": 3, "whoosh": 2, "transition": 2, "click": 1}


def build_timeline(scenes: list[dict], shots: list[dict], memes: list[dict], mood: str, total: float,
                   max_sub_chars: int = 18) -> dict:
    # ---------------- субтитры
    subs: list[dict] = []
    for sc in scenes:
        for c in build_chunks(sc["words"], max_chars=max_sub_chars, emphasis=set(sc.get("emphasis") or [])):
            c["id"] = len(subs)
            subs.append(c)
    for i in range(len(subs) - 1):  # без «дыр» внутри фразы и без наложений
        subs[i]["end"] = min(subs[i]["end"], subs[i + 1]["start"])

    # ---------------- панч-ины на ключевых словах
    for sh in shots:
        sh["punches"] = []
    for sc in scenes:
        for e in sc.get("emphasis") or []:
            t = find_word_time(sc["words"], e)
            if t is None:
                continue
            for sh in shots:
                if sh["start"] + 0.35 <= t < sh["end"] - 0.2 and not sh["punches"]:
                    sh["punches"].append(round(t - sh["start"], 3))

    # ---------------- акценты
    accents: list[dict] = []
    for sc in scenes:
        a = sc.get("accent")
        if not a:
            continue
        t = find_word_time(sc["words"], a.get("trigger", ""), default=sc["start"] + 0.2)
        dur = 1.5
        if any(m["start"] - 1.6 < t < m["end"] for m in memes):
            continue  # не перегружаем кадр: мем важнее
        kind = a.get("type", "text_pop")
        shot = next((s for s in shots if s["start"] <= t < s["end"]), None)
        if kind in ("arrow", "highlight") and (shot is None or shot.get("kind") != "image"):
            kind = "text_pop"
        accents.append({"type": kind, "text": str(a.get("text", "")).upper()[:28], "start": round(t, 3),
                        "end": round(min(total, t + dur), 3), "scene_id": sc["id"]})

    # ---------------- звук
    sfx: list[dict] = [{"type": "cinematic_hit" if mood in ("epic", "mystery", "tense") else "bass_hit",
                        "time": 0.0, "reason": "крючок"}]
    for i, sh in enumerate(shots[1:], 1):
        tr = sh.get("transition_in", "cut")
        if tr in TRANSITION_SFX:
            sfx.append({"type": TRANSITION_SFX[tr], "time": max(0.0, sh["start"] - tr_duration(tr) / 2),
                        "reason": f"переход {tr}", "pan": 0.3 if i % 2 else -0.3})
        elif shots[i - 1]["scene_id"] != sh["scene_id"] and i % 3 == 0:
            sfx.append({"type": "click", "time": sh["start"], "reason": "смена сцены", "gain_db": -3})
        if sh.get("kind") == "card":
            sfx.append({"type": "impact", "time": sh["start"] + 0.02, "reason": "карточка"})
        for pt in sh.get("punches", []):
            sfx.append({"type": "pop" if mood == "comedic" else "click", "time": sh["start"] + pt,
                        "reason": "ключевое слово", "gain_db": -4})
    for a in accents:
        sfx.append({"type": "pop", "time": a["start"], "reason": f"акцент {a['text']}"})
    for m in memes:
        sfx.append({"type": m["sfx"], "time": m["start"], "reason": f"мем {m['category']}"})
    twist = next((sc for sc in scenes if sc["role"] == "twist"), None)
    dip = None
    if twist:
        sfx.append({"type": "riser", "time": twist["start"], "align": "end", "reason": "подводка к повороту"})
        sfx.append({"type": "impact", "time": twist["start"], "reason": "поворот"})
        dip = [max(0.0, twist["start"] - 1.6), twist["start"]]
    last = scenes[-1]
    sfx.append({"type": "cinematic_hit", "time": max(0.0, last["end"] - 0.05), "reason": "финал", "gain_db": -3})

    sfx.sort(key=lambda e: e["time"])
    kept: list[dict] = []
    for ev in sfx:  # не допускаем «каши» из звуков
        if kept and ev["time"] - kept[-1]["time"] < 0.22 and ev.get("align") != "end":
            if PRIORITY.get(ev["type"], 1) > PRIORITY.get(kept[-1]["type"], 1):
                kept[-1] = ev
            continue
        kept.append(ev)

    return {
        "duration": round(total, 3), "mood": mood, "shots": shots, "subtitles": subs, "memes": memes,
        "accents": accents, "sfx": kept, "music": {"mood": mood, "dip": dip},
        "light_leaks": [[0.0, 0.6], [max(0.0, total - 1.6), total]],
    }
