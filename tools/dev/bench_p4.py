#!/usr/bin/env python3
"""Banc d'essai P4 : benchmarks répétés (médiane, écart-type, IQR, CV%), courbe qualité perceptuelle
(VMAF/SSIM/PSNR par CRF), SBOM CycloneDX 1.5, packaging PEP 517 et précision BPM de watch-video.

    python3 tools/dev/bench_p4.py --work <dossier vide> [--repetitions 5] [--json docs/benchmarks/p4-industrialisation.json]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def bench_repeated(work: Path, seconds: int, repetitions: int) -> dict:
    from video_kit import bench as B
    from video_kit.core import Paths
    res = B.run_benchmarks(paths=Paths(work / "home"), seconds=seconds, repetitions=repetitions,
                           warmup=True, include_quality=False)
    return {
        "parametres": res["parametres"],
        "ffmpeg_encode_1080p30_h264": res["results"]["ffmpeg_encode_1080p30_h264"],
        "qc": res["results"]["qc"],
        "watch_video_sampling": res["results"].get("watch_video_sampling"),
    }


def bench_quality_curve(work: Path, seconds: int = 3) -> dict:
    from video_kit import bench as B
    from video_kit.quality import compare_quality
    ref = work / "ref_720p30.mkv"
    ff("-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={seconds}", "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(ref))
    rows = []
    for crf in (18, 23, 28, 35, 42):
        enc = work / f"enc_crf{crf}.mp4"
        r = B.timed(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(ref),
                     "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", str(enc)])
        q = compare_quality(enc, ref)
        rows.append({
            "crf": crf,
            "encode_s": r["seconds"],
            "taille_ko": round(enc.stat().st_size / 1024.0, 1),
            "vmaf": q["vmaf"],
            "ssim": q["ssim"],
            "psnr_db": q["psnr_db"],
            "vmaf_disponible": q["vmaf_disponible"],
        })
    return {"media_seconds": seconds, "resolution": "1280x720", "fps": 30, "courbe_crf": rows}


def bench_sbom_and_packaging(work: Path) -> dict:
    from video_kit import packaging_tool, sbom
    t0 = time.perf_counter()
    doc = sbom.generate_sbom("complet", include_provenance=True)
    audit = sbom.verify_sbom(doc)
    sbom_s = round(time.perf_counter() - t0, 3)

    t1 = time.perf_counter()
    whl = packaging_tool.build_local_wheel(work / "dist")
    whl_s = round(time.perf_counter() - t1, 3)
    return {
        "sbom": {"temps_s": sbom_s, "ok": audit["ok"], **audit["resume"]},
        "wheel": {"temps_s": whl_s, "taille_ko": round(whl["taille_octets"] / 1024.0, 1),
                  "sha256": whl["sha256"][:16] + "…"},
    }


def bench_rhythm(work: Path) -> dict:
    sys.path.insert(0, str(ROOT / "skills" / "watch-video" / "scripts"))
    try:
        import watch_video as wv
        rows = []
        for target in (90.0, 120.0, 140.0):
            period = 60.0 / target
            f = work / f"click_{int(target)}.mp4"
            expr = f"0.8*sin(2*PI*1000*t)*lt(mod(t,{period:.6f}),0.03)"
            ff("-f", "lavfi", "-i", "color=c=0x222222:s=320x180:r=25:d=8",
               "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d=8",
               "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(f))
            r = wv.rythme_audio(f)
            err = round(r["bpm_estime"] - target, 2) if r["bpm_estime"] is not None else None
            rows.append({"verite_bpm": target, "mesure_bpm": r["bpm_estime"], "ecart_bpm": err,
                         "regularite": r["regularite"]})
        flat = work / "ton_continu.mp4"
        ff("-f", "lavfi", "-i", "color=c=0x222222:s=320x180:r=25:d=6",
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(flat))
        rf = wv.rythme_audio(flat)
        rows.append({"verite_bpm": None, "mesure_bpm": rf["bpm_estime"], "ecart_bpm": None,
                     "regularite": rf["regularite"], "note": rf.get("note")})
        return {"essais": rows}
    finally:
        if str(ROOT / "skills" / "watch-video" / "scripts") in sys.path:
            sys.path.remove(str(ROOT / "skills" / "watch-video" / "scripts"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--secondes", type=int, default=10)
    ap.add_argument("--repetitions", type=int, default=5)
    ap.add_argument("--json")
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    out = {
        "date": time.strftime("%Y-%m-%d"),
        "machine": os.uname().machine,
        "benchmarks_repetes": bench_repeated(work, a.secondes, a.repetitions),
        "qualite_perceptuelle": bench_quality_curve(work),
        "sbom_et_packaging": bench_sbom_and_packaging(work),
        "rythme_audio": bench_rhythm(work),
    }
    text = json.dumps(out, indent=1, ensure_ascii=False)
    print(text)
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
