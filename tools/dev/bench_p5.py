#!/usr/bin/env python3
"""Banc P5 : le tableau de bord réduit-il les manipulations de supervision ?

Construit un espace de travail synthétique dans un HOME isolé (marques, films réellement rendus, projet monté
par la coupe des silences, projet dont un original a disparu, mémoire, budget et dépenses), puis compare :
- AVANT : les commandes du kit (P4) qu'il faut lancer pour répondre aux questions de supervision ;
- APRÈS : `video-kit tableau` (une commande).
Mesures : nombre de commandes, octets de sortie (≈ tokens lus par Claude), temps, questions couvertes.
Puis temps de collecte quand le nombre de films et de projets grandit.

Usage : python3 tools/dev/bench_p5.py --work <dossier vide> [--sortie resultats.json]
Aucune donnée réelle, aucun réseau.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
BIN = KIT / "bin" / "video-kit"


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def vk(*args: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([str(BIN), *args], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def build(work: Path, env: dict) -> dict:
    """Espace de travail de démonstration ; renvoie les chemins créés."""
    os.environ.update(env)
    sys.path.insert(0, str(KIT / "tools"))
    from video_kit import director as D
    from video_kit.brand import BrandStore, template
    from video_kit.memory import Memory

    store = BrandStore()
    b = template("Atelier", "banc P5")
    b["couleurs"].update(primaire="#FF5A1F", secondaire="#1E3A8A", fond="#0B1020", texte="#F5F5F4", accents=["#3FD0C9"])
    b["sous_titres"].update(couleur="#FFFFFF", contour="#000000")
    store.save(b)
    p = template("Pastel", "banc P5")
    p["couleurs"].update(primaire="#F9A8D4", secondaire="#A7F3D0", fond="#FFFFFF", texte="#9CA3AF")
    store.save(p)

    films = []
    specs = [
        ("Tuto montage", "rendu-retour-ouvert"),
        ("Bande-annonce", "rendu-perime-a-verifier"),
        ("Chiffres clés", "erreur-chiffre"),
        ("Portrait", "sans-rendu"),
    ]
    for i, (titre, cas) in enumerate(specs):
        root = work / "films" / f"film-{i + 1}"
        D.create(root, titre, "youtube", "Atelier", 3.0, "fr")
        br = json.loads((root / "brief.json").read_text(encoding="utf-8"))
        br["voix"]["moteur"] = "aucune"
        (root / "brief.json").write_text(json.dumps(br, ensure_ascii=False), encoding="utf-8")
        scenes = [{"id": "a", "duree_s": 1.0, "visuel": {"type": "couleur", "couleur": "primaire"}},
                  {"id": "b", "duree_s": 1.0, "visuel": {"type": "couleur", "couleur": "secondaire"}},
                  {"id": "c", "duree_s": 1.0, "visuel": {"type": "couleur", "couleur": "fond"}}]
        if cas == "erreur-chiffre":
            scenes[1]["texte_ecran"] = "Les vidéos courtes ont 73 % de vues en plus."
        (root / "script.json").write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}, ensure_ascii=False),
                                          encoding="utf-8")
        film = D.Film(root)
        if cas in ("rendu-retour-ouvert", "rendu-perime-a-verifier"):
            D.storyboard(film)
            D.render(film)
            D.add_feedback(film, "la scène b est trop longue", scene="b")
        if cas == "rendu-perime-a-verifier":
            scenes[1]["duree_s"] = 0.8
            (root / "script.json").write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}), encoding="utf-8")
            D.render(film)
            D.add_feedback(film, "ajouter un titre", scene="a")
            scenes[0]["duree_s"] = 1.2
            (root / "script.json").write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}), encoding="utf-8")
        vk("realiser", "etat", str(root), env=env)  # comme un usage normal : le film est mémorisé
        films.append(str(root))

    media = work / "medias"
    media.mkdir(parents=True, exist_ok=True)
    expr = "+".join(f"between(t,{a},{b})" for a, b in [(0.5, 1.7), (2.9, 4.1), (5.5, 6.2)])
    ff("-f", "lavfi", "-i", f"aevalsrc='0.3*sin(2*PI*1000*t)*({expr})':s=48000:d=7", str(media / "salves.wav"))
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=7", "-i", str(media / "salves.wav"), "-c:v", "libx264",
       "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(media / "interview.mp4"))
    shutil.copy(media / "interview.mp4", media / "rush-externe.mp4")

    projets = []
    p1 = work / "projets" / "interview"
    for args in (["projet", "creer", str(p1), "--nom", "Interview"], ["projet", "importer", str(p1), str(media / "interview.mp4")],
                 ["montage", "silences", "m001", "--projet", str(p1)]):
        r = vk(*args, env=env)
        assert r.returncode == 0, r.stderr
    tl = next((p1 / "silver").glob("*.timeline.json"))
    r = vk("montage", "rendre", str(tl), "--projet", str(p1), env=env)
    assert r.returncode == 0, r.stderr
    projets.append(str(p1))
    p2 = work / "projets" / "rushes"
    for args in (["projet", "creer", str(p2), "--nom", "Rushes"],
                 ["projet", "importer", str(p2), str(media / "rush-externe.mp4"), "--reference"]):
        r = vk(*args, env=env)
        assert r.returncode == 0, r.stderr
    (media / "rush-externe.mp4").unlink()  # original référencé disparu (disque débranché, fichier déplacé…)
    projets.append(str(p2))

    with Memory() as mem:
        mem.add("preference", "sous-titres", "2 lignes max, 42 caractères", "banc P5", valide=True)
        mem.add("recette", "short", "coupe des silences puis sous-titres shorts", "banc P5")
        mem.add("correction", "film Tuto", "rythme trop lent au début", "banc P5")
        mem.record_error("video-kit montage rendre x", "ffmpeg: Invalid data found")
        mem.record_error("video-kit montage rendre x", "ffmpeg: Invalid data found")
        mem.set_budget(10.0)
        mem.add_expense("ComfyUI distant", 8.5, "EUR", "estimation banc P5", projet="Tuto montage",
                        detail="estimation : 17 images")
    return {"films": films, "projets": projets, "marques": ["Atelier", "Pastel"]}


# Questions de supervision. « avant » : la commande P4 qui y répond (None : aucune commande ne le disait).
def questions(ws: dict) -> list:
    return [
        {"q": "Quel film affiche un chiffre sans source ?", "avant": "realiser etat (par film)",
         "ok": lambda s: any("sans source" in a["message"] and a["cible"] == "Chiffres clés" for a in s["actions"])},
        {"q": "Quel est le verdict qc du dernier rendu de chaque film ?", "avant": "realiser etat (par film)",
         "ok": lambda s: all((not f["rendus"]) or f["rendus"][-1]["qc"] for f in s["films"])},
        {"q": "Quels retours sont ouverts ou à vérifier ?", "avant": "realiser etat (par film)",
         "ok": lambda s: sum(len(f["retours"]["ouverts"]) + len(f["retours"]["a_verifier"]) for f in s["films"]) >= 2},
        {"q": "Le dernier rendu correspond-il encore au script ?", "avant": None,
         "ok": lambda s: any(f["rendu_perime"] for f in s["films"])},
        {"q": "Le storyboard est-il à jour ?", "avant": None,
         "ok": lambda s: all("storyboard_perime" in f for f in s["films"])},
        {"q": "Une maquette peut-elle être publiée (voix) ?", "avant": None,
         "ok": lambda s: all("publication_autorisee_voix" in r for f in s["films"] for r in f["rendus"])},
        {"q": "Les originaux de chaque projet sont-ils intacts ?", "avant": "projet verifier (par projet)",
         "ok": lambda s: any(not p["integrite"]["ok"] for p in s["projets"])},
        {"q": "Quels projets ont un montage et un export ?", "avant": "projet etat (par projet)",
         "ok": lambda s: any(p["exports"] for p in s["projets"])},
        {"q": "Où en est le budget du mois ?", "avant": "budget --rapport",
         "ok": lambda s: s["budget"]["budget"] == 10.0 and s["budget"]["alertes"]},
        {"q": "Quelles couleurs de marque sont peu lisibles ?", "avant": "marque verifier (par marque)",
         "ok": lambda s: any(not c["aa_texte"] for m in s["marques"] for c in m["contraste"])},
        {"q": "Reste-t-il des mémoires à valider ?", "avant": "memoire liste",
         "ok": lambda s: s["memoire"]["a_valider"] == 2},
        {"q": "Une erreur se répète-t-elle ?", "avant": "memoire erreurs",
         "ok": lambda s: len(s["memoire"]["erreurs_repetees"]) == 1},
        {"q": "Quelle est la prochaine action, et avec quelle commande ?", "avant": None,
         "ok": lambda s: bool(s["actions"]) and all("commande" in a for a in s["actions"])},
    ]


def before_commands(ws: dict) -> list:
    cmds = [["realiser", "etat", f] for f in ws["films"]]
    for p in ws["projets"]:
        cmds += [["projet", "verifier", p], ["projet", "etat", p]]
    cmds += [["budget", "--rapport"], ["memoire", "liste"], ["memoire", "erreurs"]]
    cmds += [["marque", "verifier", m] for m in ws["marques"]]
    return cmds


def run_set(cmds: list, env: dict) -> dict:
    t0, out = time.perf_counter(), 0
    for c in cmds:
        r = vk(*c, env=env)
        out += len(r.stdout.encode("utf-8")) + len(r.stderr.encode("utf-8"))
    return {"commandes": len(cmds), "octets": out, "temps_s": round(time.perf_counter() - t0, 3)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--sortie")
    ap.add_argument("--repetitions", type=int, default=5)
    a = ap.parse_args()
    work = Path(a.work).resolve()
    if work.exists() and any(work.iterdir()):
        sys.exit("--work doit être un dossier vide")
    home = work / "home"
    home.mkdir(parents=True)
    env = dict(os.environ, VIDEO_KIT_HOME=str(home), PYTHONDONTWRITEBYTECODE="1", A_PUBLIER_DIR=str(home / "A-PUBLIER"))
    t0 = time.perf_counter()
    ws = build(work, env)
    res: dict = {"construction_s": round(time.perf_counter() - t0, 1),
                 "espace": {"films": len(ws["films"]), "projets": len(ws["projets"]), "marques": len(ws["marques"])}}

    reps_before, reps_after_txt, reps_after_page = [], [], []
    for _ in range(a.repetitions):
        reps_before.append(run_set(before_commands(ws), env))
        reps_after_txt.append(run_set([["tableau", "--sans-page"]], env))
        reps_after_page.append(run_set([["tableau"]], env))

    def med(rows: list, k: str) -> float:
        v = sorted(r[k] for r in rows)
        return v[len(v) // 2]

    res["avant"] = {"commandes": reps_before[0]["commandes"], "octets": reps_before[0]["octets"],
                    "temps_median_s": med(reps_before, "temps_s"), "chemins_a_connaitre": len(ws["films"]) + len(ws["projets"])}
    res["apres_texte"] = {"commandes": 1, "octets": reps_after_txt[0]["octets"], "temps_median_s": med(reps_after_txt, "temps_s"),
                          "chemins_a_connaitre": 0}
    res["apres_page"] = {"commandes": 1, "temps_median_s": med(reps_after_page, "temps_s")}
    snap = json.loads(vk("tableau", "--sans-page", "--json", env=env).stdout)
    page = home / ".claude" / "video-kit" / "tableau" / "index.html"
    res["page_octets"] = page.stat().st_size
    res["json_octets"] = len(json.dumps(snap, ensure_ascii=False).encode("utf-8"))
    qs = questions(ws)
    res["questions"] = [{"question": q["q"], "commande_avant": q["avant"], "repondue_par_le_tableau": bool(q["ok"](snap))}
                        for q in qs]
    res["questions_couvertes"] = f"{sum(r['repondue_par_le_tableau'] for r in res['questions'])}/{len(qs)}"
    res["questions_sans_commande_avant"] = sum(1 for q in qs if q["avant"] is None)
    res["actions"] = [{k: x[k] for k in ("priorite", "type", "cible", "message")} for x in snap["actions"]]

    # Montée en charge : copies du film rendu (sans le cache) et du projet monté.
    scale = []
    src_f, src_p = Path(ws["films"][0]), Path(ws["projets"][0])
    for n in (5, 20, 50):
        d = work / f"echelle-{n}"
        for i in range(n):
            shutil.copytree(src_f, d / f"f{i:03d}", ignore=shutil.ignore_patterns("cache"))
            shutil.copytree(src_p, d / f"p{i:03d}")
        h = work / f"home-{n}"
        shutil.copytree(home, h)
        (h / ".claude" / "video-kit" / "espaces.json").unlink()
        e2 = dict(env, VIDEO_KIT_HOME=str(h))
        first = run_set([["tableau", "--dossier", str(d), "--sans-page"]], e2)
        times = [run_set([["tableau"]], e2)["temps_s"] for _ in range(3)]
        scale.append({"films": n, "projets": n, "decouverte_s": first["temps_s"], "tableau_median_s": sorted(times)[1],
                      "page_octets": (h / ".claude" / "video-kit" / "tableau" / "index.html").stat().st_size})
    res["echelle"] = scale
    txt = json.dumps(res, indent=2, ensure_ascii=False)
    print(txt)
    if a.sortie:
        Path(a.sortie).write_text(txt + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
