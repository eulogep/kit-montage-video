"""EMP V1.0 — Système de mémoire d'ingénierie portable, versionné et indépendant d'un modèle IA.

Gère et vérifie :
- `manifests/project-memory.json` (faits vérifiés, hypothèses, observations, décisions, preuves L0–L8) ;
- `checkpoints/manifest.json` (états de reprise complets : version, commit, tests, incidents, rollback) ;
- `evolution/experiments/*.json` (protocole REA : problème, preuve, hypothèse, solution, baseline, résultat, rollback) ;
- l'absence de secrets ou de médias privés dans les fichiers versionnés.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import KIT_ROOT, now_iso

MEMORY_CATEGORIES = (
    "fait_verifie", "hypothese", "observation", "interpretation",
    "decision", "obsolete", "contradictoire",
)
VALIDATION_STATUSES = (
    "VERIFIED", "IMPLEMENTED", "PARTIAL", "SIMULATED",
    "BLOCKED", "NOT_TESTED", "NOT_IMPLEMENTED", "REJECTED",
)
EVIDENCE_LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5", "L6", "L7", "L8")

REQUIRED_CHECKPOINT_FIELDS = (
    "id", "version", "commit", "branche", "date",
    "fonctionnalites_terminees", "fonctionnalites_non_validees",
    "tests_executes", "resultats", "decisions_architecturales",
    "incidents", "hypotheses", "blocages", "risques",
    "prochaines_actions", "procedure_restauration",
)

REQUIRED_EXPERIMENT_FIELDS = (
    "id", "probleme_observe", "preuve", "hypothese",
    "solution_proposee", "risques", "baseline", "methode_test",
    "critere_acceptation", "resultat", "decision", "rollback",
)

SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"(?:ELEVENLABS|HEYGEN|TWELVELABS|REPLICATE)_API_KEY\s*=\s*['\"]?[A-Za-z0-9_\-]{12,}"),
)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_emp(kit_root: Optional[Path] = None) -> Dict[str, Any]:
    """Vérifie l'intégrité structurelle et documentaire de la mémoire EMP + absence de secrets."""
    root = Path(kit_root) if kit_root else KIT_ROOT
    errors: List[str] = []
    warnings: List[str] = []

    for req in ("START_HERE.md", "AGENTS.md", "CLAUDE.md", "manifests/project-memory.json", "checkpoints/manifest.json"):
        if not (root / req).is_file():
            errors.append(f"fichier EMP manquant : {req}")

    pm_path = root / "manifests" / "project-memory.json"
    entries_count = 0
    if pm_path.is_file():
        pm = _read_json(pm_path)
        entries = pm.get("connaissances") or []
        entries_count = len(entries)
        seen_ids = set()
        for e in entries:
            eid = e.get("id")
            if not eid:
                errors.append("connaissance sans id dans project-memory.json")
                continue
            if eid in seen_ids:
                errors.append(f"id de connaissance en double : {eid}")
            seen_ids.add(eid)
            if e.get("categorie") not in MEMORY_CATEGORIES:
                errors.append(f"{eid} : catégorie invalide {e.get('categorie')!r}")
            if e.get("statut_validation") not in VALIDATION_STATUSES:
                errors.append(f"{eid} : statut_validation invalide {e.get('statut_validation')!r}")
            if e.get("niveau_preuve") not in EVIDENCE_LEVELS:
                errors.append(f"{eid} : niveau_preuve invalide {e.get('niveau_preuve')!r}")
            for f in ("source", "date", "confiance", "version_concernee", "conditions_validite"):
                if not e.get(f):
                    errors.append(f"{eid} : champ obligatoire manquant ({f})")
            for ev in e.get("preuves") or []:
                if not (root / ev).exists():
                    errors.append(f"{eid} : preuve introuvable sur disque ({ev})")

    cp_path = root / "checkpoints" / "manifest.json"
    checkpoints_count = 0
    if cp_path.is_file():
        cp = _read_json(cp_path)
        cps = cp.get("checkpoints") or []
        checkpoints_count = len(cps)
        if not cps:
            errors.append("checkpoints/manifest.json ne contient aucun checkpoint")
        for item in cps:
            cid = item.get("id", "?")
            for field in REQUIRED_CHECKPOINT_FIELDS:
                if field not in item:
                    errors.append(f"checkpoint {cid} : champ obligatoire manquant ({field})")

    exp_dir = root / "evolution" / "experiments"
    exp_count = 0
    if exp_dir.is_dir():
        for ef in sorted(exp_dir.glob("*.json")):
            exp_count += 1
            data = _read_json(ef)
            for field in REQUIRED_EXPERIMENT_FIELDS:
                if field not in data or data[field] in (None, ""):
                    errors.append(f"expérience REA {ef.name} : champ obligatoire manquant ({field})")

    # Hygiène : aucun secret dans les fichiers texte EMP
    scan_dirs = [root / "START_HERE.md", root / "AGENTS.md", root / "memory", root / "checkpoints",
                 root / "evidence", root / "evolution", pm_path]
    for target in scan_dirs:
        files = [target] if target.is_file() else (sorted(target.rglob("*")) if target.is_dir() else [])
        for f in files:
            if not f.is_file() or f.suffix.lower() not in (".md", ".json", ".txt", ".yml", ".yaml"):
                continue
            txt = f.read_text(encoding="utf-8", errors="replace")
            for pat in SECRET_PATTERNS:
                if pat.search(txt):
                    errors.append(f"secret potentiel détecté dans {f.relative_to(root)}")

    return {
        "ok": not errors,
        "erreurs": errors,
        "alertes": warnings,
        "resume": {
            "connaissances": entries_count,
            "checkpoints": checkpoints_count,
            "experiences_rea": exp_count,
            "verifie_le": now_iso(),
        },
    }


def summary(kit_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(kit_root) if kit_root else KIT_ROOT
    cp_path = root / "checkpoints" / "manifest.json"
    pm_path = root / "manifests" / "project-memory.json"
    cps = _read_json(cp_path).get("checkpoints", []) if cp_path.is_file() else []
    pm = _read_json(pm_path).get("connaissances", []) if pm_path.is_file() else []
    by_cat: Dict[str, int] = {}
    for item in pm:
        c = item.get("categorie", "autre")
        by_cat[c] = by_cat.get(c, 0) + 1
    return {
        "dernier_checkpoint": cps[-1] if cps else None,
        "nombre_checkpoints": len(cps),
        "nombre_connaissances": len(pm),
        "par_categorie": by_cat,
    }
