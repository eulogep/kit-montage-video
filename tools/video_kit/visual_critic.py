"""Visual Critic (P10) : signaux objectifs de « plans pauvres » à partir du storyboard ET des images réellement
rendues. Ce sont des **alertes à examiner**, jamais des défauts automatiques : un plan minimaliste voulu peut être
excellent (le déclarer : `"plan_fixe": "raison"` ou `"visual": {"intention": …}`).

Mesures seulement (aucun score artistique) :
- composition : signature de chaque scène (fond, personnages arrondis, titre, accessoires, caméra) ; suites de
  scènes à composition identique ; nombre de compositions distinctes ;
- représentation : scènes « personnages + parole » sans accessoire, carte, bulle ni intention visuelle déclarée ;
  répliques porteuses d'un fait (année, nombre, étude, expérience) sans représentation visuelle ;
- caméra et décor : scènes avec un mouvement de caméra déclaré, fonds distincts ;
- images rendues (si une vidéo est fournie) : image du milieu de chaque scène, différence moyenne avec la scène
  précédente (miniature 32×18 en niveaux de gris) → scènes consécutives visuellement quasi identiques ; planche.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import run

REPEAT_RUN = 3                 # à partir de 3 scènes consécutives de même composition : alerte
NEAR_IDENTICAL = 6.0           # différence moyenne (0–255) sous laquelle deux images de scènes se ressemblent
FACT_RE = re.compile(r"\b(\d{1,3}(?:,\d{3})+|1[89]\d\d|20\d\d|\d+(?:[.,]\d+)?\s?%|\d{2,}|study|studies|experiment|participants|"
                     r"researchers?|étude|études|expérience|chercheurs?|participants?)\b", re.I)


def _layout(s: Dict[str, Any]) -> Tuple:
    chars = tuple(sorted((c.get("type", "?"), round(float(c.get("x", 0.5)) * 10) / 10) for c in s.get("chars", [])))
    return (s.get("bg", ""), chars, bool(s.get("title")), len(s.get("props") or []),
            json.dumps(s.get("camera"), sort_keys=True) if s.get("camera") else "")


def _has_visual(s: Dict[str, Any]) -> bool:
    return bool(s.get("props") or s.get("title") or s.get("visual") or s.get("plan_fixe")
                or any(c.get("bubble") for c in s.get("chars", [])))


def storyboard_signals(sb: Dict[str, Any], durations: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    scenes = sb.get("scenes", [])
    n = len(scenes)
    durations = list(durations or [float(s.get("duration") or 0) for s in scenes])
    lay = [_layout(s) for s in scenes]
    runs: List[Dict[str, Any]] = []
    i = 0
    while i < n:
        j = i
        while j + 1 < n and lay[j + 1] == lay[i]:
            j += 1
        if j - i + 1 >= REPEAT_RUN:
            runs.append({"scenes": [i + 1, j + 1], "longueur": j - i + 1})
        i = j + 1
    talking = [k + 1 for k, s in enumerate(scenes) if not _has_visual(s)]
    facts = [{"scene": k + 1, "indices": sorted({m.group(0).lower() for m in FACT_RE.finditer(s.get("line") or "")})}
             for k, s in enumerate(scenes) if FACT_RE.search(s.get("line") or "") and not (s.get("props") or s.get("visual"))]
    longest, cur = 0.0, 0.0
    for k, s in enumerate(scenes):
        cur = 0.0 if (s.get("props") or s.get("visual")) else cur + (durations[k] if k < len(durations) else 0.0)
        longest = max(longest, cur)
    alerts = []
    for r in runs:
        alerts.append({"type": "composition_repetee", "scenes": r["scenes"],
                       "detail": f"{r['longueur']} scènes consécutives avec la même composition"})
    for f in facts:
        alerts.append({"type": "fait_non_montre", "scenes": [f["scene"], f["scene"]],
                       "detail": "réplique porteuse d'un fait (" + ", ".join(f["indices"][:4]) + ") sans représentation visuelle"})
    return {
        "scenes": n,
        "compositions_distinctes": len(set(lay)),
        "fonds_distincts": len({s.get("bg", "") for s in scenes}),
        "scenes_avec_accessoire": sum(1 for s in scenes if s.get("props")),
        "scenes_avec_intention_visuelle": sum(1 for s in scenes if s.get("visual")),
        "scenes_avec_camera": sum(1 for s in scenes if s.get("camera")),
        "scenes_parole_seule": talking,
        "part_parole_seule": round(len(talking) / n, 3) if n else 0.0,
        "plus_longue_duree_sans_evenement_visuel_s": round(longest, 1),
        "suites_composition_repetee": runs,
        "faits_non_montres": facts,
        "alertes": alerts,
    }


def _thumb(video: Path, t: float) -> Optional[bytes]:
    """Miniature 32×18 en niveaux de gris (576 octets) de l'image à l'instant t."""
    import subprocess
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=32:18,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 and len(p.stdout) == 576 else None


def _fps(video: Path) -> float:
    import subprocess
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True, timeout=60)
        num, _, den = p.stdout.strip().partition("/")
        return float(num) / float(den or 1)
    except (OSError, ValueError, ZeroDivisionError, subprocess.TimeoutExpired):
        return 30.0


def frame_signals(video: Path, starts: Sequence[float], durations: Sequence[float],
                  sheet: Optional[Path] = None) -> Dict[str, Any]:
    mids = [round(s + d / 2, 3) for s, d in zip(starts, durations)]
    thumbs = [_thumb(Path(video), t) for t in mids]
    diffs: List[Optional[float]] = [None]
    for a, b in zip(thumbs, thumbs[1:]):
        diffs.append(round(sum(abs(x - y) for x, y in zip(a, b)) / 576.0, 2) if a and b else None)
    similar = [k + 1 for k, d in enumerate(diffs) if d is not None and d < NEAR_IDENTICAL]
    res = {"images_analysees": sum(1 for t in thumbs if t), "instants_s": mids, "difference_avec_precedente": diffs,
           "scenes_quasi_identiques_a_la_precedente": similar}
    if sheet is not None and mids:
        fps = _fps(Path(video))
        sel = "+".join(f"eq(n\\,{int(round(t * fps))})" for t in mids)  # une image exacte par scène
        cols = 8
        rows = (len(mids) + cols - 1) // cols
        rc, log = run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf",
                       f"select='{sel}',scale=320:-1,tile={cols}x{rows}:padding=4:color=white", "-frames:v", "1",
                       "-fps_mode", "vfr", str(sheet)], timeout=600)
        res["planche"] = str(sheet) if rc == 0 else None
    return res


def critique(sb: Dict[str, Any], durations: Sequence[float], video: Optional[Path] = None,
             sheet: Optional[Path] = None) -> Dict[str, Any]:
    rep = {"schema": "video-kit-visual-critic/1", "nature": "signaux objectifs à examiner, pas un jugement artistique",
           "storyboard": storyboard_signals(sb, durations)}
    if video is not None:
        starts, t = [], 0.0
        for d in durations:
            starts.append(t)
            t += d
        rep["images"] = frame_signals(Path(video), starts, durations, sheet)
        for k in rep["images"]["scenes_quasi_identiques_a_la_precedente"]:
            rep["storyboard"]["alertes"].append({"type": "image_quasi_identique", "scenes": [k - 1, k],
                                                 "detail": "image du milieu presque identique à la scène précédente"})
    return rep


def to_text(rep: Dict[str, Any]) -> str:
    s = rep["storyboard"]
    lines = [f"Critique visuelle — {s['scenes']} scènes ({rep['nature']})",
             f"  compositions distinctes : {s['compositions_distinctes']} · fonds : {s['fonds_distincts']} · "
             f"accessoires : {s['scenes_avec_accessoire']} · intentions visuelles : {s['scenes_avec_intention_visuelle']}"
             f" · caméra : {s['scenes_avec_camera']}",
             f"  scènes « parole seule » : {len(s['scenes_parole_seule'])} ({s['part_parole_seule'] * 100:.0f} %) · "
             f"plus longue durée sans événement visuel : {s['plus_longue_duree_sans_evenement_visuel_s']} s"]
    if "images" in rep:
        im = rep["images"]
        lines.append(f"  images analysées : {im['images_analysees']} · scènes quasi identiques à la précédente : "
                     f"{len(im['scenes_quasi_identiques_a_la_precedente'])}")
        if im.get("planche"):
            lines.append(f"  planche : {im['planche']}")
    for a in s["alertes"]:
        lines.append(f"  ⚠ {a['type']} — scènes {a['scenes'][0]}–{a['scenes'][1]} : {a['detail']}")
    return "\n".join(lines)


# ================================================================ Visual Critic avancé (P10) : plan + rendu
# Mesures objectives seulement ; l'appréciation artistique est une grille à remplir par un humain (ou un agent qui
# signe son avis), jamais un nombre calculé ici. Un plan fixe voulu n'est pas un défaut ; beaucoup de mouvement
# n'est pas une réussite.
ARTISTIC_CRITERIA = ["pertinence de l'image par rapport au dialogue", "clarté de la métaphore", "fidélité scientifique",
                     "lisibilité", "composition", "cohérence des personnages", "transitions", "qualité narrative",
                     "charge cognitive", "cohérence artistique"]


def motion_profile(video: Path, fps: float = 2.0, size=(32, 18)) -> Dict[str, Any]:
    """Une seule passe ffmpeg (et non un processus par image) : miniatures en niveaux de gris à `fps` images/s,
    différence moyenne entre miniatures consécutives (0–255)."""
    import subprocess
    w, h = size
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={w}:{h},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=1800)
    n = w * h
    data = p.stdout if p.returncode == 0 else b""
    frames = [data[i:i + n] for i in range(0, len(data) - n + 1, n)]
    diffs = [round(sum(abs(a - b) for a, b in zip(x, y)) / n, 2) for x, y in zip(frames, frames[1:])]
    return {"images": len(frames), "pas_s": round(1 / fps, 3), "differences": diffs,
            "difference_moyenne": round(sum(diffs) / len(diffs), 2) if diffs else 0.0,
            "intervalles_quasi_statiques": sum(1 for d in diffs if d < 1.0)}


def _word_time(words: Dict[str, List[Dict[str, Any]]], audio: List[Dict[str, Any]], line: str, mot: str):
    tr = next((a for a in audio if a.get("id") == line), None)
    for w in (words or {}).get(line, []):
        if re.sub(r"[^a-z0-9à-ÿ'-]", "", w["mot"].lower()).startswith(mot.lower()) and tr:
            return float(tr["debut"]) + float(w["debut"])
    return None


def plan_signals(plan: Dict[str, Any], provenance: Dict[str, Any], words: Dict[str, Any],
                 audio: List[Dict[str, Any]], window: float = 0.8) -> Dict[str, Any]:
    """Compare le plan de réalisation au rendu (événements et indices sonores de la provenance)."""
    ev = sorted(provenance.get("evenements", []), key=lambda e: e["t"])
    cues = sorted(provenance.get("indices_sonores", []), key=lambda c: c["t"])
    dur = float(provenance.get("duree_s") or plan["bilan"]["duree_s"])
    anchored, missing, total = 0, [], 0
    ids = [a["id"] for a in audio if not a.get("musique")]
    for k, s in enumerate(plan["scenes"]):
        line = ids[k] if k < len(ids) else None
        for an in s.get("ancres", []):
            t = _word_time(words, audio, line, an["mot"]) if line else None
            if t is None:
                continue
            total += 1
            if any(abs(e["t"] - t) <= window for e in ev) or any(abs(c["t"] - t) <= window for c in cues):
                anchored += 1
            else:
                missing.append({"scene": s["scene"], "mot": an["mot"], "t": round(t, 2)})
    peak = 0
    for e in ev:
        peak = max(peak, sum(1 for x in ev if e["t"] <= x["t"] < e["t"] + 2.0))
    synced = sum(1 for e in ev if any(abs(c["t"] - e["t"]) <= 0.15 for c in cues))
    trans = [e for e in ev if e["type"] == "transition"]
    shots = [s["plan"]["type"] for s in plan["scenes"]]
    runs, cur = 1, 1
    for a, b in zip(shots, shots[1:]):
        cur = cur + 1 if a == b else 1
        runs = max(runs, cur)
    return {
        "ancres_du_dialogue_montrees": f"{anchored}/{total}", "part_ancres_montrees": round(anchored / total, 2) if total else None,
        "ancres_sans_image": missing[:20],
        "evenements": len(ev), "evenements_par_10_s": round(10 * len(ev) / dur, 2) if dur else 0.0,
        "pic_evenements_en_2_s": peak,
        "evenements_avec_son_synchrone": f"{synced}/{len(ev)}",
        "transitions": [e["label"] for e in trans],
        "types_de_plan": len(set(shots)), "plus_longue_suite_meme_plan": runs,
        "parts_familles": plan["bilan"]["parts_temps"],
        "note": "mesures objectives ; la pertinence artistique se juge avec la grille « appreciation »",
    }


def advanced(plan: Dict[str, Any], provenance: Dict[str, Any], words: Dict[str, Any], audio: List[Dict[str, Any]],
             video: Optional[Path] = None) -> Dict[str, Any]:
    rep = {"schema": "video-kit-visual-critic-avance/1",
           "mesures_objectives": {"plan_vs_rendu": plan_signals(plan, provenance, words, audio)},
           "appreciation": {c: {"note": None, "commentaire": None, "auteur": None} for c in ARTISTIC_CRITERIA},
           "rappel": "un plan fixe intentionnel n'est pas un défaut ; un plan très animé n'est pas une réussite"}
    if video is not None:
        rep["mesures_objectives"]["mouvement"] = motion_profile(Path(video))
    return rep
