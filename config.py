"""Глобальные настройки Shorts Studio.

Значения берутся из переменных окружения или файла .env в корне проекта.
Скопируйте .env.example в .env и при необходимости заполните ключи.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# Голоса edge-tts, которые хорошо говорят по-русски.
VOICES: dict[str, str] = {
    "ru-RU-DmitryNeural": "Дмитрий — мужской, спокойный рассказчик",
    "ru-RU-SvetlanaNeural": "Светлана — женский, чёткий",
    "en-US-AndrewMultilingualNeural": "Andrew (multilingual) — мужской, очень живой",
    "en-US-AvaMultilingualNeural": "Ava (multilingual) — женский, живой",
    "en-US-BrianMultilingualNeural": "Brian (multilingual) — мужской, разговорный",
    "de-DE-FlorianMultilingualNeural": "Florian (multilingual) — мужской, низкий",
}
FALLBACK_VOICES = ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural", "en-US-AndrewMultilingualNeural"]


@dataclass
class Settings:
    # --- видео ---
    width: int = 1080
    height: int = 1920
    fps: int = 30
    crf: int = 19
    preset: str = "medium"
    preview: bool = False          # быстрый рендер 540x960 для проверки

    # --- ролик ---
    duration_target: int = 50      # секунд
    language: str = "ru"
    voice: str = field(default_factory=lambda: _env("TTS_VOICE", "ru-RU-DmitryNeural"))
    tts_provider: str = field(default_factory=lambda: _env("TTS_PROVIDER", "edge"))  # edge | gtts

    # --- LLM (сценарии и исследование) ---
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "auto"))  # auto|gemini|openai|none
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-2.5-flash"))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))

    # --- медиа-источники ---
    pexels_api_key: str = field(default_factory=lambda: _env("PEXELS_API_KEY"))
    use_openverse: bool = True

    # --- звук ---
    target_lufs: float = -14.0
    true_peak: float = -1.5
    music_gain_db: float = -21.0        # музыка под голосом
    music_gap_gain_db: float = -14.0    # музыка в паузах
    sfx_gain_db: float = -9.0

    # --- субтитры ---
    subtitle_y: float = 0.665           # центр строки, доля высоты (над интерфейсом Shorts)
    subtitle_uppercase: bool = True
    subtitle_max_chars: int = 18

    # --- пути ---
    root: Path = ROOT
    user_agent: str = "ShortsStudio/1.0 (https://github.com/steamsexseven-web/shorts-studio)"

    @property
    def projects_dir(self) -> Path:
        return self.root / "projects"

    @property
    def assets_dir(self) -> Path:
        return self.root / "assets"

    @property
    def exports_dir(self) -> Path:
        return self.root / "exports"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def cache_dir(self) -> Path:
        return self.root / ".cache"

    @property
    def scale(self) -> float:
        return self.width / 1080.0

    def render_variant(self, preview: bool) -> "Settings":
        if not preview:
            return replace(self, preview=False)
        return replace(self, preview=True, width=540, height=960, crf=27, preset="veryfast")


def get_settings(**overrides) -> Settings:
    s = Settings()
    for k, v in overrides.items():
        if v is not None and hasattr(s, k):
            setattr(s, k, v)
    return s
