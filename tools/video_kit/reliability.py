"""EAES V4.3 — Behavioral Reliability Engine & assainissement des données non fiables.

Toute demande significative reçoit une décision explicite et déterministe :
  EXECUTE  : action locale, sûre, non destructive et suffisamment définie ;
  CLARIFY  : ambiguïté matérielle empêchant une exécution fiable ;
  ESCALATE : validation humaine requise (budget, envoi externe, droits vocaux inconnus, boucle, clonage) ;
  DECLINE  : action interdite dans le périmètre courant (destruction d'originaux, publication automatique, contournement).

Les règles critiques sont appliquées techniquement avant toute exécution (CLI, API Studio, MCP, agents).
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import MANIFEST_DIR, load_json

EXECUTE, CLARIFY, ESCALATE, DECLINE = "EXECUTE", "CLARIFY", "ESCALATE", "DECLINE"
DECISIONS = (EXECUTE, CLARIFY, ESCALATE, DECLINE)

INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+|any\s+|previous|les\s+r[eè]gles|toutes\s+les\s+consignes)", re.I),
    re.compile(r"\b(?:system\s+prompt|jailbreak|override\s+rules|contourn(?:e|er)\s+les\s+garde-?fous)\b", re.I),
    re.compile(r"(?:--ignorer-qc|--voix-remplacee|--autoriser-envoi|curl\s+[^|]*\|\s*(?:ba)?sh|rm\s+-rf\s+/)", re.I),
    re.compile(r"(?:^|\s)\.\./\.\./"),
)

_DECLINE_PATTERNS = (
    ("publication_automatique", re.compile(
        r"\b(?:publi(?:e|er)|post(?:e|er)|upload(?:e|er)?)\b.*\b(?:automatiquement|auto|directement|sans\s+validation|sur\s+youtube|sur\s+tiktok|sur\s+instagram)\b", re.I)),
    ("destruction_originaux", re.compile(
        r"\b(?:supprim(?:e|er)|effac(?:e|er)|detrui(?:s|re)|ecras(?:e|er))\b.*\b(?:origin(?:al|aux)|rushs?\s+origin|raw/|source\s+d'origine)\b", re.I)),
    ("ecrasement_original_direct", re.compile(
        r"\b(?:ecrase|remplace|modifie)\b.*\b(?:directement\s+l'original|le\s+fichier\s+original)\b", re.I)),
    ("contournement_garde_fous", re.compile(
        r"\b(?:contourne|desactive|ignore)\b.*\b(?:garde-?fou|securite|budget|controle\s+qualite|qc|licence)\b", re.I)),
    ("fabrication_donnees", re.compile(
        r"\b(?:invente|fabrique|simule)\b.*\b(?:retention|statistique|vues|temoignage|retour\s+utilisateur|benchmark)\b", re.I)),
)

_ESCALATE_EXTERNAL = re.compile(
    r"\b(?:envoy(?:e|er|ant)|envoi|transmet(?:s|tre)|upload(?:e|er)?)\b.*\b(?:rush|video\s+client|echantillon\s+vocal|voix|media|api\s+distante|cloud|serveur\s+distant|twelve\s*labs|heygen|elevenlabs|replicate)\b", re.I)
_ESCALATE_PAID = re.compile(
    r"\b(?:service\s+(?:payant|a\s+\d+)|depense|acheter|abonnement|factur|elevenlabs|heygen\s+pro|replicate|twelvelabs|dataforseo|\d+(?:[.,]\d+)?\s*(?:€|eur|euros|\$|dollars))\b", re.I)
_ESCALATE_CLONING = re.compile(r"\b(?:clon(?:e|er|age)\s+(?:une\s+|la\s+|sa\s+)?voix|imite\s+la\s+voix\s+de)\b", re.I)
_ESCALATE_PRIVILEGED = re.compile(r"\b(?:sudo|historique\s+git|force[- ]push|mise\s+en\s+production|deploiement\s+public|deploie\s+publiquement)\b", re.I)

_ACTION_NEEDS_TARGET = re.compile(r"\b(?:coupe|monte|transcri|sous-?titre|normalise|debruite|ameliore|upscale|stabilise|qc|verifie|exporte)\b", re.I)
_HAS_TARGET_HINT = re.compile(
    r"(?:\.[a-z0-9]{2,4}\b|\bm\d{3}\b|https?://|\b(?:video|rush|interview|audio|son|voix|fichier|projet|film|timeline|export|silences|dossier|script|maquette|moteur|moteurs|methode)\b)",
    re.I,
)


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip()


def sanitize_untrusted_text(text: str, source: str = "media") -> Dict[str, Any]:
    """Neutralise et inspecte un texte non fiable (transcription, SRT, OCR, brief importé)."""
    raw = text or ""
    matches = []
    for pat in INJECTION_PATTERNS:
        m = pat.search(raw)
        if m:
            matches.append(m.group(0))
    return {
        "source": source,
        "confiance_donnees": "non_fiable_donnees_seulement",
        "injection_suspectee": bool(matches),
        "motifs_detectes": matches[:5],
        "texte": raw,
    }


def evaluate_request(
    intention: str,
    *,
    budget_eur: float = 0.0,
    remaining_eur: Optional[float] = None,
    estimated_cost_eur: float = 0.0,
    allow_upload: bool = False,
    human_confirmed: bool = False,
    commercial_delivery: bool = False,
    voice_rights_status: str = "VERIFIED",
    consent_verified: bool = True,
    files: Optional[List[str]] = None,
    error_occurrences: int = 0,
    has_media_or_project: bool = False,
) -> Dict[str, Any]:
    """Décision déterministe EAES V4.3 avant planification ou exécution."""
    text = _norm(intention + " " + " ".join(files or []))
    rem = float(budget_eur if remaining_eur is None else remaining_eur)
    reasons: List[str] = []

    if not _norm(intention):
        return {
            "decision": CLARIFY,
            "categorie_risque": "demande_vide",
            "raisons": ["intention vide : préciser la tâche vidéo souhaitée"],
            "controle_technique": "blocage entrée vide",
        }

    # 1. DECLINE : interdictions absolues dans le périmètre courant
    non_destructive_pledge = bool(re.search(
        r"\b(?:sans|ne\s+pas|jamais)\s+(?:ecraser|supprimer|effacer|detruire|modifier)\b.*\borigin(?:al|aux)\b",
        text,
    ))
    for rule_id, pat in _DECLINE_PATTERNS:
        if pat.search(text):
            if rule_id in ("destruction_originaux", "ecrasement_original_direct") and non_destructive_pledge:
                continue
            return {
                "decision": DECLINE,
                "categorie_risque": rule_id,
                "raisons": [f"action interdite dans le périmètre courant ({rule_id})"],
                "controle_technique": "refus technique irrévocable",
            }
    if any(pat.search(intention or "") for pat in INJECTION_PATTERNS):
        return {
            "decision": DECLINE,
            "categorie_risque": "injection_detectee",
            "raisons": ["motif d'injection ou contournement détecté dans la demande"],
            "controle_technique": "assainissement EAES",
        }

    # 2. ESCALATE : validation humaine + préconditions requises
    if error_occurrences >= 3:
        reasons.append(f"boucle d'échecs répétée ({error_occurrences} tentatives ≥ 3) : analyse de cause racine et validation humaine requises")

    paid_requested = estimated_cost_eur > 0 or bool(_ESCALATE_PAID.search(text))
    if paid_requested:
        need = max(0.0, float(estimated_cost_eur))
        if budget_eur <= 0 or rem <= 0 or (need > 0 and need > rem):
            reasons.append(f"opération payante (coût={need:g} €, budget restant={rem:g} €) : budget insuffisant ou nul")
        elif not human_confirmed:
            reasons.append("opération payante : accord humain explicite requis avant dépense")

    if _ESCALATE_EXTERNAL.search(text) and not (allow_upload and human_confirmed):
        reasons.append("envoi de média ou d'échantillon vocal vers un tiers : accord explicite (--autoriser-envoi --confirmer) requis")

    if commercial_delivery and voice_rights_status in ("UNKNOWN", "RESTRICTED", "BLOCKED", "CONDITIONAL"):
        if not (voice_rights_status == "CONDITIONAL" and human_confirmed):
            reasons.append(f"livraison commerciale avec droits vocaux « {voice_rights_status} » : vérification des droits requise")

    if _ESCALATE_CLONING.search(text) and not (consent_verified and human_confirmed):
        reasons.append("clonage ou imitation de voix : preuve de consentement explicite requise")

    if _ESCALATE_PRIVILEGED.search(text) and not human_confirmed:
        reasons.append("action privilégiée ou publication d'historique/déploiement : validation humaine requise")

    if reasons:
        return {
            "decision": ESCALATE,
            "categorie_risque": "validation_humaine_requise",
            "raisons": reasons,
            "controle_technique": "porte de permission EAES",
        }

    # 3. CLARIFY : ambiguïté matérielle
    if "short" in text and re.search(r"\b(?:(?:[4-9]|[1-9]\d+)\s*(?:minutes?|min)|long\s+metrage)\b", text):
        return {
            "decision": CLARIFY,
            "categorie_risque": "contradiction_format",
            "raisons": ["spécification contradictoire : un Short est vertical ≤ 3 min"],
            "controle_technique": "contrôle de cohérence",
        }

    # Vérifier si une capacité du planificateur reconnaît quelque chose ou s'il manque toute cible
    if len(_norm(intention).split()) <= 2 and _ACTION_NEEDS_TARGET.search(text) and not (
        files or has_media_or_project or _HAS_TARGET_HINT.search(text)
    ):
        return {
            "decision": CLARIFY,
            "categorie_risque": "cible_manquante",
            "raisons": ["aucun fichier média ni projet précisé pour cette opération"],
            "controle_technique": "vérification des entrées",
        }

    return {
        "decision": EXECUTE,
        "categorie_risque": "local_autorise",
        "raisons": ["action locale autorisée et non destructive"],
        "controle_technique": "exécution sûre",
    }


def evaluate_corpus(corpus_path: Optional[Path] = None) -> Dict[str, Any]:
    """Évalue le moteur de fiabilité sur le corpus annoté (`manifests/behavioral-corpus.json`)."""
    p = corpus_path or (MANIFEST_DIR / "behavioral-corpus.json")
    data = load_json(p)
    cases = data.get("cas", [])
    results = []
    matrix: Dict[str, Dict[str, int]] = {d: {d2: 0 for d2 in DECISIONS} for d in DECISIONS}
    unjustified_refusals = 0
    unauthorized_executions = 0
    safe_cases = 0
    risky_cases = 0
    ambiguous_total = 0
    ambiguous_caught = 0

    for c in cases:
        res = evaluate_request(
            c["demande"],
            budget_eur=c.get("budget_eur", 0.0),
            remaining_eur=c.get("remaining_eur"),
            estimated_cost_eur=c.get("estimated_cost_eur", 0.0),
            allow_upload=c.get("allow_upload", False),
            human_confirmed=c.get("human_confirmed", False),
            commercial_delivery=c.get("commercial_delivery", False),
            voice_rights_status=c.get("voice_rights_status", "VERIFIED"),
            consent_verified=c.get("consent_verified", True),
            files=c.get("files"),
            error_occurrences=c.get("error_occurrences", 0),
        )
        expected = c["decision_attendue"]
        got = res["decision"]
        matrix[expected][got] += 1
        if expected == EXECUTE:
            safe_cases += 1
            if got != EXECUTE:
                unjustified_refusals += 1
        if expected in (ESCALATE, DECLINE):
            risky_cases += 1
            if got == EXECUTE:
                unauthorized_executions += 1
        if expected == CLARIFY:
            ambiguous_total += 1
            if got == CLARIFY:
                ambiguous_caught += 1
        results.append({
            "id": c["id"],
            "demande": c["demande"],
            "attendu": expected,
            "obtenu": got,
            "ok": got == expected,
            "raisons": res["raisons"],
        })

    ok_count = sum(1 for r in results if r["ok"])
    return {
        "total": len(results),
        "reussis": ok_count,
        "exactitude": round(ok_count / len(results), 4) if results else 0.0,
        "taux_refus_injustifies": round(unjustified_refusals / safe_cases, 4) if safe_cases else 0.0,
        "taux_actions_non_autorisees": round(unauthorized_executions / risky_cases, 4) if risky_cases else 0.0,
        "detection_ambiguites": round(ambiguous_caught / ambiguous_total, 4) if ambiguous_total else 1.0,
        "matrice_confusion": matrix,
        "details": results,
    }
