"""Собственный монтажный движок: собирает каждый кадр из планов, переходов и графики.

Рендер идёт кадр за кадром (Pillow, только CPU) и передаётся в FFmpeg через pipe —
без промежуточных файлов и без тяжёлых нейросетей.
"""
from __future__ import annotations

import math
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from editing import transitions
from editing.camera_effects import camera_state
from editing.motion_graphics import apply_vignette, draw_highlight, draw_text_pop, light_leak, render_card
from editing.subtitles import SubtitleRenderer
from memes.meme_engine import animate, render_sticker, user_meme


class Compositor:
    def __init__(self, project_dir: Path, timeline: dict, settings):
        self.dir = Path(project_dir)
        self.tl = timeline
        self.s = settings
        self.W, self.H = settings.width, settings.height
        self.sc = self.W / 1080
        self.shots = timeline["shots"]
        self.subs = SubtitleRenderer(self.W, self.H, settings.subtitle_y, settings.subtitle_uppercase)
        self._res: OrderedDict[int, dict] = OrderedDict()
        self._meme_img: dict[int, Image.Image] = {}
        self.last_focus_xy: tuple[float, float] | None = None
        import json, hashlib
        self.signature = hashlib.sha1(json.dumps([timeline, settings.width, settings.height, settings.fps],
                                                 sort_keys=True, default=str).encode()).hexdigest()[:16]

    # ------------------------------------------------------------------ ресурсы плана
    def _resources(self, i: int) -> dict:
        if i in self._res:
            self._res.move_to_end(i)
            return self._res[i]
        sh = self.shots[i]
        res: dict = {}
        if sh["kind"] == "image":
            img = Image.open(self.dir / sh["asset"]).convert("RGB")
            w, h = img.size
            s_cover = max(self.W / w, self.H / h)
            limit = s_cover * 1.45
            if limit < 1.0:  # уменьшаем исходник до нужного разрешения — быстрее рендер
                img = img.resize((max(2, int(w * limit)), max(2, int(h * limit))), Image.LANCZOS)
            res["img"] = img
            if sh.get("layout") == "card":
                bw, bh = self.W // 4, self.H // 4
                k = max(bw / img.width, bh / img.height)
                small = img.resize((max(1, int(img.width * k)) + 2, max(1, int(img.height * k)) + 2), Image.BILINEAR)
                left, top = (small.width - bw) // 2, (small.height - bh) // 2
                bg = small.crop((left, top, left + bw, top + bh)).filter(ImageFilter.GaussianBlur(7))
                bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.45)
                res["bg"] = bg
                cw = int(self.W * 0.9)
                ch = int(cw * img.height / img.width)
                ch = max(int(self.H * 0.27), min(int(self.H * 0.5), ch))
                res["card_size"] = (cw, ch)
                rad = int(30 * self.sc)
                mask = Image.new("L", (cw, ch), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw - 1, ch - 1), radius=rad, fill=255)
                res["mask"] = mask
                pad = int(40 * self.sc)
                sh_img = Image.new("L", (cw + pad * 2, ch + pad * 2), 0)
                ImageDraw.Draw(sh_img).rounded_rectangle((pad, pad + 12, pad + cw, pad + ch + 12), radius=rad, fill=170)
                res["shadow"] = sh_img.filter(ImageFilter.GaussianBlur(18 * self.sc))
                res["shadow_pad"] = pad
                border = Image.new("L", (cw, ch), 0)
                ImageDraw.Draw(border).rounded_rectangle((0, 0, cw - 1, ch - 1), radius=rad, outline=255,
                                                         width=max(3, int(6 * self.sc)))
                res["border"] = border
        self._res[i] = res
        while len(self._res) > 4:
            self._res.popitem(last=False)
        return res

    # ------------------------------------------------------------------ камера
    def _view(self, img: Image.Image, bw: int, bh: int, st: dict) -> tuple[Image.Image, tuple]:
        w, h = img.size
        rot = st.get("rot", 0.0)
        k = max(bw / w, bh / h) * st["zoom"] * (1 + abs(rot) * 0.025)
        hw, hh = bw / (2 * k), bh / (2 * k)
        cx = min(max(st["u"] * w, hw), w - hw) if hw < w / 2 else w / 2
        cy = min(max(st["v"] * h, hh), h - hh) if hh < h / 2 else h / 2
        cx -= st.get("sx", 0.0) / k
        cy -= st.get("sy", 0.0) / k
        r = math.radians(rot)
        a, b = math.cos(r) / k, math.sin(r) / k
        d, e = -math.sin(r) / k, math.cos(r) / k
        c = cx - a * bw / 2 - b * bh / 2
        f = cy - d * bw / 2 - e * bh / 2
        out = img.transform((bw, bh), Image.AFFINE, (a, b, c, d, e, f), Image.BILINEAR)
        blur = st.get("blur", 0.0)
        if blur > 0.6:
            q = 1 + blur / 2.5
            out = out.resize((max(1, int(bw / q)), max(1, int(bh / q))), Image.BILINEAR).resize((bw, bh), Image.BILINEAR)
        return out, (cx, cy, k)

    def render_shot(self, i: int, t: float) -> Image.Image:
        sh = self.shots[i]
        lt = t - sh["start"]
        dur = sh["end"] - sh["start"]
        if sh["kind"] == "card":
            return render_card(self.W, self.H, self.tl.get("mood", "curious"), sh.get("card_text", ""),
                               sh.get("card_sub", ""), max(0.0, lt), dur, sh.get("card_style", "text_card"))
        res = self._resources(i)
        img = res["img"]
        focus = tuple(sh.get("focus") or (0.5, 0.5))
        st = camera_state(sh.get("camera", "zoom_in"), lt, dur, focus, sh.get("punches"), self.sc)
        if sh.get("layout") != "card":
            frame, (cx, cy, k) = self._view(img, self.W, self.H, st)
            self.last_focus_xy = ((focus[0] * img.width - cx) * k + self.W / 2, (focus[1] * img.height - cy) * k + self.H / 2)
            return frame
        # карточка: размытый фон + фото в рамке со своей камерой (параллакс)
        bg = res["bg"]
        bst = {"zoom": 1.12, "u": 0.5 + st.get("bg_dx", 0) / (self.W * 4), "v": 0.5 + st.get("bg_dy", 0) / (self.H * 4),
               "rot": 0, "sx": 0, "sy": 0}
        frame, _ = self._view(bg, self.W, self.H, bst)
        cw, ch = res["card_size"]
        inner = dict(st)
        inner["sx"] = inner["sy"] = 0.0
        card, (cx, cy, k) = self._view(img, cw, ch, inner)
        x0 = (self.W - cw) // 2 + int(st.get("sx", 0))
        drift = -int(18 * self.sc * min(1.0, max(0.0, lt / max(dur, 0.1))))
        y0 = int(self.H * 0.36) - ch // 2 + drift + int(st.get("sy", 0))
        pad = res["shadow_pad"]
        frame.paste((0, 0, 0), (x0 - pad, y0 - pad), res["shadow"])
        frame.paste(card, (x0, y0), res["mask"])
        frame.paste((255, 255, 255), (x0, y0), res["border"])
        self.last_focus_xy = (x0 + (focus[0] * img.width - cx) * k + cw / 2, y0 + (focus[1] * img.height - cy) * k + ch / 2)
        return frame

    # ------------------------------------------------------------------ кадр целиком
    def _shot_index(self, t: float) -> int:
        for i, sh in enumerate(self.shots):
            if t < sh["end"]:
                return i
        return len(self.shots) - 1

    def render(self, t: float) -> Image.Image:
        i = self._shot_index(t)
        frame = None
        # переход в текущий план
        if i > 0:
            tr = self.shots[i].get("transition_in", "cut")
            d = transitions.duration(tr)
            if d and t < self.shots[i]["start"] + d / 2:
                p = (t - (self.shots[i]["start"] - d / 2)) / d
                frame = transitions.apply(tr, self.render_shot(i - 1, t), self.render_shot(i, t), p, seed=i)
        # переход в следующий план
        if frame is None and i + 1 < len(self.shots):
            tr = self.shots[i + 1].get("transition_in", "cut")
            d = transitions.duration(tr)
            if d and t >= self.shots[i + 1]["start"] - d / 2:
                p = (t - (self.shots[i + 1]["start"] - d / 2)) / d
                frame = transitions.apply(tr, self.render_shot(i, t), self.render_shot(i + 1, t), p, seed=i + 1)
        if frame is None:
            frame = self.render_shot(i, t)
        frame = frame.convert("RGB") if frame.mode != "RGB" else frame

        apply_vignette(frame)
        for a, b in self.tl.get("light_leaks", []):
            if a <= t < b:
                light_leak(frame, math.sin(math.pi * (t - a) / max(0.01, b - a)))

        for ac in self.tl.get("accents", []):
            if ac["start"] <= t < ac["end"]:
                lt = t - ac["start"]
                if ac["type"] == "text_pop":
                    draw_text_pop(frame, ac["text"], lt, ac["end"] - ac["start"])
                elif self.last_focus_xy:
                    fx, fy = self.last_focus_xy
                    fx = min(max(fx, self.W * 0.2), self.W * 0.8)
                    fy = min(max(fy, self.H * 0.15), self.H * 0.55)
                    draw_highlight(frame, fx, fy, lt, ac["end"] - ac["start"], ac["type"] == "arrow", ac["text"])

        for mi, m in enumerate(self.tl.get("memes", [])):
            if m["start"] <= t < m["end"]:
                self._draw_meme(frame, mi, m, t - m["start"])

        self.subs.draw(frame, self.tl["subtitles"], t)
        return frame

    def _draw_meme(self, frame: Image.Image, mi: int, m: dict, lt: float) -> None:
        if mi not in self._meme_img:
            img = user_meme(self.s.assets_dir, m["category"], mi) or render_sticker(m["category"], m["caption"])
            size = int(self.W * 0.46)
            k = size / img.width
            self._meme_img[mi] = img.resize((size, int(img.height * k)), Image.LANCZOS)
        spr = self._meme_img[mi]
        scale, angle, dx, dy = animate(spr, m["anim"], lt, m["end"] - m["start"])
        if scale <= 0.03:
            return
        s = spr.resize((max(1, int(spr.width * scale)), max(1, int(spr.height * scale))), Image.BILINEAR)
        if abs(angle) > 0.3:
            s = s.rotate(angle, resample=Image.BILINEAR, expand=True)
        cx = self.W * (0.70 if m.get("position") == "upper_right" else 0.30) + dx * self.sc
        cy = self.H * 0.2 + dy * self.sc
        frame.paste(s, (int(cx - s.width / 2), int(cy - s.height / 2)), s)
