"""Shorts Studio — автоматическое производство познавательных YouTube Shorts.

Примеры:
    python main.py "Почему люди перестали летать на Луну?"
    python main.py "Великая эму-война" --duration 45 --voice ru-RU-SvetlanaNeural
    python main.py "Тема" --script my_script.json --url https://en.wikipedia.org/wiki/Emu_War
    python main.py --resume projects/video_001 --from-stage visuals
    python main.py --doctor
"""
from __future__ import annotations

import argparse
import sys

from config import VOICES, get_settings
from core.orchestrator import Orchestrator
from core.pipeline import STAGES
from core.project_manager import Project


def doctor() -> int:
    """Этап 1: проверка компьютера и окружения."""
    import importlib
    import os
    import platform
    import shutil

    from core.llm import LLM

    s = get_settings()
    print(f"Python {platform.python_version()} на {platform.system()} {platform.machine()}, ядер CPU: {os.cpu_count()}")
    ok = True
    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(tool)
        print(f"  {tool:8} {'OK ' + path if path else 'НЕ НАЙДЕН — установите FFmpeg'}")
        ok &= bool(path)
    for mod in ("numpy", "scipy", "PIL", "requests", "edge_tts", "gtts", "gradio"):
        try:
            importlib.import_module(mod)
            print(f"  {mod:8} OK")
        except ImportError:
            print(f"  {mod:8} нет (pip install -r requirements.txt){'' if mod == 'gradio' else ' — обязательно'}")
            ok &= mod in ("gradio", "gtts")
    llm = LLM(s)
    print(f"  LLM: {llm.provider}" + ("" if llm.available else "  (без ключа сценарии будут простыми — см. .env.example)"))
    try:
        from voice.tts_engine import TTSEngine
        r = TTSEngine(s).synth("Проверка голоса.", s.voice)
        print(f"  TTS: OK ({r.engine}, {r.voice})")
    except Exception as e:
        print(f"  TTS: ошибка {e}")
        ok = False
    print("Готово к работе." if ok else "Есть проблемы — исправьте их перед запуском.")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Shorts Studio — AI-студия коротких познавательных роликов")
    ap.add_argument("topic", nargs="?", help="тема ролика")
    ap.add_argument("--duration", type=int, default=None, help="длительность, c (по умолчанию 50)")
    ap.add_argument("--voice", default=None, help="голос edge-tts (см. --list-voices)")
    ap.add_argument("--script", default=None, help="готовый сценарий script.json (всё равно проходит фактчек)")
    ap.add_argument("--url", action="append", default=[], help="дополнительный источник (можно несколько)")
    ap.add_argument("--angle", default="", help="угол подачи истории")
    ap.add_argument("--resume", default=None, help="продолжить проект (папка projects/video_XXX)")
    ap.add_argument("--from-stage", choices=STAGES, default=None, help="пересоздать начиная с этапа")
    ap.add_argument("--until", choices=STAGES, default=None, help="остановиться после этапа")
    ap.add_argument("--preview", action="store_true", help="сначала сделать быстрый черновик 540x960")
    ap.add_argument("--no-fix", action="store_true", help="не исправлять автоматически по отчёту QC")
    ap.add_argument("--fps", type=int, default=None, choices=[30, 60])
    ap.add_argument("--list-voices", action="store_true")
    ap.add_argument("--doctor", action="store_true", help="проверить окружение")
    a = ap.parse_args(argv)

    if a.list_voices:
        for k, v in VOICES.items():
            print(f"{k:34} {v}")
        return 0
    if a.doctor:
        return doctor()

    s = get_settings(fps=a.fps)

    def progress(stage, frac, msg):
        print(f"[{stage:8}] {frac * 100:5.1f}%  {msg}", flush=True)

    orch = Orchestrator(s, progress)
    if a.resume:
        project = Project.open(a.resume)
    elif a.topic:
        project = orch.new_project(a.topic, a.duration, a.voice, a.script, a.url, a.angle)
        print(f"Проект: {project.path}")
    else:
        ap.print_help()
        return 1
    res = orch.run(project, from_stage=a.from_stage, until=a.until, preview=a.preview, auto_fix=not a.no_fix)
    if "export" in res:
        print(f"\nГотовый ролик: {res['export']['video']}\nОписание: {res['export']['description']}")
    qc = project.load("quality_report.json")
    if qc:
        print(f"Оценка качества: {qc['score']}/100 (ошибок {qc['errors']}, предупреждений {qc['warnings']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
