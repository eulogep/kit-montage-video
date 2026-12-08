#!/usr/bin/env python3
"""Benchmark avant/après de watch-video sur une vidéo synthétique à plans connus.

Avant : échantillonnage fixe de l'ancienne skill (corps : 1 image / 3,5 s à 360 px de large).
Après : scripts/watch_video.py (une image par plan détecté + comblement des plans longs, 480 px).

Mesures : couverture des plans (part des plans ayant au moins une image), nombre d'images,
temps de calcul, estimation des tokens image (formule Anthropic : largeur × hauteur / 750).
Graine fixe : résultats reproductibles. Usage : python3 tests/bench/watch_compare.py [--secondes 60]
"""
import argparse
import json
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
SOURCES = ["testsrc2", "smptebars", "rgbtestsrc", "mandelbrot", "color=c=red", "color=c=blue", "color=c=green",
           "color=c=yellow", "smptehdbars", "color=c=white", "color=c=purple", "color=c=orange"]


def make_video(dest, seconds, seed=42):
    rnd = random.Random(seed)
    cuts, t, segs = [], 0.0, []
    prev = None
    while t < seconds - 0.8:
        d = round(min(rnd.uniform(0.8, 3.5), seconds - t), 2)
        src = rnd.choice([s for s in SOURCES if s != prev])
        prev = src
        segs.append((src, d))
        t = round(t + d, 2)
        cuts.append(t)
    inputs, labels = [], []
    for i, (src, d) in enumerate(segs):
        spec = f"{src}:s=640x360:r=30:d={d}" if src.startswith("color") else f"{src}=s=640x360:r=30:d={d}"
        if src == "mandelbrot":
            spec = "mandelbrot=s=640x360:r=30"
        inputs += ["-f", "lavfi", "-i", spec]
        labels.append(f"[{i}]trim=duration={d},setpts=PTS-STARTPTS[v{i}]")
    fc = ";".join(labels) + ";" + "".join(f"[v{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[v]"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", fc,
                    "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(dest)],
                   check=True)
    bounds = [0.0] + cuts[:-1] + [seconds]
    return [(round(a, 2), round(b, 2)) for a, b in zip(bounds, bounds[1:])]


def coverage(shots, times):
    return sum(1 for a, b in shots if any(a <= t < b for t in times)) / len(shots)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secondes", type=int, default=60)
    ap.add_argument("--seuil", type=float, default=0.2)
    ap.add_argument("--largeur", type=int, default=480)
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="watch-bench-"))
    try:
        video = work / "rapide.mp4"
        shots = make_video(video, a.secondes)
        # AVANT : corps à 1 image / 3,5 s, 360 px de large (commande de l'ancienne skill)
        (work / "old").mkdir()
        t0 = time.perf_counter()
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vf",
                        "fps=1/3.5,scale=360:-1", str(work / "old/f_%02d.jpg")], check=True)
        old_s = time.perf_counter() - t0
        old_n = len(list((work / "old").glob("*.jpg")))
        old_times = [(i + 0.5) * 3.5 for i in range(old_n)]  # fps=1/3.5 : image au centre de chaque intervalle
        # APRÈS : script adaptatif
        t0 = time.perf_counter()
        r = subprocess.run([sys.executable, str(KIT / "skills/watch-video/scripts/watch_video.py"), str(video),
                            "--out", str(work / "new"), "--no-transcript", "--sans-cache", "--max-images", "40",
                            "--seuil-scene", str(a.seuil), "--largeur", str(a.largeur)],
                           capture_output=True, text=True)
        new_s = time.perf_counter() - t0
        if r.returncode != 0:
            sys.exit(r.stderr)
        m = json.loads((work / "new/manifest.json").read_text())
        new_times = [i["t"] for i in m["images_corps"]]
        detected = m["plans_debuts_s"]
        truth = [b for _, b in shots[:-1]]
        hits = sum(1 for c in truth if any(abs(c - d) <= 0.07 for d in detected))
        tok = lambda w, h: round(w * h / 750)
        res = {
            "video": {"secondes": a.secondes, "plans_reels": len(shots), "graine": 42},
            "avant": {"images": old_n, "couverture_plans": round(coverage(shots, old_times), 3),
                      "secondes_calcul": round(old_s, 2), "tokens_images_estimes": old_n * tok(360, 203)},
            "apres": {"images": len(new_times), "couverture_plans": round(coverage(shots, new_times), 3),
                      "secondes_calcul": round(new_s, 2), "tokens_images_estimes": len(new_times) * tok(a.largeur, round(a.largeur * 9 / 16)),
                      "seuil": a.seuil, "largeur": a.largeur,
                      "coupes_detectees": len(detected), "coupes_reelles": len(truth),
                      "rappel_coupes": round(hits / len(truth), 3),
                      "precision_coupes": round(hits / len(detected), 3) if detected else None},
            "note": "Les planches du hook (identiques avant/après) ne sont pas comptées.",
        }
        print(json.dumps(res, indent=2, ensure_ascii=False))
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
