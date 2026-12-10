"""P10 (suite) : Adaptive Visual Director, sons procéduraux, critique avancée, caméra et transitions du runtime,
rendu parallèle, confidentialité du dépôt, pilote Rust.

Ce que ces tests établissent (sujets synthétiques sans lien avec une chaîne, aucun réseau) :
- le Director choisit la famille d'après le sens (situation → théâtre, mécanisme → immersion, étude chiffrée →
  carnet), justifie chaque choix, fait parler le bon personnage (les autres écoutent bouche fermée), espace les
  grandes transitions, est déterministe, et sa grammaire par défaut ne contient aucun nom de sujet ni de chaîne ;
- les sons et le lit musical sont reproductibles à l'octet près, en PCM 16 bits mono, avec leurs droits écrits ;
- la critique avancée compte les ancres du dialogue montrées à l'image et mesure le mouvement en une passe ;
- (playwright + Chrome) une scène en plans avec caméra, plongée et sous-titres se rend de façon déterministe,
  et le rendu sur 2 navigateurs donne exactement la même vidéo que sur 1, indices sonores compris (ce test a révélé
  un blocage intermittent du mixage ffmpeg, corrigé) ; une image qui échoue arrête le rendu parallèle au lieu de
  le bloquer ;
- aucun fichier privé (projets/, instruction.txt) n'est suivi par git ;
- (si le pilote Rust est compilé) il produit le même lit musical que Python.
"""
import array
import hashlib
import json
import shutil
import subprocess
import unittest
import wave
from pathlib import Path

from helpers import SandboxCase, needs_ffmpeg, KIT

from video_kit import animation as AN
from video_kit import sfx
from video_kit import visual_critic as VC
from video_kit import visual_director as VD

SCENE_RENDER = KIT / "tools" / "video_kit" / "scene_render.py"
RUST_BIN = KIT / "rust" / "pilote-dsp" / "target" / "release" / "vk-pilote-dsp"


def _sb():
    return {"scenes": [
        {"section": "Hook", "speaker": "ANA", "line": "I bought a new bike today and my friend laughed at me.",
         "chars": [{"type": "ana", "x": 0.4}, {"type": "ben", "x": 0.7}]},
        {"section": "Hook", "speaker": "BEN", "line": "Wait, really?", "chars": [{"type": "ana"}, {"type": "ben"}]},
        {"section": "Mechanism", "speaker": "DOC",
         "line": "Your brain filters memory automatically, because attention is limited.", "chars": [{"type": "doc"}]},
        {"section": "Evidence", "speaker": "DOC",
         "line": "In a 2004 study, 120 participants were tested and researchers found more errors than expected.",
         "chars": [{"type": "doc"}]}]}


DURS = [4.0, 1.2, 6.0, 7.0]


class Director(unittest.TestCase):
    def test_families_follow_meaning_and_are_justified(self):
        p = VD.direct(_sb(), DURS)
        self.assertEqual(p["schema"], VD.SCHEMA)
        self.assertEqual([s["famille"] for s in p["scenes"]], ["theatre", "theatre", "immersion", "carnet"])
        for s in p["scenes"]:
            self.assertTrue(s["justification"])
            self.assertTrue(s["plan"]["intention"])
            self.assertTrue(s["transition_entree"]["raison"])
        self.assertEqual(p["scenes"][2]["transition_entree"]["type"], "plongee")
        self.assertIn("2004", [a["mot"] for a in p["scenes"][3]["ancres"]])

    def test_the_speaker_talks_the_listener_does_not(self):
        p = VD.direct(_sb(), DURS)
        s2 = p["scenes"][1]
        talk = {c["type"]: c for c in s2["personnages"]}
        self.assertEqual(talk["ben"]["role"], "parle")
        self.assertEqual(talk["ana"]["role"], "ecoute")
        self.assertEqual(talk["ana"]["bouche"], "fermee")
        self.assertEqual(s2["plan"]["cible"], "ben")

    def test_speaker_table_from_grammar(self):
        g = VD.load_grammar()
        g["locuteurs"] = {"Narrator": "doc"}
        sb = {"scenes": [{"speaker": "NARRATOR", "line": "Hello there.", "chars": [{"type": "ana"}, {"type": "doc"}]}]}
        p = VD.direct(sb, [2.0], grammar=g)
        self.assertEqual([c["type"] for c in p["scenes"][0]["personnages"] if c["role"] == "parle"], ["doc"])

    def test_deterministic(self):
        a = json.dumps(VD.direct(_sb(), DURS), sort_keys=True, ensure_ascii=False)
        self.assertEqual(a, json.dumps(VD.direct(_sb(), DURS), sort_keys=True, ensure_ascii=False))

    def test_big_transitions_are_spaced(self):
        sb = {"scenes": [
            {"section": f"S{k}", "speaker": "DOC", "chars": [{"type": "doc"}],
             "line": ("I bought a phone today." if k % 3 == 0 else
                      "Your brain filters memory automatically." if k % 3 == 1 else
                      "In a 1990 study, 40 participants were tested.")} for k in range(9)]}
        p = VD.direct(sb, [3.0] * 9)
        g = VD.load_grammar()
        big = [s["debut_s"] for s in p["scenes"] if s["transition_entree"]["type"] not in VD.BIG_NONE]
        self.assertTrue(big)
        for a, b in zip(big, big[1:]):
            self.assertGreaterEqual(b - a, g["ecart_min_grande_transition_s"])

    def test_default_grammar_names_no_subject_or_channel(self):
        txt = json.dumps(VD.DEFAULT_GRAMMAR, ensure_ascii=False).lower()
        for w in ("confirmation", "mindo", "cortex", "milo", "what mind", "wason", "festinger", "gorilla"):
            self.assertNotIn(w, txt)

    def test_text_summary(self):
        t = VD.to_text(VD.direct(_sb(), DURS))
        self.assertIn("4 scènes", t)
        self.assertIn("parts", t)


class DirectCommand(SandboxCase):
    def test_diriger_writes_plan_from_project(self):
        import contextlib
        import io
        from video_kit import cli
        root = self.tmp / "anim"
        root.mkdir()
        sb = {"name": "T", "scenes": [
            {"section": "Hook", "speaker": "MINDO", "line": "I bought a new bike today.",
             "chars": [{"type": "mindo", "x": 0.4}, {"type": "milo", "x": 0.7}]},
            {"section": "Hook", "speaker": "MILO", "line": "Wait, really?",
             "chars": [{"type": "mindo", "x": 0.4}, {"type": "milo", "x": 0.7}]}]}
        (root / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
        AN.create(root, "T", studio=self.tmp / "nostudio")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(["animation", "diriger", str(root), "--json"])
        self.assertEqual(code, 0)
        plan = json.loads((root / "silver" / "plan-visuel.json").read_text(encoding="utf-8"))
        self.assertEqual(len(plan["scenes"]), 2)
        talk = [c["type"] for c in plan["scenes"][1]["personnages"] if c["role"] == "parle"]
        self.assertEqual(talk, ["milo"])                       # MILO → milo (correspondance du Studio)
        self.assertEqual(json.loads((root / "storyboard.json").read_text(encoding="utf-8")), sb)   # lecture seule


def _pcm(path):
    with wave.open(str(path), "rb") as w:
        return w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()


class Sounds(SandboxCase):
    def test_library_is_reproducible_with_rights(self):
        a, b = self.tmp / "a", self.tmp / "b"
        sfx.library(a)
        sfx.library(b)
        idx = json.loads((a / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(set(idx["sons"]), set(sfx.SOUNDS))
        self.assertIn("procéduralement", idx["droits"])
        for name in sfx.SOUNDS:
            self.assertEqual((a / f"{name}.wav").read_bytes(), (b / f"{name}.wav").read_bytes())
            ch, sw, sr, n = _pcm(a / f"{name}.wav")
            self.assertEqual((ch, sw, sr), (1, 2, sfx.SR))
            self.assertGreater(n, 0)

    def test_music_length_and_determinism(self):
        segs = [{"debut": 0, "duree": 1.0, "humeur": "ludique"}, {"debut": 1.0, "duree": 1.0, "humeur": "grave"}]
        sfx.music(segs, self.tmp / "m1.wav")
        sfx.music(segs, self.tmp / "m2.wav")
        self.assertEqual((self.tmp / "m1.wav").read_bytes(), (self.tmp / "m2.wav").read_bytes())
        self.assertEqual(_pcm(self.tmp / "m1.wav")[3], int(3.0 * sfx.SR))   # 2 s + 1 s de fondu final

    @unittest.skipUnless(RUST_BIN.exists(), "pilote Rust non compilé (cargo build --release dans rust/pilote-dsp)")
    def test_rust_pilot_matches_python(self):
        segs = [{"debut": 0, "duree": 1.5, "humeur": "ludique"}, {"debut": 1.5, "duree": 1.0, "humeur": "grave"},
                {"debut": 2.5, "duree": 1.0, "humeur": "tic-tac"}]
        sfx.music(segs, self.tmp / "py.wav")
        spec = ",".join(f"{s['debut']}:{s['duree']}:{s['humeur']}" for s in segs)
        p = subprocess.run([str(RUST_BIN), "musique", str(self.tmp / "rs.wav"), spec], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        a, b = array.array("h"), array.array("h")
        with wave.open(str(self.tmp / "py.wav")) as w:
            a.frombytes(w.readframes(w.getnframes()))
        with wave.open(str(self.tmp / "rs.wav")) as w:
            b.frombytes(w.readframes(w.getnframes()))
        self.assertEqual(len(a), len(b))
        self.assertLessEqual(max(abs(x - y) for x, y in zip(a, b)), 1)


class AdvancedCritic(SandboxCase):
    def test_anchors_shown_and_missing(self):
        sb = {"scenes": [{"speaker": "ANA", "line": "I bought a phone today.", "chars": [{"type": "ana"}]}]}
        plan = VD.direct(sb, [3.0])
        anchors = [a["mot"] for a in plan["scenes"][0]["ancres"]]
        self.assertIn("bought", anchors)
        self.assertIn("today", anchors)
        words = {"01": [{"mot": "I", "debut": 0.0, "fin": 0.1}, {"mot": "bought", "debut": 0.1, "fin": 0.4},
                        {"mot": "a", "debut": 0.4, "fin": 0.5}, {"mot": "phone", "debut": 0.5, "fin": 0.8},
                        {"mot": "today.", "debut": 2.0, "fin": 2.4}]}
        audio = [{"id": "01", "debut": 0.5}]
        prov = {"duree_s": 3.0, "evenements": [{"t": 0.7, "type": "apparition", "label": "sac"}],
                "indices_sonores": [{"t": 0.75, "son": "pop"}]}
        r = VC.plan_signals(plan, prov, words, audio)
        missing = [a["mot"] for a in r["ancres_sans_image"]]
        self.assertIn("today", missing)                       # dit à 2,5 s, aucun événement à ±0,8 s
        self.assertNotIn("bought", missing)                   # dit à 0,6 s, événement à 0,7 s
        shown, total = map(int, r["ancres_du_dialogue_montrees"].split("/"))
        self.assertEqual(total, len(anchors))
        self.assertEqual(shown, total - len(missing))
        rep = VC.advanced(plan, prov, words, audio)
        self.assertTrue(all(v["note"] is None for v in rep["appreciation"].values()))   # jugement humain, jamais deviné

    @needs_ffmpeg
    def test_motion_profile_static_video(self):
        v = self.tmp / "fixe.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=navy:s=320x180:d=2:r=10",
                        "-pix_fmt", "yuv420p", str(v)], check=True)
        m = VC.motion_profile(v)
        self.assertEqual(m["images"], 4)
        self.assertEqual(m["intervalles_quasi_statiques"], 3)


def _playwright_python():
    py = AN.render_python()
    try:
        ok = subprocess.run([py, "-c", "import playwright"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return py if ok else None


PW = _playwright_python()

SHOTS_SCENE = """(function () {
  const A = VK.api, W = A.W, H = A.H;
  function room(ctx, lt, _, t) {
    const cam = A.camPath(t, [{ t: 0, x: W / 2, y: H / 2, zoom: 1 }, { t: 0.6, shot: 'gros-plan', x: W * 0.4, y: H * 0.5 }]);
    ctx.save(); A.camera(ctx, cam);
    ctx.fillStyle = '#F6E4C8'; ctx.fillRect(0, 0, W, H);
    const t0 = A.event(A.at('01', 'hello'), 'apparition', 'carte');
    if (t > t0) A.cue(t0, 'pop');
    ctx.fillStyle = '#E8915A'; A.rrect(ctx, W * 0.3, H * 0.4, 300 * A.tw(t, t0, t0 + 0.2), 200, 20); ctx.fill();
    ctx.restore();
  }
  function mind(ctx, lt, _, t) { ctx.fillStyle = '#0F1A33'; ctx.fillRect(0, 0, W, H); A.star(ctx, W / 2, H / 2, 80 + 60 * lt, '#F2B233'); }
  VK.scene({ fps: 10, background: '#FFFFFF',
    audio: [{ id: '01', debut: 0.1, fichier: 'v.wav' }, { id: 'musique', debut: 0, fichier: 'm.wav', musique: true, gain: -15 }],
    words: { '01': [{ mot: 'Hello,', debut: 0.2, fin: 0.5 }, { mot: 'world.', debut: 0.55, fin: 0.9 }] },
    shots: [{ id: 'room', d: 0.8, draw: room },
            { id: 'mind', d: 0.8, draw: mind, trans: { type: 'plongee', dur: 0.4, x: W / 2, y: H / 2, son: 'souffle-descendant' } }],
    overlay(ctx, t) { A.subtitle(ctx, A.caption(t)); } });
})();
"""


def _wav(path, silence_s=0.1, tone_s=0.9, sr=24000):
    import math
    n0, n1 = int(silence_s * sr), int(tone_s * sr)
    a = array.array("h", [0] * n0 + [int(12000 * math.sin(2 * math.pi * 220 * i / sr)) for i in range(n1)])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())


@unittest.skipUnless(PW, "Python avec playwright absent")
@needs_ffmpeg
class ShotsRuntime(SandboxCase):
    def _scene(self):
        js = self.tmp / "scene.js"
        js.write_text(SHOTS_SCENE, encoding="utf-8")
        _wav(self.tmp / "v.wav")
        sfx.music([{"debut": 0, "duree": 1.6, "humeur": "grave"}], self.tmp / "m.wav")
        sfx.library(self.tmp / "sons")
        return js

    def _run(self, *args):
        return subprocess.run([PW, str(SCENE_RENDER), *map(str, args)], capture_output=True, text=True, timeout=300)

    def test_camera_and_transition_are_deterministic(self):
        p = self._run("check", self._scene(), "--instants", "0.3,0.7,0.95,1.4")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(all(json.loads(p.stdout)["deterministe"].values()))

    def test_parallel_render_is_identical(self):
        js = self._scene()
        outs = []
        for n in (1, 2):
            out = self.tmp / f"w{n}.mp4"
            p = self._run("video", js, out, "--workers", n, "--sons", self.tmp / "sons")
            self.assertEqual(p.returncode, 0, p.stderr)
            outs.append(json.loads(Path(str(out) + ".provenance.json").read_text(encoding="utf-8")))
        a, b = outs
        self.assertEqual(a["empreintes_images_1_par_seconde"], b["empreintes_images_1_par_seconde"])
        self.assertEqual(a["indices_sonores"], b["indices_sonores"])
        self.assertEqual(b["parallelisme"], 2)
        self.assertIn("pop", {c.get("son") or c.get("nom") for c in a["indices_sonores"]})
        self.assertIn("musique", {t["role"] for t in a["pistes"]})


    def test_failing_frame_stops_parallel_render(self):
        js = self._scene()
        js.write_text(SHOTS_SCENE.replace("function mind(ctx, lt, _, t) {",
                                          "function mind(ctx, lt, _, t) { if (lt > 0.3) A.at('01', 'absent');"),
                      encoding="utf-8")
        p = self._run("video", js, self.tmp / "ko.mp4", "--workers", 2, "--sons", self.tmp / "sons")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("mot introuvable", p.stdout + p.stderr)
        self.assertFalse((self.tmp / "ko.mp4").exists())


class Privacy(unittest.TestCase):
    @unittest.skipUnless((KIT / ".git").exists() and shutil.which("git"), "pas de dépôt git")
    def test_no_private_file_tracked(self):
        files = subprocess.run(["git", "ls-files"], cwd=KIT, capture_output=True, text=True).stdout.splitlines()
        private = [f for f in files if (f.startswith("projets/") and f != "projets/README.md") or f == "instruction.txt"]
        self.assertEqual(private, [])


if __name__ == "__main__":
    unittest.main()
