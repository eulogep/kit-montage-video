"""Voice Studio FR/EN (§16) : registre interchangeable de fournisseurs vocaux, contrôle de prononciation/rythme/pauses,
cache déterministe, provenance commerciale stricte et blocage des voix maquette / non autorisées.
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import re
import shutil
import sys
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .compliance import is_commercial_allowed
from .core import MANIFEST_DIR, Paths, load_json, now_iso, run, trusted_which

SR = 48000
GAP_PARAGRAPH = 0.65
GAP_SENTENCE = 0.35
GAP_CHUNK = 0.18
PUBLISH_STATUSES = ("VERIFIED", "CONDITIONAL", "UNKNOWN", "RESTRICTED", "BLOCKED")
# Qwen3-TTS Base 0.6B (Apache-2.0) via mlx-audio (MIT) : clonage d'une voix de référence, Apple Silicon seulement.
MLX_TTS_MODEL = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16"
MLX_TTS_REVISION = "1eccf1cb2519b5a4e8a95b5f0544f3303568164f"
MLX_LANG = {"fr": "french", "en": "english", "de": "german", "es": "spanish", "it": "italian", "pt": "portuguese"}


class VoicePermissionError(RuntimeError):
    """Refus technique (droits commerciaux insuffisants, absence de consentement, budget ou envoi distant)."""


def load_providers(path: Optional[Path] = None) -> Dict[str, Any]:
    return load_json(path or (MANIFEST_DIR / "voice-providers.json"))


def get_provider(provider_id: str, path: Optional[Path] = None) -> Dict[str, Any]:
    for p in load_providers(path).get("fournisseurs") or []:
        if p.get("provider_id") == provider_id:
            return p
    raise KeyError(f"fournisseur vocal inconnu : {provider_id}")


def provider_availability(provider_id: str, paths: Optional[Paths] = None) -> Dict[str, Any]:
    paths = paths or Paths()
    prov = get_provider(provider_id)
    pid = prov["provider_id"]
    avail = False
    reason = ""
    if pid == "voix-enregistree":
        avail = trusted_which("ffmpeg") is not None
        reason = "ffmpeg requis pour convertir les prises enregistrées" if not avail else "disponible"
    elif pid == "say":
        avail = trusted_which("say") is not None
        reason = "macOS say disponible (maquette uniquement)" if avail else "say absent (macOS requis)"
    elif pid == "espeak-ng":
        avail = trusted_which("espeak-ng") is not None
        reason = "binaire espeak-ng présent" if avail else "espeak-ng absent (installer via brew/apt)"
    elif pid == "piper":
        avail = trusted_which("piper") is not None
        reason = "binaire piper présent" if avail else "piper absent (installation locale requise)"
    elif pid == "kokoro-onnx":
        vpy = paths.venv / "bin" / "python"
        if not vpy.exists():
            vpy = paths.venv / "Scripts" / "python.exe"
        mdl = paths.models / "kokoro" / "kokoro-v1.0.onnx"
        voices_bin = paths.models / "kokoro" / "voices-v1.0.bin"
        avail = vpy.is_file() and mdl.is_file() and voices_bin.is_file()
        reason = "venv + modèles kokoro présents" if avail else "venv vidéo ou poids kokoro-v1.0.onnx absents"
    elif pid == "qwen3-tts-mlx":
        import platform
        py = _mlx_audio_python(paths)
        snap = _mlx_snapshot(paths)
        apple = sys.platform == "darwin" and platform.machine() == "arm64"
        avail = apple and py is not None and snap.is_dir()
        reason = ("mlx-audio + Qwen3-TTS 0.6B présents" if avail else
                  "Apple Silicon requis" if not apple else
                  "Python avec mlx-audio absent (VIDEO_KIT_MLX_AUDIO_PYTHON)" if py is None else
                  f"poids absents : {MLX_TTS_MODEL}@{MLX_TTS_REVISION[:7]} dans {paths.models / 'hf'}")
    elif pid == "elevenlabs":
        avail = bool(os.environ.get("ELEVENLABS_API_KEY"))
        reason = "clé ELEVENLABS_API_KEY configurée" if avail else "ELEVENLABS_API_KEY absente"

    return {
        **prov,
        "disponible": avail,
        "disponibilite_detail": reason,
    }


def list_providers_status(paths: Optional[Paths] = None) -> List[Dict[str, Any]]:
    paths = paths or Paths()
    return [provider_availability(p["provider_id"], paths) for p in load_providers().get("fournisseurs") or []]


# ---------------------------------------------------------------------------- texte, prononciation & segments
def apply_pronunciation(text: str, lexicon: Optional[Dict[str, str]] = None) -> str:
    """Remplace les termes par leur graphie phonétique dans `lexicon` (sans changer le texte affiché en sous-titres)."""
    out = text or ""
    for term, spoken in (lexicon or {}).items():
        if not term:
            continue
        out = re.sub(r"(?<!\w)" + re.escape(term) + r"(?!\w)", spoken, out)
    return out


def split_paragraphs_and_cues(text: str, max_chars: int = 84) -> List[Dict[str, Any]]:
    """Découpe en paragraphes puis répliques avec gestion explicite des pauses naturelles."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n+", (text or "").strip()) if b.strip()]
    out: List[Dict[str, Any]] = []
    for p_idx, block in enumerate(blocks):
        sentences = re.findall(r"[^.!?…]+[.!?…]*[»\"')]*", re.sub(r"\s+", " ", block))
        sentences = [s.strip() for s in sentences if s.strip()]
        for s_idx, sent in enumerate(sentences):
            pieces = [sent]
            if len(sent) > max_chars:
                pieces = []
                cur = ""
                for w in sent.split(" "):
                    if cur and len(cur) + 1 + len(w) > max_chars:
                        pieces.append(cur)
                        cur = w
                    elif cur and re.search(r"[,;:]$", cur) and len(cur) > max_chars * 0.55:
                        pieces.append(cur)
                        cur = w
                    else:
                        cur = (cur + " " + w).strip()
                if cur:
                    pieces.append(cur)
            for j, piece in enumerate(pieces):
                is_last_piece = j == len(pieces) - 1
                is_last_sent = s_idx == len(sentences) - 1
                is_last_block = p_idx == len(blocks) - 1
                if is_last_block and is_last_sent and is_last_piece:
                    gap = 0.0
                elif is_last_sent and is_last_piece:
                    gap = GAP_PARAGRAPH
                elif is_last_piece:
                    gap = GAP_SENTENCE
                else:
                    gap = GAP_CHUNK
                out.append({"text": piece, "pause_after_s": gap, "paragraph": p_idx})
    return out


def resolve_voice_rights(provider_id: str, voice: Optional[str] = None,
                         obligations_met: bool = False) -> Dict[str, Any]:
    """Détermine la licence exacte et le droit de livraison commerciale d'une voix."""
    prov = get_provider(provider_id)
    status = prov["commercial_status"]
    lic = prov["license"]
    publishable = bool(prov.get("publishable"))
    for v in prov.get("voices") or []:
        if isinstance(v, dict) and v.get("id") == voice:
            status = v.get("commercial_status", status)
            lic = v.get("license", lic)
            break
    allowed = publishable and is_commercial_allowed(status, obligations_met=obligations_met)
    return {
        "provider_id": provider_id,
        "voice": voice,
        "license": lic,
        "commercial_status": status,
        "publishable": publishable,
        "commercial_allowed": allowed,
    }


def voice_tag_for_metadata(provider_id: str, commercial_status: str) -> str:
    if provider_id == "say":
        return "video-kit:voix-systeme-apple:usage-personnel-non-commercial"
    return f"video-kit:voix:{provider_id}:{commercial_status}"


def parse_voice_tag(comment_metadata: str) -> Optional[Dict[str, Any]]:
    text = comment_metadata or ""
    if "video-kit:voix-systeme-apple:usage-personnel-non-commercial" in text:
        return {"provider_id": "say", "commercial_status": "RESTRICTED", "publishable": False}
    m = re.search(r"video-kit:voix:([a-z0-9_-]+):(VERIFIED|CONDITIONAL|UNKNOWN|RESTRICTED|BLOCKED)", text)
    if m:
        st = m.group(2)
        return {"provider_id": m.group(1), "commercial_status": st, "publishable": st in ("VERIFIED", "CONDITIONAL")}
    return None


# ---------------------------------------------------------------------------- audio helpers
def _read_pcm48k(path: Path) -> array.array:
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SR:
            raise ValueError(f"{path} : WAV mono 16 bits {SR} Hz attendu")
        arr = array.array("h")
        arr.frombytes(w.readframes(w.getnframes()))
    return arr


def _write_pcm48k(path: Path, samples: array.array) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples.tobytes())


def _trim_to_pcm48k(raw_audio: Path, out_wav: Path) -> array.array:
    trim = ("silenceremove=start_periods=1:start_threshold=-55dB:start_silence=0.02,areverse,"
            "silenceremove=start_periods=1:start_threshold=-55dB:start_silence=0.02,areverse")
    rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw_audio),
                   "-af", trim, "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(out_wav)], timeout=300)
    if rc != 0:
        raise RuntimeError(f"conversion vocale ffmpeg impossible : {log.strip()[-200:]}")
    return _read_pcm48k(out_wav)


def _synth_segment_say(text: str, voice: str, work: Path, speed: float = 1.0) -> array.array:
    txt = work / "seg.txt"
    raw = work / "seg.aiff"
    out = work / "seg.wav"
    txt.write_text(text, encoding="utf-8")
    rate_wpm = max(90, min(360, int(round(175 * float(speed)))))
    rc, log = run(["say", "-v", voice, "-r", str(rate_wpm), "-f", str(txt), "-o", str(raw)], timeout=180)
    if rc != 0 or not raw.is_file():
        raise RuntimeError(f"say a échoué : {log.strip()[-200:]}")
    data = _trim_to_pcm48k(raw, out)
    for p in (txt, raw, out):
        p.unlink(missing_ok=True)
    return data


def _synth_segment_espeak(text: str, lang: str, voice: str, work: Path, speed: float = 1.0) -> array.array:
    raw = work / "seg_espeak.wav"
    out = work / "seg.wav"
    wpm = max(80, min(350, int(round(165 * float(speed)))))
    v = voice or ("fr" if lang.startswith("fr") else "en")
    rc, log = run(["espeak-ng", "-v", v, "-s", str(wpm), "-w", str(raw), text], timeout=120)
    if rc != 0 or not raw.is_file():
        raise RuntimeError(f"espeak-ng a échoué : {log.strip()[-200:]}")
    data = _trim_to_pcm48k(raw, out)
    for p in (raw, out):
        p.unlink(missing_ok=True)
    return data


def _synth_segment_piper(text: str, model_path: Path, work: Path, speed: float = 1.0) -> array.array:
    raw = work / "seg_piper.wav"
    out = work / "seg.wav"
    length_scale = round(1.0 / max(0.5, min(2.0, float(speed))), 3)
    piper_exe = trusted_which("piper")
    if not piper_exe:
        raise FileNotFoundError("binaire `piper` introuvable dans le PATH")
    import subprocess
    proc = subprocess.run(
        [piper_exe, "--model", str(model_path), "--length_scale", str(length_scale), "--output_file", str(raw)],
        input=text, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=180,
    )
    if proc.returncode != 0 or not raw.is_file():
        raise RuntimeError(f"piper a échoué : {proc.stderr.strip()[-200:]}")
    data = _trim_to_pcm48k(raw, out)
    for p in (raw, out):
        p.unlink(missing_ok=True)
    return data


def _synth_segment_kokoro(text: str, lang: str, voice: str, speed: float, work: Path, paths: Paths) -> array.array:
    vpy = paths.venv / "bin" / "python"
    if not vpy.exists():
        vpy = paths.venv / "Scripts" / "python.exe"
    mdl = paths.models / "kokoro" / "kokoro-v1.0.onnx"
    vbin = paths.models / "kokoro" / "voices-v1.0.bin"
    if not vpy.is_file() or not mdl.is_file() or not vbin.is_file():
        raise FileNotFoundError("kokoro-onnx ou modèles ~/.claude/models/kokoro manquants")
    raw = work / "seg_kokoro.wav"
    out = work / "seg.wav"
    klang = "fr-fr" if lang.startswith("fr") else "en-us"
    code = (
        "import sys, soundfile as sf; from kokoro_onnx import Kokoro; "
        "k=Kokoro(sys.argv[1], sys.argv[2]); "
        "samples, sr = k.create(sys.argv[3], voice=sys.argv[4], speed=float(sys.argv[5]), lang=sys.argv[6]); "
        "sf.write(sys.argv[7], samples, sr)"
    )
    rc, log = run([str(vpy), "-c", code, str(mdl), str(vbin), text, voice, str(speed), klang, str(raw)], timeout=300)
    if rc != 0 or not raw.is_file():
        raise RuntimeError(f"kokoro-onnx a échoué : {log.strip()[-200:]}")
    data = _trim_to_pcm48k(raw, out)
    for p in (raw, out):
        p.unlink(missing_ok=True)
    return data


def _mlx_audio_python(paths: Paths) -> Optional[Path]:
    env = os.environ.get("VIDEO_KIT_MLX_AUDIO_PYTHON")
    for c in ([Path(env)] if env else []) + [paths.claude / "mlx-audio-venv" / "bin" / "python",
                                             paths.claude / "voice-lab-venv" / "bin" / "python"]:
        if c.is_file():
            return c
    return None


def _mlx_snapshot(paths: Paths) -> Path:
    return (paths.models / "hf" / "hub" / ("models--" + MLX_TTS_MODEL.replace("/", "--")) / "snapshots"
            / MLX_TTS_REVISION)


def mlx_reference(voice: Optional[str], consent_proof: Optional[str]) -> Dict[str, Any]:
    """Référence d'une voix clonée : `<ref>.wav` + `<ref>.txt` (transcription exacte) + `<ref>.json` (origine).
    Une voix de personne réelle exige une preuve de consentement ; une voix synthétique conçue (VoiceDesign) non."""
    if not voice:
        raise ValueError("qwen3-tts-mlx : --voix <reference.wav> requis (échantillon de référence du personnage)")
    wav = Path(voice).expanduser().resolve()
    txt, meta = wav.with_suffix(".txt"), wav.with_suffix(".json")
    if not wav.is_file() or not txt.is_file():
        raise FileNotFoundError(f"référence vocale incomplète : {wav.name} + {txt.name} (transcription exacte) requis")
    origin = json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else {}
    if origin.get("origine") != "voix_synthetique_concue" and not (consent_proof or "").strip():
        raise VoicePermissionError("clonage refusé : référence d'une personne réelle sans preuve de consentement "
                                   "(ou déclarer `\"origine\": \"voix_synthetique_concue\"` dans " + meta.name + ")")
    h = hashlib.sha256(wav.read_bytes()).hexdigest()
    return {"wav": str(wav), "texte": txt.read_text(encoding="utf-8").strip(), "sha256": h, "origine": origin}


_MLX_SCRIPT = r"""
import json, sys
import numpy as np, soundfile as sf
from mlx_audio.tts.utils import load_model
job = json.load(open(sys.argv[1], encoding="utf-8"))
model = load_model(job["model_path"])
for it in job["items"]:
    res = list(model.generate(text=it["text"], ref_audio=job["ref_audio"], ref_text=job["ref_text"],
                              lang_code=job["lang"], verbose=False))
    audio = np.concatenate([np.asarray(r.audio, dtype=np.float32).reshape(-1) for r in res])
    sf.write(it["out"], audio, getattr(res[-1], "sample_rate", 24000))
"""


def _synth_segments_mlx(texts: Sequence[str], lang: str, ref: Dict[str, Any], work: Path,
                        paths: Paths) -> List[array.array]:
    py = _mlx_audio_python(paths)
    snap = _mlx_snapshot(paths)
    if py is None or not snap.is_dir():
        raise FileNotFoundError("qwen3-tts-mlx : Python mlx-audio ou poids absents (voir `video-kit voix fournisseurs`)")
    job = {"model_path": str(snap), "ref_audio": ref["wav"], "ref_text": ref["texte"],
           "lang": MLX_LANG.get(lang.split("-")[0], "auto"),
           "items": [{"text": t, "out": str(work / f"mlx-{i:03d}.wav")} for i, t in enumerate(texts)]}
    (work / "job.json").write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    (work / "mlx_tts.py").write_text(_MLX_SCRIPT, encoding="utf-8")
    env = {"HF_HOME": str(paths.models / "hf"), "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    rc, log = run([str(py), "-I", str(work / "mlx_tts.py"), str(work / "job.json")], timeout=1800, env=env)
    if rc != 0:
        raise RuntimeError(f"qwen3-tts-mlx a échoué : {log.strip()[-300:]}")
    return [_trim_to_pcm48k(Path(it["out"]), work / f"seg-{i:03d}.wav") for i, it in enumerate(job["items"])]


def _default_voice(provider_id: str, lang: str, voice: Optional[str]) -> str:
    return voice or (
        ("Thomas" if lang.startswith("fr") else "Samantha") if provider_id == "say"
        else ("ff_siwis" if (provider_id == "kokoro-onnx" and lang.startswith("fr")) else "af_heart")
    )


def _cache_key(provider_id: str, lang: str, chosen_voice: str, speed: float, lexicon: Optional[Dict[str, str]],
               text: str, mlx_ref: Optional[Dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps({
        "provider_id": provider_id, "lang": lang, "voice": chosen_voice,
        "speed": float(speed), "lexicon": lexicon or {}, "text": text,
        **({"reference_sha256": mlx_ref["sha256"], "modele": MLX_TTS_REVISION} if mlx_ref else {}),
    }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def synthesize_batch(items: Sequence[Dict[str, Any]], *, provider_id: str, lang: str = "fr",
                     use_cache: bool = True, paths: Optional[Paths] = None, **common: Any) -> List[Dict[str, Any]]:
    """Plusieurs répliques d'un film. Chaque élément : `text`, `out` et, au besoin, `voice`, `speed`, `lexicon`,
    `consent_proof`. Pour qwen3-tts-mlx, les répliques absentes du cache sont synthétisées en **un seul**
    chargement du modèle par voix de référence ; les autres fournisseurs passent réplique par réplique."""
    paths = paths or Paths()
    pre: Dict[int, List[array.array]] = {}
    if provider_id == "qwen3-tts-mlx":
        groups: Dict[str, List[Tuple[int, List[str]]]] = {}
        refs: Dict[str, Dict[str, Any]] = {}
        for n, it in enumerate(items):
            ref = mlx_reference(it.get("voice"), it.get("consent_proof"))
            key = _cache_key(provider_id, lang, _default_voice(provider_id, lang, it.get("voice")),
                             it.get("speed", 1.0), it.get("lexicon"), it["text"], ref)
            if use_cache and (paths.state_dir / "cache" / "voices" / key / "voice.wav").is_file():
                continue
            cues = [apply_pronunciation(c["text"], it.get("lexicon")) for c in split_paragraphs_and_cues(it["text"])]
            groups.setdefault(ref["sha256"], []).append((n, cues))
            refs[ref["sha256"]] = ref
        for sha, members in groups.items():
            work = paths.new_tmpdir("voice-batch-")
            flat = [c for _, cues in members for c in cues]
            try:
                segs = _synth_segments_mlx(flat, lang, refs[sha], work, paths)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            k = 0
            for n, cues in members:
                pre[n] = segs[k:k + len(cues)]
                k += len(cues)
    out = []
    for n, it in enumerate(items):
        kw = {k: it[k] for k in ("voice", "speed", "lexicon", "consent_proof") if it.get(k) is not None}
        out.append(synthesize(it["text"], Path(it["out"]), provider_id=provider_id, lang=lang, use_cache=use_cache,
                              paths=paths, _pre_segments=pre.get(n), **common, **kw))
    return out


def synthesize(
    text: str,
    out_wav: Path,
    *,
    provider_id: str = "say",
    lang: str = "fr",
    voice: Optional[str] = None,
    speed: float = 1.0,
    lexicon: Optional[Dict[str, str]] = None,
    commercial_target: bool = False,
    obligations_met: bool = False,
    custom_voice_sample: Optional[Path] = None,
    consent_proof: Optional[str] = None,
    allow_upload: bool = False,
    confirm: bool = False,
    budget: Optional[Dict[str, Any]] = None,
    estimated_cost: float = 0.0,
    model_path: Optional[Path] = None,
    use_cache: bool = True,
    paths: Optional[Paths] = None,
    _pre_segments: Optional[List[array.array]] = None,
) -> Dict[str, Any]:
    """Synthétise un texte avec contrôle des droits, cache déterministe, pauses naturelles et alignement des répliques.
    `_pre_segments` : segments déjà synthétisés par `synthesize_batch` (un seul chargement du modèle par film)."""
    paths = paths or Paths()
    prov = get_provider(provider_id)
    rights = resolve_voice_rights(provider_id, voice=voice, obligations_met=obligations_met)

    if custom_voice_sample is not None:
        if not consent_proof or not str(consent_proof).strip():
            raise VoicePermissionError("clonage vocal refusé : preuve de consentement explicite (--consentement) requise")
        if prov["local_or_remote"] == "remote" and not (allow_upload and confirm):
            raise VoicePermissionError("envoi d'échantillon vocal vers un fournisseur distant refusé sans --autoriser-envoi et --confirmer")

    if prov["local_or_remote"] == "remote":
        if not confirm:
            raise VoicePermissionError(f"fournisseur vocal distant ({provider_id}) : confirmation explicite (--confirmer) requise")
        if float(estimated_cost) > 0:
            b = budget or {}
            if not b.get("payant_autorise") or float(estimated_cost) > float(b.get("reste", 0.0)):
                raise VoicePermissionError("budget insuffisant ou nul pour ce fournisseur vocal payant")

    if commercial_target and not rights["commercial_allowed"]:
        raise VoicePermissionError(
            f"livraison commerciale bloquée : la voix {provider_id}/{voice or '-'} a le statut "
            f"{rights['commercial_status']} ({rights['license']})"
        )

    out_wav = Path(out_wav).expanduser().resolve()
    cues_src = split_paragraphs_and_cues(text)
    if not cues_src:
        raise ValueError("texte vide à synthétiser")

    chosen_voice = _default_voice(provider_id, lang, voice)
    mlx_ref = mlx_reference(voice, consent_proof) if provider_id == "qwen3-tts-mlx" else None
    cache_key = _cache_key(provider_id, lang, chosen_voice, speed, lexicon, text, mlx_ref)

    cache_dir = paths.state_dir / "cache" / "voices" / cache_key
    cached_wav = cache_dir / "voice.wav"
    cached_meta = cache_dir / "voice.provenance.json"
    if use_cache and cached_wav.is_file() and cached_meta.is_file():
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cached_wav, out_wav)
        meta = json.loads(cached_meta.read_text(encoding="utf-8"))
        meta = {**meta, "fichier": str(out_wav), "cache": True}
        Path(str(out_wav) + ".provenance.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return meta

    work = paths.new_tmpdir("voice-")
    t0 = time.monotonic()
    try:
        timeline_cues: List[Dict[str, Any]] = []
        pieces: List[Tuple[int, array.array]] = []
        t_cur = 0.0
        pre: List[array.array] = []
        if mlx_ref and _pre_segments is not None:
            if len(_pre_segments) != len(cues_src):
                raise RuntimeError("segments pré-synthétisés incohérents avec le découpage du texte")
            pre = list(_pre_segments)
        elif mlx_ref:  # un seul chargement du modèle pour toutes les phrases de la réplique
            pre = _synth_segments_mlx([apply_pronunciation(c["text"], lexicon) for c in cues_src], lang, mlx_ref,
                                      work, paths)
        for n_item, item in enumerate(cues_src):
            display_txt = item["text"]
            spoken_txt = apply_pronunciation(display_txt, lexicon)
            if mlx_ref:
                seg = pre[n_item]
            elif provider_id == "say":
                seg = _synth_segment_say(spoken_txt, chosen_voice, work, speed=speed)
            elif provider_id == "espeak-ng":
                seg = _synth_segment_espeak(spoken_txt, lang, chosen_voice, work, speed=speed)
            elif provider_id == "piper":
                if not model_path or not Path(model_path).is_file():
                    raise FileNotFoundError("chemin du modèle .onnx Piper requis (--modele)")
                seg = _synth_segment_piper(spoken_txt, Path(model_path), work, speed=speed)
            elif provider_id == "kokoro-onnx":
                seg = _synth_segment_kokoro(spoken_txt, lang, chosen_voice, speed, work, paths)
            elif provider_id == "voix-enregistree":
                raise ValueError("voix-enregistree utilise directement un fichier audio fourni par l'utilisateur")
            else:
                raise RuntimeError(f"fournisseur {provider_id} non exécutable hors ligne ici (configurer clé API + implémenter appel)")
            start_idx = int(round(t_cur * SR))
            pieces.append((start_idx, seg))
            dur = len(seg) / SR
            timeline_cues.append({
                "start": round(t_cur, 3),
                "end": round(t_cur + dur, 3),
                "text": display_txt,
                "spoken_text": spoken_txt,
                "paragraph": item["paragraph"],
            })
            t_cur += dur + item["pause_after_s"]

        total_samples = max((s + len(d) for s, d in pieces), default=0)
        mix = array.array("h", bytes(2 * total_samples))
        for s, d in pieces:
            mix[s:s + len(d)] = d
        _write_pcm48k(out_wav, mix)

        meta = {
            "provider_id": provider_id,
            "voice": chosen_voice,
            "language": lang,
            "speed": float(speed),
            "license": rights["license"],
            "commercial_status": rights["commercial_status"],
            "publishable": rights["publishable"],
            "commercial_allowed": rights["commercial_allowed"],
            "consent_proof": consent_proof,
            **({"reference": {"sha256": mlx_ref["sha256"], "origine": mlx_ref["origine"]},
                "modele": f"{MLX_TTS_MODEL}@{MLX_TTS_REVISION}",
                **({"avertissement": f"vitesse {speed} ignorée : qwen3-tts-mlx parle à son débit naturel"}
                   if abs(float(speed) - 1.0) > 1e-6 else {})} if mlx_ref else {}),
            "metadata_tag": voice_tag_for_metadata(provider_id, rights["commercial_status"]),
            "duration_s": round(total_samples / SR, 3),
            "latency_s": round(time.monotonic() - t0, 3),
            "estimated_cost": float(estimated_cost),
            "cues": timeline_cues,
            "fichier": str(out_wav),
            "cache": False,
            "date": now_iso(),
        }
        cache_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_wav, cached_wav)
        cached_meta.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        Path(str(out_wav) + ".provenance.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return meta
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_benchmark(provider_id: str, lang: Optional[str] = None, out_dir: Optional[Path] = None,
                  max_items: int = 5, paths: Optional[Paths] = None) -> Dict[str, Any]:
    """Exécute le benchmark FR/EN du Voice Studio en séparant strictement mesures auto et écoute humaine."""
    paths = paths or Paths()
    corpus = load_json(MANIFEST_DIR / "voice-benchmark-corpus.json").get("enonces") or []
    if lang:
        corpus = [e for e in corpus if e["lang"] == lang]
    corpus = corpus[:max(1, int(max_items))]
    work = Path(out_dir) if out_dir else paths.new_tmpdir("voice-bench-")
    work.mkdir(parents=True, exist_ok=True)

    avail = provider_availability(provider_id, paths)
    if not avail["disponible"]:
        return {
            "statut": "NOT_TESTED",
            "provider_id": provider_id,
            "raison": avail["disponibilite_detail"],
            "ecoute_humaine_imran": "NOT_TESTED (requiert évaluation humaine sur extraits anonymisés)",
            "resultats": [],
        }

    items = []
    for e in corpus:
        wav = work / f"{e['id']}.wav"
        r1 = synthesize(e["texte"], wav, provider_id=provider_id, lang=e["lang"], use_cache=False, paths=paths)
        r2 = synthesize(e["texte"], work / f"{e['id']}-r2.wav", provider_id=provider_id, lang=e["lang"], use_cache=False, paths=paths)
        stability = abs(r1["duration_s"] - r2["duration_s"])
        items.append({
            "id": e["id"],
            "lang": e["lang"],
            "categorie": e["categorie"],
            "audio_duree_s": r1["duration_s"],
            "latence_s": r1["latency_s"],
            "rtf": round(r1["latency_s"] / max(0.01, r1["duration_s"]), 3),
            "derive_duree_s": round(stability, 4),
            "commercial_status": r1["commercial_status"],
        })
    lat_med = sorted(i["latence_s"] for i in items)[len(items) // 2]
    return {
        "statut": "VERIFIED",
        "provider_id": provider_id,
        "echantillons": len(items),
        "latence_mediane_s": lat_med,
        "ecoute_humaine_imran": "NOT_TESTED (métrique automatique != qualité artistique ; écoute comparative requise)",
        "resultats": items,
    }
