"""P10 : Visual Critic et runtime de scène déterministe.

Ce que ces tests établissent (données synthétiques, aucun réseau) :
- le critique repère les suites de scènes à composition identique, les scènes « parole seule », les répliques
  porteuses d'un fait non montré, et la plus longue durée sans événement visuel ; un plan fixe déclaré ou une
  intention visuelle déclarée n'est pas signalé ;
- sur des images réellement rendues, deux scènes visuellement identiques sont signalées, deux scènes différentes non ;
- l'enveloppe de bouche vaut 0 dans le silence et s'ouvre sur la parole ;
- (si un Python avec playwright et Chrome est présent) une scène du runtime se rend image par image, deux rendus
  du même instant donnent les mêmes pixels, les événements calés sur les mots sont relevés, et un mot absent du
  texte fait échouer le rendu au lieu de désynchroniser l'image en silence.
"""
import array
import json
import math
import subprocess
import unittest
import wave
from pathlib import Path

from helpers import SandboxCase, ffmpeg, needs_ffmpeg, KIT

from video_kit import animation as AN
from video_kit import visual_critic as VC

SCENE_RENDER = KIT / "tools" / "video_kit" / "scene_render.py"


def _sc(line, bg="#123", x=0.5, **kw):
    s = {"speaker": "A", "line": line, "bg": bg, "chars": [{"type": "mindo", "x": x}], "duration": 2.0}
    s.update(kw)
    return s


class StoryboardSignals(unittest.TestCase):
    def test_repeated_composition_and_talking_heads(self):
        sb = {"scenes": [_sc("Hello."), _sc("Again."), _sc("And again."),
                         _sc("A chart.", props=[{"type": "chart"}]), _sc("Bye.", bg="#456")]}
        r = VC.storyboard_signals(sb)
        self.assertEqual(r["suites_composition_repetee"], [{"scenes": [1, 3], "longueur": 3}])
        self.assertEqual(r["scenes_parole_seule"], [1, 2, 3, 5])
        self.assertEqual(r["scenes_avec_accessoire"], 1)
        self.assertEqual(r["fonds_distincts"], 2)
        self.assertEqual(r["plus_longue_duree_sans_evenement_visuel_s"], 6.0)  # 3 × 2 s avant l'accessoire
        self.assertIn("composition_repetee", {a["type"] for a in r["alertes"]})

    def test_two_identical_scenes_are_not_a_run(self):
        r = VC.storyboard_signals({"scenes": [_sc("One."), _sc("Two."), _sc("Three.", x=0.2)]})
        self.assertEqual(r["suites_composition_repetee"], [])

    def test_fact_not_shown(self):
        sb = {"scenes": [_sc("In a 1979 study, 8,000 participants read essays."),
                         _sc("In a 1979 study they read essays.", visual={"intention": "show the essays"}),
                         _sc("Nothing to see here.")]}
        r = VC.storyboard_signals(sb)
        self.assertEqual([f["scene"] for f in r["faits_non_montres"]], [1])
        self.assertIn("8,000", r["faits_non_montres"][0]["indices"])   # pas « 000 »
        self.assertIn("1979", r["faits_non_montres"][0]["indices"])
        self.assertEqual(r["scenes_avec_intention_visuelle"], 1)

    def test_declared_static_shot_is_not_talking_head(self):
        r = VC.storyboard_signals({"scenes": [_sc("Pause.", plan_fixe="silence voulu"), _sc("Talk.")]})
        self.assertEqual(r["scenes_parole_seule"], [2])

    def test_explicit_durations_override(self):
        r = VC.storyboard_signals({"scenes": [_sc("A."), _sc("B.")]}, durations=[4.0, 1.5])
        self.assertEqual(r["plus_longue_duree_sans_evenement_visuel_s"], 5.5)

    def test_text_report(self):
        rep = VC.critique({"scenes": [_sc("A."), _sc("B."), _sc("C.")]}, [1.0, 1.0, 1.0])
        txt = VC.to_text(rep)
        self.assertIn("3 scènes", txt)
        self.assertIn("composition_repetee", txt)


@needs_ffmpeg
class FrameSignals(SandboxCase):
    def test_identical_rendered_scenes_are_flagged(self):
        v = self.tmp / "v.mp4"
        # scène 1 bleue, scène 2 bleue (identique), scène 3 jaune
        ffmpeg("-f", "lavfi", "-i", "color=c=0x203060:s=320x180:r=30:d=2",
               "-f", "lavfi", "-i", "color=c=0x203060:s=320x180:r=30:d=2",
               "-f", "lavfi", "-i", "color=c=0xF0D020:s=320x180:r=30:d=2",
               "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1[v]", "-map", "[v]",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v))
        sheet = self.tmp / "planche.png"
        rep = VC.critique({"scenes": [_sc("A."), _sc("B.", bg="#1"), _sc("C.", bg="#2")]}, [2.0, 2.0, 2.0], v, sheet)
        im = rep["images"]
        self.assertEqual(im["images_analysees"], 3)
        self.assertEqual(im["scenes_quasi_identiques_a_la_precedente"], [2])
        self.assertGreater(im["difference_avec_precedente"][2], VC.NEAR_IDENTICAL)
        self.assertTrue(sheet.is_file())
        self.assertIn("image_quasi_identique", {a["type"] for a in rep["storyboard"]["alertes"]})


def _wav(path: Path, silence_s=0.5, tone_s=0.5, sr=15000):
    a = array.array("h", [300 if i % 2 else -300 for i in range(int(silence_s * sr))])  # bruit de fond faible
    a.extend(int(12000 * math.sin(2 * math.pi * 220 * i / sr)) for i in range(int(tone_s * sr)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())


class Envelope(SandboxCase):
    def test_closed_in_silence_open_on_speech(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("scene_render", SCENE_RENDER)
        SR = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(SR)
        w = self.tmp / "v.wav"
        _wav(w)
        env = SR.envelope(w, 30)
        self.assertEqual(len(env), 30)
        self.assertEqual(max(env[:14]), 0.0)
        self.assertGreater(min(env[18:]), 0.5)


def _playwright_python():
    py = AN.render_python()
    try:
        ok = subprocess.run([py, "-c", "import playwright"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return py if ok else None


PW = _playwright_python()

SCENE = """VK.scene({
  duration: 1.0, fps: 10, background: '#101828',
  audio: [{ id: '01', debut: 0.2, fichier: 'v.wav' }],
  words: { '01': [{ mot: 'Hello,', debut: 0.5, fin: 0.8 }] },
  draw(ctx, t, A) {
    const t0 = A.event(A.at('01', 'hello'), 'apparition', 'carte');
    const p = A.tw(t, t0, t0 + 0.2, A.E.outBack);
    ctx.fillStyle = '#F2C14E'; A.rrect(ctx, 200, 300, 600 * p + 1, 300, 20); ctx.fill();
    A.star(ctx, 1400, 400, 60 + 40 * A.mouth('01', t), '#F2C14E');
    A.subtitle(ctx, 'Hello, world.');
  }
});
"""


@unittest.skipUnless(PW, "Python avec playwright absent")
@needs_ffmpeg
class SceneRender(SandboxCase):
    def _scene(self, src=SCENE):
        js = self.tmp / "scene.js"
        js.write_text(src, encoding="utf-8")
        _wav(self.tmp / "v.wav", silence_s=0.2, tone_s=0.8)
        return js

    def _run(self, *args):
        return subprocess.run([PW, str(SCENE_RENDER), *map(str, args)], capture_output=True, text=True, timeout=300)

    def test_video_is_frame_exact_with_provenance(self):
        js = self._scene()
        out = self.tmp / "out.mp4"
        p = self._run("video", js, out)
        self.assertEqual(p.returncode, 0, p.stderr)
        prov = json.loads(Path(str(out) + ".provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(prov["images"], 10)
        self.assertEqual(prov["evenements"], [{"t": 0.7, "type": "apparition", "label": "carte"}])
        self.assertEqual(len(prov["pistes"]), 1)
        n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", str(out)], capture_output=True, text=True)
        self.assertEqual(n.stdout.strip(), "10")
        a = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(out)], capture_output=True, text=True)
        self.assertEqual(a.stdout.strip(), "aac")

    def test_same_instant_same_pixels(self):
        p = self._run("check", self._scene(), "--instants", "0.3,0.8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout)["deterministe"], {"0.3": True, "0.8": True})

    def test_missing_word_fails_loudly(self):
        p = self._run("check", self._scene(SCENE.replace("'hello'", "'goodbye'")), "--instants", "0.5")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("mot introuvable", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
