"""Installation, mise à jour, désinstallation et retour arrière.

Principes :
- idempotent : un composant déjà conforme n'est pas retouché ;
- non destructif : tout ce qui est remplacé est d'abord déplacé dans ~/.claude/video-kit/backups/<transaction>/,
  hors de ~/.claude/skills (une sauvegarde dans ce dossier serait chargée par Claude comme une skill en double) ;
- vérifiable : chaque composant est contrôlé après installation ;
- réversible : chaque action est journalisée dans state.json et peut être annulée (`video-kit rollback`) ;
- honnête : le code de sortie est non nul si un composant obligatoire a échoué.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import (KIT_ROOT, MANIFEST_DIR, SKILLS_SRC, Paths, Platform, State, applies_to, copytree_clean,
                   is_required, load_components, load_json, now_iso, resolve_profile, run, say, sha256_file, step,
                   tree_hash, trusted_which)
from .download import IntegrityError, verified_download

BLOCK_BEGIN = "# >>> kit-montage-video >>>"
BLOCK_END = "# <<< kit-montage-video <<<"
MD_BEGIN = "<!-- >>> kit-montage-video >>> -->"
MD_END = "<!-- <<< kit-montage-video <<< -->"
LEGACY_LINE = re.compile(r"^export PATH=.*# ffmpeg-full \(kit montage vidéo\)\s*$")
LEGACY_BACKUP = re.compile(r"^(?P<name>.+)\.bak\.\d+$")

OK, PRESENT, SKIPPED, MANUAL, FAILED, PENDING = "installé", "déjà présent", "ignoré", "action manuelle", "ÉCHEC", "en attente"


class Options:
    def __init__(self, profile: str = "complet", dry_run: bool = False, force: bool = False,
                 telemetry: bool = False, allow_sudo: bool = False, only: Optional[List[str]] = None,
                 open_folder: bool = True, manifest: Optional[Path] = None):
        self.profile = profile
        self.dry_run = dry_run
        self.force = force
        self.telemetry = telemetry
        self.allow_sudo = allow_sudo
        self.only = only
        self.open_folder = open_folder
        self.manifest = manifest


class Installer:
    def __init__(self, opts: Options, paths: Optional[Paths] = None, plat: Optional[Platform] = None):
        self.opts = opts
        self.paths = paths or Paths()
        self.plat = plat or Platform()
        self.manifest = load_components(opts.manifest)
        self.state = State(self.paths)
        self.results: Dict[str, Dict[str, str]] = {}
        self.tx: Optional[Dict[str, Any]] = None

    # ------------------------------------------------------------------ plan
    def plan(self) -> List[str]:
        if self.opts.only:
            unknown = [c for c in self.opts.only if c not in self.manifest["components"]]
            if unknown:
                raise KeyError(f"composant(s) inconnu(s) : {', '.join(unknown)}")
            return list(self.opts.only)
        return resolve_profile(self.manifest, self.opts.profile)

    def _result(self, cid: str, status: str, detail: str = "") -> None:
        self.results[cid] = {"status": status, "detail": detail}
        kind = {OK: "ok", PRESENT: "ok", SKIPPED: "skip", MANUAL: "warn", FAILED: "fail", PENDING: "warn"}[status]
        say(kind, f"{cid} : {status}{' — ' + detail if detail else ''}")

    # ------------------------------------------------------------------ exécution
    def run(self) -> int:
        comps = self.plan()
        step(f"Profil « {self.opts.profile if not self.opts.only else 'personnalisé'} » "
             f"— {len(comps)} composants — {self.plat.os}/{self.plat.arch} — gestionnaire : {self.plat.pm}")
        if self.plat.is_intel_mac:
            say("warn", "Mac Intel : Homebrew ne publie plus de binaires précompilés pour Intel (vérifié le 2026-12-08) ; "
                        "ffmpeg, yt-dlp et whisper-cpp seront compilés depuis les sources (long). Voir docs/INSTALLATION.md.")
        if self.opts.dry_run:
            for cid in comps:
                c = self.manifest["components"][cid]
                note = "" if applies_to(c, self.plat) else " (ignoré sur cette plateforme)"
                say("info", f"{cid} [{c['kind']}]{' obligatoire' if is_required(c, self.plat) else ''}{note}")
            say("info", "simulation : rien n'a été modifié")
            return 0

        self.tx = self.state.begin("install", profile=self.opts.profile, components=comps)
        self.state.data["kit_root"] = str(KIT_ROOT)  # permet à a-publier de lancer le contrôle qualité
        try:
            self._move_legacy_backups()
            self._retire_skills()
            for cid in comps:
                comp = self.manifest["components"][cid]
                if not applies_to(comp, self.plat):
                    self._result(cid, SKIPPED, f"non applicable à {self.plat.os}")
                    continue
                handler = getattr(self, "_do_" + comp["kind"].replace("-", "_"))
                try:
                    handler(cid, comp)
                except Exception as exc:  # un composant ne doit pas interrompre les autres
                    self._result(cid, FAILED, f"{type(exc).__name__}: {exc}")
            self._post_install(comps)
        except KeyboardInterrupt:
            self.state.finish(self.tx, "interrompu")
            say("fail", f"interrompu : `video-kit rollback` annule les actions déjà faites ({self.tx['id']})")
            return 130
        return self._summary(comps)

    def _summary(self, comps: List[str]) -> int:
        required_failed = [c for c in comps if self.results.get(c, {}).get("status") == FAILED
                           and is_required(self.manifest["components"][c], self.plat)]
        optional_failed = [c for c in comps if self.results.get(c, {}).get("status") == FAILED
                           and c not in required_failed]
        manual = [c for c in comps if self.results.get(c, {}).get("status") in (MANUAL, PENDING)]
        result = "échec" if required_failed else ("partiel" if optional_failed or manual else "succès")
        assert self.tx is not None
        self.tx["results"] = self.results
        self.state.finish(self.tx, result)
        if result != "échec":
            self.state.data["profile"] = self.opts.profile if not self.opts.only else self.state.data.get("profile")
            self.state.data["installed_at"] = now_iso()
            self.state.save()
        step("Bilan")
        if required_failed:
            say("fail", "INSTALLATION INCOMPLÈTE — composants obligatoires en échec : " + ", ".join(required_failed))
        if optional_failed:
            say("warn", "composants optionnels en échec : " + ", ".join(optional_failed))
        if manual:
            say("warn", "à terminer à la main : " + ", ".join(manual))
        if result == "succès":
            say("ok", "installation terminée et vérifiée")
        say("info", f"transaction {self.tx['id']} — annuler : video-kit rollback · diagnostic : video-kit doctor")
        return 2 if required_failed else (1 if optional_failed else 0)

    # ------------------------------------------------------------------ paquets système
    def _do_package(self, cid: str, comp: Dict[str, Any]) -> None:
        if self._check(comp):
            self._result(cid, PRESENT, self._version(comp))
            self.state.data["components"].setdefault(cid, {"installed_by_kit": False})
            return
        pkgs = comp.get("packages", {})
        pm = self.plat.pm
        name = pkgs.get(pm)
        if pm == "none" or not name:
            self._result(cid, FAILED if is_required(comp, self.plat) else MANUAL,
                         f"aucun paquet pour le gestionnaire « {pm} » : voir docs/INSTALLATION.md")
            return
        if pm in ("apt", "dnf"):
            cmd = ["sudo", pm if pm == "dnf" else "apt-get", "install", "-y", name]
            if not self.opts.allow_sudo:
                self._result(cid, MANUAL, "installation privilégiée non autorisée : lancer `" + " ".join(cmd) +
                             "` ou relancer avec --autoriser-sudo")
                return
        elif pm == "brew":
            assert self.plat.brew
            cmd = [self.plat.brew, "install", name]
        elif pm == "winget":
            cmd = ["winget", "install", "--id", name, "-e", "--silent",
                   "--accept-package-agreements", "--accept-source-agreements"]
        else:
            self._result(cid, FAILED, f"gestionnaire inconnu {pm}")
            return
        rc, out = run(cmd, timeout=3600)
        if rc != 0 or not self._check(comp):
            self._result(cid, FAILED, _tail(out) or f"code {rc}")
            return
        self.state.data["components"][cid] = {"installed_by_kit": True, "package": name, "pm": pm,
                                             "at": now_iso()}
        assert self.tx is not None
        self.state.record(self.tx, type="package", component=cid, pm=pm, name=name)
        self._result(cid, OK, self._version(comp))

    def _do_cask(self, cid: str, comp: Dict[str, Any]) -> None:
        if self._check(comp):
            self._result(cid, PRESENT)
            return
        pkgs = comp.get("packages", {})
        if self.plat.pm == "brew" and pkgs.get("brew_cask"):
            assert self.plat.brew
            rc, out = run([self.plat.brew, "install", "--cask", pkgs["brew_cask"]], timeout=3600)
        elif self.plat.pm == "winget" and pkgs.get("winget"):
            rc, out = run(["winget", "install", "--id", pkgs["winget"], "-e", "--silent",
                           "--accept-package-agreements", "--accept-source-agreements"], timeout=3600)
        else:
            self._result(cid, MANUAL, "application à installer depuis le site officiel")
            return
        if rc != 0:
            self._result(cid, FAILED, _tail(out))
            return
        assert self.tx is not None
        self.state.record(self.tx, type="package", component=cid, pm=self.plat.pm, name=pkgs.get("brew_cask") or pkgs.get("winget"), cask=True)
        self._result(cid, OK)

    def _check(self, comp: Dict[str, Any]) -> bool:
        chk = comp.get("check", {})
        if "path" in chk:
            return Path(self.paths.expand(chk["path"], self.plat)).exists()
        if "app" in chk and self.plat.os == "darwin":
            if any((Path(base) / chk["app"]).exists() for base in ("/Applications", str(self.paths.home / "Applications"))):
                return True
        if "cmd" in chk:
            exe = trusted_which(chk["cmd"][0])
            if not exe:
                return False
            rc, _ = run(chk["cmd"], timeout=60)
            return rc in (0, 1) if chk["cmd"][-1] == "--help" else rc == 0
        return False

    def _version(self, comp: Dict[str, Any]) -> str:
        chk = comp.get("check", {})
        if "cmd" not in chk or "regex" not in chk:
            return ""
        _, out = run(chk["cmd"], timeout=60)
        m = re.search(chk["regex"], out)
        return f"version {m.group(1)}" if m else ""

    # ------------------------------------------------------------------ Claude Code
    def _do_claude_cli(self, cid: str, comp: Dict[str, Any]) -> None:
        if self._check(comp):
            self._result(cid, PRESENT)
            return
        if trusted_which("npm"):
            rc, out = run(["npm", "install", "-g", "@anthropic-ai/claude-code"], timeout=900)
            if rc == 0 and trusted_which("claude"):
                assert self.tx is not None
                self.state.record(self.tx, type="npm-global", name="@anthropic-ai/claude-code")
                self._result(cid, OK)
                return
            self._result(cid, MANUAL, "npm install -g @anthropic-ai/claude-code a échoué : " + _tail(out))
            return
        self._result(cid, MANUAL, "installer Claude Code : https://claude.com/claude-code")

    # ------------------------------------------------------------------ téléchargements
    def _do_download(self, cid: str, comp: Dict[str, Any]) -> None:
        dest = Path(self.paths.expand(comp["dest"], self.plat))
        known = self.state.data["components"].get(cid, {})
        if dest.exists():
            stat = dest.stat()
            if known.get("verified_mtime") == stat.st_mtime and known.get("sha256") == comp["sha256"]:
                self._result(cid, PRESENT, "empreinte déjà vérifiée")
                return
            if stat.st_size == comp.get("size", stat.st_size) and sha256_file(dest) == comp["sha256"]:
                self.state.data["components"][cid] = {"sha256": comp["sha256"], "verified_mtime": stat.st_mtime,
                                                     "installed_by_kit": known.get("installed_by_kit", False)}
                self._result(cid, PRESENT, "empreinte SHA-256 vérifiée")
                return
            assert self.tx is not None
            bak = self.state.backup_dir(self.tx) / "models" / dest.name
            bak.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dest), str(bak))
            self.state.record(self.tx, type="file", path=str(dest), backup=str(bak))
            say("warn", f"{dest.name} présent mais différent de la version attendue : mis de côté ({bak})")
        tmpdir = self.paths.new_tmpdir("dl-")
        try:
            verified_download(comp["url"], dest, comp["sha256"], comp.get("size"), tmp_dir=tmpdir)
        except (IntegrityError, ConnectionError, ValueError, OSError) as exc:
            self._result(cid, FAILED, str(exc))
            return
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        assert self.tx is not None
        if not any(a.get("path") == str(dest) for a in self.tx["actions"]):
            self.state.record(self.tx, type="file", path=str(dest), backup=None)
        self.state.data["components"][cid] = {"sha256": comp["sha256"], "verified_mtime": dest.stat().st_mtime,
                                             "installed_by_kit": True}
        self._result(cid, OK, f"SHA-256 vérifiée ({dest.stat().st_size // 1_000_000} Mo)")

    # ------------------------------------------------------------------ venv Python
    def _do_venv(self, cid: str, comp: Dict[str, Any]) -> None:
        dest = Path(self.paths.expand(comp["dest"], self.plat))
        lock = KIT_ROOT / comp["lock"]
        lock_hash = sha256_file(lock)
        marker = dest / "video-kit-lock.sha256"
        if marker.exists() and marker.read_text(encoding="utf-8").strip() == lock_hash and _venv_python(dest).exists():
            self._result(cid, PRESENT, "conforme au verrou")
            return
        uv = trusted_which("uv")
        if not uv:
            self._result(cid, FAILED, "uv introuvable (composant « uv » requis)")
            return
        assert self.tx is not None
        backup = None
        if dest.exists():
            backup = self.state.backup_dir(self.tx) / dest.name
            shutil.move(str(dest), str(backup))  # remis en place tel quel en cas d'échec ou de rollback
        # --python-preference managed : évite un Python système cassé (cas observé : python@3.13 Homebrew
        # dont platform.mac_ver() est vide) ; uv télécharge alors un Python autonome.
        rc, out = run([uv, "venv", "--python", comp.get("python", "3.13"), "--python-preference", "managed", str(dest)],
                      timeout=900)
        if rc == 0:
            rc, out = run([uv, "pip", "install", "--python", str(_venv_python(dest)), "--require-hashes", "-r", str(lock)],
                          timeout=3600)
        if rc != 0:
            shutil.rmtree(dest, ignore_errors=True)
            if backup:
                shutil.move(str(backup), str(dest))
            self._result(cid, FAILED, _tail(out))
            return
        marker.write_text(lock_hash + "\n", encoding="utf-8")
        self.state.record(self.tx, type="dir", path=str(dest), backup=str(backup) if backup else None)
        self.state.data["components"][cid] = {"lock_sha256": lock_hash, "installed_by_kit": True}
        self._result(cid, OK, f"{dest} (activer : source {dest}/bin/activate)")

    # ------------------------------------------------------------------ npm (cache npx)
    def _do_npm(self, cid: str, comp: Dict[str, Any]) -> None:
        if not trusted_which("npx"):
            self._result(cid, FAILED, "npx introuvable (Node.js requis)")
            return
        env = {"HYPERFRAMES_SKIP_SKILLS": "1"}  # ne pas laisser le CLI remplacer les skills épinglées
        if not self.opts.telemetry:
            env["HYPERFRAMES_NO_TELEMETRY"] = "1"
        rc, out = run(["npx", "-y", comp["spec"], "--version"], timeout=900, env=env)
        if rc != 0:
            self._result(cid, MANUAL, f"{comp['spec']} sera téléchargé au premier usage ({_tail(out)})")
            return
        self.state.data["components"][cid] = {"spec": comp["spec"]}
        detail = f"{comp['spec']} en cache ({out.strip().splitlines()[-1] if out.strip() else ''})"
        if comp.get("telemetry_disable") and not self.opts.telemetry:
            detail += " ; " + self._disable_cli_telemetry(comp)
        self._result(cid, OK, detail)

    def _disable_cli_telemetry(self, comp: Dict[str, Any]) -> str:
        """Désactive la télémétrie de façon persistante (en plus de la variable d'environnement, absente quand
        Claude Code est lancé hors d'un terminal). Le fichier de configuration est sauvegardé : rollback le rétablit."""
        cfg = Path(self.paths.expand(comp["telemetry_disable"]["config"], self.plat))
        try:
            if cfg.exists() and load_json(cfg).get("telemetryEnabled") is False:
                return "télémétrie déjà désactivée"
        except (ValueError, OSError):
            pass
        assert self.tx is not None
        backup = None
        if cfg.exists():
            backup = self.state.backup_dir(self.tx) / "hyperframes-config.json"
            shutil.copy2(cfg, backup)
        env = {"HOME": str(self.paths.home), "USERPROFILE": str(self.paths.home), "HYPERFRAMES_SKIP_SKILLS": "1"}
        rc, out = run(["npx", "-y", comp["spec"]] + comp["telemetry_disable"]["args"], timeout=300, env=env)
        try:
            ok = rc == 0 and load_json(cfg).get("telemetryEnabled") is False
        except (ValueError, OSError):
            ok = False
        if not ok:
            return "télémétrie NON désactivée de façon persistante (" + (_tail(out) or f"code {rc}") + ")"
        self.state.record(self.tx, type="rcfile" if backup else "file", path=str(cfg),
                          backup=str(backup) if backup else None)
        return f"télémétrie désactivée ({cfg})"

    # ------------------------------------------------------------------ MCP
    def _do_mcp(self, cid: str, comp: Dict[str, Any]) -> None:
        claude = trusted_which("claude")
        name = comp["name"]
        if not claude:
            self._result(cid, PENDING, "Claude Code absent : relancer `video-kit install` une fois installé")
            return
        rc, _ = run([claude, "mcp", "get", name], timeout=60)
        if rc == 0:
            self._result(cid, PRESENT, "déjà déclaré (vérifier la version : claude mcp get " + name + ")")
            return
        rc, out = run([claude, "mcp", "add", "--scope", "user", name, "--"] + comp["command"], timeout=120)
        rc2, _ = run([claude, "mcp", "get", name], timeout=60)
        if rc != 0 or rc2 != 0:
            self._result(cid, FAILED, _tail(out) or "déclaration non vérifiée")
            return
        assert self.tx is not None
        self.state.record(self.tx, type="mcp", name=name)
        self._result(cid, OK, "déclaré et vérifié (claude mcp get)")

    # ------------------------------------------------------------------ skills
    def _do_skills(self, cid: str, comp: Dict[str, Any]) -> None:
        assert self.tx is not None
        self.paths.skills.mkdir(parents=True, exist_ok=True)
        done, kept, same = [], [], []
        for name in comp["skills"]:
            src = SKILLS_SRC / name
            if not src.is_dir():
                raise FileNotFoundError(f"skill absente du kit : {src}")
            dst = self.paths.skills / name
            src_hash = tree_hash(src)
            dst_hash = tree_hash(dst)
            known = self._known_hashes(name)
            if dst_hash == src_hash:
                same.append(name)
                self.state.data["skills"][name] = {"hash": src_hash, "at": now_iso()}
                continue
            if dst.exists() and dst_hash not in known and not self.opts.force:
                # Modifiée par l'utilisateur ou mise à jour par un autre outil (ex. `npx hyperframes skills update`) :
                # on ne rétrograde pas en silence.
                kept.append(name)
                continue
            backup = None
            if dst.exists():
                backup = self.state.backup_dir(self.tx) / "skills" / name
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(backup))
            staging = self.paths.new_tmpdir(f"skill-{name}-") / name
            copytree_clean(src, staging)
            shutil.move(str(staging), str(dst))
            shutil.rmtree(staging.parent, ignore_errors=True)
            if tree_hash(dst) != src_hash:
                raise IOError(f"copie de {name} incomplète")
            self.state.record(self.tx, type="skill", name=name, path=str(dst), backup=str(backup) if backup else None)
            self.state.data["skills"][name] = {"hash": src_hash, "at": now_iso()}
            done.append(name)
        detail = []
        if done:
            detail.append("installées : " + ", ".join(done))
        if same:
            detail.append(f"{len(same)} déjà à jour")
        if kept:
            detail.append("CONSERVÉES car modifiées hors du kit : " + ", ".join(kept) + " (--force pour remplacer, avec sauvegarde)")
        status = OK if done else PRESENT
        self._result(cid, status, " ; ".join(detail))
        if kept:
            say("warn", "pour comparer : video-kit doctor")

    def _known_hashes(self, name: str) -> set:
        """Empreintes qu'une copie installée par le kit peut avoir : celle notée dans state.json et celles de
        toutes les versions publiées du kit (manifests/skills-history.json, cas de l'ancien install.sh sans état).
        Une copie dont l'empreinte n'est pas dans cet ensemble a été modifiée hors du kit : on ne la touche pas."""
        known = set()
        h = self.state.data["skills"].get(name, {}).get("hash")
        if h:
            known.add(h)
        hist_file = MANIFEST_DIR / "skills-history.json"
        if hist_file.exists():
            known.update(e["hash"] for e in load_json(hist_file)["skills"].get(name, []))
        return known

    def _retire_skills(self) -> None:
        """Skills que le kit ne publie plus (ex. HyperFrames a fusionné hyperframes-core… dans hyperframes) :
        une copie intacte est déplacée dans les sauvegardes de la transaction (annulable) ; une copie modifiée
        par l'utilisateur est conservée, avec un avertissement."""
        retired = self.manifest.get("retired_skills", {})
        if not retired or not self.paths.skills.is_dir():
            return
        assert self.tx is not None
        moved, kept = [], []
        for name, info in retired.items():
            dst = self.paths.skills / name
            if not dst.is_dir():
                continue
            if tree_hash(dst) not in self._known_hashes(name) and not self.opts.force:
                kept.append(name)
                continue
            target = self.state.backup_dir(self.tx) / "skills-retirees" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst), str(target))
            self.state.record(self.tx, type="moved", path=str(dst), backup=str(target))
            self.state.data["skills"].pop(name, None)
            moved.append(f"{name} (→ {info['replaced_by']})")
        if moved:
            step("Skills retirées par l'amont")
            say("ok", "mises de côté (annulable : video-kit rollback) : " + ", ".join(moved))
        if kept:
            say("warn", "skills retirées mais CONSERVÉES car modifiées hors du kit : " + ", ".join(kept) +
                " (elles peuvent faire doublon ; --force pour les mettre de côté)")

    def _move_legacy_backups(self) -> None:
        """L'ancien install.sh laissait des copies <skill>.bak.<horodatage> DANS ~/.claude/skills :
        Claude Code les charge comme des skills en double. On les déplace hors du dossier (sans rien supprimer)."""
        if not self.paths.skills.is_dir():
            return
        legacy = [p for p in self.paths.skills.iterdir() if p.is_dir() and LEGACY_BACKUP.match(p.name)]
        if not legacy:
            return
        assert self.tx is not None
        dest_root = self.state.backup_dir(self.tx) / "anciennes-sauvegardes"
        dest_root.mkdir(parents=True, exist_ok=True)
        for p in legacy:
            target = dest_root / p.name
            shutil.move(str(p), str(target))
            self.state.record(self.tx, type="moved", path=str(p), backup=str(target))
        say("warn", f"{len(legacy)} ancienne(s) sauvegarde(s) *.bak.* sortie(s) de ~/.claude/skills (doublons) → {dest_root}")

    # ------------------------------------------------------------------ profil shell
    def _do_shell_profile(self, cid: str, comp: Dict[str, Any]) -> None:
        if self.plat.os == "win32":
            self._result(cid, SKIPPED, "Windows : pas de fichier de profil modifié (voir docs/INSTALLATION.md)")
            return
        rc_file = _shell_rc(self.paths.home)
        lines = []
        ffull = self.manifest["components"].get("ffmpeg-full", {})
        if self.plat.os == "darwin" and ffull.get("path_prepend"):
            p = self.paths.expand(ffull["path_prepend"], self.plat)
            lines.append(f'[ -d "{p}" ] && export PATH="{p}:$PATH"  # ffmpeg-full : sous-titres incrustés, drawtext')
        for k, v in comp.get("pin_exports", {}).items():
            lines.append(f"export {k}={self._pin_value(v)}  # version épinglée par le kit (manifests/components.json)")
        if not self.opts.telemetry:
            for k, v in comp.get("exports", {}).items():
                lines.append(f"export {k}={v}  # télémétrie désactivée par le kit (video-kit install --telemetrie pour la garder)")
        block = "\n".join([BLOCK_BEGIN, *lines, BLOCK_END])
        original = rc_file.read_text(encoding="utf-8") if rc_file.exists() else ""
        stripped = _remove_block(original)
        stripped = "\n".join(l for l in stripped.split("\n") if not LEGACY_LINE.match(l))
        new = (stripped.rstrip("\n") + "\n\n" if stripped.strip() else "") + block + "\n"
        if new == original:
            self._result(cid, PRESENT, str(rc_file))
            return
        assert self.tx is not None
        backup = None
        if rc_file.exists():
            backup = self.state.backup_dir(self.tx) / ("rc-" + rc_file.name)
            shutil.copy2(rc_file, backup)
        tmp = rc_file.with_name(rc_file.name + ".video-kit.tmp")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, rc_file)
        self.state.record(self.tx, type="rcfile", path=str(rc_file), backup=str(backup) if backup else None)
        self._result(cid, OK, f"{rc_file} (ouvrir un nouveau terminal pour l'appliquer)")

    # ------------------------------------------------------------------ règles globales pour Claude
    def _do_claude_md(self, cid: str, comp: Dict[str, Any]) -> None:
        """Bloc délimité dans ~/.claude/CLAUDE.md : les règles du kit s'appliquent hors de son dossier.
        Le reste du fichier n'est jamais modifié ; il est sauvegardé avant toute écriture."""
        target = Path(self.paths.expand(comp["path"], self.plat))
        rules = (KIT_ROOT / comp["source"]).read_text(encoding="utf-8").strip()
        vk_bin = KIT_ROOT / "bin" / "video-kit"
        venv_bin = Path(sys.executable).parent / ("video-kit.exe" if sys.platform == "win32" else "video-kit")
        vk_cmd = (str(vk_bin) if vk_bin.is_file()
                  else str(venv_bin) if venv_bin.is_file()
                  else (trusted_which("video-kit") or "video-kit"))
        rules = rules.replace("{video_kit}", vk_cmd)
        block = "\n".join([MD_BEGIN, rules, MD_END])
        original = target.read_text(encoding="utf-8") if target.exists() else ""
        stripped = _remove_block(original, MD_BEGIN, MD_END)
        new = (stripped.rstrip("\n") + "\n\n" if stripped.strip() else "") + block + "\n"
        if new == original:
            self._result(cid, PRESENT, str(target))
            return
        assert self.tx is not None
        backup = None
        if target.exists():
            backup = self.state.backup_dir(self.tx) / "CLAUDE.md"
            shutil.copy2(target, backup)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".video-kit.tmp")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, target)
        self.state.record(self.tx, type="rcfile" if backup else "file", path=str(target),
                          backup=str(backup) if backup else None)
        self._result(cid, OK, f"règles du kit ajoutées à {target} (bloc délimité)")

    def _pin_value(self, template: str) -> str:
        """« {npm-hyperframes.version} » → version exacte tirée du `spec` du composant (une seule source de vérité)."""
        m = re.fullmatch(r"\{([\w-]+)\.version\}", template)
        if not m:
            return template
        spec = self.manifest["components"][m.group(1)]["spec"]
        return spec.rpartition("@")[2]

    # ------------------------------------------------------------------ après installation
    def _post_install(self, comps: List[str]) -> None:
        script = self.paths.skills / "a-publier" / "scripts" / "a_publier.py"
        if "skills-core" in comps and script.exists():
            step("Dossier A-PUBLIER")
            # Le dossier suit le HOME du kit (et non le vrai HOME) : indispensable pour les installations de test.
            env = {"A_PUBLIER_DIR": os.environ.get("A_PUBLIER_DIR") or str(self.paths.home / "Downloads" / "A-PUBLIER")}
            rc, out = run([sys.executable, str(script), "index"], timeout=60, env=env)
            say("ok" if rc == 0 else "warn", out.strip().splitlines()[-1] if out.strip() else f"code {rc}")
            if self.opts.open_folder and sys.stdout.isatty():
                run([sys.executable, str(script), "ouvrir"], timeout=30, env=env)
        step("Plugins Claude Code (optionnels, à taper DANS Claude Code)")
        print("    /plugin marketplace add DojoCodingLabs/remotion-superpowers\n"
              "    /plugin install remotion-superpowers@remotion-superpowers\n"
              "      → stock Pexels, transitions ; TwelveLabs et Replicate sont PAYANTS (clés API via /setup)\n"
              "    ECC (affaan-m/ECC) n'est plus recommandé par défaut : 328 skills et des hooks de développement\n"
              "      pour ~11 skills vidéo. Voir docs/SKILLS_REGISTRY.md avant de l'installer.")


# ====================================================================== rollback / uninstall
def list_transactions(paths: Optional[Paths] = None) -> List[Dict[str, Any]]:
    return State(paths or Paths()).data["transactions"]


def rollback(tx_id: Optional[str] = None, paths: Optional[Paths] = None, dry_run: bool = False) -> int:
    paths = paths or Paths()
    state = State(paths)
    txs = [t for t in state.data["transactions"] if not t.get("reverted") and t.get("actions")]
    if tx_id:
        txs = [t for t in txs if t["id"] == tx_id]
    if not txs:
        say("info", "aucune transaction à annuler")
        return 0
    tx = txs[-1]
    step(f"Annulation de la transaction {tx['id']} ({tx['kind']}, {tx['started']}, {len(tx['actions'])} actions)")
    errors = 0
    # Rien n'est supprimé : ce qu'on retire (y compris des modifications faites après l'installation)
    # est déplacé dans backups/annule-<transaction>/.
    graveyard = paths.backups / f"annule-{tx['id']}"
    for act in reversed(tx["actions"]):
        try:
            errors += 0 if _undo(act, state, dry_run, graveyard) else 1
        except Exception as exc:
            errors += 1
            say("fail", f"{act.get('type')} {act.get('path') or act.get('name')} : {exc}")
    if not dry_run:
        tx["reverted"] = now_iso() if not errors else False
        state.save()
    say("ok" if not errors else "fail", "annulation terminée" if not errors else f"{errors} action(s) non annulée(s)")
    return 0 if not errors else 2


def _undo(act: Dict[str, Any], state: State, dry_run: bool, graveyard: Path) -> bool:
    t = act["type"]
    path = Path(act["path"]) if act.get("path") else None
    backup = Path(act["backup"]) if act.get("backup") else None
    label = f"{t} {path or act.get('name')}"
    if dry_run:
        say("info", "annulerait : " + label)
        return True
    if t in ("skill", "dir", "file", "moved", "rcfile"):
        assert path is not None
        if t != "moved" and path.exists():
            graveyard.mkdir(parents=True, exist_ok=True)
            target = graveyard / path.name
            n = 1
            while target.exists():
                target = graveyard / f"{path.name}.{n}"
                n += 1
            shutil.move(str(path), str(target))
        if backup and backup.exists():
            if t == "rcfile":
                shutil.copy2(backup, path)
            else:
                shutil.move(str(backup), str(path))
        if t == "skill":
            state.data["skills"].pop(act["name"], None)
        say("ok", "annulé : " + label)
        return True
    if t == "mcp":
        claude = trusted_which("claude")
        if not claude:
            say("warn", f"claude absent : retirer à la main le MCP {act['name']}")
            return False
        rc, out = run([claude, "mcp", "remove", "--scope", "user", act["name"]], timeout=60)
        say("ok" if rc == 0 else "fail", f"MCP {act['name']} retiré" if rc == 0 else _tail(out))
        return rc == 0
    if t in ("package", "npm-global"):
        say("info", f"paquet {act.get('name')} laissé en place (peut servir à d'autres logiciels) ; "
                    f"le retirer : video-kit uninstall --paquets")
        return True
    say("warn", "action inconnue : " + label)
    return False


def uninstall(paths: Optional[Paths] = None, remove_models: bool = False, remove_packages: bool = False,
              force: bool = False, dry_run: bool = False) -> int:
    """Retire ce que le kit a installé. Les skills modifiées depuis sont conservées (sauf --force)."""
    paths = paths or Paths()
    state = State(paths)
    plat = Platform()
    errors = 0
    tx = None if dry_run else state.begin("uninstall")
    step("Skills")
    for name, info in sorted(state.data["skills"].items()):
        dst = paths.skills / name
        if not dst.exists():
            continue
        if tree_hash(dst) != info.get("hash") and not force:
            say("warn", f"{name} conservée : modifiée depuis l'installation (--force pour la retirer)")
            continue
        if dry_run:
            say("info", f"retirerait {dst}")
            continue
        assert tx is not None
        bak = state.backup_dir(tx) / "skills" / name
        bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(bak))
        state.record(tx, type="moved", path=str(dst), backup=str(bak))  # rollback : bak → dst
        state.data["skills"].pop(name, None)
        say("ok", f"{name} retirée (copie : {bak})")
    step("Profil shell")
    rc_file = _shell_rc(paths.home)
    if rc_file.exists() and BLOCK_BEGIN in rc_file.read_text(encoding="utf-8"):
        if dry_run:
            say("info", f"retirerait le bloc kit de {rc_file}")
        else:
            assert tx is not None
            bak = state.backup_dir(tx) / ("rc-" + rc_file.name)
            shutil.copy2(rc_file, bak)
            rc_file.write_text(_remove_block(rc_file.read_text(encoding="utf-8")), encoding="utf-8")
            state.record(tx, type="rcfile", path=str(rc_file), backup=str(bak))
            say("ok", f"bloc retiré de {rc_file}")
    claude_md = paths.claude / "CLAUDE.md"
    if claude_md.exists() and MD_BEGIN in claude_md.read_text(encoding="utf-8"):
        if dry_run:
            say("info", f"retirerait le bloc kit de {claude_md}")
        else:
            assert tx is not None
            bak = state.backup_dir(tx) / "CLAUDE.md"
            shutil.copy2(claude_md, bak)
            claude_md.write_text(_remove_block(claude_md.read_text(encoding="utf-8"), MD_BEGIN, MD_END),
                                 encoding="utf-8")
            state.record(tx, type="rcfile", path=str(claude_md), backup=str(bak))
            say("ok", f"règles du kit retirées de {claude_md}")
    step("MCP et environnement Python")
    added_mcp = {a["name"] for t in state.data["transactions"] if not t.get("reverted")
                 for a in t["actions"] if a["type"] == "mcp"}
    for name in sorted(added_mcp):
        claude = trusted_which("claude")
        if dry_run or not claude:
            say("info", f"MCP {name} : {'retirerait' if dry_run else 'claude absent, à retirer à la main'}")
            continue
        rc, out = run([claude, "mcp", "remove", "--scope", "user", name], timeout=60)
        errors += rc != 0
        say("ok" if rc == 0 else "fail", f"MCP {name} retiré" if rc == 0 else _tail(out))
    if state.data["components"].get("python-venv", {}).get("installed_by_kit") and paths.venv.exists():
        if dry_run:
            say("info", f"retirerait {paths.venv}")
        else:
            assert tx is not None
            bak = state.backup_dir(tx) / paths.venv.name
            shutil.move(str(paths.venv), str(bak))
            state.record(tx, type="moved", path=str(paths.venv), backup=str(bak))
            state.data["components"].pop("python-venv", None)
            say("ok", f"venv déplacé dans {bak}")
    if remove_models:
        step("Modèles")
        for cid, info in list(state.data["components"].items()):
            if not cid.startswith("model-") or not info.get("installed_by_kit"):
                continue
            comp = load_components()["components"].get(cid)
            if not comp:
                continue
            dest = Path(paths.expand(comp["dest"], plat))
            if dest.exists():
                if dry_run:
                    say("info", f"supprimerait {dest}")
                else:
                    dest.unlink()
                    state.data["components"].pop(cid, None)
                    say("ok", f"{dest.name} supprimé (re-téléchargeable)")
    if remove_packages:
        step("Paquets installés par le kit")
        for cid, info in sorted(state.data["components"].items()):
            if not info.get("installed_by_kit") or "package" not in info:
                continue
            cmd = ([plat.brew or "brew", "uninstall", info["package"]] if info["pm"] == "brew"
                   else ["winget", "uninstall", "--id", info["package"], "-e"] if info["pm"] == "winget"
                   else ["sudo", "apt-get", "remove", "-y", info["package"]])
            if dry_run:
                say("info", "lancerait : " + " ".join(cmd))
                continue
            rc, out = run(cmd, timeout=900)
            errors += rc != 0
            say("ok" if rc == 0 else "fail", f"{info['package']} retiré" if rc == 0 else _tail(out))
    else:
        say("info", "paquets système conservés (--paquets pour retirer ceux que le kit a installés)")
    if tx is not None:
        state.finish(tx, "succès" if not errors else "partiel")
    say("info", "les sauvegardes restent dans " + str(paths.backups))
    return 0 if not errors else 1


# ====================================================================== utilitaires
def _tail(text: str, n: int = 3) -> str:
    lines = [l for l in (text or "").strip().splitlines() if l.strip()]
    return " | ".join(lines[-n:])[:400]


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _shell_rc(home: Path) -> Path:
    shell = os.path.basename(os.environ.get("SHELL", "zsh"))
    if shell == "bash":
        return home / (".bash_profile" if sys.platform == "darwin" else ".bashrc")
    return home / ".zshrc"


def _remove_block(text: str, begin: str = BLOCK_BEGIN, end: str = BLOCK_END) -> str:
    out, inside = [], False
    for line in text.split("\n"):
        if line.strip() == begin:
            inside = True
            continue
        if line.strip() == end:
            inside = False
            continue
        if not inside:
            out.append(line)
    result = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", result)
