"""Caption Studio : mots horodatés → répliques lisibles → SRT, WebVTT, ASS (style de marque, karaoké optionnel).

Règles par défaut (modifiables, et reprises par `video-kit qc --srt`) : 42 caractères par ligne, 2 lignes,
20 caractères par seconde, réplique entre 0,8 et 6 s, coupe aux fins de phrase et aux pauses.
Les marges « zone sûre » des formats verticaux sont des choix prudents du kit, pas des valeurs publiées par
les plateformes : vérifier visuellement (watch-video) sur la vidéo finale.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

Word = Dict[str, Any]
Cue = Dict[str, Any]

SENTENCE_END = re.compile(r"[.!?…]+[»\"')]*$")
CLAUSE_END = re.compile(r"[,;:]$")

# marges (fraction de la hauteur / largeur) : choix prudents, non officiels
SAFE_ZONES = {
    "youtube": {"bas": 0.08, "cotes": 0.06},
    "shorts": {"bas": 0.25, "cotes": 0.08},
    "tiktok": {"bas": 0.25, "cotes": 0.10},
}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def build_cues(words: Sequence[Word], max_chars: int = 42, max_lines: int = 2, max_cps: float = 20.0,
               min_dur: float = 0.8, max_dur: float = 6.0, pause_split: float = 0.6, min_gap: float = 0.08) -> List[Cue]:
    """Regroupe les mots en répliques. Une réplique se termine : à une fin de phrase, à une pause ≥ `pause_split`,
    quand le mot suivant ferait dépasser max_chars × max_lines ou `max_dur`, ou (après une virgule) quand elle
    est déjà à plus des deux tiers de sa taille maximale."""
    limit = max_chars * max_lines
    cues: List[Cue] = []
    cur: List[Word] = []

    def flush() -> None:
        if cur:
            cues.append({"words": list(cur), "start": cur[0]["debut"], "end": cur[-1]["fin"]})
            cur.clear()

    for i, w in enumerate(words):
        text = _clean(w["mot"])
        if not text:
            continue
        if cur:
            length = len(" ".join(_clean(x["mot"]) for x in cur)) + 1 + len(text)
            gap = w["debut"] - cur[-1]["fin"]
            if length > limit or w["fin"] - cur[0]["debut"] > max_dur or gap >= pause_split:
                flush()
        cur.append({**w, "mot": text})
        cur_len = len(" ".join(x["mot"] for x in cur))
        if SENTENCE_END.search(text) or (CLAUSE_END.search(text) and cur_len > limit * 2 / 3):
            flush()
    flush()
    # minutage : durée de lecture suffisante sans chevaucher la suivante
    for i, c in enumerate(cues):
        c["text"] = " ".join(x["mot"] for x in c["words"])
        c["lines"] = split_lines(c["text"], max_chars, max_lines)
        need = max(min_dur, len(c["text"]) / max_cps)
        nxt = cues[i + 1]["start"] - min_gap if i + 1 < len(cues) else float("inf")
        c["end"] = round(min(max(c["end"], c["start"] + need), max(nxt, c["end"])), 3)
        c["start"] = round(c["start"], 3)
    return cues


def split_lines(text: str, max_chars: int = 42, max_lines: int = 2) -> List[str]:
    """Coupe en lignes ≤ max_chars, équilibrées (la coupe la plus proche du milieu, de préférence après une
    ponctuation). Un mot plus long que la ligne reste entier."""
    if len(text) <= max_chars or max_lines == 1:
        return [text]
    words = text.split(" ")
    best: Optional[Tuple[float, int]] = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        if len(a) > max_chars:
            break
        over = max(0, len(b) - max_chars)
        score = over * 100 + abs(len(a) - len(b)) - (6 if CLAUSE_END.search(a) or SENTENCE_END.search(a) else 0) \
            + (0 if len(a) >= len(b) else 2)  # légère préférence pour une première ligne plus longue
        if best is None or score < best[0]:
            best = (score, k)
    if best is None:
        return [text]
    first, rest = " ".join(words[:best[1]]), " ".join(words[best[1]:])
    return [first] + (split_lines(rest, max_chars, max_lines - 1) if max_lines > 2 else [rest])


# ---------------------------------------------------------------------------- écrivains
def _ts(t: float, sep: str = ",") -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def to_srt(cues: Sequence[Cue]) -> str:
    out = []
    for i, c in enumerate(cues, 1):
        out.append(f"{i}\n{_ts(c['start'])} --> {_ts(c['end'])}\n" + "\n".join(c["lines"]) + "\n")
    return "\n".join(out)


def to_vtt(cues: Sequence[Cue]) -> str:
    out = ["WEBVTT", ""]
    for c in cues:
        out.append(f"{_ts(c['start'], '.')} --> {_ts(c['end'], '.')}")
        out.extend(_vtt_escape(l) for l in c["lines"])
        out.append("")
    return "\n".join(out)


def _vtt_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("-->", "--&gt;")


def _ass_time(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _ass_color(hex_color: Optional[str], default: str, alpha: int = 0) -> str:
    h = (hex_color or default).lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ass_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def ass_style(brand: Optional[Dict[str, Any]], width: int, height: int, preset: str = "youtube") -> Dict[str, Any]:
    st = (brand or {}).get("sous_titres", {}) or {}
    cols = (brand or {}).get("couleurs", {}) or {}
    zone = SAFE_ZONES.get(preset, SAFE_ZONES["youtube"])
    size = st.get("taille_px") or round(height * (0.045 if width >= height else 0.032))
    return {
        "font": st.get("police") or ((brand or {}).get("polices", {}) or {}).get("texte") or "Arial",
        "size": int(size),
        "primary": _ass_color(st.get("couleur") or cols.get("texte"), "#FFFFFF"),
        "karaoke": _ass_color(cols.get("primaire"), "#FFD400"),
        "outline_color": _ass_color(st.get("contour"), "#000000"),
        "outline": max(2, round(int(size) / 14)),
        "margin_v": int(round(height * zone["bas"])),
        "margin_lr": int(round(width * zone["cotes"])),
        "align": 8 if st.get("position") == "haut" else (5 if st.get("position") == "centre" else 2),
    }


def to_ass(cues: Sequence[Cue], width: int = 1920, height: int = 1080, brand: Optional[Dict[str, Any]] = None,
           preset: str = "youtube", karaoke: bool = False, title: str = "video-kit") -> str:
    s = ass_style(brand, width, height, preset)
    head = [
        "[Script Info]", f"Title: {title}", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        # en karaoké, \k colore de SecondaryColour (avant) vers PrimaryColour (après) : primaire = couleur d'accent
        f"Style: Default,{s['font']},{s['size']},{s['karaoke'] if karaoke else s['primary']},"
        f"{s['primary'] if karaoke else s['karaoke']},{s['outline_color']},&H80000000,-1,0,0,0,100,100,0,0,1,"
        f"{s['outline']},0,{s['align']},{s['margin_lr']},{s['margin_lr']},{s['margin_v']},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    lines = []
    for c in cues:
        if karaoke:
            text = _karaoke(c)
        else:
            text = "\\N".join(_ass_escape(l) for l in c["lines"])
        lines.append(f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},Default,,0,0,0,,{text}")
    return "\n".join(head + lines) + "\n"


def _karaoke(c: Cue) -> str:
    """\\k en centisecondes par mot, en respectant les retours à la ligne de la réplique."""
    words = c["words"]
    breaks, n = set(), 0
    for line in c["lines"][:-1]:
        n += len(line.split(" "))
        breaks.add(n)
    parts, t = [], c["start"]
    for i, w in enumerate(words):
        end = words[i + 1]["debut"] if i + 1 < len(words) else c["end"]
        dur = max(1, int(round((end - t) * 100)))
        t += dur / 100
        sep = "\\N" if i + 1 in breaks else " "
        parts.append(f"{{\\k{dur}}}{_ass_escape(w['mot'])}" + (sep if i + 1 < len(words) else ""))
    lead = int(round((words[0]["debut"] - c["start"]) * 100))
    return (f"{{\\k{lead}}}" if lead > 0 else "") + "".join(parts)


def write_all(cues: Sequence[Cue], base: Path, width: int, height: int, brand: Optional[Dict[str, Any]] = None,
              preset: str = "youtube", karaoke: bool = False) -> Dict[str, str]:
    base = Path(base)
    files = {k: base.with_name(base.name + "." + k) for k in ("srt", "vtt", "ass")}
    files["srt"].write_text(to_srt(cues), encoding="utf-8")
    files["vtt"].write_text(to_vtt(cues), encoding="utf-8")
    files["ass"].write_text(to_ass(cues, width, height, brand, preset, karaoke, base.stem), encoding="utf-8")
    return {k: str(v) for k, v in files.items()}


def shift_words(words: Sequence[Word], keeps: Sequence[Tuple[float, float]], offset: float = 0.0) -> List[Word]:
    """Reporte les mots d'une source sur la timeline montée (plages gardées mises bout à bout à partir de
    `offset`). Chaque mot va dans la plage qui en contient le plus ; il est retiré s'il en reste moins de la moitié."""
    starts, t = [], offset
    for a, b in keeps:
        starts.append(t)
        t += b - a
    out = []
    for w in words:
        dur = max(w["fin"] - w["debut"], 1e-6)
        best = max(range(len(keeps)), default=None,
                   key=lambda k: min(w["fin"], keeps[k][1]) - max(w["debut"], keeps[k][0]))
        if best is None:
            continue
        a, b = keeps[best]
        lo, hi = max(w["debut"], a), min(w["fin"], b)
        if hi - lo >= 0.5 * dur:
            out.append({**w, "debut": round(starts[best] + lo - a, 3), "fin": round(starts[best] + hi - a, 3)})
    return out
