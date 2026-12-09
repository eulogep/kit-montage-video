"""Creative reference pilot: catalog integrity and deterministic offline search."""
import unittest
import io
import json
from contextlib import redirect_stdout
from helpers import SandboxCase
from video_kit import creative
from video_kit.cli import main

class CreativeTests(SandboxCase):
    def test_stats(self):
        s = creative.stats()
        self.assertEqual(s["total"], 703)
        self.assertEqual(s["partial"], 207)
        self.assertEqual(s["remakes"], 418)
        self.assertEqual(sum(s["categories"].values()), s["total"])

    def test_search_filters(self):
        result = creative.search("motion", ["gsap"], 10, True, True)
        self.assertGreater(len(result["entries"]), 0)
        self.assertLessEqual(len(result["entries"]), 10)
        for row in result["entries"]:
            self.assertEqual(row["category"], "motion")
            self.assertIn("gsap", row["tags"])
            self.assertFalse(row["partial"])
            self.assertTrue(row["remake"])
            self.assertEqual(row["rights"], "unknown")
            self.assertNotIn("prompt", row)
        self.assertEqual(result, creative.search("motion", ["GSAP"], 10, True, True))

    def test_empty_and_limit(self):
        self.assertEqual(creative.search(tags=["nonexistent"])["total"], 0)
        for n in (0, 101):
            with self.assertRaises(ValueError):
                creative.search(limit=n)

    def test_cli(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["creatif", "stats"]), 0)
        self.assertEqual(json.loads(out.getvalue())["total"], 703)

class RecipeTests(SandboxCase):
    SB = {"name": "t", "music": "beat léger", "scenes": [
        {"section": "Hook", "line": "Tu as dit oui. Était-ce ta décision ?"},
        {"section": "Evidence", "line": "En 1979, des chercheurs ont montré que 70 % des gens se trompent."},
        {"line": "", "title": "Chapitre 2"},
        {"line": "Les clients likely to buy.", "props": [{"type": "chart"}]},
        {"line": "Rien de particulier ici"},
    ]}

    def test_recipes_are_original_and_valid(self):
        data = creative.load_recipes()
        self.assertEqual(data["statut"], "NON_VALIDE")
        tags = set(creative.stats()["tags"]) | {"css", "audio"}
        for r in data["recettes"]:
            self.assertTrue(set(r["techniques"]) <= tags | {"webgl"}, r["id"])
            self.assertTrue(r["mise_en_oeuvre"] and r["indices"], r["id"])
            self.assertNotIn("source", r, "aucune recette ne recopie une référence")

    def test_suggest_uses_explicit_cues_only(self):
        res = creative.suggest(self.SB, per_scene=3)
        by = {s["scene"]: [p["recette"] for p in s["propositions"]] for s in res["scenes"]}
        self.assertEqual(by[1][0], "accroche-question")
        self.assertIn("chiffre-cle", by[2])
        self.assertIn("carte-etude", by[2])
        self.assertEqual(by[3][0], "carton-section")
        self.assertEqual(by[4][0], "barres-revelees")
        self.assertNotIn("appel-abonnement", by[4], "« likely » ne contient pas le mot « like »")
        self.assertEqual(by[5], ["coupes-sur-temps"], "seul indice : musique demandée dans le brief")
        self.assertEqual(res, creative.suggest(self.SB, per_scene=3), "déterministe")
        with self.assertRaises(ValueError):
            creative.suggest(self.SB, per_scene=0)


if __name__ == "__main__":
    unittest.main()
