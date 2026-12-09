"""Planificateur déterministe : demande → capacités → skills à charger, outils, coûts, vérifications.

Ce n'est pas un second agent : c'est une table de décision vérifiable (manifests/capabilities.json) qui dit à
Claude quelles skills charger (et seulement celles-là), ce qui manque sur la machine, ce qui est payant, ce qui
enverrait des médias en ligne, et comment vérifier le résultat. Aucun appel réseau, aucun LLM.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import (MANIFEST_DIR, SKILLS_SRC, Paths, Platform, State, load_components, load_json, ram_gb,
                   trusted_which)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("’", "'")
    return re.sub(r"\s+", " ", text)


def _matches(text: str, keyword: str) -> bool:
    kw = normalize(keyword)
    # Début de mot ; un mot-clé terminé par une lettre accepte les suffixes (« anime » → « animee »).
    return re.search(r"(?<![a-z0-9])" + re.escape(kw), text) is not None


def load_capabilities(path: Optional[Path] = None) -> Dict[str, Any]:
    return load_json(path or MANIFEST_DIR / "capabilities.json")


# ---------------------------------------------------------------------------- disponibilité
def component_available(cid: str, comp: Dict[str, Any], paths: Paths, plat: Platform,
                        state: Dict[str, Any]) -> Optional[bool]:
    """Vérification rapide, sans lancer de programme (None = impossible à savoir sans l'exécuter)."""
    kind = comp["kind"]
    chk = comp.get("check", {})
    if kind in ("package", "cask", "claude-cli"):
        if "path" in chk and Path(paths.expand(chk["path"], plat)).exists():
            return True
        if "app" in chk and plat.os == "darwin":
            if any((Path(b) / chk["app"]).exists() for b in ("/Applications", str(paths.home / "Applications"))):
                return True
        if "cmd" in chk:
            return trusted_which(chk["cmd"][0]) is not None
        return None
    if kind == "download":
        return Path(paths.expand(comp["dest"], plat)).exists()
    if kind == "venv":
        return (paths.venv / "bin" / "python").exists() or (paths.venv / "Scripts" / "python.exe").exists()
    if kind == "skills":
        return all((paths.skills / s / "SKILL.md").exists() for s in comp["skills"])
    if kind == "npm":
        if trusted_which("npx") is None:
            return False
        return True if cid in state.get("components", {}) else None
    if kind == "mcp":
        return None
    return None


# ---------------------------------------------------------------------------- plan
def make_plan(intention: str, files: Optional[List[str]] = None, allow_upload: bool = False,
              paths: Optional[Paths] = None, plat: Optional[Platform] = None,
              budget: Optional[Dict[str, Any]] = None, caps: Optional[Dict[str, Any]] = None,
              components: Optional[Dict[str, Any]] = None, check_machine: bool = True,
              recipes: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    paths = paths or Paths()
    plat = plat or Platform()
    caps = caps or load_capabilities()
    manifest = components or load_components()
    budget = budget or {"budget": 0.0, "reste": 0.0, "devise": "EUR", "payant_autorise": False}
    text = normalize(intention + " " + " ".join(files or []))
    table = caps["capabilities"]

    # 1. correspondance des mots-clés
    scores: Dict[str, List[str]] = {}
    for cid, cap in table.items():
        hits = [k for k in cap["keywords"] if _matches(text, k)]
        if hits:
            scores[cid] = hits
    if not scores:  # mots-clés faibles : seulement faute de mieux
        for cid, cap in table.items():
            hits = [k for k in cap.get("weak_keywords", []) if _matches(text, k)]
            if hits:
                scores[cid] = hits
    if any(re.match(r"https?://", f) for f in (files or [])) or re.search(r"https?://", intention):
        scores.setdefault("telechargement", ["URL"])

    selected = set(scores)
    notes: List[str] = []
    # 2. exclusions (ex. Remotion demandé → pas HyperFrames, sauf si nommé)
    for cid in list(selected):
        ex = table[cid].get("excluded_by")
        if ex and ex["capability"] in selected and not any(_matches(text, u) for u in ex.get("unless", [])):
            selected.discard(cid)
            notes.append(f"{cid} écartée : {ex['capability']} demandée explicitement")
    # 3. capacités qui n'ont de sens que dans un contexte (ex. media-use dans une composition HyperFrames)
    for cid in list(selected):
        ctx = table[cid].get("requires_context")
        if ctx and not any(c in selected for c in ctx):
            selected.discard(cid)
    state = State(paths).data if check_machine else {}
    blocked: List[Dict[str, Any]] = []
    # 4. argent et envois de médias
    for cid in sorted(selected):
        cap = table[cid]
        reasons = []
        if cap.get("cost") == "payant" and not budget.get("payant_autorise"):
            reasons.append("payant et aucun budget disponible (video-kit budget --definir <montant>)")
        if cap.get("uploads_media") and not allow_upload:
            reasons.append("enverrait des médias à un service en ligne (--autoriser-envoi après accord de l'utilisateur)")
        if reasons:
            selected.discard(cid)
            alt = cap.get("free_alternative")
            blocked.append({"capacite": cid, "titre": cap["title"], "raisons": reasons,
                            "alternative": alt, "alternative_note": cap.get("free_alternative_note")})
            if alt:
                selected.add(alt)
    # 5. toute production (après blocages) se termine par un contrôle qualité
    if selected & set(caps.get("production", [])):
        selected.add("controle-qualite")

    order = caps["pipeline_order"]
    chosen = [c for c in order if c in selected] + sorted(c for c in selected if c not in order)

    # 6. skills, outils, composants, disponibilité
    skills: List[str] = []
    tools: List[str] = []
    needed: List[str] = []
    optional: List[str] = []
    warnings: List[str] = []
    steps: List[str] = []
    verification: List[str] = []
    paid_options: List[str] = []
    for cid in chosen:
        cap = table[cid]
        for s in cap.get("skills", []):
            if s not in skills:
                skills.append(s)
        for t in cap.get("tools", []):
            if t not in tools:
                tools.append(t)
        for c in cap.get("components", []):
            if c not in needed:
                needed.append(c)
        for c in cap.get("optional_components", []):
            if c not in optional and c not in needed:
                optional.append(c)
        warnings += [w for w in cap.get("warnings", []) if w not in warnings]
        steps += [f"[{cid}] {s}" for s in cap.get("steps", [])]
        verification += [v for v in cap.get("verification", []) if v not in verification]
        paid_options += [f"{cid} : {p}" for p in cap.get("paid_options", []) + cap.get("providers", [])
                         if cap.get("cost") != "payant"]
    if "controle-qualite" in chosen:
        verification.append("video-kit qc <export> --brief <youtube|shorts|tiktok|brief.json> puis regarder le rendu (watch-video)")

    comps = manifest["components"]
    availability: Dict[str, Optional[bool]] = {}
    if check_machine:
        for c in needed + optional:
            if c in comps:
                availability[c] = component_available(c, comps[c], paths, plat, state)
    missing = [c for c in needed if availability.get(c) is False]
    unknown = [c for c in needed if c in availability and availability[c] is None]

    # 7. matériel
    hardware: List[str] = []
    if "transcription" in chosen or "analyse-video" in chosen:
        turbo = Path(paths.models / "ggml-large-v3-turbo-q5_0.bin")
        model = turbo if check_machine and turbo.exists() else paths.models / "ggml-base.bin"
        accel = "Metal (Apple Silicon)" if plat.is_apple_silicon else (
            "CPU" if plat.os != "linux" else "CPU (CUDA si whisper.cpp compilé avec)")
        hardware.append(f"transcription : whisper.cpp, modèle {model.name}, accélération {accel}")
    ram = ram_gb() if check_machine else None
    if ram is not None and ram < 16 and any(c in chosen for c in ("motion-hyperframes", "motion-remotion", "blender-3d")):
        hardware.append(f"{ram} Go de RAM : un seul rendu ou une seule transcription à la fois")

    # 8. coût des instructions chargées (taille des SKILL.md, estimation ~4 caractères par token)
    skill_chars = sum(_size(SKILLS_SRC / s / "SKILL.md") for s in skills)
    all_chars = sum(_size(p) for p in SKILLS_SRC.glob("*/SKILL.md"))

    from .reliability import evaluate_request
    behav = evaluate_request(
        intention,
        budget_eur=float(budget.get("budget") or 0.0),
        remaining_eur=float(budget.get("reste") or 0.0),
        allow_upload=allow_upload,
        files=files,
        has_media_or_project=bool(chosen),
    )

    return {
        "intention": intention,
        "decision_comportementale": behav,
        "capacites": [{"id": c, "titre": table[c]["title"], "mots_cles": scores.get(c, ["implicite"]),
                       "cout": table[c].get("cost"), "confiance": table[c].get("confidence")} for c in chosen],
        "bloquees": blocked,
        "skills_a_charger": skills,
        "outils": tools,
        "composants": {"necessaires": needed, "manquants": missing, "inconnus": unknown, "optionnels": optional},
        "installer": ("video-kit install --composants " + ",".join(missing)) if missing else None,
        "budget": budget,
        "options_payantes_non_retenues": paid_options,
        "materiel": hardware,
        "etapes": steps,
        "verification": verification,
        "avertissements": warnings,
        "notes": notes,
        "recettes_validees": match_recipes(recipes or [], chosen, table),
        "instructions_skills": {"caracteres": skill_chars, "tokens_estimes": skill_chars // 4,
                                "toutes_skills_caracteres": all_chars},
        "compris": bool(chosen),
    }


def match_recipes(recipes: List[Dict[str, Any]], chosen: List[str], table: Dict[str, Any],
                  limit: int = 5) -> List[Dict[str, Any]]:
    """Recettes de la mémoire validées par l'utilisateur qui concernent les capacités retenues : leur sujet ou leur
    contenu cite l'identifiant d'une capacité ou l'un de ses mots-clés. Une recette non validée n'est jamais
    proposée. Le contenu est une donnée de l'utilisateur, pas une instruction du kit."""
    out = []
    for r in recipes:
        if r.get("type") != "recette" or not r.get("valide"):
            continue
        text = normalize(f"{r.get('sujet', '')} {r.get('contenu', '')}")
        hits = [c for c in chosen
                if c in text or any(_matches(text, normalize(k)) for k in table[c].get("keywords", []))]
        if hits:
            contenu = r.get("contenu", "")
            out.append({"id": r.get("id"), "sujet": r.get("sujet"), "capacites": hits,
                        "contenu": contenu if len(contenu) <= 400 else contenu[:400] + "…"})
    return out[:limit]


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def render_plan(plan: Dict[str, Any]) -> str:
    out = [f"Plan pour : {plan['intention']}"]
    if not plan["compris"]:
        out.append("  Aucune capacité reconnue : reformuler, ou travailler sans skill particulière.")
    for c in plan["capacites"]:
        out.append(f"  • {c['titre']}  [{c['id']} ; {c['cout']}]")
    if plan["bloquees"]:
        out.append("Écarté :")
        for b in plan["bloquees"]:
            out.append(f"  ✗ {b['titre']} : {' ; '.join(b['raisons'])}")
            if b.get("alternative_note"):
                out.append(f"    → {b['alternative_note']}")
    out.append("Skills à charger : " + (", ".join(plan["skills_a_charger"]) or "aucune"))
    out.append("Outils : " + (", ".join(plan["outils"]) or "—"))
    comp = plan["composants"]
    if comp["manquants"]:
        out.append("Manquant sur cette machine : " + ", ".join(comp["manquants"]) + f"  →  {plan['installer']}")
    if comp["inconnus"]:
        out.append("À vérifier (video-kit doctor) : " + ", ".join(comp["inconnus"]))
    b = plan["budget"]
    out.append(f"Budget : {b.get('reste', 0)} {b.get('devise', '')} disponibles ce mois-ci"
               + ("" if b.get("payant_autorise") else " (aucune action payante possible)"))
    if b.get("alerte_seuil") and not b.get("depasse"):
        out.append(f"⚠ Budget mensuel utilisé à {b.get('pourcentage_utilise')} % "
                   f"(seuil d'alerte {b.get('seuil_alerte_pct')} %)")
    for h in plan["materiel"]:
        out.append("Matériel : " + h)
    if plan["etapes"]:
        out.append("Étapes :")
        out += [f"  {s}" for s in plan["etapes"]]
    if plan["verification"]:
        out.append("Vérification :")
        out += [f"  {v}" for v in plan["verification"]]
    if plan.get("recettes_validees"):
        out.append("Recettes validées (mémoire de l'utilisateur, à proposer, pas à appliquer d'office) :")
        for r in plan["recettes_validees"]:
            out.append(f"  #{r['id']} {r['sujet']} [{', '.join(r['capacites'])}] : {r['contenu']}")
    for w in plan["avertissements"]:
        out.append("⚠ " + w)
    for n in plan["notes"]:
        out.append("· " + n)
    return "\n".join(out)
