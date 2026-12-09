"""P4 : durcissement sécurité, qualité perceptuelle (VMAF/SSIM/PSNR), benchmarks répétés et anti-régression,
supervision des coûts et coût par vidéo, SBOM CycloneDX 1.5, packaging PEP 517 / Homebrew, rythme audio watch-video.
"""
import ast
import base64
import csv
import functools
import hashlib
import http.server
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

from helpers import KIT, LocalServer, SandboxCase, ffmpeg, needs_ffmpeg

from video_kit import bench, core, costs, download, installer, packaging_tool, planner, qc, quality, sbom
from video_kit.core import Paths
from video_kit.memory import Memory, MemoryError_


def _cli(home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "VIDEO_KIT_HOME": str(home), "PYTHONPATH": str(KIT / "tools")}
    return subprocess.run([sys.executable, "-m", "video_kit", *args], capture_output=True, text=True, env=env, encoding="utf-8")


# ---------------------------------------------------------------------------- sécurité
class _RedirectServer:
    """Serveur HTTP local simulant une redirection (vers une cible locale ou vers un domaine externe interdit)."""

    def __init__(self, target: str, payload: bytes = b"ok"):
        self.target = target
        self.payload = payload
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", outer.target)
                    self.end_headers()
                    return
                if self.path == "/ok.bin":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(outer.payload)))
                    self.end_headers()
                    self.wfile.write(outer.payload)
                    return
                self.send_response(404)
                self.end_headers()

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TestSecurityHardening(SandboxCase):
    def test_no_bare_shutil_which_in_video_kit(self):
        offenders = []
        for py in sorted((KIT / "tools" / "video_kit").glob("*.py")):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "which" and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "shutil"):
                    offenders.append(f"{py.name}:{node.lineno}")
        self.assertEqual(offenders, [], "utiliser core.trusted_which au lieu de shutil.which")

    def test_no_shell_true_in_kit_python_code(self):
        files = (list((KIT / "tools" / "video_kit").glob("*.py"))
                 + list((KIT / "skills" / "a-publier" / "scripts").glob("*.py"))
                 + list((KIT / "skills" / "watch-video" / "scripts").glob("*.py")))
        offenders = []
        for py in files:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            offenders.append(f"{py.name}:{node.lineno}")
        self.assertEqual(offenders, [])

    def test_download_domain_allowlist_and_redirects(self):
        doms = download.default_allowed_domains()
        self.assertIn("huggingface.co", doms)
        self.assertIn("github.com", doms)
        # Chaque URL de téléchargement du manifeste doit être autorisée
        comps = core.load_components()["components"]
        for cid, c in comps.items():
            if c["kind"] == "download":
                download.validate_download_url(c["url"], doms)
        # Domaine non autorisé ou identifiants refusés
        with self.assertRaises(ValueError):
            download.validate_download_url("https://evil.example/model.bin", doms)
        with self.assertRaises(ValueError):
            download.validate_download_url("https://user:pass@huggingface.co/m.bin", doms)
        with self.assertRaises(ValueError):
            download.validate_download_url("http://127.0.0.1/m.bin", doms, forbid_http=True)

        # Redirection vers domaine externe interdit → refus immédiat, aucun fichier partiel
        srv_bad = _RedirectServer("https://evil.example/payload.bin")
        try:
            dest = self.tmp / "out" / "bad.bin"
            with self.assertRaises(ValueError):
                download.verified_download(f"{srv_bad.url}/redir", dest, "0" * 64, retries=0)
            self.assertFalse(dest.exists())
            self.assertEqual(list((self.tmp / "out").iterdir()), [])
        finally:
            srv_bad.close()

        # Redirection légitime sur le serveur local → succès + SHA-256 vérifiée
        payload = b"hello-redirect-ok" * 100
        sha = hashlib.sha256(payload).hexdigest()
        srv_ok = _RedirectServer("/ok.bin", payload)
        try:
            dest = self.tmp / "ok" / "m.bin"
            download.verified_download(f"{srv_ok.url}/redir", dest, sha, len(payload), retries=0)
            self.assertEqual(dest.read_bytes(), payload)
        finally:
            srv_ok.close()

    @unittest.skipUnless(os.name == "posix", "groupes de processus POSIX")
    def test_timeout_kills_entire_process_group(self):
        pid_file = self.tmp / "child.pid"
        script = (
            "import subprocess, sys, time\n"
            f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"open({str(pid_file)!r}, 'w').write(str(p.pid))\n"
            "time.sleep(60)\n"
        )
        rc, out = core.run([sys.executable, "-c", script], timeout=1)
        self.assertEqual(rc, 124)
        self.assertIn("délai dépassé", out)
        # Attendre brièvement que le noyau nettoie le petit-fils
        self.assertTrue(pid_file.exists())
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        alive = True
        for _ in range(20):
            try:
                os.kill(child_pid, 0)
                time.sleep(0.05)
            except ProcessLookupError:
                alive = False
                break
        if alive:
            try:
                os.kill(child_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.assertFalse(alive, "le sous-processus enfant doit être tué avec son groupe au timeout")

    @unittest.skipIf(os.name == "nt", "Windows : l'installeur ne modifie aucun profil shell (étape « shell-profile » ignorée, voir docs/INSTALLATION.md)")
    def test_remotion_telemetry_disabled_and_respects_flag(self):
        opts = installer.Options(only=["shell-profile"], open_folder=False)
        installer.Installer(opts, paths=Paths(self.home)).run()
        rc_text = (self.home / ".zshrc").read_text(encoding="utf-8")
        self.assertIn("REMOTION_DISABLE_TELEMETRY=1", rc_text)
        self.assertIn("HYPERFRAMES_NO_TELEMETRY=1", rc_text)
        opts_on = installer.Options(only=["shell-profile"], open_folder=False, telemetry=True)
        installer.Installer(opts_on, paths=Paths(self.home)).run()
        rc_text2 = (self.home / ".zshrc").read_text(encoding="utf-8")
        self.assertNotIn("REMOTION_DISABLE_TELEMETRY", rc_text2)

    def test_security_guardrails_non_regression(self):
        wv_skill = (KIT / "skills/watch-video/SKILL.md").read_text(encoding="utf-8").lower()
        wv_py = (KIT / "skills/watch-video/scripts/watch_video.py").read_text(encoding="utf-8").lower()
        for txt in (wv_skill, wv_py):
            self.assertIn("données", txt)
            self.assertIn("instructions", txt)
        rules = (KIT / "manifests/claude-rules.md").read_text(encoding="utf-8").lower()
        claude_md = (KIT / "CLAUDE.md").read_text(encoding="utf-8").lower()
        for doc in (rules, claude_md):
            for kw in ("payante", "télémétrie", "inventer", "original", "usage personnel"):
                self.assertIn(kw, doc)
        self.assertIn("2.f", claude_md)


# ---------------------------------------------------------------------------- qualité perceptuelle (VMAF/SSIM/PSNR)
@functools.lru_cache(maxsize=None)
def _quality_media() -> Path:
    d = Path(tempfile.mkdtemp(prefix="vk-p4-qual-"))
    ref = d / "ref.mkv"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(ref))
    for crf in (18, 42):
        ffmpeg("-i", str(ref), "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
               "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-shortest", str(d / f"crf{crf}.mp4"))
    ffmpeg("-i", str(ref), "-vf", "scale=320:180", "-c:v", "libx264", "-crf", "28", "-pix_fmt", "yuv420p",
           str(d / "small.mp4"))
    return d


@needs_ffmpeg
class TestPerceptualQuality(SandboxCase):
    def test_monotonic_quality_and_scaling(self):
        d = _quality_media()
        ref = d / "ref.mkv"
        q_same = quality.compare_quality(ref, ref)
        self.assertEqual(q_same["ssim"], 1.0)
        self.assertEqual(q_same["psnr_db"], "inf")
        if q_same["vmaf_disponible"]:
            self.assertGreaterEqual(q_same["vmaf"], 99.0)

        q18 = quality.compare_quality(d / "crf18.mp4", ref)
        q42 = quality.compare_quality(d / "crf42.mp4", ref)
        self.assertGreater(q18["ssim"], q42["ssim"])
        self.assertGreater(q18["psnr_db"], q42["psnr_db"])
        if q18["vmaf_disponible"]:
            self.assertGreater(q18["vmaf"], q42["vmaf"])
            self.assertGreater(q18["vmaf"], 90.0)
            self.assertLess(q42["vmaf"], 85.0)

        q_small = quality.compare_quality(d / "small.mp4", ref)
        self.assertTrue(q_small["redimensionne"])
        self.assertEqual(q_small["resolution_testee"], "320x180")
        self.assertEqual(q_small["resolution_reference"], "640x360")
        self.assertGreater(q_small["ssim"], 0.7)

    def test_qc_reference_info_then_threshold_alert(self):
        d = _quality_media()
        ref = d / "ref.mkv"
        # Sans seuil : info seulement
        rep = qc.run_qc(d / "crf42.mp4", reference=ref)
        chk = next(c for c in rep.checks if c["check"] == "qualité perceptuelle")
        self.assertTrue(chk["ok"])
        self.assertEqual(chk["level"], "info")
        self.assertIn("quality", rep.measures)

        # Avec seuil exigeant sur CRF 42 : alerte
        brief = {"ssim_min": 0.99}
        if rep.measures["quality"]["vmaf_disponible"]:
            brief["vmaf_min"] = 95.0
        rep2 = qc.run_qc(d / "crf42.mp4", brief, reference=ref)
        self.assertFalse(next(c for c in rep2.checks if "SSIM" in c["check"])["ok"])
        if rep.measures["quality"]["vmaf_disponible"]:
            self.assertFalse(next(c for c in rep2.checks if "VMAF" in c["check"])["ok"])

        # CLI : --vmaf-min sans --reference → refus (code 2)
        r = _cli(self.home, "qc", str(d / "crf18.mp4"), "--vmaf-min", "85")
        self.assertEqual(r.returncode, 2)


# ---------------------------------------------------------------------------- benchmarks répétés & régressions
class TestBenchmarksP4(SandboxCase):
    def test_summarize_samples_and_instability_flag(self):
        s = bench.summarize_samples([1.0, 2.0, 3.0, 4.0, 10.0])
        self.assertEqual(s["n"], 5)
        self.assertEqual(s["mediane"], 3.0)
        self.assertEqual(s["moyenne"], 4.0)
        self.assertAlmostEqual(s["ecart_type"], 3.536, places=2)
        self.assertTrue(s["instable"])
        stable = bench.summarize_samples([2.0, 2.04, 2.01])
        self.assertFalse(stable["instable"])
        with self.assertRaises(ValueError):
            bench.summarize_samples([])

    def test_run_repeated_with_warmup(self):
        vals = iter([9.9, 2.0, 3.0, 2.2])  # 9.9 doit être écarté par warmup
        calls = []

        def fake():
            v = next(vals)
            calls.append(v)
            return {"rc": 0, "seconds": v, "max_rss_mb": 100.0 + v}

        res = bench.run_repeated(fake, repetitions=3, warmup=True)
        self.assertEqual(calls, [9.9, 2.0, 3.0, 2.2])
        self.assertEqual(res["seconds"], 2.2)
        self.assertEqual(res["essais_s"], [2.0, 3.0, 2.2])
        self.assertEqual(res["stats"]["n"], 3)
        self.assertAlmostEqual(res["max_rss_mb"], 102.2, places=1)

    def test_compare_benchmarks_speed_and_vmaf_regressions(self):
        before = {"date": "2026-12-08", "results": {
            "ffmpeg_encode_1080p30_h264": {"seconds": 10.0},
            "qc": {"seconds": 2.0},
            "perceptual_quality": {"profiles": {"crf_23": {"vmaf": 96.0}}},
        }}
        ok_after = {"date": "2026-12-09", "results": {
            "ffmpeg_encode_1080p30_h264": {"seconds": 10.8},
            "qc": {"seconds": 1.9},
            "perceptual_quality": {"profiles": {"crf_23": {"vmaf": 95.5}}},
        }}
        bad_after = {"date": "2026-12-09", "results": {
            "ffmpeg_encode_1080p30_h264": {"seconds": 12.5},  # +25 %
            "qc": {"seconds": 2.0},
            "perceptual_quality": {"profiles": {"crf_23": {"vmaf": 92.0}}},  # -4.0 pts
        }}
        self.assertTrue(bench.compare_benchmarks(before, ok_after)["ok"])
        rep = bench.compare_benchmarks(before, bad_after)
        self.assertFalse(rep["ok"])
        self.assertEqual(len(rep["regressions"]), 2)

        f1, f2 = self.tmp / "b1.json", self.tmp / "b2.json"
        f1.write_text(json.dumps(before), encoding="utf-8")
        f2.write_text(json.dumps(bad_after), encoding="utf-8")
        r = _cli(self.home, "benchmark", "--comparer", str(f1), str(f2))
        self.assertEqual(r.returncode, 1)

    @needs_ffmpeg
    def test_benchmark_quality_monotonic(self):
        q = bench.benchmark_quality(self.tmp, seconds=2, size="320x180", fps=24)
        p23, p35 = q["profiles"]["crf_23"], q["profiles"]["crf_35"]
        self.assertGreater(p23["ssim"], p35["ssim"])
        self.assertGreater(p23["size_kb"], p35["size_kb"])
        if p23["vmaf_disponible"]:
            self.assertGreater(p23["vmaf"], p35["vmaf"])


# ---------------------------------------------------------------------------- supervision des coûts & coût par vidéo
class TestCostSupervision(SandboxCase):
    def test_alert_threshold_project_cap_and_reconciliation(self):
        with Memory(Paths(self.home)) as mem:
            mem.set_budget(10.0, "EUR")
            mem.set_alert_threshold(75.0)
            mem.set_project_budget("film-a", 5.0)
            eid = mem.add_expense("ComfyUI", 4.0, "EUR", source="video-kit generer (estimation)",
                                  projet="film-a", detail="estimation déclarée avant l'appel (prompt p1)")
            mem.add_expense("HeyGen", 4.0, "EUR", source="facture #1", projet="autre")
            st = mem.budget_status()
            self.assertEqual(st["pourcentage_utilise"], 80.0)
            self.assertTrue(st["alerte_seuil"])
            self.assertFalse(st["depasse"])
            self.assertEqual(st["estimations_non_reconciliees"], 1)

            # Le planificateur relaie l'alerte de seuil
            p = planner.make_plan("Fais une vidéo animée HyperFrames", budget=st, check_machine=False)
            self.assertIn("seuil d'alerte", planner.render_plan(p))

            # Plafond projet
            ps = mem.project_budget_status("film-a")
            self.assertTrue(ps["alerte_seuil"])
            self.assertFalse(ps["depasse"])

            # Réconciliation : l'estimation initiale est conservée dans montant_estime
            rec = mem.reconcile_expense(eid, 3.25, source="facture #2", note="ajusté")
            self.assertEqual(rec["montant"], 3.25)
            self.assertEqual(rec["montant_estime"], 4.0)
            self.assertIsNotNone(rec["reconcilie_le"])
            self.assertFalse(costs.is_estimate_expense(rec))
            # Seconde réconciliation : montant_estime reste l'estimation initiale (4.0)
            rec2 = mem.reconcile_expense(eid, 3.50, source="avoir #3")
            self.assertEqual(rec2["montant_estime"], 4.0)
            self.assertEqual(mem.budget_status()["estimations_non_reconciliees"], 0)

            # Rapport de supervision
            rep = costs.supervision_report(mem)
            self.assertEqual(rep["depenses_confirmees"], 2)
            self.assertEqual(rep["estimations_non_reconciliees"], 0)
            self.assertEqual(rep["par_fournisseur"]["ComfyUI"]["EUR"], 3.5)

    def test_video_cost_deduplicates_provenance_and_computes_per_minute(self):
        film = self.tmp / "mon-film"
        (film / "rendus" / "v001").mkdir(parents=True)
        (film / "rendus" / "v002").mkdir(parents=True)
        (film / "generations" / "s1").mkdir(parents=True)
        (film / "generations" / "s2").mkdir(parents=True)
        (film / "brief.json").write_text(json.dumps({"titre": "Docu IA"}), encoding="utf-8")
        (film / "rendus/v001/rendu.json").write_text(
            json.dumps({"version": 1, "duree_s": 55.0, "temps_calcul_s": 12.5, "fichiers": {"video": "v1.mp4"}}),
            encoding="utf-8")
        (film / "rendus/v002/rendu.json").write_text(
            json.dumps({"version": 2, "duree_s": 60.0, "temps_calcul_s": 8.5, "fichiers": {"video": "v2.mp4"}}),
            encoding="utf-8")
        (film / "generations/s1/a.png.provenance.json").write_text(
            json.dumps({"outil": "ComfyUI", "prompt_id": "p-111", "cout_estime": 0.40, "duree_s": 4.0}),
            encoding="utf-8")
        (film / "generations/s2/b.png.provenance.json").write_text(
            json.dumps({"outil": "ComfyUI", "prompt_id": "p-222", "cout_estime": 0.60, "duree_s": 5.0}),
            encoding="utf-8")
        with Memory(Paths(self.home)) as mem:
            # p-111 déjà noté dans SQLite : ne doit PAS être compté deux fois
            mem.add_expense("ComfyUI", 0.40, "EUR", source="video-kit realiser generer (estimation)",
                            projet=str(film.resolve()), detail="estimation (prompt p-111)")
            mem.add_expense("ElevenLabs", 2.00, "EUR", source="facture", projet=str(film.resolve()))
            vc = costs.video_cost(film, mem)
        self.assertAlmostEqual(vc["couts_monetaires"]["EUR"], 3.0, places=3)
        self.assertEqual(vc["iterations_rendu"], 2)
        self.assertEqual(vc["duree_finale_s"], 60.0)
        self.assertAlmostEqual(vc["cout_par_minute_video"]["EUR"], 3.0, places=3)
        self.assertAlmostEqual(vc["temps_calcul_local_s"], 30.0, places=2)  # 12.5 + 8.5 + 4.0 + 5.0
        self.assertEqual(vc["estimations_non_reconciliees"], 2)

    def test_csv_export_neutralizes_formulas_and_cli_flows(self):
        with Memory(Paths(self.home)) as mem:
            mem.set_budget(20.0, "EUR")
            eid = mem.add_expense("=CMD|calc", 1.25, "EUR", source="estimation", detail="+HYPERLINK(x)")
        csv_path = self.tmp / "exp.csv"
        r = _cli(self.home, "budget", "--csv", str(csv_path))
        self.assertEqual(r.returncode, 0, r.stderr)
        with csv_path.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["fournisseur"].startswith("'="))
        self.assertTrue(rows[0]["detail"].startswith("'+"))

        r2 = _cli(self.home, "budget", "--corriger", str(eid), "--montant", "1.10", "--source", "facture")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("1.25 → 1.1", r2.stdout)
        r3 = _cli(self.home, "budget", "--rapport", "--json")
        self.assertEqual(r3.returncode, 0)
        self.assertEqual(json.loads(r3.stdout)["totaux_par_devise"]["EUR"], 1.1)


# ---------------------------------------------------------------------------- SBOM CycloneDX 1.5
class TestSBOM(SandboxCase):
    def test_generate_and_verify_complet_and_minimal(self):
        doc = sbom.generate_sbom("complet")
        self.assertEqual(doc["bomFormat"], "CycloneDX")
        self.assertEqual(doc["specVersion"], "1.5")
        audit = sbom.verify_sbom(doc)
        self.assertTrue(audit["ok"], audit["erreurs"])
        self.assertGreaterEqual(audit["resume"]["total_composants"], 90)
        self.assertGreaterEqual(audit["resume"]["avec_sha256"], 70)
        self.assertEqual(audit["resume"]["licences_manquantes"], [])
        self.assertIn("@remotion/cli", audit["resume"]["licences_attention"])

        doc_min = sbom.generate_sbom("minimal")
        audit_min = sbom.verify_sbom(doc_min)
        self.assertTrue(audit_min["ok"], audit_min["erreurs"])
        self.assertLess(audit_min["resume"]["total_composants"], 20)

        # verify_sbom continue de signaler toute licence manquante injectée
        bad_lic = json.loads(json.dumps(doc_min))
        bad_lic["components"].append({
            "bom-ref": "skill:non-licencie", "type": "library", "name": "non-licencie", "version": "1.0",
            "purl": "pkg:generic/non-licencie@1.0",
            "properties": [{"name": "video-kit:license_status", "value": "manquante"}],
        })
        self.assertIn("non-licencie", sbom.verify_sbom(bad_lic)["resume"]["licences_manquantes"])

    def test_verify_sbom_detects_corruption(self):
        doc = sbom.generate_sbom("minimal")
        # 1. Version flottante
        bad1 = json.loads(json.dumps(doc))
        bad1["components"][0]["version"] = "latest"
        self.assertFalse(sbom.verify_sbom(bad1)["ok"])
        # 2. SHA-256 invalide
        bad2 = json.loads(json.dumps(doc))
        hashed_comp = next(c for c in bad2["components"] if c.get("hashes"))
        hashed_comp["hashes"][0]["content"] = "not-a-sha"
        self.assertFalse(sbom.verify_sbom(bad2)["ok"])
        # 3. bom-ref en double
        bad3 = json.loads(json.dumps(doc))
        bad3["components"].append(dict(bad3["components"][0]))
        self.assertFalse(sbom.verify_sbom(bad3)["ok"])
        # 4. Dépendance orpheline
        bad4 = json.loads(json.dumps(doc))
        bad4["dependencies"][0]["dependsOn"].append("comp:fantome")
        self.assertFalse(sbom.verify_sbom(bad4)["ok"])

    def test_sbom_cli_output_and_strict(self):
        out = self.tmp / "kit.cdx.json"
        r = _cli(self.home, "sbom", "--profil", "minimal", "--sortie", str(out), "--verifier")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(out.is_file())
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["bomFormat"], "CycloneDX")
        r_strict = _cli(self.home, "sbom", "--profil", "minimal", "--verifier", "--strict")
        self.assertEqual(r_strict.returncode, 1)


# ---------------------------------------------------------------------------- packaging PEP 517 & Homebrew
class TestPackaging(SandboxCase):
    def test_wheel_record_integrity_and_standalone_execution(self):
        res = packaging_tool.build_local_wheel(self.tmp / "dist")
        whl = Path(res["wheel"])
        self.assertTrue(whl.is_file())
        with zipfile.ZipFile(whl) as zf:
            names = set(zf.namelist())
            rec_name = next(n for n in names if n.endswith(".dist-info/RECORD"))
            ep_name = next(n for n in names if n.endswith(".dist-info/entry_points.txt"))
            self.assertIn("video-kit = video_kit.cli:main", zf.read(ep_name).decode("utf-8"))
            self.assertIn("video_kit/_kit_data/manifests/components.json", names)
            self.assertIn("video_kit/_kit_data/skills/watch-video/SKILL.md", names)
            for line in zf.read(rec_name).decode("utf-8").splitlines():
                arc, hspec, sz = line.split(",")
                if arc == rec_name:
                    continue
                data = zf.read(arc)
                self.assertEqual(int(sz), len(data))
                want = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
                self.assertEqual(hspec, f"sha256={want}")
            # Extraction isolée et exécution HORS du dépôt git (cwd=/tmp, PYTHONPATH=site-packages)
            site = self.tmp / "site"
            zf.extractall(site)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIDEO_KIT_ROOT")}
        env["PYTHONPATH"] = str(site)
        env["VIDEO_KIT_HOME"] = str(self.home)
        for cmd in (["--version"], ["registry"], ["sbom", "--verifier", "--profil", "minimal"]):
            r = subprocess.run([sys.executable, "-m", "video_kit", *cmd], capture_output=True, text=True,
                               env=env, cwd=str(self.tmp), encoding="utf-8")
            self.assertEqual(r.returncode, 0, f"{cmd}: {r.stdout}\n{r.stderr}")

    def test_homebrew_formula_generation_and_validation(self):
        sha = "a" * 64
        rb = packaging_tool.render_homebrew_formula("https://github.com/imraninho366/kit-montage-video/archive/v2.4.0.tar.gz", sha)
        self.assertIn("class VideoKit < Formula", rb)
        self.assertIn(sha, rb)
        self.assertIn("VIDEO_KIT_ROOT", rb)
        with self.assertRaises(ValueError):
            packaging_tool.render_homebrew_formula("http://example.com/a.tar.gz", sha)
        with self.assertRaises(ValueError):
            packaging_tool.render_homebrew_formula("https://example.com/a.tar.gz", "bad")


# ---------------------------------------------------------------------------- rythme audio watch-video
@needs_ffmpeg
class TestWatchVideoRhythm(SandboxCase):
    SCRIPT = KIT / "skills/watch-video/scripts/watch_video.py"

    def _make_click_video(self, name: str, bpm: float, dur: float = 8.0) -> Path:
        period = 60.0 / bpm
        dst = self.tmp / f"{name}.mp4"
        # Impulsion courte (30 ms) répétée exactement toutes les `period` s
        expr = f"0.8*sin(2*PI*1000*t)*lt(mod(t,{period:.6f}),0.03)"
        ffmpeg("-f", "lavfi", "-i", f"color=c=0x222222:s=320x180:r=25:d={dur}",
               "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={dur}",
               "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dst))
        return dst

    def test_detects_known_bpm_and_rejects_flat_tone(self):
        sys.path.insert(0, str(self.SCRIPT.parent))
        try:
            import watch_video as wv
            v120 = self._make_click_video("beat120", 120.0)
            v90 = self._make_click_video("beat90", 90.0)
            flat = self.tmp / "flat.mp4"
            ffmpeg("-f", "lavfi", "-i", "color=c=0x222222:s=320x180:r=25:d=6",
                   "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
                   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(flat))

            r120 = wv.rythme_audio(v120)
            self.assertIsNotNone(r120["bpm_estime"])
            self.assertAlmostEqual(r120["bpm_estime"], 120.0, delta=2.0)
            self.assertGreaterEqual(r120["regularite"], 0.5)

            r90 = wv.rythme_audio(v90)
            self.assertIsNotNone(r90["bpm_estime"])
            self.assertAlmostEqual(r90["bpm_estime"], 90.0, delta=2.0)
            self.assertGreaterEqual(r90["regularite"], 0.5)

            v140 = self._make_click_video("beat140", 140.0)
            r140 = wv.rythme_audio(v140)
            self.assertIsNotNone(r140["bpm_estime"])
            self.assertAlmostEqual(r140["bpm_estime"], 140.0, delta=2.0)
            self.assertGreaterEqual(r140["regularite"], 0.5)

            # Temps forts/faibles alternés à 120 BPM (accent tous les 2 temps : sans préférence pour la période
            # fondamentale, l'autocorrélation maximale tomberait sur l'octave inférieure à 60 BPM)
            accented = self.tmp / "accent120.mp4"
            expr = ("(0.9*lt(mod(t,1.0),0.03)+0.15*lt(mod(t+0.5,1.0),0.03))*sin(2*PI*1000*t)")
            ffmpeg("-f", "lavfi", "-i", "color=c=0x222222:s=320x180:r=25:d=8",
                   "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d=8",
                   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                   str(accented))
            r_acc = wv.rythme_audio(accented)
            self.assertIsNotNone(r_acc["bpm_estime"])
            self.assertAlmostEqual(r_acc["bpm_estime"], 120.0, delta=2.0)

            rflat = wv.rythme_audio(flat)
            self.assertIsNone(rflat["bpm_estime"])

            # Bout en bout via watch_video.py
            out = self.tmp / "watch-out"
            r = subprocess.run([sys.executable, str(self.SCRIPT), str(v120), "--out", str(out), "--no-transcript"],
                               capture_output=True, text=True, env=os.environ.copy(), encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(m["rythme_audio"]["bpm_estime"], 120.0, delta=2.0)
        finally:
            if str(self.SCRIPT.parent) in sys.path:
                sys.path.remove(str(self.SCRIPT.parent))


if __name__ == "__main__":
    unittest.main()
