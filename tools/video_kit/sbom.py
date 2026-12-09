"""Générateur et auditeur SBOM au format CycloneDX 1.5 JSON (Python standard uniquement).

Sources de vérité lues :
- `manifests/components.json` (paquets système, téléchargements SHA-256, paquets npm, MCP, profils) ;
- `manifests/python/requirements.lock` (paquets PyPI épinglés avec leurs empreintes SHA-256) ;
- `manifests/skills.json` et `skills/` (empreinte d'arborescence live, dépôt amont, commit, licence).

Option `--provenance` (macOS/Linux avec Homebrew) : interroge `brew info --json=v2` en lecture seule pour
noter la version installée, le tap et si le binaire provient d'une bouteille précompilée (poured_from_bottle).
"""
from __future__ import annotations

import json
import re
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .core import (KIT_ROOT, MANIFEST_DIR, SKILLS_SRC, Platform, load_components, load_skills_registry, now_iso,
                   resolve_profile, run, tree_hash, trusted_which)

CYCLONEDX_SPEC = "1.5"
SPDX_PATTERNS: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"\bApache-2\.0\b"), "Apache-2.0"),
    (re.compile(r"\bGPL-3\.0-or-later\b"), "GPL-3.0-or-later"),
    (re.compile(r"\bGPL-2\.0-or-later\b"), "GPL-2.0-or-later"),
    (re.compile(r"\bGPL-2\.0\b"), "GPL-2.0-only"),
    (re.compile(r"\bLGPL-2\.1\+"), "LGPL-2.1-or-later"),
    (re.compile(r"\bPSF-2\.0\b"), "PSF-2.0"),
    (re.compile(r"\bUnlicense\b"), "Unlicense"),
    (re.compile(r"\bMIT\b"), "MIT"),
)


def parse_requirements_lock(lock_path: Path) -> List[Dict[str, Any]]:
    """Lit `manifests/python/requirements.lock` (format uv/pip --generate-hashes) sans dépendance externe."""
    text = lock_path.read_text(encoding="utf-8")
    # Recompose les lignes continuées par « \ »
    logical: List[str] = []
    buf = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if buf:
                logical.append(buf)
                buf = ""
            continue
        if line.endswith("\\"):
            buf = (buf + " " + line[:-1].strip()).strip()
        else:
            buf = (buf + " " + line).strip()
            logical.append(buf)
            buf = ""
    if buf:
        logical.append(buf)

    pkgs: List[Dict[str, Any]] = []
    for entry in logical:
        hashes = re.findall(r"--hash=sha256:([0-9a-fA-F]{64})", entry)
        head = entry.split("--hash=", 1)[0].strip()
        marker = None
        if ";" in head:
            head, marker = (x.strip() for x in head.split(";", 1))
        m = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s;]+)$", head)
        if not m:
            continue
        name, version = m.group(1), m.group(2)
        pkgs.append({
            "name": name,
            "version": version,
            "marker": marker,
            "hashes": [h.lower() for h in hashes],
            "purl": f"pkg:pypi/{name.lower()}@{urllib.parse.quote(version, safe='')}",
        })
    return pkgs


def _license_entry(raw: Optional[str]) -> Tuple[List[Dict[str, Any]], str]:
    """Convertit un champ licence en objet CycloneDX + statut (conforme | attention | manquante)."""
    if not raw or raw.strip() in ("—", "-"):
        return [], "non_applicable"
    low = raw.lower()
    if "non déclarée" in low or "à définir" in low or "aucune" in low:
        return [{"license": {"name": raw}}], "manquante"
    status = "conforme"
    if any(k in low for k in ("remotion license", "openrail", "propriétaire", "non commercial", "gpl-")):
        status = "attention"
    # Cas SPDX simple sans texte additionnel long
    cleaned = raw.strip()
    if re.fullmatch(r"[A-Za-z0-9.\-+]+(\s+(OR|AND)\s+[A-Za-z0-9.\-+]+)*", cleaned):
        return [{"expression": cleaned}], status
    found = [spdx for pat, spdx in SPDX_PATTERNS if pat.search(cleaned)]
    if len(found) == 1 and "(" not in cleaned and "ou" not in low:
        return [{"license": {"id": found[0]}}], status
    return [{"license": {"name": cleaned}}], status


def _npm_purl(spec: str) -> Tuple[str, str, str]:
    pkg, _, ver = spec.rpartition("@")
    if pkg.startswith("@") and "/" in pkg:
        ns, name = pkg.split("/", 1)
        purl = f"pkg:npm/{urllib.parse.quote(ns, safe='@')}/{urllib.parse.quote(name, safe='')}@{urllib.parse.quote(ver, safe='')}"
    else:
        purl = f"pkg:npm/{urllib.parse.quote(pkg, safe='')}@{urllib.parse.quote(ver, safe='')}"
    return pkg, ver, purl


def brew_provenance(formulae: List[str]) -> Dict[str, Any]:
    """Interroge `brew info --json=v2` en lecture seule pour vérifier la provenance locale (version, tap, bouteille)."""
    brew = Platform().brew or trusted_which("brew")
    if not brew or not formulae:
        return {"disponible": False, "formules": {}}
    rc, out = run([brew, "info", "--json=v2", *sorted(set(formulae))], timeout=60)
    if rc != 0:
        return {"disponible": False, "erreur": out.strip()[-200:], "formules": {}}
    try:
        data = json.loads(out)
    except ValueError:
        return {"disponible": False, "erreur": "sortie brew JSON illisible", "formules": {}}
    res: Dict[str, Any] = {}
    for f in data.get("formulae", []):
        installed = f.get("installed") or []
        last = installed[-1] if installed else None
        res[f["name"]] = {
            "tap": f.get("tap"),
            "installe": bool(last),
            "version_installee": last.get("version") if last else None,
            "bouteille_precompilee": bool(last.get("poured_from_bottle")) if last else None,
            "licence_brew": f.get("license"),
        }
    return {"disponible": True, "formules": res}


def generate_sbom(profile: str = "complet", include_python_lock: bool = True,
                  include_provenance: bool = False) -> Dict[str, Any]:
    """Construit un SBOM CycloneDX 1.5 JSON pour un profil donné du kit."""
    manifest = load_components()
    skills_reg = load_skills_registry()
    comp_ids = resolve_profile(manifest, profile)

    root_ref = f"kit-montage-video@{__version__}"
    components: List[Dict[str, Any]] = []
    deps: Dict[str, List[str]] = {root_ref: []}

    brew_names: List[str] = []
    if include_provenance:
        for cid in comp_ids:
            c = manifest["components"][cid]
            if c.get("packages", {}).get("brew"):
                brew_names.append(c["packages"]["brew"])
    prov = brew_provenance(brew_names) if include_provenance else {"disponible": False, "formules": {}}

    for cid in comp_ids:
        c = manifest["components"][cid]
        kind = c["kind"]
        if kind in ("shell-profile", "claude-md"):
            continue
        bom_ref = f"comp:{cid}"
        deps[root_ref].append(bom_ref)

        if kind == "skills":
            skill_refs: List[str] = []
            for sname in c["skills"]:
                sinfo = skills_reg["skills"].get(sname, {})
                sref = f"skill:{sname}"
                skill_refs.append(sref)
                up_key = sinfo.get("upstream")
                up = skills_reg["upstreams"].get(up_key, {}) if up_key else {}
                version = up.get("cli_version") or (up.get("commit", "")[:10] or __version__)
                th = tree_hash(SKILLS_SRC / sname)
                lics, lstatus = _license_entry(sinfo.get("license"))
                ext = [{"type": "vcs", "url": up["repo"]}] if up.get("repo") else []
                scomp: Dict[str, Any] = {
                    "bom-ref": sref,
                    "type": "library",
                    "name": sname,
                    "version": version,
                    "purl": f"pkg:generic/video-kit-skill-{urllib.parse.quote(sname, safe='')}@{urllib.parse.quote(version, safe='')}",
                    "hashes": [{"alg": "SHA-256", "content": th}] if th else [],
                    "licenses": lics,
                    "properties": [
                        {"name": "video-kit:kind", "value": "skill"},
                        {"name": "video-kit:origin", "value": sinfo.get("origin", "local")},
                        {"name": "video-kit:license_status", "value": lstatus},
                        {"name": "video-kit:cost", "value": str(sinfo.get("cost", ""))},
                        {"name": "video-kit:network", "value": str(sinfo.get("network", ""))},
                    ],
                }
                if ext:
                    scomp["externalReferences"] = ext
                components.append(scomp)
            # Nœud de groupe de skills
            components.append({
                "bom-ref": bom_ref,
                "type": "library",
                "name": cid,
                "version": __version__,
                "purl": f"pkg:generic/{cid}@{urllib.parse.quote(__version__, safe='')}",
                "properties": [{"name": "video-kit:kind", "value": "skills-group"}],
            })
            deps[bom_ref] = skill_refs
            continue

        lics, lstatus = _license_entry(c.get("license"))
        props = [
            {"name": "video-kit:kind", "value": kind},
            {"name": "video-kit:required", "value": str(bool(c.get("required"))).lower()},
            {"name": "video-kit:license_status", "value": lstatus},
            {"name": "video-kit:cost", "value": str(c.get("cost", ""))},
            {"name": "video-kit:network", "value": str(c.get("network", ""))},
        ]
        comp_obj: Dict[str, Any] = {"bom-ref": bom_ref, "licenses": lics, "properties": props}

        if kind == "npm":
            pkg, ver, purl = _npm_purl(c["spec"])
            comp_obj.update({"type": "library", "name": pkg, "version": ver, "purl": purl})
            props.append({"name": "video-kit:pinned", "value": "exact"})
        elif kind == "mcp":
            spec = c["command"][-1]
            pkg, ver, purl = _npm_purl(spec)
            comp_obj.update({"type": "application", "name": pkg, "version": ver, "purl": purl})
            props.append({"name": "video-kit:pinned", "value": "exact"})
        elif kind == "download":
            fname = Path(c["dest"]).name
            comp_obj.update({
                "type": "data",
                "name": fname,
                "version": c["sha256"][:12],
                "purl": f"pkg:generic/{urllib.parse.quote(fname, safe='')}@{c['sha256'][:12]}",
                "hashes": [{"alg": "SHA-256", "content": c["sha256"].lower()}],
                "externalReferences": [{"type": "distribution", "url": c["url"]}],
            })
            props.append({"name": "video-kit:pinned", "value": "sha256"})
            if c.get("size"):
                props.append({"name": "video-kit:size_bytes", "value": str(c["size"])})
        elif kind == "venv":
            lock_path = KIT_ROOT / c["lock"]
            from .core import sha256_file
            lock_sha = sha256_file(lock_path) if lock_path.is_file() else None
            comp_obj.update({
                "type": "application",
                "name": "video-venv",
                "version": c.get("python", "3.13"),
                "purl": f"pkg:generic/video-kit-venv@{c.get('python', '3.13')}",
                "hashes": [{"alg": "SHA-256", "content": lock_sha}] if lock_sha else [],
            })
            props.append({"name": "video-kit:pinned", "value": "lockfile-sha256"})
            if include_python_lock and lock_path.is_file():
                py_refs: List[str] = []
                for p in parse_requirements_lock(lock_path):
                    pref = f"pypi:{p['name'].lower()}@{p['version']}"
                    if pref not in py_refs:
                        py_refs.append(pref)
                    pcomp: Dict[str, Any] = {
                        "bom-ref": pref,
                        "type": "library",
                        "name": p["name"],
                        "version": p["version"],
                        "purl": p["purl"],
                        "hashes": [{"alg": "SHA-256", "content": p["hashes"][0]}] if p["hashes"] else [],
                        "properties": [
                            {"name": "video-kit:kind", "value": "pypi-locked"},
                            {"name": "video-kit:pinned", "value": "sha256"},
                            {"name": "video-kit:hash_count", "value": str(len(p["hashes"]))},
                        ] + ([{"name": "video-kit:marker", "value": p["marker"]}] if p.get("marker") else []),
                    }
                    components.append(pcomp)
                deps[bom_ref] = py_refs
        else:
            # package, cask, claude-cli
            ver = str(c.get("tested") or "unpinned")
            brew_pkg = (c.get("packages") or {}).get("brew")
            purl = (f"pkg:brew/{urllib.parse.quote(brew_pkg, safe='')}@{urllib.parse.quote(ver, safe='')}"
                    if brew_pkg else f"pkg:generic/{urllib.parse.quote(cid, safe='')}@{urllib.parse.quote(ver, safe='')}")
            comp_obj.update({"type": "application", "name": cid, "version": ver, "purl": purl})
            props.append({"name": "video-kit:pinned", "value": "system-package-manager"})
            if brew_pkg and brew_pkg in prov["formules"]:
                bp = prov["formules"][brew_pkg]
                props.append({"name": "video-kit:brew_installed", "value": str(bp["installe"]).lower()})
                if bp.get("version_installee"):
                    props.append({"name": "video-kit:brew_version", "value": str(bp["version_installee"])})
                if bp.get("bouteille_precompilee") is not None:
                    props.append({"name": "video-kit:brew_poured_from_bottle",
                                  "value": str(bp["bouteille_precompilee"]).lower()})
        components.append(comp_obj)

    # Dédupliquer les composants par bom-ref (cas des paquets PyPI multi-plateformes présents deux fois dans le verrou)
    dedup: Dict[str, Dict[str, Any]] = {}
    for comp in components:
        ref = comp["bom-ref"]
        if ref not in dedup:
            dedup[ref] = comp
    final_components = list(dedup.values())
    dep_list = [{"ref": k, "dependsOn": sorted(set(v))} for k, v in deps.items()]

    return {
        "bomFormat": "CycloneDX",
        "specVersion": CYCLONEDX_SPEC,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": now_iso(),
            "tools": [{"vendor": "kit-montage-video", "name": "video-kit sbom", "version": __version__}],
            "component": {
                "bom-ref": root_ref,
                "type": "application",
                "name": "kit-montage-video",
                "version": __version__,
                "licenses": [{"license": {"id": "MIT"}}],
                "properties": [
                    {"name": "video-kit:profile", "value": profile},
                    {"name": "video-kit:provenance_checked", "value": str(bool(prov["disponible"])).lower()},
                ],
            },
        },
        "components": final_components,
        "dependencies": dep_list,
    }


def _prop(comp: Dict[str, Any], name: str) -> Optional[str]:
    for p in comp.get("properties") or []:
        if p.get("name") == name:
            return p.get("value")
    return None


def verify_sbom(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Vérifie la structure CycloneDX 1.5 et produit un audit des licences, empreintes et versions flottantes."""
    errors: List[str] = []
    warnings: List[str] = []

    if doc.get("bomFormat") != "CycloneDX":
        errors.append(f"bomFormat invalide : {doc.get('bomFormat')!r} (CycloneDX attendu)")
    if doc.get("specVersion") != CYCLONEDX_SPEC:
        errors.append(f"specVersion inattendue : {doc.get('specVersion')!r} ({CYCLONEDX_SPEC} attendu)")
    if not str(doc.get("serialNumber", "")).startswith("urn:uuid:"):
        errors.append("serialNumber : préfixe urn:uuid: attendu")
    comps = doc.get("components")
    if not isinstance(comps, list) or not comps:
        errors.append("aucun composant dans le SBOM")
        return {"ok": False, "erreurs": errors, "alertes": warnings, "resume": {}}

    seen = set()
    by_kind: Dict[str, int] = {}
    hashed = 0
    missing_licenses: List[str] = []
    attention_licenses: List[str] = []
    unpinned_system: List[str] = []

    for c in comps:
        ref = c.get("bom-ref")
        if not ref:
            errors.append(f"composant sans bom-ref : {c.get('name')}")
            continue
        if ref in seen:
            errors.append(f"bom-ref en double : {ref}")
        seen.add(ref)
        ver = str(c.get("version") or "")
        if "latest" in ver.lower():
            errors.append(f"version flottante interdite : {ref} ({ver})")
        purl = str(c.get("purl") or "")
        if purl and not purl.startswith("pkg:"):
            errors.append(f"purl invalide : {purl}")
        for h in c.get("hashes") or []:
            if h.get("alg") == "SHA-256" and not re.fullmatch(r"[0-9a-f]{64}", str(h.get("content", ""))):
                errors.append(f"SHA-256 invalide pour {ref} : {h.get('content')}")
        if c.get("hashes"):
            hashed += 1
        kind = _prop(c, "video-kit:kind") or c.get("type", "autre")
        by_kind[kind] = by_kind.get(kind, 0) + 1
        lstatus = _prop(c, "video-kit:license_status")
        if lstatus == "manquante":
            missing_licenses.append(c["name"])
        elif lstatus == "attention":
            attention_licenses.append(c["name"])
        if _prop(c, "video-kit:pinned") == "system-package-manager":
            unpinned_system.append(c["name"])

    root_ref = ((doc.get("metadata") or {}).get("component") or {}).get("bom-ref")
    known_refs = seen | ({root_ref} if root_ref else set())
    for d in doc.get("dependencies") or []:
        if d.get("ref") not in known_refs:
            errors.append(f"dépendance vers une référence inconnue : {d.get('ref')}")
        for target in d.get("dependsOn") or []:
            if target not in known_refs:
                errors.append(f"dependsOn inconnu : {target}")

    if missing_licenses:
        warnings.append("licence non déclarée ou à définir : " + ", ".join(sorted(missing_licenses)))
    if attention_licenses:
        warnings.append("licences à vérifier avant usage commercial (Remotion, GPL, OpenRAIL-M, propriétaire) : "
                        + ", ".join(sorted(attention_licenses)))
    if unpinned_system:
        warnings.append(f"{len(unpinned_system)} paquet(s) système non épinglables exactement (Homebrew/apt/winget)")

    return {
        "ok": not errors,
        "erreurs": errors,
        "alertes": warnings,
        "resume": {
            "total_composants": len(comps),
            "avec_sha256": hashed,
            "par_type": by_kind,
            "licences_manquantes": sorted(missing_licenses),
            "licences_attention": sorted(attention_licenses),
            "paquets_systeme_non_epingles": sorted(unpinned_system),
        },
    }
