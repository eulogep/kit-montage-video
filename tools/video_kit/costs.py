"""Supervision des coûts, réconciliation des estimations et calcul du coût par vidéo.

Principes :
- aucune donnée tarifaire inventée : seuls les montants notés (`depenses` de la mémoire ou fiches `.provenance.json`)
  et les temps de calcul réellement mesurés (`rendu.json`, `.provenance.json`) sont agrégés ;
- déduplication stricte entre les dépenses SQLite et les fiches `.provenance.json` (par `prompt_id`) ;
- distinction claire entre montants confirmés (facturés / réconciliés) et estimations encore à réconcilier ;
- export CSV protégé contre l'injection de formules tableur (=, +, -, @).
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .memory import Memory


def is_estimate_expense(row: Dict[str, Any]) -> bool:
    if row.get("reconcilie_le"):
        return False
    detail = (row.get("detail") or "").lower()
    source = (row.get("source") or "").lower()
    return "estimation" in detail or "estimation" in source


def supervision_report(mem: Memory, month: Optional[str] = None, projet: Optional[str] = None) -> Dict[str, Any]:
    """Rapport complet de supervision budgétaire : mensuel, par fournisseur, par projet, estimations et alertes."""
    today = None
    if month:
        y, m = (int(x) for x in month.split("-", 1))
        today = _dt.date(y, m, 1)
    st = mem.budget_status(today=today)
    target_month = st["mois"]
    expenses = mem.list_expenses(month=target_month, projet=projet)
    estimates = [e for e in expenses if is_estimate_expense(e)]
    confirmed = [e for e in expenses if not is_estimate_expense(e)]

    totals_by_currency: Dict[str, float] = {}
    est_by_currency: Dict[str, float] = {}
    by_provider: Dict[str, Dict[str, float]] = {}
    by_project: Dict[str, Dict[str, float]] = {}
    for e in expenses:
        dev = e["devise"]
        amt = float(e["montant"])
        totals_by_currency[dev] = round(totals_by_currency.get(dev, 0.0) + amt, 2)
        by_provider.setdefault(e["fournisseur"], {})
        by_provider[e["fournisseur"]][dev] = round(by_provider[e["fournisseur"]].get(dev, 0.0) + amt, 2)
        p = e.get("projet") or "(hors projet)"
        by_project.setdefault(p, {})
        by_project[p][dev] = round(by_project[p].get(dev, 0.0) + amt, 2)
        if is_estimate_expense(e):
            est_by_currency[dev] = round(est_by_currency.get(dev, 0.0) + amt, 2)

    alerts: List[str] = []
    if st["depasse"]:
        alerts.append(f"budget mensuel épuisé ({st['depense']:g} / {st['budget']:g} {st['devise']}) : actions payantes bloquées")
    elif st["alerte_seuil"]:
        alerts.append(f"seuil d'alerte atteint : {st['pourcentage_utilise']:g} % du budget mensuel utilisé "
                      f"(seuil {st['seuil_alerte_pct']:g} %)")
    if st["autres_devises"]:
        others = ", ".join(f"{v:g} {d}" for d, v in st["autres_devises"].items())
        alerts.append(f"dépenses dans d'autres devises non déduites du budget {st['devise']} : {others}")
    if estimates:
        alerts.append(f"{len(estimates)} estimation(s) non réconciliée(s) avec la facture réelle "
                      "(video-kit budget --corriger ID --montant … --source …)")

    project_caps: List[Dict[str, Any]] = []
    for pname in sorted((mem.config().get("budgets_projets") or {}).keys()):
        if projet and pname != projet:
            continue
        ps = mem.project_budget_status(pname)
        project_caps.append(ps)
        if ps["depasse"]:
            alerts.append(f"plafond du projet « {pname} » atteint ({ps['depense']:g} / {ps['plafond']:g} {ps['devise']})")
        elif ps["alerte_seuil"]:
            alerts.append(f"projet « {pname} » à {ps['pourcentage_utilise']:g} % de son plafond")

    return {
        "mois": target_month,
        "budget": st,
        "nombre_depenses": len(expenses),
        "depenses_confirmees": len(confirmed),
        "estimations_non_reconciliees": len(estimates),
        "totaux_par_devise": totals_by_currency,
        "estimations_par_devise": est_by_currency,
        "par_fournisseur": by_provider,
        "par_projet": by_project,
        "plafonds_projets": project_caps,
        "alertes": alerts,
    }


def _match_project(exp_project: Optional[str], target: Path, aliases: Sequence[str]) -> bool:
    if not exp_project:
        return False
    if exp_project in aliases:
        return True
    try:
        return Path(exp_project).expanduser().resolve() == target
    except OSError:
        return False


def video_cost(target: Path, mem: Optional[Memory] = None) -> Dict[str, Any]:
    """Calcule le coût monétaire et le temps de calcul local d'un film (`realiser`) ou d'un projet (`projet`).

    Agrège :
    - les dépenses enregistrées dans `memory.db` pour ce projet/film ;
    - les fiches `<fichier>.provenance.json` de génération IA (sans double-comptage par `prompt_id`) ;
    - les temps de calcul locaux mesurés (`rendus/vNNN/rendu.json`, `.provenance.json`).
    """
    target = Path(target).expanduser().resolve()
    if not target.is_dir():
        raise FileNotFoundError(f"dossier introuvable : {target}")

    kind = "dossier"
    title = target.name
    aliases = [str(target), target.name]
    renders_count = 0
    render_compute_s = 0.0
    final_duration_s: Optional[float] = None
    final_video: Optional[str] = None

    if (target / "brief.json").is_file():
        kind = "film"
        brief = json.loads((target / "brief.json").read_text(encoding="utf-8"))
        title = brief.get("titre") or title
        aliases.append(title)
        rd = target / "rendus"
        if rd.is_dir():
            rdirs = sorted(p for p in rd.glob("v[0-9][0-9][0-9]") if (p / "rendu.json").is_file())
            renders_count = len(rdirs)
            for p in rdirs:
                meta = json.loads((p / "rendu.json").read_text(encoding="utf-8"))
                render_compute_s += float(meta.get("temps_calcul_s") or 0.0)
            if rdirs:
                last = json.loads((rdirs[-1] / "rendu.json").read_text(encoding="utf-8"))
                final_duration_s = float(last["duree_s"]) if last.get("duree_s") is not None else None
                final_video = (last.get("fichiers") or {}).get("video")
    elif (target / "project.json").is_file():
        kind = "projet"
        pdata = json.loads((target / "project.json").read_text(encoding="utf-8"))
        title = pdata.get("nom") or title
        aliases.append(title)
        gold = target / "gold"
        if gold.is_dir():
            vids = sorted(p for p in gold.iterdir() if p.suffix.lower() in (".mp4", ".mov", ".mkv"))
            renders_count = len(vids)
            if vids:
                final_video = str(vids[-1])
                try:
                    from .timeline import media_info
                    final_duration_s = round(float(media_info(final_video)["duration"]), 3)
                except Exception:
                    pass

    # 1. Dépenses enregistrées dans la mémoire SQLite
    owned_mem = False
    if mem is None:
        mem = Memory()
        owned_mem = True
    try:
        all_exp = mem.list_expenses()
        matched_exp = [e for e in all_exp if _match_project(e.get("projet"), target, aliases)]
        default_currency = mem.config().get("devise", "EUR")
    finally:
        if owned_mem:
            mem.close()

    seen_prompts = set()
    by_currency: Dict[str, float] = {}
    by_provider: Dict[str, Dict[str, float]] = {}
    unreconciled = 0
    for e in matched_exp:
        dev = e["devise"]
        amt = float(e["montant"])
        by_currency[dev] = round(by_currency.get(dev, 0.0) + amt, 4)
        by_provider.setdefault(e["fournisseur"], {})
        by_provider[e["fournisseur"]][dev] = round(by_provider[e["fournisseur"]].get(dev, 0.0) + amt, 4)
        if is_estimate_expense(e):
            unreconciled += 1
        detail = e.get("detail") or ""
        if "prompt " in detail:
            # extrait l'identifiant du prompt pour éviter le double comptage avec .provenance.json
            part = detail.split("prompt ", 1)[1].split(")", 1)[0].split()[0]
            seen_prompts.add(part)

    # 2. Provenance locale (générations IA) : temps de génération + coûts non encore dans SQLite
    gen_compute_s = 0.0
    gen_files = 0
    gen_prompts_counted = set()
    for pf in sorted(target.rglob("*.provenance.json")):
        try:
            prov = json.loads(pf.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        gen_files += 1
        pid = prov.get("prompt_id")
        if pid and pid in gen_prompts_counted:
            continue
        if pid:
            gen_prompts_counted.add(pid)
        gen_compute_s += float(prov.get("duree_s") or 0.0)
        est = float(prov.get("cout_estime") or 0.0)
        if est > 0 and (not pid or pid not in seen_prompts):
            tool = prov.get("outil") or "ComfyUI"
            by_currency[default_currency] = round(by_currency.get(default_currency, 0.0) + est, 4)
            by_provider.setdefault(tool, {})
            by_provider[tool][default_currency] = round(by_provider[tool].get(default_currency, 0.0) + est, 4)
            unreconciled += 1

    total_compute_s = round(render_compute_s + gen_compute_s, 2)
    cost_per_min: Optional[Dict[str, float]] = None
    compute_per_min: Optional[float] = None
    if final_duration_s and final_duration_s > 0:
        mins = final_duration_s / 60.0
        cost_per_min = {dev: round(val / mins, 4) for dev, val in by_currency.items()} if by_currency else {}
        compute_per_min = round(total_compute_s / mins, 2)

    return {
        "cible": str(target),
        "type": kind,
        "titre": title,
        "video_finale": final_video,
        "duree_finale_s": final_duration_s,
        "iterations_rendu": renders_count,
        "fichiers_generes_ia": gen_files,
        "couts_monetaires": by_currency,
        "par_fournisseur": by_provider,
        "depenses_enregistrees": len(matched_exp),
        "estimations_non_reconciliees": unreconciled,
        "cout_par_minute_video": cost_per_min,
        "temps_calcul_local_s": total_compute_s,
        "temps_rendu_s": round(render_compute_s, 2),
        "temps_generation_s": round(gen_compute_s, 2),
        "calcul_s_par_minute_video": compute_per_min,
        "note": ("Le temps de calcul local (CPU/GPU/électricité) et l'abonnement Claude ne sont pas monétisés : "
                 "seuls les coûts déclarés ou facturés sont comptés."),
    }


def _csv_cell(val: Any) -> Any:
    """Neutralise l'injection de formules dans les tableurs (=, +, -, @ en début de chaîne texte)."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + val
    return val


def export_csv(expenses: Sequence[Dict[str, Any]], dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fields = ["id", "cree", "fournisseur", "montant", "montant_estime", "devise", "projet", "detail", "source",
              "reconcilie_le"]
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in expenses:
            writer.writerow({k: _csv_cell(row.get(k)) for k in fields})
    tmp.replace(dest)
    return dest
