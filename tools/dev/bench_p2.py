#!/usr/bin/env python3
"""Banc d'essai P2 : montage intelligent et sous-titres, mesurés contre une vérité terrain synthétique.

    python3 tools/dev/bench_p2.py --work <dossier> --modele <ggml-*.bin> [--modele …] [--json resultats.json]

Corpus : phrases dites mot par mot par `say` (macOS) avec des instants connus (tools/dev/speech_truth.py),
sans bruit puis avec un bruit rose ajouté. Limite connue : les mots sont séparés par 80 ms de silence, ce qui est
plus facile qu'une parole naturelle enchaînée ; les chiffres sont donc une borne optimiste pour le recalage.
"""
from __future__ import annotations

import argparse
import difflib
import json
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "dev"))

from speech_truth import synthesize  # noqa: E402
from video_kit import captions as C  # noqa: E402
from video_kit import editing as E  # noqa: E402

CORPUS = {
    "fr-thomas": ("Thomas", "fr", [
        "Bonjour tout le monde et bienvenue sur la chaîne.",
        "Aujourd'hui nous allons parler du montage vidéo.",
        "Euh alors voici le premier conseil.",
        "Coupez les silences et gardez le rythme.",
        "Ensuite ajoutez des sous-titres lisibles sur mobile.",
        "Hum vérifiez toujours le son avant de publier.",
    ]),
    "fr-amelie": ("Amélie", "fr", [
        "La lumière naturelle change tout dans une vidéo.",
        "Placez la caméra face à la fenêtre.",
        "Euh évitez le contre-jour quand vous filmez.",
        "Un bon micro compte plus que la caméra.",
        "Enregistrez trente secondes de silence pour le bruit de fond.",
    ]),
    "en-samantha": ("Samantha", "en", [
        "Welcome back to the channel everyone.",
        "Today we are going to talk about editing.",
        "Um the first tip is simple.",
        "Cut the silences and keep the pace.",
        "Uh always check the audio before you publish.",
    ]),
}


def add_noise(src: Path, dst: Path, amplitude: float = 0.006) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-f", "lavfi", "-i",
                    f"anoisesrc=c=pink:a={amplitude}:d=600:r=16000:seed=7", "-filter_complex",
                    "[0][1]amix=inputs=2:duration=first:normalize=0", str(dst)], check=True)


def pairs(truth, words):
    a = [E.norm_word(x["mot"]) for x in truth]
    b = [E.norm_word(x["mot"]) for x in words]
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    return [(i, j) for blk in sm.get_matching_blocks() for i, j in zip(range(blk.a, blk.a + blk.size),
                                                                        range(blk.b, blk.b + blk.size))]


def stats(errs):
    errs = sorted(errs)
    if not errs:
        return {}
    return {"n": len(errs), "mediane_ms": round(1000 * st.median(errs)), "p90_ms": round(1000 * errs[int(.9 * (len(errs) - 1))]),
            "max_ms": round(1000 * errs[-1]), "part_100ms": round(sum(1 for e in errs if e <= .1) / len(errs), 3)}


def bench_silences(wav: Path, truth, duration: float):
    env = E.envelope(str(wav))
    thr = E.suggest_threshold(env)
    sil = E.detect_silences(str(wav), thr, 0.4)
    keeps = E.keeps_from_silences(sil, duration, margin=0.0, min_keep=0.25, join_gap=0.0)
    phr = {}
    for w in truth:
        phr.setdefault(w["phrase"], []).append(w)
    ref = [(ws[0]["debut"], ws[-1]["fin"]) for ws in phr.values()]
    res = {"seuil_db": thr, "plages": len(keeps), "plages_attendues": len(ref)}
    if len(keeps) == len(ref):
        errs = [abs(k[0] - r[0]) for k, r in zip(keeps, ref)] + [abs(k[1] - r[1]) for k, r in zip(keeps, ref)]
        res["ecart_bords"] = stats(errs)
    return res, env


def bench_text_cut(wav: Path, truth, words, duration: float, lang: str):
    """Retire les hésitations vraies (vérité) via le texte : le texte retouché = transcription sans hésitations.
    Mesure : part des mots vrais gardés intacts, part des hésitations retirées, coupes tombant dans un mot."""
    keep_flags = [not E.is_filler(w["mot"], lang) for w in words]
    keeps = E.keeps_from_words(words, keep_flags, duration)
    def kept_fraction(w):
        tot = w["fin"] - w["debut"]
        cov = sum(max(0.0, min(b, w["fin"]) - max(a, w["debut"])) for a, b in keeps)
        return cov / tot
    fill = [w for w in truth if E.is_filler(w["mot"], lang)]
    real = [w for w in truth if not E.is_filler(w["mot"], lang)]
    whole = sum(1 for w in real if kept_fraction(w) > 0.98)
    removed = sum(1 for w in fill if kept_fraction(w) < 0.1)
    return {"mots_vrais": len(real), "mots_intacts": whole, "hesitations_vraies": len(fill),
            "hesitations_transcrites": sum(1 for w in words if E.is_filler(w["mot"], lang)),
            "hesitations_retirees": removed, "plans": len(keeps)}


def bench_captions(truth, words, pr):
    """Écart entre le début (et la fin) de chaque réplique et le vrai début du premier mot (fin du dernier)."""
    jmap = {j: i for i, j in pr}
    cues = C.build_cues([{**w, "i": k} for k, w in enumerate(words)])
    starts, ends = [], []
    for c in cues:
        j0, j1 = c["words"][0]["i"], c["words"][-1]["i"]
        if j0 in jmap:
            starts.append(c["start"] - truth[jmap[j0]]["debut"])
        if j1 in jmap:
            ends.append(c["end"] - truth[jmap[j1]]["fin"])
    early = sum(1 for x in starts if x < -0.1)
    return {"repliques": len(cues), "debut": stats([abs(x) for x in starts]), "fin": stats([abs(x) for x in ends]),
            "en_avance_plus_100ms": early, "en_retard_plus_100ms": sum(1 for x in starts if x > 0.1)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--modele", action="append", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    results = {"date": time.strftime("%Y-%m-%d"), "corpus": {}}
    for name, (voice, lang, phrases) in CORPUS.items():
        clean = work / f"{name}.wav"
        if not clean.exists() or not clean.with_suffix(".json").exists():
            synthesize([p.split() for p in phrases], clean, voice)
        truth = json.loads(clean.with_suffix(".json").read_text(encoding="utf-8"))
        noisy = work / f"{name}-bruit.wav"
        if not noisy.exists():
            add_noise(clean, noisy)
        duration = truth[-1]["fin"] + 0.8
        for cond, wav in (("propre", clean), ("bruit", noisy)):
            key = f"{name}/{cond}"
            res, env = bench_silences(wav, truth, duration)
            entry = {"mots": len(truth), "silences": res, "modeles": {}}
            for model in a.modele:
                m = Path(model)
                t0 = time.time()
                words = E.transcribe_words(str(wav), m, lang, work)
                el = time.time() - t0
                pr = pairs(truth, words)
                ref = E.relocate_fillers(E.refine_words(words, env), env, lang)
                entry["modeles"][m.stem] = {
                    "secondes": round(el, 2), "mots_transcrits": len(words), "mots_apparies": len(pr),
                    "texte": " ".join(w["mot"] for w in words),
                    "debut_brut": stats([abs(words[j]["debut"] - truth[i]["debut"]) for i, j in pr]),
                    "fin_brut": stats([abs(words[j]["fin"] - truth[i]["fin"]) for i, j in pr]),
                    "debut_recale": stats([abs(ref[j]["debut"] - truth[i]["debut"]) for i, j in pr]),
                    "fin_recale": stats([abs(ref[j]["fin"] - truth[i]["fin"]) for i, j in pr]),
                    "coupe_texte_brut": bench_text_cut(wav, truth, words, duration, lang),
                    "coupe_texte_recale": bench_text_cut(wav, truth, ref, duration, lang),
                    "sous_titres_brut": bench_captions(truth, words, pr),
                    "sous_titres_recale": bench_captions(truth, ref, pr),
                }
            results["corpus"][key] = entry
            print(key, json.dumps(entry, ensure_ascii=False)[:2000], flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
