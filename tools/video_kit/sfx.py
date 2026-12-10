"""Sons générés (P10) : bruitages et lit musical **synthétisés** (bibliothèque standard seulement, graine fixe).

Aucun échantillon tiers : les droits ne dépendent de personne (le son est calculé). Les mêmes paramètres donnent
exactement les mêmes octets. C'est une direction sonore de maquette honnête : utile pour caler le rythme, les
accents et le ducking ; une musique composée ou une banque libre vérifiée peut la remplacer ensuite.

  python -m video_kit.sfx bibliotheque <dossier>                 → un .wav par son de SOUNDS + index.json
  python -m video_kit.sfx musique <sortie.wav> --segments plan.json  (segments [{debut, duree, humeur}])
"""
from __future__ import annotations

import array
import json
import math
import random
import sys
import wave
from pathlib import Path
from typing import Callable, Dict, List, Sequence

SR = 44100


def _out(samples: Sequence[float], path: Path, sr: int = SR) -> Path:
    peak = max(1e-9, max(abs(x) for x in samples))
    k = 0.89 / peak if peak > 0.89 else 1.0
    a = array.array("h", (int(max(-1.0, min(1.0, x * k)) * 32767) for x in samples))
    if sys.byteorder == "big":
        a.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())
    return path


def _noise(n: int, seed: int) -> List[float]:
    r = random.Random(seed)
    return [r.uniform(-1, 1) for _ in range(n)]


def _lowpass(x: List[float], cut: Callable[[int], float]) -> List[float]:
    """passe-bas à un pôle ; `cut(i)` = fréquence de coupure (Hz) à l'échantillon i (balayage possible)"""
    y, prev = [], 0.0
    for i, v in enumerate(x):
        a = 1 - math.exp(-2 * math.pi * cut(i) / SR)
        prev += a * (v - prev)
        y.append(prev)
    return y


def pop(seed=1):
    n = int(0.09 * SR)
    return [math.sin(2 * math.pi * (300 + 700 * math.exp(-i / (0.012 * SR))) * i / SR) * math.exp(-i / (0.025 * SR))
            for i in range(n)]


def tic(seed=2):
    n = int(0.03 * SR)
    return [math.sin(2 * math.pi * 2100 * i / SR) * math.exp(-i / (0.004 * SR)) for i in range(n)]


def crayon(seed=3):
    n = int(0.55 * SR)
    hp = _noise(n, seed)
    hp = [v - u for v, u in zip(hp, _lowpass(hp, lambda i: 1800))]          # passe-haut : grain du papier
    return [v * 0.6 * (0.55 + 0.45 * math.sin(2 * math.pi * 9 * i / SR)) * math.sin(math.pi * i / n) for i, v in enumerate(hp)]


def coup_sourd(seed=4):
    n = int(0.32 * SR)
    nz = _lowpass(_noise(n, seed), lambda i: 400)
    return [(math.sin(2 * math.pi * (55 + 40 * math.exp(-i / (0.03 * SR))) * i / SR) + 0.8 * nz[i])
            * math.exp(-i / (0.07 * SR)) for i in range(n)]


def _whoosh(rising: bool, seed: int):
    n = int(0.8 * SR)
    lo, hi = 300.0, 4500.0
    f = (lambda i: lo + (hi - lo) * (i / n) ** 1.5) if rising else (lambda i: hi - (hi - lo) * (i / n) ** 0.7)
    x = _lowpass(_noise(n, seed), f)
    return [v * 2.4 * math.sin(math.pi * i / n) ** 2 for i, v in enumerate(x)]


def souffle_montant(seed=5):
    return _whoosh(True, seed)


def souffle_descendant(seed=6):
    return _whoosh(False, seed)


def page(seed=7):
    n = int(0.38 * SR)
    x = _noise(n, seed)
    x = [v - u for v, u in zip(x, _lowpass(x, lambda i: 900))]
    x = _lowpass(x, lambda i: 5000)
    r = random.Random(seed)
    crinkle = [1.0 + (2.0 if r.random() < 0.004 else 0.0) for _ in range(n)]
    return [v * c * math.sin(math.pi * i / n) ** 0.6 for i, (v, c) in enumerate(zip(x, crinkle))]


def accord(seed=8):
    n = int(1.6 * SR)
    fr = (523.25, 659.25, 783.99, 1046.5)
    return [sum(math.sin(2 * math.pi * f * i / SR) / (1 + k) for k, f in enumerate(fr)) * 0.45
            * (1 - math.exp(-i / (0.01 * SR))) * math.exp(-i / (0.5 * SR)) for i in range(n)]


def montee(seed=9):
    n = int(1.1 * SR)
    x = _lowpass(_noise(n, seed), lambda i: 400 + 5000 * (i / n) ** 2)
    ph, out = 0.0, []
    for i in range(n):
        ph += 2 * math.pi * (180 + 520 * (i / n) ** 2) / SR
        out.append((0.6 * x[i] * 2 + 0.25 * math.sin(ph)) * (i / n) ** 1.6)
    return out


SOUNDS: Dict[str, Callable] = {
    "pop": pop, "tic": tic, "crayon": crayon, "coup-sourd": coup_sourd, "souffle-montant": souffle_montant,
    "souffle-descendant": souffle_descendant, "page": page, "accord": accord, "montee": montee,
}


def library(folder: Path) -> Dict[str, str]:
    folder = Path(folder)
    idx = {}
    for name, fn in SOUNDS.items():
        _out(fn(), folder / f"{name}.wav")
        idx[name] = f"{name}.wav"
    (folder / "index.json").write_text(json.dumps({
        "schema": "video-kit-sons/1", "sons": idx, "frequence": SR,
        "droits": "générés procéduralement par video_kit.sfx (aucun échantillon tiers)"}, indent=1,
        ensure_ascii=False) + "\n", encoding="utf-8")
    return idx


# ---------------------------------------------------------------- lit musical
MOODS = {
    # humeur : (notes de l'accord en Hz par mesure, timbre, tempo bpm, motif rythmique)
    "ludique": ([(261.63, 329.63, 392.0), (293.66, 349.23, 440.0), (246.94, 293.66, 392.0), (261.63, 329.63, 392.0)],
                "pince", 104, (0, 0.5, 1.5, 2, 3)),
    "tic-tac": ([(220.0, 261.63, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (196.0, 246.94, 329.63)],
                "pince", 92, (0, 1, 2, 3, 3.5)),
    "grave": ([(110.0, 164.81, 220.0), (98.0, 146.83, 196.0), (87.31, 130.81, 174.61), (98.0, 146.83, 196.0)],
              "nappe", 60, ()),
}


def music(segments: List[Dict], path: Path, fade: float = 1.0) -> Path:
    """Lit musical : chaque segment {debut, duree, humeur} ; fondu enchaîné de `fade` s entre humeurs.

    Mêmes formules et même ordre des opérations flottantes que la version d'origine (sortie identique à l'octet,
    vérifiée par le banc de docs/RUST.md), mais pulsations et constantes calculées hors de la boucle par échantillon
    (−36 à −42 % de temps mesuré)."""
    sin, exp, pi = math.sin, math.exp, math.pi
    total = max(s["debut"] + s["duree"] for s in segments) + fade
    n = int(total * SR)
    out = [0.0] * n
    for s in segments:
        chords, timbre, bpm, motif = MOODS.get(s["humeur"], MOODS["ludique"])
        beat = 60.0 / bpm
        lo, hi = s["debut"] - fade / 2, s["debut"] + s["duree"] + fade / 2
        a0, a1 = int(max(0, lo) * SR), int(min(total, hi) * SR)
        bar = 4 * beat
        nm = len(motif)
        offs = [pos * beat for pos in motif]
        # par accord : (2π·f, 4π·f) des notes du motif, puis (2π·f, 2π·f·1.003) de la nappe, et la basse
        notes = [[(2 * pi * (ch[k % len(ch)] * (2 if k == nm - 1 else 1)),
                   4 * pi * (ch[k % len(ch)] * (2 if k == nm - 1 else 1))) for k in range(nm)] for ch in chords]
        pad = [[(2 * pi * f, 2 * pi * f * 1.003) for f in ch] for ch in chords]
        bass = [2 * pi * ch[0] / 2 for ch in chords]
        nch = len(chords)
        for i in range(a0, a1):
            t = i / SR
            env = min(1.0, (t - lo) / fade, (hi - t) / fade)
            if env <= 0:
                continue
            c = int(t / bar) % nch
            if timbre == "nappe":
                sw = 0.5 + 0.5 * sin(2 * pi * t / (bar * 2))
                v = 0
                for w, x in pad[c]:
                    v += sin(w * t) + 0.5 * sin(x * t)
                v *= 0.10 + 0.05 * sw
            else:
                tb = t % bar
                v = 0.0
                nc = notes[c]
                for k in range(nm):
                    dt = tb - offs[k]
                    if 0 <= dt < 1.2:
                        w, w4 = nc[k]
                        v += 0.33 * ((sin(w * dt) + 0.3 * sin(w4 * dt)) * exp(-dt * 7))
                v += 0.05 * sin(bass[c] * t)
            out[i] += v * env
    return _out(out, Path(path))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="video_kit.sfx")
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("bibliotheque")
    b.add_argument("dossier")
    m = sp.add_parser("musique")
    m.add_argument("sortie")
    m.add_argument("--segments", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "bibliotheque":
        print(json.dumps(library(Path(a.dossier)), ensure_ascii=False))
    else:
        print(music(json.loads(Path(a.segments).read_text(encoding="utf-8")), Path(a.sortie)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
