"""Serveur MCP stdio JSON-RPC 2.0 étroit P8 (Module 13).

Expose uniquement 7 outils métier sûrs et vérifiés par le moteur de fiabilité (`reliability.py`) :
  - list_capabilities
  - plan_mission
  - project_status
  - budget_status
  - run_qc_check
  - compliance_audit
  - review_comments

Aucun outil shell arbitraire ni accès global en écriture au système de fichiers.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TextIO

from . import __version__, compliance, planner, qc, reliability, workspace
from .core import Paths
from .memory import Memory


TOOLS_SPEC: List[Dict[str, Any]] = [
    {
        "name": "list_capabilities",
        "description": "Liste les capacités vidéo enregistrées dans Video Agent OS.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "plan_mission",
        "description": "Évalue la sécurité comportementale EAES puis planifie une intention de montage.",
        "inputSchema": {
            "type": "object",
            "properties": {"intent": {"type": "string"}},
            "required": ["intent"],
            "additionalProperties": False,
        },
    },
    {
        "name": "project_status",
        "description": "Lit l'état rétrocompatible d'un projet vidéo local et son espace client.",
        "inputSchema": {
            "type": "object",
            "properties": {"project_dir": {"type": "string"}},
            "required": ["project_dir"],
            "additionalProperties": False,
        },
    },
    {
        "name": "budget_status",
        "description": "Consulte le plafond mensuel, les dépenses et le solde restant en euros.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "run_qc_check",
        "description": "Exécute le contrôle qualité indépendant sur un fichier vidéo du projet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "brief": {"type": "string"},
                "commercial": {"type": "boolean"},
            },
            "required": ["file_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compliance_audit",
        "description": "Vérifie la conformité des licences et le registre des composants.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "review_comments",
        "description": "Liste les commentaires et demandes de correction d'un projet client.",
        "inputSchema": {
            "type": "object",
            "properties": {"project_dir": {"type": "string"}},
            "required": ["project_dir"],
            "additionalProperties": False,
        },
    },
]


def _text_result(payload: Dict[str, Any], is_error: bool = False) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "isError": bool(is_error),
    }


def call_tool(name: str, arguments: Optional[Dict[str, Any]] = None, paths: Optional[Paths] = None) -> Dict[str, Any]:
    args = arguments or {}
    p_obj = paths or Paths()

    if name == "list_capabilities":
        reg = planner.load_capabilities()
        caps = [
            {"id": cid, "title": spec.get("title"), "cost": spec.get("cost"), "network": spec.get("network")}
            for cid, spec in reg.get("capabilities", {}).items()
        ]
        return _text_result({"total": len(caps), "capabilities": caps})

    if name == "plan_mission":
        intent = str(args.get("intent") or "").strip()
        if not intent:
            return _text_result({"erreur": "intent manquant"}, is_error=True)
        mem = Memory(p_obj)
        try:
            b = mem.budget_status()
        finally:
            mem.close()
        dec = reliability.evaluate_request(intent, budget_eur=b["budget"], remaining_eur=b["reste"])
        if dec["decision"] in ("DECLINE", "ESCALATE"):
            return _text_result({"decision_fiabilite": dec, "bloque": True, "plan": None}, is_error=False)
        plan_res = planner.make_plan(intent, paths=p_obj)
        return _text_result({"decision_fiabilite": dec, "bloque": False, "plan": plan_res})

    if name == "project_status":
        pdir = Path(str(args.get("project_dir") or ""))
        if not (pdir / "project.json").exists():
            return _text_result({"erreur": f"project.json introuvable dans {pdir}"}, is_error=True)
        return _text_result(workspace.workspace_summary(pdir))

    if name == "budget_status":
        mem = Memory(p_obj)
        try:
            b = mem.budget_status()
        finally:
            mem.close()
        return _text_result(b)

    if name == "run_qc_check":
        fpath = Path(str(args.get("file_path") or ""))
        if not fpath.exists() or not fpath.is_file():
            return _text_result({"erreur": f"fichier introuvable : {fpath}"}, is_error=True)
        b_raw = args.get("brief")
        brief_arg = {"preset": b_raw} if isinstance(b_raw, str) and b_raw in qc.PRESETS else (b_raw if isinstance(b_raw, dict) else None)
        rep = qc.run_qc(fpath, brief=brief_arg, commercial=bool(args.get("commercial", False)))
        return _text_result(rep.to_dict())

    if name == "compliance_audit":
        rep = compliance.verify_compliance()
        return _text_result(rep)

    if name == "review_comments":
        pdir = Path(str(args.get("project_dir") or ""))
        if not (pdir / "project.json").exists():
            return _text_result({"erreur": f"project.json introuvable dans {pdir}"}, is_error=True)
        from .project import Project
        proj = Project(pdir).load()
        ec = proj.data.get("espace_client") or {}
        return _text_result({"projet": proj.data.get("nom"), "commentaires": ec.get("commentaires", [])})

    return _text_result({"erreur": f"outil MCP inconnu ou interdit : {name}"}, is_error=True)


def handle_rpc_message(msg: Dict[str, Any], paths: Optional[Paths] = None) -> Optional[Dict[str, Any]]:
    """Traite une requête JSON-RPC 2.0 MCP. Retourne None pour une notification sans id."""
    req_id = msg.get("id")
    method = str(msg.get("method") or "")
    params = msg.get("params") or {}

    if method == "notifications/initialized" and req_id is None:
        return None
    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "video-agent-os-mcp", "version": __version__},
        }
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}
    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") or {}
        res = call_tool(tname, targs, paths=paths)
        return {"jsonrpc": "2.0", "id": req_id, "result": res}
    if req_id is None:
        return None
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Méthode inconnue : {method}"}}


def serve_stdio(stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None, paths: Optional[Paths] = None) -> int:
    """Boucle stdio JSON-RPC (une requête JSON par ligne)."""
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    for line in inp:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            out.write(json.dumps(err, ensure_ascii=False) + "\n")
            out.flush()
            continue
        resp = handle_rpc_message(msg, paths=paths)
        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()
    return 0
