"""Динамические субтитры: короткие смысловые фразы, подсветка текущего слова и ключевых слов."""
from __future__ import annotations

import re

from PIL import Image, ImageDraw, ImageFilter

from editing.fonts import font

BREAK_HARD = re.compile(r"[.!?…]$")
BREAK_SOFT = re.compile(r"[,;:—–-]$")
WHITE = (255, 255, 255)
YELLOW = (255, 222, 0)
INK = (12, 12, 16)


def build_chunks(words: list[dict], max_chars: int = 18, max_words: int = 3, emphasis: set[str] | None = None) -> list[dict]:
    emphasis = {e.lower() for e in (emphasis or set())}
    chunks: list[dict] = []
    cur: list[dict] = []

    def flush():
        if cur:
            chunks.append({"words": [dict(w) for w in cur]})
            cur.clear()

    for i, w in enumerate(words):
        text = w["text"]
        if cur:
            chars = sum(len(x["text"]) + 1 for x in cur) + len(text)
            gap = w["start"] - cur[-1]["end"]
            if chars > max_chars or len(cur) >= max_words or gap > 0.35:
                flush()
        low = text.lower()
        is_emph = any(low.startswith(e[: max(4, len(e) - 2)]) for e in emphasis) or bool(re.search(r"\d", text))
        cur.append({"text": text, "start": w["start"], "end": w["end"], "emph": is_emph})
        punct = w.get("punct", "")
        if BREAK_HARD.search(punct) or (BREAK_SOFT.search(punct) and len(cur) >= 2):
            flush()
    flush()
    for i, c in enumerate(chunks):
        c["start"] = c["words"][0]["start"]
        nxt = chunks[i + 1]["words"][0]["start"] if i + 1 < len(chunks) else c["words"][-1]["end"] + 0.5
        c["end"] = min(nxt, c["words"][-1]["end"] + 0.45)
        c["id"] = i
    return chunks


class SubtitleRenderer:
    def __init__(self, width: int, height: int, y_frac: float, uppercase: bool = True):
        self.W, self.H = width, height
        self.y = int(height * y_frac)
        self.upper = uppercase
        self.scale = width / 1080
        self.size = int(76 * self.scale)
        self.cache: dict[tuple, Image.Image] = {}
        self.overflow: list[int] = []

    def _layout(self, words: list[str], f) -> list[list[int]]:
        d = ImageDraw.Draw(Image.new("L", (1, 1)))
        space = d.textlength(" ", font=f)
        lines, cur, width = [], [], 0.0
        for i, w in enumerate(words):
            wl = d.textlength(w, font=f)
            if cur and width + space + wl > self.W * 0.86:
                lines.append(cur)
                cur, width = [], 0.0
            cur.append(i)
            width += (space if len(cur) > 1 else 0) + wl
        if cur:
            lines.append(cur)
        return lines

    def sprite(self, chunk: dict, active: int) -> Image.Image:
        key = (chunk["id"], active)
        if key in self.cache:
            return self.cache[key]
        words = [w["text"].upper() if self.upper else w["text"] for w in chunk["words"]]
        f = font(self.size)
        lines = self._layout(words, f)
        if len(lines) > 2:
            f = font(int(self.size * 0.82))
            lines = self._layout(words, f)
            self.overflow.append(chunk["id"])
        d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
        space = d0.textlength(" ", font=f)
        line_h = int(f.size * 1.18)
        stroke = max(3, int(7 * self.scale))
        pad = stroke * 4
        W = int(self.W * 0.95)
        Hh = line_h * len(lines) + pad * 2
        img = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for li, idxs in enumerate(lines):
            lw = sum(d.textlength(words[i], font=f) for i in idxs) + space * (len(idxs) - 1)
            x = (W - lw) / 2
            y = pad + li * line_h
            for i in idxs:
                wl = d.textlength(words[i], font=f)
                w = chunk["words"][i]
                if i == active and w["emph"]:  # ключевое слово в плашке
                    bx = int(8 * self.scale)
                    d.rounded_rectangle((x - bx, y - bx * 0.4, x + wl + bx, y + f.size * 1.08), radius=int(12 * self.scale),
                                        fill=YELLOW)
                    d.text((x, y), words[i], font=f, fill=INK)
                else:
                    color = YELLOW if (i == active or w["emph"]) else WHITE
                    d.text((x, y), words[i], font=f, fill=color, stroke_width=stroke, stroke_fill=INK)
                x += wl + space
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        shadow.putalpha(img.getchannel("A").point(lambda a: int(a * 0.5)).filter(ImageFilter.GaussianBlur(6 * self.scale)))
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        out.alpha_composite(shadow, (0, int(5 * self.scale)))
        out.alpha_composite(img)
        if len(self.cache) > 300:
            self.cache.clear()
        self.cache[key] = out
        return out

    def draw(self, frame: Image.Image, chunks: list[dict], t: float) -> None:
        chunk = None
        for c in chunks:
            if c["start"] <= t < c["end"]:
                chunk = c
                break
        if chunk is None:
            return
        active = 0
        for i, w in enumerate(chunk["words"]):
            if t >= w["start"]:
                active = i
        spr = self.sprite(chunk, active)
        age = t - chunk["start"]
        if age < 0.09:  # мягкое «выпрыгивание»
            k = 0.82 + 0.18 * (age / 0.09)
            spr = spr.resize((max(1, int(spr.width * k)), max(1, int(spr.height * k))), Image.BILINEAR)
        x = (self.W - spr.width) // 2
        y = self.y - spr.height // 2
        frame.paste(spr, (x, y), spr)
