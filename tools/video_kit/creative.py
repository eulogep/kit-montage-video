"""Read-only creative reference search. No prompt execution or network access."""
import json
from collections import Counter
from .core import KIT_ROOT

CATEGORIES = {"motion", "3d", "explainer", "interactive"}

def load():
    data = json.loads((KIT_ROOT / "manifests" / "creative-references.json").read_text(encoding="utf-8"))
    rows = data["entries"]
    if data["schema"] != 1 or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Registre créatif invalide")
    if any(r["category"] not in CATEGORIES or r["rights"] != "unknown" for r in rows):
        raise ValueError("Catégorie ou statut de droits inattendu")
    return data

def search(category=None, tags=(), limit=10, complete=False, remake=False):
    if not 1 <= limit <= 100:
        raise ValueError("limite attendue : 1 à 100")
    wanted = {t.casefold() for t in tags}
    data = load()
    matches = [r for r in data["entries"] if
               (category is None or r["category"] == category)
               and wanted <= {t.casefold() for t in r["tags"]}
               and (not complete or not r["partial"])
               and (not remake or r["remake"])]
    matches.sort(key=lambda r: (r["partial"], not r["remake"], r["id"]))
    return {"source": data["source"], "commit": data["commit"],
            "total": len(matches), "entries": matches[:limit],
            "notice": "Références uniquement ; droits tiers non vérifiés, aucune autorisation de réutilisation."}

def stats():
    data = load()
    rows = data["entries"]
    return {"source": data["source"], "commit": data["commit"], "total": len(rows),
            "partial": sum(r["partial"] for r in rows), "remakes": sum(r["remake"] for r in rows),
            "categories": dict(Counter(r["category"] for r in rows)),
            "tags": dict(Counter(t for r in rows for t in r["tags"]))}

def command(a):
    if a.action == "suggerer":
        from pathlib import Path
        sb = json.loads(Path(a.storyboard).read_text(encoding="utf-8"))
        print(json.dumps(suggest(sb, a.par_scene, a.brief or ""), ensure_ascii=False, indent=2))
        return 0
    result = stats() if a.action == "stats" else search(a.categorie, a.tag, a.limite, a.complet, a.recreation)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- recettes originales et sélection de techniques
def load_recipes():
    data = json.loads((KIT_ROOT / "manifests" / "creative-recipes.json").read_text(encoding="utf-8"))
    rows = data["recettes"]
    if data["schema"] != 1 or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Recettes créatives invalides")
    return data


def _score(recipe, scene, brief_text):
    """Indices explicites seulement (section, ponctuation, mots, motifs, accessoires, titre, brief) : pas de
    jugement esthétique. Retourne (score, raisons)."""
    import re
    ind = recipe["indices"]
    line = (scene.get("line") or "").lower()
    section = (scene.get("section") or "").lower()
    props = {str(p.get("type", p) if isinstance(p, dict) else p).lower() for p in scene.get("props") or []}
    score, why = 0, []
    if any(s in section for s in ind.get("sections", [])):
        score, why = score + 2, why + [f"section « {scene.get('section')} »"]
    for p in ind.get("ponctuation", []):
        if p in line:
            score, why = score + 1, why + [f"« {p} »"]
    hits = [m for m in ind.get("mots", []) if re.search(r"(?<!\w)" + re.escape(m.strip()) + r"(?!\w)", line)]
    if hits:
        score, why = score + 2, why + ["mots : " + ", ".join(h.strip() for h in hits[:3])]
    if any(re.search(m, line) for m in ind.get("motifs", [])):
        score, why = score + 2, why + ["nombre dans la réplique"]
    if props & set(ind.get("props", [])):
        score, why = score + 3, why + ["accessoire " + ", ".join(sorted(props & set(ind["props"])))]
    if ind.get("titre") and scene.get("title"):
        score, why = score + 3, why + ["carton titre"]
    bh = [b for b in ind.get("brief", []) if b in brief_text]
    if bh:
        score, why = score + 2, why + ["brief : " + ", ".join(bh[:2])]
    return score, why


def suggest(storyboard, per_scene=2, brief_text=""):
    """Propose, scène par scène, les recettes dont les indices apparaissent dans le storyboard, et les tags du
    catalogue pour chercher de l'inspiration. Ne modifie rien ; l'humain choisit."""
    if not 1 <= per_scene <= 5:
        raise ValueError("par scène : 1 à 5")
    recipes = load_recipes()["recettes"]
    brief = (brief_text + " " + json.dumps({k: v for k, v in storyboard.items() if k != "scenes"},
                                           ensure_ascii=False)).lower()
    out, used = [], Counter()
    for i, scene in enumerate(storyboard.get("scenes") or [], 1):
        ranked = []
        for r in recipes:
            sc, why = _score(r, scene, brief)
            if sc > 0:
                ranked.append((-sc, used[r["id"]], r["id"], r, why))
        ranked.sort(key=lambda x: x[:3])
        picks = [{"recette": r["id"], "nom": r["nom"], "score": -s, "raisons": why, "techniques": r["techniques"],
                  "cout_rendu": r["cout_rendu"]} for s, _, _, r, why in ranked[:per_scene]]
        for p in picks:
            used[p["recette"]] += 1  # à score égal, varier plutôt que répéter
        out.append({"scene": i, "propositions": picks})
    tags = sorted({t for s in out for p in s["propositions"] for t in p["techniques"]})
    ref_counts = {t: search(tags=[t], limit=1)["total"] for t in tags if t in stats()["tags"]}
    return {"statut": load_recipes()["statut"], "scenes": out, "inspiration_catalogue": ref_counts,
            "notice": "Suggestions par indices explicites ; recettes non validées par un monteur. Les références du "
                      "catalogue servent d'inspiration seulement (droits inconnus)."}
