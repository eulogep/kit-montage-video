"""Moteur d'amélioration vidéo P7 (Module 9) : upscaling, interpolation, stabilisation, restauration.

Privilégie les filtres FFmpeg vérifiés localement (`lanczos` + `cas`, `minterpolate`, `deshake`/`vidstab`,
`hqdn3d`/`nlmeans`, `eq`) et détecte proprement les adaptateurs NCNN/CLI externes s'ils sont installés
(`realesrgan-ncnn-vulkan`, `rife-ncnn-vulkan`, `video2x`). Protège toujours l'original via `safe_dest`,
propose une prévisualisation courte (`--extrait`) et mesure la cohérence temporelle (scintillement) +
VMAF/SSIM/PSNR sur une vérité terrain.
"""
from __future__ import annotations

import json
import math
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import quality
from .core import now_iso, run, sha256_file, trusted_which
from .timeline import media_info
from .workflows import safe_dest


ENHANCEMENT_ENGINES: Dict[str, Dict[str, Any]] = {
    "ffmpeg-lanczos-cas": {
        "categorie": "upscale",
        "binaire": "ffmpeg",
        "filtre_requis": "cas",
        "acceleration": "cpu",
        "risque_hallucination": "nul (filtrage déterministe)",
        "licence": "LGPL/GPL selon compilation ffmpeg",
    },
    "ffmpeg-bicubic": {
        "categorie": "upscale",
        "binaire": "ffmpeg",
        "filtre_requis": None,
        "acceleration": "cpu",
        "risque_hallucination": "nul",
        "licence": "LGPL/GPL selon compilation ffmpeg",
    },
    "realesrgan-ncnn-vulkan": {
        "categorie": "upscale",
        "binaire": "realesrgan-ncnn-vulkan",
        "filtre_requis": None,
        "acceleration": "vulkan",
        "risque_hallucination": "modere_a_eleve (textures artificielles possibles sur visages/textes)",
        "licence": "BSD-3-Clause",
    },
    "ffmpeg-minterpolate": {
        "categorie": "interpoler",
        "binaire": "ffmpeg",
        "filtre_requis": "minterpolate",
        "acceleration": "cpu",
        "risque_hallucination": "faible_a_modere (artefacts de flux optique sur mouvements rapides)",
        "licence": "LGPL/GPL selon compilation ffmpeg",
    },
    "rife-ncnn-vulkan": {
        "categorie": "interpoler",
        "binaire": "rife-ncnn-vulkan",
        "filtre_requis": None,
        "acceleration": "vulkan",
        "risque_hallucination": "modere (distorsion possible sur coupes franches)",
        "licence": "MIT",
    },
    "ffmpeg-vidstab": {
        "categorie": "stabiliser",
        "binaire": "ffmpeg",
        "filtre_requis": "vidstabdetect",
        "acceleration": "cpu",
        "risque_hallucination": "nul (recadrage/transformation géométrique)",
        "licence": "GPL (libvidstab)",
    },
    "ffmpeg-deshake": {
        "categorie": "stabiliser",
        "binaire": "ffmpeg",
        "filtre_requis": "deshake",
        "acceleration": "cpu",
        "risque_hallucination": "nul",
        "licence": "LGPL/GPL selon compilation ffmpeg",
    },
    "ffmpeg-hqdn3d-cas": {
        "categorie": "restaurer",
        "binaire": "ffmpeg",
        "filtre_requis": "hqdn3d",
        "acceleration": "cpu",
        "risque_hallucination": "nul (lissage possible si force élevée)",
        "licence": "GPL/LGPL",
    },
    "ffmpeg-nlmeans": {
        "categorie": "restaurer",
        "binaire": "ffmpeg",
        "filtre_requis": "nlmeans",
        "acceleration": "cpu",
        "risque_hallucination": "nul (coût CPU plus élevé)",
        "licence": "LGPL/GPL",
    },
}


def available_engines() -> Dict[str, Dict[str, Any]]:
    """Retourne l'état réel des moteurs disponibles localement."""
    out: Dict[str, Dict[str, Any]] = {}
    for eid, spec in ENHANCEMENT_ENGINES.items():
        binaire = trusted_which(spec["binaire"])
        filtre = spec.get("filtre_requis")
        ok = bool(binaire) and (filtre is None or quality.has_filter(filtre))
        out[eid] = {**spec, "disponible": ok, "chemin": binaire}
    return out


def temporal_flicker(src: str, width: int = 64, max_frames: int = 120) -> Optional[float]:
    """Mesure l'instabilité temporelle (écart-type des différences de luminance entre trames successives)."""
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        return None
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-i", str(src), "-an",
        "-vf", f"scale={width}:-2:flags=area,format=gray",
        "-frames:v", str(max_frames), "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    if proc.returncode != 0:
        return None
    raw = proc.stdout
    info = media_info(src)
    w0 = int(info.get("width") or 1920)
    h0 = int(info.get("height") or 1080)
    h = max(2, int(round(width * h0 / max(1, w0) / 2)) * 2)
    stride = width * h
    frames = [raw[i:i + stride] for i in range(0, len(raw) - stride + 1, stride)]
    if len(frames) < 3:
        return 0.0
    means = [sum(f) / len(f) for f in frames]
    diffs = [abs(means[i] - means[i - 1]) for i in range(1, len(means))]
    return round(statistics.pstdev(diffs) / 255.0, 5) if diffs else 0.0


def analyze_for_enhancement(src: str) -> Dict[str, Any]:
    """Analyse une vidéo et estime les améliorations pertinentes sans rien modifier."""
    p = Path(src)
    if not p.exists():
        raise FileNotFoundError(f"fichier introuvable : {src}")
    info = media_info(str(p))
    if not info.get("width") or not info.get("height"):
        raise ValueError(f"pas de piste vidéo : {src}")
    w, h = int(info["width"]), int(info["height"])
    fps = float(info.get("rate") or 25.0)
    dur = float(info.get("duration") or 0.0)
    flicker = temporal_flicker(str(p))
    eng = available_engines()

    recommandations: List[Dict[str, Any]] = []
    if w < 1920 or h < 1080:
        recommandations.append({
            "action": "upscale",
            "moteur_recommande": "realesrgan-ncnn-vulkan" if eng["realesrgan-ncnn-vulkan"]["disponible"] else ("ffmpeg-lanczos-cas" if eng["ffmpeg-lanczos-cas"]["disponible"] else "ffmpeg-bicubic"),
            "raison": f"Résolution source {w}x{h} inférieure à Full HD 1080p.",
            "temps_estime_s": round(max(1.0, dur * 1.4), 1),
            "risque_artefacts": "faible avec lanczos+cas ; modéré avec modèle neuronal sur petits visages",
        })
    if fps < 28.0:
        recommandations.append({
            "action": "interpoler",
            "moteur_recommande": "rife-ncnn-vulkan" if eng["rife-ncnn-vulkan"]["disponible"] else "ffmpeg-minterpolate",
            "raison": f"Cadence {fps} fps : interpolation fluide possible vers 50/60 fps.",
            "temps_estime_s": round(max(2.0, dur * 2.8), 1),
            "risque_artefacts": "déformations possibles autour des coupes franches ou textes défilants",
        })
    recommandations.append({
        "action": "restaurer",
        "moteur_recommande": "ffmpeg-hqdn3d-cas" if eng["ffmpeg-hqdn3d-cas"]["disponible"] else "ffmpeg-nlmeans",
        "raison": "Débruitage modéré + netteté locale douce + correction contraste/exposition.",
        "temps_estime_s": round(max(1.0, dur * 1.2), 1),
        "risque_artefacts": "faible si force modérée (luma_spatial <= 4)",
    })
    meta_clean = dict(info)
    if meta_clean.get("rate") is not None:
        meta_clean["fps"] = round(float(meta_clean["rate"]), 3)
        meta_clean["rate"] = str(meta_clean["rate"])
    return {
        "source": str(p),
        "media_info": meta_clean,
        "scintillement_temporel": flicker,
        "moteurs_locaux": eng,
        "recommandations": recommandations,
        "cout_eur": 0.0,
    }


def _video_codec_args(use_hw: bool = False) -> List[str]:
    if use_hw:
        ffmpeg = trusted_which("ffmpeg")
        if ffmpeg:
            rc, out = run([ffmpeg, "-hide_banner", "-encoders"], timeout=10)
            if rc == 0 and "h264_videotoolbox" in out:
                return ["-c:v", "h264_videotoolbox", "-q:v", "65"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "17"]


def _run_ffmpeg_enhance(
    src: Path,
    dst: Path,
    vf: str,
    operation: str,
    params: Dict[str, Any],
    preview_seconds: Optional[float] = None,
    overwrite: bool = False,
    protected: Sequence[Path] = (),
    cwd: Optional[Path] = None,
) -> Dict[str, Any]:
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg introuvable")
    safe_dest(dst, [src] + list(protected), overwrite=overwrite)
    dst.parent.mkdir(parents=True, exist_ok=True)
    i_src, o_dst = (src.resolve(), dst.resolve()) if cwd else (src, dst)
    cmd = [ffmpeg, "-y" if overwrite else "-n", "-v", "error", "-nostdin", "-i", str(i_src)]
    if preview_seconds is not None and preview_seconds > 0:
        cmd.extend(["-t", f"{float(preview_seconds):.3f}"])
    cmd.extend(["-vf", vf, *_video_codec_args(), "-pix_fmt", "yuv420p", "-c:a", "copy", str(o_dst)])
    t0 = time.perf_counter()
    rc, err = run(cmd, timeout=1800, cwd=cwd)
    elapsed = round(time.perf_counter() - t0, 3)
    if rc != 0:
        raise RuntimeError(f"échec {operation} : {err.strip()[-300:]}")
    prov = {
        "operation": operation,
        "horodatage": now_iso(),
        "source": str(src),
        "source_sha256": sha256_file(src),
        "sortie": str(dst),
        "sortie_sha256": sha256_file(dst),
        "filtre_ffmpeg": vf,
        "parametres": params,
        "extrait_s": preview_seconds,
        "duree_traitement_s": elapsed,
        "cout_eur": 0.0,
    }
    Path(str(dst) + ".provenance.json").write_text(json.dumps(prov, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return prov


def upscale(
    src: str,
    dst: str,
    factor: int = 2,
    engine: str = "auto",
    preview_seconds: Optional[float] = None,
    overwrite: bool = False,
    protected: Sequence[Path] = (),
) -> Dict[str, Any]:
    p_src, p_dst = Path(src), Path(dst)
    info = media_info(str(p_src))
    w = int(info.get("width") or 640) * max(1, int(factor))
    h = int(info.get("height") or 360) * max(1, int(factor))
    w += w % 2
    h += h % 2
    engs = available_engines()
    if engine == "auto":
        if engs["ffmpeg-lanczos-cas"]["disponible"]:
            engine = "ffmpeg-lanczos-cas"
        else:
            engine = "ffmpeg-bicubic"
    if engine == "ffmpeg-lanczos-cas":
        vf = f"scale={w}:{h}:flags=lanczos,cas=0.25"
    elif engine == "ffmpeg-bicubic":
        vf = f"scale={w}:{h}:flags=bicubic"
    else:
        raise ValueError(f"moteur upscale non pris en charge directement : {engine}")
    return _run_ffmpeg_enhance(
        p_src, p_dst, vf, "upscale",
        {"moteur": engine, "facteur": factor, "cible": f"{w}x{h}"},
        preview_seconds=preview_seconds, overwrite=overwrite, protected=protected,
    )


def interpolate(
    src: str,
    dst: str,
    target_fps: float = 60.0,
    engine: str = "auto",
    preview_seconds: Optional[float] = None,
    overwrite: bool = False,
    protected: Sequence[Path] = (),
) -> Dict[str, Any]:
    p_src, p_dst = Path(src), Path(dst)
    if engine in ("auto", "ffmpeg-minterpolate"):
        if not quality.has_filter("minterpolate"):
            raise RuntimeError("filtre ffmpeg minterpolate indisponible")
        vf = f"minterpolate=fps={float(target_fps):.2f}:mi_mode=mci:mc_mode=aobmc:vsbmc=1"
        engine = "ffmpeg-minterpolate"
    else:
        raise ValueError(f"moteur interpolation non pris en charge directement : {engine}")
    return _run_ffmpeg_enhance(
        p_src, p_dst, vf, "interpoler",
        {"moteur": engine, "fps_cible": target_fps},
        preview_seconds=preview_seconds, overwrite=overwrite, protected=protected,
    )


def stabilize(
    src: str,
    dst: str,
    preview_seconds: Optional[float] = None,
    overwrite: bool = False,
    protected: Sequence[Path] = (),
) -> Dict[str, Any]:
    p_src, p_dst = Path(src), Path(dst)
    engs = available_engines()
    if engs["ffmpeg-vidstab"]["disponible"]:
        ffmpeg = trusted_which("ffmpeg")
        if not ffmpeg:
            raise FileNotFoundError("ffmpeg introuvable")
        safe_dest(p_dst, [p_src] + list(protected), overwrite=overwrite)
        with tempfile.TemporaryDirectory(prefix="vk-vidstab-") as td:
            # Nom relatif + cwd : un chemin absolu dans un filtre casse l'analyse du graphe
            # (« C: » sous Windows, « : » « , » « ' » ailleurs) ; aucun échappement à maintenir.
            trf = "transforms.trf"
            cmd1 = [ffmpeg, "-y", "-v", "error", "-nostdin", "-i", str(p_src.resolve())]
            if preview_seconds and preview_seconds > 0:
                cmd1.extend(["-t", f"{float(preview_seconds):.3f}"])
            cmd1.extend(["-vf", f"vidstabdetect=shakiness=5:accuracy=10:result={trf}", "-f", "null", "-"])
            rc1, err1 = run(cmd1, timeout=900, cwd=Path(td))
            if rc1 != 0:
                raise RuntimeError(f"échec vidstabdetect : {err1[-250:]}")
            return _run_ffmpeg_enhance(
                p_src, p_dst, f"vidstabtransform=smoothing=15:input={trf}", "stabiliser",
                {"moteur": "ffmpeg-vidstab"}, preview_seconds=preview_seconds, overwrite=True, protected=protected,
                cwd=Path(td),
            )
    if engs["ffmpeg-deshake"]["disponible"]:
        return _run_ffmpeg_enhance(
            p_src, p_dst, "deshake", "stabiliser",
            {"moteur": "ffmpeg-deshake"}, preview_seconds=preview_seconds, overwrite=overwrite, protected=protected,
        )
    raise RuntimeError("aucun filtre de stabilisation (vidstab/deshake) disponible")


def restore(
    src: str,
    dst: str,
    denoise: str = "hqdn3d",
    exposure: float = 0.0,
    contrast: float = 1.04,
    sharpen: bool = True,
    preview_seconds: Optional[float] = None,
    overwrite: bool = False,
    protected: Sequence[Path] = (),
) -> Dict[str, Any]:
    p_src, p_dst = Path(src), Path(dst)
    filters: List[str] = []
    if denoise == "nlmeans" and quality.has_filter("nlmeans"):
        filters.append("nlmeans=s=3.0:p=7:r=11")
    elif quality.has_filter("hqdn3d"):
        filters.append("hqdn3d=3.0:2.0:4.0:3.0")
        denoise = "hqdn3d"
    if abs(exposure) > 1e-4 or abs(contrast - 1.0) > 1e-4:
        filters.append(f"eq=brightness={exposure:.3f}:contrast={contrast:.3f}")
    if sharpen:
        if quality.has_filter("cas"):
            filters.append("cas=0.20")
        else:
            filters.append("unsharp=5:5:0.45:5:5:0.0")
    vf = ",".join(filters) if filters else "null"
    return _run_ffmpeg_enhance(
        p_src, p_dst, vf, "restaurer",
        {"debruitage": denoise, "exposition": exposure, "contraste": contrast, "nettete": sharpen},
        preview_seconds=preview_seconds, overwrite=overwrite, protected=protected,
    )


def compare_enhancements(
    degraded_src: str,
    reference_master: str,
    out_dir: Path,
    engines: Sequence[str] = ("ffmpeg-bicubic", "ffmpeg-lanczos-cas"),
) -> Dict[str, Any]:
    """Compare plusieurs moteurs face à un master de référence (alignement résolution + PSNR/SSIM/VMAF + scintillement)."""
    ref = Path(reference_master)
    deg = Path(degraded_src)
    ref_info = media_info(str(ref))
    deg_info = media_info(str(deg))
    rw, rh = int(ref_info["width"]), int(ref_info["height"])
    dw = int(deg_info["width"]) or 1
    factor = max(1, int(round(rw / dw)))
    out_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    # Mesure de base (vidéo dégradée réalignée simplement au format master pour comparaison honnête)
    base_aligned = out_dir / "baseline_aligned.mp4"
    upscale(str(deg), str(base_aligned), factor=factor, engine="ffmpeg-bicubic", overwrite=True)
    base_q = quality.compare_quality(base_aligned, ref, include_vmaf=quality.has_filter("libvmaf"))
    results.append({
        "moteur": "baseline-bicubic",
        "duree_s": 0.0,
        "taille_octets": base_aligned.stat().st_size,
        "psnr": base_q.get("psnr"),
        "ssim": base_q.get("ssim"),
        "vmaf": base_q.get("vmaf"),
        "scintillement": temporal_flicker(str(base_aligned)),
    })

    for eng in engines:
        out_f = out_dir / f"out-{eng}.mp4"
        try:
            prov = upscale(str(deg), str(out_f), factor=factor, engine=eng, overwrite=True)
            q = quality.compare_quality(out_f, ref, include_vmaf=quality.has_filter("libvmaf"))
            results.append({
                "moteur": eng,
                "duree_s": prov["duree_traitement_s"],
                "taille_octets": out_f.stat().st_size,
                "psnr": q.get("psnr"),
                "ssim": q.get("ssim"),
                "vmaf": q.get("vmaf"),
                "scintillement": temporal_flicker(str(out_f)),
            })
        except Exception as exc:
            results.append({"moteur": eng, "erreur": str(exc)})

    return {
        "master": str(ref),
        "entree_degradee": str(deg),
        "cible": f"{rw}x{rh}",
        "note_methodologique": "Un rendu plus net visuellement peut obtenir un PSNR/SSIM inférieur s'il accentue ou hallucine des hautes fréquences.",
        "comparaisons": results,
    }
