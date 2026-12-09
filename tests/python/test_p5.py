"""P5 : tableau de bord local de supervision (lecture seule).

Ce que ces tests établissent :
- la liste des espaces (projets, films) se remplit à l'usage, se purge sans toucher aux dossiers et ne bloque jamais ;
- la découverte trouve projets et films sans entrer dans leurs sous-dossiers ni suivre les liens ;
- le tableau ne modifie aucun fichier des espaces et ne crée pas la base de mémoire ;
- chaque règle de « prochaine action » se déclenche sur le cas qu'elle vise, et seulement sur lui ;
- la page n'exécute rien (aucun script, CSP stricte), échappe tout texte venu des projets et n'appelle aucune
  ressource en ligne ; les couleurs des deux thèmes atteignent le contraste WCAG AA.
"""
import contextlib
import hashlib
import io
import json
import os
import re
import stat
import unittest
from pathlib import Path

from helpers import SandboxCase, ffmpeg, needs_ffmpeg

from video_kit import dashboard as T
from video_kit import director as D
from video_kit.brand import BrandStore, template
from video_kit.cli import main
from video_kit.colors import contrast_ratio, hex_to_rgb
from video_kit.core import Paths
from video_kit.memory import Memory
from video_kit.project import Project


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def tree_state(root: Path):
    """Empreinte de tout un dossier : chemins, tailles, dates et contenus."""
    st = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            s = p.stat()
            st[str(p.relative_to(root))] = (s.st_size, s.st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            st[str(p.relative_to(root))] = "dir"
    return st


class FilmBuilder:
    """Films sans rendu réel : les rendus sont décrits par un rendu.json, comme ceux du réalisateur."""

    def __init__(self, base: Path):
        self.base = base

    def film(self, name, scenes=None, titre=None, marque=None):
        root = self.base / name
        D.create(root, titre or name, "youtube", marque, None, "fr")
        b = json.loads((root / "brief.json").read_text(encoding="utf-8"))
        b["voix"]["moteur"] = "aucune"
        (root / "brief.json").write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
        if scenes is not None:
            self.script(root, scenes)
        return root

    @staticmethod
    def script(root, scenes):
        (root / "script.json").write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}, ensure_ascii=False),
                                          encoding="utf-8")

    @staticmethod
    def fake_render(root, version=1, qc_code=0, voix_ok=True, fresh=True):
        film = D.Film(root)
        d = root / "rendus" / f"v{version:03d}"
        d.mkdir(parents=True, exist_ok=True)
        video = d / "film.mp4"
        video.write_bytes(b"\0" * 16)
        verdicts = {0: "CONFORME", 1: "CONFORME AVEC ALERTES", 2: "NON CONFORME — ne pas livrer"}
        r = {"version": version, "date": "2026-12-09T10:00:00+00:00", "duree_s": 3.0, "scenes_recalculees": 1,
             "fichiers": {"video": str(video)}, "qc": {"verdict": verdicts[qc_code], "code": qc_code, "problemes": []},
             "publication_autorisee_voix": voix_ok,
             "script_sha256": D._sha(film.script()) if fresh else "0" * 64, "brief_sha256": D._sha(film.brief())}
        (d / "rendu.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        return video


SCENES = [{"id": "a", "duree_s": 1.0, "visuel": {"type": "couleur", "couleur": "#FF5A1F"}},
          {"id": "b", "duree_s": 1.0, "visuel": {"type": "couleur", "couleur": "#1E3A8A"}}]


def messages(snap, cible):
    return [(a["priorite"], a["message"]) for a in snap["actions"] if a["cible"] == cible]


class RegistryTests(SandboxCase):
    def test_register_forget_and_robustness(self):
        paths = Paths()
        d = self.tmp / "film"
        self.assertTrue(T.register(d, "film", paths))
        self.assertFalse(T.register(d, "film", paths))  # pas de doublon
        self.assertEqual(len(T.load_registry(paths)), 1)
        self.assertEqual(T.forget(d, paths), 1)
        self.assertEqual(T.load_registry(paths), [])
        # fichier corrompu : ignoré, jamais d'exception
        f = paths.state_dir / "espaces.json"
        f.write_text("{pas du json", encoding="utf-8")
        self.assertEqual(T.load_registry(paths), [])
        # plafond
        for i in range(T.MAX_ESPACES + 15):
            T.register(self.tmp / f"x{i}", "projet", paths)
        self.assertEqual(len(T.load_registry(paths)), T.MAX_ESPACES)

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "droits POSIX")
    def test_register_never_raises_when_state_dir_is_read_only(self):
        paths = Paths()
        paths.state_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(paths.state_dir, stat.S_IRUSR | stat.S_IXUSR)
        try:
            self.assertFalse(T.register(self.tmp / "p", "projet", paths))
        finally:
            os.chmod(paths.state_dir, stat.S_IRWXU)

    def test_cli_commands_remember_projects_and_films(self):
        proj, film = self.tmp / "mon projet", self.tmp / "mon film"
        self.assertEqual(run_cli("projet", "creer", str(proj))[0], 0)
        self.assertEqual(run_cli("realiser", "creer", str(film), "--titre", "Essai")[0], 0)
        kinds = {(e["type"], Path(e["chemin"]).name) for e in T.load_registry()}
        self.assertEqual(kinds, {("projet", "mon projet"), ("film", "mon film")})
        code, out, _ = run_cli("tableau", "--sans-page", "--json")
        snap = json.loads(out)
        self.assertEqual(len(snap["films"]), 1)
        self.assertEqual(len(snap["projets"]), 1)
        self.assertIsNone(snap["page"])
        code, out, _ = run_cli("tableau", "--oublier", str(film))
        self.assertTrue(film.is_dir())  # oublier ne touche pas au dossier
        self.assertEqual(len(T.load_registry()), 1)


class DiscoveryTests(SandboxCase):
    def test_discover_depth_markers_and_symlinks(self):
        fb = FilmBuilder(self.tmp / "racine" / "a")
        f1 = fb.film("film", SCENES)
        Project.create(self.tmp / "racine" / "b" / "projet", "P")
        # un brief.json étranger (autre schéma) n'est pas un film
        other = self.tmp / "racine" / "autre"
        other.mkdir()
        (other / "brief.json").write_text('{"schema": "autre/1"}', encoding="utf-8")
        # un film rangé dans les rendus d'un autre film n'est pas exploré
        nested = f1 / "rendus" / "copie"
        nested.mkdir(parents=True)
        (nested / "brief.json").write_text((f1 / "brief.json").read_text(encoding="utf-8"), encoding="utf-8")
        # un film rangé dans un projet est trouvé ; une copie dans un dossier technique (silver) ne l'est pas
        FilmBuilder(self.tmp / "racine" / "b" / "projet" / "films").film("teaser", SCENES)
        FilmBuilder(self.tmp / "racine" / "b" / "projet" / "silver").film("copie", SCENES)
        # trop profond
        FilmBuilder(self.tmp / "racine" / "1" / "2" / "3" / "4").film("profond", SCENES)
        if os.name != "nt":
            os.symlink(f1, self.tmp / "racine" / "lien")
        found = {(p.relative_to((self.tmp / "racine").resolve()).as_posix(), k) for p, k in T.discover([self.tmp / "racine"])}
        self.assertEqual(found, {("a/film", "film"), ("b/projet", "projet"), ("b/projet/films/teaser", "film")})


class ReadOnlyTests(SandboxCase):
    def test_collect_changes_nothing_and_creates_no_memory(self):
        ws = self.tmp / "ws"
        fb = FilmBuilder(ws)
        f = fb.film("film", SCENES)
        fb.fake_render(f)
        (f / "retours.json").write_text(json.dumps([{"id": 1, "scene": "a", "note": "x", "statut": "ouvert"}]), encoding="utf-8")
        p = Project.create(ws / "projet", "P")
        src = self.tmp / "src.bin"
        src.write_bytes(b"abc" * 100)
        p.import_media(src)
        T.register(f, "film")
        T.register(p.root, "projet")
        before = tree_state(ws)
        snap = T.collect(integrite=True)
        T.to_text(snap)
        T.to_html(snap)
        self.assertEqual(tree_state(ws), before)
        self.assertFalse((Paths().state_dir / "memory.db").exists())
        self.assertEqual(snap["budget"]["budget"], 0.0)
        self.assertFalse(snap["budget"]["payant_autorise"])


class ActionRuleTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.fb = FilmBuilder(self.tmp / "films")

    def snap(self, *roots, **kw):
        for r in roots:
            T.register(r, "film" if (r / "brief.json").exists() else "projet")
        return T.collect(**kw)

    def test_film_stages(self):
        vide = self.fb.film("vide", [], titre="Vide")
        err = self.fb.film("err", [{"id": "a", "visuel": {"type": "couleur", "couleur": "primaire"}}], titre="Erreur")
        chiffre = self.fb.film("chiffre", [dict(SCENES[0], texte_ecran="73 % de vues en plus")], titre="Chiffre")
        neuf = self.fb.film("neuf", SCENES, titre="Neuf")
        s = self.snap(vide, err, chiffre, neuf)
        self.assertIn((T.P_A_FAIRE, "écrire les scènes dans script.json (chaque chiffre avec sa source)"), messages(s, "Vide"))
        self.assertEqual(messages(s, "Erreur")[0][0], T.P_BLOQUANT)
        self.assertEqual(len(messages(s, "Erreur")), 1)  # pas de storyboard ni de rendu tant qu'il y a des erreurs
        self.assertTrue(any(p == T.P_A_FAIRE and "chiffre(s) sans source" in m for p, m in messages(s, "Chiffre")))
        self.assertFalse(any("sans source" in m for _, m in messages(s, "Neuf")))
        self.assertEqual({m for _, m in messages(s, "Neuf")}, {"storyboard à faire valider", "aucun rendu : faire la maquette"})

    def test_render_states(self):
        ok = self.fb.film("ok", SCENES, titre="Ok")
        (ok / "storyboard.html").write_text("x", encoding="utf-8")
        self.fb.fake_render(ok, qc_code=1)
        nc = self.fb.film("nc", SCENES, titre="NonConforme")
        (nc / "storyboard.html").write_text("x", encoding="utf-8")
        self.fb.fake_render(nc, qc_code=2)
        apple = self.fb.film("apple", SCENES, titre="Apple")
        (apple / "storyboard.html").write_text("x", encoding="utf-8")
        self.fb.fake_render(apple, qc_code=0, voix_ok=False)
        old = self.fb.film("old", SCENES, titre="Perime")
        (old / "storyboard.html").write_text("x", encoding="utf-8")
        self.fb.fake_render(old, qc_code=2, fresh=False)
        s = self.snap(ok, nc, apple, old)
        self.assertEqual([p for p, _ in messages(s, "Ok")], [T.P_SUGGESTION])
        self.assertIn("prête", messages(s, "Ok")[0][1])
        self.assertEqual(messages(s, "NonConforme"), [(T.P_BLOQUANT, "v001 non conforme au contrôle qualité")])
        self.assertTrue(any("voix système Apple" in m for _, m in messages(s, "Apple")))
        self.assertFalse(any("prête" in m for _, m in messages(s, "Apple")))
        # rendu périmé : refaire le rendu, et ne pas juger un qc qui ne correspond plus au script
        self.assertEqual(messages(s, "Perime"), [(T.P_A_FAIRE, "le script a changé depuis le dernier rendu")])
        self.assertTrue(next(f for f in s["films"] if f["titre"] == "Perime")["rendu_perime"])

    def test_storyboard_stale_and_feedback(self):
        f = self.fb.film("f", SCENES, titre="Retours")
        sb = f / "storyboard.html"
        sb.write_text("x", encoding="utf-8")
        os.utime(sb, (1_000_000_000, 1_000_000_000))  # plus ancien que le script
        self.fb.fake_render(f, qc_code=0)
        (f / "retours.json").write_text(json.dumps([
            {"id": 1, "scene": "a", "note": "<b>trop long</b>", "statut": "ouvert"},
            {"id": 2, "scene": None, "note": "titre", "statut": "a_verifier"},
            {"id": 3, "scene": "b", "note": "ok", "statut": "clos"}]), encoding="utf-8")
        s = self.snap(f)
        msgs = {m for _, m in messages(s, "Retours")}
        self.assertIn("storyboard à (re)faire puis à faire valider", msgs)
        self.assertIn("1 retour(s) ouvert(s) à traiter dans le script", msgs)
        self.assertIn("1 retour(s) pris en compte : regarder le rendu et les clore (vous seul)", msgs)
        self.assertFalse(any("prête" in m for m in msgs))  # pas « prête » avec des retours en cours

    def test_project_integrity_quick_and_full(self):
        p = Project.create(self.tmp / "p", "Projet")
        src = self.tmp / "rush.bin"
        src.write_bytes(b"a" * 4096)
        m = p.import_media(src)
        raw = p.media_path(m)
        os.chmod(raw, stat.S_IRUSR | stat.S_IWUSR)
        T.register(p.root, "projet")
        self.assertTrue(T.collect()["projets"][0]["integrite"]["ok"])
        # même taille, contenu différent : seul le contrôle complet le voit (limite assumée du mode rapide)
        raw.write_bytes(b"b" * 4096)
        self.assertTrue(T.collect()["projets"][0]["integrite"]["ok"])
        full = T.collect(integrite=True)
        self.assertEqual(full["projets"][0]["integrite"]["modifies"], ["m001"])
        self.assertEqual(messages(full, "Projet")[0][0], T.P_BLOQUANT)
        # taille différente : vu dès le contrôle rapide
        raw.write_bytes(b"b" * 10)
        self.assertEqual(T.collect()["projets"][0]["integrite"]["modifies"], ["m001"])
        # original référencé disparu
        q = Project.create(self.tmp / "q", "Reference")
        ext = self.tmp / "externe.bin"
        ext.write_bytes(b"z" * 100)
        q.import_media(ext, reference=True)
        ext.unlink()
        T.register(q.root, "projet")
        s = T.collect()
        self.assertEqual(next(x for x in s["projets"] if x["nom"] == "Reference")["integrite"]["absents"], ["m001"])
        self.assertEqual(messages(s, "Reference")[0][0], T.P_BLOQUANT)

    def test_project_stages(self):
        vide = Project.create(self.tmp / "vide", "Vide")
        T.register(vide.root, "projet")
        mont = Project.create(self.tmp / "mont", "Monte")
        src = self.tmp / "s.bin"
        src.write_bytes(b"x" * 50)
        mont.import_media(src)
        (mont.root / "silver" / "m001.sans-silences.timeline.json").write_text("{}", encoding="utf-8")
        T.register(mont.root, "projet")
        s = T.collect()
        self.assertEqual(messages(s, "Vide"), [(T.P_A_FAIRE, "aucun média importé")])
        self.assertEqual(messages(s, "Monte"), [(T.P_A_FAIRE, "timeline prête, aucun export")])
        (mont.root / "gold" / "m001.mp4").write_bytes(b"\0")
        self.assertEqual(messages(T.collect(), "Monte"), [])

    def test_kit_budget_memory_brands_and_missing(self):
        with Memory() as mem:
            mem.set_budget(10.0)
            mem.add_expense("Service", 9.0, "EUR", "estimation test", detail="estimation")
            mem.add("recette", "s", "c", "test")
            mem.record_error("cmd x", "boom")
            mem.record_error("cmd x", "boom")
        store = BrandStore()
        b = template("Pâle", "test")
        b["couleurs"].update(fond="#FFFFFF", texte="#BBBBBB")
        store.save(b)
        g = template("Lisible", "test")
        g["couleurs"].update(fond="#FFFFFF", texte="#111111")
        store.save(g)
        T.register(self.tmp / "disparu", "film")
        s = T.collect()
        self.assertTrue(any("seuil d'alerte atteint : 90 %" in m for _, m in messages(s, "budget")))
        self.assertTrue(any("estimation" in m for _, m in messages(s, "budget")))
        self.assertEqual(messages(s, "mémoire"), [(T.P_SUGGESTION, "1 entrée(s) de mémoire à valider ou oublier")])
        self.assertEqual(len(messages(s, "erreurs")), 1)
        self.assertEqual(len(messages(s, "Pâle")), 1)
        self.assertEqual(messages(s, "Lisible"), [])
        self.assertEqual(s["introuvables"], [str((self.tmp / "disparu").resolve())])
        self.assertEqual([a["priorite"] for a in s["actions"]], sorted(a["priorite"] for a in s["actions"]))

    def test_unreadable_film_is_reported_not_hidden(self):
        f = self.fb.film("casse", SCENES, titre="Casse")
        T.register(f, "film")
        (f / "brief.json").write_text("{cassé", encoding="utf-8")
        s = T.collect()
        self.assertEqual(s["introuvables"], [])
        self.assertEqual([e["chemin"] for e in s["erreurs"]], [str(f.resolve())])
        self.assertIn("illisible", T.to_text(s))

    def test_exit_code_and_text(self):
        f = self.fb.film("f", [{"id": "a", "visuel": {"type": "couleur", "couleur": "nimporte"}}], titre="Bloque")
        T.register(f, "film")
        code, out, _ = run_cli("tableau")
        self.assertEqual(code, 1)  # au moins une action bloquante
        self.assertIn("[BLOQUANT]", out)
        self.assertIn("Page : ", out)
        self.assertTrue(T.default_page().is_file())
        T.forget(f)
        code, out, _ = run_cli("tableau", "--sans-page")
        self.assertEqual(code, 0)
        self.assertNotIn("Page : ", out)


class PageTests(SandboxCase):
    def test_escaping_no_script_no_network(self):
        evil = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'
        fb = FilmBuilder(self.tmp / "dossier avec espace")
        f = fb.film("f", SCENES, titre=evil)
        video = fb.fake_render(f)
        (f / "retours.json").write_text(json.dumps([{"id": 1, "scene": "a", "note": evil, "statut": "ouvert"}]), encoding="utf-8")
        store = BrandStore()
        b = template(evil[:40], "test")
        b["couleurs"].update(fond="#FFFFFF", texte="#000000")
        store.save(b)
        T.register(f, "film")
        page = T.to_html(T.collect())
        self.assertNotIn("<script", page.lower())
        self.assertNotIn("onerror=alert", page.replace("onerror=alert(2)&gt;", ""))
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("script-src", csp)
        self.assertIsNone(re.search(r'(?:src|href)="(?:https?:)?//', page))
        self.assertIn(video.resolve().as_uri(), page)
        self.assertIn("%20avec%20", page)
        self.assertIn('<html lang="fr">', page)
        self.assertIn('href="#contenu"', page)
        self.assertIn('scope="col"', page)

    def test_theme_contrast_wcag_aa(self):
        for name, t in T.THEMES.items():
            for fg in ("texte", "discret", "accent", "ok", "alerte", "erreur", "lien"):
                for bg in ("fond", "surface"):
                    r = contrast_ratio(hex_to_rgb(t[fg]), hex_to_rgb(t[bg]))
                    self.assertGreaterEqual(r, 4.5, f"{name} : {fg} sur {bg} = {r:.2f}")
        css = T._css()
        for t in T.THEMES.values():
            for v in t.values():
                self.assertIn(v, css)

    def test_write_page_atomic_and_default_location(self):
        s = T.collect()
        p = T.write_page(s, T.default_page())
        self.assertEqual(p, Paths().state_dir / "tableau" / "index.html")
        self.assertTrue(p.read_text(encoding="utf-8").startswith("<!DOCTYPE html>"))
        self.assertEqual([x.name for x in p.parent.iterdir()], ["index.html"])


class PlannerTests(unittest.TestCase):
    def test_supervision_requests_route_to_dashboard_only(self):
        from video_kit import planner
        nb = {"budget": 0.0, "reste": 0.0, "devise": "EUR", "payant_autorise": False}
        for q in ("Où en suis-je dans mes projets ?", "Montre-moi le tableau de bord",
                  "Que reste-t-il à faire sur mes vidéos ?", "Quelles sont les prochaines actions ?"):
            p = planner.make_plan(q, check_machine=False, budget=nb)
            self.assertEqual([c["id"] for c in p["capacites"]], ["tableau-de-bord"], q)
            self.assertEqual(p["skills_a_charger"], [], q)
        p = planner.make_plan("coupe les silences de interview.mp4", check_machine=False, budget=nb)
        self.assertNotIn("tableau-de-bord", [c["id"] for c in p["capacites"]])


@needs_ffmpeg
class RealRenderTests(SandboxCase):
    def test_real_render_feedback_cycle_seen_by_dashboard(self):
        root = FilmBuilder(self.tmp).film("film", SCENES, titre="Réel")
        film = D.Film(root)
        D.render(film, qc=True)
        D.add_feedback(film, "plus court", scene="a")
        T.register(root, "film")
        f = T.collect()["films"][0]
        self.assertEqual(f["rendus"][-1]["version"], 1)
        self.assertFalse(f["rendu_perime"])
        self.assertEqual(len(f["retours"]["ouverts"]), 1)
        scenes = [dict(SCENES[0], duree_s=0.6), SCENES[1]]
        FilmBuilder.script(root, scenes)
        self.assertTrue(T.collect()["films"][0]["rendu_perime"])
        D.render(film, qc=True)
        f = T.collect()["films"][0]
        self.assertFalse(f["rendu_perime"])
        self.assertEqual(len(f["retours"]["a_verifier"]), 1)
        self.assertEqual(f["rendus"][-1]["qc_code"], 2)  # film muet : le qc dit « non conforme » (sonie −70 LUFS)


if __name__ == "__main__":
    unittest.main()
