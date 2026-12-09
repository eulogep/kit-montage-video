"""Fournisseur vocal local qwen3-tts-mlx (Qwen3-TTS Base via mlx-audio) : consentement, disponibilité, cache.

La synthèse réelle (Apple Silicon + poids) n'est lancée que si VIDEO_KIT_TEST_MLX=1 : sinon ignorée, dit.
"""
import json
import os
import unittest
import wave
from pathlib import Path

from helpers import SandboxCase, needs_ffmpeg
from video_kit import voices as V
from video_kit.core import Paths


def _ref(folder: Path, origin=None):
    folder.mkdir(parents=True, exist_ok=True)
    wav = folder / "perso-reference.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x00" * 2400)
    (folder / "perso-reference.txt").write_text("Bonjour, je suis une voix de test.\n", encoding="utf-8")
    if origin:
        (folder / "perso-reference.json").write_text(json.dumps({"origine": origin}), encoding="utf-8")
    return wav


class MlxReferenceTests(SandboxCase):
    def test_designed_voice_needs_no_consent_real_voice_does(self):
        wav = _ref(self.tmp / "a", "voix_synthetique_concue")
        r = V.mlx_reference(str(wav), None)
        self.assertEqual(r["texte"], "Bonjour, je suis une voix de test.")
        self.assertEqual(len(r["sha256"]), 64)
        real = _ref(self.tmp / "b")
        with self.assertRaises(V.VoicePermissionError):
            V.mlx_reference(str(real), None)
        self.assertEqual(V.mlx_reference(str(real), "contrat signé 2026-12-01")["origine"], {})

    def test_reference_must_have_exact_transcript(self):
        wav = _ref(self.tmp / "c", "voix_synthetique_concue")
        wav.with_suffix(".txt").unlink()
        with self.assertRaises(FileNotFoundError):
            V.mlx_reference(str(wav), None)
        with self.assertRaises(ValueError):
            V.mlx_reference(None, None)

    def test_registry_and_availability(self):
        p = V.get_provider("qwen3-tts-mlx")
        self.assertEqual(p["local_or_remote"], "local")
        self.assertTrue(p["publishable"])
        self.assertIn("Apache-2.0", p["license"])
        self.assertIn(V.MLX_TTS_REVISION, p["model_version"])
        old = os.environ.pop("VIDEO_KIT_MLX_AUDIO_PYTHON", None)
        try:
            a = V.provider_availability("qwen3-tts-mlx", Paths())  # HOME de test : rien d'installé
            self.assertFalse(a["disponible"])
        finally:
            if old:
                os.environ["VIDEO_KIT_MLX_AUDIO_PYTHON"] = old

    def test_unavailable_engine_is_refused_before_any_work(self):
        wav = _ref(self.tmp / "d", "voix_synthetique_concue")
        with self.assertRaises(FileNotFoundError):
            V.synthesize("Bonjour.", self.tmp / "o.wav", provider_id="qwen3-tts-mlx", voice=str(wav), lang="fr",
                         paths=Paths())


@unittest.skipUnless(os.environ.get("VIDEO_KIT_TEST_MLX") == "1", "VIDEO_KIT_TEST_MLX=1 pour la synthèse MLX réelle")
@needs_ffmpeg
class MlxRealSynthesisTests(unittest.TestCase):
    def test_synthesis_cache_and_provenance(self):
        ref = Path(os.environ["VIDEO_KIT_TEST_MLX_REF"])
        out = Path(os.environ.get("VIDEO_KIT_TEST_MLX_OUT", "/tmp")) / "mlx-test.wav"
        m = V.synthesize("Bonjour. Ceci est un essai de voix locale.", out, provider_id="qwen3-tts-mlx",
                         voice=str(ref), lang="fr", use_cache=False)
        self.assertGreater(m["duration_s"], 1.0)
        self.assertTrue(m["publishable"])
        self.assertEqual(m["reference"]["origine"].get("origine"), "voix_synthetique_concue")
        m2 = V.synthesize("Bonjour. Ceci est un essai de voix locale.", out, provider_id="qwen3-tts-mlx",
                          voice=str(ref), lang="fr")
        self.assertTrue(m2["cache"])


if __name__ == "__main__":
    unittest.main()
