"""Описание источников и их надёжности."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

# Чем выше, тем надёжнее. Используется для сортировки и отчёта.
RELIABILITY = {
    "primary": 5,       # первичные документы, официальные сайты
    "science": 5,       # научные публикации
    "encyclopedia": 4,  # Википедия, Британника — проверенные справочники
    "media": 3,         # крупные СМИ
    "web": 2,
    "user": 3,          # материалы, переданные пользователем
}

TRUSTED_DOMAINS = {
    "britannica.com": "encyclopedia", "wikipedia.org": "encyclopedia", "nasa.gov": "primary",
    "nature.com": "science", "science.org": "science", "bbc.com": "media", "bbc.co.uk": "media",
    "reuters.com": "media", "apnews.com": "media", "smithsonianmag.com": "media",
    "nationalgeographic.com": "media", "awm.gov.au": "primary", "naa.gov.au": "primary",
}


@dataclass
class Source:
    id: str
    title: str
    url: str
    kind: str = "web"
    lang: str = "en"
    text: str = field(default="", repr=False)

    @property
    def reliability(self) -> int:
        return RELIABILITY.get(self.kind, 2)

    def to_dict(self, with_text: bool = False) -> dict:
        d = asdict(self)
        d["reliability"] = self.reliability
        if not with_text:
            d.pop("text")
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Source":
        return cls(id=d["id"], title=d.get("title", ""), url=d.get("url", ""), kind=d.get("kind", "web"),
                   lang=d.get("lang", "en"), text=d.get("text", ""))


def classify_url(url: str) -> str:
    host = urlparse(url).netloc.lower()
    for dom, kind in TRUSTED_DOMAINS.items():
        if host == dom or host.endswith("." + dom):
            return kind
    if host.endswith(".gov") or ".gov." in host or host.endswith(".edu"):
        return "primary"
    return "web"
