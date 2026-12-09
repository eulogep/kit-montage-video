"""Couleurs de marque : écart perceptuel (CIEDE2000), contraste (WCAG 2.x) et part de la palette dans une vidéo.

Ce que mesure `palette_report` : sur des images échantillonnées (réduites), la part des pixels proches (ΔE00 ≤
tolérance) d'une couleur de la marque, et les couleurs dominantes hors palette. Ce n'est un critère utile que pour
des vidéos graphiques (motion design, écrans titres) : un tournage réel est presque entièrement « hors palette »,
c'est normal. Le contrôle ne dit donc jamais qu'une vidéo « respecte la marque » : il donne des mesures, et une
alerte seulement si un seuil a été demandé (`palette_min`).

Décodage : ffmpeg convertit l'image en RGB avec la matrice indiquée dans le fichier (BT.709, BT.601…) ; un
fichier sans indication est lu en BT.601 par ffmpeg. Les écarts mesurés sur des aplats encodés en H.264 4:2:0
sont dans docs/BENCHMARKS.md.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .core import run, trusted_which

HEX = re.compile(r"^#?([0-9A-Fa-f]{6})$")
RGB = Tuple[int, int, int]
LAB = Tuple[float, float, float]


def hex_to_rgb(h: str) -> RGB:
    m = HEX.match(h.strip())
    if not m:
        raise ValueError(f"couleur invalide : {h!r} (#RRGGBB attendu)")
    v = m.group(1)
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def rgb_to_hex(c: Sequence[float]) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(x)))):02X}" for x in c)


def _lin(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_lab(c: Sequence[float]) -> LAB:
    """sRGB (D65) → CIELAB (D65, observateur 2°)."""
    r, g, b = (_lin(x) for x in c)
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.0
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e00(l1: LAB, l2: LAB) -> float:
    """CIEDE2000 (Sharma, Wu, Dalal 2005), kL = kC = kH = 1."""
    L1, a1, b1 = l1
    L2, a2, b2 = l2
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    cm = (c1 + c2) / 2
    g = 0.5 * (1 - math.sqrt(cm ** 7 / (cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360 if c1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360 if c2p else 0.0
    dl = L2 - L1
    dc = c2p - c1p
    if c1p * c2p == 0:
        dh = 0.0
    elif abs(h2p - h1p) <= 180:
        dh = h2p - h1p
    elif h2p - h1p > 180:
        dh = h2p - h1p - 360
    else:
        dh = h2p - h1p + 360
    dH = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh / 2))
    lm = (L1 + L2) / 2
    cmp_ = (c1p + c2p) / 2
    if c1p * c2p == 0:
        hm = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hm = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        hm = (h1p + h2p + 360) / 2
    else:
        hm = (h1p + h2p - 360) / 2
    t = (1 - 0.17 * math.cos(math.radians(hm - 30)) + 0.24 * math.cos(math.radians(2 * hm))
         + 0.32 * math.cos(math.radians(3 * hm + 6)) - 0.20 * math.cos(math.radians(4 * hm - 63)))
    d_theta = 30 * math.exp(-(((hm - 275) / 25) ** 2))
    rc = 2 * math.sqrt(cmp_ ** 7 / (cmp_ ** 7 + 25 ** 7))
    sl = 1 + (0.015 * (lm - 50) ** 2) / math.sqrt(20 + (lm - 50) ** 2)
    sc = 1 + 0.045 * cmp_
    sh = 1 + 0.015 * cmp_ * t
    rt = -math.sin(math.radians(2 * d_theta)) * rc
    return math.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dH / sh) ** 2 + rt * (dc / sc) * (dH / sh))


def relative_luminance(c: Sequence[float]) -> float:
    r, g, b = (_lin(x) for x in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(c1: Sequence[float], c2: Sequence[float]) -> float:
    """Rapport de contraste WCAG 2.x (1 à 21)."""
    a, b = sorted((relative_luminance(c1), relative_luminance(c2)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def brand_palette(brand: Dict[str, Any]) -> Dict[str, str]:
    c = brand.get("couleurs") or {}
    pal = {k: c[k] for k in ("primaire", "secondaire", "fond", "texte") if c.get(k)}
    for i, a in enumerate(c.get("accents") or []):
        pal[f"accent-{i + 1}"] = a
    return pal


def brand_contrast(brand: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Contraste des couples texte/fond de la marque. WCAG : ≥ 4,5 texte courant (AA), ≥ 3 grand texte."""
    c = brand.get("couleurs") or {}
    out = []
    for fg in ("texte", "primaire"):
        if c.get(fg) and c.get("fond") and fg != "fond":
            r = contrast_ratio(hex_to_rgb(c[fg]), hex_to_rgb(c["fond"]))
            out.append({"couple": f"{fg}/fond", "rapport": round(r, 2), "aa_texte": r >= 4.5, "aa_grand_texte": r >= 3.0})
    st = brand.get("sous_titres") or {}
    if st.get("couleur") and st.get("contour"):
        r = contrast_ratio(hex_to_rgb(st["couleur"]), hex_to_rgb(st["contour"]))
        out.append({"couple": "sous_titres.couleur/contour", "rapport": round(r, 2), "aa_texte": r >= 4.5,
                    "aa_grand_texte": r >= 3.0})
    return out


# ---------------------------------------------------------------------------- vidéo
def sample_pixels(path: str, frames: int = 12, width: int = 96, duration: Optional[float] = None,
                  src_w: Optional[int] = None, src_h: Optional[int] = None, timeout: int = 300) -> List[RGB]:
    """Pixels RGB de `frames` images réparties sur la vidéo, réduites à `width` de large (moyenne de zone)."""
    if not trusted_which("ffmpeg"):
        raise FileNotFoundError("ffmpeg introuvable")
    if duration is None or src_w is None:
        from .timeline import media_info
        info = media_info(path)
        duration, src_w, src_h = info["duration"], info.get("width"), info.get("height")
    if not src_w or not src_h:
        raise ValueError(f"pas de piste vidéo : {path}")
    height = max(2, int(round(width * src_h / src_w / 2)) * 2)
    fps = max(frames, 1) / max(duration or 1.0, 0.1)
    import subprocess
    cmd = [trusted_which("ffmpeg") or "ffmpeg", "-v", "error", "-nostdin", "-i", path,
           "-vf", f"fps={fps:.6f},scale={width}:{height}:flags=area", "-frames:v", str(frames),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode != 0:
        raise ValueError("ffmpeg : " + proc.stderr.decode("utf-8", "replace")[-300:])
    data = proc.stdout
    return [(data[i], data[i + 1], data[i + 2]) for i in range(0, len(data) - 2, 3)]


def palette_report(pixels: Iterable[RGB], palette: Dict[str, str], tolerance: float = 10.0,
                   min_share_off: float = 0.05) -> Dict[str, Any]:
    """Part des pixels à ΔE00 ≤ `tolerance` de chaque couleur de la palette, et couleurs dominantes hors palette
    (regroupées par cases de 16 niveaux par canal ; seules celles qui pèsent ≥ `min_share_off` sont listées)."""
    pal = [(k, rgb_to_lab(hex_to_rgb(v)), v.upper()) for k, v in palette.items()]
    if not pal:
        raise ValueError("palette vide : la marque n'a aucune couleur")
    cache: Dict[RGB, Tuple[Optional[str], float]] = {}
    counts = {k: 0 for k, _, _ in pal}
    off: Dict[RGB, List[int]] = {}
    total = 0
    de_sum = {k: 0.0 for k, _, _ in pal}
    for px in pixels:
        total += 1
        key = (px[0] >> 2, px[1] >> 2, px[2] >> 2)  # 64 niveaux : erreur de quantification ≪ tolérance
        hit = cache.get(key)
        if hit is None:
            lab = rgb_to_lab(((key[0] << 2) + 2, (key[1] << 2) + 2, (key[2] << 2) + 2))
            best, dbest = None, 1e9
            for k, plab, _ in pal:
                d = delta_e00(lab, plab)
                if d < dbest:
                    best, dbest = k, d
            hit = (best if dbest <= tolerance else None, dbest)
            cache[key] = hit
        name, d = hit
        if name:
            counts[name] += 1
            de_sum[name] += d
        else:
            b = (px[0] >> 4, px[1] >> 4, px[2] >> 4)
            acc = off.setdefault(b, [0, 0, 0, 0])
            acc[0] += 1
            acc[1] += px[0]
            acc[2] += px[1]
            acc[3] += px[2]
    if not total:
        raise ValueError("aucun pixel lu")
    in_pal = sum(counts.values())
    dominant = []
    for b, (n, r, g, bl) in sorted(off.items(), key=lambda kv: -kv[1][0]):
        if n / total < min_share_off:
            break
        mean = (r / n, g / n, bl / n)
        lab = rgb_to_lab(mean)
        nearest = min(pal, key=lambda p: delta_e00(lab, p[1]))
        dominant.append({"couleur": rgb_to_hex(mean), "part": round(n / total, 4),
                         "plus_proche": nearest[0], "delta_e00": round(delta_e00(lab, nearest[1]), 1)})
    return {
        "pixels": total, "tolerance_delta_e00": tolerance,
        "part_palette": round(in_pal / total, 4),
        "par_couleur": {k: {"hex": h, "part": round(counts[k] / total, 4),
                            "delta_e00_moyen": round(de_sum[k] / counts[k], 2) if counts[k] else None}
                        for k, _, h in pal},
        "hors_palette_dominantes": dominant,
    }


def check_video(path: str, brand: Dict[str, Any], tolerance: float = 10.0, frames: int = 12,
                info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    palette = brand_palette(brand)
    if not palette:
        raise ValueError(f"la marque {brand.get('nom')} n'a aucune couleur définie")
    kw: Dict[str, Any] = {}
    if info:
        kw = {"duration": info.get("duration"), "src_w": info.get("width"), "src_h": info.get("height")}
    px = sample_pixels(path, frames=frames, **kw)
    rep = palette_report(px, palette, tolerance)
    rep["images"] = frames
    return rep
