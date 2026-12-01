"""Загрузка, кэширование, оценка качества и учёт лицензий визуальных материалов."""
from __future__ import annotations

import shutil
from io import BytesIO
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageFile, ImageFilter, ImageOps

ImageFile.LOAD_TRUNCATED_IMAGES = True  # частично повреждённые файлы не роняют конвейер

from config import Settings
from core.utils import load_json, log, save_json, stable_hash
from visuals.image_search import ImageCandidate, ImageSearch

MAX_SIDE = 2400  # больше не нужно даже для панорам — экономим память и время


def image_quality(img: Image.Image) -> dict:
    """Метрики для отбраковки: тёмные, пересвеченные, плоские, низкого разрешения."""
    small = ImageOps.exif_transpose(img).convert("L").resize((160, int(160 * img.height / max(1, img.width))))
    a = np.asarray(small, dtype=np.float32)
    edges = np.asarray(small.filter(ImageFilter.FIND_EDGES), dtype=np.float32)
    # доля почти однотонных строк — признак рамок, сканов с полями, текста на белом
    row_std = a.std(axis=1)
    return {
        "brightness": float(a.mean()),
        "contrast": float(a.std()),
        "detail": float(edges.mean()),
        "flat_rows": float((row_std < 6).mean()),
        "megapixels": img.width * img.height / 1e6,
    }


def quality_ok(q: dict) -> tuple[bool, str]:
    if q["brightness"] < 28:
        return False, "слишком тёмное"
    if q["brightness"] > 235:
        return False, "пересвечено/белый фон"
    if q["contrast"] < 18:
        return False, "низкий контраст"
    if q["flat_rows"] > 0.45:
        return False, "много пустых полей (скан/рамка)"
    if q["megapixels"] < 0.3:
        return False, "низкое разрешение"
    return True, ""


def saliency_focus(img: Image.Image) -> tuple[float, float]:
    """Где на картинке «самое интересное» (по плотности деталей) — туда наводим камеру."""
    g = img.convert("L").resize((48, max(8, int(48 * img.height / max(1, img.width)))))
    e = np.asarray(g.filter(ImageFilter.FIND_EDGES), dtype=np.float32)
    e = np.asarray(Image.fromarray(e.astype(np.uint8)).filter(ImageFilter.GaussianBlur(4)), dtype=np.float32)
    h, w = e.shape
    yy, xx = np.mgrid[0:h, 0:w]
    center_bias = 1.0 - 0.6 * (((xx / w) - 0.5) ** 2 + ((yy / h) - 0.5) ** 2)
    e = e * center_bias
    y, x = np.unravel_index(int(e.argmax()), e.shape)
    return round(float(x / w), 3), round(float(y / h), 3)


class AssetManager:
    def __init__(self, settings: Settings, project_dir: Path):
        self.s = settings
        self.project_dir = project_dir
        self.dir = project_dir / "assets"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cache = settings.cache_dir / "downloads"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.search = ImageSearch(settings)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = settings.user_agent
        self.credits_file = project_dir / "credits.json"
        self.credits: dict = load_json(self.credits_file, {})
        self.rejected: set[str] = set(load_json(project_dir / "rejected_assets.json", []))

    # ------------------------------------------------------------------ загрузка
    def download(self, url: str) -> Path | None:
        ext = ".png" if url.lower().endswith(".png") else ".jpg"
        path = self.cache / f"{stable_hash(url)}{ext}"
        if path.exists() and path.stat().st_size > 0:
            return path
        try:
            r = self.session.get(url, timeout=40)
            r.raise_for_status()
            img = Image.open(BytesIO(r.content))
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            if max(img.size) > MAX_SIDE:
                img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
            if img.mode == "RGBA":
                bg = Image.new("RGB", img.size, (20, 20, 24))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            img.save(path, quality=92)
            return path
        except Exception as e:
            log.warning(f"Не удалось загрузить {url[:90]}: {e}")
            return None

    def fetch_for_queries(self, queries: list[str], need: int, used: set[str], allow_maps: bool = False) -> list[dict]:
        """Находит до need подходящих изображений по списку запросов."""
        picked: list[dict] = []
        for q in queries:
            if len(picked) >= need:
                break
            for cand in self.search.search(q, limit=12, allow_maps=allow_maps):
                if len(picked) >= need:
                    break
                if cand.url in used or cand.url in self.rejected:
                    continue
                path = self.download(cand.thumb_url or cand.url)
                if not path:
                    continue
                try:
                    with Image.open(path) as im:
                        im.load()
                        q_metrics = image_quality(im)
                        ok, why = quality_ok(q_metrics)
                        focus = saliency_focus(im)
                        size = im.size
                except Exception as e:
                    log.warning(f"Битый файл {cand.title}: {e}")
                    path.unlink(missing_ok=True)
                    self.rejected.add(cand.url)
                    continue
                if not ok:
                    self.rejected.add(cand.url)
                    continue
                local = self.dir / path.name
                if not local.exists():
                    shutil.copy2(path, local)
                used.add(cand.url)
                rec = {"file": f"assets/{local.name}", "source_url": cand.url, "width": size[0], "height": size[1],
                       "focus": focus, "quality": q_metrics, "title": cand.title, "author": cand.author,
                       "license": cand.license, "page_url": cand.page_url, "provider": cand.provider, "query": q}
                self.credits[local.name] = {k: rec[k] for k in ("title", "author", "license", "page_url", "provider")}
                picked.append(rec)
        save_json(self.credits_file, self.credits)
        save_json(self.project_dir / "rejected_assets.json", sorted(self.rejected))
        return picked

    def local_asset(self, file_path: Path, title: str = "", license: str = "own") -> dict:
        local = self.dir / file_path.name
        if not local.exists():
            shutil.copy2(file_path, local)
        with Image.open(local) as im:
            size, focus = im.size, saliency_focus(im)
        self.credits[local.name] = {"title": title or file_path.stem, "author": "пользователь", "license": license,
                                    "page_url": "", "provider": "local"}
        save_json(self.credits_file, self.credits)
        return {"file": f"assets/{local.name}", "width": size[0], "height": size[1], "focus": focus,
                "license": license, "provider": "local", "title": title}

    def reject(self, source_url: str) -> None:
        self.rejected.add(source_url)
        save_json(self.project_dir / "rejected_assets.json", sorted(self.rejected))
