"""Отрисовка мем-вставок: мультяшная реакция + подпись, а также пользовательские картинки."""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from editing.fonts import font
from memes.reaction_library import REACTIONS

OUTLINE = (20, 20, 24)


def _face(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int, kind: str, color) -> None:
    lw = max(4, r // 14)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color, outline=OUTLINE, width=lw)
    ex, ey, er = r * 0.36, r * 0.18, r * 0.16

    def eye(x, y, scale=1.0, pupil=True):
        rr = er * scale
        draw.ellipse((x - rr, y - rr * 1.15, x + rr, y + rr * 1.15), fill="white", outline=OUTLINE, width=lw)
        if pupil:
            pr = rr * 0.45
            draw.ellipse((x - pr, y - pr, x + pr, y + pr), fill=OUTLINE)

    def brows(angle_in: float, lift: float = 0.0):
        for side in (-1, 1):
            x0, x1 = cx + side * (ex - er * 1.2), cx + side * (ex + er * 1.2)
            y_in = cy - ey - er * 1.6 - lift + angle_in * r * 0.08
            y_out = cy - ey - er * 1.6 - lift - angle_in * r * 0.08
            draw.line([(x0, y_in), (x1, y_out)], fill=OUTLINE, width=lw + 2)

    if kind == "shock":
        eye(cx - ex, cy - ey, 1.35)
        eye(cx + ex, cy - ey, 1.35)
        brows(-0.6, r * 0.1)
        draw.ellipse((cx - r * 0.18, cy + r * 0.22, cx + r * 0.18, cy + r * 0.62), fill=(90, 30, 30), outline=OUTLINE, width=lw)
    elif kind == "squint":
        for side in (-1, 1):
            draw.line([(cx + side * ex - er, cy - ey), (cx + side * ex + er, cy - ey + side * 4)], fill=OUTLINE, width=lw + 2)
        brows(0.8)
        draw.line([(cx - r * 0.3, cy + r * 0.45), (cx + r * 0.3, cy + r * 0.35)], fill=OUTLINE, width=lw + 2)
    elif kind == "sad":
        eye(cx - ex, cy - ey, 1.0)
        eye(cx + ex, cy - ey, 1.0)
        brows(-0.9)
        draw.arc((cx - r * 0.38, cy + r * 0.35, cx + r * 0.38, cy + r * 0.85), 200, 340, fill=OUTLINE, width=lw + 2)
        draw.ellipse((cx + ex - 6, cy + 4, cx + ex + 12, cy + 34), fill=(90, 170, 255))
    elif kind == "laugh":
        for side in (-1, 1):
            draw.arc((cx + side * ex - er, cy - ey - er, cx + side * ex + er, cy - ey + er), 200, 340, fill=OUTLINE, width=lw + 2)
        draw.chord((cx - r * 0.5, cy + r * 0.05, cx + r * 0.5, cy + r * 0.75), 0, 180, fill=(90, 30, 30), outline=OUTLINE, width=lw)
    elif kind == "awkward":
        eye(cx - ex, cy - ey, 0.9)
        eye(cx + ex, cy - ey, 0.9)
        brows(-0.3)
        pts = [(cx - r * 0.35 + i * r * 0.14, cy + r * 0.45 + (8 if i % 2 else -8)) for i in range(6)]
        draw.line(pts, fill=OUTLINE, width=lw + 1)
        draw.ellipse((cx + r * 0.62, cy - r * 0.55, cx + r * 0.8, cy - r * 0.25), fill=(120, 190, 255), outline=OUTLINE, width=3)
    elif kind == "dizzy":
        for side in (-1, 1):
            x, y = cx + side * ex, cy - ey
            for k in range(3):
                rr = er * (1.2 - k * 0.35)
                draw.arc((x - rr, y - rr, x + rr, y + rr), k * 60, k * 60 + 270, fill=OUTLINE, width=lw)
        draw.ellipse((cx - r * 0.12, cy + r * 0.32, cx + r * 0.22, cy + r * 0.58), fill=(90, 30, 30), outline=OUTLINE, width=lw)
    elif kind == "smirk":
        eye(cx - ex, cy - ey, 0.95)
        eye(cx + ex, cy - ey, 0.95)
        draw.line([(cx - ex - er, cy - ey - er * 0.2), (cx - ex + er, cy - ey - er * 0.2)], fill=color, width=int(er))
        draw.line([(cx + ex - er, cy - ey - er * 0.2), (cx + ex + er, cy - ey - er * 0.2)], fill=color, width=int(er))
        brows(0.3, r * 0.05)
        draw.arc((cx - r * 0.1, cy + r * 0.15, cx + r * 0.5, cy + r * 0.6), 20, 150, fill=OUTLINE, width=lw + 2)
    else:  # happy
        eye(cx - ex, cy - ey, 1.0)
        eye(cx + ex, cy - ey, 1.0)
        draw.arc((cx - r * 0.45, cy + r * 0.0, cx + r * 0.45, cy + r * 0.65), 20, 160, fill=OUTLINE, width=lw + 3)


@lru_cache(maxsize=64)
def render_sticker(category: str, caption: str, size: int = 520) -> Image.Image:
    """RGBA-стикер: лицо-реакция и подпись в «плашке»."""
    spec = REACTIONS[category]
    W, H = size, int(size * 1.12)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(size * 0.3)
    cx, cy = W // 2, int(r * 1.12)
    _face(d, cx, cy, r, spec["face"], spec["color"])
    # подпись
    f = font(int(size * 0.13))
    for fs in range(int(size * 0.13), 20, -4):
        f = font(fs)
        if d.textlength(caption, font=f) < W * 0.92:
            break
    tw = d.textlength(caption, font=f)
    bx0, by0 = (W - tw) / 2 - 26, cy + r + 18
    bx1, by1 = (W + tw) / 2 + 26, by0 + f.size * 1.35
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=22, fill="white", outline=OUTLINE, width=6)
    d.text(((W - tw) / 2, by0 + f.size * 0.12), caption, font=f, fill=OUTLINE)
    # мягкая тень
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    shadow.putalpha(img.getchannel("A").point(lambda a: int(a * 0.55)).filter(ImageFilter.GaussianBlur(10)))
    out = Image.new("RGBA", (W + 20, H + 20), (0, 0, 0, 0))
    out.alpha_composite(shadow, (14, 16))
    out.alpha_composite(img, (0, 0))
    return out


def user_meme(assets_dir: Path, category: str, seed: int) -> Image.Image | None:
    folder = assets_dir / "memes" / category
    files = sorted([p for p in folder.glob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]) \
        if folder.exists() else []
    if not files:
        return None
    img = Image.open(random.Random(seed).choice(files)).convert("RGBA")
    img.thumbnail((560, 560))
    return img


def animate(sticker: Image.Image, anim: str, t: float, dur: float) -> tuple[float, float, float, float]:
    """Возвращает (scale, angle, dx, dy) для момента t внутри появления мема (0..dur)."""
    t_in, t_out = 0.18, 0.16
    if t < t_in:
        p = t / t_in
    elif t > dur - t_out:
        p = max(0.0, (dur - t) / t_out)
    else:
        p = 1.0
    ease = 1 - (1 - p) ** 3
    overshoot = 1 + 0.12 * math.sin(min(1.0, t / (t_in * 1.8)) * math.pi) if t < t_in * 1.8 else 1.0
    scale, angle, dx, dy = ease * overshoot, -4.0, 0.0, 0.0
    if anim == "slide":
        dx = (1 - ease) * 700
    elif anim == "drop":
        dy = -(1 - ease) * 600
    elif anim == "bounce":
        dy = -abs(math.sin(t * 9)) * 22 * (1 if t < dur - t_out else 0)
    elif anim == "spin":
        angle = -4 + (1 - ease) * 180
    elif anim == "shake":
        dx = math.sin(t * 60) * 10 * max(0, 1 - t / 0.6)
    if anim != "spin":
        angle += math.sin(t * 3.0) * 2.0
    return max(0.0, scale), angle, dx, dy
