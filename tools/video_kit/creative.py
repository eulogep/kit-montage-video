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
    result = stats() if a.action == "stats" else search(a.categorie, a.tag, a.limite, a.complet, a.recreation)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
