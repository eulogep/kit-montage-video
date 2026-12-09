"""Moteur Beat Sync P7 — analyse musicale multi-bande (Python stdlib) et montage rythmique éditorial.

Remplace l'heuristique par seuils simples (`rythme_audio` P2) par :
  - une enveloppe d'attaques 3 bandes à 100 Hz (graves, médiums, aigus) ;
  - une estimation du tempo par autocorrélation + pondération logarithmique anti-octave ;
  - un suivi des battements par programmation dynamique (Ellis 2007) ;
  - la détection des temps forts / débuts de mesures, changements de tempo, ruptures et drops ;
  - 7 styles de montage musical respectant les contraintes éditoriales (durée minimale, respiration, continuité).
"""
from __future__ import annotations

import array
import json
import math
import statistics
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import trusted_which
from .timeline import Clip, Timeline, media_info


MONTAGE_STYLES: Dict[str, Dict[str, Any]] = {
    "energique": {
        "titre": "Montage énergique",
        "min_plan_s": 0.65,
        "max_plan_s": 2.4,
        "sync_mode": "temps_fort",
        "transition": "cut",
        "respiration_min_s": 1.2,
        "description": "Coupes dynamiques sur les temps forts et drops, sans couper sous 0,65 s.",
    },
    "cinematique": {
        "titre": "Montage cinématique",
        "min_plan_s": 2.4,
        "max_plan_s": 7.5,
        "sync_mode": "mesure",
        "transition": "crossfade",
        "respiration_min_s": 3.0,
        "description": "Plans longs calés sur les débuts de mesure et les montées émotionnelles.",
    },
    "publicitaire": {
        "titre": "Montage publicitaire",
        "min_plan_s": 0.9,
        "max_plan_s": 3.0,
        "sync_mode": "temps_fort",
        "transition": "cut",
        "respiration_min_s": 1.5,
        "description": "Accroche rapide puis rythme régulier sur temps forts et ruptures.",
    },
    "sportif": {
        "titre": "Montage sportif",
        "min_plan_s": 0.55,
        "max_plan_s": 2.0,
        "sync_mode": "chaque_temps_sel",
        "transition": "cut",
        "respiration_min_s": 1.0,
        "description": "Haute réactivité sur les attaques et drops, avec respiration en basse énergie.",
    },
    "clip_musical": {
        "titre": "Clip musical",
        "min_plan_s": 0.75,
        "max_plan_s": 3.8,
        "sync_mode": "phrase",
        "transition": "cut",
        "respiration_min_s": 1.6,
        "description": "Alternance phrasé / drops et respect strict des silences musicaux.",
    },
    "documentaire": {
        "titre": "Montage documentaire",
        "min_plan_s": 3.2,
        "max_plan_s": 10.0,
        "sync_mode": "phrase",
        "transition": "crossfade",
        "respiration_min_s": 4.0,
        "description": "Priorité absolue à la lisibilité et aux respirations ; coupes en fin de phrase musicale.",
    },
    "calme": {
        "titre": "Montage calme",
        "min_plan_s": 3.8,
        "max_plan_s": 12.0,
        "sync_mode": "rupture",
        "transition": "crossfade",
        "respiration_min_s": 4.5,
        "description": "Transitions douces synchronisées uniquement sur les ruptures et changements de section.",
    },
}


def extract_pcm_mono(
    src: str,
    sample_rate: int = 11025,
    start_s: Optional[float] = None,
    duration_s: Optional[float] = None,
    timeout: int = 180,
) -> Tuple[List[float], int]:
    """Décode l'audio d'un fichier en PCM mono normalisé [-1.0, 1.0] via ffmpeg."""
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg introuvable")
    cmd = [ffmpeg, "-v", "error", "-nostdin"]
    if start_s is not None and start_s > 0:
        cmd.extend(["-ss", f"{float(start_s):.3f}"])
    cmd.extend(["-i", str(src)])
    if duration_s is not None and duration_s > 0:
        cmd.extend(["-t", f"{float(duration_s):.3f}"])
    cmd.extend(["-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-"])
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace")[-300:]
        raise ValueError(f"décodage audio impossible : {err}")
    raw = proc.stdout
    if len(raw) < 2:
        return [], sample_rate
    if len(raw) % 2:
        raw = raw[:-1]
    arr = array.array("h")
    arr.frombytes(raw)
    inv = 1.0 / 32768.0
    return [x * inv for x in arr], sample_rate


def onset_envelope(samples: Sequence[float], sr: int = 11025, env_rate: float = 100.0) -> Dict[str, Any]:
    """Calcule une enveloppe d'attaques 3 bandes à `env_rate` Hz en O(N) stdlib.

    Bandes approximées par filtres IIR/FIR temporels du 1er ordre :
      - graves (~< 250 Hz) : passe-bas rapide
      - médiums (250–2200 Hz) : bande intermédiaire
      - aigus (> 2200 Hz) : différentiateur haute fréquence
    """
    n = len(samples)
    if n < 8:
        return {"env": [], "low": [], "mid": [], "high": [], "rms": [], "times": [], "env_rate": env_rate}
    hop = max(1, int(round(sr / env_rate)))
    actual_rate = sr / hop

    # Coefficients passe-bas 1er ordre : alpha = dt / (RC + dt)
    alpha_low = 0.14   # ~260 Hz à 11025 Hz
    alpha_mid = 0.62   # ~1800 Hz à 11025 Hz
    lp_low = 0.0
    lp_mid = 0.0

    e_low: List[float] = []
    e_mid: List[float] = []
    e_high: List[float] = []
    rms_list: List[float] = []
    times: List[float] = []

    prev_x = 0.0
    idx = 0
    inv_hop = 1.0 / hop
    while idx + hop <= n:
        s_low = 0.0
        s_mid = 0.0
        s_high = 0.0
        s_tot = 0.0
        for j in range(idx, idx + hop):
            x = samples[j]
            lp_low += alpha_low * (x - lp_low)
            lp_mid += alpha_mid * (x - lp_mid)
            band_mid = lp_mid - lp_low
            band_high = x - lp_mid
            # Légère accentuation des transitoires rapides
            trans = abs(x - prev_x)
            prev_x = x
            s_low += lp_low * lp_low
            s_mid += band_mid * band_mid
            s_high += band_high * band_high + 0.15 * trans * trans
            s_tot += x * x
        e_low.append(math.log1p(120.0 * math.sqrt(s_low * inv_hop)))
        e_mid.append(math.log1p(120.0 * math.sqrt(s_mid * inv_hop)))
        e_high.append(math.log1p(120.0 * math.sqrt(s_high * inv_hop)))
        rms_list.append(math.sqrt(s_tot * inv_hop))
        times.append(round((idx + 0.5 * hop) / sr, 4))
        idx += hop

    # Flux demi-onde (variation positive lissée sur 1 trame)
    m = len(e_low)
    env = [0.0] * m
    for i in range(1, m):
        dl = max(0.0, e_low[i] - 0.85 * e_low[i - 1])
        dm = max(0.0, e_mid[i] - 0.85 * e_mid[i - 1])
        dh = max(0.0, e_high[i] - 0.85 * e_high[i - 1])
        # Pondération privilégiant l'impact basse+médium (kick/snare) sans ignorer le hi-hat
        env[i] = 0.50 * dl + 0.35 * dm + 0.15 * dh

    # Normalisation par soustraction de médiane locale adaptative + mise à l'échelle [0, 1]
    win = max(5, int(round(0.35 * actual_rate)))
    norm_env = [0.0] * m
    for i in range(m):
        lo = max(0, i - win)
        hi = min(m, i + win + 1)
        loc_mean = sum(env[lo:hi]) / (hi - lo)
        norm_env[i] = max(0.0, env[i] - 0.85 * loc_mean)
    peak = max(norm_env) if norm_env else 0.0
    if peak > 1e-9:
        inv_p = 1.0 / peak
        norm_env = [v * inv_p for v in norm_env]

    return {
        "env": norm_env,
        "low": e_low,
        "mid": e_mid,
        "high": e_high,
        "rms": rms_list,
        "times": times,
        "env_rate": actual_rate,
    }


def estimate_tempo(
    env: Sequence[float],
    env_rate: float = 100.0,
    min_bpm: float = 65.0,
    max_bpm: float = 185.0,
    prior_bpm: float = 118.0,
) -> Dict[str, Any]:
    """Estime le tempo (BPM) par autocorrélation + filtre en peigne + prior log-BPM anti-octave."""
    n = len(env)
    if n < int(env_rate * 2.0) or max(env, default=0.0) <= 1e-9:
        return {"bpm": None, "confiance": 0.0, "candidats": []}

    mean_e = sum(env) / n
    centered = [v - mean_e for v in env]
    var_sum = sum(v * v for v in centered)
    if var_sum <= 1e-12:
        return {"bpm": None, "confiance": 0.0, "candidats": []}

    lag_min = max(4, int(round(env_rate * 60.0 / max_bpm)))
    lag_max = min(n // 2, int(round(env_rate * 60.0 / min_bpm)))
    if lag_max <= lag_min:
        return {"bpm": None, "confiance": 0.0, "candidats": []}

    # Autocorrélation brute sur la plage [lag_min, lag_max * 2]
    max_needed = min(n - 1, lag_max * 2 + 2)
    ac = [0.0] * (max_needed + 1)
    for lag in range(lag_min // 2, max_needed + 1):
        s = 0.0
        limit = n - lag
        for i in range(limit):
            s += centered[i] * centered[i + lag]
        ac[lag] = s / max(1, limit)

    ac_pos_max = max((ac[l] for l in range(lag_min, lag_max + 1)), default=0.0)
    if ac_pos_max <= 0:
        return {"bpm": None, "confiance": 0.0, "candidats": []}

    scores: List[Tuple[float, float, int]] = []
    sigma_oct = 0.72  # Prior log-normal centré à `prior_bpm` pour résoudre 65 vs 130 ou 90 vs 180
    for lag in range(lag_min, lag_max + 1):
        bpm = 60.0 * env_rate / lag
        # Filtre en peigne harmonique (fondamentale + double période + demi-période pondérée)
        comb = ac[lag]
        if lag * 2 < len(ac):
            comb += 0.35 * max(0.0, ac[lag * 2])
        if lag // 2 >= 2:
            comb += 0.15 * max(0.0, ac[lag // 2])
        prior = math.exp(-0.5 * (math.log2(bpm / prior_bpm) / sigma_oct) ** 2)
        score = max(0.0, comb) * prior
        scores.append((score, bpm, lag))

    scores.sort(key=lambda t: -t[0])
    best_score, best_bpm, best_lag = scores[0]
    total_top = sum(s for s, _, _ in scores[:8]) or 1.0
    # Confiance normalisée combine régularité périodique + séparation de crête
    ac_norm = max(0.0, min(1.0, ac[best_lag] / (var_sum / n + 1e-12)))
    sharpness = best_score / total_top
    conf = round(min(1.0, 0.65 * ac_norm * 1.4 + 0.35 * sharpness * 2.0), 3)

    candidats: List[Dict[str, Any]] = []
    for s, b, _ in scores:
        if all(abs(b - c["bpm"]) >= 4.0 for c in candidats):
            candidats.append({"bpm": round(b, 2), "score": round(s / max(best_score, 1e-9), 3)})
        if len(candidats) >= 5:
            break

    return {"bpm": round(best_bpm, 2), "confiance": conf, "candidats": candidats}


def track_beats(
    env: Sequence[float],
    bpm: Optional[float],
    env_rate: float = 100.0,
    tightness: float = 100.0,
) -> List[float]:
    """Suit les battements par programmation dynamique (Ellis 2007)."""
    n = len(env)
    if n < 10 or not bpm or bpm <= 0:
        return []
    period = env_rate * 60.0 / float(bpm)
    if period < 4:
        return []

    win_min = max(2, int(round(0.5 * period)))
    win_max = min(n - 1, int(round(2.0 * period)))
    cum = [0.0] * n
    back = [-1] * n

    # Pénalité quadratique précalculée sur les sauts de période
    penalties = {}
    for d in range(win_min, win_max + 1):
        ratio = math.log(d / period)
        penalties[d] = tightness * ratio * ratio

    for t in range(n):
        best_val = float(env[t])
        best_prev = -1
        t_start = max(0, t - win_max)
        t_end = t - win_min
        if t_end >= t_start:
            best_best = -1e18
            for p in range(t_start, t_end + 1):
                cand = cum[p] - penalties[t - p]
                if cand > best_best:
                    best_best = cand
                    best_prev = p
            if best_prev != -1:
                cand_score = float(env[t]) + best_best
                if cand_score > best_val:
                    best_val = cand_score
                else:
                    best_prev = -1
        cum[t] = best_val
        back[t] = best_prev

    # Remonter depuis le meilleur sommet dans la dernière fenêtre
    tail_start = max(0, n - int(round(1.5 * period)))
    cur = max(range(tail_start, n), key=lambda i: cum[i])
    indices: List[int] = []
    while cur >= 0:
        indices.append(cur)
        cur = back[cur]
    indices.reverse()
    return [round(i / env_rate, 3) for i in indices]


def detect_downbeats(
    beats: Sequence[float],
    env: Sequence[float],
    low: Sequence[float],
    env_rate: float = 100.0,
    meter: int = 4,
) -> List[float]:
    """Identifie les débuts de mesure (phase 0..meter-1 maximisant l'accent grave + attaque)."""
    if len(beats) < meter:
        return list(beats[:1])
    n = len(env)
    phase_scores = [0.0] * meter
    phase_counts = [0] * meter
    for idx, bt in enumerate(beats):
        frame = min(n - 1, max(0, int(round(bt * env_rate))))
        lo_idx = max(0, frame - 2)
        hi_idx = min(n, frame + 3)
        attack = max(env[lo_idx:hi_idx])
        bass = max(low[lo_idx:hi_idx]) if low else 0.0
        phase_scores[idx % meter] += attack + 0.25 * bass
        phase_counts[idx % meter] += 1
    best_phase = max(
        range(meter),
        key=lambda p: phase_scores[p] / max(1, phase_counts[p]),
    )
    return [beats[i] for i in range(best_phase, len(beats), meter)]


def detect_tempo_changes(
    env: Sequence[float],
    env_rate: float = 100.0,
    window_s: float = 7.0,
    hop_s: float = 3.5,
) -> List[Dict[str, Any]]:
    """Détecte les changements de tempo sur fenêtres glissantes."""
    w = max(int(window_s * env_rate), 200)
    h = max(int(hop_s * env_rate), 100)
    n = len(env)
    if n < w + h:
        return []
    segments: List[Tuple[float, float, float]] = []
    pos = 0
    while pos + w <= n:
        est = estimate_tempo(env[pos:pos + w], env_rate=env_rate)
        if est.get("bpm") and est.get("confiance", 0.0) >= 0.32:
            segments.append((round(pos / env_rate, 2), est["bpm"], est["confiance"]))
        pos += h
    changes: List[Dict[str, Any]] = []
    for i in range(1, len(segments)):
        t_prev, bpm_prev, _ = segments[i - 1]
        t_cur, bpm_cur, conf_cur = segments[i]
        # Ignorer les simples écarts d'octave purs (x2 ou /2) sauf bascule franche
        ratio = bpm_cur / max(bpm_prev, 1e-6)
        if 1.92 <= ratio <= 2.08 or 0.48 <= ratio <= 0.52:
            continue
        diff = abs(bpm_cur - bpm_prev)
        if diff >= 6.0 and diff / max(bpm_prev, 1.0) >= 0.07:
            changes.append({
                "temps_s": t_cur,
                "bpm_avant": bpm_prev,
                "bpm_apres": bpm_cur,
                "confiance": conf_cur,
            })
    return changes


def detect_breaks_and_drops(
    env: Sequence[float],
    rms: Sequence[float],
    low: Sequence[float],
    times: Sequence[float],
) -> Dict[str, Any]:
    """Détecte les ruptures d'énergie, drops et silences musicaux."""
    n = len(rms)
    if n < 20 or not times:
        return {"ruptures": [], "drops": [], "silences_musicaux": [], "courbe_energie": []}

    # Lissage sur ~0,6 s
    win = max(5, min(60, n // 15))
    half = win // 2
    smooth_rms = [
        sum(rms[max(0, i - half):min(n, i + half + 1)]) / (min(n, i + half + 1) - max(0, i - half))
        for i in range(n)
    ]
    med_rms = statistics.median(smooth_rms) or 1e-6
    p90 = sorted(smooth_rms)[int(0.9 * (n - 1))]

    # Silences musicaux (< 12% de la médiane durant >= 0,35 s)
    sil_thresh = 0.12 * max(med_rms, p90 * 0.25)
    silences: List[Dict[str, float]] = []
    in_sil = False
    sil_start = 0.0
    for i, val in enumerate(smooth_rms):
        if val <= sil_thresh and not in_sil:
            in_sil = True
            sil_start = times[i]
        elif val > sil_thresh and in_sil:
            in_sil = False
            dur = round(times[i] - sil_start, 3)
            if dur >= 0.35:
                silences.append({"debut": round(sil_start, 3), "fin": round(times[i], 3), "duree": dur})
    if in_sil:
        dur = round(times[-1] - sil_start, 3)
        if dur >= 0.35:
            silences.append({"debut": round(sil_start, 3), "fin": round(times[-1], 3), "duree": dur})

    # Ruptures & drops : comparaison entre fenêtre avant [t-1.5s, t] et fenêtre après [t, t+1.5s]
    step_15 = min(n // 4, 150)
    ruptures: List[Dict[str, Any]] = []
    drops: List[Dict[str, Any]] = []
    last_ev = -2.5
    if step_15 >= 15:
        for i in range(step_15, n - step_15, 10):
            t_cur = times[i]
            if t_cur - last_ev < 2.0:
                continue
            pre_rms = sum(smooth_rms[i - step_15:i]) / step_15
            post_rms = sum(smooth_rms[i:i + step_15]) / step_15
            pre_low = sum(low[i - step_15:i]) / step_15
            post_low = sum(low[i:i + step_15]) / step_15
            # Drop : baisse ou calme relatif suivi d'un saut fort de RMS et de grave
            if pre_rms < 0.75 * med_rms and post_rms > 1.35 * max(pre_rms, 1e-6) and post_low > pre_low + 0.35:
                drops.append({
                    "temps_s": round(t_cur, 2),
                    "intensite_avant": round(pre_rms / med_rms, 2),
                    "intensite_apres": round(post_rms / med_rms, 2),
                })
                last_ev = t_cur
            elif abs(post_rms - pre_rms) > 0.55 * med_rms and (
                post_rms > 1.55 * max(pre_rms, 1e-6) or pre_rms > 1.55 * max(post_rms, 1e-6)
            ):
                ruptures.append({
                    "temps_s": round(t_cur, 2),
                    "direction": "montee" if post_rms > pre_rms else "chute",
                    "amplitude_rel": round(abs(post_rms - pre_rms) / med_rms, 2),
                })
                last_ev = t_cur

    # Courbe d'énergie compactée par secondes
    courbe: List[Dict[str, float]] = []
    max_t = int(math.ceil(times[-1]))
    for sec in range(max_t):
        vals = [smooth_rms[k] for k, tt in enumerate(times) if sec <= tt < sec + 1]
        if vals:
            courbe.append({"seconde": float(sec), "energie_rel": round(sum(vals) / len(vals) / med_rms, 3)})

    return {
        "ruptures": ruptures,
        "drops": drops,
        "silences_musicaux": silences,
        "courbe_energie": courbe,
    }


def analyze_music(src: str, max_duration_s: Optional[float] = 180.0, prior_bpm: float = 118.0) -> Dict[str, Any]:
    """Analyse musicale complète : BPM, battements, mesures, changements de tempo, drops, ruptures."""
    p = Path(src)
    if not p.exists():
        raise FileNotFoundError(f"fichier introuvable : {src}")
    info = media_info(str(p))
    if not info.get("audio"):
        raise ValueError(f"aucune piste audio : {src}")

    samples, sr = extract_pcm_mono(str(p), duration_s=max_duration_s)
    feat = onset_envelope(samples, sr=sr, env_rate=100.0)
    tempo = estimate_tempo(feat["env"], env_rate=feat["env_rate"], prior_bpm=prior_bpm)
    beats = track_beats(feat["env"], tempo.get("bpm"), env_rate=feat["env_rate"])
    downbeats = detect_downbeats(beats, feat["env"], feat["low"], env_rate=feat["env_rate"], meter=4)
    phrases = downbeats[::2] if len(downbeats) >= 2 else list(downbeats)
    tempo_changes = detect_tempo_changes(feat["env"], env_rate=feat["env_rate"])
    dynamics = detect_breaks_and_drops(feat["env"], feat["rms"], feat["low"], feat["times"])

    return {
        "source": str(p),
        "methode": "stdlib_3band_ellis_dp",
        "duree_analysee_s": round(len(samples) / sr, 3),
        "bpm": tempo.get("bpm"),
        "confiance_bpm": tempo.get("confiance"),
        "candidats_bpm": tempo.get("candidats", []),
        "battements": beats,
        "temps_forts_mesure": downbeats,
        "phrases": phrases,
        "changements_tempo": tempo_changes,
        "ruptures": dynamics["ruptures"],
        "drops": dynamics["drops"],
        "silences_musicaux": dynamics["silences_musicaux"],
        "courbe_energie": dynamics["courbe_energie"],
        "styles_disponibles": list(MONTAGE_STYLES.keys()),
    }


def plan_musical_montage(
    analysis: Dict[str, Any],
    clips: Sequence[Dict[str, Any]],
    style: str = "energique",
    fps: float = 25.0,
    total_duration: Optional[float] = None,
    width: int = 1920,
    height: int = 1080,
) -> Dict[str, Any]:
    """Génère une Timeline éditoriale synchronisée sur l'analyse musicale.

    Contraintes éditoriales appliquées :
      - Ne coupe pas en dessous de `min_plan_s` ;
      - Protège les plans marqués `importance == "haute"` (durée >= `respiration_min_s`) ;
      - Respecte la variété en évitant de répéter le même média deux fois de suite quand >= 2 clips existent ;
      - Écarte les coupes tombant en plein silence musical lorsque la bande comporte un autre repère proche.
    """
    if style not in MONTAGE_STYLES:
        raise ValueError(f"style inconnu {style!r} (valides : {', '.join(MONTAGE_STYLES)})")
    if not clips:
        raise ValueError("au moins un clip vidéo requis pour planifier le montage")

    cfg = MONTAGE_STYLES[style]
    dur = float(total_duration or analysis.get("duree_analysee_s") or 10.0)
    dur = max(1.0, dur)

    mode = cfg["sync_mode"]
    beats = list(analysis.get("battements") or [])
    downbeats = list(analysis.get("temps_forts_mesure") or [])
    phrases = list(analysis.get("phrases") or [])
    drops = [d["temps_s"] for d in (analysis.get("drops") or []) if "temps_s" in d]
    ruptures = [r["temps_s"] for r in (analysis.get("ruptures") or []) if "temps_s" in r]
    silences = list(analysis.get("silences_musicaux") or [])

    if mode == "chaque_temps_sel":
        candidates = sorted(set(beats + drops))
    elif mode == "temps_fort":
        candidates = sorted(set(downbeats + drops + [b for i, b in enumerate(beats) if i % 2 == 0]))
    elif mode == "mesure":
        candidates = sorted(set(downbeats + drops + ruptures))
    elif mode == "phrase":
        candidates = sorted(set(phrases + drops + ruptures))
    else:
        candidates = sorted(set(ruptures + drops + phrases))

    # Filtrage éditorial des points de coupe
    min_s = float(cfg["min_plan_s"])
    max_s = float(cfg["max_plan_s"])
    resp_s = float(cfg["respiration_min_s"])
    curve = {int(c["seconde"]): c["energie_rel"] for c in (analysis.get("courbe_energie") or [])}

    def _in_silence(t: float) -> bool:
        return any(s["debut"] + 0.05 < t < s["fin"] - 0.05 for s in silences)

    cut_points: List[float] = [0.0]
    last_cut = 0.0
    clip_idx = 0
    for cand in candidates:
        cur_clip = clips[clip_idx % len(clips)]
        eff_min = resp_s if cur_clip.get("importance") == "haute" else min_s
        # Respiration automatique quand l'énergie musicale locale est faible
        if curve.get(int(cand), 1.0) < 0.7:
            eff_min = max(eff_min, resp_s)
        if cand <= 0.1 or cand > dur - eff_min:
            continue
        if cand - last_cut < eff_min:
            continue
        if _in_silence(cand) and (cand - last_cut) < max_s:
            continue
        # Intercaler une coupe intermédiaire si un plan dépasse `max_plan_s`
        while cand - last_cut > max_s * 1.15:
            mid = round(last_cut + max_s, 3)
            if cand - mid < eff_min or dur - mid < eff_min:
                break
            cut_points.append(mid)
            last_cut = mid
            clip_idx += 1
        cut_points.append(round(cand, 3))
        last_cut = cand
        clip_idx += 1

    while dur - last_cut > max_s * 1.15:
        mid = round(last_cut + max_s, 3)
        if dur - mid < min_s:
            break
        cut_points.append(mid)
        last_cut = mid
    if dur - cut_points[-1] >= 0.25:
        cut_points.append(round(dur, 3))

    # Construction de la Timeline non destructive
    tl_clips: List[Clip] = []
    plan_cuts: List[Dict[str, Any]] = []
    n_src = len(clips)
    prev_media = None
    src_cursor = 0
    for i in range(len(cut_points) - 1):
        t0, t1 = cut_points[i], cut_points[i + 1]
        seg_dur = t1 - t0
        if seg_dur < 0.1:
            continue
        # Variété : éviter la répétition immédiate si n_src >= 2
        chosen = clips[src_cursor % n_src]
        if n_src >= 2 and chosen.get("media") == prev_media:
            src_cursor += 1
            chosen = clips[src_cursor % n_src]
        src_cursor += 1
        prev_media = chosen.get("media")

        c_in = float(chosen.get("in_s", 0.0))
        c_dur = float(chosen.get("duration_s") or seg_dur)
        use_dur = min(seg_dur, c_dur) if c_dur >= 0.2 else seg_dur
        f_in = int(round(c_in * fps))
        f_out = max(f_in + 1, f_in + int(round(use_dur * fps)))
        trans_type = cfg["transition"] if i > 0 and cfg["transition"] != "cut" else None
        trans_frames = max(1, int(round(0.4 * fps)))
        trans = {"type": trans_type, "frames": trans_frames, "duration_frames": trans_frames} if trans_type else None
        tl_clips.append(
            Clip(
                media=str(chosen["media"]),
                src_in=f_in,
                src_out=f_out,
                name=str(chosen.get("nom") or Path(str(chosen["media"])).name),
                has_audio=bool(chosen.get("has_audio", False)),
                has_video=True,
                transition_in=trans,
            )
        )
        # Calcul de la déviation par rapport au battement/repère le plus proche
        nearest_err_ms = None
        if beats and i > 0:
            nearest_err_ms = round(min(abs(t0 - b) for b in beats) * 1000.0, 1)
        plan_cuts.append({
            "index": i + 1,
            "debut_s": t0,
            "fin_s": t1,
            "duree_s": round(seg_dur, 3),
            "media": chosen["media"],
            "transition_entree": (trans["type"] if trans else "cut"),
            "erreur_sync_ms": nearest_err_ms,
        })

    tl = Timeline(
        name=f"montage-{style}",
        rate=fps,
        width=width,
        height=height,
        clips=tl_clips,
        metadata={
            "style": style,
            "bpm": analysis.get("bpm"),
            "methode_rythme": analysis.get("methode"),
            "musique_source": analysis.get("source"),
        },
    )
    errs = [c["erreur_sync_ms"] for c in plan_cuts if c["erreur_sync_ms"] is not None]
    durs = [c["duree_s"] for c in plan_cuts]
    return {
        "style": style,
        "configuration": cfg,
        "plans": len(tl_clips),
        "coupes": plan_cuts,
        "statistiques": {
            "duree_totale_s": round(float(tl.seconds(tl.duration_frames)), 3),
            "duree_plan_moy_s": round(sum(durs) / len(durs), 3) if durs else 0.0,
            "duree_plan_min_s": min(durs) if durs else 0.0,
            "ecart_sync_moy_ms": round(sum(errs) / len(errs), 1) if errs else None,
        },
        "timeline": tl,
    }
