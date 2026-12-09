"""Tests P8 — Professional Studio : Workspace, Studio loopback+CSRF+Range, MCP/Agents, Validation Imran."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from video_kit import agents, colors, dashboard, mcp_server, studio, validation, workspace  # noqa: E402
from video_kit.core import Paths, trusted_which  # noqa: E402
from video_kit.project import Project  # noqa: E402


def _make_sample_video(path: Path) -> None:
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("ffmpeg requis")
    proc = subprocess.run([
        ffmpeg, "-y", "-v", "error",
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:d=1.5",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=1.5",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ], capture_output=True, text=True, timeout=60, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-250:])


class TestP8Workspace(unittest.TestCase):
    def test_client_lifecycle_blocks_auto_resolve_and_missing_rights(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vk-p8-ws-") as td:
            d = Path(td)
            paths = Paths(home=d / "home")
            proj_dir = d / "projet"
            proj = Project.create(proj_dir, "Campagne P8")
            rush = d / "rush.mp4"
            _make_sample_video(rush)
            proj.import_media(rush)

            workspace.register_client("acme", "Atelier Acme", contact="imran@example.local", paths=paths)
            workspace.attach_project(proj_dir, "acme", objectif="Spot 30s", livraison_prevue="2026-12-20", paths=paths)

            v1 = proj_dir / "gold" / "render_v1.mp4"
            v1.parent.mkdir(parents=True, exist_ok=True)
            v1.write_bytes(rush.read_bytes())

            workspace.register_version(proj_dir, v1, label="v001", qc_report={"statut_global": "PASS"})
            c = workspace.add_comment(proj_dir, "v001", "Client", "Couper 1s au début", timestamp_s=1.2, scene="s1")
            self.assertEqual(c["statut"], "ouvert")

            # Nouveau rendu v002 : le commentaire passe 'a_verifier', JAMAIS 'resolu'
            v2 = proj_dir / "gold" / "render_v2.mp4"
            v2.write_bytes(rush.read_bytes())
            reg2 = workspace.register_version(proj_dir, v2, label="v002", qc_report={"statut_global": "PASS"})
            self.assertEqual(reg2["commentaires_passes_a_verifier"], 1)

            # Approbation bloquée tant que commentaire non résolu humainement (même sans droits commerciaux exigés)
            with self.assertRaises(ValueError):
                workspace.approve_version(proj_dir, "v002", "Imran", commercial_delivery=False)

            # Résolution humaine OK, mais approbation commerciale encore bloquée sans droits médias
            workspace.resolve_comment(proj_dir, c["comment_id"], "Imran", "Vérifié à l'image")
            with self.assertRaises(ValueError):
                workspace.approve_version(proj_dir, "v002", "Imran", commercial_delivery=True)

            workspace.set_asset_rights(proj_dir, "m001", "Propriété client", autorise_commercial=True)
            app = workspace.approve_version(proj_dir, "v002", "Imran", commercial_delivery=True)
            self.assertEqual(app["approuve_par"], "Imran")

            deliv = workspace.create_delivery_bundle(proj_dir, "v002")
            self.assertTrue(Path(deliv["manifest"]).exists())
            self.assertEqual(workspace.workspace_summary(proj_dir)["commentaires_ouverts"], 0)


class TestP8StudioLoopback(unittest.TestCase):
    def test_studio_csrf_host_range_and_actions(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vk-p8-st-") as td:
            d = Path(td)
            paths = Paths(home=d / "home")
            proj_dir = d / "projet"
            proj = Project.create(proj_dir, "Studio Test")
            rush = d / "clip.mp4"
            _make_sample_video(rush)
            proj.import_media(rush)
            media_abs = str((proj_dir / proj.load().data["medias"][0]["chemin"]).resolve())

            srv, url = studio.start_studio(port=0, open_browser=False, paths=paths, extra_roots=(proj_dir,))
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                # 1. GET / contient le jeton CSRF
                with urllib.request.urlopen(url, timeout=5) as r_home:
                    html_page = r_home.read().decode("utf-8")
                self.assertIn(srv.token, html_page)

                # 2. GET /api/state retourne le projet enregistré
                with urllib.request.urlopen(url + "api/state", timeout=5) as r_st:
                    state = json.loads(r_st.read().decode("utf-8"))
                self.assertEqual(len(state["projets"]), 1)

                # 3. POST /api/plan sans token -> 403
                req_no_tok = urllib.request.Request(
                    url + "api/plan",
                    data=json.dumps({"intent": "couper les silences"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_no_tok, timeout=5)
                ctx.exception.close()
                self.assertEqual(ctx.exception.code, 403)

                # 4. Mauvais Host -> 403
                req_bad_host = urllib.request.Request(url + "api/state", headers={"Host": "evil.example:8080"})
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    urllib.request.urlopen(req_bad_host, timeout=5)
                ctx2.exception.close()
                self.assertEqual(ctx2.exception.code, 403)

                # 5. Path traversal sur /api/media -> 403
                trav_url = url + "api/media?path=" + urllib.parse.quote("/etc/hosts")
                with self.assertRaises(urllib.error.HTTPError) as ctx3:
                    urllib.request.urlopen(trav_url, timeout=5)
                ctx3.exception.close()
                self.assertEqual(ctx3.exception.code, 403)

                # 6. Media autorisé + Range -> 206 Partial Content
                rng_req = urllib.request.Request(
                    url + "api/media?path=" + urllib.parse.quote(media_abs),
                    headers={"Range": "bytes=0-63"},
                )
                with urllib.request.urlopen(rng_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 206)
                    self.assertEqual(len(resp.read()), 64)

                # 7. POST /api/plan et /api/actions/silences avec bon token -> 200
                req_ok = urllib.request.Request(
                    url + "api/plan",
                    data=json.dumps({"intent": "supprimer les originaux"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Video-Kit-Token": srv.token},
                    method="POST",
                )
                with urllib.request.urlopen(req_ok, timeout=5) as r_ok:
                    plan_resp = json.loads(r_ok.read().decode("utf-8"))
                self.assertEqual(plan_resp["decision_fiabilite"]["decision"], "DECLINE")

                req_sil = urllib.request.Request(
                    url + "api/actions/silences",
                    data=json.dumps({"project": str(proj_dir), "media": media_abs}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Video-Kit-Token": srv.token},
                    method="POST",
                )
                with urllib.request.urlopen(req_sil, timeout=15) as r_sil:
                    sil_resp = json.loads(r_sil.read().decode("utf-8"))
                self.assertTrue(Path(sil_resp["timeline"]).exists())
            finally:
                srv.shutdown()
                srv.server_close()

        # Tableau P5 reste 100% sans JS
        dash_src = (ROOT / "tools" / "video_kit" / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("default-src 'none'", dash_src)
        self.assertNotIn("<script", dash_src.lower())

    def test_studio_wcag_aa_undo_redo_and_full_routes(self) -> None:
        # 1. Audit mathématique WCAG AA des deux thèmes dark et light sur le CSS généré
        html_src = studio._render_studio_html("tok-test")
        for theme, pal in studio.STUDIO_THEME_PALETTES.items():
            for hex_v in pal.values():
                self.assertIn(hex_v, html_src)
            for fg_k, bg_k in (("fg", "bg"), ("fg", "surface"), ("muted", "surface"), ("btn_fg", "accent"), ("ok", "surface"), ("err", "surface")):
                r = colors.contrast_ratio(colors.hex_to_rgb(pal[fg_k]), colors.hex_to_rgb(pal[bg_k]))
                self.assertGreaterEqual(r, 4.5, f"{theme} {fg_k}/{bg_k}={r:.2f}")

        # 2. Cycle create -> import -> proxy -> clean-audio -> enhance-preview -> qc -> undo/redo
        with tempfile.TemporaryDirectory(prefix="vk-p8-full-") as td:
            d = Path(td)
            paths = Paths(home=d / "home")
            rush = d / "sample.mp4"
            _make_sample_video(rush)
            proj_dir = d / "nouveau_projet"

            srv, url = studio.start_studio(port=0, open_browser=False, paths=paths, extra_roots=(d,))
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                def _post(ep, payload):
                    req = urllib.request.Request(
                        url + ep,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json", "X-Video-Kit-Token": srv.token},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                # Création hors racines autorisées refusée (403)
                req_bad = urllib.request.Request(
                    url + "api/projects/create",
                    data=json.dumps({"dossier": "/tmp/hors-racine-vk", "nom": "Hack"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Video-Kit-Token": srv.token},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
                    urllib.request.urlopen(req_bad, timeout=5)
                ctx_bad.exception.close()
                self.assertEqual(ctx_bad.exception.code, 403)

                # Création et import dans racine autorisée
                _post("api/projects/create", {"dossier": str(proj_dir), "nom": "Studio Full"})
                imp = _post("api/projects/import", {"project": str(proj_dir), "source": str(rush)})
                media_abs = str((proj_dir / imp["chemin"]).resolve())

                # Accès /api/workspace avec projet hors périmètre -> 403
                with self.assertRaises(urllib.error.HTTPError) as ctx_ws:
                    urllib.request.urlopen(url + "api/workspace?project=" + urllib.parse.quote("/tmp/autre"), timeout=5)
                ctx_ws.exception.close()
                self.assertEqual(ctx_ws.exception.code, 403)

                prx = _post("api/actions/proxy", {"project": str(proj_dir), "media": media_abs})
                self.assertTrue(Path(prx["proxy"]).is_file())
                cln = _post("api/actions/clean-audio", {"project": str(proj_dir), "media": media_abs})
                self.assertTrue(Path(cln["sortie"]).is_file())
                enh = _post("api/actions/enhance-preview", {"project": str(proj_dir), "media": media_abs, "extrait_s": 1.0})
                self.assertTrue(Path(enh["sortie"]).is_file())
                qcr = _post("api/actions/qc", {"media": media_abs, "preset": "youtube"})
                self.assertIn("verdict", qcr)

                _post("api/actions/silences", {"project": str(proj_dir), "media": media_abs})
                tl_files = list((proj_dir / "silver").glob("*.timeline.json"))
                self.assertEqual(len(tl_files), 1)
                undo_r = _post("api/workspace/undo", {"project": str(proj_dir)})
                self.assertEqual(undo_r["redo_disponibles"], 1)
                self.assertEqual(list((proj_dir / "silver").glob("*.timeline.json")), [])
                redo_r = _post("api/workspace/redo", {"project": str(proj_dir)})
                self.assertEqual(len(list((proj_dir / "silver").glob("*.timeline.json"))), 1)
            finally:
                srv.shutdown()
                srv.server_close()


class TestP8MCPAndAgents(unittest.TestCase):
    def test_mcp_narrow_tools_and_multiagent_parity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vk-p8-mcp-") as td:
            paths = Paths(home=Path(td) / "home")
            init_r = mcp_server.handle_rpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"}, paths=paths)
            self.assertEqual(init_r["result"]["serverInfo"]["name"], "video-agent-os-mcp")

            tools_r = mcp_server.handle_rpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, paths=paths)
            names = [t["name"] for t in tools_r["result"]["tools"]]
            self.assertEqual(len(names), 7)
            self.assertNotIn("run_shell", names)

            # stdio loop test
            inp = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "compliance_audit", "arguments": {}}}) + "\n")
            out = io.StringIO()
            mcp_server.serve_stdio(stdin=inp, stdout=out, paths=paths)
            resp = json.loads(out.getvalue().strip())
            self.assertEqual(resp["id"], 9)
            self.assertFalse(resp["result"]["isError"])

            mcp_block = mcp_server.call_tool("plan_mission", {"intent": "supprimer les originaux"}, paths=paths)
            mcp_block_data = json.loads(mcp_block["content"][0]["text"])
            self.assertTrue(mcp_block_data["bloque"])
            self.assertIsNone(mcp_block_data["plan"])

            # Outil MCP run_qc_check sur média réel
            vid = Path(td) / "qc_mcp.mp4"
            _make_sample_video(vid)
            qc_res = mcp_server.call_tool("run_qc_check", {"file_path": str(vid), "brief": "youtube"}, paths=paths)
            self.assertFalse(qc_res["isError"])
            self.assertIn("verdict", json.loads(qc_res["content"][0]["text"]))

            parity = agents.run_multiagent_parity_harness(paths=paths)
            self.assertEqual(parity["reussis"], parity["total"])
            # Adaptation réversible Codex + OpenCode
            exp_dir = Path(td) / "adapters"
            f_codex = agents.export_codex_adapter(exp_dir)
            f_open = agents.export_opencode_adapter(exp_dir)
            self.assertTrue(Path(f_codex[0]).exists())
            self.assertTrue(Path(f_open[0]).exists())


class TestP8ValidationAndScorecard(unittest.TestCase):
    def test_imran_session_preferences_and_honest_scorecard(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vk-p8-val-") as td:
            paths = Paths(home=Path(td) / "home")
            sess = validation.init_session("pilote-01", paths=paths)
            self.assertEqual(sess["statut_validation_humaine"], "NOT_TESTED")

            sc_before = validation.compute_scorecard(paths=paths)
            self.assertEqual(sc_before["validation_imran"]["statut_global"], "NOT_TESTED")
            self.assertEqual(sc_before["axes"]["productivite"]["statut"], "NOT_TESTED")

            validation.record_benchmark_run("pilote-01", "silences+sous-titres", "manuel", 60, 0, 120, 400, 30, 90, manipulations_count=40, paths=paths)
            validation.record_benchmark_run("pilote-01", "silences+sous-titres", "assiste", 20, 15, 110, 60, 20, 25, manipulations_count=10, paths=paths)
            cmp_r = validation.compare_manual_vs_assisted("pilote-01", paths=paths)
            self.assertTrue(cmp_r["comparable"])
            self.assertGreater(cmp_r["gain_temps_total_pct"], 50.0)
            self.assertEqual(cmp_r["reduction_manipulations_pct"], 75.0)

            ux = validation.record_ux_feedback(
                "pilote-01", "couper silences",
                {"utilite": 5, "utilisabilite": 4, "comprehension": 5, "appetence": 5, "confiance": 5},
                citation="Beaucoup plus direct", preference_a_memoriser="Garder -14 LUFS par défaut", paths=paths,
            )
            pid = ux["preference_id"]
            self.assertEqual(len(validation.manage_preference("lister", paths=paths)["preferences"]), 1)
            validation.manage_preference("modifier", pref_id=pid, new_content="Garder -16 LUFS podcasts", paths=paths)
            validation.manage_preference("desactiver", pref_id=pid, paths=paths)
            validation.manage_preference("supprimer", pref_id=pid, paths=paths)
            self.assertEqual(len(validation.manage_preference("lister", paths=paths)["preferences"]), 0)


if __name__ == "__main__":
    unittest.main()
