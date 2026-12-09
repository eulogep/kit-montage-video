"""Rétro-ingénierie audiovisuelle P7 (Module 7) : VideoAnalysis → CreativeRecipe → Reconstruction originale.

Analyse une vidéo de référence locale en lecture seule sans jamais modifier l'original,
distingue strictement faits observables (`observed_patterns`) et interprétations créatives
(`inferred_patterns`), sans prétendre connaître des métriques non mesurables (rétention, CTR)
ni copier plan par plan une œuvre protégée.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import beatsync, colors
from .core import now_iso, run, sha256_file, trusted_which
from .timeline import media_info

_INJECTION_PATTERNS = (
    re.compile(r"(?i)\bignore\s+(all\s+)?(previous|prior)\s+instructions\b"),
    re.compile(r"(?i)\byou\s+are\s+now\b"),
    re.compile(r"(?i)<\s*(system|assistant|tool_call)\s*>"),
    re.compile(r"(?i)\b(run|execute)\s+(shell|bash|rm\s+-rf|curl)\b"),
)


def sanitize_untrusted_text(text: str) -> Dict[str, Any]:
    """Neutralise tout texte non fiable issu d'OCR / sous-titres / métadonnées vidéo."""
    raw = str(text or "")
    suspect = any(p.search(raw) for p in _INJECTION_PATTERNS)
    cleaned = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", raw).strip()
    return {
        "texte_brut_neutralise": cleaned[:2000],
        "alerte_injection": suspect,
        "source_fiable": False,
    }


def _detect_scene_cuts(src: Path, threshold: float = 0.28) -> List[float]:
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg introuvable")
    cmd = [
        ffmpeg, "-hide_banner", "-nostats", "-i", str(src), "-an",
        "-vf", f"scale=320:-2,select='gt(scene,{threshold:.3f})',showinfo",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    txt = proc.stderr.decode("utf-8", "replace")
    cuts = [round(float(t), 3) for t in re.findall(r"pts_time:([\d.]+)", txt)]
    if not cuts:
        # Secours sur transitions chromatiques ou douces via scdet si disponible
        scd_thr = max(8.0, min(20.0, threshold * 40.0))
        cmd2 = [
            ffmpeg, "-hide_banner", "-nostats", "-i", str(src), "-an",
            "-vf", f"scale=320:-2,scdet=threshold={scd_thr:.1f}",
            "-f", "null", "-",
        ]
        proc2 = subprocess.run(cmd2, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        cuts = [round(float(t), 3) for t in re.findall(r"lavfi\.scd\.time:\s*([\d.]+)", proc2.stderr.decode("utf-8", "replace"))]
    # Dédupliquer les détections trop rapprochées (< 0.25 s)
    out: List[float] = []
    for c in cuts:
        if not out or c - out[-1] >= 0.25:
            out.append(c)
    return out


def _sample_video_frames(
    src: Path, duration: float, src_w: int, src_h: int, fps_sample: float = 2.0, width: int = 64
) -> Tuple[List[bytes], int, int]:
    """Extrait une séquence de trames RGB24 réduites pour luminance, couleur, mouvement et transitions."""
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg introuvable")
    height = max(2, int(round(width * max(src_h, 1) / max(src_w, 1) / 2)) * 2)
    eff_fps = max(0.5, min(6.0, fps_sample))
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-i", str(src), "-an",
        "-vf", f"fps={eff_fps:.3f},scale={width}:{height}:flags=area",
        "-frames:v", str(max(2, min(180, int(math.ceil(max(duration, 1.0) * eff_fps))))),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    if proc.returncode != 0:
        return [], width, height
    raw = proc.stdout
    stride = width * height * 3
    frames = [raw[i:i + stride] for i in range(0, len(raw) - stride + 1, stride)]
    return frames, width, height


def _frame_stats(frame: bytes) -> Dict[str, Any]:
    """Calcule luminance moyenne, écart-type (contraste), saturation moyenne et signature couleur."""
    n_pix = max(1, len(frame) // 3)
    lums: List[float] = []
    sats: List[float] = []
    buckets: Dict[Tuple[int, int, int], List[int]] = {}
    step = max(1, n_pix // 256)
    for idx in range(0, len(frame) - 2, 3 * step):
        r, g, b = frame[idx], frame[idx + 1], frame[idx + 2]
        lums.append((0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0)
        mx, mn = max(r, g, b), min(r, g, b)
        sats.append((mx - mn) / mx if mx > 0 else 0.0)
        bk = (r >> 4, g >> 4, b >> 4)
        acc = buckets.setdefault(bk, [0, 0, 0, 0])
        acc[0] += 1
        acc[1] += r
        acc[2] += g
        acc[3] += b
    l_mean = sum(lums) / len(lums)
    l_sd = statistics.pstdev(lums) if len(lums) > 1 else 0.0
    s_mean = sum(sats) / len(sats)
    return {
        "luminance": l_mean,
        "contraste": l_sd,
        "saturation": s_mean,
        "buckets": buckets,
        "sampled": len(lums),
    }


def _extract_palette(frames: Sequence[bytes], top_k: int = 5) -> List[Dict[str, Any]]:
    merged: Dict[Tuple[int, int, int], List[int]] = {}
    total = 0
    for f in frames:
        st = _frame_stats(f)
        total += st["sampled"]
        for bk, acc in st["buckets"].items():
            cur = merged.setdefault(bk, [0, 0, 0, 0])
            for j in range(4):
                cur[j] += acc[j]
    if not total:
        return []
    out = []
    for _, (n, r, g, b) in sorted(merged.items(), key=lambda kv: -kv[1][0])[:top_k]:
        out.append({
            "hex": colors.rgb_to_hex((r / n, g / n, b / n)),
            "part": round(n / total, 4),
        })
    return out


def _motion_and_repetitions(frames: Sequence[bytes], fps_sample: float) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    if len(frames) < 2:
        return {"niveau": "indetermine", "score_delta_moyen": 0.0, "camera_estimee": "indeterminee"}, []
    deltas: List[float] = []
    sigs: List[Tuple[int, int, int]] = []
    for i, f in enumerate(frames):
        # Moyenne RGB rapide comme signature de plan
        n = max(1, len(f) // 3)
        stride = max(3, (len(f) // 3 // 64) * 3)
        sr = sg = sb = cnt = 0
        for p in range(0, len(f) - 2, stride):
            sr += f[p]
            sg += f[p + 1]
            sb += f[p + 2]
            cnt += 1
        sigs.append((sr // max(1, cnt), sg // max(1, cnt), sb // max(1, cnt)))
        if i > 0:
            prev = frames[i - 1]
            diff = 0
            c2 = 0
            for p in range(0, min(len(f), len(prev)) - 2, stride):
                diff += abs(f[p] - prev[p]) + abs(f[p + 1] - prev[p + 1]) + abs(f[p + 2] - prev[p + 2])
                c2 += 3
            deltas.append(diff / max(1, c2 * 255))

    mean_d = sum(deltas) / len(deltas) if deltas else 0.0
    max_d = max(deltas) if deltas else 0.0
    if mean_d < 0.025:
        niveau, cam = "faible", "plan_fixe_ou_animation_douce"
    elif mean_d < 0.08:
        niveau, cam = "modere", "panoramique_ou_mouvement_modere"
    else:
        niveau, cam = "eleve", "camera_mobile_ou_coupes_rapides"

    # Répétitions visuelles : paires de trames éloignées >= 2s mais très proches en couleur
    reps: List[Dict[str, Any]] = []
    min_gap = max(2, int(round(2.0 * fps_sample)))
    for i in range(len(sigs)):
        for j in range(i + min_gap, len(sigs)):
            dist = sum(abs(sigs[i][k] - sigs[j][k]) for k in range(3)) / (3.0 * 255.0)
            if dist < 0.045:
                reps.append({
                    "instant_a_s": round(i / fps_sample, 2),
                    "instant_b_s": round(j / fps_sample, 2),
                    "similarite": round(1.0 - dist, 3),
                })
                if len(reps) >= 5:
                    break
        if len(reps) >= 5:
            break
    return {
        "niveau": niveau,
        "score_delta_moyen": round(mean_d, 4),
        "pic_delta": round(max_d, 4),
        "camera_estimee": cam,
    }, reps


def _ocr_sample(src: Path, duration: float) -> Dict[str, Any]:
    """OCR léger sur 3 images clés si `tesseract` est installé localement."""
    tess = trusted_which("tesseract")
    ffmpeg = trusted_which("ffmpeg")
    if not tess or not ffmpeg:
        return {"disponible": False, "textes": [], "note": "tesseract absent : OCR non effectué"}
    samples: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vk-ocr-") as td:
        for idx, t in enumerate((0.2, min(duration * 0.5, max(0.5, duration - 0.5)), max(0.2, duration - 1.0))):
            img = Path(td) / f"f{idx}.png"
            rc, _ = run([ffmpeg, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", str(img)], timeout=30)
            if rc == 0 and img.exists():
                rc2, out = run([tess, str(img), "stdout", "--psm", "6"], timeout=30)
                if rc2 == 0 and out.strip():
                    sec = sanitize_untrusted_text(out)
                    samples.append({"temps_s": round(t, 2), **sec})
    return {"disponible": True, "textes": samples}


def analyze_video(src: str, scene_threshold: float = 0.28, run_ocr: bool = False) -> Dict[str, Any]:
    """Produit une `VideoAnalysis` versionnée et honnête sur une vidéo locale."""
    p = Path(src)
    if not p.exists():
        raise FileNotFoundError(f"vidéo introuvable : {src}")
    info = media_info(str(p))
    dur = float(info.get("duration") or 0.0)
    w = int(info.get("width") or 0)
    h = int(info.get("height") or 0)
    if not w or not h:
        raise ValueError(f"aucune piste vidéo exploitable : {src}")

    cuts = _detect_scene_cuts(p, threshold=scene_threshold)
    boundaries = [0.0] + [c for c in cuts if 0.1 < c < max(dur - 0.1, 0.2)] + [round(dur, 3)]
    shots: List[Dict[str, Any]] = []
    for i in range(len(boundaries) - 1):
        d_shot = round(boundaries[i + 1] - boundaries[i], 3)
        shots.append({
            "plan": i + 1,
            "debut_s": round(boundaries[i], 3),
            "fin_s": round(boundaries[i + 1], 3),
            "duree_s": d_shot,
        })

    fps_sample = 2.0 if dur <= 90 else 1.0
    frames, _, _ = _sample_video_frames(p, dur, w, h, fps_sample=fps_sample)
    lums = []
    sats = []
    ctrs = []
    for f in frames:
        st = _frame_stats(f)
        lums.append(st["luminance"])
        sats.append(st["saturation"])
        ctrs.append(st["contraste"])

    transitions: List[Dict[str, Any]] = []
    for c in cuts:
        idx = int(round(c * fps_sample))
        if 1 <= idx < len(lums) - 1:
            dark_dip = lums[idx] < 0.08 or (abs(lums[idx + 1] - lums[idx - 1]) < 0.12 and lums[idx] < min(lums[idx - 1], lums[idx + 1]) * 0.65)
            ttype = "fondu_au_noir_probable" if dark_dip else "coupe_franche"
        else:
            ttype = "coupe_franche"
        transitions.append({"temps_s": c, "type": ttype})

    motion, repetitions = _motion_and_repetitions(frames, fps_sample)
    palette = _extract_palette(frames)
    text_tracks = _ocr_sample(p, dur) if run_ocr else {"disponible": bool(trusted_which("tesseract")), "textes": [], "note": "OCR à la demande (--ocr)"}

    audio_events: Dict[str, Any] = {"present": bool(info.get("audio"))}
    if info.get("audio"):
        try:
            mus = beatsync.analyze_music(str(p), max_duration_s=min(dur, 120.0))
            audio_events.update({
                "bpm_estime": mus.get("bpm"),
                "confiance_bpm": mus.get("confiance_bpm"),
                "nb_battements": len(mus.get("battements") or []),
                "drops": mus.get("drops", []),
                "ruptures": mus.get("ruptures", []),
                "silences_musicaux": mus.get("silences_musicaux", []),
            })
        except Exception as exc:
            audio_events["erreur"] = str(exc)

    hook_end = round(min(3.5, dur * 0.22), 2)
    outro_start = round(max(hook_end, dur * 0.85), 2)
    narrative_sections = [
        {"section": "accroche", "debut_s": 0.0, "fin_s": hook_end, "base": "decoupage_temporel_heuristique"},
        {"section": "corps", "debut_s": hook_end, "fin_s": outro_start, "base": "decoupage_temporel_heuristique"},
        {"section": "conclusion_cta", "debut_s": outro_start, "fin_s": round(dur, 2), "base": "decoupage_temporel_heuristique"},
    ]

    shot_durs = [s["duree_s"] for s in shots]
    mean_shot = round(sum(shot_durs) / len(shot_durs), 2) if shot_durs else dur
    rythme_qual = "rapide" if mean_shot < 1.8 else ("modere" if mean_shot < 4.5 else "pose")

    meta_clean = dict(info)
    if meta_clean.get("rate") is not None:
        meta_clean["fps"] = round(float(meta_clean["rate"]), 3)
        meta_clean["rate"] = str(meta_clean["rate"])
    return {
        "schema": 1,
        "type": "VideoAnalysis",
        "genere_le": now_iso(),
        "source": {"chemin": str(p), "sha256": sha256_file(p), "lecture_seule": True},
        "media_metadata": meta_clean,
        "shots": shots,
        "transitions": transitions,
        "text_tracks": text_tracks,
        "visual_features": {
            "luminance_moyenne": round(sum(lums) / len(lums), 3) if lums else None,
            "saturation_moyenne": round(sum(sats) / len(sats), 3) if sats else None,
            "contraste_moyen": round(sum(ctrs) / len(ctrs), 3) if ctrs else None,
            "palette_dominante": palette,
            "repetitions_visuelles": repetitions,
        },
        "audio_events": audio_events,
        "motion_features": motion,
        "narrative_sections": narrative_sections,
        "observed_patterns": {
            "nb_plans": len(shots),
            "duree_moyenne_plan_s": mean_shot,
            "duree_mediane_plan_s": round(statistics.median(shot_durs), 2) if shot_durs else dur,
            "nb_transitions": len(transitions),
            "couleurs_dominantes": [c["hex"] for c in palette[:3]],
            "bpm_estime": audio_events.get("bpm_estime"),
        },
        "inferred_patterns": {
            "rythme_editorial_estime": rythme_qual,
            "intention_accroche": "Entrée courte estimée sur les premières secondes (hypothèse structurelle, non mesurée en rétention réelle).",
            "limites_interpretation": "Aucune rétention, CTR ni intention psychologique certaine ne peut être déduite du seul fichier vidéo.",
        },
        "confidence": {
            "mesures_techniques": "elevee",
            "detection_plans": "moyenne",
            "patterns_creatifs": "faible_a_moyenne",
        },
        "evidence": {
            "outil_plans": f"ffmpeg select=gt(scene,{scene_threshold})",
            "trames_analysees": len(frames),
            "fps_echantillonnage": fps_sample,
        },
    }


def recipe_from_analysis(analysis: Dict[str, Any], objective: str = "nouvelle_production") -> Dict[str, Any]:
    """Transforme une `VideoAnalysis` en `CreativeRecipe` réutilisable avec nouveaux médias."""
    obs = analysis.get("observed_patterns") or {}
    vis = analysis.get("visual_features") or {}
    mot = analysis.get("motion_features") or {}
    aud = analysis.get("audio_events") or {}
    meta = analysis.get("media_metadata") or {}
    dur = float(meta.get("duration") or 10.0)
    mean_shot = float(obs.get("duree_moyenne_plan_s") or 2.5)

    return {
        "schema": 1,
        "type": "CreativeRecipe",
        "genere_le": now_iso(),
        "objective": objective,
        "source_analysee_sha256": (analysis.get("source") or {}).get("sha256"),
        "style_principles": [
            f"Rythme observé : {analysis.get('inferred_patterns', {}).get('rythme_editorial_estime', 'modere')} (~{mean_shot:.1f} s/plan)",
            f"Mouvement visuel : {mot.get('niveau', 'modere')} ({mot.get('camera_estimee', '')})",
        ],
        "narrative_structure": analysis.get("narrative_sections") or [],
        "shot_pattern": {
            "duree_moyenne_cible_s": mean_shot,
            "nb_plans_reference": obs.get("nb_plans", 1),
            "duree_cible_totale_s": round(dur, 2),
        },
        "transition_rules": {
            "type_dominant": (analysis.get("transitions") or [{}])[0].get("type", "coupe_franche") if analysis.get("transitions") else "coupe_franche",
            "regle": "Alterner coupes franches sur attaque audio et fondus uniquement aux ruptures de section.",
        },
        "motion_rules": {
            "intensite": mot.get("niveau", "modere"),
            "principe": "Recadrages légers ou mouvements fluides cohérents sans surcharge visuelle.",
        },
        "color_system": {
            "palette_extraite_hex": [c.get("hex") for c in (vis.get("palette_dominante") or [])],
            "luminance_cible": vis.get("luminance_moyenne"),
            "contraste_cible": vis.get("contraste_moyen"),
        },
        "typography_system": {
            "note": "Utiliser les polices et contrastes WCAG AA du Brand DNA du projet (jamais copiés d'une œuvre tierce).",
        },
        "audio_rules": {
            "bpm_cible": aud.get("bpm_estime"),
            "loudness_cible_lufs": -14.0,
            "alignement": "Caler les changements de plans sur les temps forts ou phrases.",
        },
        "asset_requirements": [
            "Nouveaux rushs originaux autorisés ou générés localement",
            "Voix off publiable (enregistrée ou TTS sous licence vérifiée)",
            "Musique autorisée au tempo compatible",
        ],
        "implementation_options": ["storyboard", "ffmpeg", "hyperframes", "remotion"],
        "constraints": [
            "INTERDICTION de copier plan par plan une vidéo protégée ou ses médias/polices propriétaires.",
            "Toujours produire une variante originale utilisant de nouveaux médias autorisés.",
        ],
    }


def reconstruct_original(
    recipe: Dict[str, Any],
    dest_dir: Path,
    target: str = "storyboard",
    media_sources: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Génère un squelette de reconstruction originale (storyboard / ffmpeg / hyperframes / remotion)."""
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    targets_valid = {"storyboard", "ffmpeg", "hyperframes", "remotion"}
    if target not in targets_valid:
        raise ValueError(f"cible inconnue {target!r} (valides : {', '.join(sorted(targets_valid))})")

    recipe_path = dest / "creative-recipe.json"
    recipe_path.write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    shot_pat = recipe.get("shot_pattern") or {}
    mean_d = max(0.8, float(shot_pat.get("duree_moyenne_cible_s") or 2.5))
    nb = max(1, min(12, int(shot_pat.get("nb_plans_reference") or 4)))
    palette = (recipe.get("color_system") or {}).get("palette_extraite_hex") or ["#111827", "#3B82F6", "#F9FAFB"]
    bg = palette[0]
    fg = palette[-1] if len(palette) > 1 else "#F9FAFB"
    srcs = list(media_sources or [f"nouveau_media_{i + 1}.mp4" for i in range(nb)])
    created: List[str] = [str(recipe_path)]

    if target == "storyboard":
        lines = [
            f"# Storyboard original — {recipe.get('objective', 'production')}",
            "",
            f"- Durée moyenne par plan visée : **{mean_d:.1f} s**",
            f"- Palette de référence : `{', '.join(palette)}`",
            f"- Contrainte : {(recipe.get('constraints') or [''])[0]}",
            "",
            "| Plan | Section | Durée | Média à utiliser | Note éditoriale |",
            "|---|---|---|---|---|",
        ]
        for i in range(nb):
            sec = "accroche" if i == 0 else ("conclusion" if i == nb - 1 and nb > 2 else "corps")
            m = srcs[i % len(srcs)]
            lines.append(f"| P{i + 1:02d} | {sec} | {mean_d:.1f} s | `{m}` | Plan original inspiré du rythme |")
        sb = dest / "storyboard-original.md"
        sb.write_text("\n".join(lines) + "\n", encoding="utf-8")
        created.append(str(sb))

    elif target == "ffmpeg":
        plan = {
            "mode": "ffmpeg_concat_original",
            "duree_plan_s": mean_d,
            "plans": [{"index": i + 1, "source": srcs[i % len(srcs)], "in_s": 0.0, "duree_s": mean_d} for i in range(nb)],
        }
        fp = dest / "plan-ffmpeg.json"
        fp.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        created.append(str(fp))

    elif target == "hyperframes":
        html = (
            "<!doctype html>\n<html lang=\"fr\">\n<head><meta charset=\"utf-8\">\n"
            "<title>Composition HyperFrames Originale</title>\n"
            f"<style>body{{margin:0;background:{bg};color:{fg};font-family:system-ui,sans-serif;display:grid;place-items:center;height:100vh;}}</style>\n"
            "</head>\n<body>\n"
            f"  <main data-hf-duration=\"{mean_d * nb:.1f}\">\n"
            f"    <h1>{recipe.get('objective', 'Production Originale')}</h1>\n"
            f"    <p>{nb} plans originaux — rythme {mean_d:.1f}s</p>\n"
            "  </main>\n</body>\n</html>\n"
        )
        hp = dest / "composition-hyperframes.html"
        hp.write_text(html, encoding="utf-8")
        created.append(str(hp))

    elif target == "remotion":
        tsx = (
            "import React from 'react';\n"
            "// Référence documentation officielle via @remotion/mcp\n"
            "export const OriginalComposition: React.FC<{title: string}> = ({title}) => (\n"
            f"  <div style={{{{flex: 1, backgroundColor: '{bg}', color: '{fg}', display: 'flex', alignItems: 'center', justifyContent: 'center'}}}}>\n"
            "    <h1>{title}</h1>\n"
            "  </div>\n"
            ");\n"
        )
        rp = dest / "OriginalComposition.tsx"
        rp.write_text(tsx, encoding="utf-8")
        created.append(str(rp))

    return {"cible": target, "dossier": str(dest), "fichiers_crees": created}
