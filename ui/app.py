"""Веб-интерфейс Shorts Studio (Gradio).

Запуск:  python -m ui.app   → откройте http://127.0.0.1:7860
"""
from __future__ import annotations

import queue
import threading

import gradio as gr

from config import VOICES, get_settings
from core.orchestrator import Orchestrator
from core.pipeline import STAGES
from core.project_manager import Project

STAGE_NAMES = {
    "research": "Исследование темы", "script": "Сценарий", "voice": "Озвучка", "visuals": "Визуальные материалы",
    "memes": "Мемы", "timeline": "Монтажный план", "audio": "Звук и музыка", "render": "Рендер",
    "qc": "Контроль качества", "export": "Экспорт",
}


def produce(topic, duration, voice, preview, angle):
    if not topic or not topic.strip():
        yield "Введите тему ролика", "", None, None, None, None
        return
    events: queue.Queue = queue.Queue()
    s = get_settings()
    orch = Orchestrator(s, progress=lambda st, f, m: events.put((st, f, m)))
    project = orch.new_project(topic.strip(), int(duration), voice, angle=angle or "")
    state = {"done": False, "error": None}

    def work():
        try:
            orch.run(project, preview=preview)
        except Exception as e:  # показываем ошибку в интерфейсе
            state["error"] = str(e)
        state["done"] = True
        events.put(None)

    threading.Thread(target=work, daemon=True).start()
    log_lines: list[str] = [f"Проект: {project.path}"]
    while True:
        ev = events.get()
        if ev is not None:
            st, f, m = ev
            log_lines.append(f"{STAGE_NAMES.get(st, st)} — {f * 100:.0f}% {m}")
        script_txt = project.file("script.txt").read_text(encoding="utf-8") if project.file("script.txt").exists() else ""
        gallery = [str(project.path / s["asset"]) for s in project.load("shots.json", []) if s.get("asset")]
        preview_v = str(project.file("preview.mp4")) if project.file("preview.mp4").exists() else None
        final_v = str(project.file("final.mp4")) if project.file("final.mp4").exists() and project.stage_done("export") else None
        qc = project.load("quality_report.json")
        qc_txt = None
        if qc:
            qc_txt = f"Оценка: {qc['score']}/100\n" + "\n".join(f"[{i['level']}] {i['message']}" for i in qc["issues"])
        if ev is None:
            if state["error"]:
                log_lines.append(f"ОШИБКА: {state['error']}")
            yield "\n".join(log_lines[-40:]), script_txt, gallery, preview_v, final_v, qc_txt
            return
        yield "\n".join(log_lines[-40:]), script_txt, gallery, preview_v, final_v, qc_txt


def build() -> gr.Blocks:
    with gr.Blocks(title="Shorts Studio") as demo:
        gr.Markdown("# Shorts Studio\nВведите тему — студия исследует её, напишет сценарий, озвучит, смонтирует и выдаст готовый MP4.")
        with gr.Row():
            with gr.Column(scale=1):
                topic = gr.Textbox(label="Тема видео", placeholder="Почему люди перестали летать на Луну?")
                angle = gr.Textbox(label="Угол подачи (необязательно)")
                duration = gr.Slider(30, 75, value=50, step=5, label="Длительность, c")
                voice = gr.Dropdown(choices=list(VOICES.keys()), value=get_settings().voice, label="Голос")
                preview = gr.Checkbox(value=True, label="Сначала быстрый черновик")
                go = gr.Button("Создать ролик", variant="primary")
                log = gr.Textbox(label="Этапы", lines=16)
            with gr.Column(scale=1):
                script = gr.Textbox(label="Сценарий", lines=14)
                gallery = gr.Gallery(label="Визуальные материалы", columns=4, height=260)
            with gr.Column(scale=1):
                prev = gr.Video(label="Черновик")
                final = gr.Video(label="Готовый ролик")
                qc = gr.Textbox(label="Контроль качества", lines=8)
        go.click(produce, [topic, duration, voice, preview, angle], [log, script, gallery, prev, final, qc])
    return demo


if __name__ == "__main__":
    build().queue().launch()
