"""Графика поверх кадра: текстовые акценты, стрелки и обводки, карточки с цифрами, виньетка, блики."""
from __future__ import annotations

import math
import re
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from editing.camera_effects import ease_out_back, ease_out_expo
from editing.fonts import font

PALETTES = {
    "comedic": [(255, 94, 58), (255, 183, 3)],
    "curious": [(36, 59, 155), (0, 180, 216)],
    "mystery": [(20, 18, 45), (90, 40, 140)],
    "tense": [(60, 10, 10), (190, 30, 45)],
    "epic": [(15, 25, 50), (200, 120, 30)],
}


@lru_cache(maxsize=4)
def vignette_mask(W: int, H: int, strength: float = 0.55) -> Image.Image:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    a = np.clip((d - 0.45) / 0.55, 0, 1) ** 1.6 * 255 * strength
    return Image.fromarray(a.astype(np.uint8), "L")


def apply_vignette(frame: Image.Image) -> None:
    frame.paste((0, 0, 0), (0, 0, frame.width, frame.height), vignette_mask(frame.width, frame.height))


@lru_cache(maxsize=4)
def _leak(W: int, H: int) -> tuple[Image.Image, np.ndarray]:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    g = np.exp(-(((xx - W * 0.9) / (W * 0.55)) ** 2 + ((yy - H * 0.12) / (H * 0.35)) ** 2))
    return Image.new("RGB", (W, H), (255, 170, 80)), (g * 255).astype(np.float32)


def light_leak(frame: Image.Image, intensity: float) -> None:
    if intensity <= 0.01:
        return
    color, g = _leak(frame.width, frame.height)
    mask = Image.fromarray((g * min(1.0, intensity) * 0.55).astype(np.uint8), "L")
    frame.paste(color, (0, 0), mask)


# ---------------------------------------------------------------- текстовый акцент
@lru_cache(maxsize=64)
def text_sprite(text: str, size: int, color=(255, 222, 0), angle: float = -5.0) -> Image.Image:
    f = font(size)
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    stroke = max(4, size // 9)
    w = int(d0.textlength(text, font=f)) + stroke * 4
    h = int(size * 1.4) + stroke * 4
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((stroke * 2, stroke), text, font=f, fill=color, stroke_width=stroke, stroke_fill=(12, 12, 16))
    img = img.rotate(angle, resample=Image.BICUBIC, expand=True)
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    shadow.putalpha(img.getchannel("A").point(lambda a: int(a * 0.5)).filter(ImageFilter.GaussianBlur(8)))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(shadow, (6, 8))
    out.alpha_composite(img)
    return out


def fit_text_size(text: str, max_w: int, start: int) -> int:
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    size = start
    while size > 24 and d0.textlength(text, font=font(size)) > max_w:
        size -= 4
    return size


def draw_text_pop(frame: Image.Image, text: str, t: float, dur: float, y_frac: float = 0.2) -> None:
    W, H = frame.size
    size = fit_text_size(text, int(W * 0.84), int(108 * W / 1080))
    spr = text_sprite(text, size)
    if t < 0.22:
        k = ease_out_back(t / 0.22)
    elif t > dur - 0.15:
        k = max(0.0, (dur - t) / 0.15)
    else:
        k = 1.0 + 0.015 * math.sin(t * 6)
    if k <= 0.02:
        return
    s = spr.resize((max(1, int(spr.width * k)), max(1, int(spr.height * k))), Image.BILINEAR)
    frame.paste(s, ((W - s.width) // 2, int(H * y_frac) - s.height // 2), s)


def draw_highlight(frame: Image.Image, x: float, y: float, t: float, dur: float, arrow: bool, label: str = "") -> None:
    """Обводка (рисуется по кругу) + стрелка, указывающая на важную деталь."""
    W, _ = frame.size
    sc = W / 1080
    d = ImageDraw.Draw(frame)
    prog = min(1.0, t / 0.35)
    fade = 1.0 if t < dur - 0.15 else max(0.0, (dur - t) / 0.15)
    if fade <= 0:
        return
    r = 120 * sc
    color = (255, 60, 60)
    lw = int(9 * sc)
    d.arc((x - r, y - r * 0.85, x + r, y + r * 0.85), -90, -90 + 360 * prog, fill=color, width=lw)
    if arrow and t > 0.15:
        a = ease_out_expo((t - 0.15) / 0.25)
        sx, sy = x + r * 2.3, y - r * 2.0
        ex, ey = x + r * 0.85, y - r * 0.75
        mx, my = sx + (ex - sx) * a, sy + (ey - sy) * a
        d.line([(sx, sy), (mx, my)], fill=color, width=int(lw * 1.3))
        ang = math.atan2(my - sy, mx - sx)
        for side in (-1, 1):
            hx = mx - 46 * sc * math.cos(ang + side * 0.5)
            hy = my - 46 * sc * math.sin(ang + side * 0.5)
            d.line([(mx, my), (hx, hy)], fill=color, width=int(lw * 1.3))
        if label:
            f = font(int(46 * sc))
            d.text((sx - 20 * sc, sy - 70 * sc), label, font=f, fill=(255, 255, 255), stroke_width=int(5 * sc),
                   stroke_fill=(12, 12, 16))


# ---------------------------------------------------------------- карточки
@lru_cache(maxsize=8)
def gradient_bg(W: int, H: int, mood: str) -> Image.Image:
    c1, c2 = PALETTES.get(mood, PALETTES["curious"])
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    k = np.clip((xx / W * 0.35 + yy / H * 0.65), 0, 1)[..., None]
    arr = np.array(c1, np.float32) * (1 - k) + np.array(c2, np.float32) * k
    # мягкие диагональные полосы
    stripes = (np.sin((xx + yy) / (W / 7)) > 0.85).astype(np.float32)[..., None] * 14
    return Image.fromarray(np.clip(arr + stripes, 0, 255).astype(np.uint8))


def _count_text(text: str, p: float) -> str:
    m = re.search(r"\d[\d\s\u00a0]*", text)
    if not m:
        return text
    raw = m.group(0)
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return text
    target = int(digits)
    cur = int(target * min(1.0, p))
    s = f"{cur:,}".replace(",", "\u00a0") if target >= 10000 else str(cur)
    return text[: m.start()] + s + ("" if raw.endswith((" ", "\u00a0")) is False else " ") + text[m.end():]


def render_card(W: int, H: int, mood: str, text: str, sub: str, t: float, dur: float, style: str) -> Image.Image:
    bg = gradient_bg(W, H, mood).copy()
    # фон медленно «дышит»
    z = 1.0 + 0.04 * (t / max(dur, 0.1))
    if z != 1.0:
        a = 1 / z
        bg = bg.transform((W, H), Image.AFFINE, (a, 0, W / 2 - a * W / 2, 0, a, H / 2 - a * H / 2), Image.BILINEAR)
    shown = _count_text(text, ease_out_expo(t / 0.9)) if style == "number_card" else text
    size = fit_text_size(text.upper(), int(W * 0.86), int(150 * W / 1080))
    k = ease_out_back(min(1.0, t / 0.3))
    spr = text_sprite(shown.upper(), size, color=(255, 255, 255), angle=-3.0)
    s = spr.resize((max(1, int(spr.width * k)), max(1, int(spr.height * k))), Image.BILINEAR)
    bg.paste(s, ((W - s.width) // 2, int(H * 0.40) - s.height // 2), s)
    if sub and t > 0.2:
        ss = text_sprite(sub.upper(), fit_text_size(sub.upper(), int(W * 0.8), int(56 * W / 1080)), color=(255, 222, 0), angle=-3.0)
        bg.paste(ss, ((W - ss.width) // 2, int(H * 0.40) + s.height // 2 + int(10 * W / 1080)), ss)
    return bg
