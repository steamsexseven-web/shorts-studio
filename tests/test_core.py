"""Быстрые тесты модулей без сети: python -m pytest -q"""
from __future__ import annotations

import numpy as np
from PIL import Image

from audio.sound_effects import SFX_TYPES, synth
from editing import transitions
from editing.camera_effects import camera_state
from editing.subtitles import build_chunks
from memes.meme_selector import schedule_memes
from research.fact_checker import FactChecker, extract_numbers, quote_supported
from research.sources import Source
from script.generator import normalize_script, validate_script
from script.hook_engine import check_hook
from visuals.visual_planner import plan_shots, split_scene
from voice.audio_timing import align_words, find_word_time


def _words(text, start=0.0, step=0.4):
    return [{"text": w.strip(",.!?"), "start": start + i * step, "end": start + i * step + 0.35,
             "punct": w[-1] if w[-1] in ",.!?" else ""} for i, w in enumerate(text.split())]


def test_numbers():
    assert extract_numbers("10 000 патронов и 986 птиц в 1932 году") == [10000.0, 986.0, 1932.0]
    assert extract_numbers("2,5 млн") == [2500000.0]


def test_fact_checker():
    src = Source(id="S1", title="t", url="u", text="In 1932 about 20,000 emus... 986 kills with 9,860 rounds")
    fc = FactChecker([src])
    assert fc.check_fact({"text": "Около 20 000 эму", "source_id": "S1"}).status == "verified"
    assert fc.check_fact({"text": "Было 50 000 эму", "source_id": "S1"}).status == "unsupported"
    assert fc.check_narration("986 птиц, 9 860 патронов") == []
    assert quote_supported("986 kills with 9,860 rounds", src.text)


def test_hook_rules():
    assert check_hook("Привет всем, в этом видео расскажу")
    assert not check_hook("В 1932 году армия Австралии проиграла войну птицам.")


def test_align_and_find():
    tts = [{"text": "Австралия", "start": 0.0, "end": 0.5}, {"text": "проиграла", "start": 0.5, "end": 1.0},
           {"text": "эму", "start": 1.0, "end": 1.3}]
    al = align_words("Австралия проиграла — эму!", tts)
    assert [w["text"] for w in al] == ["Австралия", "проиграла", "эму"]
    assert al[-1]["punct"] == "!"
    assert find_word_time(al, "проигравшая") == 0.5


def test_subtitle_chunks():
    ch = build_chunks(_words("Это было очень странное решение, и все это знали."), max_chars=18)
    assert all(len(" ".join(w["text"] for w in c["words"])) <= 26 for c in ch)
    assert all(c["end"] > c["start"] for c in ch)


def test_script_normalize_validate():
    raw = {"title": "T", "mood": "comedic", "scenes": [{"narration": "Слово " * 12, "meme": {"category": "fail",
           "trigger": "Слово", "reason": "x"}}] + [{"narration": "Ещё слово " * 6, "role": "twist"}] * 7}
    s = normalize_script(raw, "тема")
    assert s["scenes"][0]["role"] == "hook" and s["scenes"][-1]["role"] == "ending"
    assert isinstance(validate_script(s, 50), list)


def test_planner_and_memes():
    scenes = [{"id": 1, "role": "hook", "start": 0.0, "end": 6.0, "words": _words("а б в г д е ж з и к л м н о п"),
               "narration": "x провал", "visual": {"type": "photo"}, "camera": None, "transition_in": None,
               "emphasis": [], "meme": {"category": "fail", "trigger": "провал", "reason": "r"}}]
    assets = {1: [{"file": "assets/a.jpg", "width": 1600, "height": 900, "focus": [0.4, 0.5]},
                  {"file": "assets/b.jpg", "width": 900, "height": 1600, "focus": [0.5, 0.5]}]}
    shots = plan_shots(scenes, assets)
    assert len(shots) >= 2 and shots[0]["start"] == 0.0 and shots[-1]["end"] == 6.0
    assert len(split_scene(0, 9, scenes[0]["words"])) >= 3
    assert len(schedule_memes(scenes, 6.0)) == 1


def test_camera_and_transitions():
    for cam in ["zoom_in", "zoom_out", "quick_zoom", "pan_left", "tilt", "parallax", "focus_shift", "shake"]:
        st = camera_state(cam, 1.0, 2.5, (0.4, 0.4), [0.5])
        assert st["zoom"] >= 1.0
    a = Image.new("RGB", (108, 192), (255, 0, 0))
    b = Image.new("RGB", (108, 192), (0, 0, 255))
    for kind in transitions.DURATIONS:
        for p in (0.0, 0.3, 0.7, 1.0):
            assert transitions.apply(kind, a, b, p).size == (108, 192)


def test_sfx_no_clipping():
    for k in SFX_TYPES:
        x = synth(k, 1)
        assert np.max(np.abs(x)) <= 0.91 and len(x) > 100
