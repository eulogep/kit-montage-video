"""Registre et moteur de conformité licences/provenance (§15).

Règle absolue :
- Statuts possibles : VERIFIED, CONDITIONAL, UNKNOWN, RESTRICTED, BLOCKED ;
- UNKNOWN ne vaut JAMAIS autorisation commerciale ;
- Aucun composant BLOCKED ou non autorisé ne doit être embarqué dans un artefact distribuable du kit.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import KIT_ROOT, MANIFEST_DIR, load_json

COMPLIANCE_STATUSES = ("VERIFIED", "CONDITIONAL", "UNKNOWN", "RESTRICTED", "BLOCKED")
REQUIRED_FIELDS = (
    "component_id", "version", "source_url", "license", "license_evidence",
    "commercial_use", "redistribution", "territorial_restrictions",
    "obligations", "validation_date", "risk_level", "status", "decision",
)


def load_compliance(path: Optional[Path] = None) -> Dict[str, Any]:
    return load_json(path or (MANIFEST_DIR / "license-compliance.json"))


def is_commercial_allowed(status: str, obligations_met: bool = False) -> bool:
    """Seul VERIFIED (ou CONDITIONAL explicitement acquitté) autorise une livraison commerciale."""
    if status == "VERIFIED":
        return True
    if status == "CONDITIONAL" and obligations_met:
        return True
    return False


def verify_compliance(path: Optional[Path] = None, kit_root: Optional[Path] = None) -> Dict[str, Any]:
    """Audite `manifests/license-compliance.json`, les skills embarquées et les licences SBOM."""
    reg = load_compliance(path)
    root = Path(kit_root) if kit_root else KIT_ROOT
    items = reg.get("composants") or []
    errors: List[str] = []
    warnings: List[str] = []
    seen = set()

    for c in items:
        cid = c.get("component_id", "?")
        if cid in seen:
            errors.append(f"component_id en double : {cid}")
        seen.add(cid)
        for f in REQUIRED_FIELDS:
            if f not in c or c[f] is None or c[f] == "":
                errors.append(f"{cid} : champ manquant ({f})")
        st = c.get("status")
        if st not in COMPLIANCE_STATUSES:
            errors.append(f"{cid} : statut invalide {st!r}")
        if st in ("UNKNOWN", "BLOCKED") and c.get("commercial_use") is True:
            errors.append(f"{cid} : incohérence — {st} ne peut pas avoir commercial_use=true")
        if st == "BLOCKED" and str(c.get("redistribution", "")).startswith("allowed"):
            errors.append(f"{cid} : un composant BLOCKED ne peut pas être redistribué")

    # Vérifier qu'aucun fichier de l'ancienne skill sans licence (remotion-dev/skills/rules) n'est encore redistribué
    remotion_rules = root / "skills" / "remotion-best-practices" / "rules"
    if remotion_rules.exists():
        errors.append("skills/remotion-best-practices/rules encore présent dans l'arbre distribué (upstream sans licence)")

    # Vérifier les preuves locales de licences obligatoires
    for req_lic in (root / "LICENSE", root / "THIRD_PARTY_NOTICES.md", root / "third_party/licenses/hyperframes-LICENSE.txt"):
        if not req_lic.is_file():
            errors.append(f"document de licence obligatoire manquant : {req_lic.relative_to(root)}")

    # Vérifier les skills dans manifests/skills.json : aucune licence "NON DÉCLARÉE"
    from .sbom import generate_sbom, verify_sbom
    sbom_doc = generate_sbom("complet", include_python_lock=True, include_provenance=False)
    sbom_audit = verify_sbom(sbom_doc)
    missing_lic = sbom_audit["resume"].get("licences_manquantes") or []
    if missing_lic:
        errors.append("composants distribués avec licence manquante : " + ", ".join(missing_lic))
    if sbom_audit["resume"].get("licences_attention"):
        warnings.append("licences à vérifier selon l'usage commercial : " + ", ".join(sbom_audit["resume"]["licences_attention"]))

    by_status: Dict[str, int] = {s: 0 for s in COMPLIANCE_STATUSES}
    for c in items:
        s = c.get("status")
        if s in by_status:
            by_status[s] += 1

    return {
        "ok": not errors,
        "erreurs": errors,
        "alertes": warnings,
        "par_statut": by_status,
        "composants": items,
    }


def component_status(component_id: str, path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    for c in load_compliance(path).get("composants") or []:
        if c.get("component_id") == component_id:
            return c
    return None
