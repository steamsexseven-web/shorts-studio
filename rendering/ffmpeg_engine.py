"""Финальная сборка в FFmpeg.

Кадры рендерятся частями (по умолчанию по 2 секунды) в render_parts/. Готовые части
сохраняются, поэтому прерванный рендер продолжается с места остановки. Затем части
склеиваются без перекодирования, и добавляется готовый звуковой микс.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Callable

from core.utils import log, run


def _encode_part(compositor, f0: int, f1: int, path: Path, settings) -> None:
    W, H, fps = settings.width, settings.height, settings.fps
    tmp = path.with_suffix(".tmp.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-an", "-c:v", "libx264", "-preset", settings.preset, "-crf", str(settings.crf),
           "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(fps), "-g", str(fps * 2), str(tmp)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(f0, f1):
            frame = compositor.render(f / fps)
            if frame.size != (W, H):
                frame = frame.resize((W, H))
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg (часть {path.name}) завершился с ошибкой: {err[-800:]}")
    tmp.replace(path)


def render_video(compositor, duration: float, audio_path: Path, out_path: Path, settings,
                 progress: Callable[[float, str], None] | None = None, part_seconds: float = 2.0) -> dict:
    fps = settings.fps
    n_frames = int(round(duration * fps))
    per = max(1, int(part_seconds * fps))
    parts_dir = out_path.parent / f"render_parts_{out_path.stem}_{settings.width}x{settings.height}"
    parts_dir.mkdir(parents=True, exist_ok=True)
    stamp = parts_dir / "timeline_hash.txt"
    tl_hash = getattr(compositor, "signature", "")
    if stamp.exists() and stamp.read_text() != tl_hash:  # монтаж изменился — старые части не годятся
        for old in parts_dir.glob("part_*.mp4"):
            old.unlink()
    stamp.write_text(tl_hash)
    t0 = time.time()
    rendered = 0
    parts = []
    for i, f0 in enumerate(range(0, n_frames, per)):
        f1 = min(n_frames, f0 + per)
        part = parts_dir / f"part_{i:04d}.mp4"
        parts.append(part)
        if part.exists():
            continue
        _encode_part(compositor, f0, f1, part, settings)
        rendered += f1 - f0
        if progress:
            el = time.time() - t0
            left = n_frames - f1
            progress(f1 / n_frames, f"кадр {f1}/{n_frames}, осталось ~{el / max(1, rendered) * left:.0f} c")
    listing = parts_dir / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-i", str(audio_path),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-t", f"{duration:.3f}", "-movflags", "+faststart", str(tmp)])
    tmp.replace(out_path)
    took = time.time() - t0
    log.info(f"Рендер {out_path.name}: {n_frames} кадров ({rendered} новых) за {took:.0f} c")
    return {"frames": n_frames, "new_frames": rendered, "seconds": round(took, 1)}
