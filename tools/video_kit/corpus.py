"""Module 3 (P6.3) — Gestionnaire de corpus médias réels autorisés et évaluation sur vérité terrain humaine (§17).

Principes :
- Aucun téléchargement arbitraire ni ajout de rushs clients dans le dépôt public ;
- Vérification d'autorisation explicite, d'empreinte SHA-256 et de séparation stricte calibration vs validation ;
- Métriques quantitatives : précision/rappel des silences et hésitations, préservation des silences narratifs,
  pertes de parole utile, WER/CER, décalage sous-titres P50 et P95.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import now_iso, sha256_file
from .timeline import Timeline, media_info

CORPUS_CATEGORIES = (
    "interview_face_camera", "podcast", "youtube_longue", "short", "publicite",
    "clip_musical", "evenementiel", "multicamera", "bruitee", "faible_luminosite",
    "multi_intervenants", "francais", "anglais", "cadence_variable", "4k", "smartphone",
)

SPLITS = ("calibration", "validation")


def init_manifest(path: Path, nom: str = "corpus-local") -> Dict[str, Any]:
    path = Path(path).expanduser().resolve()
    if path.exists():
        raise FileExistsError(f"manifeste déjà existant : {path}")
    doc = {
        "schema": "video-kit-corpus/1",
        "nom": nom,
        "cree_le": now_iso(),
        "regle_confidentialite": "Ne jamais ajouter de rush privé d'Imran ou de ses clients au dépôt public.",
        "medias": [],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


def add_media_item(
    manifest_path: Path,
    media_file: Path,
    *,
    item_id: str,
    provenance: str,
    license_name: str,
    authorized: bool,
    language: str,
    categories: Sequence[str],
    complexity: str = "moyenne",
    conditions: str = "usage local autorisé",
    split: str = "validation",
    annotations: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not authorized:
        raise PermissionError("refus d'ajouter un média sans autorisation explicite (autorisation_explicite=True)")
    if split not in SPLITS:
        raise ValueError(f"split invalide : {split} (attendu : calibration | validation)")
    bad_cats = [c for c in categories if c not in CORPUS_CATEGORIES]
    if bad_cats:
        raise ValueError(f"catégories inconnues : {', '.join(bad_cats)}")
    src = Path(media_file).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"média introuvable : {src}")

    info = {}
    v_meta: Dict[str, Any] = {}
    try:
        info = media_info(str(src))
        v_meta = {"duree_s": round(info["duration"], 3), "width": info.get("width"), "height": info.get("height"),
                  "fps": str(info.get("rate") or "")}
    except Exception:
        pass

    mp = Path(manifest_path).expanduser().resolve()
    doc = json.loads(mp.read_text(encoding="utf-8"))
    if any(m["identifiant"] == item_id for m in doc["medias"]):
        raise ValueError(f"identifiant déjà présent dans le corpus : {item_id}")

    entry = {
        "identifiant": item_id,
        "chemin": str(src),
        "provenance": provenance,
        "licence": license_name,
        "autorisation_explicite": True,
        "conditions_utilisation": conditions,
        "split": split,
        "langue": language,
        "categories": list(categories),
        "complexite": complexity,
        "sha256": sha256_file(src),
        "metadonnees": v_meta,
        "annotations": annotations or {},
    }
    doc["medias"].append(entry)
    tmp = mp.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, mp)
    return entry


def verify_manifest(manifest_path: Path, check_files: bool = True) -> Dict[str, Any]:
    mp = Path(manifest_path).expanduser().resolve()
    doc = json.loads(mp.read_text(encoding="utf-8"))
    errors: List[str] = []
    warnings: List[str] = []
    cal_count, val_count = 0, 0
    seen_cats = set()

    for m in doc.get("medias") or []:
        mid = m.get("identifiant", "?")
        if not m.get("autorisation_explicite"):
            errors.append(f"{mid} : autorisation_explicite absente ou fausse")
        if not m.get("licence") or str(m.get("licence")).lower() in ("unknown", "inconnue"):
            errors.append(f"{mid} : licence manquante ou inconnue")
        sp = m.get("split")
        if sp == "calibration":
            cal_count += 1
        elif sp == "validation":
            val_count += 1
        else:
            errors.append(f"{mid} : split invalide ({sp!r})")
        for c in m.get("categories") or []:
            seen_cats.add(c)
        if check_files:
            f = Path(m.get("chemin", ""))
            if not f.is_file():
                errors.append(f"{mid} : fichier absent ({f})")
            elif sha256_file(f) != m.get("sha256"):
                errors.append(f"{mid} : empreinte SHA-256 modifiée")

    if cal_count > 0 and val_count == 0:
        warnings.append("jeu de validation indépendant vide : risque de sur-ajustement sur calibration")

    return {
        "ok": not errors,
        "erreurs": errors,
        "alertes": warnings,
        "total": len(doc.get("medias") or []),
        "calibration": cal_count,
        "validation": val_count,
        "categories_couvertes": sorted(seen_cats),
        "categories_manquantes": sorted(set(CORPUS_CATEGORIES) - seen_cats),
    }


# ---------------------------------------------------------------------------- métriques & évaluation
def _levenshtein(a: Sequence[str], b: Sequence[str]) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if x == y else 1)))
        prev = cur
    return prev[-1]


def wer_cer(hypothesis: str, reference: str) -> Dict[str, Optional[float]]:
    norm = lambda s: re.sub(r"[^\w\s']", " ", (s or "").lower()).split()  # noqa: E731
    ref_w = norm(reference)
    hyp_w = norm(hypothesis)
    wer = round(_levenshtein(hyp_w, ref_w) / len(ref_w), 4) if ref_w else None
    ref_c = list(re.sub(r"\s+", "", " ".join(ref_w)))
    hyp_c = list(re.sub(r"\s+", "", " ".join(hyp_w)))
    cer = round(_levenshtein(hyp_c, ref_c) / len(ref_c), 4) if ref_c else None
    return {"wer": wer, "cer": cer}


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _cut_intervals(keeps: Sequence[Tuple[float, float]], duration: float) -> List[Tuple[float, float]]:
    cuts: List[Tuple[float, float]] = []
    t = 0.0
    for a, b in sorted(keeps):
        if a > t:
            cuts.append((t, min(a, duration)))
        t = max(t, b)
    if t < duration:
        cuts.append((t, duration))
    return cuts


def evaluate_against_annotations(
    *,
    duration_s: float,
    kept_ranges: Sequence[Tuple[float, float]],
    annotations: Dict[str, Any],
    subtitle_cues: Optional[Sequence[Dict[str, Any]]] = None,
    hypothesis_text: Optional[str] = None,
    tolerance_s: float = 0.15,
) -> Dict[str, Any]:
    """Compare un montage et des sous-titres aux annotations humaines de référence."""
    cuts = _cut_intervals(kept_ranges, duration_s)

    # 1. Silences coupables vs détectés
    gt_sil = [(float(a), float(b)) for a, b in (annotations.get("silences_a_couper") or [])]
    tp = sum(1 for ga, gb in gt_sil if any(_overlap(ga, gb, ca, cb) >= min(0.2, (gb - ga) * 0.4) for ca, cb in cuts))
    fp = sum(1 for ca, cb in cuts if not any(_overlap(ca, cb, ga, gb) >= 0.05 for ga, gb in gt_sil))
    prec_s = round(tp / len(cuts), 4) if cuts else (1.0 if not gt_sil else 0.0)
    rec_s = round(tp / len(gt_sil), 4) if gt_sil else 1.0
    f1_s = round(2 * prec_s * rec_s / (prec_s + rec_s), 4) if (prec_s + rec_s) > 0 else 0.0

    # 2. Silences narratifs à préserver
    keep_sil = [(float(a), float(b)) for a, b in (annotations.get("silences_narratifs_a_conserver") or [])]
    preserved_narr = sum(
        1 for na, nb in keep_sil
        if not any(_overlap(na, nb, ca, cb) > 0.1 for ca, cb in cuts)
    )
    narr_pct = round(100.0 * preserved_narr / len(keep_sil), 2) if keep_sil else 100.0

    # 3. Paroles utiles perdues
    speech = [(float(a), float(b)) for a, b in (annotations.get("paroles_utiles") or [])]
    speech_total = sum(max(0.0, b - a) for a, b in speech)
    speech_lost = sum(_overlap(sa, sb, ca, cb) for sa, sb in speech for ca, cb in cuts)
    lost_pct = round(100.0 * speech_lost / speech_total, 3) if speech_total > 0 else 0.0

    # 4. Décalages des sous-titres (P50 et P95)
    offsets_ms: List[float] = []
    gt_subs = annotations.get("repliques_reference") or []
    for ref in gt_subs:
        rt = float(ref["debut"])
        best = min((abs(float(c["start"]) - rt) for c in (subtitle_cues or [])), default=None)
        if best is not None:
            offsets_ms.append(round(best * 1000.0, 1))
    offsets_sorted = sorted(offsets_ms)
    p50 = offsets_sorted[len(offsets_sorted) // 2] if offsets_sorted else None
    p95 = offsets_sorted[min(len(offsets_sorted) - 1, int(0.95 * (len(offsets_sorted) - 1)))] if offsets_sorted else None

    # 5. WER / CER si transcription disponible
    text_metrics = (
        wer_cer(hypothesis_text, annotations["transcription_reference"])
        if hypothesis_text is not None and annotations.get("transcription_reference")
        else {"wer": None, "cer": None}
    )

    return {
        "precision_silences": prec_s,
        "rappel_silences": rec_s,
        "f1_silences": f1_s,
        "silences_narratifs_preserves_pct": narr_pct,
        "parole_utile_perdue_s": round(speech_lost, 3),
        "parole_utile_perdue_pct": lost_pct,
        "decalage_sous_titres_mediane_ms": p50,
        "decalage_sous_titres_p95_ms": p95,
        **text_metrics,
        "tolerance_s": tolerance_s,
    }


def run_corpus_evaluation(manifest_path: Path, split: str = "validation", allow_tune: bool = False) -> Dict[str, Any]:
    """Exécute l'évaluation du montage sur le split demandé. Refuse le tuning sur `validation`."""
    if split == "validation" and allow_tune:
        raise ValueError("refus méthodologique : interdit d'ajuster les paramètres sur le jeu de validation indépendant")
    mp = Path(manifest_path).expanduser().resolve()
    doc = json.loads(mp.read_text(encoding="utf-8"))
    ver = verify_manifest(mp, check_files=True)
    if not ver["ok"]:
        raise ValueError("manifeste invalide : " + "; ".join(ver["erreurs"]))

    from .editing import detect_silences, envelope, keeps_from_silences, suggest_threshold
    rows = []
    for m in doc.get("medias") or []:
        if split != "tous" and m.get("split") != split:
            continue
        p = Path(m["chemin"])
        before_sha = sha256_file(p)
        info = media_info(str(p))
        keeps: List[Tuple[float, float]] = [(0.0, info["duration"])]
        if info.get("audio"):
            env = envelope(str(p))
            thr = suggest_threshold(env)
            sil = detect_silences(str(p), thr, min_silence=0.4)
            keeps = keeps_from_silences(sil, info["duration"])
        metrics = evaluate_against_annotations(
            duration_s=info["duration"], kept_ranges=keeps, annotations=m.get("annotations") or {}
        )
        after_sha = sha256_file(p)
        rows.append({
            "identifiant": m["identifiant"],
            "split": m["split"],
            "original_intact": before_sha == m["sha256"] == after_sha,
            **metrics,
        })
    return {
        "manifeste": str(mp),
        "split": split,
        "echantillons": len(rows),
        "tous_originaux_intacts": all(r["original_intact"] for r in rows),
        "resultats": rows,
    }
