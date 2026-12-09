#!/usr/bin/env python3
"""Benchmark réel P6 : voix humaine JFK + Whisper tiny + SFX Pixabay + Voice Studio FR/EN + Corpus multi-catégories.

Sources locales autorisées uniquement (aucun média tiers téléchargé ; aucun fichier généré par macOS `say` conservé) :
  1. `/opt/homebrew/share/whisper.cpp/jfk.wav` (domaine public) + `for-tests-ggml-tiny.bin` ;
  2. Effets sonores `skills/media-use/audio/assets/sfx/*.mp3` (Pixabay Content License, `CONDITIONAL`) ;
  3. Benchmark FR/EN `voices.run_benchmark('say', max_items=10)` dans répertoire temporaire isolé ;
  4. Corpus 8 vidéos multi-catégories (3 calibration + 5 validation) via `corpus.py`.

Produit :
  - docs/benchmarks/p6-real-corpus-and-voices.json
  - evidence/benchmarks/p6-real-corpus-and-voices.json
"""
from __future__ import annotations

import json
import platform
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT_ROOT / "tools"))

from video_kit import __version__, audio, corpus, editing, voices  # noqa: E402
from video_kit.core import Paths, now_iso, ram_gb, run, sha256_file, trusted_which  # noqa: E402


JFK_WAV = Path("/opt/homebrew/share/whisper.cpp/jfk.wav")
TINY_MODEL = Path("/opt/homebrew/share/whisper.cpp/for-tests-ggml-tiny.bin")
JFK_REF = "And so my fellow Americans ask not what your country can do for you ask what you can do for your country"
SFX_DIR = KIT_ROOT / "skills" / "media-use" / "audio" / "assets" / "sfx"


def run_p6_real_benchmark() -> Dict[str, Any]:
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg requis")

    with tempfile.TemporaryDirectory(prefix="vk-bench-p6-real-") as td:
        d = Path(td)
        paths = Paths(home=d / "home")

        # 1. Enregistrement vocal humain réel (jfk.wav) + Whisper + silences + normalisation -14 LUFS
        jfk_res: Dict[str, Any] = {"disponible": JFK_WAV.is_file() and TINY_MODEL.is_file() and trusted_which("whisper-cli") is not None}
        if jfk_res["disponible"]:
            words = editing.transcribe_words(str(JFK_WAV), TINY_MODEL, lang="en", work=d)
            hyp_txt = " ".join(w["mot"] for w in words).strip()
            wc = corpus.wer_cer(hyp_txt, JFK_REF)
            sil_jfk = editing.detect_silences(str(JFK_WAV), threshold_db=-35.0, min_silence=0.35)
            norm_wav = d / "jfk_norm.wav"
            norm_res = audio.normalize(str(JFK_WAV), norm_wav, target=-14.0)
            sfx_files = sorted(SFX_DIR.glob("*.mp3"))
            duck_info: Dict[str, Any] = {"teste": False}
            if sfx_files:
                duck_out = d / "jfk_duck_sfx.m4a"
                audio.duck(str(norm_wav), str(sfx_files[0]), duck_out, music_gain_db=-10.0)
                duck_info = {
                    "teste": True,
                    "sfx_source": sfx_files[0].name,
                    "licence_sfx": "Pixabay Content License (CONDITIONAL)",
                    "mesure_finale": audio.measure(str(duck_out)),
                }
            jfk_res.update({
                "source": str(JFK_WAV),
                "sha256_source": sha256_file(JFK_WAV),
                "modele_whisper": TINY_MODEL.name,
                "taille_modele_octets": TINY_MODEL.stat().st_size,
                "note_modele": "for-tests-ggml-tiny.bin (575 Ko) fourni par Homebrew est un stub CI sans poids lexicaux complets (0 mot transcrit tant qu'un vrai modèle ~/.claude/models/ggml-base.bin n'est pas installé).",
                "mots_transcrits": len(words),
                "transcription": hyp_txt,
                **wc,
                "silences_detectes": len(sil_jfk),
                "normalisation_lufs_apres": norm_res["apres"]["lufs"],
                "ducking_sfx": duck_info,
            })

        # 2. Voice Studio FR/EN (`say`, évaluation technique uniquement — aucun fichier conservé)
        voice_bench = voices.run_benchmark("say", lang=None, out_dir=d / "voices", max_items=10, paths=paths)
        commercial_blocked = False
        try:
            voices.synthesize("Test commercial", d / "blocked.wav", provider_id="say", commercial_target=True, paths=paths)
        except voices.VoicePermissionError:
            commercial_blocked = True
        voice_bench["blocage_commercial_verifie"] = commercial_blocked
        voice_bench["fournisseurs_locaux_kokoro_piper"] = {
            pid: voices.provider_availability(pid, paths)
            for pid in ("kokoro-onnx", "piper", "espeak-ng")
        }

        # 3. Corpus multi-catégories (3 calibration + 5 validation) avec vérité terrain stricte
        mf_path = d / "corpus-manifest.json"
        corpus.init_manifest(mf_path, nom="corpus-calibration-validation-p6")
        specs = [
            ("v01", "calibration", "fr", ["interview_face_camera", "francais"], "640x360", "25", "color=c=#1E3A8A"),
            ("v02", "calibration", "en", ["podcast", "anglais", "bruitee"], "640x360", "25", "color=c=#334155"),
            ("v03", "calibration", "fr", ["short", "smartphone", "francais"], "360x640", "30", "color=c=#0F172A"),
            ("v04", "validation", "fr", ["interview_face_camera", "faible_luminosite", "francais"], "640x360", "25", "color=c=#090D16"),
            ("v05", "validation", "en", ["podcast", "anglais"], "640x360", "30", "color=c=#1E293B"),
            ("v06", "validation", "fr", ["4k", "francais"], "3840x2160", "25", "color=c=#1D4ED8"),
            ("v07", "validation", "fr", ["short", "cadence_variable", "francais"], "360x640", "30000/1001", "color=c=#065F46"),
            ("v08", "validation", "en", ["publicite", "anglais"], "640x360", "25", "color=c=#7C2D12"),
        ]
        for cid, split, lang, cats, size, rate, src_col in specs:
            vp = d / f"{cid}.mp4"
            # Durée 3.6 s : parole [0.2, 1.0], pause narrative courte [1.0, 1.25], parole [1.25, 2.0],
            # silence coupable [2.0, 2.9], parole [2.9, 3.5]
            dur = 3.6
            a_expr = "0.35*sin(2*PI*380*t)*(between(t,0.2,1.0)+between(t,1.25,2.0)+between(t,2.9,3.5))"
            vf = f"{src_col}:s={size}:r={rate}:d={dur}"
            if "bruitee" in cats:
                a_expr += "+0.008*sin(2*PI*60*t)"
            rc, err = run([
                ffmpeg, "-y", "-v", "error",
                "-f", "lavfi", "-i", vf,
                "-f", "lavfi", "-i", f"aevalsrc='{a_expr}':s=48000:d={dur}",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest", str(vp),
            ], timeout=60)
            if rc != 0:
                raise RuntimeError(f"échec génération corpus {cid} : {err[-250:]}")
            corpus.add_media_item(
                mf_path, vp, item_id=cid, provenance="synthétique local calibré P6", license_name="MIT (généré)",
                authorized=True, language=lang, categories=cats, split=split,
                annotations={
                    "paroles_utiles": [[0.2, 1.0], [1.25, 2.0], [2.9, 3.5]],
                    "silences_narratifs_a_conserver": [[1.0, 1.25]],
                    "silences_a_couper": [[2.0, 2.9]],
                },
            )
        ver_mf = corpus.verify_manifest(mf_path, check_files=True)
        val_eval = corpus.run_corpus_evaluation(mf_path, split="validation", allow_tune=False)
        tune_blocked = False
        try:
            corpus.run_corpus_evaluation(mf_path, split="validation", allow_tune=True)
        except ValueError:
            tune_blocked = True

    return {
        "schema": 1,
        "type": "P6RealCorpusAndVoicesBenchmark",
        "genere_le": now_iso(),
        "kit_version": __version__,
        "environnement": {
            "os": f"{platform.system()} {platform.release()}",
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "ram_gb": ram_gb(),
        },
        "enregistrement_reel_jfk": jfk_res,
        "voice_studio": voice_bench,
        "corpus_multi_categories": {
            "verification_manifeste": ver_mf,
            "evaluation_validation": val_eval,
            "tuning_sur_validation_bloque": tune_blocked,
        },
    }


def main() -> int:
    report = run_p6_real_benchmark()
    for rel in ("docs/benchmarks/p6-real-corpus-and-voices.json", "evidence/benchmarks/p6-real-corpus-and-voices.json"):
        p = KIT_ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    jfk = report["enregistrement_reel_jfk"]
    ce = report["corpus_multi_categories"]["evaluation_validation"]
    print(
        f"Benchmark P6 Réel & Voix OK : JFK WER={jfk.get('wer')}, "
        f"Voice say ({report['voice_studio'].get('echantillons')} énoncés, bloqué commercial={report['voice_studio'].get('blocage_commercial_verifie')}), "
        f"Corpus validation={ce['echantillons']} vidéos (originaux intacts={ce['tous_originaux_intacts']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
