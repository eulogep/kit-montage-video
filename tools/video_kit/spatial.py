"""Spatial Intelligence (P10) : contrôle de la composition **à l'écran**, après caméra et transformations.

Le runtime de scène relève, à chaque instant échantillonné, les éléments dessinés (textes, sous-titres, visages,
accessoires) avec leur boîte **en coordonnées d'écran** (matrice réelle du canvas : caméra, jeu, zoom compris),
leur opacité effective et leur ordre de dessin. Ce module analyse ces relevés ; il n'a besoin d'aucun navigateur
(testable avec des relevés synthétiques).

Règles (niveau « critique » = défaut à corriger ; « alerte » = à examiner) :
- texte_hors_cadre (critique) : texte lisible dont une partie sort de l'image ;
- texte_hors_zone_sure (alerte) : texte hors de la zone de sécurité des titres (5 % de marge) ;
- texte_trop_petit (alerte) : corps à l'écran sous le seuil (30 px en 1080p) ;
- visage_masque (critique) : un élément dessiné après un visage le recouvre ;
- visage_coupe (critique) : visage en partie hors cadre (un personnage peut être coupé, pas son visage) ;
- sous_titre_masque (critique) : le sous-titre recouvre une information (texte, accessoire, visage) ;
- texte_masque (critique) : un visage ou un accessoire dessiné après un texte lisible en cache plus d'un quart ;
- collision_textes (alerte) : deux textes lisibles se chevauchent ;
- residu (critique) : élément à demi effacé (opacité entre 2 % et 30 %) qui persiste — un fondu doit finir à 0,
  sauf « fantôme » déclaré ;
- element_trop_petit (alerte) : accessoire visible de moins de 0,2 % de l'image ;
- points_focaux (alerte) : plus de deux éléments « focus » visibles en même temps ;
- focal_hors_cadre (critique) : élément « focus » entièrement sorti du cadre (bien placé dans le décor, invisible
  après cadrage).
Ce qui n'est pas un défaut, et pourquoi :
- un élément **entièrement** hors champ (non focal) n'est pas vu : un insert exclut normalement le reste du décor ;
- un passage de bord ou un recouvrement bref (< 0,5 s : un objet qui en survole un autre) est « transitoire », un passage plus long dont la part visible croît ou décroît
  sans cesse (recul de caméra, entrée) est un « passage » (alertes) ; un texte ou un visage qui **reste** coupé
  (part visible stable) est critique ;
- une occlusion déclarée voulue (`voulu`, ex. le mur qui monte devant le personnage) et un passage de bord déclaré
  (`bord`, ex. un personnage qui entre dans le champ) ne sont pas signalés ;
- un élément de surface quasi nulle (< 4 px², ex. une apparition à l'échelle 0) n'est pas visible ;
- les alertes de moins de 0,5 s (collision pendant un vol, texte qui grandit) sont du mouvement, pas une composition.
Les instants de transition sont exclus des règles de cadrage (l'image composite y est volontairement déformée).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA = "video-kit-spatial/1"
W, H = 1920, 1080

DEFAULTS = {
    "texte_min_px": 30.0,
    "zone_sure": 0.05,            # marge des titres (fraction de l'image)
    "alpha_lisible": 0.3,
    "alpha_residu": (0.02, 0.3),
    "residu_min_s": 0.4,
    "visage_recouvrement": 0.12,  # part du visage recouverte
    "visage_visible_min": 0.9,
    "sous_titre_recouvrement": 0.10,
    "collision_textes": 0.15,
    "texte_recouvrement": 0.25,
    "element_min_surface": 0.002,
    "focus_max": 2,
    "cadrage_transitoire_s": 0.5,  # en deçà : passage de bord pendant un mouvement (alerte)
    "alerte_min_s": 0.5,           # en deçà : mouvement, pas composition
    "surface_min_px2": 4.0,
}

CRITICAL = {"texte_hors_cadre", "texte_masque", "visage_masque", "visage_coupe", "sous_titre_masque", "residu", "focal_hors_cadre"}
FRAMING = {"texte_hors_cadre", "visage_coupe"}
MOTION = FRAMING | {"texte_masque", "visage_masque"}   # brefs (< 0,5 s) : un vol, un passage — pas une composition


def _area(b) -> float:
    return max(0.0, b["w"]) * max(0.0, b["h"])


def _inter(a, b) -> float:
    x0, y0 = max(a["x"], b["x"]), max(a["y"], b["y"])
    x1, y1 = min(a["x"] + a["w"], b["x"] + b["w"]), min(a["y"] + a["h"], b["y"] + b["h"])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _visible_fraction(b, w=W, h=H) -> float:
    a = _area(b)
    return _inter(b, {"x": 0, "y": 0, "w": w, "h": h}) / a if a > 0 else 1.0


def _within(b, m, w=W, h=H) -> bool:
    return b["x"] >= m * w and b["y"] >= m * h and b["x"] + b["w"] <= w * (1 - m) and b["y"] + b["h"] <= h * (1 - m)


def frame_issues(els: Sequence[Dict[str, Any]], cfg: Optional[Dict[str, Any]] = None,
                 w: int = W, h: int = H) -> List[Tuple[str, str, Dict[str, Any]]]:
    """Problèmes d'une image : [(règle, étiquette, détail)]."""
    c = dict(DEFAULTS, **(cfg or {}))
    out = []
    vis = [e for e in els if not e.get("trans") and _area(e) >= c["surface_min_px2"]]
    texts = [e for e in vis if e["kind"] == "texte" and e["alpha"] >= c["alpha_lisible"] and not e.get("deco")]
    faces = [e for e in vis if e["kind"] == "visage" and e["alpha"] >= 0.5]
    props = [e for e in vis if e["kind"] == "accessoire" and e["alpha"] >= 0.5]
    subs = [e for e in els if e["kind"] == "sous-titre"]
    for e in texts:
        f = _visible_fraction(e, w, h)
        if f <= 0.0:
            if e.get("focus"):
                out.append(("focal_hors_cadre", e["label"], {}))
            continue
        if f < 0.98:
            if not e.get("bord"):
                out.append(("texte_hors_cadre", e["label"], {"visible": round(f, 2)}))
        elif not _within(e, c["zone_sure"], w, h):
            out.append(("texte_hors_zone_sure", e["label"], {}))
        if e.get("size") is not None and e["size"] < c["texte_min_px"] and f > 0.5:
            out.append(("texte_trop_petit", e["label"], {"px": round(e["size"], 1)}))
    for fa in faces:
        f = _visible_fraction(fa, w, h)
        if 0.0 < f < c["visage_visible_min"] and not fa.get("bord"):
            out.append(("visage_coupe", fa["label"], {"visible": round(f, 2)}))
        fa_area = _area(fa)
        for e in vis:
            if e is fa or e["seq"] <= fa["seq"] or e.get("porte") or e.get("voulu") or e["alpha"] < 0.5:
                continue
            if e["kind"] not in ("texte", "accessoire", "visage"):
                continue
            if fa_area and _inter(e, fa) / fa_area > c["visage_recouvrement"]:
                out.append(("visage_masque", fa["label"], {"par": e["label"], "part": round(_inter(e, fa) / fa_area, 2)}))
    covers = [e for e in vis if e["kind"] in ("visage", "accessoire") and e["alpha"] >= 0.5
              and not e.get("porte") and not e.get("voulu") and not e.get("deco")]
    for e in texts:
        a = _area(e)
        for o in covers:
            if o["seq"] > e["seq"] and a and _inter(e, o) / a > c["texte_recouvrement"]:
                out.append(("texte_masque", e["label"], {"par": o["label"], "part": round(_inter(e, o) / a, 2)}))
                break
    for s in subs:
        for e in texts + props + faces:
            a = _area(e)
            if a and _inter(s, e) / a > c["sous_titre_recouvrement"]:
                out.append(("sous_titre_masque", e["label"], {"part": round(_inter(s, e) / a, 2)}))
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            m = min(_area(a), _area(b))
            if m and _inter(a, b) / m > c["collision_textes"]:
                out.append(("collision_textes", f"{a['label']} / {b['label']}", {}))
    lo, hi = c["alpha_residu"]
    for e in vis:
        if lo <= e["alpha"] < hi and not e.get("ghost") and e["kind"] in ("texte", "accessoire") \
                and _visible_fraction(e, w, h) > 0.2:
            out.append(("residu", e["label"], {"alpha": round(e["alpha"], 2)}))
    for e in props:
        # taille propre de l'objet à l'écran (un objet coupé par le bord n'est pas « petit »)
        if not e.get("deco") and _visible_fraction(e, w, h) > 0 and _area(e) < c["element_min_surface"] * w * h:
            out.append(("element_trop_petit", e["label"], {}))
    foc = [e for e in vis if e.get("focus") and e["alpha"] >= 0.6]
    if len(foc) > c["focus_max"]:
        out.append(("points_focaux", " + ".join(e["label"] for e in foc), {"n": len(foc)}))
    return out


def _crossing(vals) -> bool:
    """Fraction visible strictement monotone sur l'intervalle : l'élément entre ou sort du cadre."""
    v = [x for x in vals if x is not None]
    if len(v) < 2:
        return False
    d = [b - a for a, b in zip(v, v[1:])]
    return all(x > 0 for x in d) or all(x < 0 for x in d)


def analyze(samples: Sequence[Dict[str, Any]], cfg: Optional[Dict[str, Any]] = None,
            w: int = W, h: int = H) -> Dict[str, Any]:
    """samples = [{"t": s, "elements": [...]}] triés par t → problèmes regroupés en intervalles."""
    c = dict(DEFAULTS, **(cfg or {}))
    samples = sorted(samples, key=lambda s: s["t"])
    step = (samples[1]["t"] - samples[0]["t"]) if len(samples) > 1 else 0.0
    runs: Dict[Tuple[str, str], List[List[Any]]] = {}
    for s in samples:
        seen = set()
        for rule, label, det in frame_issues(s["elements"], c, w, h):
            k = (rule, label)
            if k in seen:
                continue
            seen.add(k)
            r = runs.setdefault(k, [])
            if r and s["t"] - r[-1][1] <= step * 1.5 + 1e-6:
                r[-1][1] = s["t"]
                r[-1][2].append(det)
            else:
                r.append([s["t"], s["t"], [det]])
    issues = []
    for (rule, label), rr in runs.items():
        for t0, t1, dets in rr:
            dur = (t1 - t0) + step
            if rule == "residu" and dur < c["residu_min_s"]:
                continue
            level = "critique" if rule in CRITICAL else "alerte"
            det = dict(dets[0])
            if rule in MOTION and dur < c["cadrage_transitoire_s"]:
                level, det["transitoire"] = "alerte", True
            elif rule in FRAMING and _crossing([d.get("visible") for d in dets]):
                level, det["passage"] = "alerte", True     # traverse le bord (mouvement), ne reste pas coupé
            if level == "alerte" and rule not in FRAMING and dur < c["alerte_min_s"]:
                continue
            issues.append({"regle": rule, "niveau": level, "element": label,
                           "debut_s": round(t0, 2), "fin_s": round(t1 + step, 2), "detail": det})
    issues.sort(key=lambda i: (i["debut_s"], i["regle"]))
    n_crit = sum(1 for i in issues if i["niveau"] == "critique")
    return {"schema": SCHEMA, "instants": len(samples), "pas_s": round(step, 3), "critiques": n_crit,
            "alertes": len(issues) - n_crit, "problemes": issues, "seuils": {k: c[k] for k in DEFAULTS}}


def to_text(rep: Dict[str, Any], limit: int = 60) -> str:
    lines = [f"Contrôle spatial — {rep['instants']} instants (pas {rep['pas_s']} s) : "
             f"{rep['critiques']} critique(s), {rep['alertes']} alerte(s)"]
    for i in rep["problemes"][:limit]:
        sym = "✗" if i["niveau"] == "critique" else "⚠"
        lines.append(f"  {sym} {i['debut_s']:6.2f}–{i['fin_s']:6.2f} s  {i['regle']:<22} {i['element']}  "
                     f"{json.dumps(i['detail'], ensure_ascii=False) if i['detail'] else ''}")
    if len(rep["problemes"]) > limit:
        lines.append(f"  … {len(rep['problemes']) - limit} autre(s)")
    return "\n".join(lines)
