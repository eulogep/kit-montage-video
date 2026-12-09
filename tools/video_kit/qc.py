"""Contrôle qualité indépendant d'un export vidéo (§34, §35).

Axes contrôlés :
1. Technique : lisibilité, durée, résolution, cadence, codecs, erreurs de décodage, synchronisation,
   écrans noirs, images figées, sonie EBU R128, saturation, fidélité perceptuelle (VMAF/SSIM/PSNR) ;
2. Éditorial : conformité au brief, sous-titres, lisibilité, palette de marque ;
3. Commercial (`commercial=True`) : droits de la voix (`APPLE_VOICE_MARK`, `video-kit:voix:*`),
   provenance IA (`.provenance.json`), droits des médias du projet (`UNKNOWN` / `RESTRICTED` / `BLOCKED` refusés).

Statuts structurés (§34) : PASS | WARNING | FAIL | NOT_APPLICABLE | NOT_TESTED.
Un statut NOT_TESTED n'est JAMAIS compté comme PASS.
Les tests P0–P5 (`report.checks`, `report.verdict`, `report.exit_code`) restent 100 % rétrocompatibles.
"""
from __future__ import annotations

import json
import os
import re
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .core import now_iso, run, trusted_which

CRITICAL, WARNING, INFO = "critique", "alerte", "info"
STRUCTURED_STATUSES = ("PASS", "WARNING", "FAIL", "NOT_APPLICABLE", "NOT_TESTED")
NON_WAIVABLE_CHECKS = {"tech.readable", "comm.voice_rights", "comm.media_rights"}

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
        self.structured_checks: List[Dict[str, Any]] = []
        self.measures: Dict[str, Any] = {}

    def add(
        self,
        check: str,
        ok: bool,
        level: str,
        detail: str,
        *,
        check_id: Optional[str] = None,
        category: Optional[str] = None,
        method: str = "mesure automatique",
        threshold: Any = None,
        measured: Any = None,
        status: Optional[str] = None,
        confidence: str = "haute",
        evidence: Optional[str] = None,
        limitation: str = "",
    ) -> None:
        self.checks.append({"check": check, "ok": ok, "level": level, "detail": detail})
        st = status
        if st is None:
            st = "PASS" if ok else ("FAIL" if level == CRITICAL else "WARNING")
        cat = category or ("editorial" if ("sous-titre" in check or "marque" in check or "durée demandée" in check or "résolution" in check) else "technique")
        cid = check_id or (cat[:4] + "." + re.sub(r"[^a-z0-9]+", "_", check.lower()).strip("_"))
        self.structured_checks.append({
            "id": cid,
            "categorie": cat,
            "nom": check,
            "methode": method,
            "seuil": threshold,
            "valeur_mesuree": measured if measured is not None else detail,
            "statut": st,
            "confiance": confidence,
            "preuve": evidence or str(self.path),
            "limitation": limitation,
        })

    def add_not_tested(self, check_id: str, name: str, category: str, reason: str,
                       level: str = INFO) -> None:
        self.structured_checks.append({
            "id": check_id,
            "categorie": category,
            "nom": name,
            "methode": "non exécuté",
            "seuil": None,
            "valeur_mesuree": None,
            "statut": "NOT_TESTED",
            "confiance": "nulle",
            "preuve": None,
            "limitation": reason,
        })
        if level != INFO:
            self.checks.append({"check": name, "ok": False, "level": level, "detail": f"NOT_TESTED : {reason}"})

    def apply_waivers(self, waivers: Optional[List[Dict[str, Any]]]) -> None:
        """Applique des dérogations explicites et documentées (interdites sur contrôles non dérogeables)."""
        for w in waivers or []:
            cid = w.get("id")
            reason = (w.get("raison") or "").strip()
            if not cid or not reason or cid in NON_WAIVABLE_CHECKS:
                continue
            for sc in self.structured_checks:
                if sc["id"] == cid and sc["statut"] in ("FAIL", "WARNING"):
                    sc["statut"] = "WARNING"
                    sc["derogation"] = {"raison": reason, "date": now_iso(), "auteur": w.get("auteur", "utilisateur")}
            for c in self.checks:
                if (c["check"] == cid or cid.endswith(re.sub(r"[^a-z0-9]+", "_", c["check"].lower()).strip("_"))) and not c["ok"]:
                    if c["level"] == CRITICAL:
                        c["level"] = WARNING
                        c["detail"] += f" [dérogation : {reason}]"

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
        return {
            "file": str(self.path),
            "verdict": self.verdict,
            "exit_code": self.exit_code,
            "measures": self.measures,
            "checks": self.checks,
            "structured_checks": self.structured_checks,
        }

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
        not_tested = [s for s in self.structured_checks if s["statut"] == "NOT_TESTED"]
        for s in not_tested:
            lines.append(f"  ? {s['nom']} [NOT_TESTED] : {s['limitation']}")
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
        cmd += ["-vf", "blackdetect=d=0.5:pix_th=0.10:pic_th=0.999,freezedetect=n=0.003:d=2"]
    else:
        cmd += ["-vn"]
    if has_audio:
        cmd += ["-af", "ebur128=peak=true,silencedetect=n=-45dB:d=0.4"]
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
    s_starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", out)]
    s_ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out)]
    res["silence"] = list(zip(s_starts, s_ends + [None] * (len(s_starts) - len(s_ends))))
    summary = out[out.rfind("Summary:"):] if "Summary:" in out else ""
    m = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)
    res["integrated_lufs"] = (None if not m else (float("-inf") if m.group(1) == "-inf" else float(m.group(1))))
    m = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    res["true_peak_dbtp"] = (None if not m else (float("-inf") if m.group(1) == "-inf" else float(m.group(1))))
    m = re.search(r"LRA:\s+([\d.]+) LU", summary)
    res["lra"] = float(m.group(1)) if m else None
    return res


def _overlap(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def _ranges(brief: Dict[str, Any], key: str) -> List[Tuple[float, float, str]]:
    out = []
    for r in brief.get(key) or []:
        if isinstance(r, dict):
            out.append((float(r["debut"]), float(r["fin"]), str(r.get("raison") or "")))
        else:
            out.append((float(r[0]), float(r[1]), str(r[2]) if len(r) > 2 else ""))
    return out


def segment_motion(path: Path, start: float, end: float) -> Optional[int]:
    """Nombre d'images du segment où une zone change nettement (écart max d'un pixel ≥ 32/255 avec l'image
    précédente). Le bruit de compression d'une image réellement figée reste sous ce seuil ; un clignement, une
    respiration ou une bouche qui bouge le dépasse localement, même sous le seuil global de freezedetect.
    (signalstats YDIF n'est pas utilisé : valeurs aberrantes observées avec ffmpeg 9.0.1.)"""
    dur = max(0.1, end - start)
    rc, out = run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(path),
                   "-vf", "tblend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YMAX",
                   "-an", "-f", "null", "-"], timeout=600)
    vals = [int(x) for x in re.findall(r"lavfi\.signalstats\.YMAX=(\d+)", out)]
    if rc != 0 or not vals:
        return None
    return sum(1 for v in vals[2:] if v >= MOTION_PIXEL_DELTA)  # 2 premières : transition de recherche


MOTION_PIXEL_DELTA = 32
SUBTLE_MOTION_FRAMES = 2


def classify_freezes(frozen: List[Tuple[float, float]], duration: float, brief: Dict[str, Any],
                     silences: List[Tuple[float, float]], has_audio: bool,
                     motion: Callable[[float, float], Optional[int]]) -> List[Dict[str, Any]]:
    """Classe chaque image figée ≥ 3 s :
    - plan_fixe_voulu : couvert à ≥ 80 % par un plan fixe documenté (`plans_fixes` du brief / storyboard) ;
    - animation_subtile : des zones changent localement (≥ 2 images), sous le seuil global de freezedetect ;
    - defaut_rendu : images identiques là où le storyboard attend du mouvement (`mouvement_attendu`, ex. personnage
      qui parle) ou image bloquée jusqu'à la fin alors que le son continue ;
    - image_figee : images identiques, non documentées (à vérifier)."""
    fixed = _ranges(brief, "plans_fixes")
    moving = _ranges(brief, "mouvement_attendu")
    out = []
    for s, e in frozen:
        seg = (s, e)
        length = e - s
        doc = next((r for r in fixed if _overlap(seg, r[:2]) >= 0.8 * length), None)
        if doc:
            out.append({"debut": s, "fin": e, "classe": "plan_fixe_voulu", "detail": doc[2] or "plan fixe documenté"})
            continue
        changes = motion(s, e)
        if changes is not None and changes >= SUBTLE_MOTION_FRAMES:
            out.append({"debut": s, "fin": e, "classe": "animation_subtile", "images_changeantes": changes,
                        "detail": f"mouvement local faible ({changes} images changent)"})
            continue
        silent = sum(_overlap(seg, z) for z in silences)
        sound = has_audio and silent < 0.5 * length
        expected = next((r for r in moving if _overlap(seg, r[:2]) >= min(1.0, 0.5 * length)), None)
        if expected:
            out.append({"debut": s, "fin": e, "classe": "defaut_rendu",
                        "detail": "mouvement attendu" + (f" : {expected[2]}" if expected[2] else "")})
        elif sound and s >= 1.0 and e >= duration - 0.25 and length >= 0.25 * duration:
            out.append({"debut": s, "fin": e, "classe": "defaut_rendu",
                        "detail": "image bloquée jusqu'à la fin alors que le son continue"})
        else:
            out.append({"debut": s, "fin": e, "classe": "image_figee",
                        "detail": "images identiques" + (", son présent" if sound else ", silence")})
    return out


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
        rep.add("sous-titres", False, CRITICAL, f"fichier introuvable : {srt}", category="editorial")
        return
    cues = parse_srt(srt)
    if not cues:
        rep.add("sous-titres", False, CRITICAL, "aucune réplique lisible dans le .srt", category="editorial")
        return
    rep.measures["subtitle_cues"] = len(cues)
    bad_order = [i + 1 for i, c in enumerate(cues) if c["end"] <= c["start"]]
    overlaps = [i + 1 for i in range(1, len(cues)) if cues[i]["start"] < cues[i - 1]["end"] - 0.001]
    rep.add("sous-titres : minutage", not bad_order, CRITICAL,
            "durées positives" if not bad_order else f"fin ≤ début aux répliques {bad_order[:5]}",
            category="editorial")
    rep.add("sous-titres : chevauchements", not overlaps, WARNING,
            "aucun" if not overlaps else f"répliques {overlaps[:5]}", category="editorial")
    if duration is not None:
        beyond = [i + 1 for i, c in enumerate(cues) if c["end"] > duration + 0.5]
        rep.add("sous-titres : dans la durée de la vidéo", not beyond, CRITICAL,
                "toutes les répliques finissent avant la fin" if not beyond
                else f"{len(beyond)} réplique(s) après la fin de la vidéo ({duration:.1f} s), ex. n° {beyond[0]}",
                category="editorial")
    long_lines = [i + 1 for i, c in enumerate(cues) if any(len(l) > max_chars for l in c["lines"])]
    many_lines = [i + 1 for i, c in enumerate(cues) if len(c["lines"]) > 2]
    fast = [i + 1 for i, c in enumerate(cues)
            if c["end"] > c["start"] and sum(len(l) for l in c["lines"]) / (c["end"] - c["start"]) > max_cps]
    rep.add("sous-titres : longueur des lignes", not long_lines, WARNING,
            f"≤ {max_chars} caractères" if not long_lines else f"{len(long_lines)} réplique(s) > {max_chars} car., ex. n° {long_lines[0]}",
            category="editorial")
    rep.add("sous-titres : 2 lignes maximum", not many_lines, WARNING,
            "respecté" if not many_lines else f"répliques {many_lines[:5]}", category="editorial")
    rep.add("sous-titres : vitesse de lecture", not fast, WARNING,
            f"≤ {max_cps:g} caractères/s" if not fast else f"{len(fast)} réplique(s) trop rapides, ex. n° {fast[0]}",
            category="editorial")


def check_commercial_rights(rep: Report, path: Path, info: Dict[str, Any],
                            provenance_dir: Optional[Path] = None) -> None:
    """Vérifie la provenance et les droits de livraison commerciale (voix, médias IA, projet)."""
    from .voices import parse_voice_tag
    comment = ((info.get("format") or {}).get("tags") or {}).get("comment", "")
    vtag = parse_voice_tag(comment)
    if vtag:
        st = vtag["commercial_status"]
        ok = st in ("VERIFIED", "CONDITIONAL")
        rep.add(
            "droits voix",
            ok,
            CRITICAL if st in ("RESTRICTED", "UNKNOWN", "BLOCKED") else INFO,
            f"voix {vtag['provider_id']} ({st})" if ok
            else f"voix non commercialisable : {vtag['provider_id']} ({st}) — remplacer avant livraison",
            check_id="comm.voice_rights",
            category="commercial",
            method="inspection métadonnée comment",
            threshold="VERIFIED | CONDITIONAL",
            measured=f"{vtag['provider_id']}:{st}",
        )
    else:
        rep.add_not_tested("comm.voice_rights", "droits voix", "commercial",
                           "aucun marqueur de provenance vocale dans les métadonnées (vérification humaine requise)")

    search_root = Path(provenance_dir) if provenance_dir else path.parent
    prov_file = Path(str(path) + ".provenance.json")
    prov_files = [prov_file] if prov_file.is_file() else sorted(search_root.glob("*.provenance.json"))
    if prov_files:
        bad_ai = []
        for pf in prov_files:
            try:
                p = json.loads(pf.read_text(encoding="utf-8"))
                if p.get("modele_licence_statut") in ("UNKNOWN", "RESTRICTED", "BLOCKED"):
                    bad_ai.append(f"{pf.name} ({p.get('modele_licence_statut')})")
            except (OSError, ValueError):
                bad_ai.append(pf.name)
        rep.add(
            "droits générations IA",
            not bad_ai,
            CRITICAL if bad_ai else INFO,
            "licences déclarées" if not bad_ai else "licence modèle manquante ou restreinte : " + ", ".join(bad_ai),
            check_id="comm.ai_provenance",
            category="commercial",
        )

    # Si un project.json est parent (couche gold/…), inspecter les droits des médias déclarés
    for parent in [path.parent, path.parent.parent]:
        pj = parent / "project.json"
        if pj.is_file():
            try:
                pdata = json.loads(pj.read_text(encoding="utf-8"))
                blocked_media = [
                    m["id"] for m in pdata.get("medias") or []
                    if (m.get("droits") or {}).get("statut") in ("UNKNOWN", "RESTRICTED", "BLOCKED")
                ]
                if blocked_media:
                    rep.add("droits médias projet", False, CRITICAL,
                            "droits insuffisants sur : " + ", ".join(blocked_media),
                            check_id="comm.media_rights", category="commercial")
            except (OSError, ValueError):
                pass
            break


# ---------------------------------------------------------------------------------------------------
def run_qc(
    path: Path,
    brief: Optional[Dict[str, Any]] = None,
    srt: Optional[Path] = None,
    reference: Optional[Path] = None,
    *,
    commercial: bool = False,
    provenance_dir: Optional[Path] = None,
    waivers: Optional[List[Dict[str, Any]]] = None,
) -> Report:
    brief = dict(brief or {})
    if brief.get("preset"):
        brief = {**PRESETS[brief["preset"]], **{k: v for k, v in brief.items() if k != "preset"}}
    rep = Report(path)
    if not trusted_which("ffprobe") or not trusted_which("ffmpeg"):
        rep.add("outils", False, CRITICAL, "ffmpeg/ffprobe introuvables : contrôle impossible", check_id="tech.tools")
        return rep
    if not path.exists():
        rep.add("fichier", False, CRITICAL, "introuvable", check_id="tech.exists")
        return rep
    info = probe(path)
    if not info:
        rep.add("lisible", False, CRITICAL, "ffprobe ne peut pas lire le fichier (corrompu ou incomplet)", check_id="tech.readable")
        return rep
    rep.add("lisible", True, CRITICAL, info.get("format", {}).get("format_long_name", "ok"), check_id="tech.readable")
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

    if "duration" in brief:
        tol = float(brief.get("duration_tolerance", 0.5))
        rep.add("durée demandée", abs(duration - brief["duration"]) <= tol, CRITICAL,
                f"{duration:.2f} s pour {brief['duration']} s ± {tol}", category="editorial")
    if "max_duration" in brief:
        rep.add("durée maximale", duration <= brief["max_duration"], CRITICAL,
                f"{duration:.1f} s pour {brief['max_duration']} s max", category="editorial")
    if v is not None:
        if "width" in brief or "height" in brief:
            okr = m["width"] == brief.get("width", m["width"]) and m["height"] == brief.get("height", m["height"])
            rep.add("résolution", okr, CRITICAL, f"{m['width']}×{m['height']} pour {brief.get('width')}×{brief.get('height')}", category="editorial")
        if "aspect" in brief:
            aw, ah = (int(x) for x in brief["aspect"].split(":"))
            oka = m["width"] and m["height"] and abs(m["width"] / m["height"] - aw / ah) < 0.01
            rep.add("format d'image", bool(oka), CRITICAL, f"{m['width']}×{m['height']} pour {brief['aspect']}", category="editorial")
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

    if v is not None and a is not None:
        vd = float(v.get("duration") or duration)
        ad = float(a.get("duration") or duration)
        gap = abs(vd - ad)
        m["av_duration_gap"] = round(gap, 3)
        rep.add("pistes audio/vidéo de même durée", gap <= 1.0, CRITICAL if gap > 1.0 else INFO, f"écart {gap:.2f} s")
        vs, as_ = float(v.get("start_time") or 0), float(a.get("start_time") or 0)
        m["av_start_offset"] = round(as_ - vs, 3)
        rep.add("départ synchrone des pistes", abs(as_ - vs) <= 0.1, WARNING, f"décalage {as_ - vs:+.3f} s")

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
        silences = [(s, e if e is not None else duration) for s, e in sig.get("silence", [])]
        classes = classify_freezes(long_freeze, duration, brief, silences, a is not None,
                                   lambda s, e: segment_motion(path, s, e))
        m["freeze_classes"] = classes
        undoc = [c for c in classes if c["classe"] == "image_figee"]
        defects = [c for c in classes if c["classe"] == "defaut_rendu"]
        kept = [c for c in classes if c["classe"] in ("plan_fixe_voulu", "animation_subtile")]

        def _fmt(cs: List[Dict[str, Any]]) -> str:
            return ", ".join(f"{c['debut']:.1f}–{c['fin']:.1f} s ({c['detail']})" for c in cs[:5])

        rep.add("images figées", not undoc, WARNING,
                ("aucune ≥ 3 s" if not long_freeze else "aucune non expliquée") if not undoc else
                _fmt(undoc) + " — plan fixe voulu ? le documenter (`plans_fixes`), sinon corriger",
                measured=len(undoc))
        rep.add("image bloquée (défaut de rendu)", not defects, CRITICAL,
                "aucune" if not defects else _fmt(defects), measured=len(defects))
        if kept:
            rep.add("images fixes expliquées", True, INFO, _fmt(kept))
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
    if commercial:
        check_commercial_rights(rep, path, info, provenance_dir=provenance_dir)
    if waivers:
        rep.apply_waivers(waivers)
    return rep


def check_quality(rep: Report, path: Path, reference: Path, brief: Dict[str, Any]) -> None:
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
                    f"libvmaf absent dans ffmpeg : seuil VMAF ≥ {vmaf_min:g} non vérifiable ({summary})",
                    status="NOT_TESTED")
        else:
            rep.add("qualité perceptuelle (VMAF)", res["vmaf"] >= float(vmaf_min), WARNING,
                    f"VMAF {res['vmaf']:.2f} (minimum demandé {float(vmaf_min):g}) · {summary}")
    if ssim_min is not None:
        rep.add("qualité perceptuelle (SSIM)", res["ssim"] >= float(ssim_min), WARNING,
                f"SSIM {res['ssim']:.4f} (minimum demandé {float(ssim_min):g}) · {summary}")


def check_palette(rep: Report, path: Path, brief: Dict[str, Any], info: Dict[str, Any]) -> None:
    from .colors import palette_report, sample_pixels
    tol = float(brief.get("palette_tolerance", 10.0))
    try:
        px = sample_pixels(str(path), frames=int(brief.get("palette_frames", 12)), duration=info["duration"],
                           src_w=info["width"], src_h=info["height"])
        res = palette_report(px, brief["palette"], tol)
    except (ValueError, FileNotFoundError) as e:
        rep.add("couleurs de la marque", False, WARNING, f"mesure impossible : {e}", category="editorial")
        return
    rep.measures["palette"] = res
    off = ", ".join(f"{d['couleur']} {d['part']:.0%}" for d in res["hors_palette_dominantes"][:3]) or "aucune ≥ 5 %"
    detail = (f"{res['part_palette']:.0%} des pixels à ΔE00 ≤ {tol:g} d'une couleur de la marque ; "
              f"hors palette dominantes : {off}")
    if brief.get("palette_min") is not None:
        mn = float(brief["palette_min"])
        rep.add("couleurs de la marque", res["part_palette"] >= mn, WARNING, detail + f" (minimum demandé {mn:.0%})",
                category="editorial")
    else:
        rep.add("couleurs de la marque", True, INFO, detail + " (mesure seulement : aucun minimum demandé)",
                category="editorial")


HUMAN_DIMENSIONS = (
    "rythme", "narration", "emotion", "coherence", "lisibilite",
    "pertinence", "originalite", "transitions", "identite_marque",
)


def record_human_evaluation(video_path: Path, scores: Dict[str, float], reviewer: str,
                            notes: str = "", out_path: Optional[Path] = None) -> Path:
    """Enregistre une évaluation audiovisuelle humaine séparée des métriques VMAF/SSIM/LUFS (§35)."""
    bad = [k for k in scores if k not in HUMAN_DIMENSIONS]
    if bad:
        raise ValueError(f"dimensions inconnues : {', '.join(bad)} (attendu : {', '.join(HUMAN_DIMENSIONS)})")
    for k, v in scores.items():
        if not 1 <= float(v) <= 5:
            raise ValueError(f"note hors [1, 5] pour {k} : {v}")
    dst = Path(out_path) if out_path else Path(str(Path(video_path).resolve()) + ".review_humaine.json")
    entry = {
        "schema": "video-kit-human-review/1",
        "type_evaluation": "humaine",
        "video": str(Path(video_path).resolve()),
        "evaluateur": reviewer,
        "date": now_iso(),
        "scores_1_a_5": {k: float(v) for k, v in scores.items()},
        "notes": notes,
        "avertissement": "Évaluation humaine distincte des mesures objectives (VMAF/SSIM/PSNR/LUFS) ; aucun score magique synthétique.",
    }
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    tmp.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, dst)
    return dst


def load_brief(arg: Optional[str]) -> Dict[str, Any]:
    if not arg:
        return {}
    if arg in PRESETS:
        return {"preset": arg}
    with open(arg, encoding="utf-8") as fh:
        return json.load(fh)
