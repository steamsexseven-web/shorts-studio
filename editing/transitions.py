"""Переходы между планами. Каждый принимает кадры A (уходящий) и B (входящий) и прогресс p∈[0,1]."""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

DURATIONS = {
    "cut": 0.0, "match_cut": 0.0, "flash": 0.24, "zoom": 0.30, "whip": 0.28, "motion_blur": 0.26,
    "directional_blur": 0.30, "glitch": 0.22, "mask": 0.40, "speed": 0.30,
}


def duration(kind: str) -> float:
    return DURATIONS.get(kind, 0.0)


def _ease(p: float) -> float:
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def _hblur(img: Image.Image, k: int) -> Image.Image:
    if k <= 1:
        return img
    W, H = img.size
    return img.resize((max(1, W // k), H), Image.BILINEAR).resize((W, H), Image.BILINEAR)


def _vblur(img: Image.Image, k: int) -> Image.Image:
    if k <= 1:
        return img
    W, H = img.size
    return img.resize((W, max(1, H // k)), Image.BILINEAR).resize((W, H), Image.BILINEAR)


def _zoom(img: Image.Image, z: float) -> Image.Image:
    W, H = img.size
    a = 1 / z
    return img.transform((W, H), Image.AFFINE, (a, 0, W / 2 - a * W / 2, 0, a, H / 2 - a * H / 2), Image.BILINEAR)


def _shift(img: Image.Image, dx: int, dy: int) -> Image.Image:
    return ImageChops.offset(img, dx, dy)


def apply(kind: str, A: Image.Image, B: Image.Image, p: float, seed: int = 0) -> Image.Image:
    W, H = A.size
    p = min(1.0, max(0.0, p))
    if kind in ("cut", "match_cut") or kind not in DURATIONS:
        return A if p < 0.5 else B
    if kind == "flash":
        white = Image.new("RGB", (W, H), (255, 255, 255))
        if p < 0.45:
            return Image.blend(A, white, (p / 0.45) ** 2 * 0.95)
        return Image.blend(white, B, min(1.0, (p - 0.45) / 0.55) ** 0.7)
    if kind == "zoom":
        if p < 0.5:
            q = _ease(p * 2)
            return _vblur(_hblur(_zoom(A, 1 + 0.6 * q), 1 + int(10 * q)), 1 + int(6 * q))
        q = _ease((p - 0.5) * 2)
        return _vblur(_hblur(_zoom(B, 1.6 - 0.6 * q), 1 + int(10 * (1 - q))), 1 + int(6 * (1 - q)))
    if kind in ("whip", "motion_blur"):
        horiz = kind == "whip"
        span = W if horiz else H
        if p < 0.5:
            q = _ease(p * 2)
            img, off = A, -int(q * span * 0.45)
        else:
            q = 1 - _ease((p - 0.5) * 2)
            img, off = B, int(q * span * 0.45)
        k = 1 + int(28 * math.sin(math.pi * p))
        moved = _shift(img, off, 0) if horiz else _shift(img, 0, off)
        return _hblur(moved, k) if horiz else _vblur(moved, k)
    if kind == "directional_blur":
        k = 1 + int(14 * math.sin(math.pi * p))
        a = _vblur(_hblur(_shift(A, int(-p * 90), int(-p * 160)), k), k)
        b = _vblur(_hblur(_shift(B, int((1 - p) * 90), int((1 - p) * 160)), k), k)
        return Image.blend(a, b, _ease(p))
    if kind == "speed":
        k = 1 + int(16 * math.sin(math.pi * p))
        a = _zoom(A, 1 + 0.25 * p)
        b = _zoom(B, 1.25 - 0.25 * p)
        return _vblur(Image.blend(a, b, _ease((p - 0.2) / 0.6)), k)
    if kind == "glitch":
        rng = random.Random(seed * 1000 + int(p * 12))
        base = A if p < 0.5 else B
        amp = math.sin(math.pi * p)
        r, g, b = base.split()
        off = int(26 * amp)
        img = Image.merge("RGB", (ImageChops.offset(r, off, 0), g, ImageChops.offset(b, -off, 0)))
        arr = np.asarray(img).copy()
        for _ in range(int(8 * amp) + 1):
            y = rng.randrange(0, H - 10)
            h = rng.randrange(6, max(8, H // 14))
            dx = rng.randrange(-int(W * 0.12 * amp) - 1, int(W * 0.12 * amp) + 2)
            arr[y:y + h] = np.roll(arr[y:y + h], dx, axis=1)
        if amp > 0.6:
            y = rng.randrange(0, H - 4)
            arr[y:y + 3] = 255
        return Image.fromarray(arr)
    if kind == "mask":
        q = _ease(p)
        R = int(q * math.hypot(W, H) / 2 + 1)
        mask = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(mask)
        cx, cy = W // 2, int(H * 0.42)
        d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=255)
        out = A.copy()
        out.paste(B, (0, 0), mask)
        if 0.02 < q < 0.98:
            ring = ImageDraw.Draw(out)
            ring.ellipse((cx - R, cy - R, cx + R, cy + R), outline=(255, 255, 255), width=max(3, W // 180))
        return out
    return B
