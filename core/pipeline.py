"""Этапы производства ролика. Каждый этап сохраняет результат в папку проекта,
поэтому прерванную генерацию можно продолжить с того же места (--resume)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import numpy as np

from config import Settings
from core.llm import LLM
from core.project_manager import Project
from core.utils import SR, read_audio, rms_db, save_json, stable_hash, write_wav

STAGES = ["research", "script", "voice", "visuals", "memes", "timeline", "audio", "render", "qc", "export"]

Progress = Callable[[str, float, str], None]


class Context:
    def __init__(self, project: Project, settings: Settings, progress: Progress | None = None):
        self.project = project
        self.s = settings
        self.llm = LLM(settings)
        self._progress = progress
        self.log = project.log

    def progress(self, stage: str, frac: float, msg: str = "") -> None:
        if self._progress:
            self._progress(stage, frac, msg)


# ======================================================================= 1. исследование
def stage_research(ctx: Context) -> None:
    from research.fact_checker import FactChecker
    from research.search import WebResearcher

    p = ctx.project
    topic = p.topic
    params = p.params
    queries_ru, queries_en, angle = [topic], [], params.get("angle", "")
    if ctx.llm.available:
        plan = ctx.llm.complete_json(
            "Ты журналист-исследователь. Составь план поиска для познавательного ролика.",
            f"Тема: {topic}\nВерни JSON: {{\"queries_ru\": [2-3 запроса для русской Википедии], "
            f"\"queries_en\": [2-3 запроса для английской Википедии], \"angle\": \"самый интересный угол подачи\"}}",
            temperature=0.4)
        queries_ru = plan.get("queries_ru") or queries_ru
        queries_en = plan.get("queries_en") or []
        angle = angle or plan.get("angle", "")
    researcher = WebResearcher(ctx.s)
    if not queries_en:  # находим англоязычную статью через межъязыковую ссылку
        hits = researcher.wiki_search(queries_ru[0], "ru", 1)
        if hits and (en := researcher.wiki_langlink(hits[0]["title"], "ru", "en")):
            queries_en = [en]
    ctx.progress("research", 0.3, "ищу источники")
    sources = researcher.collect(queries_ru, queries_en, params.get("urls") or [])
    if not sources:
        raise RuntimeError("Не найдено ни одного источника по теме — уточните тему или передайте ссылки через --url")
    ctx.log.info(f"Источники: {', '.join(s.title for s in sources)}")

    ctx.progress("research", 0.6, "выделяю факты")
    facts = extract_facts(ctx, topic, sources, angle)
    checker = FactChecker(sources, ctx.llm)
    for f in facts:
        res = checker.check_fact(f)
        f["status"], f["problems"] = res.status, res.problems
    facts = checker.llm_verify(facts)
    ok = [f for f in facts if f.get("status") in ("verified", "weak")]
    ctx.log.info(f"Факты: {len(ok)} подтверждено из {len(facts)}")
    p.save("research.json", {"topic": topic, "angle": angle, "queries_ru": queries_ru, "queries_en": queries_en,
                              "facts": facts})
    p.save("sources.json", [s.to_dict() for s in sources])
    p.save("sources_full.json", [s.to_dict(with_text=True) for s in sources])


def extract_facts(ctx: Context, topic: str, sources, angle: str) -> list[dict]:
    if ctx.llm.available:
        blob = "\n\n".join(f"=== {s.id}: {s.title}\n{s.text[:7000]}" for s in sources)
        data = ctx.llm.complete_json(
            "Ты журналист-исследователь. Выписывай только то, что прямо написано в источниках. "
            "Ничего не додумывай. Спорное помечай словом «по данным».",
            f"Тема: {topic}\nУгол: {angle}\n\nИСТОЧНИКИ:\n{blob}\n\nВыпиши 12–18 самых интересных, неожиданных и "
            f"смешных фактов (по-русски). Для каждого — точная короткая цитата из источника на языке источника. "
            f"Верни JSON: {{\"facts\": [{{\"text\": \"факт по-русски\", \"source_id\": \"S1\", \"quote\": \"цитата\", "
            f"\"interest\": 1-10, \"queries\": [\"english image search query\"]}}]}}",
            temperature=0.2)
        facts = data.get("facts", [])
        facts.sort(key=lambda f: -float(f.get("interest", 5)))
        return facts
    # без LLM: предложения с цифрами и «сильными» словами из первого источника каждого языка
    facts = []
    strong = re.compile(r"(\d|рекорд|впервые|крупнейш|единственн|неожидан|оказал|никто|победил|проиграл)", re.I)
    for s in sources:
        if s.lang != "ru":
            continue
        for sent in re.split(r"(?<=[.!?])\s+", s.text[:9000]):
            if 40 < len(sent) < 220 and strong.search(sent):
                facts.append({"text": sent.strip(), "source_id": s.id, "quote": sent.strip()[:120], "interest": 5,
                              "queries": [topic]})
    return facts[:16]


# ======================================================================= 2. сценарий
def stage_script(ctx: Context) -> None:
    from research.fact_checker import FactChecker
    from research.sources import Source
    from script.generator import ScriptGenerator, normalize_script, script_to_text, validate_script
    from script.hook_engine import check_hook

    p = ctx.project
    research = p.load("research.json", {})
    sources = [Source.from_dict(d) for d in p.load("sources_full.json", [])]
    duration = int(p.params.get("duration", ctx.s.duration_target))
    gen = ScriptGenerator(ctx.llm)
    imported = p.load("script_import.json")
    if imported:
        script = normalize_script(imported, p.topic)
        ctx.log.info("Использую импортированный сценарий")
    else:
        script = gen.generate(p.topic, research.get("facts", []), duration, research.get("angle", ""))
    checker = FactChecker(sources)
    narration = " ".join(s["narration"] for s in script["scenes"])
    fact_problems = checker.check_narration(narration)
    if fact_problems and not imported and ctx.llm.available:
        ctx.log.warning(f"Фактчек сценария: {fact_problems} — отправляю на исправление")
        script = gen.revise_for_facts(script, fact_problems, research.get("facts", []))
        fact_problems = checker.check_narration(" ".join(s["narration"] for s in script["scenes"]))
    report = {"fact_problems": fact_problems, "structure_problems": validate_script(script, duration),
              "hook_problems": check_hook(script["scenes"][0]["narration"])}
    if fact_problems:
        ctx.log.warning(f"Непроверенные числа в сценарии: {fact_problems}")
    p.save("script.json", script)
    p.save("script_report.json", report)
    p.file("script.txt").write_text(script_to_text(script), encoding="utf-8")


# ======================================================================= 3. озвучка
def stage_voice(ctx: Context) -> None:
    from script.narrator import load_pronunciations, prepare_tts_text, voice_style
    from voice.audio_timing import align_words, shift
    from voice.tts_engine import TTSEngine
    from voice.voice_processor import concat_segments, enhance, trim_to_words

    p = ctx.project
    script = p.load("script.json")
    voice = p.params.get("voice") or ctx.s.voice
    tts = TTSEngine(ctx.s)
    pron = load_pronunciations()
    target = float(p.params.get("duration", ctx.s.duration_target))
    boost = int(p.params.get("rate_boost", 0))
    segs, scene_words, used = [], [], set()
    for i, sc in enumerate(script["scenes"]):
        ctx.progress("voice", i / len(script["scenes"]), f"сцена {i + 1}")
        st = voice_style(sc["role"], sc.get("voice"))
        rate = f"{int(st['rate'].rstrip('%')) + boost:+d}%"
        res = tts.synth(prepare_tts_text(sc["narration"], pron), voice, rate, st["pitch"])
        used.add(f"{res.engine}:{res.voice}")
        words = align_words(sc["narration"], res.words)
        audio, words = trim_to_words(res.audio, words)
        segs.append((audio, st["pause_before"] if i else 0.0))
        scene_words.append(words)
    track, starts = concat_segments(segs)
    total = len(track) / SR
    # подгонка темпа: если ролик заметно длиннее заданного — ускоряем речь (не больше +25%)
    if total > target * 1.12 and boost < 25:
        new_boost = min(25, boost + int((total / target - 1) * 100) + 2)
        ctx.log.warning(f"Озвучка {total:.1f} c длиннее цели {target:.0f} c — ускоряю речь на {new_boost}%")
        p.update_params(rate_boost=new_boost)
        return stage_voice(ctx)
    if total > target * 1.25:
        ctx.log.warning(f"Озвучка всё ещё длинная ({total:.1f} c) — сократите сценарий")
    track = enhance(track)
    write_wav(p.file("voice.wav"), track)
    total = len(track) / SR
    scenes, all_words = [], []
    for i, sc in enumerate(script["scenes"]):
        w = shift(scene_words[i], starts[i])
        start = 0.0 if i == 0 else starts[i] - min(0.12, segs[i][1])
        end = starts[i + 1] - min(0.12, segs[i + 1][1]) if i + 1 < len(starts) else total
        scenes.append({**sc, "start": round(start, 3), "end": round(end, 3), "words": w})
        all_words += w
    p.save("scenes.json", scenes)
    p.save("words.json", all_words)
    p.update_params(voice_used=sorted(used), voice_duration=round(total, 2))
    ctx.log.info(f"Озвучка: {total:.1f} c, {len(all_words)} слов, {', '.join(sorted(used))}")


# ======================================================================= 4. визуал
def stage_visuals(ctx: Context) -> None:
    from visuals.asset_manager import AssetManager
    from visuals.visual_planner import plan_shots, split_scene

    p = ctx.project
    scenes = p.load("scenes.json")
    am = AssetManager(ctx.s, p.path)
    used: set[str] = set()
    research = p.load("research.json", {})
    pool_queries = (research.get("queries_en") or []) + [p.topic]
    scene_assets: dict[int, list[dict]] = {}
    for i, sc in enumerate(scenes):
        ctx.progress("visuals", i / len(scenes), f"сцена {sc['id']}")
        v = sc["visual"]
        need = len(split_scene(sc["start"], sc["end"], sc["words"]))
        if v["type"] in ("text_card", "number_card"):
            need -= 1
        assets = [am.local_asset(Path(f)) for f in v.get("files", []) if Path(f).exists()]
        if need > len(assets) and v["type"] != "text_card":
            queries = list(v.get("queries") or [])
            if v["type"] == "map":
                queries = [q if "map" in q.lower() else q + " map" for q in queries]
            assets += am.fetch_for_queries(queries, need - len(assets), used, allow_maps=v["type"] == "map")
        if need > 0 and not assets:  # запасной вариант: общий пул по теме
            assets = am.fetch_for_queries(pool_queries, max(1, min(need, 2)), used)
        scene_assets[sc["id"]] = assets
        ctx.log.info(f"Сцена {sc['id']}: {len(assets)} изобр. ({', '.join(a['title'][:30] for a in assets)})")
    shots = plan_shots(scenes, scene_assets, seed=int(p.params.get("seed", 7)))
    p.save("shots.json", shots)
    p.save("visuals.json", {str(k): v for k, v in scene_assets.items()})


# ======================================================================= 5. мемы
def stage_memes(ctx: Context) -> None:
    from memes.meme_selector import schedule_memes

    p = ctx.project
    scenes = p.load("scenes.json")
    total = p.params.get("voice_duration") or scenes[-1]["end"]
    memes = schedule_memes(scenes, total, seed=int(p.params.get("seed", 7)))
    p.save("memes.json", memes)
    ctx.log.info(f"Мемы: {[(m['category'], m['caption'], m['start']) for m in memes]}")


# ======================================================================= 6. монтажный план
def stage_timeline(ctx: Context) -> None:
    from editing.timeline import build_timeline

    p = ctx.project
    scenes = p.load("scenes.json")
    script = p.load("script.json")
    total = p.params.get("voice_duration") or scenes[-1]["end"]
    tl = build_timeline(scenes, p.load("shots.json"), p.load("memes.json", []), script["mood"], total,
                        ctx.s.subtitle_max_chars)
    p.save("timeline.json", tl)
    save_json(p.file("subtitles/subtitles.json"), tl["subtitles"])
    write_srt(p.file("subtitles/subtitles.srt"), tl["subtitles"])


def write_srt(path: Path, chunks: list[dict]) -> None:
    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    lines = []
    for i, c in enumerate(chunks, 1):
        lines += [str(i), f"{ts(c['start'])} --> {ts(c['end'])}", " ".join(w["text"] for w in c["words"]), ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


# ======================================================================= 7. звук
def stage_audio(ctx: Context) -> None:
    from audio.audio_mixer import ducking_envelope, mix
    from audio.music_selector import pick_music
    from audio.sound_effects import SoundLibrary

    p = ctx.project
    tl = p.load("timeline.json")
    voice = read_audio(p.file("voice.wav"))
    seed = int(stable_hash(p.topic)[:6], 16)
    music, music_src = pick_music(ctx.s.assets_dir, tl["music"]["mood"], len(voice) / SR, seed, tl["music"]["dip"])
    offset = float(p.params.get("music_offset_db", 0.0))
    lib = SoundLibrary(ctx.s.assets_dir)
    stats = mix(voice, music, tl["sfx"], lib, ctx.s, p.file("audio/mix.wav"), music_gain_offset_db=offset)
    env = ducking_envelope(voice, ctx.s.music_gain_db + offset, ctx.s.music_gap_gain_db + offset)
    active = np.abs(voice) > 0.05
    m = music[: len(voice)].mean(axis=1) * env[: len(music)][: len(voice)] if len(music) >= len(voice) else None
    ratio = rms_db(m[active]) - rms_db(voice[active]) if m is not None and active.any() else None
    stats.update({"music": music_src, "music_to_voice_db": round(ratio, 1) if ratio is not None else None,
                  "sfx_count": len(tl["sfx"])})
    p.save("audio/mix_stats.json", stats)


# ======================================================================= 8. рендер
def stage_render(ctx: Context, preview: bool = False) -> None:
    from editing.compositor import Compositor
    from editing.fonts import ensure_fonts
    from rendering.ffmpeg_engine import render_video

    ensure_fonts()
    p = ctx.project
    s = ctx.s.render_variant(preview)
    tl = p.load("timeline.json")
    comp = Compositor(p.path, tl, s)
    out = p.file("preview.mp4" if preview else "final.mp4")
    stats = render_video(comp, tl["duration"], p.file("audio/mix.wav"), out, s,
                         progress=lambda f, m: ctx.progress("render", f, m))
    if comp.subs.overflow:
        ctx.log.warning(f"Субтитры уменьшены из-за длины: {comp.subs.overflow}")
    p.update_params(last_render=stats)


# ======================================================================= 9. контроль качества
def stage_qc(ctx: Context) -> dict:
    from core.quality_control import check

    p = ctx.project
    report = check(p, ctx.s, p.file("final.mp4"))
    p.save("quality_report.json", report)
    ctx.log.info(f"Контроль качества: {report['score']}/100, ошибок {report['errors']}, предупреждений {report['warnings']}")
    for i in report["issues"]:
        ctx.log.info(f"  [{i['level']}] {i['message']}")
    return report


# ======================================================================= 10. экспорт
def stage_export(ctx: Context) -> dict:
    from rendering.exporter import export

    res = export(ctx.project, ctx.s)
    ctx.log.info(f"Готово: {res['video']}")
    return res


STAGE_FUNCS = {
    "research": stage_research, "script": stage_script, "voice": stage_voice, "visuals": stage_visuals,
    "memes": stage_memes, "timeline": stage_timeline, "audio": stage_audio, "render": stage_render,
    "qc": stage_qc, "export": stage_export,
}
