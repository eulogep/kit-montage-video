"""Benchmarks reproductibles sur médias synthétiques générés localement (aucun média réel requis).

Mesures : temps réel (horloge murale) et mémoire maximale (via /usr/bin/time quand disponible).
Résultats enregistrés tels quels dans ~/.claude/video-kit/benchmarks/<horodatage>.json.
"""
from __future__ import annotations

import json
import platform
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .core import KIT_ROOT, Paths, Platform, now_iso, run


def timed(cmd: Sequence[str], timeout: int = 3600) -> Dict[str, Any]:
    """Exécute `cmd`, mesure la durée et (si possible) la mémoire résidente maximale."""
    wrapper: List[str] = []
    if Path("/usr/bin/time").exists():
        wrapper = ["/usr/bin/time", "-l"] if sys.platform == "darwin" else ["/usr/bin/time", "-v"]
    t0 = time.perf_counter()
    rc, out = run(wrapper + list(cmd), timeout=timeout)
    wall = time.perf_counter() - t0
    rss_mb = None
    m = re.search(r"(\d+)\s+maximum resident set size", out)  # macOS : octets
    if m:
        rss_mb = round(int(m.group(1)) / 1e6, 1)
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", out)  # Linux : Ko
    if m:
        rss_mb = round(int(m.group(1)) / 1e3, 1)
    return {"rc": rc, "seconds": round(wall, 3), "max_rss_mb": rss_mb, "tail": out.strip().splitlines()[-1:] if rc else []}


def make_test_video(dest: Path, seconds: int = 30, size: str = "1920x1080", fps: int = 30) -> Dict[str, Any]:
    """Mire animée + bip 1 kHz, encodée en H.264/AAC (sert aussi de mesure « rendu FFmpeg »)."""
    return timed(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                  "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}:duration={seconds}",
                  "-f", "lavfi", "-i", f"sine=frequency=1000:sample_rate=48000:duration={seconds}",
                  "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                  "-shortest", str(dest)])


def make_speech(dest_wav: Path, text: str) -> Optional[Dict[str, Any]]:
    """Voix de synthèse locale (macOS `say`, sinon espeak-ng) pour mesurer la transcription."""
    if shutil.which("say"):
        aiff = dest_wav.with_suffix(".aiff")
        r = timed(["say", "-o", str(aiff), text])
        if r["rc"] == 0:
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "16000", "-ac", "1", str(dest_wav)])
            return r
    if shutil.which("espeak-ng"):
        return timed(["espeak-ng", "-w", str(dest_wav), text])
    return None


SPEECH = ("The quick brown fox jumps over the lazy dog. Video editing requires patience and precision. "
          "Every cut should serve the story, and every sound should support the picture. ") * 3


def word_error_rate(ref: str, hyp: str) -> float:
    r = re.findall(r"[a-z']+", ref.lower())
    h = re.findall(r"[a-z']+", hyp.lower())
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return round(d[len(h)] / max(len(r), 1), 3)


def run_benchmarks(paths: Optional[Paths] = None, seconds: int = 30, model: Optional[Path] = None) -> Dict[str, Any]:
    paths = paths or Paths()
    plat = Platform()
    work = paths.new_tmpdir("bench-")
    res: Dict[str, Any] = {"date": now_iso(), "machine": {**plat.describe(), "python": platform.python_version()},
                           "tools": {}, "results": {}}
    for tool, args in (("ffmpeg", ["-version"]), ("whisper-cli", ["--version"])):
        if shutil.which(tool):
            _, out = run([tool] + args, timeout=30)
            res["tools"][tool] = out.strip().splitlines()[0][:80] if out.strip() else "?"
    try:
        if not shutil.which("ffmpeg"):
            res["error"] = "ffmpeg introuvable"
            return res
        video = work / "mire.mp4"
        r = make_test_video(video, seconds)
        r["realtime_factor"] = round(seconds / r["seconds"], 2) if r["seconds"] else None
        res["results"]["ffmpeg_encode_1080p30_h264"] = {**r, "media_seconds": seconds}

        from .qc import run_qc
        t0 = time.perf_counter()
        rep = run_qc(video)
        res["results"]["qc"] = {"seconds": round(time.perf_counter() - t0, 3), "verdict": rep.verdict,
                                "media_seconds": seconds}

        watch = KIT_ROOT / "skills" / "watch-video" / "scripts" / "watch_video.py"
        if watch.exists():
            r = timed([sys.executable, str(watch), str(video), "--out", str(work / "watch"), "--no-transcript"])
            res["results"]["watch_video_sampling"] = {**r, "media_seconds": seconds}

        model = model or paths.models / "ggml-base.bin"
        wav = work / "parole.wav"
        speech = make_speech(wav, SPEECH) if shutil.which("whisper-cli") else None
        if speech and model.exists() and wav.exists():
            _, dur_out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)])
            audio_s = float(dur_out.strip() or 0)
            r = timed(["whisper-cli", "-m", str(model), "-f", str(wav), "-l", "en", "-otxt", "-of", str(work / "tr")])
            txt = (work / "tr.txt").read_text(errors="replace") if (work / "tr.txt").exists() else ""
            res["results"]["whisper_cpp_" + model.stem] = {
                **r, "media_seconds": round(audio_s, 1),
                "realtime_factor": round(audio_s / r["seconds"], 2) if r["seconds"] else None,
                "wer_vs_script": word_error_rate(SPEECH, txt),
                "note": "voix de synthèse anglaise : WER indicatif, non représentatif d'une voix réelle"}
        else:
            res["results"]["whisper"] = {"skipped": "whisper-cli, modèle ou synthèse vocale absent"}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    paths.bench.mkdir(parents=True, exist_ok=True)
    out = paths.bench / (res["date"].replace(":", "").replace("+", "_") + ".json")
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    res["saved_to"] = str(out)
    return res
