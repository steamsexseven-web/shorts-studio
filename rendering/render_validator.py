"""Технические проверки готового файла средствами FFmpeg."""
from __future__ import annotations

import re
from pathlib import Path

from core.utils import ffprobe_json, run


def probe(path: Path) -> dict:
    info = ffprobe_json(path)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    num, den = (v.get("r_frame_rate", "0/1").split("/") + ["1"])[:2]
    return {
        "width": v.get("width"), "height": v.get("height"), "vcodec": v.get("codec_name"),
        "fps": round(float(num) / float(den or 1), 3) if float(den or 1) else 0,
        "pix_fmt": v.get("pix_fmt"), "acodec": a.get("codec_name"), "sample_rate": a.get("sample_rate"),
        "duration": float(info["format"].get("duration", 0)), "size_mb": round(int(info["format"].get("size", 0)) / 1e6, 2),
    }


def decode_errors(path: Path) -> list[str]:
    p = run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"], check=False)
    return [l for l in (p.stderr or "").splitlines() if l.strip()][:20]


def black_segments(path: Path, min_dur: float = 0.25) -> list[tuple[float, float]]:
    p = run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf", f"blackdetect=d={min_dur}:pix_th=0.08",
             "-an", "-f", "null", "-"], check=False)
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", p.stderr or "")]


def frozen_segments(path: Path, min_dur: float = 2.5) -> list[tuple[float, float]]:
    p = run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf", f"freezedetect=n=-55dB:d={min_dur}",
             "-an", "-f", "null", "-"], check=False)
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", p.stderr or "")]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", p.stderr or "")]
    return list(zip(starts, ends + [starts[-1] + min_dur] * (len(starts) - len(ends)))) if starts else []


def loudness(path: Path) -> dict:
    p = run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"], check=False)
    err = p.stderr or ""
    summary = err[err.rfind("Summary:"):]

    def grab(name):
        m = re.search(name + r":\s+(-?[\d.]+)", summary)
        return float(m.group(1)) if m else None

    return {"integrated_lufs": grab("I"), "lra": grab("LRA"), "true_peak_db": grab("Peak")}


def short_term_jumps(path: Path, threshold_db: float = 9.0) -> list[float]:
    """Резкие скачки громкости (кратковременная громкость меняется > threshold за 0.4 c)."""
    p = run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=metadata=1,ametadata=print:key=lavfi.r128.S",
             "-f", "null", "-"], check=False)
    vals = [(float(t), float(v)) for t, v in re.findall(r"pts_time:([\d.]+).*?\n.*?lavfi\.r128\.S=(-?[\d.]+)", p.stderr or "")]
    jumps = []
    for (t0, v0), (t1, v1) in zip(vals, vals[4:]):
        if v0 > -60 and v1 > -60 and v1 - v0 > threshold_db:
            jumps.append(round(t1, 2))
    return jumps[:10]


def extract_frames(path: Path, out_dir: Path, every: float = 2.0, width: int = 270) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame_*.jpg"):
        old.unlink()
    run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vf", f"fps=1/{every},scale={width}:-1",
         str(out_dir / "frame_%03d.jpg")])
    return sorted(out_dir.glob("frame_*.jpg"))
