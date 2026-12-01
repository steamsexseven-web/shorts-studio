"""Автоматический контроль качества готового ролика.

Успешный экспорт FFmpeg — не доказательство хорошего ролика, поэтому проверяем:
формат, чёрные и застывшие кадры, ошибки декодирования, громкость и скачки, синхронизацию
с голосом, читаемость субтитров, частоту смены планов, повторы картинок, лицензии,
плюс извлекаем кадры и собираем контактный лист для визуальной проверки.
Каждая проблема описывает, как её исправить автоматически (fix).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from rendering import render_validator as rv

ALLOWED_LICENSE_WORDS = ("public domain", "cc0", "cc by", "cc-by", "pexels", "own", "pd")


def contact_sheet(frames: list[Path], out: Path, cols: int = 6) -> None:
    if not frames:
        return
    ims = [Image.open(f).convert("RGB") for f in frames]
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * h), (30, 30, 30))
    for i, im in enumerate(ims):
        sheet.paste(im.resize((w, h)), ((i % cols) * w, (i // cols) * h))
    sheet.save(out, quality=85)


def check(project, settings, video: Path) -> dict:
    issues: list[dict] = []
    tl = project.load("timeline.json", {})
    info = rv.probe(video)

    def add(level, code, msg, **kw):
        issues.append({"level": level, "code": code, "message": msg, **kw})

    # --- формат
    if (info["width"], info["height"]) != (settings.width, settings.height):
        add("error", "resolution", f"разрешение {info['width']}x{info['height']}")
    if abs(info["fps"] - settings.fps) > 0.01:
        add("error", "fps", f"FPS {info['fps']}")
    if info["vcodec"] != "h264" or info["acodec"] != "aac" or info["pix_fmt"] != "yuv420p":
        add("error", "codec", f"кодеки {info['vcodec']}/{info['acodec']}/{info['pix_fmt']}")
    if not 15 <= info["duration"] <= 180:
        add("error", "duration", f"длительность {info['duration']:.1f} c")
    if abs(info["duration"] - tl.get("duration", info["duration"])) > 0.25:
        add("warning", "sync", "длительность видео не совпадает с озвучкой")
    for e in rv.decode_errors(video):
        add("error", "decode", e)

    # --- картинка
    for a, b in rv.black_segments(video):
        shot = _shot_at(tl, (a + b) / 2)
        add("error", "black_frames", f"чёрные кадры {a:.1f}–{b:.1f} c", shot=shot, fix="replace_asset")
    for a, b in rv.frozen_segments(video):
        add("warning", "frozen", f"картинка стоит на месте {a:.1f}–{b:.1f} c", shot=_shot_at(tl, (a + b) / 2),
            fix="change_camera")

    shots = tl.get("shots", [])
    for sh in shots:
        if sh["end"] - sh["start"] > 4.2:
            add("warning", "long_shot", f"план {sh['id']} длится {sh['end'] - sh['start']:.1f} c", shot=sh["id"])
        if sh.get("kind") == "image" and not (project.path / sh["asset"]).exists():
            add("error", "missing_asset", f"нет файла {sh['asset']}", shot=sh["id"], fix="replace_asset")
    files = [s.get("asset") for s in shots if s.get("kind") == "image"]
    for f in set(files):
        if files.count(f) > 2:
            add("warning", "asset_reuse", f"картинка {f} использована {files.count(f)} раза")
    trs = [s.get("transition_in") for s in shots[1:] if s.get("transition_in") != "cut"]
    if trs and len(set(trs)) < min(3, len(trs)):
        add("warning", "transitions_monotone", "переходы однообразные")

    # --- кадры для визуальной проверки
    qc_dir = project.path / "qc"
    frames = rv.extract_frames(video, qc_dir, every=1.5)
    contact_sheet(frames, qc_dir / "contact_sheet.jpg")
    prev = None
    for i, f in enumerate(frames):
        a = np.asarray(Image.open(f).convert("L"), dtype=np.float32)
        t = i * 1.5 + 0.75
        if a.mean() < 22:
            add("error", "dark_frame", f"очень тёмный кадр на {t:.1f} c", shot=_shot_at(tl, t), fix="replace_asset")
        if a.std() < 12:
            add("warning", "flat_frame", f"почти пустой кадр на {t:.1f} c", shot=_shot_at(tl, t), fix="replace_asset")
        if prev is not None and np.abs(a - prev).mean() < 1.0:
            add("warning", "duplicate_frames", f"одинаковые кадры около {t:.1f} c")
        prev = a

    # --- звук
    loud = rv.loudness(video)
    if loud["integrated_lufs"] is not None and abs(loud["integrated_lufs"] - settings.target_lufs) > 2.0:
        add("warning", "loudness", f"громкость {loud['integrated_lufs']} LUFS (цель {settings.target_lufs})")
    if loud["true_peak_db"] is not None and loud["true_peak_db"] > -0.5:
        add("error", "clipping", f"пиковый уровень {loud['true_peak_db']} dBTP", fix="lower_music")
    jumps = rv.short_term_jumps(video)
    if len(jumps) > 3:
        add("warning", "volume_jumps", f"резкие скачки громкости: {jumps[:5]}", fix="lower_music")
    music_ratio = project.load("audio/mix_stats.json", {}).get("music_to_voice_db")
    if music_ratio is not None and music_ratio > -8:
        add("warning", "music_loud", f"музыка слишком громкая относительно голоса ({music_ratio:.1f} dB)", fix="lower_music")

    # --- субтитры
    subs = tl.get("subtitles", [])
    for c in subs:
        text = " ".join(w["text"] for w in c["words"])
        if len(text) > settings.subtitle_max_chars + 8:
            add("warning", "subtitle_long", f"длинная строка субтитров: «{text}»")
        if c["end"] - c["start"] < 0.18:
            add("warning", "subtitle_flash", f"субтитр «{text}» мелькает слишком быстро")
    words_total = sum(len(c["words"]) for c in subs)
    voice_words = len(project.load("words.json", []))
    if voice_words and words_total != voice_words:
        add("warning", "subtitle_sync", f"в субтитрах {words_total} слов, в озвучке {voice_words}")

    # --- финал и лицензии
    if tl and info["duration"] < tl["duration"] - 0.3:
        add("error", "ending_cut", "ролик обрывается раньше конца озвучки")
    credits = project.load("credits.json", {})
    for sh in shots:
        if sh.get("kind") == "image":
            c = credits.get(sh["asset"].split("/")[-1], {})
            if c and not any(w in c.get("license", "").lower() for w in ALLOWED_LICENSE_WORDS):
                add("error", "license", f"сомнительная лицензия: {c.get('license')} ({sh['asset']})", shot=sh["id"],
                    fix="replace_asset")
    # водяные знаки: используются только источники без водяных знаков (Commons/Openverse/Pexels/свои)
    errors = sum(1 for i in issues if i["level"] == "error")
    warnings = sum(1 for i in issues if i["level"] == "warning")
    score = max(0, 100 - errors * 15 - warnings * 4)
    return {"video": video.name, "probe": info, "loudness": loud, "issues": issues, "errors": errors,
            "warnings": warnings, "score": score, "contact_sheet": "qc/contact_sheet.jpg",
            "passed": errors == 0}


def _shot_at(tl: dict, t: float) -> int | None:
    for sh in tl.get("shots", []):
        if sh["start"] <= t < sh["end"]:
            return sh["id"]
    return None
