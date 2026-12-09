#!/usr/bin/env python3
"""Benchmarks reproductibles P7 — Beat Sync (7 genres), Enhancement (vérité terrain dégradée), Reverse Engineering.

Produit :
  - docs/benchmarks/p7-creative-intelligence.json
  - evidence/benchmarks/p7-creative-intelligence.json

Note méthodologique : tous les médias d'entrée sont synthétisés localement de manière déterministe
(aucun média protégé), avec warm-up et répétitions (`bench.run_repeated`) sur l'étape d'amélioration vidéo.
"""
from __future__ import annotations

import json
import math
import platform
import statistics
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Tuple

KIT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT_ROOT / "tools"))

from video_kit import __version__, bench, beatsync, enhance, quality, reverse  # noqa: E402
from video_kit.core import now_iso, ram_gb, run, sha256_file, trusted_which  # noqa: E402


def _write_synth_track(
    wav_path: Path,
    segments: List[Tuple[float, float, float, float]],
    sr: int = 22050,
) -> List[float]:
    """Synthétise un morceau contrôlé : segments = [(duree_s, bpm, amp_kick, amp_hihat)].
    Retourne la liste des instants de battements réels (vérité terrain).
    """
    samples: List[float] = []
    gt_beats: List[float] = []
    t_cursor = 0.0
    for dur_s, bpm, amp_kick, amp_hihat in segments:
        n_seg = int(round(dur_s * sr))
        period_s = 60.0 / bpm if bpm > 0 else dur_s + 1.0
        beat_times_local: List[float] = []
        if bpm > 0:
            bt = 0.0
            while bt < dur_s - 0.05:
                beat_times_local.append(bt)
                gt_beats.append(round(t_cursor + bt, 3))
                bt += period_s
        for i in range(n_seg):
            t = i / sr
            val = 0.0
            if bpm > 0:
                pos_in_beat = t % period_s
                # Kick grave (60-110 Hz décroissant rapidement)
                if pos_in_beat < 0.14:
                    env = math.exp(-pos_in_beat * 28.0)
                    freq = 110.0 - 50.0 * (pos_in_beat / 0.14)
                    val += amp_kick * env * math.sin(2.0 * math.pi * freq * pos_in_beat)
                # Hi-hat / accent à contretemps sur la 2e moitié du temps
                pos_off = (t + 0.5 * period_s) % period_s
                if pos_off < 0.04 and amp_hihat > 0:
                    val += amp_hihat * math.exp(-pos_off * 80.0) * math.sin(2.0 * math.pi * 2400.0 * pos_off)
            # Nappe harmonique légère pour réalisme
            val += 0.06 * math.sin(2.0 * math.pi * 220.0 * (t_cursor + t))
            samples.append(max(-0.98, min(0.98, val)))
        t_cursor += dur_s

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        raw = b"".join(struct.pack("<h", int(round(s * 32767.0))) for s in samples)
        wf.writeframes(raw)
    return gt_beats


def _naive_legacy_bpm(wav_path: Path) -> float | None:
    """Estimateur naïf par intervalle entre crêtes d'amplitude (référence pré-P7 sans prior ni DP)."""
    samples, sr = beatsync.extract_pcm_mono(str(wav_path), sample_rate=11025)
    if not samples:
        return None
    hop = 220  # 50 Hz
    peaks: List[float] = []
    last_t = -1.0
    mx = max(abs(x) for x in samples) or 1.0
    thresh = 0.55 * mx
    for i in range(0, len(samples), hop):
        blk = samples[i:i + hop]
        if max(abs(x) for x in blk) >= thresh:
            t = i / sr
            if t - last_t >= 0.22:
                peaks.append(t)
                last_t = t
    if len(peaks) < 3:
        return None
    diffs = [peaks[i] - peaks[i - 1] for i in range(1, len(peaks)) if 0.22 <= peaks[i] - peaks[i - 1] <= 1.5]
    if not diffs:
        return None
    med = statistics.median(diffs)
    return round(60.0 / med, 2) if med > 0 else None


def _beat_pr_f1(pred: List[float], gt: List[float], tol_s: float = 0.075) -> Dict[str, Any]:
    if not pred or not gt:
        return {"precision": 0.0, "rappel": 0.0, "f1": 0.0, "erreur_med_ms": None}
    matched_gt = set()
    errs_ms: List[float] = []
    tp = 0
    for p in pred:
        best_idx = -1
        best_err = 1e9
        for gi, g in enumerate(gt):
            if gi in matched_gt:
                continue
            err = abs(p - g)
            if err <= tol_s and err < best_err:
                best_err = err
                best_idx = gi
        if best_idx >= 0:
            matched_gt.add(best_idx)
            tp += 1
            errs_ms.append(best_err * 1000.0)
    prec = tp / len(pred)
    rec = tp / len(gt)
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return {
        "precision": round(prec, 3),
        "rappel": round(rec, 3),
        "f1": round(f1, 3),
        "erreur_med_ms": round(statistics.median(errs_ms), 1) if errs_ms else None,
    }


def run_benchmark(out_dir: Path) -> Dict[str, Any]:
    work = out_dir
    work.mkdir(parents=True, exist_ok=True)
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg requis pour le benchmark P7")

    # 1. Beat Sync — 7 genres contrôlés
    tracks_spec = [
        ("hip_hop_92", [(10.0, 92.0, 0.80, 0.25)], 92.0),
        ("pop_120", [(10.0, 120.0, 0.78, 0.35)], 120.0),
        ("electro_drop_128", [(4.0, 128.0, 0.75, 0.30), (2.2, 0.0, 0.0, 0.0), (5.0, 128.0, 0.90, 0.35)], 128.0),
        ("afro_108", [(10.0, 108.0, 0.72, 0.45)], 108.0),
        ("instrumental_84", [(10.0, 84.0, 0.65, 0.15)], 84.0),
        ("acoustique_100", [(10.0, 100.0, 0.55, 0.20)], 100.0),
        ("tempo_variable_96_132", [(8.0, 96.0, 0.78, 0.25), (8.0, 132.0, 0.85, 0.30)], None),
    ]
    beat_rows: List[Dict[str, Any]] = []
    for name, segs, expected_bpm in tracks_spec:
        wp = work / f"{name}.wav"
        gt = _write_synth_track(wp, segs)
        t0 = time.perf_counter()
        legacy_bpm = _naive_legacy_bpm(wp)
        t_leg = round(time.perf_counter() - t0, 3)

        t1 = time.perf_counter()
        res = beatsync.analyze_music(str(wp))
        t_p7 = round(time.perf_counter() - t1, 3)

        prf = _beat_pr_f1(res.get("battements") or [], gt)
        bpm_p7 = res.get("bpm")
        err_p7 = round(abs(bpm_p7 - expected_bpm), 2) if (bpm_p7 and expected_bpm) else None
        err_leg = round(abs(legacy_bpm - expected_bpm), 2) if (legacy_bpm and expected_bpm) else None
        oct_err = bool(bpm_p7 and expected_bpm and (abs(bpm_p7 / expected_bpm - 2.0) < 0.12 or abs(bpm_p7 / expected_bpm - 0.5) < 0.08))
        beat_rows.append({
            "morceau": name,
            "sha256": sha256_file(wp),
            "bpm_attendu": expected_bpm,
            "bpm_legacy_naif": legacy_bpm,
            "erreur_bpm_legacy": err_leg,
            "bpm_p7": bpm_p7,
            "erreur_bpm_p7": err_p7,
            "erreur_octave_p7": oct_err,
            "confiance_p7": res.get("confiance_bpm"),
            "battements_f1": prf["f1"],
            "battements_precision": prf["precision"],
            "battements_rappel": prf["rappel"],
            "ecart_median_ms": prf["erreur_med_ms"],
            "drops_detectes": len(res.get("drops") or []),
            "silences_detectes": len(res.get("silences_musicaux") or []),
            "changements_tempo_detectes": len(res.get("changements_tempo") or []),
            "temps_legacy_s": t_leg,
            "temps_p7_s": t_p7,
        })

    # 2. Video Enhancement Engine — master synthétique 720p dégradé en 360p + bruit
    master_vid = work / "master_720p.mp4"
    deg_vid = work / "degraded_360p.mp4"
    rc_m, err_m = run([
        ffmpeg, "-y", "-v", "error",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=2.5",
        "-c:v", "libx264", "-preset", "medium", "-crf", "12", "-pix_fmt", "yuv420p", str(master_vid),
    ], timeout=60)
    if rc_m != 0:
        raise RuntimeError(f"échec master synthétique : {err_m}")
    rc_d, err_d = run([
        ffmpeg, "-y", "-v", "error", "-i", str(master_vid),
        "-vf", "scale=640:360:flags=bilinear,noise=alls=8:allf=t",
        "-c:v", "libx264", "-preset", "fast", "-crf", "28", "-pix_fmt", "yuv420p", str(deg_vid),
    ], timeout=60)
    if rc_d != 0:
        raise RuntimeError(f"échec vidéo dégradée : {err_d}")

    cmp_dir = work / "enhance_cmp"
    cmp_res = enhance.compare_enhancements(str(deg_vid), str(master_vid), cmp_dir)
    # Mesure répétée avec warm-up sur lanczos-cas
    rep_out = work / "lanczos_rep.mp4"

    def _run_upscale_once() -> Dict[str, Any]:
        t_u0 = time.perf_counter()
        enhance.upscale(str(deg_vid), str(rep_out), factor=2, engine="ffmpeg-lanczos-cas", overwrite=True)
        return {"rc": 0, "seconds": round(time.perf_counter() - t_u0, 3)}

    rep_stats = bench.run_repeated(_run_upscale_once, repetitions=3, warmup=True)

    # 3. Video Reverse Engineering — vidéo 3 plans distincts + audio 120 BPM
    rev_vid = work / "ref_3_shots.mp4"
    pop_wav = work / "pop_120.wav"
    rc_r, err_r = run([
        ffmpeg, "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=#1E3A8A:s=640x360:r=25:d=1.2",
        "-f", "lavfi", "-i", "color=c=#DC2626:s=640x360:r=25:d=1.4",
        "-f", "lavfi", "-i", "color=c=#10B981:s=640x360:r=25:d=1.4",
        "-i", str(pop_wav),
        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
        "-map", "[v]", "-map", "3:a", "-shortest",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(rev_vid),
    ], timeout=60)
    if rc_r != 0:
        raise RuntimeError(f"échec vidéo reverse : {err_r}")
    t_rv0 = time.perf_counter()
    rev_analysis = reverse.analyze_video(str(rev_vid), scene_threshold=0.25)
    t_rv = round(time.perf_counter() - t_rv0, 3)

    return {
        "schema": 1,
        "type": "P7BenchmarkReport",
        "genere_le": now_iso(),
        "kit_version": __version__,
        "environnement": {
            "os": f"{platform.system()} {platform.release()}",
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "ram_gb": ram_gb(),
            "ffmpeg": (run([ffmpeg, "-version"], timeout=10)[1].splitlines() or [""])[0],
            "conditions": "médias synthétiques déterministes générés dans répertoire temporaire isolé ; 1 warmup + 3 répétitions sur upscale",
        },
        "beat_sync": {
            "total_morceaux": len(beat_rows),
            "resultats": beat_rows,
            "limites": "Corpus musical synthétique (kick/hi-hat/nappe) ; ne remplace pas la validation sur enregistrements polyphoniques commerciaux.",
        },
        "video_enhancement": {
            "comparatif_verite_terrain": cmp_res,
            "repetitions_lanczos_cas": rep_stats,
            "limites": "Real-ESRGAN NCNN / RIFE NCNN non installés dans cet environnement (comparaison CPU FFmpeg uniquement).",
        },
        "reverse_engineering": {
            "plans_reels": 3,
            "plans_detectes": rev_analysis["observed_patterns"]["nb_plans"],
            "bpm_reel": 120.0,
            "bpm_detecte": rev_analysis["observed_patterns"]["bpm_estime"],
            "palette_extraite": rev_analysis["observed_patterns"]["couleurs_dominantes"],
            "temps_analyse_s": t_rv,
            "limites": "OCR non activé dans ce benchmark ; rétention/CTR strictement exclus.",
        },
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="vk-bench-p7-") as td:
        report = run_benchmark(Path(td))
    for rel in ("docs/benchmarks/p7-creative-intelligence.json", "evidence/benchmarks/p7-creative-intelligence.json"):
        p = KIT_ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Benchmark P7 écrit : {len(report['beat_sync']['resultats'])} genres musicaux, comparatif enhancement et reverse OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
