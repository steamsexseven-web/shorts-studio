"""Раскадровка: превращает сцены с таймкодами в планы (shots) с материалами, камерой и переходами.

Правила:
- смена плана каждые ~2–3 c (сцена длиннее — несколько планов);
- границы планов только на границах слов;
- одна картинка не держится на экране дольше ~3.5 c и не повторяется без смены кадрирования;
- камера и переход выбираются по смыслу сцены и не повторяются подряд.
"""
from __future__ import annotations

import math
import random

ROLE_TRANSITION = {
    "hook": "cut", "setup": "whip", "detail": "cut", "escalation": "zoom",
    "twist": "glitch", "punchline": "flash", "ending": "mask",
}
ROLE_CAMERA = {
    "hook": "quick_zoom", "setup": "pan_right", "detail": "zoom_in", "escalation": "zoom_in",
    "twist": "focus_shift", "punchline": "quick_zoom", "ending": "zoom_out",
}
CAMERA_POOL = ["zoom_in", "zoom_out", "smooth_zoom", "pan_left", "pan_right", "tilt", "parallax", "quick_zoom"]
INNER_TRANSITIONS = ["cut", "cut", "zoom", "cut", "whip", "cut", "directional_blur", "cut", "motion_blur", "speed"]

TARGET_SHOT = 2.6
MAX_SHOT = 3.6


def split_scene(start: float, end: float, words: list[dict]) -> list[tuple[float, float]]:
    dur = end - start
    n = max(1, min(4, math.ceil(dur / TARGET_SHOT - 0.15)))
    if dur / n > MAX_SHOT:
        n = min(5, math.ceil(dur / MAX_SHOT))
    if n == 1 or not words:
        return [(start, end)]
    cuts = []
    for k in range(1, n):
        ideal = start + dur * k / n
        best = min(words, key=lambda w: abs(w["start"] - ideal))
        t = best["start"] - 0.03
        if start + 0.9 < t < end - 0.9 and all(abs(t - c) > 0.9 for c in cuts):
            cuts.append(t)
    bounds = [start] + sorted(cuts) + [end]
    return list(zip(bounds[:-1], bounds[1:]))


def choose_layout(asset: dict, prefer_cover: bool, rng: random.Random) -> str:
    w, h = asset.get("width", 1), asset.get("height", 1)
    aspect = w / max(1, h)
    if aspect < 0.85:
        return "cover"
    if prefer_cover:
        return "cover"
    return "card" if rng.random() < 0.55 else "cover"


def plan_shots(scenes: list[dict], scene_assets: dict[int, list[dict]], seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    shots: list[dict] = []
    last_cam, last_tr = None, None
    usage: dict[str, int] = {}
    for sc in scenes:
        segs = split_scene(sc["start"], sc["end"], sc["words"])
        assets = scene_assets.get(sc["id"], [])
        vtype = sc["visual"]["type"]
        for k, (a, b) in enumerate(segs):
            shot: dict = {"id": len(shots) + 1, "scene_id": sc["id"], "start": round(a, 3), "end": round(b, 3)}
            is_card = vtype in ("text_card", "number_card") and (k == 0 or not assets)
            if is_card:
                shot.update({"kind": "card", "card_text": sc["visual"].get("card_text") or sc["narration"][:24],
                             "card_sub": sc["visual"].get("card_sub", ""), "card_style": vtype})
                cam = "smooth_zoom"
            elif assets:
                # равномерно раздаём картинки сцены по планам, предпочитая менее использованные
                photo_idx = k - (1 if vtype in ("text_card", "number_card") else 0)
                asset = sorted(assets, key=lambda x: (usage.get(x["file"], 0), assets.index(x) != photo_idx % len(assets)))[0]
                usage[asset["file"]] = usage.get(asset["file"], 0) + 1
                reuse = usage[asset["file"]] > 1
                layout = choose_layout(asset, prefer_cover=(sc["role"] == "hook" and k == 0), rng=rng)
                if reuse:  # повтор картинки — обязательно другой план
                    layout = "cover" if layout == "card" else "card"
                shot.update({"kind": "image", "asset": asset["file"], "layout": layout,
                             "focus": asset.get("focus", [0.5, 0.5]), "src_size": [asset["width"], asset["height"]]})
                if k == 0 and sc.get("camera"):
                    cam = sc["camera"]
                elif k == 0:
                    cam = ROLE_CAMERA.get(sc["role"], "zoom_in")
                else:
                    cam = rng.choice([c for c in CAMERA_POOL if c != last_cam])
                aspect = asset["width"] / max(1, asset["height"])
                if layout == "cover" and aspect > 1.25 and cam not in ("pan_left", "pan_right", "quick_zoom"):
                    cam = rng.choice(["pan_left", "pan_right"])  # широкая картинка на весь экран — проводка
                if layout == "card" and cam in ("pan_left", "pan_right", "tilt"):
                    cam = "parallax"
            else:
                shot.update({"kind": "card", "card_text": (sc["emphasis"][0] if sc.get("emphasis") else sc["narration"][:22]).upper(),
                             "card_sub": "", "card_style": "text_card"})
                cam = "smooth_zoom"
            if cam == last_cam and cam not in ("cut",):
                cam = rng.choice([c for c in CAMERA_POOL if c != last_cam])
            shot["camera"] = cam
            # переход В этот план
            if not shots:
                tr = "cut"
            elif k == 0:
                tr = sc.get("transition_in") or ROLE_TRANSITION.get(sc["role"], "cut")
            else:
                tr = rng.choice(INNER_TRANSITIONS)
            if tr == last_tr and tr != "cut":
                tr = "cut"
            shot["transition_in"] = tr
            shot["role"] = sc["role"]
            last_cam, last_tr = cam, tr
            shots.append(shot)
    return shots
