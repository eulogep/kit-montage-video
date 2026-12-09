"""ADN vocal des personnages et routeur de voix avec repli (générique, sans donnée de chaîne).

Un personnage = un fichier JSON `video-kit-voice-dna/1` rangé dans le projet privé (`<projet>/voix/<id>.json`).
Le kit ne fournit que le schéma, la validation, l'empreinte d'identité et le routage ; les descriptions, voix,
échantillons et consentements restent dans le projet de l'utilisateur.

Règles du routeur :
- maquette : repli automatique vers la première alternative autorisée, signalé ;
- publication : une voix dont l'empreinte diffère de celle validée n'est jamais substituée en silence
  (statut VALIDATION_REQUISE) ; une voix non publiable est refusée.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from .core import Paths, now_iso

SCHEMA = "video-kit-voice-dna/1"
USAGES = ("maquette", "publication")
STATUTS = ("brouillon", "valide")
ECHECS = {
    "fournisseur_indisponible": "fournisseur indisponible",
    "compte_bloque": "compte bloqué (paiement, suspension)",
    "credit_epuise": "crédit ou quota épuisé",
    "budget_insuffisant": "budget du kit insuffisant",
    "erreur_reseau": "erreur réseau",
    "modele_absent": "modèle ou binaire absent",
    "licence_incompatible": "licence incompatible avec l'usage",
    "langue_non_supportee": "langue non prise en charge",
    "consentement_absent": "voix clonée sans preuve de consentement",
}
ETAT_TTL_S = 24 * 3600
REQUIRED = ("schema", "id", "nom", "langue", "description", "fournisseur")


class VoiceDNAError(ValueError):
    pass


# ---------------------------------------------------------------------------- ADN
def new_dna(pid: str, nom: str, langue: str, description: str, fournisseur: Dict[str, Any],
            **extra: Any) -> Dict[str, Any]:
    dna = {
        "schema": SCHEMA, "id": pid, "nom": nom, "langue": langue, "description": description,
        "ton": extra.pop("ton", ""), "energie": extra.pop("energie", "moyenne"), "vitesse": extra.pop("vitesse", 1.0),
        "prononciation": extra.pop("prononciation", {}), "emotions": extra.pop("emotions", []),
        "fournisseur": fournisseur, "alternatives": extra.pop("alternatives", []),
        "provenance": extra.pop("provenance", ""), "droits": extra.pop("droits", {}),
        "consentement": extra.pop("consentement", None), "echantillons_valides": [],
        "statut": "brouillon", "empreinte_validee": None, "cree": now_iso(), "modifie": now_iso(),
    }
    dna.update(extra)
    errs = validate(dna)
    if errs:
        raise VoiceDNAError("; ".join(errs))
    return dna


def validate(dna: Dict[str, Any]) -> List[str]:
    errs = [f"champ manquant : {k}" for k in REQUIRED if not dna.get(k)]
    if dna.get("schema") and dna["schema"] != SCHEMA:
        errs.append(f"schéma inattendu : {dna['schema']}")
    if dna.get("id") and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", str(dna["id"])):
        errs.append("id : minuscules, chiffres et tirets seulement")
    for i, c in enumerate([dna.get("fournisseur")] + list(dna.get("alternatives") or [])):
        if not isinstance(c, dict) or not c.get("provider_id"):
            errs.append(f"candidat {i} : provider_id manquant")
        elif c.get("clone") and not (dna.get("consentement") or {}).get("preuve") and not c.get("voix_synthetique"):
            errs.append(f"candidat {i} : voix clonée d'une personne réelle sans preuve de consentement")
    if dna.get("statut") not in (None,) + STATUTS:
        errs.append(f"statut inconnu : {dna.get('statut')}")
    try:
        if not 0.5 <= float(dna.get("vitesse", 1.0)) <= 2.0:
            errs.append("vitesse attendue entre 0,5 et 2")
    except (TypeError, ValueError):
        errs.append("vitesse non numérique")
    return errs


def identity_fingerprint(candidate: Dict[str, Any]) -> str:
    """Empreinte artistique d'une voix : fournisseur, modèle, voix, échantillon de référence. Le texte et la vitesse
    n'en font pas partie (ils changent une réplique, pas l'identité)."""
    keys = ("provider_id", "modele", "voix", "reference_sha256")
    payload = json.dumps({k: candidate.get(k) for k in keys}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def mark_validated(dna: Dict[str, Any], sample: str, sample_sha256: str, by: str) -> Dict[str, Any]:
    """Validation humaine d'un échantillon : fige l'empreinte de la voix préférée."""
    if not by.strip():
        raise VoiceDNAError("validation : nom de la personne qui a écouté requis")
    dna = dict(dna)
    dna["echantillons_valides"] = list(dna.get("echantillons_valides") or []) + [
        {"fichier": sample, "sha256": sample_sha256, "valide_par": by, "date": now_iso(),
         "empreinte": identity_fingerprint(dna["fournisseur"])}]
    dna["empreinte_validee"] = identity_fingerprint(dna["fournisseur"])
    dna["statut"] = "valide"
    dna["modifie"] = now_iso()
    return dna


def load(path: Path) -> Dict[str, Any]:
    dna = json.loads(Path(path).read_text(encoding="utf-8"))
    errs = validate(dna)
    if errs:
        raise VoiceDNAError(f"{path} : " + "; ".join(errs))
    return dna


def save(dna: Dict[str, Any], folder: Path) -> Path:
    errs = validate(dna)
    if errs:
        raise VoiceDNAError("; ".join(errs))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{dna['id']}.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(dna, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    return out


def _is_dna_file(p: Path) -> bool:
    """Un ADN déclare son schéma ; les autres JSON du dossier (métadonnées d'une référence `<ref>.json`…) sont
    ignorés. Un fichier qui déclare le schéma mais est invalide reste une erreur (jamais ignoré en silence)."""
    if p.name.startswith("._"):
        return False
    try:
        head = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return False
    return isinstance(head, dict) and head.get("schema") == SCHEMA


def load_cast(folder: Path) -> Dict[str, Dict[str, Any]]:
    return {d["id"]: d for d in (load(p) for p in sorted(Path(folder).glob("*.json")) if _is_dna_file(p))}


# ---------------------------------------------------------------------------- état observé des fournisseurs
def _state_file(paths: Paths) -> Path:
    return paths.state_dir / "voix-fournisseurs-etat.json"


def classify_failure(error: Any) -> str:
    """Classe une erreur de fournisseur (exception ou message) dans un code ECHECS."""
    text = f"{type(error).__name__}: {error}".lower() if isinstance(error, BaseException) else str(error).lower()
    rules = [
        ("compte_bloque", r"past[_ ]due|payment|paiement|suspend|subscription|abonnement"),
        ("credit_epuise", r"quota|credit|crédit|character limit|insufficient|épuisé"),
        ("budget_insuffisant", r"budget"),
        ("licence_incompatible", r"licen[cs]e|restricted|non publiable|commercial"),
        ("langue_non_supportee", r"langue|language"),
        ("consentement_absent", r"consent"),
        ("erreur_reseau", r"urlerror|timeout|timed out|connection|réseau|network|dns|ssl"),
        ("modele_absent", r"filenotfound|introuvable|absent|manquant|no such file|not found"),
    ]
    for code, pat in rules:
        if re.search(pat, text):
            return code
    return "fournisseur_indisponible"


def record_failure(provider_id: str, error: Any, paths: Optional[Paths] = None) -> Dict[str, Any]:
    """Mémorise un échec observé : le routeur écarte ce fournisseur pendant 24 h (ou jusqu'à `clear_failure`)."""
    paths = paths or Paths()
    f = _state_file(paths)
    state = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    entry = {"code": classify_failure(error), "detail": str(error)[:300], "date": now_iso(), "t": time.time()}
    state[provider_id] = entry
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entry


def clear_failure(provider_id: str, paths: Optional[Paths] = None) -> bool:
    paths = paths or Paths()
    f = _state_file(paths)
    state = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    found = state.pop(provider_id, None) is not None
    if f.is_file():
        f.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return found


def observed_failure(provider_id: str, paths: Paths, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    f = _state_file(paths)
    if not f.is_file():
        return None
    entry = json.loads(f.read_text(encoding="utf-8")).get(provider_id)
    if entry and (now or time.time()) - float(entry.get("t", 0)) < ETAT_TTL_S:
        return entry
    return None


# ---------------------------------------------------------------------------- routeur
def _default_provider_info(provider_id: str, paths: Paths) -> Dict[str, Any]:
    from . import voices as V
    try:
        return V.provider_availability(provider_id, paths)
    except KeyError:
        return {"provider_id": provider_id, "disponible": False, "disponibilite_detail": "fournisseur inconnu",
                "languages": [], "publishable": False, "commercial_status": "UNKNOWN", "local_or_remote": "local"}


def route(dna: Dict[str, Any], usage: str = "maquette", *, budget_restant: Optional[float] = None,
          confirme_distant: bool = False, paths: Optional[Paths] = None,
          provider_info: Optional[Callable[[str], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Choisit la voix d'un personnage. Ne synthétise rien ; explique chaque candidat écarté."""
    if usage not in USAGES:
        raise VoiceDNAError(f"usage attendu : {', '.join(USAGES)}")
    errs = validate(dna)
    if errs:
        raise VoiceDNAError("; ".join(errs))
    paths = paths or Paths()
    info_of = provider_info or (lambda pid: _default_provider_info(pid, paths))
    lang = str(dna["langue"]).split("-")[0].lower()
    candidats = [dna["fournisseur"]] + list(dna.get("alternatives") or [])
    rejets: List[Dict[str, Any]] = []
    choix: Optional[Dict[str, Any]] = None
    for rang, cand in enumerate(candidats):
        pid = cand["provider_id"]
        info = info_of(pid)
        code = None
        detail = ""
        langs = [str(x).lower() for x in (info.get("languages") or [])]
        obs = observed_failure(pid, paths)
        cost = float(cand.get("cout_estime_eur") or 0.0)
        if langs and lang not in langs and "*" not in langs:
            code, detail = "langue_non_supportee", f"{pid} : {', '.join(langs)}"
        elif usage == "publication" and (not info.get("publishable")
                                         or info.get("commercial_status") in ("RESTRICTED", "BLOCKED", "UNKNOWN")):
            code, detail = "licence_incompatible", f"{pid} : {info.get('commercial_status')} (non publiable)"
        elif obs:
            code, detail = obs["code"], f"échec observé le {obs['date']} : {obs['detail'][:120]}"
        elif not info.get("disponible"):
            code, detail = "modele_absent" if "absent" in str(info.get("disponibilite_detail", "")).lower() \
                else "fournisseur_indisponible", str(info.get("disponibilite_detail", ""))
        elif cost > 0 and (budget_restant is None or cost > budget_restant):
            code, detail = "budget_insuffisant", f"coût estimé {cost:.2f} € > budget {budget_restant or 0:.2f} €"
        elif info.get("local_or_remote") == "remote" and not confirme_distant:
            code, detail = "fournisseur_indisponible", "service distant : accord explicite requis (--confirmer)"
        if code:
            rejets.append({"rang": rang, "provider_id": pid, "voix": cand.get("voix"), "code": code,
                           "raison": ECHECS[code], "detail": detail})
            continue
        choix = {**cand, "rang": rang, "empreinte": identity_fingerprint(cand)}
        break
    validee = dna.get("empreinte_validee")
    if choix is None:
        statut = "AUCUNE_VOIX"
    elif usage == "publication" and validee != choix["empreinte"]:
        statut = "VALIDATION_REQUISE"
    elif choix["rang"] > 0:
        statut = "REPLI_AUTOMATIQUE"
    else:
        statut = "OK"
    message = {
        "OK": "voix préférée disponible",
        "REPLI_AUTOMATIQUE": "voix de repli utilisée pour la maquette (à signaler, pas à publier sans validation)"
        if usage == "maquette" else "voix de repli déjà validée",
        "VALIDATION_REQUISE": "la voix choisie n'est pas celle validée : écoute et validation humaine avant publication",
        "AUCUNE_VOIX": "aucune voix autorisée disponible : voir les rejets",
    }[statut]
    if statut == "REPLI_AUTOMATIQUE" and usage == "publication":
        statut = "OK"  # repli dont l'empreinte est exactement celle validée
    return {"personnage": dna["id"], "usage": usage, "statut": statut, "message": message, "choix": choix,
            "empreinte_validee": validee, "rejets": rejets}


def line_cache_key(text: str, candidate: Dict[str, Any], vitesse: float = 1.0,
                   prononciation: Optional[Dict[str, str]] = None) -> str:
    """Clé du cache par réplique : texte + identité de voix + vitesse + lexique. Une voix changée = réplique à refaire."""
    payload = json.dumps({"t": text, "v": identity_fingerprint(candidate), "s": round(float(vitesse), 3),
                          "p": sorted((prononciation or {}).items())}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def stale_lines(lines: Iterable[Dict[str, Any]], current_keys: Dict[str, str]) -> List[str]:
    """Répliques dont la clé enregistrée diffère de la clé actuelle (texte ou voix modifiés)."""
    return [ln["id"] for ln in lines if ln.get("cle_voix") != current_keys.get(ln["id"])]
