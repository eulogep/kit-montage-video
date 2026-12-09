"""Identité de marque (« Brand DNA ») : un fichier JSON par marque, validé, exportable, applicable.

Consommateurs :
- HyperFrames lit `frame.md`, `design.md` ou `DESIGN.md` à la racine d'un projet (skills/hyperframes/references/look.md) :
  `appliquer` y écrit un `design.md` au même format que ses presets (front matter colors/typography + règles) ;
- `video-kit qc --marque` applique la sonie cible et les limites de sous-titres de la marque.
Rien n'est jamais écrasé sans sauvegarde ; `supprimer` déplace le fichier dans les sauvegardes.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import Paths, load_json, now_iso

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
DESIGN_FILES = ("frame.md", "design.md", "DESIGN.md")


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if not s:
        raise ValueError("nom de marque vide")
    return s[:60]


def template(name: str, source: str = "utilisateur") -> Dict[str, Any]:
    t = now_iso()
    return {
        "schema": 1, "nom": name,
        "couleurs": {"primaire": None, "secondaire": None, "fond": None, "texte": None, "accents": []},
        "polices": {"titres": None, "texte": None, "fichiers": []},
        "logos": [],
        "rythme": {"coupes_par_minute": None, "duree_plan_moyenne_s": None},
        "transitions": [],
        "sous_titres": {"police": None, "taille_px": None, "couleur": None, "contour": None,
                        "position": "bas", "max_caracteres_ligne": 42, "max_caracteres_seconde": 20},
        "habillage_sonore": {"musique": None, "loudness_lufs": -14},
        "interdits": [], "exemples_valides": [], "notes": "",
        "provenance": {"source": source, "cree": t, "maj": t},
    }


def validate(brand: Dict[str, Any]) -> List[str]:
    """Liste des problèmes (vide = valide). Les champs inconnus sont refusés : une faute de frappe ne doit pas
    être ignorée en silence."""
    errs: List[str] = []
    ref = template("x")
    if brand.get("schema") != 1:
        errs.append("schema : 1 attendu")
    if not isinstance(brand.get("nom"), str) or not brand["nom"].strip():
        errs.append("nom manquant")
    for key in brand:
        if key not in ref:
            errs.append(f"champ inconnu : {key}")
    for section in ("couleurs", "polices", "rythme", "sous_titres", "habillage_sonore", "provenance"):
        val = brand.get(section, {})
        if not isinstance(val, dict):
            errs.append(f"{section} : objet attendu")
            continue
        for k in val:
            if k not in ref[section]:
                errs.append(f"{section}.{k} : champ inconnu")
    cols = brand.get("couleurs", {}) if isinstance(brand.get("couleurs"), dict) else {}
    for k in ("primaire", "secondaire", "fond", "texte"):
        v = cols.get(k)
        if v is not None and not (isinstance(v, str) and HEX.match(v)):
            errs.append(f"couleurs.{k} : {v!r} n'est pas une couleur #RRGGBB")
    for i, v in enumerate(cols.get("accents", []) or []):
        if not (isinstance(v, str) and HEX.match(v)):
            errs.append(f"couleurs.accents[{i}] : {v!r} n'est pas une couleur #RRGGBB")
    st = brand.get("sous_titres", {}) if isinstance(brand.get("sous_titres"), dict) else {}
    if st.get("position") not in (None, "bas", "centre", "haut"):
        errs.append("sous_titres.position : bas, centre ou haut")
    _range(errs, "sous_titres.max_caracteres_ligne", st.get("max_caracteres_ligne"), 10, 80)
    _range(errs, "sous_titres.max_caracteres_seconde", st.get("max_caracteres_seconde"), 5, 40)
    _range(errs, "sous_titres.taille_px", st.get("taille_px"), 8, 400)
    for k in ("couleur", "contour"):
        v = st.get(k)
        if v is not None and not (isinstance(v, str) and HEX.match(v)):
            errs.append(f"sous_titres.{k} : {v!r} n'est pas une couleur #RRGGBB")
    hs = brand.get("habillage_sonore", {}) if isinstance(brand.get("habillage_sonore"), dict) else {}
    _range(errs, "habillage_sonore.loudness_lufs", hs.get("loudness_lufs"), -30, -5)
    ry = brand.get("rythme", {}) if isinstance(brand.get("rythme"), dict) else {}
    _range(errs, "rythme.coupes_par_minute", ry.get("coupes_par_minute"), 0, 600)
    _range(errs, "rythme.duree_plan_moyenne_s", ry.get("duree_plan_moyenne_s"), 0.1, 600)
    for k in ("transitions", "interdits", "exemples_valides", "logos"):
        v = brand.get(k, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            errs.append(f"{k} : liste de textes attendue")
    return errs


def _range(errs: List[str], label: str, v: Any, lo: float, hi: float) -> None:
    if v is None:
        return
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        errs.append(f"{label} : {v!r} hors de [{lo:g}, {hi:g}]")


class BrandStore:
    def __init__(self, paths: Optional[Paths] = None):
        self.paths = paths or Paths()
        self.dir = self.paths.state_dir / "marques"

    def path(self, name: str) -> Path:
        return self.dir / (slugify(name) + ".json")

    def list(self) -> List[str]:
        return sorted(p.stem for p in self.dir.glob("*.json")) if self.dir.is_dir() else []

    def get(self, name: str) -> Dict[str, Any]:
        p = self.path(name)
        if not p.exists():
            raise KeyError(f"marque inconnue : {name} (marques : {', '.join(self.list()) or 'aucune'})")
        return load_json(p)

    def save(self, brand: Dict[str, Any], overwrite: bool = False) -> Path:
        errs = validate(brand)
        if errs:
            raise ValueError("marque invalide :\n  " + "\n  ".join(errs))
        p = self.path(brand["nom"])
        if p.exists():
            if not overwrite:
                raise FileExistsError(f"la marque {brand['nom']} existe déjà ({p}) : --remplacer pour la remplacer (avec sauvegarde)")
            self._backup(p)
        brand.setdefault("provenance", {})["maj"] = now_iso()
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(brand, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(p)
        return p

    def remove(self, name: str) -> Path:
        p = self.path(name)
        if not p.exists():
            raise KeyError(f"marque inconnue : {name}")
        return self._backup(p, move=True)

    def _backup(self, p: Path, move: bool = False) -> Path:
        dest = self.paths.backups / ("marques-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        dest.mkdir(parents=True, exist_ok=True)
        (shutil.move if move else shutil.copy2)(str(p), str(dest / p.name))
        return dest / p.name


# ---------------------------------------------------------------------------- consommateurs
def qc_overrides(brand: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    lufs = brand.get("habillage_sonore", {}).get("loudness_lufs")
    if lufs is not None:
        out["loudness_lufs"] = lufs
    st = brand.get("sous_titres", {})
    if st.get("max_caracteres_ligne"):
        out["subtitle_max_chars"] = st["max_caracteres_ligne"]
    if st.get("max_caracteres_seconde"):
        out["subtitle_max_cps"] = st["max_caracteres_seconde"]
    from .colors import brand_palette
    pal = brand_palette(brand)
    if pal:
        out["palette"] = pal
    return out


def design_md(brand: Dict[str, Any]) -> str:
    """design.md au format des presets HyperFrames (front matter YAML simple + règles en clair)."""
    c, p, st = brand["couleurs"], brand["polices"], brand["sous_titres"]
    q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  (chaîne YAML valide)
    lines = ["---", "version: alpha", f"name: {q(brand['nom'] + ' — identité de marque (video-kit)')}",
             f"description: {q('Généré par video-kit marque appliquer depuis la marque ' + brand['nom'] + '. Les valeurs viennent de la marque : ne pas les remplacer par des valeurs par défaut.')}",
             "colors:"]
    for k, label in (("primaire", "primary"), ("secondaire", "secondary"), ("fond", "background"), ("texte", "text")):
        if c.get(k):
            lines.append(f"  {label}: {q(c[k])}")
    for i, a in enumerate(c.get("accents") or []):
        lines.append(f"  accent-{i + 1}: {q(a)}")
    lines.append("typography:")
    if p.get("titres"):
        lines.append(f"  display: {{ fontFamily: {q(p['titres'])} }}")
    if p.get("texte"):
        lines.append(f"  body: {{ fontFamily: {q(p['texte'])} }}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {brand['nom']}")
    lines.append("")
    if p.get("fichiers"):
        lines.append("Fichiers de polices (à déclarer en `@font-face` depuis `assets/fonts/`) : " + ", ".join(p["fichiers"]))
    if brand.get("logos"):
        lines.append("Logos (vrais fichiers de la marque, ne jamais les redessiner) : " + ", ".join(brand["logos"]))
    ry = brand["rythme"]
    if ry.get("coupes_par_minute") or ry.get("duree_plan_moyenne_s"):
        lines.append(f"Rythme : {ry.get('coupes_par_minute') or '—'} coupes/min, plan moyen {ry.get('duree_plan_moyenne_s') or '—'} s.")
    if brand.get("transitions"):
        lines.append("Transitions autorisées : " + ", ".join(brand["transitions"]) + ".")
    sub = [f"position {st.get('position')}"]
    for k, lab in (("police", "police"), ("taille_px", "taille px"), ("couleur", "couleur"), ("contour", "contour")):
        if st.get(k):
            sub.append(f"{lab} {st[k]}")
    sub.append(f"≤ {st.get('max_caracteres_ligne')} caractères par ligne, ≤ {st.get('max_caracteres_seconde')} caractères/s")
    lines.append("Sous-titres : " + ", ".join(sub) + ".")
    hs = brand["habillage_sonore"]
    lines.append(f"Son : sonie cible {hs.get('loudness_lufs')} LUFS" + (f" ; musique : {hs['musique']}" if hs.get("musique") else "") + ".")
    if brand.get("interdits"):
        lines.append("")
        lines.append("BANNED : " + " ; ".join(brand["interdits"]) + ".")
    if brand.get("exemples_valides"):
        lines.append("")
        lines.append("Exemples validés par la marque : " + " ; ".join(brand["exemples_valides"]) + ".")
    if brand.get("notes"):
        lines.append("")
        lines.append(brand["notes"])
    return "\n".join(lines) + "\n"


def apply_to_project(brand: Dict[str, Any], project: Path, force: bool = False) -> Path:
    project = Path(project)
    if not project.is_dir():
        raise FileNotFoundError(f"dossier de projet introuvable : {project}")
    existing = [project / f for f in DESIGN_FILES if (project / f).exists()]
    target = project / "design.md"
    if existing and not force:
        raise FileExistsError(f"{existing[0].name} existe déjà dans le projet (HyperFrames lit le premier de "
                              f"{', '.join(DESIGN_FILES)}) : --force pour le remplacer (sauvegarde *.avant-video-kit)")
    for e in existing:
        bak = e.with_name(e.name + ".avant-video-kit-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.move(str(e), str(bak))
    target.write_text(design_md(brand), encoding="utf-8")
    return target
