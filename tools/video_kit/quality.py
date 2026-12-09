"""Qualité perceptuelle d'un export vidéo comparé à sa référence : VMAF (si libvmaf est compilé dans ffmpeg),
SSIM et PSNR, en un seul décodage par flux.

Aucun seuil n'est imposé par défaut (mesure seulement) : `--vmaf-min` ou `--ssim-min` dans `video-kit qc`
permet de déclencher une alerte en dessous d'une qualité attendue.
"""
from __future__ import annotations

import functools
import math
import re
from pathlib import Path
from typing import Any, Dict, Optional, Set

from .core import run, trusted_which


@functools.lru_cache(maxsize=4)
def _ffmpeg_filters(ffmpeg_exe: str) -> Set[str]:
    rc, out = run([ffmpeg_exe, "-hide_banner", "-filters"], timeout=30)
    if rc != 0:
        return set()
    names: Set[str] = set()
    for line in out.splitlines():
        m = re.match(r"^\s*[T.S]{2,3}\s+([a-zA-Z0-9_]+)\s+", line)
        if m:
            names.add(m.group(1))
    return names


def has_filter(name: str) -> bool:
    exe = trusted_which("ffmpeg")
    return bool(exe and name in _ffmpeg_filters(exe))


def _float_or_inf(token: str) -> Optional[float]:
    if token.lower() == "inf":
        return float("inf")
    try:
        return float(token)
    except ValueError:
        return None


def _serializable(val: Optional[float], ndigits: int = 4) -> Any:
    if val is None:
        return None
    if math.isinf(val):
        return "inf"
    return round(val, ndigits)


def compare_quality(distorted: Path, reference: Path, include_vmaf: bool = True,
                    timeout: int = 3600) -> Dict[str, Any]:
    """Compare `distorted` (export) à `reference` (source/master) : VMAF, SSIM et PSNR en une seule passe.
    Si les résolutions diffèrent, `distorted` est ramenée à la résolution de `reference` (bicubique) et le rapport
    indique `redimensionne: true`."""
    distorted = Path(distorted)
    reference = Path(reference)
    if not trusted_which("ffmpeg") or not trusted_which("ffprobe"):
        raise FileNotFoundError("ffmpeg/ffprobe introuvables")
    if not distorted.is_file():
        raise FileNotFoundError(f"vidéo introuvable : {distorted}")
    if not reference.is_file():
        raise FileNotFoundError(f"vidéo de référence introuvable : {reference}")

    from .timeline import media_info
    di = media_info(str(distorted))
    ri = media_info(str(reference))
    if not di.get("video") or not ri.get("video"):
        raise ValueError("les deux fichiers doivent contenir une piste vidéo")

    rw, rh = int(ri["width"]), int(ri["height"])
    dw, dh = int(di["width"]), int(di["height"])
    scaled = (dw, dh) != (rw, rh)
    ref_rate = ri.get("rate") or 30
    rate_str = f"{ref_rate.numerator}/{ref_rate.denominator}" if hasattr(ref_rate, "numerator") else str(ref_rate)
    vmaf_avail = has_filter("libvmaf")
    use_vmaf = bool(include_vmaf and vmaf_avail)

    # Normalisation cadence + base de temps (AVTB) + PTS par numéro d'image : indispensable entre conteneurs
    # différents (.mkv tb=1/1000 vs .mp4 tb=1/15360), sinon framesync décale les images et fausse le VMAF.
    sync = f"fps={rate_str},format=yuv420p,settb=AVTB,setpts=N/({rate_str}*TB)"
    d_chain = (f"scale={rw}:{rh}:flags=bicubic," if scaled else "") + sync
    r_chain = sync
    if use_vmaf:
        flt = (f"[0:v]{d_chain},split=3[d1][d2][d3];"
               f"[1:v]{r_chain},split=3[r1][r2][r3];"
               f"[d1][r1]libvmaf=shortest=1:eof_action=endall;"
               f"[d2][r2]ssim=shortest=1:eof_action=endall;"
               f"[d3][r3]psnr=shortest=1:eof_action=endall")
    else:
        flt = (f"[0:v]{d_chain},split=2[d1][d2];"
               f"[1:v]{r_chain},split=2[r1][r2];"
               f"[d1][r1]ssim=shortest=1:eof_action=endall;"
               f"[d2][r2]psnr=shortest=1:eof_action=endall")

    rc, out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(distorted), "-i", str(reference),
                   "-lavfi", flt, "-f", "null", "-"], timeout=timeout)
    if rc != 0:
        raise ValueError(f"mesure de qualité impossible : {out.strip()[-300:]}")

    vmaf_m = re.search(r"VMAF score:\s*([\d.]+)", out)
    ssim_m = re.search(r"SSIM\s+.*?All:([\d.]+)\s*\(([\d.]+|inf)\)", out)
    psnr_m = re.search(r"PSNR\s+.*?average:([\d.]+|inf)\s+min:([\d.]+|inf)\s+max:([\d.]+|inf)", out)
    if not ssim_m or not psnr_m:
        raise ValueError(f"sortie SSIM/PSNR illisible : {out.strip()[-300:]}")

    vmaf = round(float(vmaf_m.group(1)), 3) if vmaf_m else None
    ssim = round(float(ssim_m.group(1)), 6)
    ssim_db = _serializable(_float_or_inf(ssim_m.group(2)), 2)
    psnr = _serializable(_float_or_inf(psnr_m.group(1)), 2)
    psnr_min = _serializable(_float_or_inf(psnr_m.group(2)), 2)
    psnr_max = _serializable(_float_or_inf(psnr_m.group(3)), 2)

    return {
        "reference": str(reference),
        "vmaf": vmaf,
        "vmaf_disponible": vmaf_avail,
        "ssim": ssim,
        "ssim_db": ssim_db,
        "psnr_db": psnr,
        "psnr_min_db": psnr_min,
        "psnr_max_db": psnr_max,
        "resolution_testee": f"{dw}x{dh}",
        "resolution_reference": f"{rw}x{rh}",
        "redimensionne": scaled,
        "ecart_duree_s": round(abs(di["duration"] - ri["duration"]), 3),
    }
