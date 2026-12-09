"""Contrôle qualité d'un export vidéo (indépendant du moteur de rendu).

Un seul passage ffmpeg (blackdetect, freezedetect, ebur128) + ffprobe + lecture du .srt.
Chaque vérification a un niveau : « critique » (bloque la livraison), « alerte » ou « info ».
Code de sortie : 0 conforme, 1 alertes seulement, 2 au moins un point critique.

Limites connues (documentées dans docs/TEST_REPORT.md) : les sous-titres incrustés dans l'image ne sont pas lus
(pas d'OCR ici) ; la synchronisation labiale n'est pas mesurée (seul l'écart de durée et de départ entre pistes l'est).
"""
from __future__ import annotations

import json
import re
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import run, trusted_which

CRITICAL, WARNING, INFO = "critique", "alerte", "info"

PRESETS: Dict[str, Dict[str, Any]] = {
    "youtube": {"video_codec": "h264", "audio_codec": "aac", "pix_fmt": "yuv420p", "loudness_lufs": -14,
                "require_audio": True},
    "shorts": {"aspect": "9:16", "max_duration": 180, "video_codec": "h264", "audio_codec": "aac",
               "pix_fmt": "yuv420p", "loudness_lufs": -14, "require_audio": True},
    "tiktok": {"aspect": "9:16", "video_codec": "h264", "audio_codec": "aac", "pix_fmt": "yuv420p",
               "loudness_lufs": -14, "require_audio": True},
}


class Report:
    def __init__(self, path: Path):
        self.path = path
        self.checks: List[Dict[str, Any]] = []
        self.measures: Dict[str, Any] = {}

    def add(self, check: str, ok: bool, level: str, detail: str) -> None:
        self.checks.append({"check": check, "ok": ok, "level": level, "detail": detail})

    @property
    def critical(self) -> List[Dict[str, Any]]:
        return [c for c in self.checks if not c["ok"] and c["level"] == CRITICAL]

    @property
    def warnings(self) -> List[Dict[str, Any]]:
        return [c for c in self.checks if not c["ok"] and c["level"] == WARNING]

    @property
    def exit_code(self) -> int:
        return 2 if self.critical else (1 if self.warnings else 0)

    @property
    def verdict(self) -> str:
        return {0: "CONFORME", 1: "CONFORME AVEC ALERTES", 2: "NON CONFORME — ne pas livrer"}[self.exit_code]

    def to_dict(self) -> Dict[str, Any]:
        return {"file": str(self.path), "verdict": self.verdict, "exit_code": self.exit_code,
                "measures": self.measures, "checks": self.checks}

    def to_text(self) -> str:
        sym = {True: "✓", False: "✗"}
        lines = [f"Contrôle qualité : {self.path.name} → {self.verdict}"]
        m = self.measures
        if m.get("duration") is not None:
            lines.append(f"  {m.get('width')}×{m.get('height')} · {m.get('fps')} i/s · {m.get('video_codec')}/"
                         f"{m.get('audio_codec')} · {m['duration']:.2f} s · {m.get('integrated_lufs')} LUFS · "
                         f"crête vraie {m.get('true_peak_dbtp')} dBTP")
        for c in self.checks:
            tag = "" if c["ok"] else f" [{c['level']}]"
            lines.append(f"  {sym[c['ok']]} {c['check']}{tag} : {c['detail']}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------
def probe(path: Path) -> Optional[Dict[str, Any]]:
    rc, out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                  timeout=120)
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def _fps(stream: Dict[str, Any]) -> Optional[float]:
    for key in ("avg_frame_rate", "r_frame_rate"):
        val = stream.get(key)
        if val and val != "0/0":
            try:
                return round(float(Fraction(val)), 3)
            except (ValueError, ZeroDivisionError):
                continue
    return None


def analyse_signal(path: Path, has_video: bool, has_audio: bool) -> Dict[str, Any]:
    """Un seul décodage : écrans noirs, images figées, sonie EBU R128 et crête vraie."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path)]
    if has_video:
        # pic_th=0.999 : avec la valeur par défaut (0.98), un titre clair sur fond noir (< 2 % de pixels clairs)
        # était classé « noir » — faux positif constaté sur un vrai rendu HyperFrames (docs/TEST_REPORT.md).
        cmd += ["-vf", "blackdetect=d=0.5:pix_th=0.10:pic_th=0.999,freezedetect=n=0.003:d=2"]
    else:
        cmd += ["-vn"]
    if has_audio:
        cmd += ["-af", "ebur128=peak=true"]
    else:
        cmd += ["-an"]
    cmd += ["-f", "null", "-"]
    rc, out = run(cmd, timeout=3600)
    res: Dict[str, Any] = {"decode_ok": rc == 0, "decode_errors": []}
    if rc != 0:
        res["decode_errors"].append(out.strip().splitlines()[-1] if out.strip() else f"code {rc}")
    res["decode_errors"] += [l.strip() for l in out.splitlines()
                             if re.search(r"(error while decoding|Invalid data found|corrupt)", l, re.I)][:5]
    res["black"] = [(float(a), float(b)) for a, b in
                    re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", out)]
    starts = [float(x) for x in re.findall(r"lavfi\.freezedetect\.freeze_start: ([\d.]+)", out)]
    ends = [float(x) for x in re.findall(r"lavfi\.freezedetect\.freeze_end: ([\d.]+)", out)]
    res["freeze"] = list(zip(starts, ends + [None] * (len(starts) - len(ends))))
    summary = out[out.rfind("Summary:"):] if "Summary:" in out else ""
    m = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)
    res["integrated_lufs"] = (None if not m else (float("-inf") if m.group(1) == "-inf" else float(m.group(1))))
    m = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    res["true_peak_dbtp"] = (None if not m else (float("-inf") if m.group(1) == "-inf" else float(m.group(1))))
    m = re.search(r"LRA:\s+([\d.]+) LU", summary)
    res["lra"] = float(m.group(1)) if m else None
    return res


# ---------------------------------------------------------------------------------------------------
SRT_TIME = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{3})")


def parse_srt(path: Path) -> List[Dict[str, Any]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.split("\n")
        for i, line in enumerate(lines):
            m = SRT_TIME.search(line)
            if m:
                g = [int(x) for x in m.groups()]
                start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                cues.append({"start": start, "end": end, "lines": [l for l in lines[i + 1:] if l.strip()]})
                break
    return cues


def check_subtitles(rep: Report, srt: Path, duration: Optional[float], max_chars: int = 42,
                    max_cps: float = 20.0) -> None:
    if not srt.exists():
        rep.add("sous-titres", False, CRITICAL, f"fichier introuvable : {srt}")
        return
    cues = parse_srt(srt)
    if not cues:
        rep.add("sous-titres", False, CRITICAL, "aucune réplique lisible dans le .srt")
        return
    rep.measures["subtitle_cues"] = len(cues)
    bad_order = [i + 1 for i, c in enumerate(cues) if c["end"] <= c["start"]]
    overlaps = [i + 1 for i in range(1, len(cues)) if cues[i]["start"] < cues[i - 1]["end"] - 0.001]
    rep.add("sous-titres : minutage", not bad_order, CRITICAL,
            "durées positives" if not bad_order else f"fin ≤ début aux répliques {bad_order[:5]}")
    rep.add("sous-titres : chevauchements", not overlaps, WARNING,
            "aucun" if not overlaps else f"répliques {overlaps[:5]}")
    if duration is not None:
        beyond = [i + 1 for i, c in enumerate(cues) if c["end"] > duration + 0.5]
        rep.add("sous-titres : dans la durée de la vidéo", not beyond, CRITICAL,
                "toutes les répliques finissent avant la fin" if not beyond
                else f"{len(beyond)} réplique(s) après la fin de la vidéo ({duration:.1f} s), ex. n° {beyond[0]}")
    long_lines = [i + 1 for i, c in enumerate(cues) if any(len(l) > max_chars for l in c["lines"])]
    many_lines = [i + 1 for i, c in enumerate(cues) if len(c["lines"]) > 2]
    fast = [i + 1 for i, c in enumerate(cues)
            if c["end"] > c["start"] and sum(len(l) for l in c["lines"]) / (c["end"] - c["start"]) > max_cps]
    rep.add("sous-titres : longueur des lignes", not long_lines, WARNING,
            f"≤ {max_chars} caractères" if not long_lines else f"{len(long_lines)} réplique(s) > {max_chars} car., ex. n° {long_lines[0]}")
    rep.add("sous-titres : 2 lignes maximum", not many_lines, WARNING,
            "respecté" if not many_lines else f"répliques {many_lines[:5]}")
    rep.add("sous-titres : vitesse de lecture", not fast, WARNING,
            f"≤ {max_cps:g} caractères/s" if not fast else f"{len(fast)} réplique(s) trop rapides, ex. n° {fast[0]}")


# ---------------------------------------------------------------------------------------------------
def run_qc(path: Path, brief: Optional[Dict[str, Any]] = None, srt: Optional[Path] = None,
           reference: Optional[Path] = None) -> Report:
    brief = dict(brief or {})
    if brief.get("preset"):
        brief = {**PRESETS[brief["preset"]], **{k: v for k, v in brief.items() if k != "preset"}}
    rep = Report(path)
    if not trusted_which("ffprobe") or not trusted_which("ffmpeg"):
        rep.add("outils", False, CRITICAL, "ffmpeg/ffprobe introuvables : contrôle impossible")
        return rep
    if not path.exists():
        rep.add("fichier", False, CRITICAL, "introuvable")
        return rep
    info = probe(path)
    if not info:
        rep.add("lisible", False, CRITICAL, "ffprobe ne peut pas lire le fichier (corrompu ou incomplet)")
        return rep
    rep.add("lisible", True, CRITICAL, info.get("format", {}).get("format_long_name", "ok"))
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(info.get("format", {}).get("duration") or 0)
    m = rep.measures
    m.update({"duration": duration, "size_bytes": int(info.get("format", {}).get("size") or 0),
              "video_codec": v.get("codec_name") if v else None, "audio_codec": a.get("codec_name") if a else None,
              "width": v.get("width") if v else None, "height": v.get("height") if v else None,
              "fps": _fps(v) if v else None, "pix_fmt": v.get("pix_fmt") if v else None,
              "audio_rate": int(a["sample_rate"]) if a and a.get("sample_rate") else None,
              "audio_channels": a.get("channels") if a else None})

    rep.add("piste vidéo", v is not None, CRITICAL, f"{m['video_codec']} {m['width']}×{m['height']}" if v else "absente")
    rep.add("durée non nulle", duration > 0.04, CRITICAL, f"{duration:.2f} s")
    if a is None:
        rep.add("piste audio", False, CRITICAL if brief.get("require_audio") else WARNING, "absente")
    else:
        rep.add("piste audio", True, INFO, f"{m['audio_codec']} {m['audio_rate']} Hz {m['audio_channels']} canal(aux)")

    # -- conformité au brief / aux paramètres de livraison
    if "duration" in brief:
        tol = float(brief.get("duration_tolerance", 0.5))
        rep.add("durée demandée", abs(duration - brief["duration"]) <= tol, CRITICAL,
                f"{duration:.2f} s pour {brief['duration']} s ± {tol}")
    if "max_duration" in brief:
        rep.add("durée maximale", duration <= brief["max_duration"], CRITICAL,
                f"{duration:.1f} s pour {brief['max_duration']} s max")
    if v is not None:
        if "width" in brief or "height" in brief:
            okr = m["width"] == brief.get("width", m["width"]) and m["height"] == brief.get("height", m["height"])
            rep.add("résolution", okr, CRITICAL, f"{m['width']}×{m['height']} pour {brief.get('width')}×{brief.get('height')}")
        if "aspect" in brief:
            aw, ah = (int(x) for x in brief["aspect"].split(":"))
            oka = m["width"] and m["height"] and abs(m["width"] / m["height"] - aw / ah) < 0.01
            rep.add("format d'image", bool(oka), CRITICAL, f"{m['width']}×{m['height']} pour {brief['aspect']}")
        if "fps" in brief:
            rep.add("cadence", m["fps"] is not None and abs(m["fps"] - float(brief["fps"])) < 0.05, CRITICAL,
                    f"{m['fps']} i/s pour {brief['fps']}")
        if "video_codec" in brief:
            rep.add("codec vidéo", m["video_codec"] == brief["video_codec"], CRITICAL,
                    f"{m['video_codec']} pour {brief['video_codec']}")
        if "pix_fmt" in brief:
            rep.add("format de pixels", m["pix_fmt"] == brief["pix_fmt"], WARNING,
                    f"{m['pix_fmt']} pour {brief['pix_fmt']} (compatibilité lecteurs)")
    if a is not None and "audio_codec" in brief:
        rep.add("codec audio", m["audio_codec"] == brief["audio_codec"], CRITICAL,
                f"{m['audio_codec']} pour {brief['audio_codec']}")

    # -- synchronisation (écart de durée et de départ entre pistes)
    if v is not None and a is not None:
        vd = float(v.get("duration") or duration)
        ad = float(a.get("duration") or duration)
        gap = abs(vd - ad)
        m["av_duration_gap"] = round(gap, 3)
        rep.add("pistes audio/vidéo de même durée", gap <= 1.0, CRITICAL if gap > 1.0 else INFO,
                f"écart {gap:.2f} s")
        vs, as_ = float(v.get("start_time") or 0), float(a.get("start_time") or 0)
        m["av_start_offset"] = round(as_ - vs, 3)
        rep.add("départ synchrone des pistes", abs(as_ - vs) <= 0.1, WARNING, f"décalage {as_ - vs:+.3f} s")

    # -- signal
    sig = analyse_signal(path, v is not None, a is not None)
    rep.add("décodage complet sans erreur", sig["decode_ok"] and not sig["decode_errors"], CRITICAL,
            "ok" if sig["decode_ok"] and not sig["decode_errors"] else "; ".join(sig["decode_errors"][:3]))
    if v is not None and duration > 0:
        black_total = sum(b - a_ for a_, b in sig["black"])
        m["black_segments"] = sig["black"]
        inner = [(s, e) for s, e in sig["black"] if s > 0.5 and e < duration - 0.5 and e - s >= 1.0]
        ratio = black_total / duration
        rep.add("écran noir", ratio < 0.9, CRITICAL, f"{ratio:.0%} de la durée est noire")
        rep.add("écrans noirs en cours de vidéo", not inner, WARNING,
                "aucun ≥ 1 s" if not inner else ", ".join(f"{s:.1f}–{e:.1f} s" for s, e in inner[:5]))
        frozen = [(s, e if e is not None else duration) for s, e in sig["freeze"]]
        m["freeze_segments"] = frozen
        long_freeze = [(s, e) for s, e in frozen if e - s >= 3.0]
        rep.add("images figées", not long_freeze, WARNING,
                "aucune ≥ 3 s" if not long_freeze else
                ", ".join(f"{s:.1f}–{e:.1f} s" for s, e in long_freeze[:5]) + " (normal pour un plan fixe voulu)")
    if a is not None:
        lufs, tp = sig["integrated_lufs"], sig["true_peak_dbtp"]
        m["integrated_lufs"], m["true_peak_dbtp"], m["lra"] = lufs, tp, sig["lra"]
        silent = lufs is None or lufs == float("-inf") or lufs < -60
        rep.add("audio non muet", not silent, CRITICAL if brief.get("require_audio") else WARNING,
                f"sonie intégrée {lufs} LUFS")
        if not silent:
            target = float(brief.get("loudness_lufs", -14))
            tol = float(brief.get("loudness_tolerance", 2))
            rep.add("sonie (EBU R128)", abs(lufs - target) <= tol, WARNING,
                    f"{lufs:.1f} LUFS pour {target:g} ± {tol:g}")
        if tp is not None and tp != float("-inf"):
            rep.add("saturation (crête vraie)", tp <= 0.0, CRITICAL if tp > 0.0 else INFO,
                    f"{tp:.1f} dBTP" + (" : saturation après décodage" if tp > 0 else ""))
            if tp <= 0.0:
                rep.add("marge de crête", tp <= -1.0, WARNING, f"{tp:.1f} dBTP (recommandé ≤ −1 dBTP)")
    if v is not None and brief.get("palette"):
        check_palette(rep, path, brief, {"duration": duration, "width": m["width"], "height": m["height"]})
    if v is not None and reference is not None:
        check_quality(rep, path, Path(reference), brief)
    if srt:
        check_subtitles(rep, Path(srt), duration, int(brief.get("subtitle_max_chars", 42)),
                        float(brief.get("subtitle_max_cps", 20.0)))
    return rep


def check_quality(rep: Report, path: Path, reference: Path, brief: Dict[str, Any]) -> None:
    """Qualité perceptuelle (VMAF, SSIM, PSNR) contre une vidéo de référence.
    Information seulement, sauf si `vmaf_min` ou `ssim_min` est demandé (alerte en dessous)."""
    from .quality import compare_quality
    try:
        res = compare_quality(path, reference)
    except (ValueError, FileNotFoundError) as e:
        rep.add("qualité perceptuelle", False, WARNING, f"mesure impossible : {e}")
        return
    rep.measures["quality"] = res
    parts = []
    if res["vmaf"] is not None:
        parts.append(f"VMAF {res['vmaf']:.2f}")
    else:
        parts.append("VMAF indisponible (libvmaf absent)")
    parts.append(f"SSIM {res['ssim']:.4f}")
    parts.append(f"PSNR {res['psnr_db']} dB")
    if res["redimensionne"]:
        parts.append(f"redimensionné {res['resolution_testee']} → {res['resolution_reference']}")
    summary = " · ".join(parts)

    vmaf_min = brief.get("vmaf_min")
    ssim_min = brief.get("ssim_min")
    if vmaf_min is None and ssim_min is None:
        rep.add("qualité perceptuelle", True, INFO, summary + " (mesure seulement : aucun minimum demandé)")
        return
    if vmaf_min is not None:
        if res["vmaf"] is None:
            rep.add("qualité perceptuelle (VMAF)", False, WARNING,
                    f"libvmaf absent dans ffmpeg : seuil VMAF ≥ {vmaf_min:g} non vérifiable ({summary})")
        else:
            rep.add("qualité perceptuelle (VMAF)", res["vmaf"] >= float(vmaf_min), WARNING,
                    f"VMAF {res['vmaf']:.2f} (minimum demandé {float(vmaf_min):g}) · {summary}")
    if ssim_min is not None:
        rep.add("qualité perceptuelle (SSIM)", res["ssim"] >= float(ssim_min), WARNING,
                f"SSIM {res['ssim']:.4f} (minimum demandé {float(ssim_min):g}) · {summary}")


def check_palette(rep: Report, path: Path, brief: Dict[str, Any], info: Dict[str, Any]) -> None:
    """Part de la palette de marque dans l'image. Information seulement, sauf si `palette_min` est demandé
    (alerte en dessous) : un tournage réel est normalement presque entièrement hors palette."""
    from .colors import palette_report, sample_pixels
    tol = float(brief.get("palette_tolerance", 10.0))
    try:
        px = sample_pixels(str(path), frames=int(brief.get("palette_frames", 12)), duration=info["duration"],
                           src_w=info["width"], src_h=info["height"])
        res = palette_report(px, brief["palette"], tol)
    except (ValueError, FileNotFoundError) as e:
        rep.add("couleurs de la marque", False, WARNING, f"mesure impossible : {e}")
        return
    rep.measures["palette"] = res
    off = ", ".join(f"{d['couleur']} {d['part']:.0%}" for d in res["hors_palette_dominantes"][:3]) or "aucune ≥ 5 %"
    detail = (f"{res['part_palette']:.0%} des pixels à ΔE00 ≤ {tol:g} d'une couleur de la marque ; "
              f"hors palette dominantes : {off}")
    if brief.get("palette_min") is not None:
        mn = float(brief["palette_min"])
        rep.add("couleurs de la marque", res["part_palette"] >= mn, WARNING, detail + f" (minimum demandé {mn:.0%})")
    else:
        rep.add("couleurs de la marque", True, INFO, detail + " (mesure seulement : aucun minimum demandé)")


def load_brief(arg: Optional[str]) -> Dict[str, Any]:
    if not arg:
        return {}
    if arg in PRESETS:
        return {"preset": arg}
    with open(arg, encoding="utf-8") as fh:
        return json.load(fh)
