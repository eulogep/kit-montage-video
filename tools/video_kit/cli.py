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
    brief = load_brief(a.brief)
    if a.marque:
        from .brand import BrandStore, qc_overrides
        brief = {**brief, **qc_overrides(BrandStore().get(a.marque))}
    rep = run_qc(Path(a.fichier), brief, Path(a.srt) if a.srt else None)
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


def _confirm(a: argparse.Namespace, question: str) -> bool:
    if getattr(a, "oui", False):
        return True
    if not sys.stdin.isatty():
        print("Refusé : ajouter --oui pour confirmer.")
        return False
    return input(question + " [o/N] ").strip().lower() in ("o", "oui", "y")


def _cmd_plan(a: argparse.Namespace) -> int:
    from .memory import Memory
    from .planner import make_plan, render_plan
    with Memory() as mem:
        plan = make_plan(a.intention, files=a.fichier, allow_upload=a.autoriser_envoi, budget=mem.budget_status())
        if not a.sans_journal:
            plan["journal_id"] = mem.log_plan(a.intention, plan)
    print(json.dumps(plan, indent=2, ensure_ascii=False) if a.json else render_plan(plan))
    return 0 if plan["compris"] else 3


def _cmd_budget(a: argparse.Namespace) -> int:
    from .memory import Memory
    with Memory() as mem:
        if a.definir is not None:
            mem.set_budget(a.definir, a.devise)
        if a.depense is not None:
            if not a.fournisseur:
                print("--fournisseur est obligatoire avec --depense")
                return 2
            mem.add_expense(a.fournisseur, a.depense, a.devise or mem.config()["devise"], source=a.source,
                            projet=a.projet, detail=a.detail)
        st = mem.budget_status()
    if a.json:
        print(json.dumps(st, indent=2, ensure_ascii=False))
    else:
        print(f"Budget {st['mois']} : {st['budget']:g} {st['devise']} · dépensé {st['depense']:g} · reste {st['reste']:g}"
              + ("" if st["payant_autorise"] else "  → aucune action payante possible"))
        for d, v in st["autres_devises"].items():
            print(f"  aussi dépensé : {v:g} {d} (devise différente, non déduite)")
    return 0


def _cmd_memoire(a: argparse.Namespace) -> int:
    from .memory import Memory
    mem = Memory()
    try:
        if a.action == "ajouter":
            mid = mem.add(a.type, a.sujet, a.contenu, a.source, a.projet, a.valide)
            print(f"mémorisé n° {mid}")
        elif a.action == "liste":
            rows = mem.list(a.type, a.projet, a.recherche, a.valides)
            if a.json:
                print(json.dumps(rows, indent=2, ensure_ascii=False))
            for r in ([] if a.json else rows):
                print(f"#{r['id']} [{r['type']}{', validé' if r['valide'] else ''}] {r['sujet']} — {r['contenu'][:120]}"
                      f"  (source : {r['source']}, {r['maj'][:10]}{', projet ' + r['projet'] if r['projet'] else ''})")
        elif a.action == "valider":
            print("validé" if mem.validate(a.id) else "introuvable")
        elif a.action == "oublier":
            if not _confirm(a, f"Effacer définitivement le souvenir n° {a.id} ?"):
                return 1
            print("oublié" if mem.forget(a.id) else "introuvable")
        elif a.action == "erreur":
            row = mem.record_error(a.commande, a.message)
            print(f"erreur {row['signature']} vue {row['occurrences']} fois")
            if row["solution"]:
                print(f"solution connue (#{row['solution']['id']}{', validée' if row['solution']['valide'] else ''}) : "
                      f"{row['solution']['contenu']}")
            if row["boucle"]:
                print("BOUCLE : cette erreur se répète. Arrêter de réessayer la même commande ; analyser la cause, "
                      "changer d'approche ou demander à l'utilisateur.")
                return 3
        elif a.action == "solution":
            mid = mem.attach_solution(a.signature, a.contenu, a.source, a.valide)
            print(f"solution n° {mid} liée à l'erreur {a.signature}")
        elif a.action == "erreurs":
            for r in mem.errors():
                print(f"{r['signature']}  ×{r['occurrences']}  {r['commande'][:60]} — {r['message'][:80]}"
                      f"{'  (solution #' + str(r['solution_id']) + ')' if r['solution_id'] else ''}")
        elif a.action == "plans":
            for r in mem.plans(a.nombre):
                print(f"#{r['id']} {r['cree'][:16]}  {r['intention'][:100]}")
        elif a.action == "exporter":
            Path(a.fichier).write_text(json.dumps(mem.export(), indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"exporté : {a.fichier}")
        elif a.action == "importer":
            n = mem.import_(json.loads(Path(a.fichier).read_text(encoding="utf-8")), Path(a.fichier).name)
            print(f"{n} souvenir(s) importé(s)")
        elif a.action == "reinitialiser":
            if not _confirm(a, "Mettre la mémoire de côté et repartir de zéro ?"):
                return 1
            dest = mem.reset()
            print(f"mémoire déplacée dans {dest} (rien n'est effacé)")
            return 0
    finally:
        try:
            mem.close()
        except Exception:
            pass
    return 0


def _cmd_marque(a: argparse.Namespace) -> int:
    from .brand import BrandStore, apply_to_project, template, validate
    store = BrandStore()
    if a.action == "liste":
        print("\n".join(store.list()) or "aucune marque")
    elif a.action == "creer":
        brand = json.loads(Path(a.depuis).read_text(encoding="utf-8")) if a.depuis else template(a.nom, a.source)
        brand["nom"] = a.nom
        print(f"enregistrée : {store.save(brand, overwrite=a.remplacer)}")
        if not a.depuis:
            print("Modèle vide : compléter le fichier (couleurs #RRGGBB, polices, sous-titres…) puis `video-kit marque verifier`.")
    elif a.action == "afficher":
        print(json.dumps(store.get(a.nom), indent=2, ensure_ascii=False))
    elif a.action == "verifier":
        errs = validate(store.get(a.nom))
        print("\n".join("✗ " + e for e in errs) or "✓ marque valide")
        return 1 if errs else 0
    elif a.action == "exporter":
        Path(a.fichier).write_text(json.dumps(store.get(a.nom), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"exportée : {a.fichier}")
    elif a.action == "importer":
        brand = json.loads(Path(a.fichier).read_text(encoding="utf-8"))
        print(f"importée : {store.save(brand, overwrite=a.remplacer)}")
    elif a.action == "supprimer":
        print(f"mise de côté : {store.remove(a.nom)}")
    elif a.action == "appliquer":
        print(f"écrit : {apply_to_project(store.get(a.nom), Path(a.projet), force=a.force)} (lu par HyperFrames)")
    return 0


def _cmd_projet(a: argparse.Namespace) -> int:
    from .project import Project
    if a.action == "creer":
        p = Project.create(Path(a.dossier), a.nom or Path(a.dossier).name, a.fps, a.marque)
        print(f"projet créé : {p.root} (raw/ bronze/ silver/ gold/)")
        return 0
    p = Project(Path(a.dossier)).load()
    if a.action == "importer":
        for f in a.fichiers:
            m = p.import_media(Path(f), reference=a.reference)
            print(f"{m['id']} ← {Path(f).name} : {'déjà présent' if m.get('deja_present') else m['mode']} "
                  f"(sha256 {m['sha256'][:12]}…)")
    elif a.action == "verifier":
        r = p.verify()
        if a.json:
            print(json.dumps(r, indent=2, ensure_ascii=False))
        else:
            print(f"{len(r['intacts'])} original(aux) intact(s)")
            for k, lab in (("modifies", "MODIFIÉS"), ("absents", "ABSENTS"), ("etages_manquants", "étages manquants")):
                if r[k]:
                    print(f"✗ {lab} : {', '.join(r[k])}")
            if r["modifiables"]:
                print(f"⚠ modifiables (le disque ignore peut-être la lecture seule) : {', '.join(r['modifiables'])}")
        return 0 if r["ok"] else 2
    elif a.action == "preparer":
        made = p.prepare()
        print("créés dans bronze/ : " + (", ".join(made) or "rien (déjà à jour)"))
    elif a.action == "etat":
        print(json.dumps(p.summary(), indent=2, ensure_ascii=False))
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
    x.add_argument("--marque", help="appliquer la sonie et les limites de sous-titres d'une marque")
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

    x = sp.add_parser("plan", help="quelles skills, outils, coûts et vérifications pour une demande")
    x.add_argument("intention", help="la demande, en clair")
    x.add_argument("--fichier", action="append", help="fichier ou URL concerné (répétable)")
    x.add_argument("--autoriser-envoi", action="store_true",
                   help="l'utilisateur accepte l'envoi de ses médias à un service en ligne")
    x.add_argument("--sans-journal", action="store_true", help="ne pas noter le plan dans la mémoire")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_plan)

    x = sp.add_parser("budget", help="budget mensuel des services payants et dépenses")
    x.add_argument("--definir", type=float, help="budget mensuel (0 = aucune action payante)")
    x.add_argument("--devise", default=None)
    x.add_argument("--depense", type=float, help="noter une dépense réelle")
    x.add_argument("--fournisseur")
    x.add_argument("--projet")
    x.add_argument("--detail")
    x.add_argument("--source", default="utilisateur")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_budget)

    x = sp.add_parser("memoire", aliases=["memory"], help="mémoire locale (préférences, recettes, erreurs…)")
    msp = x.add_subparsers(dest="action", required=True)
    y = msp.add_parser("ajouter")
    y.add_argument("--type", required=True)
    y.add_argument("--sujet", required=True)
    y.add_argument("--contenu", required=True)
    y.add_argument("--source", required=True, help="d'où vient l'information (utilisateur, qc, mesure, URL…)")
    y.add_argument("--projet")
    y.add_argument("--valide", action="store_true", help="validée par l'utilisateur")
    y = msp.add_parser("liste")
    y.add_argument("--type")
    y.add_argument("--projet")
    y.add_argument("--recherche")
    y.add_argument("--valides", action="store_true")
    y.add_argument("--json", action="store_true")
    y = msp.add_parser("valider")
    y.add_argument("id", type=int)
    y = msp.add_parser("oublier")
    y.add_argument("id", type=int)
    y.add_argument("--oui", action="store_true")
    y = msp.add_parser("erreur", help="noter un échec ; code 3 si la même erreur se répète (boucle)")
    y.add_argument("--commande", required=True)
    y.add_argument("--message", required=True)
    y = msp.add_parser("solution")
    y.add_argument("signature")
    y.add_argument("--contenu", required=True)
    y.add_argument("--source", required=True)
    y.add_argument("--valide", action="store_true")
    msp.add_parser("erreurs")
    y = msp.add_parser("plans")
    y.add_argument("--nombre", type=int, default=20)
    y = msp.add_parser("exporter")
    y.add_argument("fichier")
    y = msp.add_parser("importer")
    y.add_argument("fichier")
    y = msp.add_parser("reinitialiser")
    y.add_argument("--oui", action="store_true")
    x.set_defaults(func=_cmd_memoire)

    x = sp.add_parser("marque", help="identité de marque (Brand DNA)")
    bsp = x.add_subparsers(dest="action", required=True)
    bsp.add_parser("liste")
    y = bsp.add_parser("creer")
    y.add_argument("nom")
    y.add_argument("--depuis", help="fichier JSON à reprendre")
    y.add_argument("--source", default="utilisateur")
    y.add_argument("--remplacer", action="store_true")
    for name in ("afficher", "verifier", "supprimer"):
        bsp.add_parser(name).add_argument("nom")
    y = bsp.add_parser("exporter")
    y.add_argument("nom")
    y.add_argument("fichier")
    y = bsp.add_parser("importer")
    y.add_argument("fichier")
    y.add_argument("--remplacer", action="store_true")
    y = bsp.add_parser("appliquer", help="écrire design.md dans un projet HyperFrames")
    y.add_argument("nom")
    y.add_argument("--projet", required=True)
    y.add_argument("--force", action="store_true")
    x.set_defaults(func=_cmd_marque)

    x = sp.add_parser("projet", help="projet vidéo raw/bronze/silver/gold")
    psp = x.add_subparsers(dest="action", required=True)
    y = psp.add_parser("creer")
    y.add_argument("dossier")
    y.add_argument("--nom")
    y.add_argument("--fps", type=float)
    y.add_argument("--marque")
    y = psp.add_parser("importer")
    y.add_argument("dossier")
    y.add_argument("fichiers", nargs="+")
    y.add_argument("--reference", action="store_true", help="ne pas copier : noter le chemin et l'empreinte")
    y = psp.add_parser("verifier")
    y.add_argument("dossier")
    y.add_argument("--json", action="store_true")
    psp.add_parser("preparer").add_argument("dossier")
    psp.add_parser("etat").add_argument("dossier")
    x.set_defaults(func=_cmd_projet)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except (KeyError, ValueError, FileNotFoundError, FileExistsError, IOError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
