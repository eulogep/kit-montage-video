"""P9 : animation de personnages (storyboard → voix par réplique → rendu parlé).

Ce que ces tests établissent :
- la construction storyboard → projet Studio est déterministe, valide le storyboard et calcule chapitres et script ;
- une voix par réplique cale la durée de chaque scène (avance + voix + respiration) et la voix off assemblée place
  chaque réplique au début de sa scène ;
- une réplique modifiée après la voix est signalée périmée au lieu d'être rendue désynchronisée ;
- les fichiers audio fournis (voix enregistrée ou générée ailleurs) sont utilisés tels quels, sans réseau ;
- le tableau de bord trouve les projets d'animation et propose la prochaine action ;
- le rendu réel (Chrome + playwright + Studio) n'est testé que si ces outils sont présents (sinon : ignoré, dit).
"""
import array
import json
import os
import shutil
import unittest
import wave
from pathlib import Path

from helpers import SandboxCase, ffmpeg, needs_ffmpeg

from video_kit import animation as AN
from video_kit import dashboard as T
from video_kit.cli import main
from video_kit.core import Paths

SB = {
    "name": "Test Anim",
    "scenes": [
        {"section": "Hook", "speaker": "MINDO", "line": "One two three four five.", "bg": "navy",
         "chars": [{"type": "mindo", "x": 0.5, "action": "talk"}]},
        {"section": "Hook", "speaker": "ON SCREEN", "line": "Read on screen only.", "title": "Big Title", "duration": 3,
         "chars": [{"type": "victor", "x": 0.27, "flip": False}]},
        {"section": "Science", "speaker": "DR. CORTEX", "line": "Six seven eight.",
         "chars": [{"type": "mindo", "x": 0.3}, {"type": "victor", "x": 0.7, "action": "explain"}]},
    ],
}


def _write_sb(root: Path, sb=None):
    (root / "storyboard.json").write_text(json.dumps(sb or SB), encoding="utf-8")


def _tone(path: Path, seconds: float):
    ffmpeg("-f", "lavfi", "-i", f"sine=f=440:r=48000:d={seconds}", "-ac", "1", str(path))


def _samples(path: Path):
    with wave.open(str(path), "rb") as w:
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
        return a, w.getframerate()


class BuildTests(SandboxCase):
    def test_build_is_deterministic_and_maps_speakers(self):
        a = AN.build_project(SB)
        b = AN.build_project(SB)
        self.assertEqual(a, b)
        p = a["project"]
        self.assertEqual(len(p["scenes"]), 3)
        self.assertTrue(p["scenes"][0]["characters"][0]["speaking"])        # Mindo parle en scène 1
        self.assertFalse(p["scenes"][2]["characters"][0]["speaking"])       # Mindo écoute en scène 3
        self.assertTrue(p["scenes"][2]["characters"][1]["speaking"])        # Dr. Cortex (victor) parle
        self.assertEqual(p["scenes"][1]["caption"], "")                     # carte titre : pas de sous-titre
        self.assertTrue(p["scenes"][2]["characters"][1]["flip"])            # personnage à droite tourné vers le centre
        self.assertEqual(p["scenes"][0]["caption"], "One two three four five.")  # sinon : la réplique en sous-titre
        self.assertEqual(a["chapters"].splitlines()[0], "0:00 Hook")
        self.assertIn("[DR. CORTEX] Six seven eight.", a["script"])
        self.assertEqual(p["scenes"][1]["duration"], 3.0)

    def test_qc_context_marks_speech_and_documented_fixed_shots(self):
        root = self.tmp / "anim"
        AN.create(root, "X")
        sb = json.loads(json.dumps(SB))
        sb["scenes"][1]["plan_fixe"] = "carton titre"
        _write_sb(root, sb)
        ctx = AN.qc_context(root)
        d1 = AN.build_project(sb)["project"]["scenes"][0]["duration"]
        self.assertEqual(ctx["plans_fixes"], [{"debut": d1, "fin": d1 + 3.0, "raison": "carton titre"}])
        self.assertEqual([m["raison"] for m in ctx["mouvement_attendu"]],
                         ["scène 1 : MINDO parle", "scène 3 : DR. CORTEX parle"])  # pas la carte ON SCREEN
        self.assertAlmostEqual(ctx["mouvement_attendu"][0]["debut"], 0.3)
        self.assertEqual(AN.qc_context(root, mute=True)["mouvement_attendu"], [], "rendu muet : bouches immobiles")

    def test_invalid_storyboard_is_refused_with_scene_number(self):
        bad = json.loads(json.dumps(SB))
        bad["scenes"][2]["chars"][0]["expression"] = "furious"
        with self.assertRaisesRegex(AN.AnimationError, "scène 3"):
            AN.build_project(bad)
        with self.assertRaisesRegex(AN.AnimationError, "aucune scène"):
            AN.build_project({"scenes": []})

    def test_voice_durations_override_estimates(self):
        res = AN.build_project(SB, {1: 4.2})
        self.assertEqual(res["project"]["scenes"][0]["duration"], 4.2)
        self.assertEqual(res["project"]["scenes"][2]["duration"], AN.default_duration("Six seven eight.", 2.45))

    def test_create_refuses_existing_project_and_keeps_storyboard(self):
        root = self.tmp / "anim"
        root.mkdir()
        _write_sb(root)
        AN.create(root, "Test")
        self.assertEqual(json.loads((root / "storyboard.json").read_text(encoding="utf-8"))["name"], "Test Anim")
        with self.assertRaises(AN.AnimationError):
            AN.create(root, "Test")
        with self.assertRaises(AN.AnimationError):
            AN.load(self.tmp)


@needs_ffmpeg
class VoiceTests(SandboxCase):
    def _project_with_audio(self):
        root = self.tmp / "anim"
        root.mkdir()
        _write_sb(root)
        AN.create(root, "Test", studio=self.tmp / "nostudio")
        aud = self.tmp / "audio"
        aud.mkdir()
        _tone(aud / "scene-01.wav", 1.0)
        _tone(aud / "scene-03.wav", 2.0)
        return root, aud

    def test_provided_audio_sets_durations_and_places_lines(self):
        root, aud = self._project_with_audio()
        res = AN.voice(root, audio_dir=aud, lead=0.2, tail=0.3)
        self.assertEqual(res["repliques"], 2)                     # la carte titre muette n'a pas de voix
        pj = json.loads(Path(res["projet_studio"]).read_text(encoding="utf-8"))
        d = [s["duration"] for s in pj["scenes"]]
        self.assertEqual(d, [1.5, 3.0, 2.5])                       # 0,2 + voix + 0,3 ; carte titre inchangée
        mix, sr = _samples(Path(res["voix_off"]))
        self.assertAlmostEqual(len(mix) / sr, sum(d), places=2)
        # silence avant l'avance, son juste après ; scène 2 muette ; scène 3 parle à 1,5 + 3,0 + 0,2 = 4,7 s
        self.assertEqual(max(abs(x) for x in mix[: int(0.18 * sr)]), 0)
        self.assertGreater(max(abs(x) for x in mix[int(0.25 * sr): int(0.35 * sr)]), 1000)
        self.assertEqual(max(abs(x) for x in mix[int(1.6 * sr): int(4.6 * sr)]), 0)
        self.assertGreater(max(abs(x) for x in mix[int(4.75 * sr): int(4.85 * sr)]), 1000)
        self.assertFalse(res["publiable"])                          # fichiers fournis : droits non établis

    def test_missing_audio_file_is_reported(self):
        root, aud = self._project_with_audio()
        (aud / "scene-03.wav").unlink()
        with self.assertRaisesRegex(AN.AnimationError, r"\[3\]"):
            AN.voice(root, audio_dir=aud)

    def test_edited_line_marks_voice_stale(self):
        root, aud = self._project_with_audio()
        AN.voice(root, audio_dir=aud)
        sb = json.loads((root / "storyboard.json").read_text(encoding="utf-8"))
        sb["scenes"][2]["line"] = "A different sentence now."
        _write_sb(root, sb)
        built = AN.build(root)
        self.assertEqual(built["voix_perimees"], [3])
        self.assertEqual(built["scenes_calees_sur_voix"], 1)
        st = AN.status(root)
        self.assertTrue(any("animation voix" in a for a in st["prochaines_actions"]))

    @unittest.skipUnless(shutil.which("say"), "`say` absent (macOS seulement)")
    def test_say_engine_end_to_end_is_flagged_mockup(self):
        root = self.tmp / "anim"
        root.mkdir()
        _write_sb(root)
        AN.create(root, "Test", voices={"MINDO": "Samantha", "DR. CORTEX": "Daniel"})
        res = AN.voice(root, engine="say", paths=Paths())
        self.assertEqual(res["repliques"], 2)
        self.assertFalse(res["publiable"])
        self.assertTrue(all(v["statut"] == "RESTRICTED" for v in res["droits"].values()))


class DashboardAndCliTests(SandboxCase):
    def test_dashboard_finds_animation_and_suggests_next_step(self):
        root = self.tmp / "racine" / "anim"
        root.mkdir(parents=True)
        _write_sb(root)
        AN.create(root, "Test", studio=self.tmp / "nostudio")
        self.assertEqual(T.detect_kind(root), "animation")
        snap = T.collect(Paths(), roots=[self.tmp / "racine"])
        self.assertEqual(len(snap["animations"]), 1)
        msgs = [a for a in snap["actions"] if a["type"] == "animation"]
        self.assertTrue(any(a["priorite"] == T.P_BLOQUANT and "Studio introuvable" in a["message"] for a in msgs))
        self.assertTrue(any(a["commande"] and "animation voix" in a["commande"] for a in msgs))
        self.assertIn("Animations (1)", T.to_text(snap, None))

    def test_cli_creer_construire_etat(self):
        root = self.tmp / "anim"
        root.mkdir()
        _write_sb(root)
        self.assertEqual(main(["animation", "creer", str(root), "--nom", "X", "--voix", "mindo=Eddy"]), 0)
        self.assertEqual(AN.load(root)["voix_personnages"], {"MINDO": "Eddy"})
        self.assertEqual(main(["animation", "construire", str(root), "--json"]), 0)
        self.assertTrue((root / "chapters.txt").is_file())
        self.assertEqual(main(["animation", "etat", str(root), "--json"]), 0)


def _can_render():
    studio = os.environ.get("VIDEO_KIT_TEST_STUDIO")
    if not studio or not (Path(studio) / "index.html").is_file():
        return False
    try:
        import subprocess
        return subprocess.run([AN.render_python(), "-c", "import playwright, PIL"], capture_output=True).returncode == 0
    except OSError:
        return False


@needs_ffmpeg
@unittest.skipUnless(_can_render(), "rendu réel : VIDEO_KIT_TEST_STUDIO + playwright requis (ignoré sinon)")
class RealRenderTests(SandboxCase):
    def test_spoken_render_has_audio_and_provenance(self):
        root = self.tmp / "anim"
        root.mkdir()
        _write_sb(root)
        AN.create(root, "Test", studio=Path(os.environ["VIDEO_KIT_TEST_STUDIO"]))
        aud = self.tmp / "audio"
        aud.mkdir()
        _tone(aud / "scene-01.wav", 1.0)
        _tone(aud / "scene-03.wav", 1.0)
        AN.voice(root, audio_dir=aud)
        prov = AN.render(root)
        out = Path(prov["fichier"])
        self.assertTrue(out.is_file())
        self.assertTrue(prov["voix"])
        self.assertFalse(prov["publiable"])
        self.assertTrue(Path(str(out) + ".provenance.json").is_file())
        import subprocess
        pix = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=pix_fmt", "-of", "csv=p=0", str(out)], capture_output=True, text=True, encoding="utf-8").stdout
        self.assertEqual(pix.strip(), "yuv420p")
        self.assertLessEqual(prov["sonie"]["apres"]["true_peak"], -1.0)


if __name__ == "__main__":
    unittest.main()
