"""P3 : couleurs de marque, génération ComfyUI sous budget, réalisateur (script → rendu → retours),
généralisation de youtube-marketing.

ComfyUI est simulé par un serveur HTTP local qui reproduit les routes lues dans server.py (POST /prompt,
GET /history/{id}, GET /view, GET /system_stats) : ces tests prouvent le comportement du kit, pas la
compatibilité avec un vrai ComfyUI.
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
import unittest
import urllib.parse
from pathlib import Path

from helpers import KIT, SandboxCase, ffmpeg, needs_ffmpeg

from video_kit import colors as K
from video_kit import director as D
from video_kit import generation as G


# ---------------------------------------------------------------------------- couleurs
class ColorTests(unittest.TestCase):
    # Sharma, Wu, Dalal (2005), données de test CIEDE2000
    SHARMA = [((50, 2.6772, -79.7751), (50, 0, -82.7485), 2.0425),
              ((50, 0, 0), (50, -1, 2), 2.3669),
              ((50, 2.49, -0.001), (50, -2.49, 0.0009), 7.1792),
              ((50, 2.5, 0), (73, 25, -18), 27.1492),
              ((50, 2.5, 0), (56, -27, -3), 31.9030),
              ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
              ((2.0776, 0.0795, -1.135), (0.9033, -0.0636, -0.5514), 0.9082)]

    def test_ciede2000_reference_pairs(self):
        for a, b, want in self.SHARMA:
            self.assertAlmostEqual(K.delta_e00(a, b), want, places=4)
            self.assertAlmostEqual(K.delta_e00(b, a), want, places=4)

    def test_lab_and_contrast(self):
        L, a, b = K.rgb_to_lab((255, 0, 0))
        self.assertAlmostEqual(L, 53.24, places=2)
        self.assertAlmostEqual(a, 80.09, places=2)
        self.assertAlmostEqual(K.contrast_ratio((0, 0, 0), (255, 255, 255)), 21.0, places=6)
        self.assertAlmostEqual(K.contrast_ratio((0x77,) * 3, (255,) * 3), 4.48, places=2)
        with self.assertRaises(ValueError):
            K.hex_to_rgb("#12345")

    def test_palette_report_known_composition(self):
        pal = {"primaire": "#FF5A1F", "fond": "#111827"}
        px = [(0xFF, 0x5A, 0x1F)] * 60 + [(0xFD, 0x58, 0x1F)] * 10 + [(0, 255, 0)] * 30
        r = K.palette_report(px, pal, 10.0)
        self.assertEqual(r["pixels"], 100)
        self.assertAlmostEqual(r["part_palette"], 0.70)
        self.assertAlmostEqual(r["par_couleur"]["primaire"]["part"], 0.70)
        self.assertEqual(r["par_couleur"]["fond"]["part"], 0.0)
        off = r["hors_palette_dominantes"]
        self.assertEqual(len(off), 1)
        self.assertEqual(off[0]["couleur"], "#00FF00")
        self.assertAlmostEqual(off[0]["part"], 0.30)
        with self.assertRaises(ValueError):
            K.palette_report(px, {}, 10)

    def test_brand_contrast(self):
        b = {"couleurs": {"texte": "#777777", "fond": "#FFFFFF", "primaire": "#FFFFFF"}}
        res = {c["couple"]: c for c in K.brand_contrast(b)}
        self.assertFalse(res["texte/fond"]["aa_texte"])
        self.assertTrue(res["texte/fond"]["aa_grand_texte"])
        self.assertEqual(res["primaire/fond"]["rapport"], 1.0)

    @needs_ffmpeg
    def test_qc_palette_info_then_alert(self):
        from video_kit.qc import run_qc
        import tempfile
        d = Path(tempfile.mkdtemp(prefix="vk-p3-"))
        try:
            f = d / "vert.mp4"
            ffmpeg("-f", "lavfi", "-i", "color=c=0x00FF00:s=320x180:r=30:d=2", "-c:v", "libx264", "-pix_fmt",
                   "yuv420p", str(f))
            pal = {"primaire": "#FF5A1F"}
            rep = run_qc(f, {"palette": pal})
            chk = next(c for c in rep.checks if c["check"] == "couleurs de la marque")
            self.assertTrue(chk["ok"])
            self.assertEqual(chk["level"], "info")
            self.assertEqual(rep.measures["palette"]["part_palette"], 0.0)
            rep = run_qc(f, {"palette": pal, "palette_min": 0.5})
            chk = next(c for c in rep.checks if c["check"] == "couleurs de la marque")
            self.assertFalse(chk["ok"])
            self.assertEqual(chk["level"], "alerte")
            g = d / "orange.mp4"
            ffmpeg("-f", "lavfi", "-i", "color=c=0xFF5A1F:s=320x180:r=30:d=2", "-c:v", "libx264", "-pix_fmt",
                   "yuv420p", str(g))
            rep = run_qc(g, {"palette": pal, "palette_min": 0.9})
            self.assertGreaterEqual(rep.measures["palette"]["part_palette"], 0.99)
            self.assertTrue(next(c for c in rep.checks if c["check"] == "couleurs de la marque")["ok"])
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------- ComfyUI simulé
class FakeComfy:
    """Reproduit les routes ComfyUI utilisées par le kit. `mode` : ok, erreur, traversal, vide."""

    def __init__(self, mode="ok"):
        self.mode = mode
        self.prompts = []
        self.polls = 0
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj, code=200):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path != "/prompt" or "prompt" not in data:
                    return self._json({"error": "no_prompt"}, 400)
                outer.prompts.append(data)
                self._json({"prompt_id": data["prompt_id"], "number": 1, "node_errors": {}})

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                if u.path == "/system_stats":
                    return self._json({"system": {"comfyui_version": "simulé", "python_version": "3"},
                                       "devices": [{"name": "cpu"}]})
                if u.path.startswith("/history/"):
                    pid = u.path.rsplit("/", 1)[1]
                    outer.polls += 1
                    if outer.polls < 2:
                        return self._json({})  # pas encore terminé
                    if outer.mode == "erreur":
                        return self._json({pid: {"outputs": {}, "status": {"status_str": "error", "completed": False,
                                                                            "messages": [["execution_error", {}]]}}})
                    name = "../../evade.png" if outer.mode == "traversal" else "img_00001_.png"
                    outs = {} if outer.mode == "vide" else {"9": {"images": [{"filename": name, "subfolder": "",
                                                                                "type": "output"}]}}
                    return self._json({pid: {"outputs": outs, "status": {"status_str": "success", "completed": True}}})
                if u.path == "/view":
                    q = urllib.parse.parse_qs(u.query)
                    body = b"\x89PNG-fake-" + q["filename"][0].encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self._json({}, 404)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


WF = {"3": {"class_type": "KSampler", "inputs": {"seed": "{{graine}}", "steps": 4}},
      "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{prompt}}, style net"}},
      "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "img", "images": ["8", 0]}}}


class GenerationTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.wf = self.tmp / "wf.json"
        self.wf.write_text(json.dumps(WF), encoding="utf-8")
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.close()
        super().tearDown()

    def server(self, mode="ok"):
        s = FakeComfy(mode)
        self.servers.append(s)
        return s

    def test_fill_and_workflow_checks(self):
        wf = G.load_workflow(self.wf)
        self.assertEqual(G.placeholders(wf), ["graine", "prompt"])
        out = G.fill(wf, {"prompt": "un chat", "graine": 42})
        self.assertEqual(out["3"]["inputs"]["seed"], 42)  # valeur typée
        self.assertEqual(out["6"]["inputs"]["text"], "un chat, style net")
        self.assertEqual(wf["6"]["inputs"]["text"], "{{prompt}}, style net")  # original intact
        with self.assertRaisesRegex(ValueError, "manquantes : graine"):
            G.fill(wf, {"prompt": "x"})
        with self.assertRaisesRegex(ValueError, "sans emplacement"):
            G.fill(wf, {"prompt": "x", "graine": 1, "autre": 2})
        ui = self.tmp / "ui.json"
        ui.write_text(json.dumps({"nodes": [], "links": []}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "format API"):
            G.load_workflow(ui)
        self.assertEqual(G.parse_values(["graine=7", "cfg=1.5", "prompt=a=b"]), {"graine": 7, "cfg": 1.5, "prompt": "a=b"})

    def test_server_url_policy(self):
        self.assertTrue(G.is_local("http://127.0.0.1:8188"))
        self.assertTrue(G.is_local("http://localhost:8188"))
        self.assertTrue(G.is_local("http://[::1]:8188"))
        self.assertFalse(G.is_local("https://gpu.example.com"))
        with self.assertRaises(G.GenerationRefused):
            G.check_server_url("http://gpu.example.com:8188")  # distant non chiffré
        with self.assertRaises(ValueError):
            G.check_server_url("http://user:pw@127.0.0.1:8188")
        with self.assertRaises(ValueError):
            G.check_server_url("file:///etc/passwd")

    def test_authorise_policy(self):
        remote = "https://gpu.example.com"
        self.assertEqual(G.authorise("http://127.0.0.1:8188", None, False, None)["cout_estime"], 0.0)
        with self.assertRaisesRegex(G.GenerationRefused, "--confirmer"):
            G.authorise(remote, 0.0, False, None)
        with self.assertRaisesRegex(G.GenerationRefused, "coût estimé"):
            G.authorise(remote, None, True, None)
        broke = {"budget": 0.0, "devise": "EUR", "reste": 0.0, "payant_autorise": False}
        with self.assertRaisesRegex(G.GenerationRefused, "aucune action payante"):
            G.authorise(remote, 0.5, True, broke)
        spent_all = {"budget": 5.0, "devise": "EUR", "reste": 0.0, "payant_autorise": False}
        with self.assertRaisesRegex(G.GenerationRefused, "aucune action payante"):
            G.authorise(remote, 0.5, True, spent_all)
        some = {"budget": 5.0, "devise": "EUR", "reste": 1.0, "payant_autorise": True}
        with self.assertRaisesRegex(G.GenerationRefused, "reste"):
            G.authorise(remote, 2.0, True, some)
        self.assertEqual(G.authorise(remote, 0.5, True, some)["cout_estime"], 0.5)
        self.assertEqual(G.authorise(remote, 0.0, True, broke)["cout_estime"], 0.0)  # distant gratuit déclaré

    def test_local_generation_downloads_with_provenance(self):
        s = self.server()
        out = self.tmp / "out"
        res = G.generate(self.wf, {"prompt": "un chat", "graine": 3}, out, s.url, poll=0.01)
        self.assertEqual(len(res["fichiers"]), 1)
        f = Path(res["fichiers"][0]["fichier"])
        self.assertEqual(f.parent, out.resolve())
        self.assertTrue(f.read_bytes().startswith(b"\x89PNG-fake-"))
        prov = json.loads(Path(str(f) + ".provenance.json").read_text(encoding="utf-8"))
        self.assertTrue(prov["genere_par_ia"])
        self.assertEqual(prov["valeurs"], {"prompt": "un chat", "graine": 3})
        self.assertTrue(prov["serveur_local"])
        sent = s.prompts[0]
        self.assertEqual(sent["prompt"]["6"]["inputs"]["text"], "un chat, style net")
        self.assertTrue(sent["client_id"])  # évite le marqueur « headless » de ComfyUI
        # pas d'écrasement : second fichier renommé
        res2 = G.generate(self.wf, {"prompt": "un chat", "graine": 3}, out, s.url, poll=0.01)
        self.assertNotEqual(res2["fichiers"][0]["fichier"], str(f))
        self.assertTrue(f.read_bytes().startswith(b"\x89PNG-fake-"))

    def test_server_filename_cannot_escape(self):
        s = self.server("traversal")
        out = self.tmp / "out"
        res = G.generate(self.wf, {"prompt": "x", "graine": 1}, out, s.url, poll=0.01)
        f = Path(res["fichiers"][0]["fichier"])
        self.assertEqual(f.parent, out.resolve())
        self.assertEqual(f.name, "evade.png")
        self.assertFalse((self.tmp / "evade.png").exists())

    def test_errors_and_remote_expense_recorded(self):
        out = self.tmp / "out"
        with self.assertRaisesRegex(RuntimeError, "erreur d'exécution"):
            G.generate(self.wf, {"prompt": "x", "graine": 1}, out, self.server("erreur").url, poll=0.01)
        with self.assertRaisesRegex(RuntimeError, "aucun fichier"):
            G.generate(self.wf, {"prompt": "x", "graine": 1}, out, self.server("vide").url, poll=0.01)
        # distant (simulé : le client parle au serveur local) : la dépense estimée est notée, même en cas d'échec
        spent = []
        budget = {"budget": 10.0, "devise": "EUR", "reste": 10.0, "payant_autorise": True}
        s = self.server()
        G.generate(self.wf, {"prompt": "x", "graine": 1}, out, "https://gpu.example.com", 0.25, "EUR", "GPU loué",
                   True, budget, lambda *a: spent.append(a), poll=0.01, client=G.ComfyClient(s.url))
        self.assertEqual(spent[0][:3], (0.25, "EUR", "GPU loué"))
        bad = self.server("erreur")
        with self.assertRaises(RuntimeError):
            G.generate(self.wf, {"prompt": "x", "graine": 1}, out, "https://gpu.example.com", 0.25, "EUR", "GPU loué",
                       True, budget, lambda *a: spent.append(a), poll=0.01, client=G.ComfyClient(bad.url))
        self.assertEqual(len(spent), 2)
        # refus : rien n'est envoyé
        s3 = self.server()
        with self.assertRaises(G.GenerationRefused):
            G.generate(self.wf, {"prompt": "x", "graine": 1}, out, "https://gpu.example.com", 0.25, "EUR", "x",
                       False, budget, lambda *a: spent.append(a), poll=0.01, client=G.ComfyClient(s3.url))
        self.assertEqual(s3.prompts, [])
        self.assertEqual(len(spent), 2)

    def test_cli_refusal_code_and_budget_untouched(self):
        from video_kit.cli import main
        from video_kit.memory import Memory
        code = main(["generer", "lancer", "--workflow", str(self.wf), "--valeur", "prompt=x", "--valeur", "graine=1",
                     "--sortie", str(self.tmp / "o"), "--serveur", "https://gpu.example.com", "--confirmer",
                     "--cout-estime", "0.3"])
        self.assertEqual(code, 4)  # budget à 0 par défaut
        with Memory() as mem:
            self.assertEqual(mem.budget_status()["depense"], 0.0)
        s = self.server()
        code = main(["generer", "serveur", "--serveur", s.url, "--json"])
        self.assertEqual(code, 0)


# ---------------------------------------------------------------------------- réalisateur
class DirectorUnitTests(SandboxCase):
    def film(self, scenes, voix="aucune", marque=None, **brief):
        root = self.tmp / "film"
        D.create(root, "Essai", "youtube", marque, brief.pop("duree", None))
        b = json.loads((root / "brief.json").read_text(encoding="utf-8"))
        b["voix"]["moteur"] = voix
        b.update(brief)
        (root / "brief.json").write_text(json.dumps(b), encoding="utf-8")
        (root / "script.json").write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}), encoding="utf-8")
        return D.Film(root)

    def test_create_refuses_overwrite(self):
        D.create(self.tmp / "f", "A")
        with self.assertRaises(FileExistsError):
            D.create(self.tmp / "f", "B")
        with self.assertRaises(D.FilmError):
            D.create(self.tmp / "g", "A", fmt="cinema")

    def test_chunks(self):
        c = D.chunks("Bonjour à tous. " + "mot " * 40 + "fin.")
        self.assertEqual(c[0], ("Bonjour à tous.", True))
        self.assertTrue(all(len(t) <= 84 for t, _ in c))
        self.assertEqual([e for _, e in c][-1], True)
        self.assertEqual(" ".join(t for t, _ in c[1:]).split(), ("mot " * 40 + "fin.").split())

    def test_figures_need_sources(self):
        f = self.film([
            {"id": "a", "narration": "Trois astuces, 3 minutes chrono.", "duree_s": 5, "visuel": {"type": "couleur", "couleur": "#112233"}},
            {"id": "b", "narration": "On gagne 40 % de temps.", "duree_s": 5, "visuel": {"type": "couleur", "couleur": "#112233"}},
            {"id": "c", "narration": "Deux fois plus vite, 1200 abonnés.", "duree_s": 5, "visuel": {"type": "couleur", "couleur": "#112233"},
             "sources": ["https://exemple.org/etude (consulté le 2026-12-09)"]},
            {"id": "d", "narration": "", "texte_ecran": "x10 en 2025", "duree_s": 2, "visuel": {"type": "couleur", "couleur": "#112233"}}])
        probs = D.verify(f)["problemes"]
        fig = {p["scene"] for p in probs if "chiffre sans source" in p["message"]}
        self.assertEqual(fig, {"b", "d"})  # « 3 minutes » : petit nombre seul, pas une statistique ; c est sourcée

    def test_verify_errors(self):
        f = self.film([
            {"id": "a", "narration": "Bonjour", "visuel": {"type": "couleur", "couleur": "primaire"}},
            {"id": "a", "narration": "", "visuel": {"type": "image", "fichier": "absent.png"}},
            {"id": "x y", "visuel": {"type": "couleur", "couleur": "#000000"}},
            {"id": "g", "duree_s": 3, "visuel": {"type": "generation"}},
            {"id": "m", "duree_s": 3, "visuel": {"type": "motion", "fichier": "pas-encore.mp4"}}])
        probs = D.verify(f)["problemes"]
        msgs = " | ".join(f"{p['niveau']}:{p['scene']}:{p['message']}" for p in probs)
        self.assertIn("erreur:a:voix « aucune » : indiquer duree_s", msgs)
        self.assertIn("couleur 'primaire'", msgs)  # pas de marque : nom de couleur inconnu
        self.assertIn("id en double", msgs)
        self.assertIn("ni narration ni duree_s", msgs)
        self.assertIn("fichier introuvable : absent.png", msgs)
        self.assertIn("id manquant ou invalide", msgs)
        self.assertIn("« prompt » manquant", msgs)
        self.assertIn("alerte:m:visuel motion pas encore disponible", msgs)
        with self.assertRaises(D.FilmError):
            D.render(f)

    def test_brand_forbidden_and_colors(self):
        from video_kit.brand import BrandStore, template
        b = template("Maison")
        b["couleurs"].update({"primaire": "#FF5A1F", "fond": "#111827", "accents": ["#10B981"]})
        b["interdits"] = ["Révolutionnaire"]
        BrandStore().save(b)
        f = self.film([{"id": "a", "narration": "Une idée révolutionnaire.", "duree_s": 4,
                        "visuel": {"type": "couleur", "couleur": "accent-1"}}], marque="Maison")
        probs = D.verify(f)["problemes"]
        self.assertTrue(any("terme interdit" in p["message"] for p in probs))
        self.assertEqual(D.resolve_color("accent-1", b), "#10B981")
        self.assertEqual(D.resolve_color("#abcdef", None), "#ABCDEF")
        self.assertIsNone(D.resolve_color("inconnue", b))

    def test_cues_reading_time_without_overlap(self):
        cues = D._cues_for_film([{"start": 1.0, "end": 1.5, "text": "Phrase de quarante caractères environ ici."},
                                 {"start": 1.8, "end": 3.5, "text": "Court."},
                                 {"start": 10.0, "end": 10.3, "text": "Fin."}], 42, 20)
        self.assertEqual(cues[0]["start"], 1.0)  # début exact conservé
        self.assertAlmostEqual(cues[0]["end"], 1.72)  # prolongée jusqu'à la suivante − 80 ms
        self.assertEqual(cues[1]["end"], 3.5)
        self.assertAlmostEqual(cues[2]["end"], 10.8)  # durée minimale 0,8 s
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a["end"], b["start"])

    def test_feedback_lifecycle(self):
        sc = [{"id": "a", "narration": "", "duree_s": 2, "visuel": {"type": "couleur", "couleur": "#101010"}},
              {"id": "b", "narration": "", "duree_s": 2, "visuel": {"type": "couleur", "couleur": "#202020"}}]
        f = self.film(sc)
        r1 = D.add_feedback(f, "plus court", "a")
        r2 = D.add_feedback(f, "b est parfaite", "b")
        r3 = D.add_feedback(f, "musique trop forte", remember=True)
        self.assertIn("memoire_id", r3)
        with self.assertRaises(D.FilmError):
            D.add_feedback(f, "x", "zz")
        with self.assertRaises(D.FilmError):
            D.add_feedback(f, "  ")
        script = f.script()
        script["scenes"][0]["duree_s"] = 1.5
        f.script_path.write_text(json.dumps(script), encoding="utf-8")
        D._update_feedback_after_render(f, script, 2)
        st = {r["id"]: r["statut"] for r in f.retours()}
        self.assertEqual(st[r1["id"]], "a_verifier")
        self.assertEqual(st[r2["id"]], "ouvert")  # sa scène n'a pas changé
        self.assertEqual(st[r3["id"]], "a_verifier")  # retour général : le script a changé
        D.close_feedback(f, r1["id"])
        self.assertEqual({r["id"]: r["statut"] for r in f.retours()}[r1["id"]], "clos")
        from video_kit.memory import Memory
        with Memory() as mem:
            self.assertEqual(len(mem.list(kind="correction")), 1)

    def test_storyboard_escapes_text(self):
        f = self.film([{"id": "a", "narration": "<script>alert(1)</script>", "texte_ecran": "<b>x</b>", "duree_s": 3,
                        "visuel": {"type": "couleur", "couleur": "#123456"}}])
        res = D.storyboard(f)
        doc = Path(res["storyboard"]).read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("#123456", doc)


@needs_ffmpeg
class DirectorRenderTests(SandboxCase):
    def make(self, voix, scenes):
        root = self.tmp / "film"
        D.create(root, "Rendu", "youtube", None, None, "fr")
        b = json.loads((root / "brief.json").read_text(encoding="utf-8"))
        b["voix"]["moteur"] = voix
        (root / "brief.json").write_text(json.dumps(b), encoding="utf-8")
        (root / "script.json").write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}), encoding="utf-8")
        return D.Film(root)

    def test_render_silent_exact_frames_cache_and_compare(self):
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               str(self.tmp / "court.mp4"))
        scenes = [{"id": "a", "duree_s": 1.0, "visuel": {"type": "couleur", "couleur": "#FF5A1F"}},
                  {"id": "b", "duree_s": 1.5, "visuel": {"type": "video", "fichier": str(self.tmp / "court.mp4")}},
                  {"id": "c", "duree_s": 0.7, "visuel": {"type": "motion", "fichier": "a-faire.mp4"}}]
        f = self.make("aucune", scenes)
        r1 = D.render(f)
        self.assertEqual(r1["scenes_recalculees"], 3)
        self.assertEqual([s["images"] for s in r1["scenes"]], [30, 45, 21])
        out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                              "stream=nb_read_frames,width,height", "-of", "json", r1["fichiers"]["video"]],
                             capture_output=True, text=True, check=True, encoding="utf-8").stdout
        st = json.loads(out)["streams"][0]
        self.assertEqual((int(st["nb_read_frames"]), st["width"], st["height"]), (96, 1920, 1080))
        self.assertTrue(any("motion indisponible" in a for a in r1["alertes"]))
        self.assertTrue(any("muette" in a for a in r1["alertes"]))
        self.assertEqual(r1["qc"]["code"], 2)  # muette : non conforme pour YouTube, et c'est dit
        for k in ("otio", "edl", "fcpxml", "timeline"):
            self.assertTrue(Path(r1["fichiers"][k]).exists())
        r2 = D.render(f)
        self.assertEqual(r2["scenes_recalculees"], 0)
        scenes[0]["duree_s"] = 2.0
        f.script_path.write_text(json.dumps({"schema": D.SCRIPT_SCHEMA, "scenes": scenes}), encoding="utf-8")
        r3 = D.render(f)
        self.assertEqual(r3["scenes_recalculees"], 1)
        cmp = D.compare(f)
        self.assertEqual({r["scene"]: r["etat"] for r in cmp["scenes"]},
                         {"a": "modifiee", "b": "identique", "c": "identique"})
        self.assertEqual((cmp["de"], cmp["vers"]), (2, 3))

    @unittest.skipUnless(shutil.which("say") and not os.environ.get("CI"),
                         "say absent ou environnement CI sans session audio macOS")
    def test_render_voice_exact_cues(self):
        from video_kit.editing import envelope
        from video_kit.qc import parse_srt
        f = self.make("say", [
            {"id": "a", "narration": "Bonjour. Voici un essai de narration.", "visuel": {"type": "couleur", "couleur": "#1E3A8A"}},
            {"id": "b", "narration": "Deuxième scène, plus courte.", "visuel": {"type": "couleur", "couleur": "#FF5A1F"}}])
        r = D.render(f)
        self.assertEqual(r["repliques"], 3)
        cues = parse_srt(Path(r["fichiers"]["srt"]))
        env = envelope(r["fichiers"]["video"], 0.01)
        for c in cues:
            i = int(c["start"] / 0.01)
            onset = next(j for j in range(max(0, i - 15), i + 50) if env[j] > -40) * 0.01
            self.assertLess(abs(onset - c["start"]), 0.05, c)
        streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name:stream_tags=language",
                                  "-of", "csv=p=0", r["fichiers"]["video"]], capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn("mov_text,fra", streams)
        self.assertAlmostEqual(r["sonie"]["lufs"], -14.0, delta=0.5)
        self.assertIn(r["qc"]["code"], (0, 1))
        # licence des voix système Apple : marqueur dans le fichier, alerte, publication non autorisée
        tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=comment", "-of", "csv=p=0",
                               r["fichiers"]["video"]], capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn(D.APPLE_VOICE_MARK, tags)
        self.assertFalse(r["publication_autorisee_voix"])
        self.assertTrue(any("licence macOS" in a for a in r["alertes"]))


@needs_ffmpeg
class APublierAppleVoiceTests(SandboxCase):
    SCRIPT = KIT / "skills/a-publier/scripts/a_publier.py"

    def _run(self, *args):
        import os
        import sys
        return subprocess.run([sys.executable, str(self.SCRIPT), *args], capture_output=True, text=True,
                              env=os.environ.copy(), encoding="utf-8")

    def test_apple_voice_render_refused_unless_replaced(self):
        v = self.tmp / "maquette.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-metadata", f"comment={D.APPLE_VOICE_MARK}", str(v))
        r = self._run("video", "C", "Maquette", "--video", str(v), "--ignorer-qc")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("voix système Apple", r.stdout + r.stderr)
        self.assertFalse((self.home / "Downloads/A-PUBLIER/C").exists() and
                         list((self.home / "Downloads/A-PUBLIER/C").glob("01-*")))
        r = self._run("video", "C", "Maquette", "--video", str(v), "--ignorer-qc", "--voix-remplacee")
        self.assertEqual(r.returncode, 0, r.stderr)
        plain = self.tmp / "normal.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(plain))
        r = self._run("video", "C", "Normal", "--video", str(plain), "--ignorer-qc")
        self.assertEqual(r.returncode, 0, r.stderr)


# ---------------------------------------------------------------------------- youtube-marketing
class YoutubeMarketingTests(unittest.TestCase):
    ROOT = KIT / "skills" / "youtube-marketing"
    WRITE_TOOLS = ("update_video_seo", "batch_seo_update", "post_video_comment", "execute-ability")

    def files(self):
        return [p for p in self.ROOT.rglob("*.md") if not p.name.startswith("._")]

    def test_no_hardcoded_channel(self):
        for p in self.files():
            t = p.read_text(encoding="utf-8")
            for bad in ("POSIMYTH", "YOUTUBE10", "IST", "Nexter", "Plus Addons"):
                self.assertIsNone(re.search(r"\b" + re.escape(bad) + r"\b", t), f"{bad} dans {p.relative_to(KIT)}")

    def test_writes_are_gated(self):
        main = (self.ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Règles du kit vidéo (prioritaires", main)
        for p in self.files():
            t = p.read_text(encoding="utf-8")
            if any(w in t for w in self.WRITE_TOOLS):
                self.assertRegex(t, r"(?i)confirmation", f"écriture sans confirmation : {p.relative_to(KIT)}")
        self.assertNotIn("no manual review needed", (self.ROOT / "sub-skills" / "batch-seo.md").read_text(encoding="utf-8"))

    def test_reference_figures_flagged(self):
        for p in (self.ROOT / "references").glob("*.md"):
            if p.name.startswith("._"):
                continue
            self.assertIn("n'ont pas été vérifiés", p.read_text(encoding="utf-8")[:600], p.name)


if __name__ == "__main__":
    unittest.main()
