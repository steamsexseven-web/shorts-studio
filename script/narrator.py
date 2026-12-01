"""Подготовка текста к озвучке и «режиссура» голоса по сценам.

edge-tts не принимает собственный SSML, поэтому интонацию задаём через:
- скорость/высоту голоса для каждой сцены отдельно (крючок быстрее, поворот медленнее);
- паузы между сценами (пауза перед неожиданным фактом);
- пунктуацию (тире, многоточия, вопросы).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from config import ROOT

ROLE_STYLE = {
    #           rate     pitch   пауза ДО сцены (с)
    "hook":    ("+10%", "+2Hz", 0.0),
    "setup":   ("+6%",  "+0Hz", 0.12),
    "detail":  ("+7%",  "+0Hz", 0.10),
    "escalation": ("+9%", "+1Hz", 0.08),
    "twist":   ("+0%",  "-1Hz", 0.42),
    "punchline": ("+4%", "+2Hz", 0.18),
    "ending":  ("+2%",  "-1Hz", 0.30),
}

_PRON_FILE = ROOT / "assets" / "pronunciation.json"


def load_pronunciations() -> dict[str, str]:
    if _PRON_FILE.exists():
        return json.loads(_PRON_FILE.read_text(encoding="utf-8"))
    return {}


def prepare_tts_text(text: str, pron: dict[str, str] | None = None) -> str:
    """Чистит текст для синтеза. Ударения можно задать в assets/pronunciation.json."""
    t = text.replace("«", "").replace("»", "").replace("\u00a0", " ")
    t = re.sub(r"\s+", " ", t).strip()
    for word, repl in (pron or {}).items():
        t = re.sub(rf"\b{re.escape(word)}\b", repl, t, flags=re.I)
    # длинное тире читается как пауза — оставляем, но без лишних пробелов
    t = t.replace(" - ", " — ")
    return t


def voice_style(role: str, override: dict | None = None) -> dict:
    rate, pitch, pause = ROLE_STYLE.get(role, ROLE_STYLE["detail"])
    style = {"rate": rate, "pitch": pitch, "pause_before": pause}
    if override:
        style.update({k: v for k, v in override.items() if k in style})
    return style
