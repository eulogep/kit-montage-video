#!/usr/bin/env python3
"""Banc d'essai P3 : couleurs de marque et réalisateur (vérités connues, mesures indépendantes).

    python3 tools/dev/bench_p3.py --work <dossier vide> [--modele ggml-base.bin] [--json resultats.json]

1. Couleurs : aplats encodés en H.264 4:2:0 (sans étiquette, puis étiquetés BT.709) → ΔE00 entre la couleur
   décodée par le kit et la vraie ; part de palette mesurée sur des vidéos dont on connaît la composition.
2. Réalisateur : un film de 5 scènes rendu dans un HOME isolé.
   - images : total exact = somme des scènes ;
   - sous-titres : pour chaque réplique, début de la parole cherché de −150 à +500 ms sur le son final (enveloppe 10 ms, seuil
     −40 dBFS) comparé au début annoncé ; niveau juste avant (doit être un silence) ;
   - voix : transcription Whisper du film comparée au script (taux d'erreur sur les mots), si un modèle est donné ;
   - temps : premier rendu, rendu sans changement (cache), rendu après modification d'une scène.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import statistics
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def colours(work: Path) -> dict:
    from video_kit.colors import delta_e00, hex_to_rgb, palette_report, rgb_to_lab, sample_pixels
    rows = []
    cols = ["FF5A1F", "1E3A8A", "10B981", "F5F5F4", "111827", "808080", "FFD400"]
    for tag in ("sans_etiquette", "bt709"):
        for c in cols:
            f = work / f"aplat_{tag}_{c}.mp4"
            extra = (["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries",
                      "bt709", "-color_trc", "bt709"] if tag == "bt709" else [])
            ff("-f", "lavfi", "-i", f"color=c=0x{c}:s=640x360:d=1:r=30", *extra, "-c:v", "libx264", "-pix_fmt",
               "yuv420p", str(f))
            px = sample_pixels(str(f), frames=3)
            mean = [statistics.mean(p[i] for p in px) for i in range(3)]
            rows.append({"etiquette": tag, "couleur": "#" + c,
                         "delta_e00": round(delta_e00(rgb_to_lab(mean), rgb_to_lab(hex_to_rgb(c))), 2)})
    pal = {"primaire": "#FF5A1F", "secondaire": "#1E3A8A", "fond": "#111827"}
    # composition connue : moitié primaire, moitié secondaire → 100 % palette ; vert pur → 0 %
    half = work / "moitie.mp4"
    ff("-f", "lavfi", "-i", "color=c=0xFF5A1F:s=320x180:d=2:r=30", "-f", "lavfi", "-i", "color=c=0x1E3A8A:s=320x180:d=2:r=30",
       "-filter_complex", "[0][1]hstack", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(half))
    green = work / "vert.mp4"
    ff("-f", "lavfi", "-i", "color=c=0x00FF00:s=640x360:d=2:r=30", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(green))
    mix = work / "mire.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mix))
    comp = {}
    for name, f, truth in (("moitie_primaire_secondaire", half, 1.0), ("vert_pur", green, 0.0), ("mire_testsrc2", mix, None)):
        r = palette_report(sample_pixels(str(f), frames=6), pal, 10.0)
        comp[name] = {"part_palette": r["part_palette"], "verite": truth,
                      "par_couleur": {k: v["part"] for k, v in r["par_couleur"].items()},
                      "hors_palette": r["hors_palette_dominantes"][:2]}
    des = [r["delta_e00"] for r in rows]
    return {"aplats": rows, "delta_e00_max": max(des), "delta_e00_median": statistics.median(des), "compositions": comp}


SCRIPT = [
    {"id": "intro", "narration": "Trois astuces pour monter plus vite. Elles ne demandent aucun logiciel payant.",
     "visuel": {"type": "couleur", "couleur": "primaire"}},
    {"id": "silences", "narration": "Première astuce : retirez les silences avant tout le reste, le rythme change "
                                    "immédiatement, et votre spectateur reste avec vous.",
     "visuel": {"type": "video", "fichier": "plan.mp4", "debut": 1}},
    {"id": "texte", "narration": "Deuxième astuce : montez par le texte. Supprimez une phrase, le plan suit.",
     "visuel": {"type": "image", "fichier": "image.png"}},
    {"id": "son", "narration": "Troisième astuce : réglez la sonie à la fin, une seule fois, sur le fichier final.",
     "visuel": {"type": "couleur", "couleur": "secondaire"}},
    {"id": "fin", "narration": "", "duree_s": 2, "visuel": {"type": "couleur", "couleur": "accent-1"}},
]


def norm_words(text: str) -> list:
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", t)


def director(work: Path, model: str = None) -> dict:
    os.environ["VIDEO_KIT_HOME"] = str(work / "home")
    from video_kit import director as D
    from video_kit.brand import BrandStore, template
    from video_kit.editing import envelope
    b = template("Bench")
    b["couleurs"].update({"primaire": "#FF5A1F", "secondaire": "#1E3A8A", "fond": "#111827", "texte": "#F5F5F4",
                          "accents": ["#10B981"]})
    BrandStore().save(b, overwrite=True)
    root = work / "film"
    D.create(root, "Bench P3", "youtube", "Bench", 40)
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(root / "plan.mp4"))
    ff("-f", "lavfi", "-i", "mandelbrot=s=800x800", "-frames:v", "1", str(root / "image.png"))
    script = {"schema": D.SCRIPT_SCHEMA, "titre": "Bench P3", "scenes": SCRIPT}
    (root / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    film = D.Film(root)
    t = time.monotonic()
    r1 = D.render(film)
    t1 = time.monotonic() - t
    t = time.monotonic()
    r2 = D.render(film)
    t2 = time.monotonic() - t
    script["scenes"][3]["narration"] = "Troisième astuce : réglez la sonie à la toute fin, sur le fichier final."
    (root / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    t = time.monotonic()
    r3 = D.render(film)
    t3 = time.monotonic() - t
    final = Path(r3["fichiers"]["video"])
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                                       "stream=codec_type,nb_read_frames:format=duration", "-of", "json", str(final)],
                                      check=True, stdout=subprocess.PIPE).stdout)
    vframes = next(int(s["nb_read_frames"]) for s in probe["streams"] if s["codec_type"] == "video")
    expected = sum(s["images"] for s in r3["scenes"])
    # début de parole mesuré sur le son final
    env = envelope(str(final), 0.01)
    from video_kit.qc import parse_srt
    cues = parse_srt(Path(r3["fichiers"]["srt"]))
    offsets, before = [], []
    for c in cues:
        s = c["start"]
        lo, hi = int(max(0, s - 0.15) / 0.01), int((s + 0.5) / 0.01)  # les pauses entre répliques font ≥ 0,18 s
        onset = next((i * 0.01 for i in range(lo, min(hi, len(env))) if env[i] > -40), None)
        if onset is not None:
            offsets.append(round((onset - s) * 1000))
        pre = env[max(0, int((s - 0.15) / 0.01)):int((s - 0.02) / 0.01)]
        if pre:
            before.append(max(pre))
    res = {"rendu_initial_s": round(t1, 1), "rendu_sans_changement_s": round(t2, 1),
           "rendu_une_scene_modifiee_s": round(t3, 1),
           "scenes_recalculees": [r1["scenes_recalculees"], r2["scenes_recalculees"], r3["scenes_recalculees"]],
           "images_video": vframes, "images_attendues": expected, "duree_s": r3["duree_s"],
           "repliques": len(cues), "ecart_debut_parole_ms": {"min": min(offsets), "max": max(offsets),
                                                             "mediane": statistics.median(offsets), "n": len(offsets)},
           "niveau_max_avant_replique_dbfs": round(max(before), 1),
           "sonie_finale": r3.get("sonie"), "qc": r3.get("qc", {}).get("verdict"),
           "qc_problemes": [f"{c['check']} : {c['detail']}" for c in r3.get("qc", {}).get("problemes", [])],
           "alertes": r3["alertes"]}
    if model:
        from video_kit.editing import transcribe_words
        (work / "whisper").mkdir(parents=True, exist_ok=True)
        words = transcribe_words(str(final), Path(model), "fr", work / "whisper")
        hyp = norm_words(" ".join(w["mot"] for w in words))
        ref = norm_words(" ".join(s["narration"] for s in script["scenes"]))
        sm = difflib.SequenceMatcher(a=ref, b=hyp, autojunk=False)
        errors = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")
        res["whisper_taux_erreur_mots"] = round(errors / len(ref), 3)
        res["whisper_modele"] = Path(model).name
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--modele")
    ap.add_argument("--json")
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    out = {"date": time.strftime("%Y-%m-%d"), "machine": os.uname().machine, "couleurs": colours(work),
           "realisateur": director(work, a.modele)}
    text = json.dumps(out, indent=1, ensure_ascii=False)
    print(text)
    if a.json:
        Path(a.json).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
