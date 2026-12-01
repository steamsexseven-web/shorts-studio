"""Экспорт: копия ролика в exports/, описание с источниками и авторами материалов, обложка."""
from __future__ import annotations

import shutil
from pathlib import Path

from core.utils import run, slugify


def export(project, settings) -> dict:
    final = project.file("final.mp4")
    script = project.load("script.json", {})
    title = script.get("title") or project.topic
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    dst = settings.exports_dir / f"{project.path.name}_{slugify(title)}.mp4"
    shutil.copy2(final, dst)
    cover = project.file("cover.jpg")
    run(["ffmpeg", "-y", "-v", "error", "-ss", "1.2", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(cover)], check=False)

    lines = [title, ""]
    if script.get("description"):
        lines += [script["description"], ""]
    sources = project.load("sources.json", [])
    if sources:
        lines.append("Источники:")
        lines += [f"- {s['title']}: {s['url']}" for s in sources]
        lines.append("")
    credits = project.load("credits.json", {})
    used = {sh.get("asset", "").split("/")[-1] for sh in project.load("timeline.json", {}).get("shots", [])}
    rows = [c for name, c in credits.items() if name in used and c.get("provider") != "local"]
    if rows:
        lines.append("Изображения:")
        for c in rows:
            lines.append(f"- «{c['title'][:80]}» — {c['author'][:60]}, {c['license']} ({c['page_url']})")
        lines.append("")
    lines.append("Музыка и звуковые эффекты: оригинальные, созданы Shorts Studio.")
    tags = script.get("hashtags") or ["#shorts", "#факты", "#история"]
    lines += ["", " ".join(tags)]
    desc = "\n".join(lines)
    project.file("description.txt").write_text(desc, encoding="utf-8")
    dst.with_suffix(".txt").write_text(desc, encoding="utf-8")
    return {"video": str(dst), "description": str(dst.with_suffix(".txt"))}
