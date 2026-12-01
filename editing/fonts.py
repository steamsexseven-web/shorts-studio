"""Шрифты. Основной — Montserrat (OFL), скачивается автоматически при первом запуске."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from config import ROOT

FONT_DIR = ROOT / "assets" / "fonts"
FONT_URLS = {
    "Montserrat-Variable.ttf": "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf",
    "RussoOne-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/russoone/RussoOne-Regular.ttf",
}
SYSTEM_FALLBACKS = [
    "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/impact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def ensure_fonts() -> None:
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FONT_URLS.items():
        path = FONT_DIR / name
        if path.exists() and path.stat().st_size > 10000:
            continue
        try:
            import requests
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            path.write_bytes(r.content)
        except Exception:
            pass


@lru_cache(maxsize=128)
def font(size: int, weight: str = "Black", family: str = "Montserrat") -> ImageFont.FreeTypeFont:
    size = max(8, int(size))
    candidates: list[Path] = []
    if family == "Russo":
        candidates.append(FONT_DIR / "RussoOne-Regular.ttf")
    candidates.append(FONT_DIR / "Montserrat-Variable.ttf")
    candidates += [Path(p) for p in SYSTEM_FALLBACKS]
    for p in candidates:
        if p.exists():
            f = ImageFont.truetype(str(p), size)
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
            return f
    return ImageFont.load_default(size)
