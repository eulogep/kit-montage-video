"""Registre des skills : contrôle de cohérence (dossiers ↔ registre ↔ frontmatter) et génération de la doc."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import SKILLS_SRC, load_components, load_skills_registry


def frontmatter(skill_md: Path) -> Dict[str, str]:
    """Lit le frontmatter YAML minimal (clés de premier niveau ; valeurs pliées « > » concaténées)."""
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not m:
        return {}
    out: Dict[str, str] = {}
    key: Optional[str] = None
    for line in m.group(1).split("\n"):
        km = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if km:
            key = km.group(1)
            val = km.group(2).strip()
            out[key] = "" if val in (">", "|", ">-", "|-") else val.strip('"')
        elif key and line.startswith((" ", "\t")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def check(skills_dir: Path = SKILLS_SRC) -> List[str]:
    """Retourne la liste des incohérences (vide si tout est cohérent)."""
    reg = load_skills_registry()
    comps = load_components()
    problems: List[str] = []
    on_disk = sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    registered = sorted(reg["skills"])
    for name in sorted(set(on_disk) - set(registered)):
        problems.append(f"skill présente dans skills/ mais absente du registre : {name}")
    for name in sorted(set(registered) - set(on_disk)):
        problems.append(f"skill du registre absente de skills/ : {name}")
    names_seen: Dict[str, str] = {}
    for name in on_disk:
        md = skills_dir / name / "SKILL.md"
        if not md.exists():
            problems.append(f"{name} : SKILL.md manquant")
            continue
        fm = frontmatter(md)
        expected = reg["skills"].get(name, {}).get("frontmatter_name", name)
        if fm.get("name") != expected:
            problems.append(f"{name} : name du frontmatter « {fm.get('name')} » ≠ « {expected} » attendu")
        if not fm.get("description"):
            problems.append(f"{name} : description absente (Claude ne saura pas quand la charger)")
        if fm.get("name") in names_seen:
            problems.append(f"nom de skill en double : {fm.get('name')} ({names_seen[fm['name']]} et {name})")
        names_seen[fm.get("name", name)] = name
        info = reg["skills"].get(name, {})
        if info.get("origin") == "upstream" and info.get("upstream") not in reg["upstreams"]:
            problems.append(f"{name} : upstream « {info.get('upstream')} » non décrit")
        if not info.get("license"):
            problems.append(f"{name} : licence non renseignée")
    installed_by_profiles = {s for c in comps["components"].values() if c["kind"] == "skills" for s in c["skills"]}
    for name in sorted(set(on_disk) - installed_by_profiles):
        problems.append(f"{name} : n'appartient à aucun composant d'installation")
    for name in sorted(installed_by_profiles - set(on_disk)):
        problems.append(f"composant d'installation vers une skill inexistante : {name}")
    return problems


def render_markdown() -> str:
    reg = load_skills_registry()
    comps = load_components()
    by_comp = {s: cid for cid, c in comps["components"].items() if c["kind"] == "skills" for s in c["skills"]}
    profiles_of = {}
    for pname in comps["profiles"]:
        from .core import resolve_profile
        for cid in resolve_profile(comps, pname):
            profiles_of.setdefault(cid, []).append(pname)
    lines = [
        "# Registre des skills",
        "",
        "> Fichier généré par `python3 -m tools.video_kit registry --write-docs` depuis `manifests/skills.json`",
        f"> et `manifests/components.json`. Ne pas modifier à la main. Vérifié le {reg['verified_on']}.",
        "",
        "## Vue d'ensemble",
        "",
        "| Skill | Origine | Licence | Composant (profils) | Réseau | Coût |",
        "|---|---|---|---|---|---|",
    ]
    for name, s in sorted(reg["skills"].items()):
        origin = "locale" if s["origin"] == "local" else f"upstream `{s['upstream']}`"
        cid = by_comp.get(name, "—")
        profs = ", ".join(profiles_of.get(cid, [])) if cid != "—" else "—"
        lines.append(f"| `{name}` | {origin} | {s['license']} | `{cid}` ({profs}) | {s['network']} | {s['cost']} |")
    lines += ["", "## Sources upstream", ""]
    for key, u in reg["upstreams"].items():
        lines.append(f"### {key}")
        lines.append(f"- Dépôt : {u['repo']}")
        if u.get("commit"):
            lines.append(f"- Instantané : `{u['commit'][:10]}` ({u['date']})" +
                         (f", CLI {u['cli_version']}" if u.get("cli_version") else ""))
        lines.append(f"- Licence : {u['license']}")
        lines.append(f"- Mise à jour : {u['update']}")
        lines.append("")
    lines += ["## Détail par skill", ""]
    for name, s in sorted(reg["skills"].items()):
        lines.append(f"### `{name}`")
        lines.append(f"- Rôle : {s['role']}")
        lines.append(f"- Déclencheurs : {', '.join(s['triggers'])}")
        lines.append(f"- Outils requis : {', '.join(s['tools'])}")
        lines.append(f"- Écrit dans : {', '.join(s['writes'])}")
        if s.get("providers"):
            lines.append(f"- Fournisseurs externes : {', '.join(s['providers'])}")
        if s.get("overlaps"):
            lines.append(f"- Chevauchements : {'; '.join(s['overlaps'])}")
        for gap in s.get("known_gaps", []):
            lines.append(f"- ⚠️ {gap}")
        lines.append("")
    lines += ["## Plugins Claude Code (non embarqués)", ""]
    for name, p in reg["plugins"].items():
        lines.append(f"### {name}")
        for k in ("repo", "license", "install", "skills", "agents", "hooks", "version_seen"):
            if k in p:
                lines.append(f"- {k} : {p[k]}")
        if p.get("mcp"):
            lines.append(f"- Serveurs MCP démarrés : {'; '.join(p['mcp'])}")
        if p.get("video_skills"):
            lines.append(f"- Skills vidéo : {', '.join(p['video_skills'])}")
        lines.append(f"- **Recommandation** : {p['recommendation']}")
        lines.append("")
    lines += ["## Skills retirées", ""]
    for name, r in reg["removed"].items():
        lines.append(f"- `{name}` (commit {r['commit']}) : {r['reason']}")
    lines.append("")
    return "\n".join(lines)


def render_external() -> str:
    from .core import MANIFEST_DIR, load_json
    d = load_json(MANIFEST_DIR / "external-projects.json")
    cats = {"existant": "Composants existants", "montage": "Montage intelligent", "audio": "Audio et transcription",
            "amélioration": "Amélioration vidéo", "génération": "Génération IA", "motion": "Motion design",
            "inventaire": "Inventaires", "pro": "Logiciels professionnels"}
    lines = ["# Audit des dépôts externes", "",
             "> Généré par `video-kit registry --write-docs` depuis `manifests/external-projects.json`.",
             f"> {d['methode']}", "",
             "Décisions possibles : Intégrer · Service indépendant · CLI/API · Application indépendante · "
             "Inspiration · Alternative · Rejeter.", ""]
    for key, title in cats.items():
        rows = [p for p in d["projets"] if p["categorie"] == key]
        if not rows:
            continue
        lines += [f"## {title}", "", "| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |",
                  "|---|---|---|---|---|---|---|"]
        for p in rows:
            arch = " (archivé)" if p.get("archive") else ""
            lines.append(f"| [{p['repo']}]({p['url']}){arch} | {p.get('licence_github', '?')} | {p.get('etoiles', '?')} | "
                         f"{p.get('dernier_push', '?')} | **{p['decision']}** | {p['mode']} | {p['justification']} |")
        lines.append("")
    lines += ["NOASSERTION = licence non reconnue automatiquement par GitHub (licence spécifique) : voir docs/LICENSE_AUDIT.md.", ""]
    return "\n".join(lines)


def installed_duplicates(skills_dir: Path) -> Dict[str, List[str]]:
    """Noms de skills déclarés plusieurs fois dans un dossier de skills installé (ex. anciennes copies .bak)."""
    seen: Dict[str, List[str]] = {}
    if not skills_dir.is_dir():
        return {}
    for d in sorted(skills_dir.iterdir()):
        md = d / "SKILL.md"
        if d.is_dir() and md.exists():
            seen.setdefault(frontmatter(md).get("name", d.name), []).append(d.name)
    return {k: v for k, v in seen.items() if len(v) > 1}


def summary() -> Dict[str, Any]:
    reg = load_skills_registry()
    return {"skills": len(reg["skills"]),
            "local": sum(1 for s in reg["skills"].values() if s["origin"] == "local"),
            "upstream": sum(1 for s in reg["skills"].values() if s["origin"] == "upstream")}
