"""Montage intelligent non destructif : coupe des silences, coupe par le texte, retrait des hésitations.

Tout produit une timeline (voir timeline.py) qui référence les originaux : rien n'est réécrit, le rendu est une
étape séparée. Les décisions sont expliquées (liste des coupes avec leur raison) pour pouvoir être relues.
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .core import run, trusted_which
from .timeline import Clip, Timeline, media_info

Range = Tuple[float, float]

# à incrémenter quand refine_words / relocate_fillers changent : invalide les mots mis en cache
REFINE_VERSION = 3

# Hésitations retirées par défaut. Whisper en supprime déjà beaucoup de lui-même (mesuré : voir docs/BENCHMARKS.md).
FILLERS = {
    "fr": {"euh", "heu", "euhm", "hum", "hmm", "mmh", "bah", "ben", "beh", "bref"},
    "en": {"uh", "um", "uhm", "erm", "er", "ah", "hmm", "mm"},
}


# ---------------------------------------------------------------------------- mesures audio
def envelope(path: str, step: float = 0.01, timeout: int = 3600) -> List[float]:
    """Niveau RMS (dBFS) par tranche de `step` secondes, calculé par ffmpeg (≈ 9 s pour une heure d'audio)."""
    n = int(round(16000 * step))
    rc, out = run(["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-i", path, "-vn", "-af",
                   f"aresample=16000,aformat=channel_layouts=mono,asetnsamples=n={n}:p=0,"
                   "astats=metadata=1:reset=1:measure_overall=RMS_level:measure_perchannel=none,"
                   "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-", "-f", "null", "-"], timeout=timeout)
    if rc != 0:
        raise ValueError(f"analyse audio impossible : {out.strip()[-300:]}")
    vals = []
    for m in re.finditer(r"RMS_level=(-?inf|-?[\d.]+)", out):
        v = m.group(1)
        vals.append(-120.0 if "inf" in v else max(-120.0, float(v)))
    return vals


def detect_silences(path: str, threshold_db: float = -35.0, min_silence: float = 0.4,
                    timeout: int = 3600) -> List[Range]:
    """Intervalles de silence selon ffmpeg silencedetect (seuil en dBFS, durée minimale en secondes)."""
    rc, out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
                   f"silencedetect=noise={threshold_db}dB:d={min_silence}", "-f", "null", "-"], timeout=timeout)
    if rc != 0:
        raise ValueError(f"analyse audio impossible : {out.strip()[-300:]}")
    res: List[Range] = []
    start: Optional[float] = None
    for kind, val in re.findall(r"silence_(start|end): (-?[\d.]+)", out):
        if kind == "start":
            start = max(0.0, float(val))
        elif start is not None:
            res.append((start, float(val)))
            start = None
    if start is not None:  # silence jusqu'à la fin
        res.append((start, float("inf")))
    return res


def suggest_threshold(env: Sequence[float]) -> float:
    """Seuil de silence adapté à l'enregistrement : à mi-chemin (en dB) entre le bruit de fond (10e centile)
    et la voix (90e centile), borné à [-60, -20] dBFS."""
    vals = sorted(env)
    if not vals:
        return -35.0
    floor, voice = vals[int(0.10 * (len(vals) - 1))], vals[int(0.90 * (len(vals) - 1))]
    return max(-60.0, min(-20.0, round((floor + voice) / 2, 1)))


# ---------------------------------------------------------------------------- intervalles
def merge(ranges: Iterable[Range], gap: float = 0.0) -> List[Range]:
    out: List[Range] = []
    for a, b in sorted(ranges):
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def complement(ranges: Sequence[Range], duration: float) -> List[Range]:
    out, t = [], 0.0
    for a, b in merge(ranges):
        if a > t:
            out.append((t, min(a, duration)))
        t = max(t, b)
    if t < duration:
        out.append((t, duration))
    return [(a, b) for a, b in out if b > a]


def keeps_from_silences(silences: Sequence[Range], duration: float, margin: float = 0.12,
                        min_keep: float = 0.25, join_gap: float = 0.25) -> List[Range]:
    """Parties gardées : tout sauf les silences, élargies de `margin` de chaque côté (souffle, attaque des
    consonnes), fusionnées si moins de `join_gap` les sépare, ignorées si plus courtes que `min_keep`."""
    speech = complement([(a, min(b, duration)) for a, b in silences], duration)
    padded = [(max(0.0, a - margin), min(duration, b + margin)) for a, b in speech]
    return [(a, b) for a, b in merge(padded, join_gap) if b - a >= min_keep]


# ---------------------------------------------------------------------------- transcription mot à mot
def find_model(models_dir: Path, preferred: Optional[str] = None) -> Optional[Path]:
    """Modèle whisper.cpp : chemin ou nom donné, sinon le plus précis présent dans `models_dir`."""
    if preferred:
        p = Path(preferred).expanduser()
        p = p if p.exists() else models_dir / preferred
        return p if p.exists() else None
    for n in ("ggml-large-v3-turbo-q5_0.bin", "ggml-small.bin", "ggml-base.bin"):
        if (models_dir / n).exists():
            return models_dir / n
    return None


def transcribe_words(path: str, model: Path, lang: str = "auto", work: Optional[Path] = None,
                     timeout: int = 7200) -> List[Dict[str, Any]]:
    """Mots horodatés par whisper.cpp (`-ml 1 -sow`, un mot par segment). Local, aucun envoi."""
    if not trusted_which("whisper-cli"):
        raise FileNotFoundError("whisper-cli introuvable (video-kit install --profil audio)")
    work = Path(work) if work else Path(path).parent
    wav, base = work / (Path(path).stem + ".16k.wav"), work / (Path(path).stem + ".mots")
    rc, out = run(["ffmpeg", "-y", "-hide_banner", "-v", "error", "-i", path, "-vn", "-ar", "16000", "-ac", "1",
                   str(wav)], timeout=timeout)
    if rc != 0:
        raise ValueError(f"extraction audio impossible : {out.strip()[-300:]}")
    try:
        rc, out = run(["whisper-cli", "-m", str(model), "-f", str(wav), "-l", lang, "-ml", "1", "-sow",
                       "-oj", "-ojf", "-of", str(base)], timeout=timeout)
        if rc != 0:
            raise ValueError(f"whisper-cli a échoué : {out.strip()[-300:]}")
        with open(str(base) + ".json", encoding="utf-8") as fh:
            data = json.load(fh)
    finally:
        if wav.exists():
            wav.unlink()
    return words_from_whisper(data)


def words_from_whisper(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    words = []
    for seg in data.get("transcription", []):
        text = seg.get("text", "").strip()
        if not text or (text.startswith("[") and text.endswith("]")):
            continue
        probs = [t.get("p", 1.0) for t in seg.get("tokens", []) if not t.get("text", "").startswith("[_")]
        words.append({"mot": text, "debut": seg["offsets"]["from"] / 1000.0, "fin": seg["offsets"]["to"] / 1000.0,
                      "p": round(min(probs), 3) if probs else None})
    return words


def refine_words(words: List[Dict[str, Any]], env: Sequence[float], step: float = 0.01, search: float = 0.3,
                 threshold_db: Optional[float] = None, min_word: float = 0.04) -> List[Dict[str, Any]]:
    """Recale les mots sur l'énergie du signal, avec une seule règle : un mot ne commence ni ne finit dans un silence.

    - Début estimé dans un silence → avancé jusqu'au premier son (sans dépasser la fin du mot).
      Début dans du son → reculé jusqu'au début de ce bloc sonore s'il est à moins de `search` s.
    - Fin estimée dans un silence → ramenée au dernier son du mot. Fin dans du son → prolongée jusqu'à la fin du
      bloc sonore s'il finit à moins de `search` s.
    - Jamais avant la fin du mot précédent ; un mot recalé de moins de `min_word` s (la queue du mot voisin)
      garde l'estimation Whisper.
    Ce n'est pas un alignement forcé : quand Whisper se trompe de plus d'un mot, l'erreur reste (mesures :
    docs/BENCHMARKS.md)."""
    if not words or not env:
        return words
    thr = suggest_threshold(env) if threshold_db is None else threshold_db
    loud = [v > thr for v in env]
    n = len(loud)
    idx = lambda t: min(max(int(round(t / step)), 0), n - 1)  # noqa: E731
    reach = int(round(search / step))
    out: List[Dict[str, Any]] = []
    for w in words:
        floor = idx(out[-1]["fin"]) if out else 0
        k0, k1 = max(idx(w["debut"]), floor), max(idx(w["fin"]) - 1, floor)
        a = k0
        if not loud[a]:
            while a < k1 and not loud[a]:
                a += 1
            if not loud[a]:
                a = k0  # aucun son dans le mot : on garde l'estimation
        else:
            b = a
            while b > floor and loud[b - 1] and k0 - b < reach:
                b -= 1
            if b == floor or not loud[b - 1]:
                a = b
        e = max(k1, a)
        if not loud[e]:
            while e > a and not loud[e]:
                e -= 1
        else:
            f = e
            while f + 1 < n and loud[f + 1] and f - k1 < reach:
                f += 1
            if f + 1 >= n or not loud[f + 1]:
                e = f
        if (e + 1 - a) * step < min_word:  # bloc trop court : probablement la queue du mot voisin
            prev = out[-1]["fin"] if out else 0.0
            out.append({**w, "debut": round(max(w["debut"], prev), 3), "fin": round(max(w["fin"], prev + step), 3)})
            continue
        out.append({**w, "debut": round(a * step, 3), "fin": round((e + 1) * step, 3)})
    return out


def relocate_fillers(words: List[Dict[str, Any]], env: Sequence[float], lang: str = "fr", step: float = 0.01,
                     min_gap: float = 0.05, threshold_db: Optional[float] = None) -> List[Dict[str, Any]]:
    """Whisper place souvent une hésitation (« euh ») dans le silence qui la précède, ou la tronque, et rattache
    son son au mot suivant. Si l'hésitation est muette, ou si le premier bloc sonore du mot suivant la prolonge
    sans interruption, et que ce mot contient deux blocs sonores séparés d'au moins `min_gap` s, le premier bloc
    est attribué à l'hésitation. Sinon rien ne change (et l'hésitation
    ne pourra pas être coupée proprement : le signaler plutôt que couper au hasard)."""
    if not words or not env:
        return words
    thr = suggest_threshold(env) if threshold_db is None else threshold_db
    loud = [v > thr for v in env]
    n = len(loud)
    idx = lambda t: min(max(int(round(t / step)), 0), n)  # noqa: E731
    out = [dict(w) for w in words]
    for i in range(len(out) - 1):
        f, nx = out[i], out[i + 1]
        if not is_filler(f["mot"], lang):
            continue
        silent = not any(loud[idx(f["debut"]):idx(f["fin"])])
        blocks, k, end = [], idx(nx["debut"]), idx(nx["fin"])
        while k < end:
            if loud[k]:
                j = k
                while j < end and loud[j]:
                    j += 1
                blocks.append((k, j))
                k = j
            else:
                k += 1
        # le son de l'hésitation a été rattaché au mot suivant : soit l'hésitation est muette, soit le premier bloc
        # sonore du mot suivant prolonge directement l'hésitation (même bloc coupé en deux par Whisper)
        continues = blocks and blocks[0][0] <= idx(f["fin"]) + 1 and loud[max(idx(f["fin"]) - 1, 0)]
        if len(blocks) >= 2 and (blocks[1][0] - blocks[0][1]) * step >= min_gap and (silent or continues):
            start = blocks[0][0] if silent else idx(f["debut"])
            f["debut"], f["fin"] = round(start * step, 3), round(blocks[0][1] * step, 3)
            f["deplace"] = True
            nx["debut"] = round(blocks[1][0] * step, 3)
    return out


# ---------------------------------------------------------------------------- coupe par le texte
def norm_word(w: str) -> str:
    w = unicodedata.normalize("NFKD", w.lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    return re.sub(r"[^\w']+", "", w).strip("'")


def is_filler(w: str, lang: str = "fr") -> bool:
    n = norm_word(w)
    pool = FILLERS.get(lang, set()) | (FILLERS["fr"] | FILLERS["en"] if lang == "auto" else set())
    return n in pool or bool(re.fullmatch(r"(e+u+h+|h+e+u+|u+h+|u+m+|h+m+|m+h+)", n))


def align_edit(words: Sequence[Dict[str, Any]], edited_text: str) -> Tuple[List[bool], Dict[str, Any]]:
    """Aligne un texte retouché (mots supprimés) sur la transcription. Retourne un booléen « gardé » par mot.
    Les mots ajoutés ou remplacés ne peuvent pas être fabriqués : ils sont signalés, jamais inventés."""
    a = [norm_word(w["mot"]) for w in words]
    b = [x for x in (norm_word(t) for t in edited_text.split()) if x]
    keep = [False] * len(a)
    added: List[str] = []
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for i in range(i1, i2):
                keep[i] = True
        elif op in ("insert", "replace"):
            added += b[j1:j2]
    stats = {"mots": len(a), "gardes": sum(keep), "retires": len(a) - sum(keep), "non_trouves": added,
             "ressemblance": round(sm.ratio(), 3)}
    return keep, stats


def keeps_from_words(words: Sequence[Dict[str, Any]], keep: Sequence[bool], duration: float,
                     margin: float = 0.06, join_gap: float = 0.3) -> List[Range]:
    """Plages gardées à partir des mots gardés. Une pause entre deux mots gardés consécutifs est conservée si elle
    est plus courte que `join_gap` (rythme naturel), sinon coupée."""
    ranges: List[Range] = []
    for w, k in zip(words, keep):
        if k:
            ranges.append((max(0.0, w["debut"] - margin), min(duration, w["fin"] + margin)))
    return merge(ranges, join_gap)


# ---------------------------------------------------------------------------- timeline
def timeline_from_keeps(media: str, keeps: Sequence[Range], name: str, info: Optional[Dict[str, Any]] = None,
                        reason: str = "") -> Timeline:
    info = info or media_info(media)
    rate = info.get("rate") or 30
    tl = Timeline(name, rate, info.get("width") or 1920, info.get("height") or 1080,
                  metadata={"source": media, "raison": reason})
    last = int(info["duration"] * float(tl.rate))
    for a, b in keeps:
        fa, fb = tl.frames(a), min(tl.frames(b), last)
        if fb > fa:
            tl.clips.append(Clip(media, fa, fb, has_audio=info.get("audio", True), has_video=info.get("video", True)))
    return tl


def summary(tl: Timeline, source_duration: float) -> Dict[str, Any]:
    kept = float(tl.seconds(tl.duration_frames))
    return {"duree_source": round(source_duration, 3), "duree_montee": round(kept, 3),
            "gain_s": round(source_duration - kept, 3),
            "gain_pct": round(100 * (source_duration - kept) / source_duration, 1) if source_duration else 0.0,
            "plans": len(tl.clips)}
