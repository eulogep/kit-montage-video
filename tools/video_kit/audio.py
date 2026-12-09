"""Audio : mesure de sonie, normalisation (deux passes), débruitage, ducking de la musique sous la voix.

Tout passe par ffmpeg (aucun modèle téléchargé). Les originaux ne sont jamais modifiés : chaque fonction écrit
un nouveau fichier. Les réglages par défaut sont ceux mesurés dans docs/BENCHMARKS.md (signaux synthétiques).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import run

def _codec_args(dst: Path) -> List[str]:
    ext = dst.suffix.lower()
    if ext in (".wav",):
        return ["-c:a", "pcm_s16le"]
    if ext in (".m4a", ".mp4", ".mov", ".aac"):
        return ["-c:a", "aac", "-b:a", "192k"]
    if ext == ".flac":
        return ["-c:a", "flac"]
    return []


def _video_copy(src: str, dst: Path) -> List[str]:
    """Si la destination est une vidéo, recopier le flux vidéo tel quel (aucune ré-encodage de l'image)."""
    return ["-map", "0:v?", "-c:v", "copy"] if dst.suffix.lower() in (".mp4", ".mov", ".mkv") else ["-vn"]


def measure(path: str, timeout: int = 3600) -> Dict[str, Optional[float]]:
    """Sonie intégrée (LUFS), plage de sonie (LU) et crête vraie (dBTP), norme EBU R128 via ffmpeg ebur128."""
    rc, out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null",
                   "-"], timeout=timeout)
    if rc != 0:
        raise ValueError(f"mesure impossible : {out.strip()[-300:]}")
    summary = out[out.rfind("Summary:"):]

    def grab(pattern: str) -> Optional[float]:
        m = re.search(pattern, summary)
        if not m:
            return None
        return float("-inf") if m.group(1) == "-inf" else float(m.group(1))
    return {"lufs": grab(r"I:\s+(-?[\d.]+|-inf) LUFS"), "lra": grab(r"LRA:\s+([\d.]+) LU"),
            "true_peak": grab(r"Peak:\s+(-?[\d.]+|-inf) dBFS")}


def normalize(src: str, dst: Path, target: float = -14.0, true_peak: float = -1.0, lra: float = 11.0,
              two_pass: bool = True, timeout: int = 3600) -> Dict[str, Any]:
    """Normalise la sonie. Deux passes (par défaut) : la première mesure, la seconde applique un gain linéaire
    quand c'est possible (dynamique préservée) ; une passe : correction dynamique, moins précise (mesuré)."""
    dst = Path(dst)
    base = f"loudnorm=I={target}:TP={true_peak}:LRA={lra}"
    measured: Dict[str, Any] = {}
    if two_pass:
        rc, out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", src, "-vn", "-af", base + ":print_format=json",
                       "-f", "null", "-"], timeout=timeout)
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", out)
        if rc != 0 or not m:
            raise ValueError(f"mesure loudnorm impossible : {out.strip()[-300:]}")
        measured = json.loads(m.group(0))
        if measured.get("input_i") in ("-inf", None):
            raise ValueError("piste silencieuse : rien à normaliser")
        flt = (f"{base}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
               f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
               f"offset={measured['target_offset']}:linear=true:print_format=json")
    else:
        flt = base + ":print_format=json"
    rc, out = run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", src, *_video_copy(src, dst), "-map", "0:a",
                   "-af", flt + ",aresample=48000", *_codec_args(dst), str(dst)], timeout=timeout)
    if rc != 0:
        raise ValueError(f"normalisation impossible : {out.strip()[-300:]}")
    m = re.search(r"\{[^{}]*\"normalization_type\"[^{}]*\}", out)
    info = json.loads(m.group(0)) if m else {}
    return {"passes": 2 if two_pass else 1, "type": info.get("normalization_type"), "mesure_entree": measured or None,
            "apres": measure(str(dst), timeout)}


def _sample_rate(path: str) -> int:
    rc, out = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                   "-of", "csv=p=0", path], timeout=60)
    try:
        return int(out.strip().splitlines()[0])
    except (ValueError, IndexError):
        raise ValueError(f"aucune piste audio lisible : {path}")


def filter_latency(flt: str, rate: int, timeout: int = 60) -> int:
    """Retard (en échantillons) qu'un filtre introduit, mesuré sur une impulsion. afftdn retarde de 25 ms avec
    ffmpeg 8 (mesuré) : sans compensation, le son débruité serait décalé de l'image."""
    import array
    import shutil
    import sys
    import tempfile
    import wave
    tmp = Path(tempfile.mkdtemp(prefix="video-kit-lat-"))
    try:
        out_wav = tmp / "impulsion.wav"
        rc, out = run(["ffmpeg", "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
                       f"aevalsrc='if(eq(n,{rate // 4}),0.9,0)':s={rate}:d=1", "-af", flt, "-ac", "1",
                       "-c:a", "pcm_s16le", str(out_wav)], timeout=timeout)
        if rc != 0:
            raise ValueError(f"filtre refusé : {out.strip()[-300:]}")
        with wave.open(str(out_wav), "rb") as w:
            data = array.array("h")
            data.frombytes(w.readframes(w.getnframes()))
        if sys.byteorder != "little":
            data.byteswap()
        if not data:
            return 0
        peak = max(range(len(data)), key=lambda k: abs(data[k]))
        return max(0, peak - rate // 4)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def denoise(src: str, dst: Path, reduction_db: float = 12.0, noise_floor_db: float = -50.0,
            sample: Optional[Tuple[float, float]] = None, timeout: int = 3600) -> Dict[str, Any]:
    """Débruitage spectral ffmpeg `afftdn`, retard du filtre compensé (synchronisation avec l'image conservée).
    `sample` = (début, fin) d'un passage de bruit seul (silence de la pièce) : le profil de bruit y est appris.
    Gain mesuré modeste sur bruit stationnaire (docs/BENCHMARKS.md) : à écouter avant de garder."""
    dst = Path(dst)
    flt = f"afftdn=nr={reduction_db}:nf={noise_floor_db}:tn=1"
    if sample:
        a, b = sample
        flt = (f"asendcmd=c='{a:.3f} afftdn sn start\\; {b:.3f} afftdn sn stop',"
               f"afftdn=nr={reduction_db}:nf={noise_floor_db}")
    rate = _sample_rate(src)
    lat = filter_latency(flt.split(",")[-1], rate)
    full = flt + (f",atrim=start_sample={lat},asetpts=PTS-STARTPTS,apad=pad_len={lat}" if lat else "")
    rc, out = run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", src, *_video_copy(src, dst), "-map", "0:a",
                   "-af", full, *_codec_args(dst), str(dst)], timeout=timeout)
    if rc != 0:
        raise ValueError(f"débruitage impossible : {out.strip()[-300:]}")
    return {"filtre": full, "retard_compense_echantillons": lat, "frequence": rate}


def duck(voice: str, music: str, dst: Path, music_gain_db: float = -6.0, threshold: float = 0.03,
         ratio: float = 8.0, attack_ms: float = 20.0, release_ms: float = 400.0, music_out: Optional[Path] = None,
         timeout: int = 3600) -> Dict[str, Any]:
    """Mixe voix + musique en baissant la musique quand la voix parle (sidechaincompress, clé = voix).
    La musique est bouclée ou coupée à la durée de la voix. `music_out` écrit aussi la musique atténuée seule
    (contrôle et mesures)."""
    dst = Path(dst)
    rc, out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", voice], timeout=60)
    try:
        dur = float(out.strip())
    except ValueError:
        raise ValueError(f"durée de la voix illisible : {voice}")
    flt = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=N/SR/TB,atrim=end={dur:.3f},"
           f"volume={music_gain_db}dB[m];"
           f"[0:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=N/SR/TB,asplit=2[v][key];"
           f"[m][key]sidechaincompress=threshold={threshold}:ratio={ratio}:attack={attack_ms}:release={release_ms}"
           f"{',asplit=2[md][mo]' if music_out else '[md]'};"
           f"[v][md]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[out]")
    extra = ["-map", "[mo]", *_codec_args(Path(music_out)), str(music_out)] if music_out else []
    rc, out = run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", voice, "-stream_loop", "-1", "-i", music,
                   "-filter_complex", flt, "-map", "[out]", *_codec_args(dst), str(dst), *extra], timeout=timeout)
    if rc != 0:
        raise ValueError(f"mixage impossible : {out.strip()[-300:]}")
    return {"filtre": flt}


def level_in(path: str, ranges: Sequence[Tuple[float, float]], timeout: int = 600) -> Optional[float]:
    """Niveau RMS moyen (dBFS) sur des plages de temps : sert aux mesures (bruit dans les pauses, etc.).
    Utilise `atrim` (exact à l'échantillon sur FFmpeg 6.x à 9.x ; `aselect` ignore les bornes sur certains WAV en 6.x)."""
    if not ranges:
        return None
    if len(ranges) == 1:
        a, b = ranges[0]
        cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
               f"atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,"
               "astats=measure_perchannel=none:measure_overall=RMS_level", "-f", "null", "-"]
    else:
        n = len(ranges)
        splits = "".join(f"[s{i}]" for i in range(n))
        trims = [f"[s{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[t{i}]" for i, (a, b) in enumerate(ranges)]
        concat = "".join(f"[t{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,astats=measure_perchannel=none:measure_overall=RMS_level[out]"
        flt = f"[0:a]asplit={n}{splits};" + ";".join(trims) + ";" + concat
        cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-filter_complex", flt,
               "-map", "[out]", "-f", "null", "-"]
    rc, out = run(cmd, timeout=timeout)
    m = re.findall(r"RMS level dB:\s+(-?[\d.]+|-inf)", out)
    if rc != 0 or not m:
        return None
    return float("-inf") if m[-1] == "-inf" else float(m[-1])
