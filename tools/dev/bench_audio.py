#!/usr/bin/env python3
"""Banc d'essai audio P2 (signaux synthétiques à vérité connue).

    python3 tools/dev/bench_audio.py --work <dossier> --parole <corpus.wav> [--json resultats.json]

`--parole` : un corpus de tools/dev/speech_truth.py (son .json donne les plages de parole exactes).
Mesures : précision de loudnorm 1 passe / 2 passes ; gain de rapport signal/bruit d'afftdn (référence propre
connue) ; atténuation réelle de la musique pendant la parole (ducking).
"""
from __future__ import annotations

import argparse
import array
import json
import math
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from video_kit import audio as A  # noqa: E402


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def pcm(path: Path, rate: int = 48000) -> array.array:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(rate), "-"],
                         check=True, stdout=subprocess.PIPE).stdout
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder != "little":
        a.byteswap()
    return a


def snr(clean: array.array, test: array.array) -> float:
    """SNR (dB) de `test` par rapport à `clean`, gain optimal, décalage cherché sur ±1 ms (le kit compense le
    retard des filtres : un décalage résiduel serait un défaut, et ferait chuter ce chiffre)."""
    best = -1e9
    n = min(len(clean), len(test)) - 2000
    for lag in range(-48, 49, 2):
        num = den = cc = 0.0
        for i in range(1000, n, 5):  # sous-échantillonnage : estimation, suffisant pour comparer
            j = i + lag
            c, t = clean[i], test[j]
            num += c * t
            den += t * t
            cc += c * c
        if den == 0:
            continue
        g = num / den
        err = 0.0
        for i in range(1000, n, 5):
            d = clean[i] - g * test[i + lag]
            err += d * d
        val = 10 * math.log10(cc / err) if err > 0 else 99.0
        best = max(best, val)
    return round(best, 2)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--parole", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    w = Path(a.work)
    w.mkdir(parents=True, exist_ok=True)
    speech = Path(a.parole)
    truth = json.loads(speech.with_suffix(".json").read_text(encoding="utf-8"))
    dur = truth[-1]["fin"] + 0.8
    phr: dict = {}
    for x in truth:
        phr.setdefault(x["phrase"], []).append(x)
    speech_ranges = [(v[0]["debut"] + 0.05, v[-1]["fin"] - 0.05) for v in phr.values()]
    pauses = [(speech_ranges[i][1] + 0.4, speech_ranges[i + 1][0] - 0.4) for i in range(len(speech_ranges) - 1)]
    res: dict = {"date": time.strftime("%Y-%m-%d"), "parole": speech.name}

    # ---------------------------------------------------------------- signaux
    voice = w / "voix48.wav"
    ff("-i", str(speech), "-ar", "48000", "-ac", "1", str(voice))
    music = w / "musique.wav"
    ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*220*t)+0.15*sin(2*PI*277.2*t)+0.12*sin(2*PI*329.6*t)"
       "+0.05*sin(2*PI*55*t)*(1+sin(2*PI*2*t))':s=48000:d=8", "-ac", "2", str(music))
    loud_voice = w / "voix_forte.wav"
    ff("-i", str(voice), "-af", "volume=14dB,alimiter=limit=0.99", str(loud_voice))
    quiet_voice = w / "voix_faible.wav"
    ff("-i", str(voice), "-af", "volume=-18dB", str(quiet_voice))
    dyn = w / "dynamique.wav"  # passage très calme puis très fort : cas difficile pour une passe
    ff("-i", str(quiet_voice), "-i", str(loud_voice), "-filter_complex", "[0][1]concat=n=2:v=0:a=1", str(dyn))
    pink = w / "bruit_rose.wav"
    ff("-f", "lavfi", "-i", "anoisesrc=c=pink:a=0.1:d=20:r=48000:seed=3", str(pink))

    # ---------------------------------------------------------------- loudnorm
    rows = []
    for sig in (voice, loud_voice, quiet_voice, dyn, music, pink):
        before = A.measure(str(sig))
        row = {"signal": sig.stem, "avant_lufs": before["lufs"]}
        for passes in (1, 2):
            out = w / f"{sig.stem}_ln{passes}.wav"
            r = A.normalize(str(sig), out, -14.0, two_pass=passes == 2)
            row[f"p{passes}_lufs"] = r["apres"]["lufs"]
            row[f"p{passes}_tp"] = r["apres"]["true_peak"]
            row[f"p{passes}_type"] = r["type"]
            row[f"p{passes}_lra"] = r["apres"]["lra"]
        row["avant_lra"] = before["lra"]
        rows.append(row)
        print(row, flush=True)
    res["loudnorm"] = rows

    # ---------------------------------------------------------------- débruitage
    clean = pcm(voice)
    dn = []
    for amp in (0.01, 0.03):
        noisy = w / f"bruitee_{amp}.wav"
        ff("-i", str(voice), "-f", "lavfi", "-i", f"anoisesrc=c=pink:a={amp}:d=60:r=48000:seed=11",
           "-filter_complex", "[0][1]amix=inputs=2:duration=first:normalize=0", str(noisy))
        entry = {"bruit_amplitude": amp, "snr_avant_db": snr(clean, pcm(noisy)),
                 "bruit_pauses_avant_db": A.level_in(str(noisy), pauses),
                 "parole_avant_db": A.level_in(str(noisy), speech_ranges)}
        variants = [("auto_nr12", {"reduction_db": 12}), ("auto_nr24", {"reduction_db": 24}),
                    ("profil_nr12", {"reduction_db": 12, "sample": (pauses[0][0], pauses[0][1])}),
                    ("profil_nr24", {"reduction_db": 24, "sample": (pauses[0][0], pauses[0][1])})]
        for name, kw in variants:
            out = w / f"debruite_{amp}_{name}.wav"
            A.denoise(str(noisy), out, **kw)
            entry[name] = {"snr_db": snr(clean, pcm(out)), "bruit_pauses_db": A.level_in(str(out), pauses),
                           "parole_db": A.level_in(str(out), speech_ranges)}
        dn.append(entry)
        print(entry, flush=True)
    res["debruitage"] = dn

    # ---------------------------------------------------------------- ducking
    mix, mo = w / "mix.wav", w / "musique_attenuee.wav"
    A.duck(str(voice), str(music), mix, music_out=mo)
    ref_music = w / "musique_ref.wav"  # même chaîne sans compression : niveau de référence
    ff("-stream_loop", "-1", "-i", str(music), "-t", f"{dur:.3f}", "-af", "volume=-6dB", "-ar", "48000", str(ref_music))
    d = {"musique_pendant_parole_db": A.level_in(str(mo), speech_ranges),
         "musique_pendant_pauses_db": A.level_in(str(mo), [(p[0] + 0.3, p[1]) for p in pauses]),
         "musique_ref_db": A.level_in(str(ref_music), speech_ranges),
         "mix_lufs": A.measure(str(mix))["lufs"], "mix_crete": A.measure(str(mix))["true_peak"]}
    d["attenuation_db"] = round(d["musique_ref_db"] - d["musique_pendant_parole_db"], 2)
    d["remontee_pauses_db"] = round(d["musique_pendant_pauses_db"] - d["musique_pendant_parole_db"], 2)
    res["ducking"] = d
    print(d, flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
