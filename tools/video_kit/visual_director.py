"""Adaptive Visual Director (P10) : choisit, scène par scène, le langage visuel le plus pertinent et le justifie.

Ce module ne dessine rien : il produit un **plan de réalisation** (`video-kit-visual-plan/1`) que l'auteur des scènes
(humain ou agent) suit, et que le Visual Critic compare ensuite au rendu. Il est générique : les familles de scènes,
leurs lexiques, les transitions et les ambiances sonores sont une **grammaire** (JSON) que chaque projet peut
remplacer ; la grammaire par défaut ci-dessous n'est liée à aucun sujet.

Méthode (déterministe, explicable) :
1. indices par scène, mesurés dans le texte et le storyboard : situation concrète, contenu scientifique, mécanisme,
   émotion, dialogue, rôle narratif (ouverture, preuve, révélation, réaction, conclusion), abstraction, durée ;
2. score de chaque famille = somme pondérée de ces indices (poids de la grammaire) ;
3. choix de la suite de familles par programmation dynamique : changer de famille coûte `cout_bascule` (sauf à un
   changement de section) → pas de ping-pong entre styles ; une réplique courte de réaction garde la famille ;
4. pour chaque scène : plan et mouvement de caméra **avec leur intention**, transition d'entrée, ancres visuelles
   (mots à montrer), jeu de chaque personnage (qui parle, qui écoute et comment il réagit), sons, recettes créatives
   compatibles, moteur de rendu. Chaque choix porte sa raison ; les parts finales sont comparées aux parts
   indicatives sans jamais les forcer.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

SCHEMA = "video-kit-visual-plan/1"

NUM_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
             "twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million percent half "
             "un deux trois quatre cinq six sept huit neuf dix vingt trente cent mille million moitié pour cent")

DEFAULT_GRAMMAR: Dict[str, Any] = {
    "schema": "video-kit-visual-grammar/1",
    "familles": {
        "theatre": {
            "nom": "Théâtre narratif",
            "pour": "situations concrètes, interactions, humour, métaphores incarnées",
            "part_indicative": 0.45,
            "poids": {"concret": 1.0, "dialogue": 0.7, "interjection": 0.5, "science": -0.4, "mecanisme": -0.2},
            "environnement": "lieu concret du quotidien, stylisé",
            "musique": "pulsation légère, ludique",
        },
        "carnet": {
            "nom": "Carnet scientifique",
            "pour": "expériences, chiffres, démonstrations, comparaisons",
            "part_indicative": 0.30,
            "poids": {"science": 1.3, "nombre": 0.8, "comparaison": 0.5, "concret": -0.2},
            "environnement": "page dessinée : encre, surligneur, schémas qui se tracent",
            "musique": "tic-tac doux, ponctuations de crayon",
        },
        "immersion": {
            "nom": "Immersion cognitive",
            "pour": "mécanismes cognitifs, révélations, moments introspectifs",
            "part_indicative": 0.25,
            "poids": {"mecanisme": 1.3, "revelation": 1.0, "abstraction": 0.6, "concret": -0.3},
            "environnement": "espace intérieur sombre : lumière, attention, filtres, échelle",
            "musique": "nappe grave, respiration",
        },
    },
    "cout_bascule": 0.9,
    "ecart_min_grande_transition_s": 8.0,
    "duree_reaction_s": 2.0,
    "lexiques": {
        "concret": ["i", "i'm", "i've", "my", "me", "just", "bought", "buy", "reading", "read", "phone", "home",
                    "work", "friend", "today", "yesterday", "again", "doing", "people", "stuff",
                    "je", "j'ai", "mon", "ma", "mes", "acheté", "lis", "téléphone", "aujourd'hui", "ami"],
        "science": ["study", "studies", "experiment", "test", "tested", "rule", "data", "participants", "students",
                    "psychologist", "researchers", "research", "results", "measured", "found", "evidence", "numbers",
                    "étude", "études", "expérience", "règle", "données", "participants", "étudiants", "chercheurs",
                    "psychologue", "résultats", "preuve"],
        "mecanisme": ["brain", "mind", "bias", "attention", "memory", "belief", "beliefs", "searching", "search",
                      "filter", "tends", "automatically", "decided", "cognitive", "why",
                      "because", "smart", "think", "thinking", "cerveau", "esprit", "biais", "attention", "mémoire",
                      "croyance", "cherche", "filtre", "pourquoi", "parce"],
        "interjection": ["okay", "ok", "wait", "easy", "told", "wrong", "oh", "hey", "well", "actually", "so",
                         "bon", "attends", "facile", "faux", "oh", "eh"],
        "revelation": ["actually", "that's", "not", "wrong", "really", "truth", "secret", "in fact", "en fait",
                       "c'est", "vraiment", "faux"],
        "comparaison": ["more", "less", "than", "versus", "only", "most", "out of", "compared", "plus", "moins",
                        "que", "seulement", "sur"],
    },
    "transitions": {
        "theatre>immersion": {"type": "plongee", "raison": "on entre dans la tête : changement d'échelle vers l'intérieur"},
        "immersion>theatre": {"type": "retour-echelle", "raison": "on ressort de la tête vers la situation"},
        "immersion>carnet": {"type": "lumiere-en-page", "raison": "la lumière de l'attention devient la page de l'expérience"},
        "carnet>immersion": {"type": "encre-vers-ombre", "raison": "le schéma s'efface dans l'espace mental"},
        "carnet>theatre": {"type": "page-devient-scene", "raison": "le croquis s'anime en situation"},
        "theatre>carnet": {"type": "objet-vers-croquis", "raison": "l'objet de la scène devient la figure de la page"},
        "meme": {"type": "coupe", "raison": "même univers : une coupe franche garde le rythme"},
    },
    "sons": {
        "plongee": "souffle descendant", "retour-echelle": "souffle montant", "lumiere-en-page": "page + accord",
        "encre-vers-ombre": "encre + nappe", "page-devient-scene": "page tournée", "objet-vers-croquis": "crayon",
        "apparition": "pop doux", "ecriture": "crayon", "verdict": "coup sourd", "revelation": "montée + silence court",
        "nombre": "tic",
    },
}

_WORD = re.compile(r"[a-zà-ÿ0-9']+", re.I)
_NUM = re.compile(r"\b\d[\d,.]*\b")


def load_grammar(path: Optional[Path] = None) -> Dict[str, Any]:
    g = json.loads(json.dumps(DEFAULT_GRAMMAR))
    if path:
        user = json.loads(Path(path).read_text(encoding="utf-8"))
        if user.get("schema") != DEFAULT_GRAMMAR["schema"]:
            raise ValueError(f"grammaire : schéma {DEFAULT_GRAMMAR['schema']} attendu")
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(g.get(k), dict) and k != "familles":
                g[k].update(v)
            else:
                g[k] = v
    if not g.get("familles"):
        raise ValueError("grammaire : aucune famille")
    return g


def _words(line: str) -> List[str]:
    return [w.lower() for w in _WORD.findall(line or "")]


def _hits(words: Sequence[str], line: str, lex: Sequence[str]) -> List[str]:
    low = " " + " ".join(words) + " "
    out = []
    for m in lex:
        m = m.lower()
        if (" " in m and f" {m} " in low) or (" " not in m and m in words):
            out.append(m)
    return out


def features(scene: Dict[str, Any], g: Dict[str, Any], duration: float, prev: Optional[Dict[str, Any]],
             section_start: bool) -> Dict[str, Any]:
    line = scene.get("line") or ""
    w = _words(line)
    lex = g["lexiques"]
    nums = _NUM.findall(line) + [x for x in w if x in NUM_WORDS.split()]
    f: Dict[str, Any] = {
        "concret": len(_hits(w, line, lex["concret"])),
        "science": len(_hits(w, line, lex["science"])),
        "mecanisme": len(_hits(w, line, lex["mecanisme"])),
        "interjection": len(_hits(w[:3], line, lex["interjection"])) + line.count("!"),
        "revelation": len(_hits(w, line, lex["revelation"])) + (1 if ":" in line else 0) + (1 if scene.get("title") else 0),
        "comparaison": len(_hits(w, line, lex["comparaison"])),
        "nombre": min(4, len(nums)),
        "dialogue": 1 if len([c for c in scene.get("chars", []) if c.get("type")]) > 1 else 0,
        "question": line.count("?"),
        "mots": len(w),
    }
    tot = f["concret"] + f["science"] + f["mecanisme"] + 1
    f["abstraction"] = round((f["mecanisme"] + 0.5 * f["science"]) / tot, 2)
    f["reaction"] = 1 if (duration <= g["duree_reaction_s"] or len(w) <= 5) and not section_start else 0
    f["changement_locuteur"] = 1 if prev is not None and prev.get("speaker") != scene.get("speaker") else 0
    f["nombres"] = nums
    return f


def _role(f: Dict[str, Any], idx: int, n: int, section_start: bool, section_end: bool) -> str:
    if idx == 0 or section_start:
        return "ouverture"
    if f["reaction"]:
        return "reaction"
    if f["revelation"] >= 2 or (f["revelation"] and f["mecanisme"]):
        return "revelation"
    if f["science"] or f["nombre"] >= 2:
        return "preuve"
    if section_end or idx == n - 1:
        return "conclusion"
    return "developpement"


def _scores(f: Dict[str, Any], g: Dict[str, Any]) -> Dict[str, float]:
    out = {}
    for fam, spec in g["familles"].items():
        s = sum(wt * min(3.0, float(f.get(k, 0))) for k, wt in spec.get("poids", {}).items())
        out[fam] = round(s, 2)
    return out


def _choose(scores: List[Dict[str, float]], sections: List[bool], react: List[int], cost: float,
            same_exchange: Optional[List[bool]] = None) -> List[str]:
    fams = list(scores[0])
    n = len(scores)
    best = [{f: (scores[0][f], None) for f in fams}]
    for i in range(1, n):
        row = {}
        for f in fams:
            cands = []
            for p in fams:
                c = 0.0 if (p == f or sections[i]) else cost
                if react[i] and p != f and not sections[i]:
                    c += cost  # une réaction courte reste dans l'univers de la réplique qu'elle commente
                if same_exchange and same_exchange[i] and p != f and not sections[i]:
                    c += cost  # même échange (mêmes personnages) : on ne change pas d'univers au milieu
                cands.append((best[i - 1][p][0] + scores[i][f] - c, p))
            row[f] = max(cands, key=lambda x: (x[0], x[1] == f))
        best.append(row)
    last = max(fams, key=lambda f: best[-1][f][0])
    seq = [last]
    for i in range(n - 1, 0, -1):
        seq.append(best[i][seq[-1]][1])
    return seq[::-1]


def _shot(f, role, fam, prev_shot, prev_fam, scene, speaker_type):
    """Plan + mouvement + intention. Un mouvement n'est proposé que s'il sert une intention."""
    chars = [c for c in scene.get("chars", []) if c.get("type")]
    if prev_fam != fam and role == "revelation":
        return {"type": "large", "mouvement": "poussee-vers-gros-plan", "cible": speaker_type,
                "intention": "installer le nouvel univers puis resserrer sur l'idée qui tombe"}
    if prev_fam != fam or role == "ouverture":
        return {"type": "large", "mouvement": "aucun", "cible": "decor",
                "intention": "installer le lieu et les personnages avant d'y entrer"}
    if role == "revelation":
        return {"type": "gros-plan", "mouvement": "poussee-lente", "cible": speaker_type,
                "intention": "resserrer sur l'idée au moment où elle tombe"}
    if f["nombre"] and fam != "theatre":
        return {"type": "insert", "mouvement": "aucun", "cible": "objet-du-fait",
                "intention": "montrer le chiffre ou l'objet dont on parle, pas la bouche qui le dit"}
    if role == "reaction":
        return {"type": "gros-plan", "mouvement": "aucun", "cible": speaker_type,
                "intention": "la réaction se lit sur le visage"}
    if len(chars) > 1 and f["changement_locuteur"]:
        return {"type": "champ-contrechamp", "mouvement": "recadrage", "cible": speaker_type,
                "intention": "suivre l'échange : le cadre passe à celui qui parle"}
    shot = "moyen" if prev_shot != "moyen" else "large"
    return {"type": shot, "mouvement": "aucun", "cible": speaker_type,
            "intention": "varier l'échelle sans mouvement gratuit" if shot != "moyen" else "jeu et décor lisibles"}


def _acting(scene, f, role, speaker_type):
    out = []
    for c in scene.get("chars", []):
        t = c.get("type")
        if not t:
            continue
        if t == speaker_type:
            jeu = {"theatre": "geste vers l'objet", "preuve": "désigne la figure", "revelation": "pause puis geste net",
                   "reaction": "réaction franche, corps entier"}.get(role, "parle, regard caméra ou interlocuteur")
            out.append({"type": t, "role": "parle", "bouche": "voix", "jeu": jeu})
        else:
            if f["revelation"]:
                r = "surpris puis gêné (pris sur le fait)"
            elif f["science"] or f["nombre"]:
                r = "réfléchit, suit la figure du regard"
            elif f["interjection"]:
                r = "réagit d'un geste bref"
            else:
                r = "écoute, regarde celui qui parle, hoche la tête"
            out.append({"type": t, "role": "ecoute", "bouche": "fermee", "jeu": r,
                        "regard": "vers le locuteur"})
    return out


def _anchors(scene: Dict[str, Any], f: Dict[str, Any], g: Dict[str, Any]) -> List[Dict[str, str]]:
    line = scene.get("line") or ""
    w = _words(line)
    lex = g["lexiques"]
    out, seen = [], set()
    for kind, words in (("nombre", f["nombres"]), ("preuve", _hits(w, line, lex["science"])),
                        ("concept", _hits(w, line, lex["mecanisme"])), ("objet", _hits(w, line, lex["concret"]))):
        for x in words:
            if x not in seen and x not in ("i", "i'm", "my", "me", "just", "je", "mon", "ma"):
                seen.add(x)
                out.append({"mot": x, "type": kind})
    return out[:6]


BIG_NONE = ("coupe", "ouverture", "fondu", "raccord")


def _transitions(fams: List[str], secs: List[bool], durs: List[float], g: Dict[str, Any]) -> List[Dict[str, str]]:
    """Transition d'entrée de chaque scène. Les grands effets (changement d'échelle, page…) sont rares : on sert
    d'abord ceux qui ouvrent une section, puis les autres seulement s'ils sont à au moins `ecart_min` s d'un effet
    gardé ; les autres deviennent un raccord simple (raison écrite)."""
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d
    out: List[Dict[str, str]] = []
    for i, fam in enumerate(fams):
        prev = fams[i - 1] if i else None
        if prev is None:
            out.append({"type": "ouverture", "raison": "début du film"})
        elif prev == fam:
            out.append(dict(g["transitions"]["meme"]))
        else:
            out.append(dict(g["transitions"].get(f"{prev}>{fam}", {"type": "fondu", "raison": "changement d'univers"})))
    gap = float(g.get("ecart_min_grande_transition_s", 0))
    cand = [i for i, x in enumerate(out) if x["type"] not in BIG_NONE]
    kept: List[int] = []
    for i in sorted(cand, key=lambda k: (not secs[k], starts[k])):
        near = [k for k in kept if abs(starts[k] - starts[i]) < gap]
        if near:
            out[i] = {"type": "raccord", "raison": f"grand effet déjà en scène {near[0] + 1} "
                                                   f"({abs(starts[near[0]] - starts[i]):.1f} s) : raccord simple vers "
                                                   f"{fams[i]} pour ne pas en faire un gadget"}
        else:
            kept.append(i)
    return out


def _speaker_type(scene: Dict[str, Any], g: Dict[str, Any]) -> Optional[str]:
    """Personnage qui parle : table `locuteurs` de la grammaire (nom → type), puis type au nom du locuteur, puis
    correspondance du Studio (`animation.SPEAKER_OF`), puis personnage en action de parole, puis le premier."""
    name = (scene.get("speaker") or "").strip().upper()
    chars = [c for c in scene.get("chars", []) if c.get("type")]
    types = [c["type"] for c in chars]
    table = {str(k).strip().upper(): v for k, v in (g.get("locuteurs") or {}).items()}
    if table.get(name) in types:
        return table[name]
    for t in types:
        if t.upper() == name:
            return t
    try:
        from .animation import SPEAKER_OF
    except ImportError:
        SPEAKER_OF = {}
    for t in types:
        if str(SPEAKER_OF.get(t, "")).upper() == name and name:
            return t
    return next((c["type"] for c in chars if c.get("action") in ("talk", "explain", "point")), types[0] if types else None)


def direct(storyboard: Dict[str, Any], durations: Sequence[float], grammar: Optional[Dict[str, Any]] = None,
           recipes: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    g = grammar or load_grammar()
    scenes = storyboard.get("scenes") or []
    n = len(scenes)
    if n == 0:
        raise ValueError("storyboard sans scène")
    durs = [float(durations[i]) if i < len(durations) else float(s.get("duration") or 3.0) for i, s in enumerate(scenes)]
    secs = [i == 0 or scenes[i].get("section") != scenes[i - 1].get("section") for i in range(n)]
    sec_end = [i == n - 1 or scenes[i].get("section") != scenes[i + 1].get("section") for i in range(n)]
    feats = [features(s, g, durs[i], scenes[i - 1] if i else None, secs[i]) for i, s in enumerate(scenes)]
    scores = [_scores(f, g) for f in feats]
    cast = [frozenset(c.get("type") for c in s.get("chars", []) if c.get("type")) for s in scenes]
    same = [i > 0 and not secs[i] and len(cast[i]) > 1 and cast[i] == cast[i - 1] for i in range(n)]
    fams = _choose(scores, secs, [f["reaction"] for f in feats], float(g["cout_bascule"]), same)
    if recipes is None:
        try:
            from .creative import load_recipes
            recipes = load_recipes()["recettes"]
        except (OSError, ValueError, KeyError):
            recipes = []
    trans_all = _transitions(fams, secs, durs, g)
    out, t, prev_shot, shots = [], 0.0, None, []
    for i, s in enumerate(scenes):
        f, fam = feats[i], fams[i]
        role = _role(f, i, n, secs[i], sec_end[i])
        spk = _speaker_type(s, g)
        why = []
        best = max(scores[i], key=scores[i].get)
        top = sorted(scores[i].items(), key=lambda kv: -kv[1])
        sig = {k: f[k] for k in ("concret", "science", "mecanisme", "revelation", "nombre", "dialogue", "interjection")
               if f[k]}
        why.append(f"indices : {sig or 'aucun marqueur fort'}")
        if fam == best:
            why.append(f"{fam} a le meilleur score ({top[0][1]})")
        else:
            why.append(f"{fam} gardé pour la continuité ({scores[i][fam]} contre {scores[i][best]} pour {best} ; "
                       f"bascule coûte {g['cout_bascule']})")
        prev_fam = fams[i - 1] if i else None
        trans = dict(trans_all[i])
        if secs[i] and i:
            trans["section"] = s.get("section")
        shot = _shot(f, role, fam, prev_shot, prev_fam, s, spk)
        if (len(shots) >= 2 and shots[-1] == shots[-2] == shot["type"] and shot["mouvement"] == "aucun"
                and prev_fam == fam):
            alt = "moyen" if shot["type"] != "moyen" else "large"
            shot = {"type": alt, "mouvement": "aucun", "cible": spk,
                    "intention": f"troisième {shot['type']} de suite évité : {alt} pour laisser respirer le regard"}
        shots.append(shot["type"])
        prev_shot = shot["type"]
        sounds = []
        if trans["type"] not in ("coupe", "ouverture", "fondu", "raccord"):
            sounds.append({"quand": "transition", "son": g["sons"].get(trans["type"], "transition")})
        if role == "revelation":
            sounds.append({"quand": "avant la révélation", "son": g["sons"]["revelation"]})
        if f["nombre"]:
            sounds.append({"quand": "chaque nombre montré", "son": g["sons"]["nombre"]})
        sounds.append({"quand": "chaque apparition", "son": g["sons"]["apparition"]})
        recs = []
        if recipes:
            from .creative import _score
            ranked = sorted(((sc, r["id"]) for r in recipes for sc, _ in [_score(r, s, "")] if sc > 0), reverse=True)
            recs = [rid for _, rid in ranked[:2]]
        out.append({
            "scene": i + 1, "debut_s": round(t, 2), "duree_s": round(durs[i], 2), "section": s.get("section"),
            "locuteur": s.get("speaker"), "famille": fam, "scores": scores[i], "role": role,
            "emotion": "vive" if f["interjection"] or f["question"] else ("grave" if f["revelation"] else "neutre"),
            "abstraction": f["abstraction"], "justification": why,
            "environnement": g["familles"][fam].get("environnement"), "plan": shot, "transition_entree": trans,
            "personnages": _acting(s, f, role, spk), "ancres": _anchors(s, f, g),
            "beats_conseilles": max(1, round(durs[i] / 2.5)), "sons": sounds, "recettes": recs,
            "musique": g["familles"][fam].get("musique"),
            "moteur": {"nom": "runtime-canvas", "raison": "rendu déterministe image par image ; aucune 3D requise"},
        })
        t += durs[i]
    return {"schema": SCHEMA, "grammaire": g.get("nom", "défaut"), "scenes": out, "bilan": summary(out, g)}


def summary(scenes: List[Dict[str, Any]], g: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Bilan d'un plan (ou d'un extrait du plan) : parts de temps par famille, bascules, types de plan."""
    g = g or load_grammar()
    durs = [s["duree_s"] for s in scenes]
    fams = [s["famille"] for s in scenes]
    total = sum(durs) or 1.0
    return {
        "duree_s": round(total, 2),
        "parts_temps": {f: round(sum(d for d, x in zip(durs, fams) if x == f) / total, 2) for f in g["familles"]},
        "parts_indicatives": {k: v.get("part_indicative") for k, v in g["familles"].items()},
        "bascules": sum(1 for a, b in zip(fams, fams[1:]) if a != b),
        "plans_distincts": len({x["plan"]["type"] for x in scenes}),
        "note": "parts indicatives non forcées : chaque scène est choisie pour son sens",
    }


def to_text(plan: Dict[str, Any]) -> str:
    b = plan["bilan"]
    lines = [f"Plan de réalisation — {len(plan['scenes'])} scènes, {b['duree_s']} s, {b['bascules']} bascules, "
             f"{b['plans_distincts']} types de plan",
             "  parts (temps) : " + " · ".join(f"{k} {v:.0%} (indic. {b['parts_indicatives'].get(k) or 0:.0%})"
                                               for k, v in b["parts_temps"].items())]
    for s in plan["scenes"]:
        lines.append(f"  {s['scene']:>3} {s['debut_s']:>6.1f}s {s['famille']:<10} {s['role']:<13} "
                     f"{s['plan']['type']:<18} ← {s['transition_entree']['type']:<18} {s['locuteur']}")
    return "\n".join(lines)
