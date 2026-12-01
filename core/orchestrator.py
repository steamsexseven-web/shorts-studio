"""Оркестратор: запускает этапы по порядку, пропускает готовые, чинит ролик по отчёту QC."""
from __future__ import annotations

import time
from pathlib import Path

from config import Settings
from core.pipeline import STAGE_FUNCS, STAGES, Context, stage_render
from core.project_manager import Project
from core.utils import load_json, require_ffmpeg, save_json


class Orchestrator:
    def __init__(self, settings: Settings, progress=None):
        self.s = settings
        self.progress = progress

    def new_project(self, topic: str, duration: int | None = None, voice: str | None = None,
                    script_file: str | None = None, urls: list[str] | None = None, angle: str = "") -> Project:
        p = Project.create(self.s.projects_dir, topic, duration=duration or self.s.duration_target,
                           voice=voice or self.s.voice, urls=urls or [], angle=angle, seed=7, music_offset_db=0.0)
        if script_file:
            save_json(p.file("script_import.json"), load_json(Path(script_file)))
        return p

    def run(self, project: Project, from_stage: str | None = None, until: str | None = None,
            preview: bool = False, auto_fix: bool = True, max_fix_rounds: int = 2) -> dict:
        require_ffmpeg()
        if from_stage:
            project.reset_from(from_stage, STAGES)
        ctx = Context(project, self.s, self.progress)
        result: dict = {}
        for round_ in range(max_fix_rounds + 1):
            for stage in STAGES:
                if project.stage_done(stage):
                    continue
                if stage == "render" and preview and not project.file("preview.mp4").exists():
                    self._emit(stage, 0.0, "черновой рендер 540x960")
                    stage_render(ctx, preview=True)
                self._emit(stage, 0.0, "старт")
                project.mark(stage, "running")
                t0 = time.time()
                try:
                    out = STAGE_FUNCS[stage](ctx)
                except Exception as e:
                    project.mark(stage, "failed", error=str(e)[:500])
                    raise
                project.mark(stage, "done", seconds=round(time.time() - t0, 1))
                self._emit(stage, 1.0, "готово")
                if stage == "qc":
                    result["qc"] = out
                if stage == "export":
                    result["export"] = out
                if until and stage == until:
                    return result
            qc = project.load("quality_report.json", {})
            if not auto_fix or qc.get("passed") or round_ == max_fix_rounds:
                break
            restart = self.apply_fixes(project, qc)
            if not restart:
                break
            ctx.log.info(f"Исправляю проблемы и пересобираю с этапа «{restart}» (круг {round_ + 1})")
            project.reset_from(restart, STAGES)
        return result

    def apply_fixes(self, project: Project, qc: dict) -> str | None:
        """Переводит проблемы из отчёта в конкретные действия. Возвращает этап, с которого пересобрать."""
        restart = None
        fixes = {i.get("fix") for i in qc.get("issues", []) if i.get("fix")}
        if "replace_asset" in fixes:
            shots = {s["id"]: s for s in project.load("shots.json", [])}
            credits = project.load("credits.json", {})
            rejected = set(project.load("rejected_assets.json", []))
            visuals = project.load("visuals.json", {})
            for issue in qc["issues"]:
                sh = shots.get(issue.get("shot"))
                if issue.get("fix") == "replace_asset" and sh and sh.get("asset"):
                    for assets in visuals.values():
                        for a in assets:
                            if a["file"] == sh["asset"] and a.get("source_url"):
                                rejected.add(a["source_url"])
            save_json(project.file("rejected_assets.json"), sorted(rejected))
            restart = "visuals"
        if "change_camera" in fixes and restart is None:
            project.update_params(seed=int(project.params.get("seed", 7)) + 1)
            restart = "visuals"
        if "lower_music" in fixes:
            project.update_params(music_offset_db=float(project.params.get("music_offset_db", 0)) - 3.0)
            restart = restart or "audio"
        return restart

    def _emit(self, stage: str, frac: float, msg: str) -> None:
        if self.progress:
            self.progress(stage, frac, msg)
