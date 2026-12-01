"""Общие вспомогательные функции: логирование, JSON, аудио-ввод/вывод, запуск ffmpeg."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

SR = 48000  # частота дискретизации всего аудио в проекте

_LOGGERS: dict[str, logging.Logger] = {}


def get_logger(name: str = "studio", logfile: Path | None = None) -> logging.Logger:
    logger = _LOGGERS.get(name)
    if logger is None:
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
        logger.propagate = False
        _LOGGERS[name] = logger
    if logfile is not None and not any(
        isinstance(h, logging.FileHandler) and Path(h.baseFilename) == logfile.resolve() for h in logger.handlers
    ):
        logfile.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s"))
        logger.addHandler(fh)
    return logger


log = get_logger()


# ---------------------------------------------------------------- JSON
def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def extract_json(text: str) -> Any:
    """Достаёт JSON из ответа модели (даже если он обёрнут в ```json ... ```)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("Не удалось разобрать JSON из ответа модели")


def stable_hash(*parts: Any, length: int = 16) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()[:length]


def slugify(text: str, max_len: int = 48) -> str:
    table = str.maketrans(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        "abvgdeejzijklmnoprstufhccss_y_eua",
    )
    s = text.lower().translate(table)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s or "video")[:max_len].strip("-")


# ---------------------------------------------------------------- ffmpeg
def require_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise RuntimeError(
                f"Не найден {tool}. Установите FFmpeg (https://ffmpeg.org/download.html) и добавьте его в PATH."
            )


def run(cmd: list[str], check: bool = True, capture: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=capture, text=True, encoding="utf-8", errors="replace")
    if check and proc.returncode != 0:
        tail = (proc.stderr or "")[-1500:]
        raise RuntimeError(f"Команда завершилась с ошибкой ({proc.returncode}): {' '.join(cmd[:6])} ...\n{tail}")
    return proc


def ffprobe_json(path: Path) -> dict:
    proc = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    return json.loads(proc.stdout)


def media_duration(path: Path) -> float:
    info = ffprobe_json(path)
    return float(info["format"]["duration"])


# ---------------------------------------------------------------- аудио
def read_audio(path: Path, sr: int = SR, channels: int = 1) -> np.ndarray:
    """Декодирует любой аудиофайл через ffmpeg в float32 [-1, 1]. Форма: (n,) или (n, channels)."""
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", str(channels), "-ar", str(sr), "-"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Не удалось прочитать аудио {path}: {proc.stderr.decode(errors='replace')[-500:]}")
    data = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if channels > 1:
        data = data.reshape(-1, channels)
    return data


def write_wav(path: Path, data: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(data, dtype=np.float32)
    channels = 1 if arr.ndim == 1 else arr.shape[1]
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def db_to_gain(db: float) -> float:
    return float(10 ** (db / 20.0))


def rms_db(x: np.ndarray) -> float:
    r = float(np.sqrt(np.mean(np.square(x)) + 1e-12))
    return 20 * np.log10(r + 1e-12)
