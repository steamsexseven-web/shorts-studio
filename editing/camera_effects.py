"""Движения камеры. Каждая функция возвращает состояние «виртуальной камеры» в момент t.

Состояние: zoom (1 = кадр точно покрывает экран), u/v — центр кадра в долях исходника,
rot — наклон (градусы), blur — размытие (фокус), sx/sy — тряска в пикселях.
"""
from __future__ import annotations

import math


def ease_in_out(p: float) -> float:
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def ease_out_expo(p: float) -> float:
    p = min(1.0, max(0.0, p))
    return 1.0 if p >= 1 else 1 - 2 ** (-10 * p)


def ease_out_back(p: float, s: float = 1.6) -> float:
    p = min(1.0, max(0.0, p)) - 1
    return p * p * ((s + 1) * p + s) + 1


def _lerp(a: float, b: float, p: float) -> float:
    return a + (b - a) * p


def _shake(t: float, amp: float, seed: float = 0.0) -> tuple[float, float]:
    return (amp * (math.sin(t * 71 + seed) * 0.6 + math.sin(t * 43 + 1.3 + seed) * 0.4),
            amp * (math.sin(t * 59 + 2.1 + seed) * 0.6 + math.sin(t * 37 + 0.4 + seed) * 0.4))


def camera_state(cam: str, t: float, dur: float, focus: tuple[float, float],
                 punches: list[float] | None = None, scale: float = 1.0) -> dict:
    """t — время от начала плана, dur — длительность плана."""
    p = 0.0 if dur <= 0 else min(1.05, max(-0.05, t / dur))
    pe = ease_in_out(p)
    fx, fy = focus
    st = {"zoom": 1.0, "u": 0.5, "v": 0.5, "rot": 0.0, "blur": 0.0, "sx": 0.0, "sy": 0.0, "bg_dx": 0.0, "bg_dy": 0.0}
    if cam == "zoom_in":
        st.update(zoom=_lerp(1.0, 1.18, pe), u=_lerp(0.5, fx, pe), v=_lerp(0.5, fy, pe))
    elif cam == "zoom_out":
        st.update(zoom=_lerp(1.24, 1.02, pe), u=_lerp(fx, 0.5, pe), v=_lerp(fy, 0.5, pe))
    elif cam == "smooth_zoom":
        st.update(zoom=_lerp(1.04, 1.13, p), u=_lerp(0.5, fx, p * 0.5), v=_lerp(0.5, fy, p * 0.5))
    elif cam == "quick_zoom":
        q = ease_out_expo(t / 0.38) if t > 0 else 0.0
        st.update(zoom=_lerp(1.0, 1.22, q) + 0.05 * p, u=_lerp(0.5, fx, q), v=_lerp(0.5, fy, q))
    elif cam == "pan_left":
        st.update(zoom=1.06, u=_lerp(0.82, 0.18, pe), v=_lerp(0.5, fy, 0.5))
    elif cam == "pan_right":
        st.update(zoom=1.06, u=_lerp(0.18, 0.82, pe), v=_lerp(0.5, fy, 0.5))
    elif cam == "tilt":
        up = fy < 0.5
        st.update(zoom=1.14, u=_lerp(0.5, fx, 0.4), v=_lerp(0.68, 0.32, pe) if up else _lerp(0.32, 0.68, pe),
                  rot=_lerp(-1.2, 1.2, pe))
    elif cam == "parallax":
        st.update(zoom=_lerp(1.06, 1.14, pe), u=_lerp(0.44, 0.56, pe), v=_lerp(0.5, fy, 0.3),
                  bg_dx=_lerp(40, -40, pe) * scale, bg_dy=_lerp(-25, 25, pe) * scale)
    elif cam == "focus_shift":
        st.update(zoom=_lerp(1.05, 1.14, pe), u=_lerp(0.5, fx, pe), v=_lerp(0.5, fy, pe),
                  blur=max(0.0, 14 * (1 - t / 0.5)) * scale)
    elif cam == "shake":
        st.update(zoom=1.12, u=_lerp(0.5, fx, 0.5), v=_lerp(0.5, fy, 0.5))
        amp = 14 * max(0.0, 1 - t / 0.6) * scale
        st["sx"], st["sy"] = _shake(t, amp)
    else:
        st.update(zoom=_lerp(1.02, 1.1, pe))

    # «панч-ины» на ключевых словах: резкое приближение + короткая тряска
    for tp in punches or []:
        if t >= tp:
            k = ease_out_expo((t - tp) / 0.12)
            st["zoom"] *= 1 + 0.07 * k
            amp = 9 * max(0.0, 1 - (t - tp) / 0.22) * scale
            if amp > 0:
                dx, dy = _shake(t, amp, tp)
                st["sx"] += dx
                st["sy"] += dy
    return st
