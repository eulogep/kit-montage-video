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

if __name__ == "__main__":
    unittest.main()
