"""Поиск информации: Википедия (ru/en) через официальное API + произвольные веб-страницы.

Ключей не требуется. Тексты кэшируются.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

import requests

from config import Settings
from core.utils import load_json, log, save_json, stable_hash
from research.sources import Source, classify_url


class WebResearcher:
    def __init__(self, settings: Settings):
        self.s = settings
        self.session = requests.Session()
        self.session.headers["User-Agent"] = settings.user_agent
        self.cache: Path = settings.cache_dir / "research"

    # ------------------------------------------------------------ Википедия
    def wiki_search(self, query: str, lang: str = "ru", limit: int = 5) -> list[dict]:
        key = self.cache / f"search_{stable_hash(lang, query, limit)}.json"
        if (c := load_json(key)) is not None:
            return c
        r = self.session.get(
            f"https://{lang}.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json"},
            timeout=20,
        )
        r.raise_for_status()
        hits = [{"title": h["title"], "snippet": re.sub("<.*?>", "", h.get("snippet", ""))}
                for h in r.json().get("query", {}).get("search", [])]
        save_json(key, hits)
        return hits

    def wiki_article(self, title: str, lang: str = "ru", max_chars: int = 20000) -> Source | None:
        key = self.cache / f"article_{stable_hash(lang, title)}.json"
        data = load_json(key)
        if data is None:
            r = self.session.get(
                f"https://{lang}.wikipedia.org/w/api.php",
                params={"action": "query", "prop": "extracts|info", "explaintext": 1, "inprop": "url",
                        "titles": title, "redirects": 1, "format": "json"},
                timeout=25,
            )
            r.raise_for_status()
            pages = r.json().get("query", {}).get("pages", {})
            page = next(iter(pages.values()), {})
            if "missing" in page or not page.get("extract"):
                return None
            data = {"title": page["title"], "url": page.get("fullurl", ""), "text": page["extract"]}
            save_json(key, data)
        text = _clean_wiki_text(data["text"])[:max_chars]
        return Source(id="", title=f"Википедия ({lang}): {data['title']}", url=data["url"],
                      kind="encyclopedia", lang=lang, text=text)

    def wiki_langlink(self, title: str, from_lang: str, to_lang: str) -> str | None:
        r = self.session.get(
            f"https://{from_lang}.wikipedia.org/w/api.php",
            params={"action": "query", "prop": "langlinks", "titles": title, "lllang": to_lang,
                    "redirects": 1, "format": "json"},
            timeout=20,
        )
        if not r.ok:
            return None
        for page in r.json().get("query", {}).get("pages", {}).values():
            for ll in page.get("langlinks", []):
                return ll.get("*")
        return None

    # ------------------------------------------------------------ веб-страницы
    def fetch_page(self, url: str, max_chars: int = 15000) -> Source | None:
        key = self.cache / f"page_{stable_hash(url)}.json"
        data = load_json(key)
        if data is None:
            try:
                r = self.session.get(url, timeout=25)
                r.raise_for_status()
            except requests.RequestException as e:
                log.warning(f"Не удалось загрузить {url}: {e}")
                return None
            raw = r.text
            title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
            title = html.unescape(title_m.group(1).strip()) if title_m else url
            body = re.sub(r"(?is)<(script|style|noscript|header|footer|nav)[^>]*>.*?</\1>", " ", raw)
            body = re.sub(r"(?s)<[^>]+>", " ", body)
            body = re.sub(r"\s+", " ", html.unescape(body)).strip()
            data = {"title": title, "text": body}
            save_json(key, data)
        return Source(id="", title=data["title"], url=url, kind=classify_url(url), text=data["text"][:max_chars])

    # ------------------------------------------------------------ сбор
    def collect(self, queries_ru: list[str], queries_en: list[str], extra_urls: list[str] | None = None,
                max_sources: int = 5) -> list[Source]:
        sources: list[Source] = []
        seen: set[str] = set()

        def add(src: Source | None) -> None:
            if src and src.url not in seen and len(src.text) > 400:
                seen.add(src.url)
                src.id = f"S{len(sources) + 1}"
                sources.append(src)

        for lang, queries in (("ru", queries_ru), ("en", queries_en)):
            for q in queries:
                if len([s for s in sources if s.lang == lang]) >= 2:
                    break
                try:
                    hits = self.wiki_search(q, lang, limit=3)
                except requests.RequestException as e:
                    log.warning(f"Поиск Википедии ({lang}) не удался: {e}")
                    continue
                for h in hits[:2]:
                    add(self.wiki_article(h["title"], lang))
                    if len(sources) >= max_sources:
                        break
        for url in extra_urls or []:
            if "wikipedia.org/wiki/" in url:
                lang = url.split("//")[1].split(".")[0]
                title = requests.utils.unquote(url.split("/wiki/")[1]).replace("_", " ")
                add(self.wiki_article(title, lang))
            else:
                add(self.fetch_page(url))
        return sources[: max_sources + len(extra_urls or [])]


def _clean_wiki_text(text: str) -> str:
    # убираем хвостовые служебные разделы
    cut = re.split(r"\n==+\s*(См\. также|Примечания|Литература|Ссылки|See also|References|Notes|"
                   r"Further reading|External links|Bibliography|Sources)\s*==+", text)[0]
    cut = re.sub(r"\n{3,}", "\n\n", cut)
    return cut.strip()
