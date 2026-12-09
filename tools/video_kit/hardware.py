"""Inventaire matériel, capacités FFmpeg/encodeurs vérifiées empiriquement et gestion de ressources."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .core import KIT_ROOT, Paths, Platform, now_iso, ram_gb, run, trusted_which

KEY_FILTERS = (
    "libvmaf", "ssim", "psnr", "ebur128", "afftdn", "arnndn",
    "silencedetect", "blackdetect", "freezedetect", "scdet",
    "deshake", "vidstabdetect", "minterpolate", "hqdn3d",
    "nlmeans", "cas", "unsharp", "scale", "drawtext", "subtitles",
)

CANDIDATE_HW_ENCODERS = (
    "h264_videotoolbox",
    "hevc_videotoolbox",
    "prores_videotoolbox",
    "h264_nvenc",
    "hevc_nvenc",
    "h264_qsv",
    "h264_vaapi",
    "h264_amf",
)

KEY_SW_ENCODERS = ("libx264", "libx265", "libsvtav1", "aac", "libopus")


def _cpu_brand() -> str:
    if sys.platform == "darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=5).strip()
            if out:
                return out
        except Exception:
            pass
    return platform.processor() or platform.machine()


def _disk_free_gb(path: Path) -> Optional[float]:
    try:
        target = path if path.exists() else Path.home()
        return round(shutil.disk_usage(target).free / (1024 ** 3), 2)
    except OSError:
        return None


def _version_line(cmd: List[str]) -> Optional[str]:
    exe = trusted_which(cmd[0])
    if not exe:
        return None
    rc, out = run([exe, *cmd[1:]], timeout=15)
    if rc != 0 and not out.strip():
        return None
    first = out.strip().splitlines()[0] if out.strip() else ""
    return first[:160] if first else "present"


def _ffmpeg_details(ffmpeg_exe: Optional[str], test_encoders: bool = True) -> Dict[str, Any]:
    if not ffmpeg_exe:
        return {"disponible": False, "filtres": {}, "encodeurs_logiciels": {}, "encodeurs_materiels": {}, "hwaccels": []}
    rc_v, out_v = run([ffmpeg_exe, "-version"], timeout=15)
    ver_line = out_v.splitlines()[0] if rc_v == 0 and out_v.strip() else None

    rc_hw, out_hw = run([ffmpeg_exe, "-hide_banner", "-hwaccels"], timeout=15)
    hwaccels = [l.strip() for l in out_hw.splitlines()[1:] if l.strip()] if rc_hw == 0 else []

    rc_f, out_f = run([ffmpeg_exe, "-hide_banner", "-filters"], timeout=20)
    avail_filters = set()
    if rc_f == 0:
        for line in out_f.splitlines():
            m = re.match(r"^\s*[T.S]{2,3}\s+([a-zA-Z0-9_]+)\s+", line)
            if m:
                avail_filters.add(m.group(1))
    filtres = {f: (f in avail_filters) for f in KEY_FILTERS}

    rc_e, out_e = run([ffmpeg_exe, "-hide_banner", "-encoders"], timeout=20)
    avail_enc = set()
    if rc_e == 0:
        for line in out_e.splitlines():
            m = re.match(r"^\s*[VAS][A-Za-z.]{5}\s+([a-zA-Z0-9_]+)\s+", line)
            if m:
                avail_enc.add(m.group(1))

    sw_enc = {e: (e in avail_enc) for e in KEY_SW_ENCODERS}
    hw_enc: Dict[str, Dict[str, Any]] = {}
    for enc in CANDIDATE_HW_ENCODERS:
        present = enc in avail_enc
        op = False
        note = "absent de cette compilation ffmpeg"
        if present:
            if test_encoders:
                rc_t, log_t = run([
                    ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=64x64:r=30:d=0.07",
                    "-frames:v", "2", "-c:v", enc, "-f", "null", "-",
                ], timeout=20)
                op = rc_t == 0
                note = "test micro-encodage 64x64 réussi (L5)" if op else f"échec test encodage : {log_t.strip()[-120:]}"
            else:
                note = "présent dans ffmpeg -encoders (non exécuté dans ce contrôle rapide)"
        hw_enc[enc] = {"present": present, "operationnel": op if test_encoders else None, "note": note}

    return {
        "disponible": True,
        "version": ver_line,
        "hwaccels": hwaccels,
        "filtres": filtres,
        "encodeurs_logiciels": sw_enc,
        "encodeurs_materiels": hw_enc,
    }


def _detect_creative_apps() -> Dict[str, bool]:
    apps = {
        "davinci_resolve": False,
        "blender": trusted_which("blender") is not None,
        "obs": False,
        "kdenlive": trusted_which("kdenlive") is not None,
        "final_cut_pro": False,
        "premiere_pro": False,
    }
    if sys.platform == "darwin":
        app_dirs = (Path("/Applications"), Path.home() / "Applications")
        names = {
            "davinci_resolve": ("DaVinci Resolve.app", "DaVinci Resolve"),
            "blender": ("Blender.app",),
            "obs": ("OBS.app",),
            "kdenlive": ("kdenlive.app",),
            "final_cut_pro": ("Final Cut Pro.app",),
            "premiere_pro": ("Adobe Premiere Pro 2025.app", "Adobe Premiere Pro 2026.app", "Adobe Premiere Pro 2024.app"),
        }
        for key, cands in names.items():
            if not apps[key]:
                apps[key] = any((base / cand).exists() for base in app_dirs for cand in cands)
    return apps


def recommended_concurrency(ram: Optional[float] = None) -> int:
    """Limite de concurrence sûre pour le montage/rendu selon la RAM disponible."""
    r = ram if ram is not None else ram_gb()
    if r is None or r <= 16.0:
        return 1
    return 2


def estimate_disk_budget(duration_s: float, width: int = 1920, height: int = 1080,
                         fps: float = 30.0, stages: int = 2) -> Dict[str, Any]:
    """Estime l'espace disque temporaire + sortie avant un traitement vidéo lourd (approximation conservatrice)."""
    pixels = max(1, int(width) * int(height))
    scale = pixels / (1920 * 1080)
    # Débit intermédiaire H.264 CRF 18 conservateur ~18 Mbps 1080p30 + marge WAV 48k stereo
    mb_per_s = 2.5 * scale * max(0.5, float(fps) / 30.0) + 0.2
    est_mb = round(max(1.0, float(duration_s) * mb_per_s * max(1, stages)), 1)
    return {"duree_s": round(float(duration_s), 2), "estime_mo": est_mb, "estime_go": round(est_mb / 1024.0, 3)}


def probe_hardware(paths: Optional[Paths] = None, test_encoders: bool = True) -> Dict[str, Any]:
    paths = paths or Paths()
    plat = Platform()
    ram = ram_gb()
    ffmpeg_exe = trusted_which("ffmpeg")
    ffprobe_exe = trusted_which("ffprobe")
    models = sorted(
        str(p.relative_to(paths.models))
        for p in (paths.models.rglob("*") if paths.models.is_dir() else [])
        if p.is_file() and not p.name.startswith(".")
    )
    cli_tools = {}
    for name, args in (
        ("python", [sys.executable, "--version"]),
        ("node", ["node", "--version"]),
        ("whisper_cli", ["whisper-cli", "--help"]),
        ("yt_dlp", ["yt-dlp", "--version"]),
        ("tesseract", ["tesseract", "--version"]),
        ("espeak_ng", ["espeak-ng", "--version"]),
        ("piper", ["piper", "--help"]),
        ("realesrgan_ncnn", ["realesrgan-ncnn-vulkan", "-h"]),
        ("rife_ncnn", ["rife-ncnn-vulkan", "-h"]),
        ("claude", ["claude", "--version"]),
        ("codex", ["codex", "--version"]),
        ("opencode", ["opencode", "--version"]),
    ):
        if name == "python":
            cli_tools[name] = platform.python_version()
        else:
            cli_tools[name] = _version_line(args)

    return {
        "date": now_iso(),
        "kit_version": __version__,
        "systeme": {
            "os": plat.os,
            "plateforme": platform.platform(),
            "arch": plat.arch,
            "cpu": _cpu_brand(),
            "coeurs_cpu": os.cpu_count(),
            "ram_go": ram,
            "memoire_unifiee": plat.is_apple_silicon,
            "gpu": plat.describe()["gpu"],
            "disque_libre_workspace_go": _disk_free_gb(KIT_ROOT),
            "disque_libre_home_go": _disk_free_gb(paths.home),
            "gestionnaire_paquets": plat.pm,
        },
        "recommandations_ressources": {
            "concurrence_max": recommended_concurrency(ram),
            "fallback_cpu": True,
            "note": "Un seul rendu lourd ou une seule transcription simultanée sur machine ≤ 16 Go RAM.",
        },
        "outils_cli": cli_tools,
        "ffmpeg": {
            **_ffmpeg_details(ffmpeg_exe, test_encoders=test_encoders),
            "ffprobe": ffprobe_exe is not None,
        },
        "modeles_locaux": models,
        "logiciels_montage_detectes": _detect_creative_apps(),
        "fournisseurs_ia_configures": {
            "openai_api": bool(os.environ.get("OPENAI_API_KEY")),
            "anthropic_api": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "gemini_api": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")),
            "elevenlabs_api": bool(os.environ.get("ELEVENLABS_API_KEY")),
            "heygen_api": bool(os.environ.get("HEYGEN_API_KEY")),
            "comfyui_url": os.environ.get("VIDEO_KIT_COMFYUI"),
        },
    }
