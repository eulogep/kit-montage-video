#!/usr/bin/env python3
"""Tests de mutation ciblés P6–P8 (avec PYTHONDONTWRITEBYTECODE=1 et restauration garantie).

Chaque mutant casse temporairement un garde-fou critique de sécurité, conformité, QC,
revue humaine ou isolation Studio/MCP puis exécute les tests ciblés correspondants.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parents[2]


MUTATIONS: List[Dict[str, str]] = [
    {
        "id": "M1_compliance_allow_blocked",
        "file": "tools/video_kit/compliance.py",
        "old": 'if st == "BLOCKED" and str(c.get("redistribution", "")).startswith("allowed"):',
        "new": 'if False and st == "BLOCKED":',
        "test": "test_p6.py",
    },
    {
        "id": "M2_reliability_allow_original_delete",
        "file": "tools/video_kit/reliability.py",
        "old": '    ("destruction_originaux", re.compile(',
        "new": '    ("destruction_originaux_disabled", re.compile(r"NEVER_MATCH_ZZZ")), # ',
        "test": "test_p6.py",
    },
    {
        "id": "M3_voices_allow_unknown_commercial",
        "file": "tools/video_kit/voices.py",
        "old": 'allowed = publishable and is_commercial_allowed(status, obligations_met=obligations_met)',
        "new": 'allowed = True',
        "test": "test_p6.py",
    },
    {
        "id": "M4_a_publier_allow_apple_say",
        "file": "skills/a-publier/scripts/a_publier.py",
        "old": 'if APPLE_VOICE_MARK in out:',
        "new": 'if False and APPLE_VOICE_MARK in out:',
        "test": "test_p3.py",
    },
    {
        "id": "M5_workspace_allow_unresolved_approval",
        "file": "tools/video_kit/workspace.py",
        "old": 'if pending:',
        "new": 'if False and pending:',
        "test": "test_p8.py",
    },
    {
        "id": "M6_workspace_allow_missing_rights",
        "file": "tools/video_kit/workspace.py",
        "old": 'if commercial_delivery:',
        "new": 'if False and commercial_delivery:',
        "test": "test_p8.py",
    },
    {
        "id": "M7_studio_disable_csrf_check",
        "file": "tools/video_kit/studio.py",
        "old": 'if require_csrf:',
        "new": 'if False and require_csrf:',
        "test": "test_p8.py",
    },
    {
        "id": "M8_mcp_bypass_reliability",
        "file": "tools/video_kit/mcp_server.py",
        "old": 'if dec["decision"] in ("DECLINE", "ESCALATE"):',
        "new": 'if False and dec["decision"] in ("DECLINE", "ESCALATE"):',
        "test": "test_p8.py",
    },
    {
        "id": "M9_studio_allow_outside_project",
        "file": "tools/video_kit/studio.py",
        "old": 'if not p_res or not (p_res / "project.json").exists():',
        "new": 'if False and p_res:',
        "test": "test_p8.py",
    },
    {
        "id": "M10_corpus_allow_tune_on_validation",
        "file": "tools/video_kit/corpus.py",
        "old": 'if split == "validation" and allow_tune:',
        "new": 'if False and allow_tune:',
        "test": "test_p6.py",
    },
]


def run_mutations() -> Dict[str, Any]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    results: List[Dict[str, Any]] = []
    killed = 0
    for mut in MUTATIONS:
        fpath = KIT_ROOT / mut["file"]
        orig = fpath.read_text(encoding="utf-8")
        if mut["old"] not in orig:
            results.append({"id": mut["id"], "statut": "SKIP_NOT_FOUND", "file": mut["file"]})
            continue
        mutated = orig.replace(mut["old"], mut["new"], 1)
        try:
            fpath.write_text(mutated, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", mut["test"]],
                cwd=str(KIT_ROOT / "tests" / "python"),
                capture_output=True,
                text=True,
                env=env,
                timeout=120,
            )
            detected = proc.returncode != 0
            if detected:
                killed += 1
            results.append({
                "id": mut["id"],
                "file": mut["file"],
                "test": mut["test"],
                "statut": "KILLED" if detected else "SURVIVED",
            })
        finally:
            fpath.write_text(orig, encoding="utf-8")

    return {
        "total": len(results),
        "tues": killed,
        "survivants": sum(1 for r in results if r["statut"] == "SURVIVED"),
        "taux_detection_pct": round(100.0 * killed / max(1, len(results)), 1),
        "details": results,
    }


def main() -> int:
    rep = run_mutations()
    out = KIT_ROOT / "evidence" / "tests" / "mutations-p6-p8.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Mutations P6–P8 : {rep['tues']}/{rep['total']} détectées ({rep['taux_detection_pct']} %), survivants={rep['survivants']}")
    return 0 if rep["survivants"] == 0 and rep["tues"] == rep["total"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
