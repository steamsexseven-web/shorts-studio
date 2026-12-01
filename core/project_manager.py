"""Папка проекта ролика: хранение промежуточных результатов и состояния этапов.

projects/video_001/
    project.json        параметры (тема, длительность, голос)
    state.json          какие этапы завершены
    research.json  sources.json  script.json  script.txt
    voice.wav  words.json  scenes.json  timeline.json
    assets/  audio/  subtitles/  qc/
    preview.mp4  final.mp4  quality_report.json  description.txt
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.utils import get_logger, load_json, save_json


@dataclass
class Project:
    path: Path

    # ------------------------------------------------------------ создание
    @classmethod
    def create(cls, projects_dir: Path, topic: str, **params: Any) -> "Project":
        projects_dir.mkdir(parents=True, exist_ok=True)
        nums = [int(m.group(1)) for p in projects_dir.iterdir() if (m := re.match(r"video_(\d+)$", p.name))]
        path = projects_dir / f"video_{(max(nums) + 1) if nums else 1:03d}"
        for sub in ("assets", "audio", "subtitles", "qc"):
            (path / sub).mkdir(parents=True, exist_ok=True)
        proj = cls(path)
        save_json(path / "project.json", {"topic": topic, "created": time.strftime("%Y-%m-%d %H:%M:%S"), **params})
        save_json(path / "state.json", {"stages": {}})
        return proj

    @classmethod
    def open(cls, path: Path) -> "Project":
        path = Path(path)
        if not (path / "project.json").exists():
            raise FileNotFoundError(f"{path} не похож на папку проекта (нет project.json)")
        return cls(path)

    # ------------------------------------------------------------ доступ
    @property
    def params(self) -> dict:
        return load_json(self.path / "project.json", {})

    def update_params(self, **kw: Any) -> None:
        p = self.params
        p.update({k: v for k, v in kw.items() if v is not None})
        save_json(self.path / "project.json", p)

    @property
    def topic(self) -> str:
        return self.params.get("topic", "")

    def file(self, name: str) -> Path:
        return self.path / name

    def load(self, name: str, default: Any = None) -> Any:
        return load_json(self.path / name, default)

    def save(self, name: str, data: Any) -> None:
        save_json(self.path / name, data)

    @property
    def log(self):
        return get_logger("studio", self.path / "pipeline.log")

    # ------------------------------------------------------------ состояние этапов
    def _state(self) -> dict:
        return load_json(self.path / "state.json", {"stages": {}})

    def stage_done(self, stage: str) -> bool:
        return self._state()["stages"].get(stage, {}).get("status") == "done"

    def mark(self, stage: str, status: str, **info: Any) -> None:
        st = self._state()
        st["stages"][stage] = {"status": status, "time": time.strftime("%Y-%m-%d %H:%M:%S"), **info}
        save_json(self.path / "state.json", st)

    def reset_from(self, stage: str, order: list[str]) -> None:
        """Сбрасывает этап и все последующие, чтобы пересоздать их."""
        st = self._state()
        if stage in order:
            for s in order[order.index(stage):]:
                st["stages"].pop(s, None)
        save_json(self.path / "state.json", st)

    def stages(self) -> dict:
        return self._state()["stages"]
