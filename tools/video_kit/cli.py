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


def _cmd_creatif(a: argparse.Namespace) -> int:
    from .creative import command
    return command(a)


def _cmd_uninstall(a: argparse.Namespace) -> int:
    from .installer import uninstall
    if not a.dry_run and not a.oui:
        rep = _ask("Retirer les composants installés par le kit ? [o/N] ")
        if rep is None:
            print("Refusé : ajouter --oui pour confirmer (ou --dry-run pour voir ce qui serait retiré).")
            return 2
        if rep not in ("o", "oui", "y"):
            return 1
    return uninstall(remove_models=a.modeles, remove_packages=a.paquets, force=a.force, dry_run=a.dry_run)


def _cmd_qc(a: argparse.Namespace) -> int:
    from .qc import load_brief, run_qc
    brief = load_brief(a.brief)
    if a.marque:
        from .brand import BrandStore, qc_overrides
        brief = {**brief, **qc_overrides(BrandStore().get(a.marque))}
    if a.palette_min is not None:
        if not brief.get("palette"):
            raise ValueError("--palette-min demande --marque (avec des couleurs) ou une palette dans le brief")
        brief["palette_min"] = a.palette_min
    if a.tolerance is not None:
        brief["palette_tolerance"] = a.tolerance
    if (a.vmaf_min is not None or a.ssim_min is not None) and not a.reference:
        raise ValueError("--vmaf-min et --ssim-min demandent --reference <vidéo>")
    if a.vmaf_min is not None:
        brief["vmaf_min"] = a.vmaf_min
    if a.ssim_min is not None:
        brief["ssim_min"] = a.ssim_min
    waivers = []
    for raw in getattr(a, "derogation", None) or []:
        cid, _, reason = raw.partition(":")
        if cid and reason:
            waivers.append({"id": cid.strip(), "raison": reason.strip()})
    rep = run_qc(
        Path(a.fichier), brief, Path(a.srt) if a.srt else None,
        Path(a.reference) if a.reference else None,
        commercial=bool(getattr(a, "commercial", False)),
        waivers=waivers or None,
    )
    if a.json:
        print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False, default=str))
    else:
        print(rep.to_text())
    return rep.exit_code


def _cmd_animation(a: argparse.Namespace) -> int:
    from . import animation as AN
    root = Path(a.dossier)
    if a.action == "creer":
        cast = {}
        for raw in a.voix or []:
            k, _, v = raw.partition("=")
            if k and v:
                cast[k.strip().upper()] = v.strip()
        res = AN.create(root, a.nom, a.langue, Path(a.studio) if a.studio else None, cast)
        _remember(root, "animation")
    elif a.action == "construire":
        res = AN.build(root)
    elif a.action == "voix":
        cast = {}
        for raw in a.voix or []:
            k, _, v = raw.partition("=")
            if k and v:
                cast[k.strip().upper()] = v.strip()
        try:
            res = AN.voice(root, engine=a.moteur, voices=cast,
                           audio_dir=Path(a.dossier_audio) if a.dossier_audio else None, speed=a.vitesse,
                           adn_dir=Path(a.adn) if a.adn else None, usage=a.usage)
        except AN.VoiceValidationRequired as exc:
            if a.json:
                print(json.dumps({"statut": "VALIDATION_REQUISE", "message": str(exc), "personnages": exc.decisions},
                                 indent=2, ensure_ascii=False))
            else:
                print(f"✗ {exc}\n  Faire écouter l'échantillon, puis valider l'ADN vocal du personnage ; rien n'a été "
                      "synthétisé.", file=sys.stderr)
            return 3
    elif a.action == "critique":
        from . import visual_critic as VC
        rep = AN.critique(root, Path(a.video) if a.video else None)
        if a.json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(VC.to_text(rep))
        return 0
    elif a.action == "diriger":
        from . import visual_director as VD
        plan = AN.direct(root, Path(a.grammaire) if a.grammaire else None)
        print(json.dumps(plan, indent=2, ensure_ascii=False) if a.json else VD.to_text(plan) + f"\n→ {plan['fichier']}")
        return 0
    elif a.action == "apercu":
        res = AN.render(root, preview=True, scenes=a.scenes)
    elif a.action == "rendre":
        res = AN.render(root, mute=a.muet)
        if a.qc and not a.json:
            from .qc import run_qc
            rep = run_qc(Path(res["fichier"]), {"preset": "youtube", **AN.qc_context(root, mute=a.muet)})
            _print_result(res, False)
            print(rep.to_text())
            return rep.exit_code
    else:
        res = AN.status(root)
    _print_result(res, a.json)
    return 0


def _cmd_benchmark(a: argparse.Namespace) -> int:
    from .bench import compare_benchmarks, run_benchmarks
    if a.comparer:
        before = json.loads(Path(a.comparer[0]).read_text(encoding="utf-8"))
        after = json.loads(Path(a.comparer[1]).read_text(encoding="utf-8"))
        res = compare_benchmarks(before, after, threshold_pct=a.seuil_regression)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ok"] else 1
    res = run_benchmarks(seconds=a.secondes, model=Path(a.modele) if a.modele else None,
                         repetitions=a.repetitions, warmup=a.warmup, include_quality=not a.sans_qualite)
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
    rep = _ask(question + " [o/N] ")
    if rep is None:
        print("Refusé : ajouter --oui pour confirmer.")
        return False
    return rep in ("o", "oui", "y")


def _ask(prompt: str) -> Optional[str]:
    """Réponse en minuscules, ou None sans terminal interactif. Sous Windows, NUL passe pour un
    terminal (isatty() vrai) : une fin de fichier à la lecture compte donc aussi comme « pas de terminal »."""
    if not sys.stdin or not sys.stdin.isatty():
        return None
    try:
        return input(prompt).strip().lower()
    except EOFError:
        return None


def _cmd_plan(a: argparse.Namespace) -> int:
    from .memory import Memory
    from .planner import make_plan, render_plan
    with Memory() as mem:
        plan = make_plan(a.intention, files=a.fichier, allow_upload=a.autoriser_envoi, budget=mem.budget_status(),
                         recipes=mem.list(kind="recette", valide_only=True))
        if not a.sans_journal:
            plan["journal_id"] = mem.log_plan(a.intention, plan)
    print(json.dumps(plan, indent=2, ensure_ascii=False) if a.json else render_plan(plan))
    return 0 if plan["compris"] else 3


def _cmd_budget(a: argparse.Namespace) -> int:
    from .costs import export_csv, is_estimate_expense, supervision_report, video_cost
    from .memory import Memory
    with Memory() as mem:
        if a.definir is not None:
            mem.set_budget(a.definir, a.devise)
        if a.seuil_alerte is not None:
            mem.set_alert_threshold(a.seuil_alerte)
        if a.plafond_projet is not None:
            if not a.projet:
                print("--projet est obligatoire avec --plafond-projet")
                return 2
            mem.set_project_budget(a.projet, a.plafond_projet)
        if a.depense is not None:
            if not a.fournisseur:
                print("--fournisseur est obligatoire avec --depense")
                return 2
            mem.add_expense(a.fournisseur, a.depense, a.devise or mem.config()["devise"], source=a.source,
                            projet=a.projet, detail=a.detail)
        if a.corriger is not None:
            if a.montant is None:
                print("--montant est obligatoire avec --corriger")
                return 2
            rec = mem.reconcile_expense(a.corriger, a.montant, a.source, a.detail)
            if a.json:
                print(json.dumps(rec, indent=2, ensure_ascii=False))
            else:
                print(f"dépense #{rec['id']} réconciliée : {rec['montant_estime']:g} → {rec['montant']:g} {rec['devise']} "
                      f"(source : {rec['source']})")
            return 0
        if a.video:
            vc = video_cost(Path(a.video), mem)
            if a.json:
                print(json.dumps(vc, indent=2, ensure_ascii=False))
            else:
                print(f"Coût vidéo ({vc['type']}) : {vc['titre']}")
                couts = ", ".join(f"{v:g} {k}" for k, v in vc["couts_monetaires"].items()) or "0 (aucune dépense enregistrée)"
                print(f"  coûts monétaires   : {couts}"
                      + (f"  ({vc['estimations_non_reconciliees']} estimation(s) à réconcilier)"
                         if vc["estimations_non_reconciliees"] else ""))
                if vc["duree_finale_s"]:
                    print(f"  durée finale       : {vc['duree_finale_s']:.2f} s ({vc['iterations_rendu']} rendu(s))")
                if vc["cout_par_minute_video"]:
                    cpm = ", ".join(f"{v:g} {k}/min" for k, v in vc["cout_par_minute_video"].items())
                    print(f"  coût / minute      : {cpm}")
                print(f"  calcul local       : {vc['temps_calcul_local_s']} s"
                      + (f" ({vc['calcul_s_par_minute_video']} s/min vidéo)" if vc["calcul_s_par_minute_video"] else ""))
                print(f"  note : {vc['note']}")
            return 0
        if a.csv:
            rows = mem.list_expenses(month=a.mois, fournisseur=a.fournisseur, projet=a.projet)
            out = export_csv(rows, Path(a.csv))
            print(f"exporté : {out} ({len(rows)} dépense(s))")
            return 0
        if a.liste:
            rows = mem.list_expenses(month=a.mois, fournisseur=a.fournisseur, projet=a.projet)
            if a.json:
                print(json.dumps(rows, indent=2, ensure_ascii=False))
            else:
                if not rows:
                    print("aucune dépense enregistrée")
                for r in rows:
                    tag = " [estimation]" if is_estimate_expense(r) else (" [réconciliée]" if r.get("reconcilie_le") else "")
                    proj = f" · projet {r['projet']}" if r.get("projet") else ""
                    print(f"#{r['id']} {r['cree'][:10]}  {r['fournisseur']}  {r['montant']:g} {r['devise']}{tag}{proj}"
                          f"  ({r['source']})")
            return 0
        if a.rapport:
            rep = supervision_report(mem, month=a.mois, projet=a.projet)
            if a.json:
                print(json.dumps(rep, indent=2, ensure_ascii=False))
            else:
                st = rep["budget"]
                print(f"Supervision {rep['mois']} : {st['depense']:g} / {st['budget']:g} {st['devise']}"
                      + (f" ({st['pourcentage_utilise']:g} %)" if st["pourcentage_utilise"] is not None else ""))
                if rep["par_fournisseur"]:
                    print("  par fournisseur :")
                    for f, devs in sorted(rep["par_fournisseur"].items()):
                        print(f"    {f:<18} " + ", ".join(f"{v:g} {d}" for d, v in sorted(devs.items())))
                if rep["par_projet"]:
                    print("  par projet :")
                    for p, devs in sorted(rep["par_projet"].items()):
                        print(f"    {p:<18} " + ", ".join(f"{v:g} {d}" for d, v in sorted(devs.items())))
                for al in rep["alertes"]:
                    print("  ⚠ " + al)
            return 0
        st = mem.budget_status()
    if a.json:
        print(json.dumps(st, indent=2, ensure_ascii=False))
    else:
        pct = f" ({st['pourcentage_utilise']:g} %)" if st.get("pourcentage_utilise") is not None else ""
        print(f"Budget {st['mois']} : {st['budget']:g} {st['devise']} · dépensé {st['depense']:g}{pct} · reste {st['reste']:g}"
              + ("" if st["payant_autorise"] else "  → aucune action payante possible"))
        if st.get("alerte_seuil") and not st.get("depasse"):
            print(f"  ⚠ seuil d'alerte atteint ({st['seuil_alerte_pct']:g} %)")
        if st.get("estimations_non_reconciliees"):
            print(f"  · {st['estimations_non_reconciliees']} estimation(s) non réconciliée(s) (--liste / --corriger)")
        for d, v in st["autres_devises"].items():
            print(f"  aussi dépensé : {v:g} {d} (devise différente, non déduite)")
    return 0


def _cmd_sbom(a: argparse.Namespace) -> int:
    from .sbom import generate_sbom, verify_sbom
    doc = generate_sbom(profile=a.profil, include_python_lock=not a.sans_verrou_python,
                        include_provenance=a.provenance)
    if a.sortie:
        out = Path(a.sortie).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(out.suffix + ".tmp")
        tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(out)
    audit = verify_sbom(doc)
    if a.json and not (a.verifier or a.resume):
        print(json.dumps(doc, indent=2, ensure_ascii=False))
    elif a.verifier or a.resume:
        if a.json:
            print(json.dumps(audit, indent=2, ensure_ascii=False))
        else:
            r = audit["resume"]
            print(f"SBOM CycloneDX {doc['specVersion']} (profil « {a.profil} ») : "
                  f"{r.get('total_composants', 0)} composants ({r.get('avec_sha256', 0)} avec SHA-256)")
            if a.sortie:
                print(f"  écrit : {a.sortie}")
            for e in audit["erreurs"]:
                print("  ✗ " + e)
            for al in audit["alertes"]:
                print("  ⚠ " + al)
            if audit["ok"]:
                print("  ✓ structure CycloneDX 1.5 valide")
    elif a.sortie:
        print(f"SBOM écrit : {a.sortie} ({len(doc['components'])} composants)")
    else:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
    if not audit["ok"]:
        return 2
    if a.strict and audit["alertes"]:
        return 1
    return 0


def _cmd_package(a: argparse.Namespace) -> int:
    from .packaging_tool import build_local_wheel, render_homebrew_formula
    if not a.wheel and not a.homebrew:
        raise ValueError("indiquer --wheel <dossier> et/ou --homebrew <fichier.rb>")
    out: dict = {}
    if a.wheel:
        out["wheel"] = build_local_wheel(Path(a.wheel))
    if a.homebrew:
        if not a.url or not a.sha256:
            raise ValueError("--homebrew demande --url https://… et --sha256 <64 hex>")
        formula = render_homebrew_formula(a.url, a.sha256)
        dst = Path(a.homebrew).expanduser()
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(formula, encoding="utf-8")
        out["homebrew"] = str(dst)
    _print_result(out, a.json)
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
        brand = store.get(a.nom)
        errs = validate(brand)
        print("\n".join("✗ " + e for e in errs) or "✓ marque valide")
        if errs:
            return 1
        from .colors import brand_contrast
        for c in brand_contrast(brand):
            mark = "✓" if c["aa_texte"] else ("⚠" if c["aa_grand_texte"] else "✗")
            print(f"{mark} contraste {c['couple']} : {c['rapport']:g}:1 (WCAG AA : 4,5 texte courant, 3 grand texte)")
        return 0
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
        _remember(p.root, "projet")
        print(f"projet créé : {p.root} (raw/ bronze/ silver/ gold/)")
        return 0
    p = Project(Path(a.dossier)).load()
    _remember(p.root, "projet")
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


def _print_result(res, as_json: bool) -> None:
    if as_json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return
    for k, v in res.items():
        if isinstance(v, dict) and k == "fichiers":
            print("fichiers :")
            for kk, vv in v.items():
                print(f"  {kk:<9} {vv}")
        elif isinstance(v, list) and k == "controle":
            for c in v:
                print(f"  {'✓' if c['ok'] else '✗'} {c['verification']} : {c['detail']}")
        elif v not in (None, [], {}):
            print(f"{k} : {v if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False)}")


def _cmd_montage(a: argparse.Namespace) -> int:
    from . import workflows as W
    if a.action == "exporter":
        from .timeline import Timeline, media_info
        tl = Timeline.load(Path(a.timeline))
        durs = {}
        for c in tl.clips:
            if c.media not in durs and Path(c.media).exists():
                durs[c.media] = media_info(c.media)["duration"]
        base = Path(a.timeline.replace(".timeline.json", "")) if a.timeline.endswith(".timeline.json") \
            else Path(a.timeline).with_suffix("")
        files = W.export_all(tl, base, durs)
        _print_result({"fichiers": files}, a.json)
        return 0
    ws = W.Workspace(a.projet, a.sortie)
    if a.action == "silences":
        res = W.cut_silences(ws, a.media, a.seuil, a.min_silence, a.marge, a.min_garde)
    elif a.action == "texte":
        res = W.cut_text(ws, a.media, a.modele, a.langue, a.hesitations, a.texte, a.pause_max)
    else:
        res = W.render(ws, a.timeline, a.fichier, a.ecraser)
        if a.qc:
            from .qc import run_qc
            rep = run_qc(Path(res["sortie"]), {"preset": a.qc})
            print(rep.to_text())
            _print_result(res, a.json)
            return rep.exit_code
    _print_result(res, a.json)
    if a.action in ("silences", "texte") and a.rendre and "fichiers" in res:
        r = W.render(ws, res["fichiers"]["timeline"], None, a.ecraser)
        _print_result({"rendu": r["sortie"], "duree": r["duree"]}, a.json)
    return 0


def _cmd_sous_titres(a: argparse.Namespace) -> int:
    from . import workflows as W
    if not a.media and not a.timeline:
        raise ValueError("indiquer un média ou --timeline")
    ws = W.Workspace(a.projet, a.sortie)
    res = W.subtitles(ws, a.media, a.timeline, a.modele, a.langue, a.marque, a.preset, a.karaoke,
                      a.max_caracteres, a.max_cps)
    _print_result(res, a.json)
    return 0


def _cmd_client(a: argparse.Namespace) -> int:
    from . import workspace as WS
    if a.action == "creer":
        res = WS.register_client(a.client_id, a.nom, contact=a.contact, notes=a.notes)
    elif a.action == "lister":
        res = WS.load_clients()
    elif a.action == "attacher":
        res = WS.attach_project(Path(a.projet), a.client, objectif=a.objectif, livraison_prevue=a.livraison, notes_brief=a.notes)
    elif a.action == "droits":
        res = WS.set_asset_rights(Path(a.projet), a.media, a.licence, autorise_commercial=a.commercial, source=a.source)
    elif a.action == "version":
        qc_rep = json.loads(Path(a.qc_json).read_text(encoding="utf-8")) if a.qc_json else None
        res = WS.register_version(Path(a.projet), Path(a.fichier), label=a.label, qc_report=qc_rep, notes=a.notes)
    elif a.action == "commenter":
        res = WS.add_comment(Path(a.projet), a.version, a.auteur, a.texte, timestamp_s=a.temps, scene=a.scene, frame=a.image, is_correction=not a.note)
    elif a.action == "resoudre":
        res = WS.resolve_comment(Path(a.projet), a.commentaire, a.validateur, resolution_note=a.note)
    elif a.action == "approuver":
        res = WS.approve_version(Path(a.projet), a.version, a.validateur, commercial_delivery=a.commercial)
    elif a.action == "livrer":
        res = WS.create_delivery_bundle(Path(a.projet), a.version, dest_dir=Path(a.sortie) if a.sortie else None)
    elif a.action == "etat":
        res = WS.workspace_summary(Path(a.projet))
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_studio(a: argparse.Namespace) -> int:
    from . import studio as ST
    roots = tuple(Path(r) for r in (a.dossier or []))
    srv, url = ST.start_studio(port=a.port, open_browser=not a.sans_ouvrir, extra_roots=roots)
    if a.json:
        _print_result({"url": url, "host": "127.0.0.1", "port": srv.server_address[1]}, True)
        if a.once:
            srv.server_close()
            return 0
    else:
        print(f"Video Agent OS Studio actif sur {url} (Ctrl+C pour quitter)")
    if a.once:
        srv.server_close()
        return 0
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_mcp_serveur(a: argparse.Namespace) -> int:
    from . import mcp_server as MCP
    return MCP.serve_stdio()


def _cmd_agents(a: argparse.Namespace) -> int:
    from . import agents as AG
    if a.action == "audit":
        res = AG.audit_skills_contracts()
        _print_result(res, a.json)
        return 0 if res["coherente"] else 2
    if a.action == "parite":
        res = AG.run_multiagent_parity_harness()
        _print_result(res, a.json)
        return 0 if res["reussis"] == res["total"] else 2
    if a.action == "exporter":
        dest = Path(a.dossier)
        files: List[str] = []
        if a.cible in ("codex", "tous"):
            files.extend(AG.export_codex_adapter(dest, overwrite=a.ecraser))
        if a.cible in ("opencode", "tous"):
            files.extend(AG.export_opencode_adapter(dest, overwrite=a.ecraser))
        _print_result({"fichiers": files, "cible": a.cible}, a.json)
        return 0
    return 2


def _cmd_validation(a: argparse.Namespace) -> int:
    from . import validation as VL
    if a.action == "init":
        res = VL.init_session(a.session)
    elif a.action == "benchmark":
        res = VL.record_benchmark_run(
            a.session, a.workflow, a.mode,
            a.preparation, a.generation, a.rendu, a.actif, a.attente, a.correction,
            manipulations_count=a.manipulations, cout_eur=a.cout, notes=a.notes,
        )
    elif a.action == "comparer":
        res = VL.compare_manual_vs_assisted(a.session)
    elif a.action == "ux":
        scores = {k: getattr(a, k) for k in VL.UX_CRITERIA if getattr(a, k) is not None}
        res = VL.record_ux_feedback(
            a.session, a.tache, scores, citation=a.citation, difficulte=a.difficulte,
            gravite=a.gravite, preference_a_memoriser=a.preference,
        )
    elif a.action == "preferences":
        res = VL.manage_preference(a.op, pref_id=a.id, new_content=a.texte)
    elif a.action == "scorecard":
        res = VL.compute_scorecard()
    else:
        return 2
    _print_result(res, True if a.action == "scorecard" and a.json else a.json)
    return 0 if all(c["ok"] for c in res["controle"]) else 1


def _cmd_audio(a: argparse.Namespace) -> int:
    from . import audio as A
    from .workflows import safe_dest
    if a.action == "mesurer":
        _print_result(A.measure(a.fichier), a.json)
        return 0
    srcs = [Path(x) for x in (a.voix, a.musique) if x] if a.action == "ducking" else [Path(a.source)]
    dst = safe_dest(Path(a.destination), srcs, a.ecraser)
    if a.action == "normaliser":
        res = A.normalize(str(srcs[0]), dst, a.cible, a.crete, two_pass=not a.une_passe)
    elif a.action == "debruiter":
        sample = None
        if a.profil:
            x, y = a.profil.split(":", 1)
            sample = (float(x), float(y))
        res = A.denoise(str(srcs[0]), dst, a.reduction, sample=sample)
    else:
        res = A.duck(a.voix, a.musique, dst, a.musique_db)
        res["apres"] = A.measure(str(dst))
    res["sortie"] = str(dst)
    _print_result(res, a.json)
    return 0


def _cmd_client(a: argparse.Namespace) -> int:
    from . import workspace as WS
    if a.action == "creer":
        res = WS.register_client(a.client_id, a.nom, contact=a.contact, notes=a.notes)
    elif a.action == "lister":
        res = WS.load_clients()
    elif a.action == "attacher":
        res = WS.attach_project(Path(a.projet), a.client, objectif=a.objectif, livraison_prevue=a.livraison, notes_brief=a.notes)
    elif a.action == "droits":
        res = WS.set_asset_rights(Path(a.projet), a.media, a.licence, autorise_commercial=a.commercial, source=a.source)
    elif a.action == "version":
        qc_rep = json.loads(Path(a.qc_json).read_text(encoding="utf-8")) if a.qc_json else None
        res = WS.register_version(Path(a.projet), Path(a.fichier), label=a.label, qc_report=qc_rep, notes=a.notes)
    elif a.action == "commenter":
        res = WS.add_comment(Path(a.projet), a.version, a.auteur, a.texte, timestamp_s=a.temps, scene=a.scene, frame=a.image, is_correction=not a.note)
    elif a.action == "resoudre":
        res = WS.resolve_comment(Path(a.projet), a.commentaire, a.validateur, resolution_note=a.note)
    elif a.action == "approuver":
        res = WS.approve_version(Path(a.projet), a.version, a.validateur, commercial_delivery=a.commercial)
    elif a.action == "livrer":
        res = WS.create_delivery_bundle(Path(a.projet), a.version, dest_dir=Path(a.sortie) if a.sortie else None)
    elif a.action == "etat":
        res = WS.workspace_summary(Path(a.projet))
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_studio(a: argparse.Namespace) -> int:
    from . import studio as ST
    roots = tuple(Path(r) for r in (a.dossier or []))
    srv, url = ST.start_studio(port=a.port, open_browser=not a.sans_ouvrir, extra_roots=roots)
    if a.json:
        _print_result({"url": url, "host": "127.0.0.1", "port": srv.server_address[1]}, True)
        if a.once:
            srv.server_close()
            return 0
    else:
        print(f"Video Agent OS Studio actif sur {url} (Ctrl+C pour quitter)")
    if a.once:
        srv.server_close()
        return 0
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_mcp_serveur(a: argparse.Namespace) -> int:
    from . import mcp_server as MCP
    return MCP.serve_stdio()


def _cmd_agents(a: argparse.Namespace) -> int:
    from . import agents as AG
    if a.action == "audit":
        res = AG.audit_skills_contracts()
        _print_result(res, a.json)
        return 0 if res["coherente"] else 2
    if a.action == "parite":
        res = AG.run_multiagent_parity_harness()
        _print_result(res, a.json)
        return 0 if res["reussis"] == res["total"] else 2
    if a.action == "exporter":
        dest = Path(a.dossier)
        files: List[str] = []
        if a.cible in ("codex", "tous"):
            files.extend(AG.export_codex_adapter(dest, overwrite=a.ecraser))
        if a.cible in ("opencode", "tous"):
            files.extend(AG.export_opencode_adapter(dest, overwrite=a.ecraser))
        _print_result({"fichiers": files, "cible": a.cible}, a.json)
        return 0
    return 2


def _cmd_validation(a: argparse.Namespace) -> int:
    from . import validation as VL
    if a.action == "init":
        res = VL.init_session(a.session)
    elif a.action == "benchmark":
        res = VL.record_benchmark_run(
            a.session, a.workflow, a.mode,
            a.preparation, a.generation, a.rendu, a.actif, a.attente, a.correction,
            manipulations_count=a.manipulations, cout_eur=a.cout, notes=a.notes,
        )
    elif a.action == "comparer":
        res = VL.compare_manual_vs_assisted(a.session)
    elif a.action == "ux":
        scores = {k: getattr(a, k) for k in VL.UX_CRITERIA if getattr(a, k) is not None}
        res = VL.record_ux_feedback(
            a.session, a.tache, scores, citation=a.citation, difficulte=a.difficulte,
            gravite=a.gravite, preference_a_memoriser=a.preference,
        )
    elif a.action == "preferences":
        res = VL.manage_preference(a.op, pref_id=a.id, new_content=a.texte)
    elif a.action == "scorecard":
        res = VL.compute_scorecard()
    else:
        return 2
    _print_result(res, True if a.action == "scorecard" and a.json else a.json)
    return 0


def _remember(path: Path, kind: str) -> None:
    """Le tableau de bord retrouve ainsi les projets et films utilisés (jamais bloquant)."""
    from .dashboard import register
    register(path, kind)


def _cmd_tableau(a: argparse.Namespace) -> int:
    from . import dashboard as T
    if a.oublier:
        n = T.forget(Path(a.oublier))
        print(f"{n} entrée(s) retirée(s) de la liste (le dossier n'est pas touché)")
        return 0
    snap = T.collect(roots=[Path(d) for d in a.dossier], integrite=a.integrite)
    blocking = any(x["priorite"] == T.P_BLOQUANT for x in snap["actions"])
    page = None
    if not a.sans_page:
        page = T.write_page(snap, Path(a.sortie) if a.sortie else T.default_page())
    if a.json:
        snap["page"] = str(page) if page else None
        print(json.dumps(snap, indent=2, ensure_ascii=False))
    else:
        print(T.to_text(snap, page))
    if a.ouvrir and page:
        _open_file(page)
    return 1 if blocking else 0


def _open_file(path: Path) -> None:
    import os
    from .core import run, trusted_which
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    opener = trusted_which("open" if sys.platform == "darwin" else "xdg-open")
    if opener:
        run([opener, str(path)], timeout=30)
    else:
        print(f"ouvrir la page à la main : {path}")


def _cmd_realiser(a: argparse.Namespace) -> int:
    from . import director as D
    film = D.Film(Path(a.dossier))
    if a.action != "creer" and film.brief_path.is_file():
        _remember(film.root, "film")
    if a.action == "creer":
        res = D.create(film.root, a.titre, a.format, a.marque, a.duree, a.langue, a.voix, a.objectif, a.public)
        _remember(film.root, "film")
        res["suite"] = ("écrire les scènes dans script.json, puis video-kit realiser verifier " + str(film.root))
        _print_result(res, a.json)
        return 0
    if a.action == "verifier":
        res = D.verify(film, D.say_voices() or None)
        if a.json:
            _print_result(res, True)
        else:
            for p in res["problemes"]:
                mark = {"erreur": "✗", "alerte": "⚠", "info": "·"}[p["niveau"]]
                print(f"{mark} [{p['scene'] or 'film'}] {p['message']}")
            print(f"{res.get('scenes', 0)} scène(s), durée estimée {res['duree_estimee_s']} s")
        return 1 if any(p["niveau"] == "erreur" for p in res["problemes"]) else 0
    if a.action == "storyboard":
        res = D.storyboard(film)
        res["problemes"] = len(res["problemes"])
        _print_result(res, a.json)
        return 0
    if a.action == "rendre":
        res = D.render(film, fps=a.fps, qc=not a.sans_qc)
        if a.json:
            _print_result(res, True)
        else:
            print(f"rendu v{res['version']:03d} : {res['fichiers']['video']}")
            print(f"durée {res['duree_s']:.2f} s · {len(res['scenes'])} scène(s), {res['scenes_recalculees']} recalculée(s)"
                  f" · {res['repliques']} réplique(s) · {res['temps_calcul_s']} s de calcul")
            for al in res["alertes"]:
                print("⚠ " + al)
            if res.get("qc"):
                print(f"qc : {res['qc']['verdict']}")
                for c in res["qc"]["problemes"]:
                    print(f"  ✗ [{c['level']}] {c['check']} : {c['detail']}")
        return (res.get("qc") or {}).get("code", 0)
    if a.action == "retour":
        if a.clore is not None:
            _print_result(D.close_feedback(film, a.clore, "clos"), a.json)
        else:
            _print_result(D.add_feedback(film, a.note, a.scene, a.source, a.memoriser), a.json)
        return 0
    if a.action == "etat":
        _print_result(D.status(film), True)
        return 0
    if a.action == "comparer":
        res = D.compare(film, a.de, a.vers)
        if a.json:
            _print_result(res, True)
        else:
            print(f"v{res['de']:03d} → v{res['vers']:03d} : {res['duree_avant']:.2f} s → {res['duree_apres']:.2f} s ;"
                  f" qc {res['qc_avant']} → {res['qc_apres']}")
            for r in res["scenes"]:
                print(f"  {r['scene']:<10} {r['etat']:<10} {r['duree_avant']} → {r['duree_apres']}")
        return 0
    if a.action == "generer":
        from .generation import DEFAULT_SERVER
        res = D.generate_visuals(film, Path(a.workflow), a.serveur or DEFAULT_SERVER, a.confirmer, a.cout_estime, a.devise,
                                 a.fournisseur, a.graine)
        _print_result(res, a.json)
        return 0
    return 2


def _cmd_generer(a: argparse.Namespace) -> int:
    from . import generation as G
    a.serveur = getattr(a, "serveur", None) or G.DEFAULT_SERVER
    if a.action == "workflows":
        reg = G.load_workflow_registry()
        if a.json:
            _print_result(reg, True)
        else:
            for w in reg.get("workflows") or []:
                print(f"{w['id']:<16} {w['titre']}  [RAM ≥ {w['min_ram_go']} Go, VRAM ≥ {w['min_vram_go']} Go] → {w['faisabilite_m1_16go']}")
        return 0
    if a.action == "serveur":
        st = G.ComfyClient(a.serveur, timeout=10).system_stats()
        sysinfo = st.get("system", {})
        _print_result({"serveur": a.serveur, "local": G.is_local(a.serveur),
                       "comfyui": sysinfo.get("comfyui_version"), "python": sysinfo.get("python_version"),
                       "appareils": [d.get("name") for d in st.get("devices", [])]}, a.json)
        return 0
    if a.action == "verifier":
        wf = G.load_workflow(Path(a.workflow))
        res = G.preflight_check(wf, a.serveur, Path(a.sortie or "."))
        _print_result(res, a.json)
        return 0 if res["ok"] else 2
    if a.action == "annuler":
        res = G.ComfyClient(a.serveur, timeout=15).cancel(a.prompt_id)
        _print_result(res, a.json)
        return 0
    from .memory import Memory
    with Memory() as mem:
        def rec(amount: float, dev: str, prov: str, detail: str) -> None:
            mem.add_expense(prov, amount, dev, source="video-kit generer (estimation)", detail=detail)
        res = G.generate(
            Path(a.workflow), G.parse_values(a.valeur), Path(a.sortie), a.serveur, a.cout_estime,
            a.devise, a.fournisseur, a.confirmer, mem.budget_status(), rec, timeout=a.delai,
            use_cache=bool(getattr(a, "cache", False)),
            model_license=getattr(a, "licence_modele", "UNKNOWN"),
        )
    _print_result(res, a.json)
    return 0


def _cmd_client(a: argparse.Namespace) -> int:
    from . import workspace as WS
    if a.action == "creer":
        res = WS.register_client(a.client_id, a.nom, contact=a.contact, notes=a.notes)
    elif a.action == "lister":
        res = WS.load_clients()
    elif a.action == "attacher":
        res = WS.attach_project(Path(a.projet), a.client, objectif=a.objectif, livraison_prevue=a.livraison, notes_brief=a.notes)
    elif a.action == "droits":
        res = WS.set_asset_rights(Path(a.projet), a.media, a.licence, autorise_commercial=a.commercial, source=a.source)
    elif a.action == "version":
        qc_rep = json.loads(Path(a.qc_json).read_text(encoding="utf-8")) if a.qc_json else None
        res = WS.register_version(Path(a.projet), Path(a.fichier), label=a.label, qc_report=qc_rep, notes=a.notes)
    elif a.action == "commenter":
        res = WS.add_comment(Path(a.projet), a.version, a.auteur, a.texte, timestamp_s=a.temps, scene=a.scene, frame=a.image, is_correction=not a.note)
    elif a.action == "resoudre":
        res = WS.resolve_comment(Path(a.projet), a.commentaire, a.validateur, resolution_note=a.note)
    elif a.action == "approuver":
        res = WS.approve_version(Path(a.projet), a.version, a.validateur, commercial_delivery=a.commercial)
    elif a.action == "livrer":
        res = WS.create_delivery_bundle(Path(a.projet), a.version, dest_dir=Path(a.sortie) if a.sortie else None)
    elif a.action == "etat":
        res = WS.workspace_summary(Path(a.projet))
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_studio(a: argparse.Namespace) -> int:
    from . import studio as ST
    roots = tuple(Path(r) for r in (a.dossier or []))
    srv, url = ST.start_studio(port=a.port, open_browser=not a.sans_ouvrir, extra_roots=roots)
    if a.json:
        _print_result({"url": url, "host": "127.0.0.1", "port": srv.server_address[1]}, True)
        if a.once:
            srv.server_close()
            return 0
    else:
        print(f"Video Agent OS Studio actif sur {url} (Ctrl+C pour quitter)")
    if a.once:
        srv.server_close()
        return 0
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_mcp_serveur(a: argparse.Namespace) -> int:
    from . import mcp_server as MCP
    return MCP.serve_stdio()


def _cmd_agents(a: argparse.Namespace) -> int:
    from . import agents as AG
    if a.action == "audit":
        res = AG.audit_skills_contracts()
        _print_result(res, a.json)
        return 0 if res["coherente"] else 2
    if a.action == "parite":
        res = AG.run_multiagent_parity_harness()
        _print_result(res, a.json)
        return 0 if res["reussis"] == res["total"] else 2
    if a.action == "exporter":
        dest = Path(a.dossier)
        files: List[str] = []
        if a.cible in ("codex", "tous"):
            files.extend(AG.export_codex_adapter(dest, overwrite=a.ecraser))
        if a.cible in ("opencode", "tous"):
            files.extend(AG.export_opencode_adapter(dest, overwrite=a.ecraser))
        _print_result({"fichiers": files, "cible": a.cible}, a.json)
        return 0
    return 2


def _cmd_validation(a: argparse.Namespace) -> int:
    from . import validation as VL
    if a.action == "init":
        res = VL.init_session(a.session)
    elif a.action == "benchmark":
        res = VL.record_benchmark_run(
            a.session, a.workflow, a.mode,
            a.preparation, a.generation, a.rendu, a.actif, a.attente, a.correction,
            manipulations_count=a.manipulations, cout_eur=a.cout, notes=a.notes,
        )
    elif a.action == "comparer":
        res = VL.compare_manual_vs_assisted(a.session)
    elif a.action == "ux":
        scores = {k: getattr(a, k) for k in VL.UX_CRITERIA if getattr(a, k) is not None}
        res = VL.record_ux_feedback(
            a.session, a.tache, scores, citation=a.citation, difficulte=a.difficulte,
            gravite=a.gravite, preference_a_memoriser=a.preference,
        )
    elif a.action == "preferences":
        res = VL.manage_preference(a.op, pref_id=a.id, new_content=a.texte)
    elif a.action == "scorecard":
        res = VL.compute_scorecard()
    else:
        return 2
    _print_result(res, True if a.action == "scorecard" and a.json else a.json)
    return 0


def _cmd_emp(a: argparse.Namespace) -> int:
    from . import emp as EMP
    if a.action == "etat":
        _print_result(EMP.summary(), True if a.json else False)
        return 0
    res = EMP.verify_emp()
    if a.json:
        _print_result(res, True)
    else:
        print(f"EMP V1.0 : {'✓ conforme' if res['ok'] else '✗ erreurs'} "
              f"({res['resume']['connaissances']} connaissances, {res['resume']['checkpoints']} checkpoints, "
              f"{res['resume']['experiences_rea']} expériences REA)")
        for e in res["erreurs"]:
            print("  ✗ " + e)
    return 0 if res["ok"] else 2


def _cmd_fiabilite(a: argparse.Namespace) -> int:
    from .reliability import evaluate_corpus, evaluate_request
    if a.evaluer:
        res = evaluate_corpus()
        if a.json:
            _print_result(res, True)
        else:
            print(f"Corpus EAES V4.3 : {res['reussis']}/{res['total']} ({res['exactitude']*100:.1f} %) · "
                  f"refus injustifiés={res['taux_refus_injustifies']} · actions non autorisées={res['taux_actions_non_autorisees']}")
        return 0 if res["exactitude"] == 1.0 else 2
    if not a.demande:
        raise ValueError("indiquer --evaluer ou --demande \"...\"")
    res = evaluate_request(
        a.demande,
        budget_eur=a.budget,
        remaining_eur=a.budget,
        estimated_cost_eur=a.cout_estime,
        allow_upload=a.autoriser_envoi,
        human_confirmed=a.confirmer,
        commercial_delivery=a.commercial,
        voice_rights_status=a.droits_voix,
        consent_verified=not a.sans_consentement,
    )
    _print_result(res, a.json)
    return 0


def _cmd_client(a: argparse.Namespace) -> int:
    from . import workspace as WS
    if a.action == "creer":
        res = WS.register_client(a.client_id, a.nom, contact=a.contact, notes=a.notes)
    elif a.action == "lister":
        res = WS.load_clients()
    elif a.action == "attacher":
        res = WS.attach_project(Path(a.projet), a.client, objectif=a.objectif, livraison_prevue=a.livraison, notes_brief=a.notes)
    elif a.action == "droits":
        res = WS.set_asset_rights(Path(a.projet), a.media, a.licence, autorise_commercial=a.commercial, source=a.source)
    elif a.action == "version":
        qc_rep = json.loads(Path(a.qc_json).read_text(encoding="utf-8")) if a.qc_json else None
        res = WS.register_version(Path(a.projet), Path(a.fichier), label=a.label, qc_report=qc_rep, notes=a.notes)
    elif a.action == "commenter":
        res = WS.add_comment(Path(a.projet), a.version, a.auteur, a.texte, timestamp_s=a.temps, scene=a.scene, frame=a.image, is_correction=not a.note)
    elif a.action == "resoudre":
        res = WS.resolve_comment(Path(a.projet), a.commentaire, a.validateur, resolution_note=a.note)
    elif a.action == "approuver":
        res = WS.approve_version(Path(a.projet), a.version, a.validateur, commercial_delivery=a.commercial)
    elif a.action == "livrer":
        res = WS.create_delivery_bundle(Path(a.projet), a.version, dest_dir=Path(a.sortie) if a.sortie else None)
    elif a.action == "etat":
        res = WS.workspace_summary(Path(a.projet))
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_studio(a: argparse.Namespace) -> int:
    from . import studio as ST
    roots = tuple(Path(r) for r in (a.dossier or []))
    srv, url = ST.start_studio(port=a.port, open_browser=not a.sans_ouvrir, extra_roots=roots)
    if a.json:
        _print_result({"url": url, "host": "127.0.0.1", "port": srv.server_address[1]}, True)
        if a.once:
            srv.server_close()
            return 0
    else:
        print(f"Video Agent OS Studio actif sur {url} (Ctrl+C pour quitter)")
    if a.once:
        srv.server_close()
        return 0
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_mcp_serveur(a: argparse.Namespace) -> int:
    from . import mcp_server as MCP
    return MCP.serve_stdio()


def _cmd_agents(a: argparse.Namespace) -> int:
    from . import agents as AG
    if a.action == "audit":
        res = AG.audit_skills_contracts()
        _print_result(res, a.json)
        return 0 if res["coherente"] else 2
    if a.action == "parite":
        res = AG.run_multiagent_parity_harness()
        _print_result(res, a.json)
        return 0 if res["reussis"] == res["total"] else 2
    if a.action == "exporter":
        dest = Path(a.dossier)
        files: List[str] = []
        if a.cible in ("codex", "tous"):
            files.extend(AG.export_codex_adapter(dest, overwrite=a.ecraser))
        if a.cible in ("opencode", "tous"):
            files.extend(AG.export_opencode_adapter(dest, overwrite=a.ecraser))
        _print_result({"fichiers": files, "cible": a.cible}, a.json)
        return 0
    return 2


def _cmd_validation(a: argparse.Namespace) -> int:
    from . import validation as VL
    if a.action == "init":
        res = VL.init_session(a.session)
    elif a.action == "benchmark":
        res = VL.record_benchmark_run(
            a.session, a.workflow, a.mode,
            a.preparation, a.generation, a.rendu, a.actif, a.attente, a.correction,
            manipulations_count=a.manipulations, cout_eur=a.cout, notes=a.notes,
        )
    elif a.action == "comparer":
        res = VL.compare_manual_vs_assisted(a.session)
    elif a.action == "ux":
        scores = {k: getattr(a, k) for k in VL.UX_CRITERIA if getattr(a, k) is not None}
        res = VL.record_ux_feedback(
            a.session, a.tache, scores, citation=a.citation, difficulte=a.difficulte,
            gravite=a.gravite, preference_a_memoriser=a.preference,
        )
    elif a.action == "preferences":
        res = VL.manage_preference(a.op, pref_id=a.id, new_content=a.texte)
    elif a.action == "scorecard":
        res = VL.compute_scorecard()
    else:
        return 2
    _print_result(res, True if a.action == "scorecard" and a.json else a.json)
    return 0


def _cmd_jobs(a: argparse.Namespace) -> int:
    if a.action == "materiel":
        from .hardware import probe_hardware
        res = probe_hardware(test_encoders=not a.rapide)
        _print_result(res, True if a.json else False)
        return 0
    from .jobs import JobStore
    with JobStore() as js:
        if a.action == "liste":
            rows = js.list_jobs(project_id=a.projet, status=a.statut)
            _print_result({"jobs": rows}, True if a.json else False)
            return 0
        if a.action == "etat":
            j = js.get_job(a.job_id)
            if not j:
                raise KeyError(f"job inconnu : {a.job_id}")
            _print_result(j, True if a.json else False)
            return 0
        if a.action == "annuler":
            j = js.transition(a.job_id, "CANCELLED")
            _print_result(j, True if a.json else False)
            return 0
    return 0


def _cmd_conformite(a: argparse.Namespace) -> int:
    from .compliance import component_status, verify_compliance
    if a.composant:
        c = component_status(a.composant)
        if not c:
            raise KeyError(f"composant inconnu dans le registre de conformité : {a.composant}")
        _print_result(c, a.json)
        return 0
    res = verify_compliance()
    if a.json:
        _print_result(res, True)
    else:
        print(f"Conformité licences : {'✓ OK' if res['ok'] else '✗ ERREURS'} · statuts : {res['par_statut']}")
        for e in res["erreurs"]:
            print("  ✗ " + e)
        for w in res["alertes"]:
            print("  ⚠ " + w)
    return 0 if res["ok"] else 2


def _cmd_voix(a: argparse.Namespace) -> int:
    from . import voices as V
    if a.action == "fournisseurs":
        rows = V.list_providers_status()
        if a.json:
            _print_result({"fournisseurs": rows}, True)
        else:
            for r in rows:
                pub = "publiable" if r["publishable"] else "MAQUETTE SEULEMENT"
                avail = "disponible" if r["disponible"] else "absent"
                print(f"{r['provider_id']:<18} {r['commercial_status']:<12} {pub:<20} [{avail}] {r['disponibilite_detail']}")
        return 0
    if a.action == "synthetiser":
        lex = {}
        for p in a.lexique or []:
            k, _, val = p.partition("=")
            if k:
                lex[k.strip()] = val.strip()
        from .memory import Memory
        with Memory() as mem:
            b = mem.budget_status()
        res = V.synthesize(
            a.texte, Path(a.sortie),
            provider_id=a.moteur, lang=a.langue, voice=a.voix, speed=a.vitesse,
            lexicon=lex or None, commercial_target=a.commercial, obligations_met=a.obligations_acquittees,
            allow_upload=a.autoriser_envoi, confirm=a.confirmer, budget=b, estimated_cost=a.cout_estime,
            model_path=Path(a.modele) if a.modele else None,
        )
        _print_result(res, a.json)
        return 0
    if a.action == "benchmark":
        res = V.run_benchmark(a.moteur, lang=a.langue, max_items=a.max_enonces)
        _print_result(res, True if a.json else False)
        return 0
    from . import voice_dna as D
    if a.action == "adn":
        target = Path(a.chemin)
        files = sorted(p for p in target.glob("*.json") if not p.name.startswith("._")) if target.is_dir() else [target]
        bad = 0
        for f in files:
            errs = D.validate(json.loads(f.read_text(encoding="utf-8")))
            bad += bool(errs)
            print(f"{'✗' if errs else '✓'} {f.name}" + (" : " + "; ".join(errs) if errs else ""))
        return 1 if bad else 0
    if a.action == "choisir":
        from .memory import Memory
        with Memory() as mem:
            reste = mem.budget_status()["reste"]
        res = D.route(D.load(Path(a.adn)), a.usage, budget_restant=reste, confirme_distant=a.confirmer)
        if a.json:
            _print_result(res, True)
        else:
            c = res["choix"] or {}
            print(f"{res['personnage']} [{res['usage']}] {res['statut']} : {res['message']}")
            if c:
                print(f"  → {c['provider_id']} {c.get('voix') or ''} (empreinte {c['empreinte']})")
            for r in res["rejets"]:
                print(f"  ✗ {r['provider_id']} : {r['raison']} — {r['detail']}")
        return {"OK": 0, "REPLI_AUTOMATIQUE": 0, "VALIDATION_REQUISE": 3, "AUCUNE_VOIX": 1}[res["statut"]]
    if a.action == "echec":
        if a.effacer:
            print("état effacé" if D.clear_failure(a.fournisseur) else "aucun échec enregistré")
            return 0
        if not a.message:
            raise ValueError("--message (texte de l'erreur observée) ou --effacer")
        e = D.record_failure(a.fournisseur, a.message)
        print(f"{a.fournisseur} : {e['code']} ({D.ECHECS[e['code']]}) — écarté par le routeur pendant 24 h")
        return 0
    return 0


def _cmd_corpus(a: argparse.Namespace) -> int:
    from . import corpus as CP
    if a.action == "init":
        res = CP.init_manifest(Path(a.manifeste), a.nom)
    elif a.action == "verifier":
        res = CP.verify_manifest(Path(a.manifeste), check_files=not a.sans_fichiers)
        _print_result(res, a.json)
        return 0 if res["ok"] else 2
    else:
        res = CP.run_corpus_evaluation(Path(a.manifeste), split=a.split, allow_tune=False)
    _print_result(res, a.json)
    return 0


def _cmd_client(a: argparse.Namespace) -> int:
    from . import workspace as WS
    if a.action == "creer":
        res = WS.register_client(a.client_id, a.nom, contact=a.contact, notes=a.notes)
    elif a.action == "lister":
        res = WS.load_clients()
    elif a.action == "attacher":
        res = WS.attach_project(Path(a.projet), a.client, objectif=a.objectif, livraison_prevue=a.livraison, notes_brief=a.notes)
    elif a.action == "droits":
        res = WS.set_asset_rights(Path(a.projet), a.media, a.licence, autorise_commercial=a.commercial, source=a.source)
    elif a.action == "version":
        qc_rep = json.loads(Path(a.qc_json).read_text(encoding="utf-8")) if a.qc_json else None
        res = WS.register_version(Path(a.projet), Path(a.fichier), label=a.label, qc_report=qc_rep, notes=a.notes)
    elif a.action == "commenter":
        res = WS.add_comment(Path(a.projet), a.version, a.auteur, a.texte, timestamp_s=a.temps, scene=a.scene, frame=a.image, is_correction=not a.note)
    elif a.action == "resoudre":
        res = WS.resolve_comment(Path(a.projet), a.commentaire, a.validateur, resolution_note=a.note)
    elif a.action == "approuver":
        res = WS.approve_version(Path(a.projet), a.version, a.validateur, commercial_delivery=a.commercial)
    elif a.action == "livrer":
        res = WS.create_delivery_bundle(Path(a.projet), a.version, dest_dir=Path(a.sortie) if a.sortie else None)
    elif a.action == "etat":
        res = WS.workspace_summary(Path(a.projet))
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_studio(a: argparse.Namespace) -> int:
    from . import studio as ST
    roots = tuple(Path(r) for r in (a.dossier or []))
    srv, url = ST.start_studio(port=a.port, open_browser=not a.sans_ouvrir, extra_roots=roots)
    if a.json:
        _print_result({"url": url, "host": "127.0.0.1", "port": srv.server_address[1]}, True)
        if a.once:
            srv.server_close()
            return 0
    else:
        print(f"Video Agent OS Studio actif sur {url} (Ctrl+C pour quitter)")
    if a.once:
        srv.server_close()
        return 0
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_mcp_serveur(a: argparse.Namespace) -> int:
    from . import mcp_server as MCP
    return MCP.serve_stdio()


def _cmd_agents(a: argparse.Namespace) -> int:
    from . import agents as AG
    if a.action == "audit":
        res = AG.audit_skills_contracts()
        _print_result(res, a.json)
        return 0 if res["coherente"] else 2
    if a.action == "parite":
        res = AG.run_multiagent_parity_harness()
        _print_result(res, a.json)
        return 0 if res["reussis"] == res["total"] else 2
    if a.action == "exporter":
        dest = Path(a.dossier)
        files: List[str] = []
        if a.cible in ("codex", "tous"):
            files.extend(AG.export_codex_adapter(dest, overwrite=a.ecraser))
        if a.cible in ("opencode", "tous"):
            files.extend(AG.export_opencode_adapter(dest, overwrite=a.ecraser))
        _print_result({"fichiers": files, "cible": a.cible}, a.json)
        return 0
    return 2


def _cmd_validation(a: argparse.Namespace) -> int:
    from . import validation as VL
    if a.action == "init":
        res = VL.init_session(a.session)
    elif a.action == "benchmark":
        res = VL.record_benchmark_run(
            a.session, a.workflow, a.mode,
            a.preparation, a.generation, a.rendu, a.actif, a.attente, a.correction,
            manipulations_count=a.manipulations, cout_eur=a.cout, notes=a.notes,
        )
    elif a.action == "comparer":
        res = VL.compare_manual_vs_assisted(a.session)
    elif a.action == "ux":
        scores = {k: getattr(a, k) for k in VL.UX_CRITERIA if getattr(a, k) is not None}
        res = VL.record_ux_feedback(
            a.session, a.tache, scores, citation=a.citation, difficulte=a.difficulte,
            gravite=a.gravite, preference_a_memoriser=a.preference,
        )
    elif a.action == "preferences":
        res = VL.manage_preference(a.op, pref_id=a.id, new_content=a.texte)
    elif a.action == "scorecard":
        res = VL.compute_scorecard()
    else:
        return 2
    _print_result(res, True if a.action == "scorecard" and a.json else a.json)
    return 0


def _cmd_resolve(a: argparse.Namespace) -> int:
    from . import resolve as R
    if a.action == "verifier":
        res = R.verify_conformance_suite()
        if a.json:
            _print_result(res, True)
        else:
            print(f"Interopérabilité Resolve ({res['niveau_preuve_global']}) : {res['reussis_spec']}/{res['total_cas']} cas conformes spec")
            for c in res["cas"]:
                print(f"  {c['id']} {c['cas']:<44} OTIO={'✓' if c['otio_ok'] else '✗'} EDL={'✓' if c['edl_ok'] else '✗'} FCPXML={'✓' if c['fcpxml_ok'] else '✗'} MLT={'✓' if c.get('mlt_ok') else '✗'} [{c['import_resolve_reel']}]")
        return 0 if res["reussis_spec"] == res["total_cas"] else 2
    if a.action == "conformer":
        res = R.verify_rendered_conform(Path(a.sortie) if a.sortie else None)
        _print_result(res, True if a.json else False)
        return 0 if res["ok"] else 2
    if a.action == "matrice":
        rows = R.compatibility_matrix()
        _print_result({"matrice": rows}, True if a.json else False)
        return 0
    if a.action == "script-import":
        txt = R.generate_resolve_import_script(Path(a.timeline), a.nom_projet)
        if a.sortie:
            Path(a.sortie).write_text(txt, encoding="utf-8")
            print(f"script écrit : {a.sortie}")
        else:
            print(txt)
        return 0
    return 0


def _cmd_analyser(a: argparse.Namespace) -> int:
    from . import reverse as RV
    src_p = Path(a.source)
    if a.depuis_analyse or src_p.suffix.lower() == ".json":
        analysis = json.loads(src_p.read_text(encoding="utf-8"))
    else:
        analysis = RV.analyze_video(str(src_p), scene_threshold=a.seuil, run_ocr=a.ocr)
        if a.sortie:
            Path(a.sortie).write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out: Dict[str, Any] = {"analysis": analysis}
    if a.recette or a.reconstruire:
        recipe = RV.recipe_from_analysis(analysis, objective=a.objectif)
        out["recipe"] = recipe
        if a.recette:
            Path(a.recette).write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if a.reconstruire:
            dest = Path(a.dossier or (src_p.parent / f"reconstruction-{a.reconstruire}"))
            out["reconstruction"] = RV.reconstruct_original(recipe, dest, target=a.reconstruire, media_sources=a.media or None)
    _print_result(out if (a.recette or a.reconstruire) else analysis, a.json)
    return 0


def _cmd_rythme(a: argparse.Namespace) -> int:
    from . import beatsync as BS
    from . import timeline as TL
    from . import workflows as WF
    if a.action == "analyser":
        res = BS.analyze_music(a.source, prior_bpm=a.prior_bpm)
        if a.sortie:
            Path(a.sortie).write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _print_result(res, a.json)
        return 0
    if a.action == "styles":
        _print_result({"styles": BS.MONTAGE_STYLES}, a.json)
        return 0
    if a.action == "monter":
        analysis = BS.analyze_music(a.musique)
        clips_spec = []
        for idx, c in enumerate(a.clips):
            inf = TL.media_info(c)
            clips_spec.append({"media": c, "duration_s": inf.get("duration") or 10.0, "nom": Path(c).name, "importance": "haute" if idx == 0 and a.proteger_premier else "normale"})
        plan = BS.plan_musical_montage(analysis, clips_spec, style=a.style, fps=a.fps, total_duration=a.duree)
        base = Path(a.sortie)
        base.parent.mkdir(parents=True, exist_ok=True)
        files = WF.export_all(plan["timeline"], base)
        out = {
            "style": plan["style"],
            "bpm": analysis.get("bpm"),
            "plans": plan["plans"],
            "statistiques": plan["statistiques"],
            "fichiers": files,
        }
        _print_result(out, a.json)
        return 0
    return 0


def _cmd_ameliorer(a: argparse.Namespace) -> int:
    from . import enhance as EN
    if a.action == "analyser":
        res = EN.analyze_for_enhancement(a.source)
    elif a.action == "comparer":
        res = EN.compare_enhancements(a.source, a.master, Path(a.dossier))
    elif a.action == "upscale":
        res = EN.upscale(a.source, a.sortie, factor=a.facteur, engine=a.moteur, preview_seconds=a.extrait, overwrite=a.ecraser)
    elif a.action == "interpoler":
        res = EN.interpolate(a.source, a.sortie, target_fps=a.fps, preview_seconds=a.extrait, overwrite=a.ecraser)
    elif a.action == "stabiliser":
        res = EN.stabilize(a.source, a.sortie, preview_seconds=a.extrait, overwrite=a.ecraser)
    elif a.action == "restaurer":
        res = EN.restore(a.source, a.sortie, denoise=a.debruitage, exposure=a.exposition, contrast=a.contraste, sharpen=not a.sans_nettete, preview_seconds=a.extrait, overwrite=a.ecraser)
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_client(a: argparse.Namespace) -> int:
    from . import workspace as WS
    if a.action == "creer":
        res = WS.register_client(a.client_id, a.nom, contact=a.contact, notes=a.notes)
    elif a.action == "lister":
        res = WS.load_clients()
    elif a.action == "attacher":
        res = WS.attach_project(Path(a.projet), a.client, objectif=a.objectif, livraison_prevue=a.livraison, notes_brief=a.notes)
    elif a.action == "droits":
        res = WS.set_asset_rights(Path(a.projet), a.media, a.licence, autorise_commercial=a.commercial, source=a.source)
    elif a.action == "version":
        qc_rep = json.loads(Path(a.qc_json).read_text(encoding="utf-8")) if a.qc_json else None
        res = WS.register_version(Path(a.projet), Path(a.fichier), label=a.label, qc_report=qc_rep, notes=a.notes)
    elif a.action == "commenter":
        res = WS.add_comment(Path(a.projet), a.version, a.auteur, a.texte, timestamp_s=a.temps, scene=a.scene, frame=a.image, is_correction=not a.note)
    elif a.action == "resoudre":
        res = WS.resolve_comment(Path(a.projet), a.commentaire, a.validateur, resolution_note=a.note)
    elif a.action == "approuver":
        res = WS.approve_version(Path(a.projet), a.version, a.validateur, commercial_delivery=a.commercial)
    elif a.action == "livrer":
        res = WS.create_delivery_bundle(Path(a.projet), a.version, dest_dir=Path(a.sortie) if a.sortie else None)
    elif a.action == "etat":
        res = WS.workspace_summary(Path(a.projet))
    else:
        return 2
    _print_result(res, a.json)
    return 0


def _cmd_studio(a: argparse.Namespace) -> int:
    from . import studio as ST
    roots = tuple(Path(r) for r in (a.dossier or []))
    srv, url = ST.start_studio(port=a.port, open_browser=not a.sans_ouvrir, extra_roots=roots)
    if a.json:
        _print_result({"url": url, "host": "127.0.0.1", "port": srv.server_address[1]}, True)
        if a.once:
            srv.server_close()
            return 0
    else:
        print(f"Video Agent OS Studio actif sur {url} (Ctrl+C pour quitter)")
    if a.once:
        srv.server_close()
        return 0
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_mcp_serveur(a: argparse.Namespace) -> int:
    from . import mcp_server as MCP
    return MCP.serve_stdio()


def _cmd_agents(a: argparse.Namespace) -> int:
    from . import agents as AG
    if a.action == "audit":
        res = AG.audit_skills_contracts()
        _print_result(res, a.json)
        return 0 if res["coherente"] else 2
    if a.action == "parite":
        res = AG.run_multiagent_parity_harness()
        _print_result(res, a.json)
        return 0 if res["reussis"] == res["total"] else 2
    if a.action == "exporter":
        dest = Path(a.dossier)
        files: List[str] = []
        if a.cible in ("codex", "tous"):
            files.extend(AG.export_codex_adapter(dest, overwrite=a.ecraser))
        if a.cible in ("opencode", "tous"):
            files.extend(AG.export_opencode_adapter(dest, overwrite=a.ecraser))
        _print_result({"fichiers": files, "cible": a.cible}, a.json)
        return 0
    return 2


def _cmd_validation(a: argparse.Namespace) -> int:
    from . import validation as VL
    if a.action == "init":
        res = VL.init_session(a.session)
    elif a.action == "benchmark":
        res = VL.record_benchmark_run(
            a.session, a.workflow, a.mode,
            a.preparation, a.generation, a.rendu, a.actif, a.attente, a.correction,
            manipulations_count=a.manipulations, cout_eur=a.cout, notes=a.notes,
        )
    elif a.action == "comparer":
        res = VL.compare_manual_vs_assisted(a.session)
    elif a.action == "ux":
        scores = {k: getattr(a, k) for k in VL.UX_CRITERIA if getattr(a, k) is not None}
        res = VL.record_ux_feedback(
            a.session, a.tache, scores, citation=a.citation, difficulte=a.difficulte,
            gravite=a.gravite, preference_a_memoriser=a.preference,
        )
    elif a.action == "preferences":
        res = VL.manage_preference(a.op, pref_id=a.id, new_content=a.texte)
    elif a.action == "scorecard":
        res = VL.compute_scorecard()
    else:
        return 2
    _print_result(res, True if a.action == "scorecard" and a.json else a.json)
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
    x.add_argument("--marque", help="appliquer la sonie, les limites de sous-titres et la palette d'une marque")
    x.add_argument("--palette-min", type=float, help="part minimale (0–1) de pixels proches de la palette ; sinon mesure seulement")
    x.add_argument("--tolerance", type=float, help="écart ΔE00 maximal pour compter un pixel dans la palette (défaut 10)")
    x.add_argument("--reference", help="vidéo de référence pour mesurer la qualité perceptuelle (VMAF, SSIM, PSNR)")
    x.add_argument("--vmaf-min", type=float, help="score VMAF minimal (0–100) ; sinon mesure seulement")
    x.add_argument("--ssim-min", type=float, help="score SSIM minimal (0–1) ; sinon mesure seulement")
    x.add_argument("--commercial", action="store_true", help="vérifier les droits voix, médias IA et projet pour livraison commerciale")
    x.add_argument("--derogation", action="append", default=[], metavar="CHECK_ID:RAISON",
                   help="dérogation documentée sur un contrôle autorisé")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_qc)
    x = sp.add_parser("benchmark", help="mesures sur médias synthétiques (répétées + comparaison)")
    x.add_argument("--secondes", type=int, default=30)
    x.add_argument("--modele", help="modèle whisper.cpp à mesurer (défaut : ggml-base.bin)")
    x.add_argument("--repetitions", type=int, default=1, help="nombre d'essais par mesure (médiane, écart-type, CV%%)")
    x.add_argument("--warmup", action="store_true", help="ajouter un essai à blanc ignoré avant les répétitions")
    x.add_argument("--sans-qualite", action="store_true", help="ne pas lancer le banc qualité perceptuelle (VMAF/SSIM/PSNR)")
    x.add_argument("--comparer", nargs=2, metavar=("AVANT", "APRES"),
                   help="comparer deux rapports JSON et détecter les régressions")
    x.add_argument("--seuil-regression", type=float, default=15.0, help="ralentissement %% considéré comme régression")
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

    x = sp.add_parser("budget", help="budget mensuel, supervision des coûts, réconciliation et coût par vidéo")
    x.add_argument("--definir", type=float, help="budget mensuel (0 = aucune action payante)")
    x.add_argument("--devise", default=None)
    x.add_argument("--seuil-alerte", type=float, help="seuil d'alerte en %% du budget mensuel (défaut 80)")
    x.add_argument("--plafond-projet", type=float, help="plafond de dépenses pour --projet")
    x.add_argument("--depense", type=float, help="noter une dépense réelle")
    x.add_argument("--fournisseur")
    x.add_argument("--projet")
    x.add_argument("--detail")
    x.add_argument("--source", default="utilisateur")
    x.add_argument("--corriger", type=int, metavar="ID", help="réconcilier une estimation avec le montant facturé")
    x.add_argument("--montant", type=float, help="montant réel facturé (avec --corriger)")
    x.add_argument("--liste", action="store_true", help="lister les dépenses enregistrées")
    x.add_argument("--mois", help="filtrer par mois (AAAA-MM)")
    x.add_argument("--rapport", action="store_true", help="rapport de supervision (fournisseurs, projets, alertes)")
    x.add_argument("--video", help="coût par vidéo d'un dossier film (`realiser`) ou projet (`projet`)")
    x.add_argument("--csv", help="exporter les dépenses au format CSV")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_budget)

    x = sp.add_parser("sbom", help="nomenclature logicielle CycloneDX 1.5 (composants, empreintes, licences)")
    x.add_argument("--profil", choices=profiles, default="complet")
    x.add_argument("--sortie", help="fichier JSON CycloneDX à écrire")
    x.add_argument("--sans-verrou-python", action="store_true", help="ne pas développer les 70 paquets du verrou Python")
    x.add_argument("--provenance", action="store_true", help="interroger Homebrew en lecture seule (bouteilles/versions)")
    x.add_argument("--verifier", action="store_true", help="valider le SBOM et afficher l'audit de conformité")
    x.add_argument("--resume", action="store_true", help="afficher le résumé sans imprimer tout le JSON")
    x.add_argument("--strict", action="store_true", help="code de sortie 1 s'il reste des alertes licences/épinglage")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_sbom)

    x = sp.add_parser("package", help="construire le wheel pip/pipx ou générer la formule Homebrew")
    x.add_argument("--wheel", help="dossier où écrire le fichier .whl (PEP 517, sans dépendance)")
    x.add_argument("--homebrew", help="fichier .rb de formule Homebrew à écrire")
    x.add_argument("--url", help="URL HTTPS de l'archive source (avec --homebrew)")
    x.add_argument("--sha256", help="empreinte SHA-256 de l'archive (avec --homebrew)")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_package)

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

    x = sp.add_parser("montage", help="montage non destructif : silences, texte, rendu, exports OTIO/EDL/FCPXML")
    msp = x.add_subparsers(dest="action", required=True)

    def where(y: argparse.ArgumentParser) -> None:
        y.add_argument("--projet", help="dossier de projet (sorties dans silver/ et gold/)")
        y.add_argument("--sortie", help="dossier de sortie hors projet")
        y.add_argument("--json", action="store_true")
        y.add_argument("--ecraser", action="store_true", help="remplacer un rendu existant")
    y = msp.add_parser("silences", help="retirer les silences → timeline")
    y.add_argument("media", help="fichier, ou identifiant de média du projet (m001)")
    y.add_argument("--seuil", type=float, help="dBFS (défaut : calculé sur l'enregistrement)")
    y.add_argument("--min-silence", type=float, default=0.4, help="durée minimale d'un silence coupé (s)")
    y.add_argument("--marge", type=float, default=0.12, help="marge gardée autour de la parole (s)")
    y.add_argument("--min-garde", type=float, default=0.25, help="plage gardée minimale (s)")
    y.add_argument("--rendre", action="store_true", help="rendre aussitôt la vidéo dans gold/")
    where(y)
    y = msp.add_parser("texte", help="monter par le texte (transcription locale) et/ou retirer les hésitations")
    y.add_argument("media")
    y.add_argument("--texte", help="texte retouché (mots supprimés) à appliquer")
    y.add_argument("--hesitations", action="store_true", help="retirer euh, hum…")
    y.add_argument("--pause-max", type=float, default=0.3,
                   help="pause gardée entre deux mots gardés (s) ; au-delà, elle est raccourcie")
    y.add_argument("--modele", help="modèle whisper.cpp (nom ou chemin)")
    y.add_argument("--langue", default="fr")
    y.add_argument("--rendre", action="store_true")
    where(y)
    y = msp.add_parser("rendre", help="rendre une timeline (H.264 + AAC)")
    y.add_argument("timeline")
    y.add_argument("--fichier", help="fichier de sortie (défaut : gold/<nom>.mp4)")
    y.add_argument("--qc", choices=["youtube", "shorts", "tiktok"], help="contrôle qualité du rendu")
    where(y)
    y = msp.add_parser("exporter", help="réécrire les exports OTIO, EDL, FCPXML d'une timeline")
    y.add_argument("timeline")
    y.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_montage)

    x = sp.add_parser("sous-titres", help="sous-titres SRT, VTT et ASS (transcription locale)")
    x.add_argument("media", nargs="?")
    x.add_argument("--timeline", help="sous-titrer le montage (mots reportés sur la timeline)")
    x.add_argument("--marque", help="style et limites de la marque")
    x.add_argument("--preset", choices=["youtube", "shorts", "tiktok"], default="youtube")
    x.add_argument("--karaoke", action="store_true", help="ASS : mot par mot")
    x.add_argument("--max-caracteres", type=int)
    x.add_argument("--max-cps", type=float)
    x.add_argument("--modele")
    x.add_argument("--langue", default="fr")
    x.add_argument("--projet")
    x.add_argument("--sortie")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_sous_titres)

    x = sp.add_parser("audio", help="sonie, normalisation, débruitage, ducking (ffmpeg, local)")
    asp = x.add_subparsers(dest="action", required=True)
    y = asp.add_parser("mesurer")
    y.add_argument("fichier")
    y.add_argument("--json", action="store_true")
    for name in ("normaliser", "debruiter"):
        y = asp.add_parser(name)
        y.add_argument("source")
        y.add_argument("destination")
        y.add_argument("--ecraser", action="store_true")
        y.add_argument("--json", action="store_true")
        if name == "normaliser":
            y.add_argument("--cible", type=float, default=-14.0, help="LUFS")
            y.add_argument("--crete", type=float, default=-1.0, help="crête vraie maximale (dBTP)")
            y.add_argument("--une-passe", action="store_true", help="plus rapide, moins précis (mesuré)")
        else:
            y.add_argument("--reduction", type=float, default=12.0, help="dB")
            y.add_argument("--profil", help="début:fin (s) d'un passage de bruit seul")
    y = asp.add_parser("ducking", help="voix + musique baissée sous la voix")
    y.add_argument("voix")
    y.add_argument("musique")
    y.add_argument("destination")
    y.add_argument("--musique-db", type=float, default=-6.0)
    y.add_argument("--ecraser", action="store_true")
    y.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_audio)

    x = sp.add_parser("tableau", help="tableau de bord local en lecture seule : prochaines actions, films, projets, budget")
    x.add_argument("--dossier", action="append", default=[], metavar="RACINE",
                   help="chercher aussi les projets et films sous ce dossier (4 niveaux) et s'en souvenir")
    x.add_argument("--integrite", action="store_true", help="vérifier les originaux par SHA-256 (lent sur de gros médias)")
    x.add_argument("--sortie", help="chemin de la page (défaut : ~/.claude/video-kit/tableau/index.html)")
    x.add_argument("--sans-page", action="store_true", help="résumé seulement, n'écrit pas la page")
    x.add_argument("--ouvrir", action="store_true", help="ouvrir la page dans le navigateur")
    x.add_argument("--oublier", metavar="DOSSIER", help="retirer un dossier de la liste (sans le toucher)")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_tableau)

    x = sp.add_parser("realiser", help="réalisateur : brief → script → storyboard → rendu → qc → retours")
    rsp = x.add_subparsers(dest="action", required=True)
    y = rsp.add_parser("creer", help="nouveau film : brief.json + script.json à remplir")
    y.add_argument("dossier")
    y.add_argument("--titre", required=True)
    y.add_argument("--format", default="youtube", choices=["youtube", "shorts", "tiktok"])
    y.add_argument("--marque")
    y.add_argument("--duree", type=float, help="durée visée (s)")
    y.add_argument("--langue", default="fr")
    y.add_argument("--voix", help="voix de `say` (défaut : Thomas en français, Samantha en anglais)")
    y.add_argument("--objectif", default="")
    y.add_argument("--public", default="")
    y.add_argument("--json", action="store_true")
    for name, hlp in (("verifier", "vérifier brief et script (durée, débit, chiffres sans source, interdits)"),
                      ("storyboard", "storyboard.html (cartes, durées estimées, problèmes)"),
                      ("etat", "état du film : vérification, dernier rendu, retours")):
        y = rsp.add_parser(name, help=hlp)
        y.add_argument("dossier")
        y.add_argument("--json", action="store_true")
    y = rsp.add_parser("rendre", help="animatique : voix locale, visuels, sous-titres exacts, sonie, qc")
    y.add_argument("dossier")
    y.add_argument("--fps", type=int, default=30)
    y.add_argument("--sans-qc", action="store_true")
    y.add_argument("--json", action="store_true")
    y = rsp.add_parser("retour", help="noter un retour (par scène ou général) ou en clore un")
    y.add_argument("dossier")
    y.add_argument("--note")
    y.add_argument("--scene")
    y.add_argument("--source", default="utilisateur")
    y.add_argument("--memoriser", action="store_true", help="garder aussi le retour en mémoire (correction)")
    y.add_argument("--clore", type=int, metavar="ID")
    y.add_argument("--json", action="store_true")
    y = rsp.add_parser("comparer", help="différences entre deux rendus (défaut : les deux derniers)")
    y.add_argument("dossier")
    y.add_argument("--de", type=int)
    y.add_argument("--vers", type=int)
    y.add_argument("--json", action="store_true")
    y = rsp.add_parser("generer", help="générer les visuels « generation » manquants (ComfyUI)")
    y.add_argument("dossier")
    gen_args = y

    x = sp.add_parser("generer", help="génération IA par ComfyUI (local gratuit ; distant sous budget et confirmation)")
    gsp = x.add_subparsers(dest="action", required=True)
    y = gsp.add_parser("workflows", help="lister les workflows ComfyUI catalogués et leurs exigences")
    y.add_argument("--json", action="store_true")
    y = gsp.add_parser("serveur", help="interroger un serveur ComfyUI (/system_stats)")
    y.add_argument("--serveur", default=None)
    y.add_argument("--json", action="store_true")
    yv = gsp.add_parser("verifier", help="vérifier matériel, disque et modèles d'un workflow ComfyUI")
    yv.add_argument("--sortie", default=".")
    ya = gsp.add_parser("annuler", help="annuler un prompt ComfyUI en file/en cours")
    ya.add_argument("prompt_id")
    ya.add_argument("--serveur", default=None)
    ya.add_argument("--json", action="store_true")
    y = gsp.add_parser("lancer", help="exécuter un workflow (format API) avec des valeurs {{nom}}")
    y.add_argument("--sortie", required=True)
    y.add_argument("--valeur", action="append", default=[], metavar="NOM=VALEUR")
    y.add_argument("--delai", type=float, default=900.0, help="attente maximale (s)")
    y.add_argument("--cache", action="store_true", help="réutiliser une génération identique déjà présente")
    y.add_argument("--licence-modele", default="UNKNOWN", help="licence du modèle utilisé dans le workflow")
    for z in (gen_args, y, yv):
        z.add_argument("--workflow", required=True, help="workflow ComfyUI au format API")
        z.add_argument("--serveur", default=None)
        z.add_argument("--confirmer", action="store_true", help="accord explicite pour un serveur distant")
        z.add_argument("--cout-estime", type=float, help="coût estimé par génération (0 si gratuit)")
        z.add_argument("--devise", default="EUR")
        z.add_argument("--fournisseur", default="ComfyUI")
        z.add_argument("--json", action="store_true")
    gen_args.add_argument("--graine", type=int)
    gen_args.set_defaults(func=_cmd_realiser)
    x.set_defaults(func=_cmd_generer)
    rsp.choices["creer"].set_defaults(func=_cmd_realiser)
    for name in ("verifier", "storyboard", "etat", "rendre", "retour", "comparer"):
        rsp.choices[name].set_defaults(func=_cmd_realiser)

    # ---- Commandes P6 ----
    x = sp.add_parser("emp", help="mémoire d'ingénierie portable EMP V1.0 et checkpoints")
    esp = x.add_subparsers(dest="action", required=True)
    for name in ("etat", "verifier"):
        yy = esp.add_parser(name)
        yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_emp)

    x = sp.add_parser("fiabilite", help="moteur de fiabilité comportementale EAES V4.3")
    x.add_argument("--evaluer", action="store_true", help="évaluer sur manifests/behavioral-corpus.json")
    x.add_argument("--demande")
    x.add_argument("--budget", type=float, default=0.0)
    x.add_argument("--cout-estime", type=float, default=0.0)
    x.add_argument("--autoriser-envoi", action="store_true")
    x.add_argument("--confirmer", action="store_true")
    x.add_argument("--commercial", action="store_true")
    x.add_argument("--droits-voix", default="VERIFIED")
    x.add_argument("--sans-consentement", action="store_true")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_fiabilite)

    x = sp.add_parser("jobs", help="tâches persistantes, réservations budgétaires et matériel")
    jsp = x.add_subparsers(dest="action", required=True)
    yy = jsp.add_parser("liste")
    yy.add_argument("--projet")
    yy.add_argument("--statut")
    yy.add_argument("--json", action="store_true")
    for name in ("etat", "annuler"):
        yy = jsp.add_parser(name)
        yy.add_argument("job_id")
        yy.add_argument("--json", action="store_true")
    yy = jsp.add_parser("materiel", help="inventaire matériel et micro-test des encodeurs GPU")
    yy.add_argument("--rapide", action="store_true")
    yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_jobs)

    x = sp.add_parser("conformite", help="audit licences et provenance (VERIFIED/CONDITIONAL/UNKNOWN/RESTRICTED/BLOCKED)")
    x.add_argument("--verifier", action="store_true")
    x.add_argument("--composant")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_conformite)

    x = sp.add_parser("voix", help="Voice Studio FR/EN : fournisseurs publiables, synthèse, benchmark")
    vsp = x.add_subparsers(dest="action", required=True)
    yy = vsp.add_parser("fournisseurs")
    yy.add_argument("--json", action="store_true")
    yy = vsp.add_parser("synthetiser")
    yy.add_argument("texte")
    yy.add_argument("--sortie", required=True)
    yy.add_argument("--moteur", default="say")
    yy.add_argument("--langue", default="fr")
    yy.add_argument("--voix")
    yy.add_argument("--vitesse", type=float, default=1.0)
    yy.add_argument("--lexique", action="append", default=[], metavar="TERME=PRONONCIATION")
    yy.add_argument("--modele")
    yy.add_argument("--commercial", action="store_true")
    yy.add_argument("--obligations-acquittees", action="store_true")
    yy.add_argument("--autoriser-envoi", action="store_true")
    yy.add_argument("--confirmer", action="store_true")
    yy.add_argument("--cout-estime", type=float, default=0.0)
    yy.add_argument("--json", action="store_true")
    yy = vsp.add_parser("benchmark")
    yy.add_argument("--moteur", default="say")
    yy.add_argument("--langue")
    yy.add_argument("--max-enonces", type=int, default=5)
    yy.add_argument("--json", action="store_true")
    yy = vsp.add_parser("adn", help="vérifier l'ADN vocal d'un personnage (fichier) ou d'une distribution (dossier)")
    yy.add_argument("chemin")
    yy = vsp.add_parser("choisir", help="routeur : voix d'un personnage selon l'usage, avec repli expliqué")
    yy.add_argument("adn", help="fichier ADN vocal (video-kit-voice-dna/1)")
    yy.add_argument("--usage", choices=["maquette", "publication"], default="maquette")
    yy.add_argument("--confirmer", action="store_true", help="autoriser un fournisseur distant (payant)")
    yy.add_argument("--json", action="store_true")
    yy = vsp.add_parser("echec", help="noter (ou effacer) un échec observé d'un fournisseur : compte bloqué, quota…")
    yy.add_argument("fournisseur")
    yy.add_argument("--message")
    yy.add_argument("--effacer", action="store_true")
    x.set_defaults(func=_cmd_voix)

    x = sp.add_parser("corpus", help="corpus de médias réels autorisés et évaluation vérité terrain")
    csp = x.add_subparsers(dest="action", required=True)
    yy = csp.add_parser("init")
    yy.add_argument("manifeste")
    yy.add_argument("--nom", default="corpus-local")
    yy.add_argument("--json", action="store_true")
    yy = csp.add_parser("verifier")
    yy.add_argument("manifeste")
    yy.add_argument("--sans-fichiers", action="store_true")
    yy.add_argument("--json", action="store_true")
    yy = csp.add_parser("evaluer")
    yy.add_argument("manifeste")
    yy.add_argument("--split", default="validation", choices=["calibration", "validation", "tous"])
    yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_corpus)

    x = sp.add_parser("resolve", help="interopérabilité DaVinci Resolve (OTIO/EDL/FCPXML)")
    rvsp = x.add_subparsers(dest="action", required=True)
    for name in ("verifier", "matrice"):
        yy = rvsp.add_parser(name)
        yy.add_argument("--json", action="store_true")
    yy = rvsp.add_parser("conformer")
    yy.add_argument("--sortie")
    yy.add_argument("--json", action="store_true")
    yy = rvsp.add_parser("script-import")
    yy.add_argument("timeline")
    yy.add_argument("--nom-projet", default="VideoKitImport")
    yy.add_argument("--sortie")
    x.set_defaults(func=_cmd_resolve)

    x = sp.add_parser("analyser", help="rétro-ingénierie vidéo → CreativeRecipe → reconstruction originale")
    x.add_argument("source", help="vidéo à analyser ou fichier VideoAnalysis .json")
    x.add_argument("--depuis-analyse", action="store_true")
    x.add_argument("--seuil", type=float, default=0.28)
    x.add_argument("--ocr", action="store_true")
    x.add_argument("--sortie", help="sauvegarder VideoAnalysis JSON")
    x.add_argument("--recette", help="produire et sauvegarder CreativeRecipe JSON")
    x.add_argument("--objectif", default="nouvelle_production")
    x.add_argument("--reconstruire", choices=["storyboard", "ffmpeg", "hyperframes", "remotion"])
    x.add_argument("--dossier", help="dossier cible de reconstruction")
    x.add_argument("--media", action="append", default=[])
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_analyser)

    x = sp.add_parser("rythme", help="synchronisation musicale multi-bande (BPM, temps forts, drops, 7 styles)")
    rysp = x.add_subparsers(dest="action", required=True)
    yy = rysp.add_parser("analyser")
    yy.add_argument("source")
    yy.add_argument("--prior-bpm", type=float, default=118.0)
    yy.add_argument("--sortie")
    yy.add_argument("--json", action="store_true")
    yy = rysp.add_parser("styles")
    yy.add_argument("--json", action="store_true")
    yy = rysp.add_parser("monter")
    yy.add_argument("musique")
    yy.add_argument("--clips", nargs="+", required=True)
    yy.add_argument("--style", default="energique")
    yy.add_argument("--fps", type=float, default=25.0)
    yy.add_argument("--duree", type=float)
    yy.add_argument("--proteger-premier", action="store_true")
    yy.add_argument("--sortie", required=True, help="préfixe de sortie timeline/OTIO/EDL/FCPXML")
    yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_rythme)

    x = sp.add_parser("ameliorer", help="amélioration vidéo contrôlée (upscale, interpolation, stabilisation, restauration)")
    emsp = x.add_subparsers(dest="action", required=True)
    yy = emsp.add_parser("analyser")
    yy.add_argument("source")
    yy.add_argument("--json", action="store_true")
    yy = emsp.add_parser("comparer")
    yy.add_argument("source")
    yy.add_argument("--master", required=True)
    yy.add_argument("--dossier", required=True)
    yy.add_argument("--json", action="store_true")
    for name in ("upscale", "interpoler", "stabiliser", "restaurer"):
        yy = emsp.add_parser(name)
        yy.add_argument("source")
        yy.add_argument("--sortie", required=True)
        yy.add_argument("--extrait", type=float, help="prévisualisation courte sur N secondes")
        yy.add_argument("--ecraser", action="store_true")
        yy.add_argument("--json", action="store_true")
        if name == "upscale":
            yy.add_argument("--facteur", type=int, default=2)
            yy.add_argument("--moteur", default="auto")
        elif name == "interpoler":
            yy.add_argument("--fps", type=float, default=60.0)
        elif name == "restaurer":
            yy.add_argument("--debruitage", default="hqdn3d", choices=["hqdn3d", "nlmeans"])
            yy.add_argument("--exposition", type=float, default=0.0)
            yy.add_argument("--contraste", type=float, default=1.04)
            yy.add_argument("--sans-nettete", action="store_true")
    x.set_defaults(func=_cmd_ameliorer)

    x = sp.add_parser("client", help="espace client local : briefs, droits, versions, retours horodatés, livraison")
    clsp = x.add_subparsers(dest="action", required=True)
    yy = clsp.add_parser("creer")
    yy.add_argument("client_id")
    yy.add_argument("--nom", required=True)
    yy.add_argument("--contact", default="")
    yy.add_argument("--notes", default="")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("lister")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("attacher")
    yy.add_argument("projet")
    yy.add_argument("--client", required=True)
    yy.add_argument("--objectif", default="")
    yy.add_argument("--livraison", default="")
    yy.add_argument("--notes", default="")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("droits")
    yy.add_argument("projet")
    yy.add_argument("--media", required=True)
    yy.add_argument("--licence", required=True)
    yy.add_argument("--commercial", action="store_true")
    yy.add_argument("--source", default="client")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("version")
    yy.add_argument("projet")
    yy.add_argument("--fichier", required=True)
    yy.add_argument("--label")
    yy.add_argument("--qc-json")
    yy.add_argument("--notes", default="")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("commenter")
    yy.add_argument("projet")
    yy.add_argument("--version", required=True)
    yy.add_argument("--auteur", default="client")
    yy.add_argument("--texte", required=True)
    yy.add_argument("--temps", type=float)
    yy.add_argument("--scene")
    yy.add_argument("--image", type=int)
    yy.add_argument("--note", action="store_true")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("resoudre")
    yy.add_argument("projet")
    yy.add_argument("--commentaire", required=True)
    yy.add_argument("--validateur", required=True)
    yy.add_argument("--note", default="")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("approuver")
    yy.add_argument("projet")
    yy.add_argument("--version", required=True)
    yy.add_argument("--validateur", required=True)
    yy.add_argument("--commercial", action="store_true")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("livrer")
    yy.add_argument("projet")
    yy.add_argument("--version", required=True)
    yy.add_argument("--sortie")
    yy.add_argument("--json", action="store_true")
    yy = clsp.add_parser("etat")
    yy.add_argument("projet")
    yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_client)

    x = sp.add_parser("animation", help="animation de personnages : storyboard → voix par réplique → rendu parlé → qc")
    asp = x.add_subparsers(dest="action", required=True)
    y = asp.add_parser("creer", help="nouveau projet d'animation (animation.json + storyboard.json)")
    y.add_argument("dossier")
    y.add_argument("--nom", required=True)
    y.add_argument("--langue", default="en")
    y.add_argument("--studio", help="dossier du Studio web (index.html) ; défaut : skill what-mind-shows-studio")
    y.add_argument("--voix", action="append", metavar="LOCUTEUR=VOIX", help="ex. MINDO=Eddy, répétable")
    y.add_argument("--json", action="store_true")
    for name, hlp in (("construire", "storyboard.json → projet Studio, script.md, chapters.txt"),
                      ("etat", "où en est l'animation (voix, rendu, prochaines actions)")):
        y = asp.add_parser(name, help=hlp)
        y.add_argument("dossier")
        y.add_argument("--json", action="store_true")
    y = asp.add_parser("voix", help="une voix par réplique, durées de scène calées sur la voix, voix off assemblée")
    y.add_argument("dossier")
    y.add_argument("--moteur", default="say", help="fournisseur local du Voice Studio (say, kokoro-onnx, piper…)")
    y.add_argument("--voix", action="append", metavar="LOCUTEUR=VOIX")
    y.add_argument("--dossier-audio", help="utiliser des fichiers scene-NN.wav/.mp3 (voix enregistrée ou générée)")
    y.add_argument("--adn", help="dossier des ADN vocaux des personnages (projet privé) : voix choisie par le routeur")
    y.add_argument("--usage", choices=("maquette", "publication"), default="maquette",
                   help="publication : seulement des voix validées à l'écoute (sinon code 3, rien n'est synthétisé)")
    y.add_argument("--vitesse", type=float, default=1.0)
    y.add_argument("--json", action="store_true")
    y = asp.add_parser("critique", help="Visual Critic : signaux de plans pauvres (storyboard + images rendues)")
    y.add_argument("dossier")
    y.add_argument("--video", help="vidéo à analyser (défaut : dernier rendu)")
    y.add_argument("--json", action="store_true")
    y = asp.add_parser("diriger", help="Adaptive Visual Director : plan de réalisation justifié → silver/plan-visuel.json")
    y.add_argument("dossier")
    y.add_argument("--grammaire", help="grammaire visuelle du projet (JSON) à la place de la grammaire par défaut")
    y.add_argument("--json", action="store_true")
    y = asp.add_parser("apercu", help="images de scènes + planche contact (Chrome sans interface)")
    y.add_argument("dossier")
    y.add_argument("scenes", nargs="*", type=int)
    y.add_argument("--json", action="store_true")
    y = asp.add_parser("rendre", help="vidéo 1080p parlée (bouches synchronisées), -14 LUFS, provenance, dans gold/")
    y.add_argument("dossier")
    y.add_argument("--muet", action="store_true", help="ignorer la voix off (animatique muette)")
    y.add_argument("--qc", action="store_true", help="contrôle qualité YouTube après le rendu")
    y.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_animation)

    x = sp.add_parser("studio", help="studio web interactif local loopback 127.0.0.1 sécurisé")
    x.add_argument("--port", type=int, default=0)
    x.add_argument("--dossier", action="append", default=[])
    x.add_argument("--sans-ouvrir", action="store_true")
    x.add_argument("--once", action="store_true", help="vérifier le démarrage puis quitter")
    x.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_studio)

    x = sp.add_parser("mcp-serveur", help="serveur MCP stdio JSON-RPC 2.0 étroit (7 outils métier)")
    x.set_defaults(func=_cmd_mcp_serveur)

    x = sp.add_parser("agents", help="compatibilité Claude Code, Codex et OpenCode")
    agsp = x.add_subparsers(dest="action", required=True)
    for name in ("audit", "parite"):
        yy = agsp.add_parser(name)
        yy.add_argument("--json", action="store_true")
    yy = agsp.add_parser("exporter")
    yy.add_argument("--cible", choices=["codex", "opencode", "tous"], default="tous")
    yy.add_argument("--dossier", required=True)
    yy.add_argument("--ecraser", action="store_true")
    yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_agents)

    x = sp.add_parser("validation", help="validation utilisateur avec Imran et scorecard produit")
    vlsp = x.add_subparsers(dest="action", required=True)
    yy = vlsp.add_parser("init")
    yy.add_argument("session")
    yy.add_argument("--json", action="store_true")
    yy = vlsp.add_parser("benchmark")
    yy.add_argument("session")
    yy.add_argument("--workflow", required=True)
    yy.add_argument("--mode", choices=["manuel", "assiste"], required=True)
    yy.add_argument("--preparation", type=float, default=0.0)
    yy.add_argument("--generation", type=float, default=0.0)
    yy.add_argument("--rendu", type=float, default=0.0)
    yy.add_argument("--actif", type=float, default=0.0)
    yy.add_argument("--attente", type=float, default=0.0)
    yy.add_argument("--correction", type=float, default=0.0)
    yy.add_argument("--manipulations", type=int, default=0)
    yy.add_argument("--cout", type=float, default=0.0)
    yy.add_argument("--notes", default="")
    yy.add_argument("--json", action="store_true")
    yy = vlsp.add_parser("comparer")
    yy.add_argument("session")
    yy.add_argument("--json", action="store_true")
    yy = vlsp.add_parser("ux")
    yy.add_argument("session")
    yy.add_argument("--tache", required=True)
    yy.add_argument("--utilite", type=int)
    yy.add_argument("--utilisabilite", type=int)
    yy.add_argument("--comprehension", type=int)
    yy.add_argument("--appetence", type=int)
    yy.add_argument("--confiance", type=int)
    yy.add_argument("--citation", default="")
    yy.add_argument("--difficulte", default="")
    yy.add_argument("--gravite", default="faible")
    yy.add_argument("--preference")
    yy.add_argument("--json", action="store_true")
    yy = vlsp.add_parser("preferences")
    yy.add_argument("op", choices=["lister", "modifier", "desactiver", "supprimer"])
    yy.add_argument("--id", type=int)
    yy.add_argument("--texte")
    yy.add_argument("--json", action="store_true")
    yy = vlsp.add_parser("scorecard")
    yy.add_argument("--json", action="store_true")
    x.set_defaults(func=_cmd_validation)

    # ---- Références créatives (pilote P7, PR #1) ----
    x = sp.add_parser("creatif", help="références créatives locales en lecture seule (droits tiers non vérifiés)")
    csp = x.add_subparsers(dest="action", required=True)
    csp.add_parser("stats")
    yy = csp.add_parser("chercher")
    yy.add_argument("--categorie", choices=["motion", "3d", "explainer", "interactive"])
    yy.add_argument("--tag", action="append", default=[])
    yy.add_argument("--limite", type=int, default=10)
    yy.add_argument("--complet", action="store_true", help="exclure les prompts signalés partiels")
    yy.add_argument("--recreation", action="store_true", help="seulement les références avec une recréation")
    yy = csp.add_parser("suggerer", help="recettes originales proposées scène par scène depuis un storyboard")
    yy.add_argument("storyboard")
    yy.add_argument("--par-scene", type=int, default=2)
    yy.add_argument("--brief", help="texte du brief (style, musique, 3D…)")
    x.set_defaults(func=_cmd_creatif)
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
    except RuntimeError as exc:
        from .generation import GenerationRefused
        if isinstance(exc, GenerationRefused):
            print(f"Refusé (rien n'a été envoyé) : {exc}", file=sys.stderr)
            return 4
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
