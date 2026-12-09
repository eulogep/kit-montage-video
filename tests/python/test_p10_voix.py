"""P10.0 : voix des personnages depuis leur ADN vocal dans `animation voix`.

Ce que ces tests établissent (synthèse MLX simulée : aucun modèle, aucun réseau, toutes plateformes) :
- chaque personnage parle avec la voix choisie par le routeur de son ADN vocal ;
- un seul chargement du modèle par voix de référence pour tout le film (et aucun quand tout est en cache) ;
- une réplique dont le texte et la voix n'ont pas changé est reprise ; seule une réplique modifiée est refaite ;
- publication : une voix non validée à l'écoute est refusée avant toute synthèse (code 3 en CLI) ;
- une référence vocale remplacée, ou une voix changée dans l'ADN, n'est jamais utilisée en silence.
"""
import array
import hashlib
import json
import wave
from pathlib import Path
from unittest import mock

from helpers import SandboxCase, needs_ffmpeg

from video_kit import animation as AN
from video_kit import voice_dna as VD
from video_kit import voices as V
from video_kit.cli import main
from video_kit.core import Paths

SB = {
    "name": "Test ADN",
    "scenes": [
        {"section": "Hook", "speaker": "MINDO", "line": "One two three.", "chars": [{"type": "mindo", "x": 0.5}]},
        {"section": "Hook", "speaker": "ON SCREEN", "line": "Title only.", "title": "Big", "duration": 2,
         "chars": []},
        {"section": "Science", "speaker": "DR. CORTEX", "line": "Four five six.",
         "chars": [{"type": "victor", "x": 0.7}]},
        {"section": "Science", "speaker": "MINDO", "line": "Seven eight.", "chars": [{"type": "mindo", "x": 0.3}]},
    ],
}


def _ref(folder: Path, name: str, freq: int = 0) -> Path:
    wav = folder / f"{name}-reference.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(array.array("h", [freq] * 2400).tobytes())
    wav.with_suffix(".txt").write_text("Bonjour, ceci est une référence.", encoding="utf-8")
    wav.with_suffix(".json").write_text(json.dumps({"origine": "voix_synthetique_concue"}), encoding="utf-8")
    return wav


def _dna(folder: Path, pid: str, nom: str, ref: Path) -> dict:
    sha = hashlib.sha256(ref.read_bytes()).hexdigest()
    dna = VD.new_dna(pid, nom, "en", f"voix de {nom}",
                     {"provider_id": "qwen3-tts-mlx", "voix": ref.name, "reference_sha256": sha,
                      "modele": V.MLX_TTS_REVISION, "clone": True, "voix_synthetique": True},
                     alternatives=[{"provider_id": "say", "voix": "Samantha"}])
    VD.save(dna, folder)
    return dna


class _FakeMlx:
    """Remplace le sous-processus MLX : 0,5 s de son par phrase ; compte les chargements du modèle."""

    def __init__(self):
        self.calls = []

    def __call__(self, texts, lang, ref, work, paths):
        self.calls.append((Path(ref["wav"]).name, list(texts)))
        return [array.array("h", [3000] * 24000) for _ in texts]


class AdnVoiceTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "anim"
        self.root.mkdir()
        (self.root / "storyboard.json").write_text(json.dumps(SB), encoding="utf-8")
        AN.create(self.root, "Test", studio=self.tmp / "nostudio")
        self.adn = self.tmp / "prive" / "voix"
        self.adn.mkdir(parents=True)
        self.mindo = _dna(self.adn, "mindo", "Mindo", _ref(self.adn, "mindo"))
        self.cortex = _dna(self.adn, "cortex", "Dr. Cortex", _ref(self.adn, "cortex", 1))
        self.fake = _FakeMlx()
        real = V.provider_availability

        def avail(pid, paths=None):
            info = real(pid, paths)
            return {**info, "disponible": True} if pid in ("qwen3-tts-mlx", "say", "kokoro-onnx") else info

        for p in (mock.patch.object(V, "_synth_segments_mlx", self.fake),
                  mock.patch.object(V, "provider_availability", avail)):
            p.start()
            self.addCleanup(p.stop)

    def _voice(self, **kw):
        return AN.voice(self.root, adn_dir=self.adn, paths=Paths(), **kw)

    def test_one_model_load_per_reference_then_full_reuse(self):
        res = self._voice()
        self.assertEqual(res["repliques"], 3)
        self.assertEqual(sorted(c[0] for c in self.fake.calls), ["cortex-reference.wav", "mindo-reference.wav"])
        self.assertEqual(len(dict(self.fake.calls)["mindo-reference.wav"]), 2)   # 2 répliques, 1 chargement
        self.assertEqual(res["personnages"]["MINDO"]["statut"], "OK")
        self.assertFalse(res["publiable"])                                      # maquette : jamais publiable
        data = AN.load(self.root)
        for meta in data["voix"]["scenes"].values():
            self.assertEqual(len(meta["cle_voix"]), 24)
            self.assertEqual(meta["fournisseur"], "qwen3-tts-mlx")
        self.fake.calls.clear()
        again = self._voice()
        self.assertEqual((again["reprises"], again["synthetisees"]), (3, 0))
        self.assertEqual(self.fake.calls, [])                                   # rien rechargé

    def test_only_the_edited_line_is_redone(self):
        self._voice()
        self.fake.calls.clear()
        sb = json.loads((self.root / "storyboard.json").read_text(encoding="utf-8"))
        sb["scenes"][3]["line"] = "Nine ten eleven."
        (self.root / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
        self.assertEqual(AN.build(self.root)["voix_perimees"], [4])
        res = self._voice()
        self.assertEqual((res["reprises"], res["synthetisees"]), (2, 1))
        self.assertEqual(self.fake.calls, [("mindo-reference.wav", ["Nine ten eleven."])])
        self.assertEqual(AN.build(self.root)["voix_perimees"], [])

    def test_publication_refuses_unvalidated_voice_before_any_synthesis(self):
        with self.assertRaises(AN.VoiceValidationRequired) as cm:
            self._voice(usage="publication")
        self.assertEqual(set(cm.exception.decisions), {"MINDO", "DR. CORTEX"})
        self.assertEqual(self.fake.calls, [])
        self.assertIsNone(AN.load(self.root).get("voix"))
        for d in (self.mindo, self.cortex):
            VD.save(VD.mark_validated(d, "ecoute.wav", "0" * 64, "Euloge"), self.adn)
        res = self._voice(usage="publication")
        self.assertTrue(res["publiable"])

    def test_validated_voice_changed_in_dna_makes_lines_stale(self):
        for d in (self.mindo, self.cortex):
            VD.save(VD.mark_validated(d, "ecoute.wav", "0" * 64, "Euloge"), self.adn)
        self._voice(usage="publication")
        cortex = VD.load(self.adn / "cortex.json")
        cortex["fournisseur"] = {"provider_id": "kokoro-onnx", "voix": "am_adam"}  # voix changée après validation
        VD.save(cortex, self.adn)
        self.assertEqual(AN.build(self.root)["voix_perimees"], [3])
        with self.assertRaises(AN.VoiceValidationRequired):
            self._voice(usage="publication")

    def test_replaced_reference_file_is_refused(self):
        _ref(self.adn, "mindo", 7)                                               # même nom, autre voix
        with self.assertRaisesRegex(AN.AnimationError, "référence vocale modifiée"):
            self._voice()
        self.assertEqual(self.fake.calls, [])

    def test_speaker_without_dna_is_reported(self):
        (self.adn / "cortex.json").unlink()
        with self.assertRaisesRegex(AN.AnimationError, "DR. CORTEX"):
            self._voice()

    def test_unavailable_preferred_voice_falls_back_for_mockup_only(self):
        VD.record_failure("qwen3-tts-mlx", "HTTP 402 payment required", Paths())
        with mock.patch.object(V, "synthesize_batch", lambda items, **kw: [
                {"voice": it["voice"], "commercial_status": "RESTRICTED", "publishable": False,
                 "license": "Apple"} for it in items]) as _:
            for it in ("01", "03", "04"):
                (self.root / "voix").mkdir(exist_ok=True)
                with wave.open(str(self.root / "voix" / f"scene-{it}.wav"), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(48000)
                    w.writeframes(b"\x00\x00" * 4800)
            res = self._voice()
        self.assertEqual(sorted(res["replis_maquette"]), ["DR. CORTEX", "MINDO"])
        self.assertFalse(res["publiable"])
        with self.assertRaisesRegex(AN.AnimationError, "AUCUNE_VOIX"):     # `say` n'est jamais publiable
            self._voice(usage="publication")

    def test_render_note_names_the_real_reason(self):
        self._voice()
        v = AN.load(self.root)["voix"]
        self.assertIn("valider chaque voix", AN._render_note(True, v))           # droits ok, écoute manquante
        self.assertIn("non publiable", AN._render_note(True, {**v, "adn": None, "droits": {"say/x": {
            "publiable": False}}}))
        self.assertIsNone(AN._render_note(True, {**v, "publiable": True}))

    def test_cli_returns_3_when_voice_not_validated(self):
        code = main(["animation", "voix", str(self.root), "--adn", str(self.adn), "--usage", "publication",
                     "--json"])
        self.assertEqual(code, 3)
        self.assertEqual(self.fake.calls, [])


class BatchCacheTests(SandboxCase):
    @needs_ffmpeg
    def test_batch_skips_model_when_everything_is_cached(self):
        ref = _ref(self.tmp, "perso")
        fake = _FakeMlx()
        items = [{"text": "Hello there.", "out": self.tmp / "a.wav", "voice": str(ref)},
                 {"text": "Second line. With two sentences.", "out": self.tmp / "b.wav", "voice": str(ref)}]
        with mock.patch.object(V, "_synth_segments_mlx", fake):
            provs = V.synthesize_batch(items, provider_id="qwen3-tts-mlx", lang="en", paths=Paths())
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(len(fake.calls[0][1]), 3)                          # 1 + 2 phrases, un seul passage
            self.assertTrue(all(p["reference"]["sha256"] for p in provs))
            V.synthesize_batch(items, provider_id="qwen3-tts-mlx", lang="en", paths=Paths())
            self.assertEqual(len(fake.calls), 1)                                # tout en cache : aucun chargement
