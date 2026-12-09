"""Contrôle qualité, watch-video et a-publier sur médias synthétiques."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import KIT, SandboxCase, media_dir, needs_ffmpeg

from video_kit import installer, qc
from video_kit.core import Paths


def checks(rep):
    return {c["check"]: c for c in rep.checks}


@needs_ffmpeg
class TestQC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = media_dir()

    def test_good_export_passes_shorts_brief(self):
        rep = qc.run_qc(self.d / "good.mp4", {"preset": "shorts"})
        self.assertEqual(rep.exit_code, 0, rep.to_text())
        self.assertAlmostEqual(rep.measures["integrated_lufs"], -14, delta=1)

    def test_black_video_is_critical(self):
        rep = qc.run_qc(self.d / "black.mp4")
        self.assertEqual(rep.exit_code, 2)
        self.assertFalse(checks(rep)["écran noir"]["ok"])

    def test_dark_title_is_not_black(self):
        rep = qc.run_qc(self.d / "dark_title.mp4")
        self.assertTrue(checks(rep)["écran noir"]["ok"], rep.to_text())

    def test_clipping_is_critical(self):
        rep = qc.run_qc(self.d / "clipped.mp4")
        self.assertFalse(checks(rep)["saturation (crête vraie)"]["ok"])
        self.assertEqual(rep.exit_code, 2)

    def test_missing_audio_critical_only_when_required(self):
        self.assertEqual(qc.run_qc(self.d / "noaudio.mp4").exit_code, 1)
        self.assertEqual(qc.run_qc(self.d / "noaudio.mp4", {"require_audio": True}).exit_code, 2)

    def test_wrong_format_for_brief(self):
        rep = qc.run_qc(self.d / "noaudio.mp4", {"width": 1080, "height": 1920, "fps": 30})
        c = checks(rep)
        self.assertFalse(c["résolution"]["ok"])
        self.assertFalse(c["cadence"]["ok"])

    def test_av_duration_mismatch(self):
        rep = qc.run_qc(self.d / "short_audio.mp4")
        self.assertFalse(checks(rep)["pistes audio/vidéo de même durée"]["ok"])
        self.assertEqual(rep.exit_code, 2)

    def test_truncated_file_is_critical(self):
        self.assertEqual(qc.run_qc(self.d / "truncated.mp4").exit_code, 2)

    def test_duration_brief(self):
        self.assertEqual(qc.run_qc(self.d / "good.mp4", {"duration": 6}).exit_code, 0)
        self.assertEqual(qc.run_qc(self.d / "good.mp4", {"duration": 30}).exit_code, 2)

    def test_subtitles(self):
        srt = self.d / "t.srt"
        srt.write_text("1\n00:00:01,000 --> 00:00:02,500\nBonjour\n\n"
                       "2\n00:00:04,000 --> 00:00:09,000\nCette réplique dépasse la fin et elle est bien trop longue\n",
                       encoding="utf-8")
        rep = qc.run_qc(self.d / "good.mp4", srt=srt)
        c = checks(rep)
        self.assertFalse(c["sous-titres : dans la durée de la vidéo"]["ok"])
        self.assertFalse(c["sous-titres : longueur des lignes"]["ok"])
        self.assertEqual(rep.exit_code, 2)

    def test_cli_exit_code_and_json(self):
        env = {**os.environ, "PYTHONPATH": str(KIT / "tools")}
        r = subprocess.run([sys.executable, "-m", "video_kit", "qc", str(self.d / "black.mp4"), "--json"],
                           capture_output=True, text=True, env=env, encoding="utf-8")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(json.loads(r.stdout)["exit_code"], 2)


@needs_ffmpeg
class TestWatchVideo(SandboxCase):
    SCRIPT = KIT / "skills/watch-video/scripts/watch_video.py"

    def _run(self, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), *args], capture_output=True, text=True,
                              env=os.environ.copy(), encoding="utf-8")

    def test_scene_detection_matches_ground_truth_and_caches(self):
        src = media_dir() / "cuts.mp4"
        before = src.stat().st_mtime, src.stat().st_size
        out = self.tmp / "w1"
        r = self._run(str(src), "--out", str(out), "--no-transcript")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["plans_debuts_s"], [2.0, 5.0])
        self.assertEqual(m["mesures_objectives"]["nombre_de_plans"], 3)
        self.assertEqual(len(m["images_corps"]), 3)
        for img in m["images_corps"] + m["hook"]["planches"]:
            self.assertTrue(Path(img["fichier"]).exists())
        self.assertEqual((src.stat().st_mtime, src.stat().st_size), before, "source jamais modifiée")
        r2 = self._run(str(src), "--out", str(self.tmp / "w2"), "--no-transcript")
        self.assertIn("plans", json.loads((self.tmp / "w2/manifest.json").read_text(encoding="utf-8"))["cache_utilise"])
        cache = self.home / ".claude/video-kit/cache/watch"
        self.assertFalse([p for p in cache.rglob("*") if p.suffix in (".jpg", ".mp4", ".wav")],
                         "aucune image ni vidéo dans le cache")

    def test_default_workdir_is_unique(self):
        src = media_dir() / "cuts.mp4"
        dirs = set()
        for _ in range(2):
            r = self._run(str(src), "--no-transcript")
            self.assertEqual(r.returncode, 0, r.stderr)
            d = r.stdout.split("Dossier : ")[1].splitlines()[0].strip()
            dirs.add(d)
            self.assertIn("watch-video-", d)
        self.assertEqual(len(dirs), 2)
        for d in dirs:
            subprocess.run(["rm", "-rf", d])

    def test_max_images_cap(self):
        out = self.tmp / "w"
        self._run(str(media_dir() / "cuts.mp4"), "--out", str(out), "--no-transcript", "--max-images", "2")
        self.assertLessEqual(len(json.loads((out / "manifest.json").read_text(encoding="utf-8"))["images_corps"]), 2)


class TestAPublier(SandboxCase):
    SCRIPT = KIT / "skills/a-publier/scripts/a_publier.py"

    def _run(self, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), *args], capture_output=True, text=True,
                              env=os.environ.copy(), encoding="utf-8")

    def test_channel_then_no_overwrite(self):
        r = self._run("chaine", "Ma Chaîne : Test")
        self.assertEqual(r.returncode, 0, r.stderr)
        fiche = self.home / "Downloads/A-PUBLIER/Ma Chaîne - Test/00-CHAINE/0-CREER-LA-CHAINE.md"
        self.assertTrue(fiche.exists())
        fiche.write_text("rempli par l'utilisateur", encoding="utf-8")
        self._run("chaine", "Ma Chaîne : Test")
        self.assertEqual(fiche.read_text(encoding="utf-8"), "rempli par l'utilisateur")

    @needs_ffmpeg
    def test_video_same_file_is_not_deleted(self):
        src = self.tmp / "rendu.mp4"
        src.write_bytes((media_dir() / "good.mp4").read_bytes())
        r = self._run("video", "C", "Titre", "--video", str(src), "--ignorer-qc")
        self.assertEqual(r.returncode, 0, r.stderr)
        placed = next((self.home / "Downloads/A-PUBLIER/C").glob("01-*/1-VIDEO.mp4"))
        # Relancer en désignant le fichier déjà rangé comme source : il ne doit pas disparaître.
        r = self._run("video", "C", "Titre", "--video", str(placed), "--numero", "1", "--ignorer-qc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(placed.exists() and placed.stat().st_size > 0)

    @needs_ffmpeg
    def test_qc_gate_blocks_noncompliant_video(self):
        installer.Installer(installer.Options(only=["skills-core"], open_folder=False), paths=Paths(self.home)).run()
        r = self._run("video", "C", "Noir", "--video", str(media_dir() / "black.mp4"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("NON CONFORME", r.stdout + r.stderr)
        self.assertFalse(list((self.home / "Downloads/A-PUBLIER/C").glob("01-*")) if
                         (self.home / "Downloads/A-PUBLIER/C").exists() else [])
        r = self._run("video", "C", "Bon", "--video", str(media_dir() / "good.mp4"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("CONFORME", r.stdout)


class TestScripts(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "Windows : install.sh est l'installeur macOS/Linux ; Windows passe par install.ps1 (étape -DryRun du CI)")
    def test_install_sh_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", str(KIT / "install.sh")]).returncode, 0)

    @unittest.skipIf(os.name == "nt", "Windows : install.sh est l'installeur macOS/Linux ; Windows passe par install.ps1 (étape -DryRun du CI)")
    def test_install_sh_dry_run_with_legacy_flag(self):
        import tempfile
        home = tempfile.mkdtemp()
        r = subprocess.run([str(KIT / "install.sh"), "--no-extras", "--dry-run"], capture_output=True, text=True,
                           env={**os.environ, "VIDEO_KIT_HOME": home}, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("standard", r.stdout)
        self.assertEqual(os.listdir(home), [])

    def test_shell_scripts_checked_out_with_lf(self):
        # .gitattributes (eol=lf) : un clone Windows ne doit pas convertir en CRLF (bash, SHA-256 des skills).
        for f in ("install.sh", "bin/video-kit", "skills/watch-video/scripts/watch_video.py"):
            self.assertNotIn(b"\r\n", (KIT / f).read_bytes(), f)

    def test_no_fixed_shared_tmp_in_skills_written_by_kit(self):
        for f in (KIT / "skills/watch-video").rglob("*"):
            if f.is_file() and f.suffix in (".md", ".py"):
                self.assertNotIn("/tmp/watch-video", f.read_text(encoding="utf-8"), f)


if __name__ == "__main__":
    unittest.main()
