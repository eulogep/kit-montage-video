"""QC des images figées en contexte : plan fixe documenté, animation subtile, image vraiment figée, défaut de rendu."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import needs_ffmpeg
from video_kit import qc


def check(rep, name):
    return next(c for c in rep.checks if c["check"] == name)


class ClassifyUnitTests(unittest.TestCase):
    """Règles seules (mouvement simulé) : rapides, sans ffmpeg."""

    def cls(self, frozen, brief=None, silences=(), audio=True, motion=0, duration=10.0):
        return [c["classe"] for c in qc.classify_freezes(frozen, duration, brief or {}, list(silences), audio,
                                                          lambda s, e: motion)]

    def test_documented_fixed_shot(self):
        self.assertEqual(self.cls([(2, 6)], {"plans_fixes": [{"debut": 1.5, "fin": 6, "raison": "titre"}]}),
                         ["plan_fixe_voulu"])
        self.assertEqual(self.cls([(2, 6)], {"plans_fixes": [[2, 3]]}), ["image_figee"], "couverture < 80 %")

    def test_subtle_animation(self):
        self.assertEqual(self.cls([(0, 6)], motion=qc.SUBTLE_MOTION_FRAMES), ["animation_subtile"])
        self.assertEqual(self.cls([(0, 6)], motion=qc.SUBTLE_MOTION_FRAMES - 1, silences=[(0, 10)]),
                         ["image_figee"])

    def test_render_defects(self):
        self.assertEqual(self.cls([(2, 6)], {"mouvement_attendu": [{"debut": 2, "fin": 6, "raison": "MINDO parle"}]}),
                         ["defaut_rendu"])
        self.assertEqual(self.cls([(3, 10)]), ["defaut_rendu"], "bloquée jusqu'à la fin, son actif")
        self.assertEqual(self.cls([(3, 10)], silences=[(3, 10)]), ["image_figee"], "fin silencieuse : à vérifier")
        self.assertEqual(self.cls([(0, 10)]), ["image_figee"], "image fixe + narration du début à la fin")
        self.assertEqual(self.cls([(3, 10)], audio=False), ["image_figee"])

    def test_documented_wins_over_expected_motion(self):
        b = {"plans_fixes": [[0, 10, "plan fixe voulu"]], "mouvement_attendu": [[0, 10]]}
        self.assertEqual(self.cls([(2, 6)], b), ["plan_fixe_voulu"])


@needs_ffmpeg
class FreezeQcIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp(prefix="vk-freeze-"))
        ff = shutil.which("ffmpeg")

        def make(name, vsrc, asrc, vf=None, t=6):
            cmd = [ff, "-v", "error", "-y", "-f", "lavfi", "-i", vsrc, "-f", "lavfi", "-i", asrc]
            if vf:
                cmd += ["-vf", vf]
            cmd += ["-t", str(t), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(cls.d / name)]
            subprocess.run(cmd, check=True)

        silence = "anullsrc=r=48000:cl=stereo"
        tone = "sine=f=220:r=48000:d=10"
        make("fixe.mp4", "color=c=gray:s=320x180:r=30:d=6", silence)
        make("clignement.mp4", "color=c=gray:s=320x180:r=30:d=6", silence,
             "drawbox=x=150:y=80:w=8:h=8:color=white:t=fill:enable='lt(mod(t,1),0.5)'")
        make("parle-fige.mp4", "color=c=gray:s=320x180:r=30:d=6", tone)
        make("bloquee.mp4", "testsrc2=s=320x180:r=30:d=3", tone, "tpad=stop_mode=clone:stop_duration=7", t=10)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def run_qc(self, name, **brief):
        rep = qc.run_qc(self.d / name, brief)
        return rep, [c["classe"] for c in rep.measures["freeze_classes"]]

    def test_intentional_fixed_shot_documented(self):
        rep, cls = self.run_qc("fixe.mp4", plans_fixes=[{"debut": 0, "fin": 6, "raison": "carton titre"}])
        self.assertEqual(cls, ["plan_fixe_voulu"])
        self.assertTrue(check(rep, "images figées")["ok"])
        self.assertTrue(check(rep, "image bloquée (défaut de rendu)")["ok"])

    def test_truly_frozen_undocumented_is_a_warning(self):
        rep, cls = self.run_qc("fixe.mp4")
        self.assertEqual(cls, ["image_figee"])
        c = check(rep, "images figées")
        self.assertFalse(c["ok"])
        self.assertEqual(c["level"], qc.WARNING)

    def test_subtle_animation_is_not_frozen(self):
        rep, cls = self.run_qc("clignement.mp4")
        self.assertEqual(cls, ["animation_subtile"], "freezedetect seul la déclarerait figée")
        self.assertTrue(check(rep, "images figées")["ok"])

    def test_frozen_speaking_character_is_a_render_defect(self):
        rep, cls = self.run_qc("parle-fige.mp4", mouvement_attendu=[{"debut": 0, "fin": 6, "raison": "MINDO parle"}])
        self.assertEqual(cls, ["defaut_rendu"])
        c = check(rep, "image bloquée (défaut de rendu)")
        self.assertFalse(c["ok"])
        self.assertEqual(c["level"], qc.CRITICAL)

    def test_stall_until_end_with_sound_is_a_render_defect(self):
        rep, cls = self.run_qc("bloquee.mp4")
        self.assertEqual(cls, ["defaut_rendu"])
        self.assertFalse(check(rep, "image bloquée (défaut de rendu)")["ok"])


if __name__ == "__main__":
    unittest.main()
