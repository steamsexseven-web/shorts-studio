"""Поиск видеофрагментов (Pexels, нужен ключ) и локальных роликов из assets/videos/.

Локальные ролики: положите файл в assets/videos/<ключевое_слово>.mp4 — он будет найден по
совпадению слова в запросе. Используйте только свои или лицензированные материалы.
"""
from __future__ import annotations

from pathlib import Path

import requests

from config import Settings
from core.utils import load_json, log, save_json, stable_hash


class VideoSearch:
    def __init__(self, settings: Settings):
        self.s = settings
        self.cache = settings.cache_dir / "video_search"

    def local(self, query: str) -> list[Path]:
        folder = self.s.assets_dir / "videos"
        words = {w.lower() for w in query.split() if len(w) > 2}
        return [p for p in folder.glob("*.mp4") if any(w in p.stem.lower() for w in words)]

    def pexels(self, query: str, limit: int = 5) -> list[dict]:
        if not self.s.pexels_api_key:
            return []
        key = self.cache / f"{stable_hash(query, limit)}.json"
        if (c := load_json(key)) is not None:
            return c
        try:
            r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": self.s.pexels_api_key},
                             params={"query": query, "per_page": limit, "orientation": "portrait"}, timeout=25)
            r.raise_for_status()
        except requests.RequestException as e:
            log.warning(f"Pexels video: {e}")
            return []
        out = []
        for v in r.json().get("videos", []):
            files = sorted([f for f in v.get("video_files", []) if f.get("height") and f["height"] <= 1920],
                           key=lambda f: -f["height"])
            if files:
                out.append({"url": files[0]["link"], "width": files[0]["width"], "height": files[0]["height"],
                            "duration": v.get("duration"), "author": v.get("user", {}).get("name", ""),
                            "license": "Pexels License", "page_url": v.get("url", ""), "provider": "pexels"})
        save_json(key, out)
        return out
