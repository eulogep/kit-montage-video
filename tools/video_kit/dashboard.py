"""Tableau de bord local de supervision : une page HTML statique et un résumé texte, en lecture seule.

Choix (P5, docs/ARCHITECTURE.md) :
- aucun serveur, aucun port ouvert, aucun script dans la page (politique CSP sans `script-src`) ;
- lecture seule : le tableau lit les projets, les films, la mémoire et le budget sans rien modifier
  (la base de mémoire n'est ouverte que si elle existe) ; il n'écrit que sa page et la liste des espaces connus ;
- les « prochaines actions » sont calculées par des règles fixes, pas par un modèle ;
- un résumé texte (`--texte`) et un JSON (`--json`) donnent la même chose à Claude, en une commande.
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import __version__
from .core import Paths, now_iso, sha256_file

SCHEMA = "video-kit-tableau/1"
MAX_ESPACES = 200
SKIP_DIRS = {"raw", "bronze", "silver", "gold", "rendus", "cache", "node_modules", "storyboard_images", "__pycache__"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}

# Priorités des actions : 1 = bloquant (ne pas livrer), 2 = à faire, 3 = suggestion.
P_BLOQUANT, P_A_FAIRE, P_SUGGESTION = 1, 2, 3

# Thèmes de la page. Les couples texte/fond sont vérifiés par test (WCAG AA : ≥ 4,5:1).
THEMES: Dict[str, Dict[str, str]] = {
    "sombre": {"fond": "#0B1020", "surface": "#151B30", "bord": "#2A3150", "texte": "#ECEAF6", "discret": "#A9A6C6",
               "accent": "#FF8A5B", "ok": "#4ADE9B", "alerte": "#F5C451", "erreur": "#FF7B7B", "lien": "#9FB4FF"},
    "clair": {"fond": "#F6F6FA", "surface": "#FFFFFF", "bord": "#DCDCE8", "texte": "#17142B", "discret": "#55516F",
              "accent": "#B4380C", "ok": "#047857", "alerte": "#8A4B00", "erreur": "#B91C1C", "lien": "#2F4AC0"},
}


# ---------------------------------------------------------------------------- espaces connus
def _registry_file(paths: Paths) -> Path:
    return paths.state_dir / "espaces.json"


def load_registry(paths: Optional[Paths] = None) -> List[Dict[str, Any]]:
    paths = paths or Paths()
    f = _registry_file(paths)
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return [e for e in data.get("espaces", []) if isinstance(e, dict) and e.get("chemin") and e.get("type")]
    except (OSError, ValueError):
        return []


def _save_registry(entries: List[Dict[str, Any]], paths: Paths) -> None:
    f = _registry_file(paths)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"schema": 1, "espaces": entries[-MAX_ESPACES:]}, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, f)


def register(path: Path, kind: str, paths: Optional[Paths] = None) -> bool:
    """Mémorise un projet ou un film pour le tableau de bord. Ne fait jamais échouer la commande appelante."""
    try:
        paths = paths or Paths()
        p = str(Path(path).expanduser().resolve())
        entries = load_registry(paths)
        if any(e["chemin"] == p and e["type"] == kind for e in entries):
            return False
        entries.append({"chemin": p, "type": kind, "ajoute": now_iso()})
        _save_registry(entries, paths)
        return True
    except OSError:
        return False


def forget(path: Path, paths: Optional[Paths] = None) -> int:
    """Retire un chemin de la liste (le dossier lui-même n'est pas touché)."""
    paths = paths or Paths()
    p = str(Path(path).expanduser().resolve())
    entries = load_registry(paths)
    kept = [e for e in entries if e["chemin"] != p]
    if len(kept) != len(entries):
        _save_registry(kept, paths)
    return len(entries) - len(kept)


def detect_kind(d: Path) -> Optional[str]:
    from .project import PROJECT_FILE
    if (d / PROJECT_FILE).is_file():
        return "projet"
    a = d / "animation.json"
    if a.is_file():
        try:
            from .animation import SCHEMA as ANIM_SCHEMA
            if json.loads(a.read_text(encoding="utf-8")).get("schema") == ANIM_SCHEMA:
                return "animation"
        except (OSError, ValueError):
            return None
    b = d / "brief.json"
    if b.is_file():
        try:
            from .director import BRIEF_SCHEMA
            if json.loads(b.read_text(encoding="utf-8")).get("schema") == BRIEF_SCHEMA:
                return "film"
        except (OSError, ValueError):
            return None
    return None


def discover(roots: Iterable[Path], max_depth: int = 4) -> List[Tuple[Path, str]]:
    """Cherche projets et films sous des dossiers, sans suivre les liens ni entrer dans les dossiers techniques
    (raw, bronze, silver, gold, rendus, cache…). Un film rangé dans un projet est trouvé."""
    found: List[Tuple[Path, str]] = []
    for root in roots:
        root = Path(root).expanduser().resolve()
        stack = [(root, 0)]
        while stack:
            d, depth = stack.pop()
            kind = detect_kind(d)
            if kind:
                found.append((d, kind))
            if depth >= max_depth:
                continue
            try:
                subs = sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink()
                              and not p.name.startswith(".") and p.name not in SKIP_DIRS)
            except OSError:
                continue
            stack.extend((s, depth + 1) for s in reversed(subs))
    return found


# ---------------------------------------------------------------------------- collecte
def _action(prio: int, kind: str, cible: str, message: str, commande: Optional[str] = None) -> Dict[str, Any]:
    return {"priorite": prio, "type": kind, "cible": cible, "message": message, "commande": commande}


def _q(p: Any) -> str:
    """Chemin cité pour un shell (les dossiers ont souvent des espaces)."""
    s = str(p)
    return "'" + s.replace("'", "'\\''") + "'" if any(c in s for c in " '\"$`\\&;|()<>*?[]#~") else s


def _read_json(p: Path) -> Optional[Any]:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def collect_film(root: Path, voices: Optional[Sequence[str]]) -> Dict[str, Any]:
    from . import director as D
    film = D.Film(root)
    brief = film.brief()
    titre = brief.get("titre") or root.name
    out: Dict[str, Any] = {"type": "film", "dossier": str(root), "titre": titre, "format": brief.get("format"),
                           "marque": brief.get("marque"), "duree_visee_s": brief.get("duree_visee_s")}
    actions: List[Dict[str, Any]] = []
    check = D.verify(film, voices)
    errs = [p for p in check["problemes"] if p["niveau"] == "erreur"]
    warns = [p for p in check["problemes"] if p["niveau"] == "alerte"]
    out["verification"] = {"erreurs": len(errs), "alertes": len(warns), "problemes": check["problemes"][:30],
                           "scenes": check.get("scenes", 0), "duree_estimee_s": check.get("duree_estimee_s")}
    script = _read_json(film.script_path) or {}
    scenes = script.get("scenes") or []
    cmd = _q(root)
    if not scenes:
        actions.append(_action(P_A_FAIRE, "film", titre, "écrire les scènes dans script.json (chaque chiffre avec sa source)"))
    elif errs:
        actions.append(_action(P_BLOQUANT, "film", titre, f"{len(errs)} erreur(s) dans le brief ou le script",
                               f"video-kit realiser verifier {cmd}"))
    sourcing = [p for p in warns if p["message"].startswith(("chiffre sans source", "terme interdit"))]
    if sourcing:
        actions.append(_action(P_A_FAIRE, "film", titre,
                               f"{len(sourcing)} chiffre(s) sans source ou terme(s) interdit(s) : sourcer ou retirer "
                               "avant toute publication", f"video-kit realiser verifier {cmd}"))
    sb = root / "storyboard.html"
    out["storyboard"] = str(sb) if sb.is_file() else None
    sb_stale = sb.is_file() and film.script_path.is_file() and sb.stat().st_mtime < film.script_path.stat().st_mtime
    out["storyboard_perime"] = bool(sb_stale)
    if scenes and not errs and (not sb.is_file() or sb_stale):
        actions.append(_action(P_A_FAIRE, "film", titre,
                               "storyboard à (re)faire puis à faire valider" if sb.is_file() else "storyboard à faire valider",
                               f"video-kit realiser storyboard {cmd}"))
    renders = []
    for rp in film.renders()[-6:]:
        r = _read_json(rp / "rendu.json") or {}
        renders.append({"version": r.get("version"), "date": r.get("date"), "duree_s": r.get("duree_s"),
                        "scenes_recalculees": r.get("scenes_recalculees"),
                        "qc": (r.get("qc") or {}).get("verdict"), "qc_code": (r.get("qc") or {}).get("code"),
                        "video": (r.get("fichiers") or {}).get("video"),
                        "publication_autorisee_voix": r.get("publication_autorisee_voix", True),
                        "script_sha256": r.get("script_sha256"), "brief_sha256": r.get("brief_sha256")})
    out["rendus"] = renders
    last = renders[-1] if renders else None
    stale = bool(last and scenes and (last["script_sha256"] != D._sha(script) or last["brief_sha256"] != D._sha(brief)))
    out["rendu_perime"] = stale
    if scenes and not errs and (not last or stale):
        actions.append(_action(P_A_FAIRE, "film", titre,
                               "le script a changé depuis le dernier rendu" if last else "aucun rendu : faire la maquette",
                               f"video-kit realiser rendre {cmd}"))
    rs = film.retours()
    ouverts = [r for r in rs if r.get("statut") == "ouvert"]
    a_verif = [r for r in rs if r.get("statut") == "a_verifier"]
    out["retours"] = {"ouverts": ouverts, "a_verifier": a_verif, "clos": sum(1 for r in rs if r.get("statut") == "clos")}
    if ouverts:
        actions.append(_action(P_A_FAIRE, "film", titre, f"{len(ouverts)} retour(s) ouvert(s) à traiter dans le script",
                               f"video-kit realiser etat {cmd}"))
    if a_verif:
        actions.append(_action(P_A_FAIRE, "film", titre,
                               f"{len(a_verif)} retour(s) pris en compte : regarder le rendu et les clore (vous seul)",
                               f"video-kit realiser retour {cmd} --clore <ID>"))
    if last and not stale:
        if last["qc_code"] == 2:
            actions.append(_action(P_BLOQUANT, "film", titre, f"{_vname(last['version'])} non conforme au contrôle qualité",
                                   f"video-kit qc {_q(last['video'])} --brief {brief.get('format')}"))
        if not last["publication_autorisee_voix"]:
            actions.append(_action(P_SUGGESTION, "film", titre,
                                   "maquette en voix système Apple (usage personnel, licence macOS §2.F) : "
                                   "enregistrer la voix (champ « audio » des scènes) avant toute publication"))
        elif last["qc_code"] in (0, 1) and not ouverts and not a_verif:
            actions.append(_action(P_SUGGESTION, "film", titre, f"{_vname(last['version'])} prête : regarder puis ranger dans A-PUBLIER",
                                   f"watch-video puis a-publier ({_q(last['video'])})"))
    out["actions"] = actions
    return out


def collect_project(root: Path, integrite: bool = False) -> Dict[str, Any]:
    from .project import LAYERS, Project
    p = Project(root).load()
    nom = p.data.get("nom") or root.name
    medias = p.data.get("medias", [])
    actions: List[Dict[str, Any]] = []
    absents, modifies = [], []
    for m in medias:
        f = p.media_path(m)
        if not f.is_file():
            absents.append(m["id"])
        elif f.stat().st_size != m.get("taille", f.stat().st_size) or (integrite and sha256_file(f) != m["sha256"]):
            modifies.append(m["id"])
    manquants = [l for l in LAYERS if not (root / l).is_dir()]
    cmd = _q(root)
    timelines = sorted(str(x) for x in (root / "silver").glob("*.timeline.json")) if (root / "silver").is_dir() else []
    exports = sorted((x for x in (root / "gold").iterdir() if x.suffix.lower() in VIDEO_EXT and not x.name.startswith(".")),
                     key=lambda x: x.stat().st_mtime) if (root / "gold").is_dir() else []
    out = {"type": "projet", "dossier": str(root), "nom": nom, "marque": p.data.get("marque"), "medias": len(medias),
           "integrite": {"methode": "complet, SHA-256" if integrite else "rapide, par la taille", "absents": absents,
                         "modifies": modifies, "etages_manquants": manquants,
                         "ok": not absents and not modifies and not manquants},
           "timelines": timelines, "exports": [{"fichier": str(x), "taille": x.stat().st_size} for x in exports],
           "derniere_action": (p.data.get("historique") or [None])[-1]}
    if absents or modifies or manquants:
        actions.append(_action(P_BLOQUANT, "projet", nom, "originaux absents ou modifiés : ne rien livrer avant vérification",
                               f"video-kit projet verifier {cmd}"))
    if not medias:
        actions.append(_action(P_A_FAIRE, "projet", nom, "aucun média importé", f"video-kit projet importer {cmd} <fichiers>"))
    elif not timelines:
        actions.append(_action(P_SUGGESTION, "projet", nom, "pas encore de montage (silences, texte, hésitations)",
                               f"video-kit montage silences m001 --projet {cmd}"))
    elif not exports:
        actions.append(_action(P_A_FAIRE, "projet", nom, "timeline prête, aucun export",
                               f"video-kit montage rendre <timeline> --projet {cmd} --qc youtube"))
    out["actions"] = actions
    return out


def collect(paths: Optional[Paths] = None, roots: Sequence[Path] = (), integrite: bool = False,
            remember_found: bool = True) -> Dict[str, Any]:
    paths = paths or Paths()
    if roots:
        for d, kind in discover(roots):
            if remember_found:
                register(d, kind, paths)
    entries = load_registry(paths)
    if roots and not remember_found:
        entries = entries + [{"chemin": str(d), "type": k} for d, k in discover(roots)]
    seen = set()
    films, projets, animations, introuvables, erreurs = [], [], [], [], []
    voices: Optional[List[str]] = None
    voices_loaded = False
    for e in entries:
        key = (e["chemin"], e["type"])
        if key in seen:
            continue
        seen.add(key)
        d = Path(e["chemin"])
        marker = d / {"film": "brief.json", "animation": "animation.json"}.get(e["type"], "project.json")
        if not marker.is_file():
            introuvables.append(e["chemin"])
            continue
        try:
            if e["type"] == "film":
                if not voices_loaded:
                    from .director import say_voices
                    voices, voices_loaded = (say_voices() or None), True
                films.append(collect_film(d, voices))
            elif e["type"] == "animation":
                animations.append(collect_animation(d))
            else:
                projets.append(collect_project(d, integrite))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            erreurs.append({"chemin": e["chemin"], "erreur": f"{type(exc).__name__}: {exc}"})

    actions: List[Dict[str, Any]] = []
    for item in films + projets + animations:
        actions.extend(item["actions"])

    budget, memoire = _budget_and_memory(paths, actions)
    marques = _brands(paths, actions)
    if introuvables:
        actions.append(_action(P_SUGGESTION, "kit", "espaces",
                               f"{len(introuvables)} dossier(s) connu(s) introuvable(s) (disque débranché ou déplacé ?)",
                               "video-kit tableau --oublier <dossier>"))
    if not films and not projets and not animations:
        actions.append(_action(P_SUGGESTION, "kit", "démarrage", "aucun projet ni film connu",
                               "video-kit realiser creer <dossier> --titre … ou video-kit tableau --dossier <racine>"))
    actions.sort(key=lambda a: (a["priorite"], a["type"], a["cible"]))
    return {"schema": SCHEMA, "genere": now_iso(), "version": __version__, "films": films, "projets": projets,
            "animations": animations, "introuvables": introuvables, "erreurs": erreurs, "budget": budget, "memoire": memoire,
            "marques": marques, "installation": _install(paths), "benchmarks": _benchmarks(paths), "actions": actions}


def collect_animation(root: Path) -> Dict[str, Any]:
    """Projet d'animation de personnages : voix, rendu, publiabilité (lecture seule)."""
    from .animation import status
    st = status(root)
    nom = st.get("nom") or root.name
    actions: List[Dict[str, Any]] = []
    for msg in st["prochaines_actions"]:
        prio = P_SUGGESTION if msg.startswith("voix de maquette") else P_A_FAIRE
        cmd = None
        if "animation voix" in msg:
            cmd = f"video-kit animation voix {_q(root)}"
        elif "animation rendre" in msg:
            cmd = f"video-kit animation rendre {_q(root)} --qc"
        actions.append(_action(prio, "animation", nom, msg, cmd))
    if not st["studio_present"]:
        actions.append(_action(P_BLOQUANT, "animation", nom, f"Studio introuvable : {st['studio']}",
                               f"modifier le champ studio de {_q(root / 'animation.json')}"))
    return {**st, "chemin": str(root), "actions": actions}


def _budget_and_memory(paths: Paths, actions: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    cfg_file = paths.state_dir / "config.json"
    if not (paths.state_dir / "memory.db").is_file():
        cfg = _read_json(cfg_file) or {}
        b = float(cfg.get("budget_mensuel", 0.0) or 0.0)
        budget = {"budget": b, "devise": cfg.get("devise", "EUR"), "depense": 0.0, "reste": b,
                  "payant_autorise": b > 0, "pourcentage_utilise": 0.0 if b > 0 else None, "alertes": [],
                  "dernieres_depenses": []}
        return budget, {"total": 0, "a_valider": 0, "par_type": {}, "erreurs_repetees": []}
    from .costs import supervision_report
    from .memory import LOOP_THRESHOLD, Memory
    with Memory(paths) as mem:
        rep = supervision_report(mem)
        st = rep["budget"]
        budget = {k: st[k] for k in ("mois", "budget", "devise", "depense", "reste", "payant_autorise",
                                     "pourcentage_utilise", "seuil_alerte_pct", "alerte_seuil", "depasse")}
        budget["alertes"] = rep["alertes"]
        budget["plafonds_projets"] = rep["plafonds_projets"]
        budget["dernieres_depenses"] = [{k: e.get(k) for k in ("id", "cree", "fournisseur", "montant", "devise", "projet",
                                                                "detail")} for e in mem.list_expenses()[:8]]
        rows = mem.list()
        par_type: Dict[str, int] = {}
        for r in rows:
            par_type[r["type"]] = par_type.get(r["type"], 0) + 1
        errs = [{k: e[k] for k in ("commande", "message", "occurrences", "derniere", "solution_id")}
                for e in mem.errors() if e["occurrences"] >= LOOP_THRESHOLD]
        memoire = {"total": len(rows), "a_valider": sum(1 for r in rows if not r["valide"]), "par_type": par_type,
                   "erreurs_repetees": errs[:10]}
    for a in budget["alertes"]:
        actions.append(_action(P_A_FAIRE, "kit", "budget", a, "video-kit budget --rapport"))
    if memoire["a_valider"]:
        actions.append(_action(P_SUGGESTION, "kit", "mémoire", f"{memoire['a_valider']} entrée(s) de mémoire à valider ou oublier",
                               "video-kit memoire liste"))
    for e in errs:
        if not e["solution_id"]:
            actions.append(_action(P_A_FAIRE, "kit", "erreurs",
                                   f"erreur répétée {e['occurrences']} fois sans solution notée : « {e['commande']} »",
                                   "video-kit memoire erreurs"))
    return budget, memoire


def _brands(paths: Paths, actions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    from .brand import BrandStore, validate
    from .colors import brand_contrast, brand_palette
    store = BrandStore(paths)
    out = []
    for name in store.list():
        try:
            b = store.get(name)
        except (KeyError, OSError, ValueError):
            continue
        contr = brand_contrast(b)
        out.append({"nom": b.get("nom", name), "palette": brand_palette(b), "contraste": contr,
                    "erreurs_schema": validate(b)})
        weak = [c["couple"] for c in contr if not c["aa_texte"]]
        if weak:
            actions.append(_action(P_SUGGESTION, "marque", b.get("nom", name),
                                   f"contraste sous 4,5:1 pour {', '.join(weak)} (texte courant peu lisible)",
                                   f"video-kit marque verifier {_q(b.get('nom', name))}"))
    return out


def _install(paths: Paths) -> Dict[str, Any]:
    st = _read_json(paths.state_file) or {}
    txs = st.get("transactions") or []
    last = txs[-1] if txs else None
    return {"profil": st.get("profile"), "installe_le": st.get("installed_at"), "skills": len(st.get("skills") or {}),
            "composants": len(st.get("components") or {}),
            "derniere_transaction": {k: last.get(k) for k in ("id", "kind", "started", "result")} if last else None}


def _benchmarks(paths: Paths) -> List[Dict[str, Any]]:
    if not paths.bench.is_dir():
        return []
    files = sorted((f for f in paths.bench.glob("*.json") if not f.name.startswith(".")),
                   key=lambda f: f.stat().st_mtime, reverse=True)[:5]
    return [{"fichier": str(f), "date": _dt.datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="minutes")}
            for f in files]


# ---------------------------------------------------------------------------- texte
PRIO_LABEL = {P_BLOQUANT: "BLOQUANT", P_A_FAIRE: "à faire", P_SUGGESTION: "suggestion"}


def to_text(s: Dict[str, Any], page: Optional[Path] = None) -> str:
    L = [f"Tableau de bord video-kit {s['version']} — {_when(s['genere'])}"]
    b = s["budget"]
    if b["budget"] > 0:
        L.append(f"Budget : {b['depense']:g} / {b['budget']:g} {b['devise']} (reste {b['reste']:g})")
    else:
        L.append(f"Budget : 0 {b['devise']} (aucune action payante possible)")
    acts = s["actions"]
    nb = sum(1 for a in acts if a["priorite"] == P_BLOQUANT)
    L.append(f"À faire ({len(acts)}, dont {nb} bloquant(s)) :" if acts else "À faire : rien")
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for a in acts:
        groups.setdefault((a["type"], a["cible"]), []).append(a)
    for (t, c), g in groups.items():
        L.append(f"  {t} « {c} »")
        for a in g:
            L.append(f"    [{PRIO_LABEL[a['priorite']]}] {a['message']}")
            if a["commande"]:
                L.append(f"      → {a['commande']}")
    if s["films"]:
        L.append(f"Films ({len(s['films'])}) :")
        for f in s["films"]:
            last = f["rendus"][-1] if f["rendus"] else None
            st = (f"{_vname(last['version'])} {last['qc'] or 'sans qc'}" + (" (périmé)" if f["rendu_perime"] else "")) if last \
                else "aucun rendu"
            L.append(f"  • {f['titre']} [{f['format']}] — {f['verification']['scenes']} scène(s), {st}, "
                     f"retours : {len(f['retours']['ouverts'])} ouvert(s), {len(f['retours']['a_verifier'])} à vérifier")
    if s["projets"]:
        L.append(f"Projets ({len(s['projets'])}) :")
        for p in s["projets"]:
            integ = p["integrite"]
            etat = "intacts" if integ["ok"] else "PROBLÈME"
            L.append(f"  • {p['nom']} — {p['medias']} média(s), originaux {etat} (contrôle {integ['methode']}), "
                     f"{len(p['timelines'])} timeline(s), {len(p['exports'])} export(s)")
    if s.get("animations"):
        L.append(f"Animations ({len(s['animations'])}) :")
        for an in s["animations"]:
            last = an["dernier_rendu"]
            rd = ("rendu " + ("publiable" if last.get("publiable") else "maquette")) if last else "aucun rendu"
            L.append(f"  • {an['nom']} — {an['scenes']} scène(s), voix {an['repliques_avec_voix']}/{an['repliques']}, {rd}")
    if s["marques"]:
        L.append("Marques : " + ", ".join(
            m["nom"] + " (" + ", ".join(f"{c['couple']} {c['rapport']:g}:1" for c in m["contraste"]) + ")"
            if m["contraste"] else m["nom"] for m in s["marques"]))
    m = s["memoire"]
    L.append(f"Mémoire : {m['total']} entrée(s), {m['a_valider']} à valider, {len(m['erreurs_repetees'])} erreur(s) répétée(s)")
    for e in s["erreurs"]:
        L.append(f"⚠ illisible : {e['chemin']} ({e['erreur']})")
    if page:
        L.append(f"Page : {page}")
    return "\n".join(L)


# ---------------------------------------------------------------------------- HTML
def _css() -> str:
    def vars_(t: Dict[str, str]) -> str:
        return "".join(f"--{k}:{v};" for k, v in t.items())
    return (
        ":root{" + vars_(THEMES["sombre"]) + "color-scheme:dark}"
        "@media (prefers-color-scheme: light){:root{" + vars_(THEMES["clair"]) + "color-scheme:light}}"
        "*{box-sizing:border-box}"
        "body{margin:0;background:var(--fond);color:var(--texte);font:15px/1.5 -apple-system,BlinkMacSystemFont,"
        "'Segoe UI',Helvetica,Arial,sans-serif}"
        "a{color:var(--lien)}a:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:2px}"
        ".skip{position:absolute;left:-999px}.skip:focus{left:12px;top:12px;background:var(--surface);padding:8px;z-index:9}"
        ".app{display:grid;grid-template-columns:220px 1fr;min-height:100vh}"
        "nav{position:sticky;top:0;align-self:start;height:100vh;padding:24px 16px;border-right:1px solid var(--bord)}"
        "nav .brand{font-weight:800;font-size:18px;margin:0 0 4px}nav .ver{color:var(--discret);font-size:13px;margin:0 0 20px}"
        "nav ul{list-style:none;margin:0;padding:0}nav li a{display:flex;justify-content:space-between;padding:8px 10px;"
        "border-radius:8px;color:var(--texte);text-decoration:none}nav li a:hover{background:var(--surface)}"
        ".count{color:var(--discret);font-variant-numeric:tabular-nums}"
        "main{padding:32px 40px 64px;max-width:1200px}"
        "h1{font-size:28px;margin:0 0 4px}h2{font-size:20px;margin:40px 0 12px;padding-top:8px}"
        "h3{font-size:16px;margin:0 0 6px}.muted{color:var(--discret)}"
        ".kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:20px 0}"
        ".kpi{background:var(--surface);border:1px solid var(--bord);border-radius:12px;padding:14px 16px}"
        ".kpi b{display:block;font-size:24px;line-height:1.25;font-variant-numeric:tabular-nums}.kpi span{color:var(--discret);font-size:13px}"
        ".card{background:var(--surface);border:1px solid var(--bord);border-radius:12px;padding:16px 18px;margin:0 0 12px;"
        "min-width:0}.card a,.card p{overflow-wrap:anywhere}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}"
        ".groups{list-style:none;padding:0;margin:0}.groups>li{padding:12px 0;border-bottom:1px solid var(--bord)}"
        ".groups>li:last-child{border-bottom:0}.groups h3{margin:0 0 6px}.groups h3 small{color:var(--discret);font-weight:500}"
        ".actions{list-style:none;padding:0;margin:0}.actions li{display:grid;grid-template-columns:104px 1fr;gap:10px;"
        "align-items:start;padding:5px 0}.actions .tag{justify-self:start}.actions code{display:inline-block;margin-top:4px}"
        "code{font:13px/1.4 'SF Mono',Menlo,Consolas,monospace;background:var(--fond);border:1px solid var(--bord);"
        "border-radius:6px;padding:2px 6px;word-break:break-all}"
        ".tag{display:inline-block;font-size:12px;font-weight:700;padding:2px 8px;border-radius:999px;border:1px solid currentColor}"
        ".p1,.err{color:var(--erreur)}.p2,.warn{color:var(--alerte)}.p3{color:var(--discret)}.ok{color:var(--ok)}"
        "table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:6px 8px;"
        "border-bottom:1px solid var(--bord)}th{color:var(--discret);font-weight:600}"
        "td.num{font-variant-numeric:tabular-nums}"
        ".swatches{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}.sw{width:56px}.sw i{display:block;height:32px;"
        "border-radius:6px;border:1px solid var(--bord)}.sw small{display:block;font-size:11px;color:var(--discret)}"
        "video{width:100%;max-height:360px;border-radius:8px;background:#000;margin-top:8px}"
        "details summary{cursor:pointer;color:var(--discret)}"
        "@media (max-width:820px){.app{grid-template-columns:1fr}nav{position:static;height:auto;border-right:0;"
        "border-bottom:1px solid var(--bord)}main{padding:20px}}"
        "@media print{nav{display:none}.app{display:block}video{display:none}}"
    )


def _uri(p: Optional[str]) -> Optional[str]:
    if not p:
        return None
    try:
        return Path(p).resolve().as_uri()
    except (OSError, ValueError):
        return None


def _when(iso: Optional[str]) -> str:
    """Date ISO → « 09/12/2026 04:34 » à l'heure locale de la machine."""
    try:
        return _dt.datetime.fromisoformat(str(iso)).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return str(iso or "")


def _vname(v: Any) -> str:
    return f"v{v:03d}" if isinstance(v, int) else str(v or "?")


def to_html(s: Dict[str, Any]) -> str:
    e = lambda x: html.escape("" if x is None else str(x), quote=True)  # noqa: E731

    def link(p: Optional[str], label: Optional[str] = None) -> str:
        u = _uri(p)
        return f'<a href="{e(u)}">{e(label or p)}</a>' if u else e(label or p or "")

    def cmd(c: Optional[str]) -> str:
        return f"<code>{e(c)}</code>" if c else ""

    acts = s["actions"]
    nb = {k: sum(1 for a in acts if a["priorite"] == k) for k in (1, 2, 3)}
    b = s["budget"]
    budget_txt = (f"{b['depense']:g} / {b['budget']:g} {b['devise']}" if b["budget"] > 0
                  else f"0 {b['devise']}")
    parts: List[str] = []
    parts.append(
        '<section id="accueil" aria-labelledby="t-accueil"><h1 id="t-accueil">Tableau de bord</h1>'
        f'<p class="muted">video-kit {e(s["version"])} · généré le {e(_when(s["genere"]))} · lecture seule : '
        'cette page ne modifie rien et n\'envoie rien.</p><div class="kpis">'
        f'<div class="kpi"><b class="{"p1" if nb[1] else "ok"}">{nb[1]}</b><span>bloquant(s)</span></div>'
        f'<div class="kpi"><b>{nb[2]}</b><span>action(s) à faire</span></div>'
        f'<div class="kpi"><b>{len(s["films"])}</b><span>film(s)</span></div>'
        f'<div class="kpi"><b>{len(s["projets"])}</b><span>projet(s)</span></div>'
        f'<div class="kpi"><b class="{"warn" if b.get("alertes") else ""}">{e(budget_txt)}</b><span>budget du mois'
        f'{"" if b["payant_autorise"] else " · aucune action payante"}</span></div></div>')
    if acts:
        groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for a in acts:
            groups.setdefault((a["type"], a["cible"]), []).append(a)
        items = "".join(
            f'<li><h3>{e(c)} <small>· {e(t)}</small></h3><ul class="actions">' + "".join(
                f'<li><span class="tag p{a["priorite"]}">{e(PRIO_LABEL[a["priorite"]])}</span><div>{e(a["message"])}'
                f'{"<br>" + cmd(a["commande"]) if a["commande"] else ""}</div></li>' for a in g) + "</ul></li>"
            for (t, c), g in groups.items())
        parts.append(f'<h2 id="t-actions">Prochaines actions</h2><div class="card"><ul class="groups">{items}</ul></div>')
    else:
        parts.append('<h2 id="t-actions">Prochaines actions</h2><div class="card ok">Rien à faire.</div>')

    # Films
    fparts = []
    for f in s["films"]:
        v = f["verification"]
        rows = "".join(
            f'<tr><td>{e(_vname(r["version"]))}</td>'
            f'<td>{e(_when(r["date"]))}</td><td class="num">{e(r["duree_s"])} s</td>'
            f'<td class="num">{e(r["scenes_recalculees"])}</td>'
            f'<td class="{ {0: "ok", 1: "warn", 2: "err"}.get(r["qc_code"], "muted")}">{e(r["qc"] or "—")}</td>'
            f'<td>{link(r["video"], "vidéo")}</td></tr>' for r in reversed(f["rendus"]))
        last = f["rendus"][-1] if f["rendus"] else None
        player = (f'<video controls preload="none" src="{e(_uri(last["video"]))}" '
                  f'aria-label="Dernier rendu de {e(f["titre"])}"></video>') if last and _uri(last["video"]) else ""
        rets = "".join(f'<li><b>#{e(r["id"])}</b> [{e(r.get("scene") or "général")}] {e(r["note"])}</li>'
                       for r in f["retours"]["ouverts"] + f["retours"]["a_verifier"])
        probs = "".join(f'<li class="{ {"erreur": "err", "alerte": "warn"}.get(p["niveau"], "muted")}">'
                        f'[{e(p["scene"] or "film")}] {e(p["message"])}</li>' for p in v["problemes"])
        fparts.append(
            f'<article class="card"><h3>{e(f["titre"])} <span class="muted">· {e(f["format"])}</span></h3>'
            f'<p class="muted">{link(f["dossier"])} · {e(v["scenes"])} scène(s) · durée estimée {e(v["duree_estimee_s"])} s'
            f'{" · marque " + e(f["marque"]) if f["marque"] else ""}</p>'
            f'<p>Vérification : <span class="{"err" if v["erreurs"] else "ok"}">{e(v["erreurs"])} erreur(s)</span>, '
            f'<span class="{"warn" if v["alertes"] else "ok"}">{e(v["alertes"])} alerte(s)</span>'
            f'{" · " + link(f["storyboard"], "storyboard") if f["storyboard"] else " · pas de storyboard"}'
            f'{" (périmé)" if f["storyboard_perime"] else ""}</p>'
            + (f'<details><summary>Problèmes du script</summary><ul>{probs}</ul></details>' if probs else "")
            + (f'<table><thead><tr><th scope="col">Rendu</th><th scope="col">Date</th><th scope="col">Durée</th>'
               f'<th scope="col">Scènes recalculées</th><th scope="col">Contrôle qualité</th><th scope="col">Fichier</th>'
               f'</tr></thead><tbody>{rows}</tbody></table>' if rows else '<p class="muted">Aucun rendu.</p>')
            + (f'<p class="warn">Le script a changé depuis ce rendu.</p>' if f["rendu_perime"] else "")
            + (f'<p class="warn">Voix système Apple : maquette à usage personnel, non publiable.</p>'
               if last and not last["publication_autorisee_voix"] else "")
            + player
            + (f'<h3 style="margin-top:12px">Retours en cours</h3><ul>{rets}</ul>' if rets else "")
            + f'<p class="muted">Retours clos : {e(f["retours"]["clos"])}</p></article>')
    parts.append('<h2 id="t-films">Films</h2>' + ("".join(fparts) or '<p class="muted">Aucun film connu.</p>'))

    # Projets
    pparts = []
    for p in s["projets"]:
        i = p["integrite"]
        detail = ", ".join(x for x in (
            ("absents : " + ", ".join(i["absents"])) if i["absents"] else "",
            ("modifiés : " + ", ".join(i["modifies"])) if i["modifies"] else "",
            ("étages manquants : " + ", ".join(i["etages_manquants"])) if i["etages_manquants"] else "") if x)
        exps = "".join(f'<li>{link(x["fichier"], Path(x["fichier"]).name)} <span class="muted">'
                       f'({x["taille"] / 1e6:.1f} Mo)</span></li>' for x in p["exports"])
        tls = "".join(f"<li>{link(t, Path(t).name)}</li>" for t in p["timelines"])
        da = p["derniere_action"] or {}
        pparts.append(
            f'<article class="card"><h3>{e(p["nom"])}</h3><p class="muted">{link(p["dossier"])}'
            f'{" · marque " + e(p["marque"]) if p["marque"] else ""}</p>'
            f'<p>{e(p["medias"])} média(s) · originaux : '
            f'<span class="{"ok" if i["ok"] else "err"}">{"intacts" if i["ok"] else "PROBLÈME"}</span>'
            f' <span class="muted">(contrôle {e(i["methode"])})</span>{" — " + e(detail) if detail else ""}</p>'
            + (f"<h3>Timelines</h3><ul>{tls}</ul>" if tls else "")
            + (f"<h3>Exports</h3><ul>{exps}</ul>" if exps else "")
            + (f'<p class="muted">Dernière action : {e(da.get("action"))} — {e(da.get("detail"))} '
               f'({e(_when(da.get("date")))})</p>' if da else "")
            + "</article>")
    parts.append('<h2 id="t-projets">Projets</h2>' +
                 ('<div class="grid">' + "".join(pparts) + "</div>" if pparts else '<p class="muted">Aucun projet connu.</p>'))

    # Budget
    deps = "".join(f'<tr><td>{e((d["cree"] or "")[:10])}</td><td>{e(d["fournisseur"])}</td>'
                   f'<td class="num">{e(d["montant"])} {e(d["devise"])}</td><td>{e(d.get("projet") or "—")}</td>'
                   f'<td>{e(d.get("detail") or "")}</td></tr>' for d in b.get("dernieres_depenses", []))
    alerts = "".join(f'<li class="warn">{e(a)}</li>' for a in b.get("alertes", []))
    reste_txt = f" · reste {b['reste']:g} {e(b['devise'])}" if b["budget"] > 0 else ""
    parts.append(
        '<h2 id="t-budget">Budget et coûts</h2><div class="card">'
        f'<p>Budget du mois : <b>{e(budget_txt)}</b>'
        f'{reste_txt} · '
        f'{"actions payantes possibles dans la limite du reste" if b["payant_autorise"] else "aucune action payante possible"}'
        '</p>' + (f"<ul>{alerts}</ul>" if alerts else "")
        + (f'<table><thead><tr><th scope="col">Date</th><th scope="col">Fournisseur</th><th scope="col">Montant</th>'
           f'<th scope="col">Projet</th><th scope="col">Détail</th></tr></thead><tbody>{deps}</tbody></table>'
           if deps else '<p class="muted">Aucune dépense notée.</p>')
        + '<p class="muted">Le kit ne connaît aucun tarif : seules les dépenses notées apparaissent.</p></div>')

    # Marques
    mparts = []
    for m in s["marques"]:
        sw = "".join(f'<div class="sw"><i style="background:{e(c)}" aria-hidden="true"></i><small>{e(k)}<br>{e(c)}</small></div>'
                     for k, c in m["palette"].items())
        cr = "".join(f'<li class="{"ok" if c["aa_texte"] else ("warn" if c["aa_grand_texte"] else "err")}">'
                     f'{e(c["couple"])} : {e(c["rapport"])}:1 '
                     f'({"AA texte" if c["aa_texte"] else ("AA grand texte seulement" if c["aa_grand_texte"] else "insuffisant")})'
                     f'</li>' for c in m["contraste"])
        mparts.append(f'<article class="card"><h3>{e(m["nom"])}</h3><div class="swatches">{sw}</div>'
                      + (f"<ul>{cr}</ul>" if cr else "")
                      + ("".join(f'<p class="err">{e(x)}</p>' for x in m["erreurs_schema"])) + "</article>")
    parts.append('<h2 id="t-marques">Marques</h2>' +
                 ('<div class="grid">' + "".join(mparts) + "</div>" if mparts else '<p class="muted">Aucune marque.</p>'))

    # Mémoire, installation, introuvables
    mem = s["memoire"]
    types = ", ".join(f"{k} : {v}" for k, v in sorted(mem["par_type"].items())) or "—"
    errs = "".join(f'<li class="warn">{e(x["commande"])} — {e(x["message"])} ({e(x["occurrences"])} fois)</li>'
                   for x in mem["erreurs_repetees"])
    inst = s["installation"]
    tx = inst["derniere_transaction"] or {}
    intr = "".join(f"<li>{e(x)}</li>" for x in s["introuvables"])
    bad = "".join(f'<li class="err">{e(x["chemin"])} — {e(x["erreur"])}</li>' for x in s["erreurs"])
    parts.append(
        '<h2 id="t-kit">Mémoire et installation</h2><div class="grid">'
        f'<article class="card"><h3>Mémoire</h3><p>{e(mem["total"])} entrée(s), {e(mem["a_valider"])} à valider</p>'
        f'<p class="muted">{e(types)}</p>' + (f"<ul>{errs}</ul>" if errs else "") + "</article>"
        f'<article class="card"><h3>Installation</h3><p>Profil : {e(inst["profil"] or "non installé par le kit")}</p>'
        f'<p class="muted">{e(inst["composants"])} composant(s), {e(inst["skills"])} skill(s)'
        + (f' · dernière transaction {e(tx.get("kind"))} {e(tx.get("result"))} ({e((tx.get("started") or "")[:10])})' if tx else "")
        + '</p><p class="muted">Diagnostic complet : <code>video-kit doctor</code></p></article></div>'
        + (f'<div class="card"><h3>Dossiers connus introuvables</h3><ul>{intr}</ul></div>' if intr else "")
        + (f'<div class="card"><h3>Dossiers illisibles</h3><ul>{bad}</ul></div>' if bad else ""))

    nav_items = [("accueil", "Accueil", None), ("t-actions", "Prochaines actions", len(acts)),
                 ("t-films", "Films", len(s["films"])), ("t-projets", "Projets", len(s["projets"])),
                 ("t-budget", "Budget", None), ("t-marques", "Marques", len(s["marques"])),
                 ("t-kit", "Mémoire et installation", None)]
    nav = "".join(f'<li><a href="#{a}">{e(lbl)}{f"<span class=count>{n}</span>" if n is not None else ""}</a></li>'
                  for a, lbl, n in nav_items)
    csp = ("default-src 'none'; style-src 'unsafe-inline'; img-src file: data:; media-src file:; "
           "base-uri 'none'; form-action 'none'")
    return ("<!DOCTYPE html>\n<html lang=\"fr\"><head><meta charset=\"utf-8\">"
            f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="referrer" content="no-referrer">'
            f"<title>Tableau de bord — video-kit</title><style>{_css()}</style></head><body>"
            '<a class="skip" href="#contenu">Aller au contenu</a><div class="app">'
            f'<nav aria-label="Sections"><p class="brand">video-kit</p><p class="ver">{e(s["version"])}</p>'
            f"<ul>{nav}</ul></nav><main id=\"contenu\">{''.join(parts)}</main></div></body></html>\n")


def write_page(s: Dict[str, Any], dest: Path) -> Path:
    dest = Path(dest).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name("." + dest.name + ".tmp")
    tmp.write_text(to_html(s), encoding="utf-8")
    os.replace(tmp, dest)
    return dest


def default_page(paths: Optional[Paths] = None) -> Path:
    return (paths or Paths()).state_dir / "tableau" / "index.html"
