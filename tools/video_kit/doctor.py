"""Diagnostic (`doctor`) et état (`status`)."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import (SKILLS_SRC, Paths, Platform, State, applies_to, is_required, load_components, resolve_profile, run,
                   sha256_file, tree_hash, trusted_which)
from .registry import installed_duplicates


def _version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def doctor(paths: Optional[Paths] = None, integrity: bool = False, profile: Optional[str] = None) -> Dict[str, Any]:
    paths = paths or Paths()
    plat = Platform()
    state = State(paths)
    manifest = load_components()
    prof = profile or state.data.get("profile") or "complet"
    comps = resolve_profile(manifest, prof)
    checks: List[Dict[str, Any]] = []

    def add(name: str, level: str, ok: bool, detail: str, fix: str = "") -> None:
        checks.append({"check": name, "level": level, "ok": ok, "detail": detail, "fix": fix})

    # -- plateforme
    if plat.is_intel_mac:
        add("plateforme", "alerte", False, "Mac Intel : pas de binaires Homebrew précompilés (compilation longue)",
            "voir docs/INSTALLATION.md § Mac Intel")
    if plat.pm == "none":
        add("gestionnaire de paquets", "alerte", False, f"aucun gestionnaire détecté pour {plat.os}",
            "installer Homebrew (macOS/Linux) ou winget (Windows)")
    free = shutil.disk_usage(paths.home).free / 1e9
    add("espace disque", "alerte", free > 10, f"{free:.0f} Go libres dans {paths.home}", "libérer de l'espace (≥ 10 Go)")

    # -- composants
    for cid in comps:
        c = manifest["components"][cid]
        if not applies_to(c, plat):
            continue
        level = "critique" if is_required(c, plat) else "alerte"
        kind = c["kind"]
        if kind in ("package", "cask", "claude-cli"):
            chk = c.get("check", {})
            present, version = False, ""
            if "path" in chk:
                present = Path(paths.expand(chk["path"], plat)).exists()
            if not present and "app" in chk and plat.os == "darwin":
                present = any((Path(b) / chk["app"]).exists() for b in ("/Applications", str(paths.home / "Applications")))
            if not present and "cmd" in chk and trusted_which(chk["cmd"][0]):
                rc, out = run(chk["cmd"], timeout=60)
                present = rc == 0 or (chk["cmd"][-1] == "--help" and rc in (0, 1))
                m = re.search(chk.get("regex", r"$^"), out)
                version = m.group(1) if m else ""
            ok = present
            detail = ("présent" + (f" ({version})" if version else "")) if present else "absent"
            if present and version and c.get("min") and _version_tuple(version) < _version_tuple(c["min"]):
                ok, detail = False, f"version {version} < minimum {c['min']}"
            add(cid, level, ok, detail, "video-kit install" if not ok else "")
        elif kind == "download":
            dest = Path(paths.expand(c["dest"], plat))
            if not dest.exists():
                add(cid, level, False, "absent", "video-kit install")
                continue
            size_ok = dest.stat().st_size == c.get("size", dest.stat().st_size)
            if integrity:
                ok = size_ok and sha256_file(dest) == c["sha256"]
                add(cid, level, ok, "SHA-256 vérifiée" if ok else "EMPREINTE INVALIDE (fichier corrompu ou modifié)",
                    "" if ok else "video-kit install (le fichier sera mis de côté et re-téléchargé)")
            else:
                add(cid, level, size_ok, "présent, taille conforme (--integrite pour vérifier le SHA-256)" if size_ok
                    else "taille inattendue", "" if size_ok else "video-kit install")
        elif kind == "venv":
            dest = Path(paths.expand(c["dest"], plat))
            marker = dest / "video-kit-lock.sha256"
            from .core import KIT_ROOT
            want = sha256_file(KIT_ROOT / c["lock"])
            ok = marker.exists() and marker.read_text(encoding="utf-8").strip() == want
            add(cid, level, ok, "conforme au verrou" if ok else ("absent" if not dest.exists() else "différent du verrou"),
                "" if ok else "video-kit install")
        elif kind == "skills":
            for name in c["skills"]:
                dst = paths.skills / name
                if not dst.exists():
                    add(f"skill {name}", level, False, "non installée", "video-kit install")
                    continue
                same = tree_hash(dst) == tree_hash(SKILLS_SRC / name)
                add(f"skill {name}", "info", True, "identique au kit" if same else
                    "différente du kit (modifiée ou mise à jour par un autre outil)")
        elif kind == "mcp":
            claude = trusted_which("claude")
            if not claude:
                add(cid, "alerte", False, "Claude Code introuvable dans le PATH : vérification impossible")
                continue
            rc, out = run([claude, "mcp", "get", c["name"]], timeout=60)
            add(cid, level, rc == 0, "déclaré" if rc == 0 else "non déclaré", "video-kit install")
        elif kind == "claude-md":
            from .installer import MD_BEGIN
            target = Path(paths.expand(c["path"], plat))
            ok = target.exists() and MD_BEGIN in target.read_text(encoding="utf-8", errors="replace")
            add(cid, level, ok, f"règles du kit présentes dans {target}" if ok else "règles du kit absentes du CLAUDE.md global",
                "video-kit install --composants claude-rules")
        elif kind == "shell-profile" and plat.os != "win32":
            from .installer import BLOCK_BEGIN, _shell_rc
            rc_file = _shell_rc(paths.home)
            ok = rc_file.exists() and BLOCK_BEGIN in rc_file.read_text(encoding="utf-8", errors="replace")
            add(cid, level, ok, str(rc_file) if ok else "bloc absent", "video-kit install")

    # -- doublons de skills (ex. anciennes copies *.bak.* laissées par l'ancien install.sh)
    dups = installed_duplicates(paths.skills)
    add("skills en double", "alerte", not dups,
        "aucune" if not dups else "; ".join(f"{k} : {', '.join(v)}" for k, v in dups.items()),
        "video-kit install (sort les copies *.bak.* du dossier des skills, sans rien supprimer)")

    # -- skills retirées par l'amont encore installées (doublons du contenu repris ailleurs)
    retired = [n for n in manifest.get("retired_skills", {}) if (paths.skills / n).is_dir()]
    add("skills retirées par l'amont", "alerte", not retired,
        "aucune" if not retired else ", ".join(f"{n} (→ {manifest['retired_skills'][n]['replaced_by']})" for n in retired),
        "video-kit install (les met de côté si elles sont intactes ; --force si modifiées)")

    # -- version du CLI HyperFrames lancée par les skills
    hf = manifest["components"].get("npm-hyperframes")
    if hf:
        want = hf["spec"].rpartition("@")[2]
        have = os.environ.get("HYPERFRAMES_STANDALONE_CLI_VERSION")
        add("CLI HyperFrames épinglé pour les skills", "alerte", have == want,
            f"{have} dans ce terminal" if have else "non épinglé dans ce terminal : les skills lanceraient la dernière version publiée",
            "" if have == want else "video-kit install --composants shell-profile, puis ouvrir un nouveau terminal")

    # -- télémétrie
    tele_env = os.environ.get("HYPERFRAMES_NO_TELEMETRY") == "1" or os.environ.get("DO_NOT_TRACK") == "1"
    cfg = paths.home / ".hyperframes" / "config.json"
    tele_cfg = None
    try:
        tele_cfg = json.loads(cfg.read_text(encoding="utf-8")).get("telemetryEnabled") if cfg.exists() else None
    except (ValueError, OSError):
        pass
    add("télémétrie HyperFrames/media-use", "info", True,
        ("désactivée dans ce terminal" if tele_env else "variable absente dans ce terminal") +
        ("; désactivée de façon persistante" if tele_cfg is False else
         "; configuration persistante : " + ("active" if tele_cfg else "pas encore créée")))
    rem_tele = os.environ.get("REMOTION_DISABLE_TELEMETRY") == "1"
    add("télémétrie Remotion", "info", True,
        "désactivée dans ce terminal (REMOTION_DISABLE_TELEMETRY=1)" if rem_tele
        else "variable REMOTION_DISABLE_TELEMETRY absente dans ce terminal")

    critical = [c for c in checks if not c["ok"] and c["level"] == "critique"]
    warn = [c for c in checks if not c["ok"] and c["level"] == "alerte"]
    return {"profile": prof, "platform": plat.describe(), "checks": checks,
            "exit_code": 2 if critical else (1 if warn else 0),
            "verdict": "PROBLÈMES BLOQUANTS" if critical else ("À SURVEILLER" if warn else "TOUT EST EN ORDRE")}


def print_doctor(rep: Dict[str, Any]) -> None:
    p = rep["platform"]
    print(f"Diagnostic — profil « {rep['profile']} » — {p['os']}/{p['arch']} — {p['ram_gb']} Go RAM — {p['gpu']}")
    for c in rep["checks"]:
        sym = "✓" if c["ok"] else ("✗" if c["level"] == "critique" else "⚠")
        print(f"  {sym} {c['check']} : {c['detail']}" + (f"  → {c['fix']}" if c["fix"] and not c["ok"] else ""))
    print(f"Verdict : {rep['verdict']}")


def status(paths: Optional[Paths] = None) -> Dict[str, Any]:
    paths = paths or Paths()
    st = State(paths).data
    txs = st.get("transactions", [])
    return {"profile": st.get("profile"), "installed_at": st.get("installed_at"),
            "skills": sorted(st.get("skills", {})), "components": st.get("components", {}),
            "last_transactions": [{k: t.get(k) for k in ("id", "kind", "started", "result", "reverted")}
                                  for t in txs[-5:]]}
