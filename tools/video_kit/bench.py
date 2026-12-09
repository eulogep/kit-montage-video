"""Benchmarks reproductibles sur médias synthétiques générés localement (aucun média réel requis).

Mesures : temps réel (horloge murale), mémoire maximale (via /usr/bin/time quand disponible) et qualité
perceptuelle (VMAF, SSIM, PSNR).
Supporte les mesures répétées (`--repetitions N`, `--warmup`) avec médiane, écart-type, intervalle interquartile
et coefficient de variation, ainsi que la comparaison de deux campagnes (`--comparer`) pour détecter les
régressions. Résultats enregistrés tels quels dans ~/.claude/video-kit/benchmarks/<horodatage>.json.
"""
from __future__ import annotations

import json
import math
import platform
import re
import shutil
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from .core import KIT_ROOT, Paths, Platform, now_iso, run, trusted_which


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


def summarize_samples(values: Sequence[float]) -> Dict[str, Any]:
    """Statistiques descriptives d'un ensemble de mesures : médiane, moyenne, écart-type, IQR et CV%."""
    xs = sorted(float(v) for v in values)
    if not xs:
        raise ValueError("aucune mesure à résumer")
    n = len(xs)
    med = statistics.median(xs)
    mean = statistics.mean(xs)
    sd = statistics.stdev(xs) if n >= 2 else 0.0
    if n >= 4:
        qs = statistics.quantiles(xs, n=4)
        iqr = qs[2] - qs[0]
    else:
        iqr = xs[-1] - xs[0]
    cv_pct = round(100.0 * sd / mean, 1) if mean > 0 else 0.0
    return {
        "n": n,
        "mediane": round(med, 3),
        "moyenne": round(mean, 3),
        "ecart_type": round(sd, 3),
        "min": round(xs[0], 3),
        "max": round(xs[-1], 3),
        "iqr": round(iqr, 3),
        "cv_pct": cv_pct,
        "instable": bool(n >= 3 and cv_pct > 15.0),
    }


def run_repeated(fn: Callable[[], Dict[str, Any]], repetitions: int = 1, warmup: bool = False) -> Dict[str, Any]:
    """Exécute `fn` `repetitions` fois (plus 1 essai à blanc ignoré si `warmup=True`).
    Conserve `seconds` = médiane pour compatibilité, et ajoute `stats` + `essais` dès qu'il y a ≥ 2 essais."""
    reps = max(1, int(repetitions))
    if warmup:
        fn()
    runs = [fn() for _ in range(reps)]
    if reps == 1:
        return runs[0]
    secs = [r["seconds"] for r in runs if r.get("seconds") is not None]
    rss = [r["max_rss_mb"] for r in runs if r.get("max_rss_mb") is not None]
    stats = summarize_samples(secs)
    merged = dict(runs[-1])
    merged["rc"] = max(int(r.get("rc", 0)) for r in runs)
    merged["seconds"] = stats["mediane"]
    merged["stats"] = stats
    merged["essais_s"] = secs
    if rss:
        merged["max_rss_mb"] = round(statistics.median(rss), 1)
        merged["max_rss_stats_mb"] = summarize_samples(rss)
    return merged


def make_test_video(dest: Path, seconds: int = 30, size: str = "1920x1080", fps: int = 30) -> Dict[str, Any]:
    """Mire animée + bip 1 kHz, encodée en H.264/AAC (sert aussi de mesure « rendu FFmpeg »)."""
    return timed(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                  "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}:duration={seconds}",
                  "-f", "lavfi", "-i", f"sine=frequency=1000:sample_rate=48000:duration={seconds}",
                  "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                  "-shortest", str(dest)])


def benchmark_quality(work: Path, seconds: int = 5, size: str = "1280x720", fps: int = 30) -> Dict[str, Any]:
    """Qualité perceptuelle (VMAF, SSIM, PSNR) d'encodages H.264 (CRF 23 et CRF 35) contre une référence sans perte."""
    from .quality import compare_quality
    ref = work / "ref_lossless.mkv"
    rc, out = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                   "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}:duration={seconds}",
                   "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(ref)], timeout=600)
    if rc != 0:
        return {"error": f"référence sans perte impossible : {out.strip()[-200:]}"}
    profiles: Dict[str, Any] = {}
    for crf in (23, 35):
        enc = work / f"h264_crf{crf}.mp4"
        r = timed(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(ref),
                   "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", str(enc)])
        q = compare_quality(enc, ref) if r["rc"] == 0 else {"error": "encodage échoué"}
        size_kb = round(enc.stat().st_size / 1024.0, 1) if enc.exists() else None
        profiles[f"crf_{crf}"] = {
            "seconds": r["seconds"],
            "size_kb": size_kb,
            "vmaf": q.get("vmaf"),
            "ssim": q.get("ssim"),
            "psnr_db": q.get("psnr_db"),
            "vmaf_disponible": q.get("vmaf_disponible"),
        }
    return {"media_seconds": seconds, "size": size, "fps": fps, "profiles": profiles}


def make_speech(dest_wav: Path, text: str) -> Optional[Dict[str, Any]]:
    """Voix de synthèse locale (macOS `say`, sinon espeak-ng) pour mesurer la transcription."""
    if trusted_which("say"):
        aiff = dest_wav.with_suffix(".aiff")
        r = timed(["say", "-o", str(aiff), text])
        if r["rc"] == 0:
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "16000", "-ac", "1", str(dest_wav)])
            return r
    if trusted_which("espeak-ng"):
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


def compare_benchmarks(before: Dict[str, Any], after: Dict[str, Any], threshold_pct: float = 15.0,
                       vmaf_drop_max: float = 2.0) -> Dict[str, Any]:
    """Compare deux rapports de benchmark (avant / après) et signale toute régression de vitesse ou de VMAF."""
    rb = before.get("results") or {}
    ra = after.get("results") or {}
    rows: List[Dict[str, Any]] = []
    regressions: List[Dict[str, Any]] = []
    for key in sorted(set(rb) & set(ra)):
        xb, xa = rb[key], ra[key]
        if not isinstance(xb, dict) or not isinstance(xa, dict):
            continue
        if isinstance(xb.get("seconds"), (int, float)) and isinstance(xa.get("seconds"), (int, float)) and xb["seconds"] > 0:
            delta_pct = round(100.0 * (xa["seconds"] - xb["seconds"]) / xb["seconds"], 1)
            reg = delta_pct > threshold_pct
            row = {"mesure": key, "metrique": "seconds", "avant": xb["seconds"], "apres": xa["seconds"],
                   "ecart_pct": delta_pct, "regression": reg}
            rows.append(row)
            if reg:
                regressions.append(row)
        if key == "perceptual_quality":
            pb, pa = xb.get("profiles") or {}, xa.get("profiles") or {}
            for pkey in sorted(set(pb) & set(pa)):
                vb, va = pb[pkey].get("vmaf"), pa[pkey].get("vmaf")
                if isinstance(vb, (int, float)) and isinstance(va, (int, float)):
                    diff = round(va - vb, 3)
                    reg = diff < -vmaf_drop_max
                    row = {"mesure": f"quality.{pkey}", "metrique": "vmaf", "avant": vb, "apres": va,
                           "ecart": diff, "regression": reg}
                    rows.append(row)
                    if reg:
                        regressions.append(row)
    return {
        "avant_date": before.get("date"),
        "apres_date": after.get("date"),
        "seuil_regression_pct": threshold_pct,
        "seuil_vmaf": vmaf_drop_max,
        "comparaisons": rows,
        "regressions": regressions,
        "ok": not regressions,
    }


def run_benchmarks(paths: Optional[Paths] = None, seconds: int = 30, model: Optional[Path] = None,
                   repetitions: int = 1, warmup: bool = False, include_quality: bool = True) -> Dict[str, Any]:
    paths = paths or Paths()
    plat = Platform()
    reps = max(1, int(repetitions))
    work = paths.new_tmpdir("bench-")
    res: Dict[str, Any] = {
        "date": now_iso(),
        "machine": {**plat.describe(), "python": platform.python_version()},
        "parametres": {"secondes": seconds, "repetitions": reps, "warmup": bool(warmup)},
        "tools": {},
        "results": {},
    }
    for tool, args in (("ffmpeg", ["-version"]), ("whisper-cli", ["--version"])):
        if trusted_which(tool):
            _, out = run([tool] + args, timeout=30)
            res["tools"][tool] = out.strip().splitlines()[0][:80] if out.strip() else "?"
    try:
        if not trusted_which("ffmpeg"):
            res["error"] = "ffmpeg introuvable"
            return res
        video = work / "mire.mp4"
        r = run_repeated(lambda: make_test_video(video, seconds), repetitions=reps, warmup=warmup)
        r["realtime_factor"] = round(seconds / r["seconds"], 2) if r["seconds"] else None
        res["results"]["ffmpeg_encode_1080p30_h264"] = {**r, "media_seconds": seconds}

        from .qc import run_qc

        def _do_qc() -> Dict[str, Any]:
            t0 = time.perf_counter()
            rep = run_qc(video)
            return {"rc": 0, "seconds": round(time.perf_counter() - t0, 3), "verdict": rep.verdict}

        qc_r = run_repeated(_do_qc, repetitions=reps, warmup=warmup)
        qc_r.pop("rc", None)
        res["results"]["qc"] = {**qc_r, "media_seconds": seconds}

        watch = KIT_ROOT / "skills" / "watch-video" / "scripts" / "watch_video.py"
        if watch.exists():
            def _do_watch() -> Dict[str, Any]:
                out_dir = work / f"watch-{time.monotonic_ns()}"
                return timed([sys.executable, str(watch), str(video), "--out", str(out_dir), "--no-transcript", "--sans-cache"])
            wr = run_repeated(_do_watch, repetitions=reps, warmup=warmup)
            res["results"]["watch_video_sampling"] = {**wr, "media_seconds": seconds}

        if include_quality:
            res["results"]["perceptual_quality"] = benchmark_quality(work, seconds=min(seconds, 5))

        model = model or paths.models / "ggml-base.bin"
        wav = work / "parole.wav"
        speech = make_speech(wav, SPEECH) if trusted_which("whisper-cli") else None
        if speech and model.exists() and wav.exists():
            _, dur_out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)])
            audio_s = float(dur_out.strip() or 0)

            def _do_whisper() -> Dict[str, Any]:
                out_base = work / f"tr-{time.monotonic_ns()}"
                rr = timed(["whisper-cli", "-m", str(model), "-f", str(wav), "-l", "en", "-otxt", "-of", str(out_base)])
                txt = Path(str(out_base) + ".txt").read_text(encoding="utf-8", errors="replace") if Path(str(out_base) + ".txt").exists() else ""
                rr["wer_vs_script"] = word_error_rate(SPEECH, txt)
                return rr

            wr = run_repeated(_do_whisper, repetitions=reps, warmup=warmup)
            res["results"]["whisper_cpp_" + model.stem] = {
                **wr, "media_seconds": round(audio_s, 1),
                "realtime_factor": round(audio_s / wr["seconds"], 2) if wr["seconds"] else None,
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
