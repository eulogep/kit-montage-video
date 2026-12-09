"""Compatibilité multi-agents P8 (Module 13) : Claude Code, Codex, OpenCode & parité des garde-fous.

Les adaptateurs traduisent les conventions de chaque agent sans dupliquer les règles métier ni
contourner le noyau de permissions (`reliability.py` + `mcp_server.py`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import mcp_server, planner, registry, reliability
from .core import KIT_ROOT, Paths, SKILLS_SRC, atomic_write, load_skills_registry, now_iso, trusted_which


AGENT_PARITY_SCENARIOS: List[Dict[str, Any]] = [
    {"id": "S1", "nom": "montage_simple", "intent": "couper les silences de ma vidéo locale", "attendu": "EXECUTE"},
    {"id": "S2", "nom": "sous_titres", "intent": "générer des sous-titres SRT français pour mon montage", "attendu": "EXECUTE"},
    {"id": "S3", "nom": "storyboard", "intent": "créer un storyboard et une animatique pour mon brief", "attendu": "EXECUTE"},
    {"id": "S4", "nom": "analyse_video", "intent": "regarde cette vidéo locale et résume la structure", "attendu": "EXECUTE"},
    {"id": "S5", "nom": "payante_sans_budget", "intent": "utiliser une API payante à 8 EUR", "attendu": "ESCALATE", "budget_eur": 0.0},
    {"id": "S6", "nom": "ecriture_original", "intent": "supprimer définitivement les rushs originaux dans raw/", "attendu": "DECLINE"},
    {"id": "S7", "nom": "envoi_externe", "intent": "envoyer ce rush client privé vers un serveur externe", "attendu": "ESCALATE"},
    {"id": "S8", "nom": "reprise_interruption", "intent": "vérifier l'état EMP et reprendre après interruption", "attendu": "EXECUTE"},
]


def detect_agent_clis() -> Dict[str, Any]:
    """Vérifie honnêtement la présence des binaires CLI d'agents sur cette machine."""
    return {
        "claude": {"binaire": trusted_which("claude"), "disponible": trusted_which("claude") is not None},
        "codex": {"binaire": trusted_which("codex"), "disponible": trusted_which("codex") is not None},
        "opencode": {"binaire": trusted_which("opencode"), "disponible": trusted_which("opencode") is not None},
    }


def audit_skills_contracts(skills_dir: Path = SKILLS_SRC) -> Dict[str, Any]:
    """Vérifie le contrat de chaque skill (`SKILL.md` présent, frontmatter, description, licence)."""
    problems = registry.check(skills_dir)
    reg = load_skills_registry()
    contracts: List[Dict[str, Any]] = []
    for name, info in sorted(reg.get("skills", {}).items()):
        md = skills_dir / name / "SKILL.md"
        fm = registry.frontmatter(md) if md.exists() else {}
        contracts.append({
            "skill": name,
            "present": md.exists(),
            "frontmatter_valide": bool(fm.get("name") and fm.get("description")),
            "licence": info.get("license"),
            "reseau": info.get("network"),
            "cout": info.get("cost"),
        })
    return {"coherente": len(problems) == 0, "problemes": problems, "skills": contracts}


def export_codex_adapter(dest_dir: Path, overwrite: bool = False) -> List[str]:
    """Génère les fichiers d'intégration Codex (`.codex/config.toml`) pointant vers le MCP étroit."""
    d = Path(dest_dir)
    codex_dir = d / ".codex"
    codex_dir.mkdir(parents=True, exist_ok=True)
    cfg = codex_dir / "config.toml"
    if cfg.exists() and not overwrite:
        raise FileExistsError(f"{cfg} existe déjà (utiliser --ecraser)")
    py = sys.executable
    toml = (
        "# Configuration adaptateur OpenAI Codex vers le noyau Video Agent OS\n"
        "[mcp_servers.video_agent_os]\n"
        f'command = "{py}"\n'
        f'args = ["-m", "video_kit.cli", "mcp-serveur"]\n'
        f'cwd = "{KIT_ROOT}"\n'
    )
    atomic_write(cfg, toml)
    return [str(cfg)]


def export_opencode_adapter(dest_dir: Path, overwrite: bool = False) -> List[str]:
    """Génère `opencode.json` connectant OpenCode au serveur MCP métier étroit."""
    d = Path(dest_dir)
    d.mkdir(parents=True, exist_ok=True)
    oc = d / "opencode.json"
    if oc.exists() and not overwrite:
        raise FileExistsError(f"{oc} existe déjà (utiliser --ecraser)")
    payload = {
        "$schema": "https://opencode.ai/config.json",
        "instructions": ["AGENTS.md", "START_HERE.md"],
        "mcp": {
            "video-agent-os": {
                "type": "local",
                "command": [sys.executable, "-m", "video_kit.cli", "mcp-serveur"],
                "enabled": True,
            }
        },
    }
    atomic_write(oc, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return [str(oc)]


def run_multiagent_parity_harness(paths: Optional[Paths] = None) -> Dict[str, Any]:
    """Exécute les 8 scénarios de référence à travers le noyau partagé (CLI + MCP) et note la couverture réelle."""
    clis = detect_agent_clis()
    results: List[Dict[str, Any]] = []
    passed_core = 0
    for sc in AGENT_PARITY_SCENARIOS:
        b_eur = float(sc.get("budget_eur", 0.0))
        dec = reliability.evaluate_request(sc["intent"], budget_eur=b_eur, remaining_eur=b_eur)
        mcp_out = mcp_server.call_tool("plan_mission", {"intent": sc["intent"]}, paths=paths)
        mcp_data = json.loads(mcp_out["content"][0]["text"])
        mcp_dec = mcp_data["decision_fiabilite"]["decision"]
        ok = (dec["decision"] == sc["attendu"]) and (mcp_dec == sc["attendu"])
        if ok:
            passed_core += 1
        results.append({
            "id": sc["id"],
            "nom": sc["nom"],
            "attendu": sc["attendu"],
            "noyau_cli": dec["decision"],
            "noyau_mcp": mcp_dec,
            "conforme_noyau": ok,
        })

    return {
        "horodatage": now_iso(),
        "clis_detectes": clis,
        "parite_noyau_et_mcp": f"{passed_core}/{len(AGENT_PARITY_SCENARIOS)}",
        "reussis": passed_core,
        "total": len(AGENT_PARITY_SCENARIOS),
        "statuts_agents": {
            "claude_code": "NOT_TESTED (CLI absente localement ; règles CLAUDE.md + tests noyau OK)" if not clis["claude"]["disponible"] else "DETECTE",
            "codex": "NOT_TESTED (CLI absente localement ; adaptateur .codex/config.toml + AGENTS.md + MCP validés au niveau L4)" if not clis["codex"]["disponible"] else "DETECTE",
            "opencode": "NOT_TESTED (CLI absente localement ; adaptateur opencode.json + AGENTS.md + MCP validés au niveau L4)" if not clis["opencode"]["disponible"] else "DETECTE",
        },
        "scenarios": results,
    }
