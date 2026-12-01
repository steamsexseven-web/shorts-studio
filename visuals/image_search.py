"""Поиск изображений с понятной лицензией.

Источники (по приоритету):
1. Wikimedia Commons — реальные фото, архивы, карты; лицензии PD / CC0 / CC BY / CC BY-SA.
2. Openverse — агрегатор CC-изображений (без ключа).
3. Pexels — стоковые фото (нужен бесплатный ключ PEXELS_API_KEY).
Каждый результат хранит автора, лицензию и ссылку для описания ролика.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import requests

from config import Settings
from core.utils import load_json, log, save_json, stable_hash

ALLOWED_LICENSES = re.compile(r"(public domain|^pd|cc0|cc[ -]by(?!-nc)(?!-nd)|cc-by-sa|cc by-sa|pexels|attribution)", re.I)
BAD_TITLE = re.compile(r"(logo|icon|flag of|coat of arms|signature|diagram|chart|graph|\.svg|\.gif|\.tif|"
                       r"stamp|banknote|seal of|emblem|button|blank|template)", re.I)


GENERIC = {"photo", "image", "picture", "portrait", "close", "closeup", "up", "head", "standing", "running", "walking",
           "group", "flock", "field", "map", "the", "of", "and", "in", "on", "a", "an", "with", "old", "historic",
           "historical", "vintage", "black", "white", "view", "scene", "soldiers", "people", "official"}


def relevant(query: str, title: str) -> bool:
    """Хотя бы одно значимое слово запроса должно быть в названии файла."""
    keys = [w for w in re.findall(r"[a-zа-яё0-9]+", query.lower()) if w not in GENERIC and len(w) > 2]
    if not keys:
        return True
    t = title.lower()
    return any(k in t or (len(k) > 5 and k[:5] in t) for k in keys)


@dataclass
class ImageCandidate:
    url: str
    thumb_url: str
    width: int
    height: int
    title: str
    author: str
    license: str
    page_url: str
    provider: str
    query: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


class ImageSearch:
    def __init__(self, settings: Settings):
        self.s = settings
        self.session = requests.Session()
        self.session.headers["User-Agent"] = settings.user_agent
        self.cache = settings.cache_dir / "image_search"

    def search(self, query: str, limit: int = 12, allow_maps: bool = False) -> list[ImageCandidate]:
        key = self.cache / f"{stable_hash(query, limit, allow_maps, bool(self.s.pexels_api_key))}.json"
        cached = load_json(key)
        if cached is not None:
            return [ImageCandidate(**c) for c in cached]
        results: list[ImageCandidate] = []
        for fn in (self._commons, self._openverse, self._pexels):
            if len(results) >= limit:
                break
            try:
                results += fn(query, limit)
            except Exception as e:
                log.warning(f"Поиск изображений ({fn.__name__}) «{query}»: {e}")
        filtered = []
        seen = set()
        for c in results:
            if c.url in seen:
                continue
            seen.add(c.url)
            if not ALLOWED_LICENSES.search(c.license or ""):
                continue
            if BAD_TITLE.search(c.title) and not (allow_maps and "map" in c.title.lower()):
                continue
            if min(c.width, c.height) < 480:
                continue
            if c.provider != "pexels" and not relevant(query, c.title):
                continue
            filtered.append(c)
        save_json(key, [c.to_dict() for c in filtered])
        return filtered

    # ------------------------------------------------------------------ Commons
    def _commons(self, query: str, limit: int) -> list[ImageCandidate]:
        r = self.session.get(
            "https://commons.wikimedia.org/w/api.php",
            params={"action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
                    "gsrnamespace": 6, "gsrlimit": limit * 2, "prop": "imageinfo",
                    "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600, "format": "json"},
            timeout=25,
        )
        r.raise_for_status()
        pages = r.json().get("query", {}).get("pages", {})
        out = []
        for p in sorted(pages.values(), key=lambda p: p.get("index", 0)):
            info = (p.get("imageinfo") or [{}])[0]
            if info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
                continue
            meta = info.get("extmetadata", {})
            lic = meta.get("LicenseShortName", {}).get("value", "")
            out.append(ImageCandidate(
                url=info.get("url", ""), thumb_url=info.get("thumburl") or info.get("url", ""),
                width=int(info.get("width", 0)), height=int(info.get("height", 0)),
                title=p.get("title", "").replace("File:", ""),
                author=_strip_html(meta.get("Artist", {}).get("value", "")) or "Wikimedia Commons",
                license=lic, page_url=info.get("descriptionurl", ""), provider="wikimedia", query=query,
            ))
        return out

    # ------------------------------------------------------------------ Openverse
    def _openverse(self, query: str, limit: int) -> list[ImageCandidate]:
        if not self.s.use_openverse:
            return []
        r = self.session.get("https://api.openverse.org/v1/images/",
                             params={"q": query, "page_size": limit, "license_type": "commercial,modification",
                                     "mature": "false"}, timeout=25)
        if r.status_code != 200:
            return []
        out = []
        for it in r.json().get("results", []):
            if (it.get("source") or "") in ("wikimedia",):
                continue  # уже есть из Commons
            out.append(ImageCandidate(
                url=it.get("url", ""), thumb_url=it.get("url", ""),
                width=int(it.get("width") or 0), height=int(it.get("height") or 0), title=it.get("title") or "",
                author=it.get("creator") or "unknown",
                license=f"CC {str(it.get('license', '')).upper()} {it.get('license_version') or ''}".strip()
                if it.get("license") not in ("cc0", "pdm") else ("CC0" if it.get("license") == "cc0" else "Public domain"),
                page_url=it.get("foreign_landing_url") or "", provider="openverse", query=query,
            ))
        return out

    # ------------------------------------------------------------------ Pexels
    def _pexels(self, query: str, limit: int) -> list[ImageCandidate]:
        if not self.s.pexels_api_key:
            return []
        r = self.session.get("https://api.pexels.com/v1/search", headers={"Authorization": self.s.pexels_api_key},
                             params={"query": query, "per_page": limit, "orientation": "portrait"}, timeout=25)
        if r.status_code != 200:
            return []
        return [ImageCandidate(url=p["src"]["original"], thumb_url=p["src"]["large2x"], width=p["width"],
                               height=p["height"], title=p.get("alt") or query, author=p.get("photographer", ""),
                               license="Pexels License", page_url=p.get("url", ""), provider="pexels", query=query)
                for p in r.json().get("photos", [])]
