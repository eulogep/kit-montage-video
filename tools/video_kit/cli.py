"""Interface en ligne de commande : video-kit <commande>."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .core import Paths, load_components


def _cmd_install(a: argparse.Namespace) -> int:
    from .installer import Installer, Options
    only = [c.strip() for c in a.composants.split(",")] if a.composants else None
    opts = Options(profile=a.profil, dry_run=a.dry_run, force=a.force, telemetry=a.telemetrie,
                   allow_sudo=a.autoriser_sudo, only=only, open_folder=not a.sans_ouvrir)
    return Installer(opts).run()


def _cmd_update(a: argparse.Namespace) -> int:
    from .core import State
    st = State(Paths()).data
    a.profil = a.profil or st.get("profile") or "complet"
    print(f"Mise à jour vers les versions épinglées du kit (profil « {a.profil} »). "
          "Pour récupérer une nouvelle version du kit : git pull, puis cette commande.")
    if a.verifier_upstream:
        _report_upstream()
    return _cmd_install(a)


def _report_upstream() -> None:
    """Compare les versions épinglées aux dernières publiées (information seulement, rien n'est changé)."""
    from .core import run
    comps = load_components()["components"]
    print("Versions épinglées / dernières publiées (npm) :")
    for cid, c in comps.items():
        if c["kind"] == "npm" or (c["kind"] == "mcp" and c["command"][0] == "npx"):
            spec = c.get("spec") or c["command"][-1]
            pkg, _, pinned = spec.rpartition("@")
            rc, out = run(["npm", "view", pkg, "version"], timeout=60)
            latest = out.strip() if rc == 0 else "?"
            flag = "" if latest == pinned else "  ← plus récente disponible (tester avant de changer l'épinglage)"
            print(f"  {pkg}: {pinned} / {latest}{flag}")


def _cmd_doctor(a: argparse.Namespace) -> int:
    from .doctor import doctor, print_doctor
    rep = doctor(integrity=a.integrite, profile=a.profil)
    if a.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print_doctor(rep)
    return rep["exit_code"]


def _cmd_status(a: argparse.Namespace) -> int:
    from .doctor import status
    st = status()
    if a.json:
        print(json.dumps(st, indent=2, ensure_ascii=False))
        return 0
    print(f"Profil installé : {st['profile'] or 'aucun'} (le {st['installed_at'] or '—'})")
    print(f"Skills gérées par le kit : {', '.join(st['skills']) or 'aucune'}")
    print("Dernières transactions :")
    for t in st["last_transactions"]:
        print(f"  {t['id']}  {t['kind']:<9} {t['result'] or 'en cours'}{'  (annulée)' if t['reverted'] else ''}")
    return 0


def _cmd_rollback(a: argparse.Namespace) -> int:
    from .installer import list_transactions, rollback
    if a.liste:
        for t in list_transactions():
            print(f"{t['id']}  {t['kind']:<9} {t['started']}  {t.get('result')}  {len(t['actions'])} actions"
                  f"{'  (annulée)' if t.get('reverted') else ''}")
        return 0
    return rollback(a.transaction, dry_run=a.dry_run)


def _cmd_uninstall(a: argparse.Namespace) -> int:
    from .installer import uninstall
    if not a.dry_run and not a.oui:
        if not sys.stdin.isatty():
            print("Refusé : ajouter --oui pour confirmer (ou --dry-run pour voir ce qui serait retiré).")
            return 2
        if input("Retirer les composants installés par le kit ? [o/N] ").strip().lower() not in ("o", "oui", "y"):
            return 1
    return uninstall(remove_models=a.modeles, remove_packages=a.paquets, force=a.force, dry_run=a.dry_run)


def _cmd_qc(a: argparse.Namespace) -> int:
    from .qc import load_brief, run_qc
    rep = run_qc(Path(a.fichier), load_brief(a.brief), Path(a.srt) if a.srt else None)
    if a.json:
        print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False, default=str))
    else:
        print(rep.to_text())
    return rep.exit_code


def _cmd_benchmark(a: argparse.Namespace) -> int:
    from .bench import run_benchmarks
    res = run_benchmarks(seconds=a.secondes, model=Path(a.modele) if a.modele else None)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if "error" not in res else 2


def _cmd_registry(a: argparse.Namespace) -> int:
    from .core import KIT_ROOT
    from .registry import check, render_markdown
    problems = check()
    for p in problems:
        print("✗ " + p)
    if a.write_docs:
        out = KIT_ROOT / "docs" / "SKILLS_REGISTRY.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text(render_markdown(), encoding="utf-8")
        from .registry import render_external
        out2 = KIT_ROOT / "docs" / "REPOSITORY_AUDIT.md"
        out2.write_text(render_external(), encoding="utf-8")
        print(f"écrit : {out} et {out2}")
    if not problems:
        print("✓ registre cohérent avec skills/ et les composants d'installation")
    return 1 if problems else 0


def _cmd_profiles(_a: argparse.Namespace) -> int:
    from .core import resolve_profile
    m = load_components()
    for name, p in m["profiles"].items():
        print(f"{name:<9} {p['description']}\n          → {', '.join(resolve_profile(m, name))}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="video-kit", description="Kit montage vidéo : installation, diagnostic, contrôle qualité.")
    p.add_argument("--version", action="version", version=f"video-kit {__version__}")
    sp = p.add_subparsers(dest="cmd", required=True)
    profiles = list(load_components()["profiles"])

    def install_args(x: argparse.ArgumentParser, default: Optional[str]) -> None:
        x.add_argument("--profil", choices=profiles, default=default)
        x.add_argument("--composants", help="liste de composants séparés par des virgules (au lieu d'un profil)")
        x.add_argument("--dry-run", action="store_true", help="afficher le plan sans rien modifier")
        x.add_argument("--force", action="store_true", help="remplacer aussi les skills modifiées hors du kit (avec sauvegarde)")
        x.add_argument("--telemetrie", action="store_true", help="laisser la télémétrie HyperFrames/media-use active")
        x.add_argument("--autoriser-sudo", action="store_true", help="Linux : autoriser apt/dnf avec sudo")
        x.add_argument("--sans-ouvrir", action="store_true", help="ne pas ouvrir A-PUBLIER à la fin")

    x = sp.add_parser("install", help="installer un profil (idempotent, réversible)")
    install_args(x, "complet")
    x.set_defaults(func=_cmd_install)
    x = sp.add_parser("update", help="réappliquer les versions épinglées du kit")
    install_args(x, None)
    x.add_argument("--verifier-upstream", action="store_true", help="afficher les versions plus récentes disponibles")
    x.set_defaults(func=_cmd_update)
    x = sp.add_parser("doctor", help="diagnostic complet")
    x.add_argument("--json", action="store_true")
    x.add_argument("--integrite", action="store_true", help="vérifier le SHA-256 des modèles (lent)")
    x.add_argument("--profil", choices=profiles)
    x.set_defaults(func=_cmd_doctor)
    x = sp.add_parser("status", help="état de l'installation")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_status)
    x = sp.add_parser("rollback", help="annuler la dernière installation (ou --transaction ID)")
    x.add_argument("--liste", action="store_true")
    x.add_argument("--transaction")
    x.add_argument("--dry-run", action="store_true")
    x.set_defaults(func=_cmd_rollback)
    x = sp.add_parser("uninstall", help="retirer ce que le kit a installé")
    x.add_argument("--modeles", action="store_true", help="supprimer aussi les modèles téléchargés")
    x.add_argument("--paquets", action="store_true", help="désinstaller aussi les paquets système installés par le kit")
    x.add_argument("--force", action="store_true")
    x.add_argument("--oui", action="store_true", help="ne pas demander de confirmation")
    x.add_argument("--dry-run", action="store_true")
    x.set_defaults(func=_cmd_uninstall)
    x = sp.add_parser("qc", help="contrôle qualité d'un export")
    x.add_argument("fichier")
    x.add_argument("--brief", help="preset (youtube, shorts, tiktok) ou fichier JSON de paramètres de livraison")
    x.add_argument("--srt", help="fichier de sous-titres à vérifier")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_qc)
    x = sp.add_parser("benchmark", help="mesures sur médias synthétiques")
    x.add_argument("--secondes", type=int, default=30)
    x.add_argument("--modele", help="modèle whisper.cpp à mesurer (défaut : ggml-base.bin)")
    x.set_defaults(func=_cmd_benchmark)
    x = sp.add_parser("registry", help="vérifier le registre des skills")
    x.add_argument("--write-docs", action="store_true", help="régénérer docs/SKILLS_REGISTRY.md")
    x.set_defaults(func=_cmd_registry)
    x = sp.add_parser("profiles", help="lister les profils d'installation")
    x.set_defaults(func=_cmd_profiles)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except (KeyError, ValueError, FileNotFoundError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
