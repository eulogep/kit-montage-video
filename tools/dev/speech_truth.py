#!/usr/bin/env python3
"""Fabrique une parole de synthèse dont on connaît, à l'échantillon près, le début et la fin de chaque mot.

Chaque mot est synthétisé seul (`say`, macOS), rogné à son énergie réelle, puis placé à un instant choisi.
Sert de vérité terrain pour mesurer la coupe des silences, l'alignement Whisper et le calage des sous-titres.

    python3 tools/dev/speech_truth.py sortie.wav --voix Thomas --texte "Bonjour à tous. | Aujourd'hui on parle montage."
"|" sépare des phrases (pause longue) ; les mots d'une phrase sont séparés par une pause courte.
Écrit sortie.wav (16 kHz mono) et sortie.json : [{"mot","debut","fin","phrase"}] en secondes.
"""
from __future__ import annotations

import argparse
import array
import json
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Sequence

RATE = 16000


def _pcm(path: Path) -> array.array:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                         check=True, stdout=subprocess.PIPE).stdout
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder != "little":
        a.byteswap()
    return a


def _trim(a: array.array, seuil_db: float = -45.0, fenetre: int = 160) -> array.array:
    """Rogne au premier et au dernier bloc de 10 ms dont l'énergie dépasse le seuil."""
    lim = 32768 * 10 ** (seuil_db / 20)
    blocs = [i for i in range(0, len(a) - fenetre, fenetre)
             if math.sqrt(sum(x * x for x in a[i:i + fenetre]) / fenetre) > lim]
    if not blocs:
        raise ValueError("mot silencieux")
    return a[blocs[0]:blocs[-1] + fenetre]


def synthesize(phrases: Sequence[Sequence[str]], out: Path, voix: str = "Thomas", pause_mot: float = 0.08,
               pause_phrase: float = 1.2, debut: float = 0.5, fin: float = 0.8) -> List[Dict[str, Any]]:
    if not shutil.which("say"):
        raise RuntimeError("`say` (macOS) est nécessaire")
    work = Path(tempfile.mkdtemp(prefix="speech-truth-"))
    try:
        signal = array.array("h", [0] * int(debut * RATE))
        verite: List[Dict[str, Any]] = []
        for p, mots in enumerate(phrases):
            if p:
                signal.extend([0] * int(pause_phrase * RATE))
            for i, mot in enumerate(mots):
                if i:
                    signal.extend([0] * int(pause_mot * RATE))
                f = work / f"m{len(verite)}.aiff"
                subprocess.run(["say", "-v", voix, "-o", str(f), mot], check=True)
                pcm = _trim(_pcm(f))
                verite.append({"mot": mot, "debut": len(signal) / RATE, "fin": (len(signal) + len(pcm)) / RATE,
                               "phrase": p})
                signal.extend(pcm)
        signal.extend([0] * int(fin * RATE))
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(signal.tobytes() if sys.byteorder == "little" else _swapped(signal))
        out.with_suffix(".json").write_text(json.dumps(verite, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return verite
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _swapped(a: array.array) -> bytes:
    b = array.array("h", a)
    b.byteswap()
    return b.tobytes()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sortie")
    ap.add_argument("--texte", required=True, help="phrases séparées par |")
    ap.add_argument("--voix", default="Thomas")
    ap.add_argument("--pause-mot", type=float, default=0.08)
    ap.add_argument("--pause-phrase", type=float, default=1.2)
    a = ap.parse_args()
    phrases = [p.split() for p in a.texte.split("|") if p.strip()]
    v = synthesize(phrases, Path(a.sortie), a.voix, a.pause_mot, a.pause_phrase)
    print(f"{len(v)} mots, {v[-1]['fin']:.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
