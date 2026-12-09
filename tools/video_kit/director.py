"""Réalisateur (« AI Film Director ») : brief → script → storyboard → rendu (animatique) → contrôle → retours.

Partage des rôles :
- Claude (ou l'utilisateur) écrit le script (`script.json`) : le kit n'invente aucun texte ;
- le kit vérifie le script (durée, débit, chiffres sans source, mots interdits de la marque, fichiers), produit
  le storyboard, rend une animatique (voix de synthèse locale, visuels, sous-titres exacts), lance le contrôle
  qualité, et tient le registre des retours.

Ce que produit le rendu : chaque scène devient un plan (aplat de couleur de la marque, image, extrait vidéo,
image générée ou rendu motion déjà fait) avec sa narration lue par `say` (macOS, local, gratuit). Les sous-titres
sont exacts par construction : chaque réplique est synthétisée séparément, son début et sa fin sont donc connus.
Le texte à l'écran (`texte_ecran`) n'est **pas** incrusté (ffmpeg sans drawtext ici) : il apparaît dans le
storyboard et doit être réalisé en motion (HyperFrames) ; le rendu le signale.

Dossier d'un film :
  brief.json · script.json · retours.json · generations.json · storyboard.html
  cache/<empreinte>.mp4 (une scène, réutilisée tant qu'elle ne change pas) · rendus/vNNN/ (film.mp4, film.srt,
  film.vtt, film.ass, film.timeline.json/.otio/.edl/.fcpxml, rendu.json, qc.json)
"""
from __future__ import annotations

import array
import datetime as _dt
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import time
import wave
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import captions as C
from .core import now_iso, run, trusted_which

BRIEF_SCHEMA = "video-kit-brief/1"
SCRIPT_SCHEMA = "video-kit-script/1"
RENDER_VERSION = 1
FORMATS = {"youtube": (1920, 1080), "shorts": (1080, 1920), "tiktok": (1080, 1920)}
VISUALS = ("couleur", "image", "video", "generation", "motion")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
DEFAULT_VOICE = {"fr": "Thomas", "en": "Samantha"}
# Licence macOS Tahoe 26, §2.F « Voices » : voix système seulement « for your personal, non-commercial use »,
# publication et partage public exclus. Le rendu porte ce marqueur ; a-publier refuse un fichier qui le porte.
APPLE_VOICE_MARK = "video-kit:voix-systeme-apple:usage-personnel-non-commercial"
LANG3 = {"fr": "fra", "en": "eng", "es": "spa", "de": "deu", "it": "ita", "pt": "por"}
SR = 48000
LEAD, TAIL, GAP_SENTENCE, GAP_CHUNK = 0.30, 0.45, 0.35, 0.18
WORDS_PER_S = 2.6  # estimation avant synthèse (le rendu mesure la durée réelle)
MAX_WPS = 3.3      # au-delà, une durée imposée est trop courte pour la narration
# chiffre « factuel » : pourcentage, nombre avec unité ou multiplicateur, ou nombre de 2 chiffres et plus.
# Un petit nombre seul (« 3 astuces ») n'est pas une statistique.
FIGURE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|pour ?cents?\b|fois\b|x\b|×|millions?\b|milliards?\b|k\b|€|\$|"
                    r"euros?\b|dollars?\b|percent\b|times\b)|\d{2,}", re.I)


class FilmError(ValueError):
    pass


# ---------------------------------------------------------------------------- fichiers
def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _sha(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _file_sig(p: Path) -> Dict[str, Any]:
    st = p.stat()
    return {"chemin": str(p), "taille": st.st_size, "mtime": int(st.st_mtime)}


class Film:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()

    @property
    def brief_path(self) -> Path:
        return self.root / "brief.json"

    @property
    def script_path(self) -> Path:
        return self.root / "script.json"

    def brief(self) -> Dict[str, Any]:
        if not self.brief_path.exists():
            raise FilmError(f"pas de brief.json dans {self.root} (video-kit realiser creer)")
        return json.loads(self.brief_path.read_text(encoding="utf-8"))

    def script(self) -> Dict[str, Any]:
        if not self.script_path.exists():
            raise FilmError(f"pas de script.json dans {self.root}")
        return json.loads(self.script_path.read_text(encoding="utf-8"))

    def _list(self, name: str) -> Any:
        p = self.root / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else ([] if name == "retours.json" else {})

    def retours(self) -> List[Dict[str, Any]]:
        return self._list("retours.json")

    def generations(self) -> Dict[str, Any]:
        return self._list("generations.json")

    def renders(self) -> List[Path]:
        d = self.root / "rendus"
        return sorted(p for p in d.glob("v[0-9][0-9][0-9]") if (p / "rendu.json").exists()) if d.is_dir() else []

    def resolve(self, rel: str) -> Path:
        p = Path(rel).expanduser()
        return p if p.is_absolute() else (self.root / p)

    def brand(self) -> Optional[Dict[str, Any]]:
        name = self.brief().get("marque")
        if not name:
            return None
        from .brand import BrandStore
        return BrandStore().get(name)


def create(root: Path, titre: str, fmt: str = "youtube", marque: Optional[str] = None,
           duree: Optional[float] = None, langue: str = "fr", voix: Optional[str] = None,
           objectif: str = "", public: str = "") -> Dict[str, str]:
    if fmt not in FORMATS:
        raise FilmError(f"format inconnu : {fmt} ({', '.join(FORMATS)})")
    if marque:
        from .brand import BrandStore
        BrandStore().get(marque)  # erreur claire si la marque n'existe pas
    film = Film(root)
    film.root.mkdir(parents=True, exist_ok=True)
    for p in (film.brief_path, film.script_path):
        if p.exists():
            raise FileExistsError(f"{p} existe déjà : rien n'a été écrasé")
    brief = {"schema": BRIEF_SCHEMA, "titre": titre, "format": fmt, "duree_cible_s": duree, "langue": langue,
             "objectif": objectif, "public": public, "marque": marque,
             "voix": {"moteur": "say", "nom": voix or DEFAULT_VOICE.get(langue, "Samantha"), "debit": None},
             "musique": None, "cree": now_iso()}
    script = {"schema": SCRIPT_SCHEMA, "titre": titre, "scenes": [
        {"id": "s1", "narration": "", "visuel": {"type": "couleur", "couleur": "primaire" if marque else "#202020"},
         "texte_ecran": "", "duree_s": None, "sources": []}]}
    _write_json(film.brief_path, brief)
    _write_json(film.script_path, script)
    return {"brief": str(film.brief_path), "script": str(film.script_path)}


# ---------------------------------------------------------------------------- vérification
def _issue(level: str, scene: Optional[str], msg: str) -> Dict[str, Any]:
    return {"niveau": level, "scene": scene, "message": msg}


def word_count(text: str) -> int:
    return len(re.findall(r"[\w’'-]+", text or ""))


def estimated_duration(scene: Dict[str, Any]) -> float:
    speech = word_count(scene.get("narration", "")) / WORDS_PER_S
    need = LEAD + speech + TAIL if speech else 0.0
    return max(float(scene.get("duree_s") or 0), need)


def resolve_color(spec: Optional[str], brand: Optional[Dict[str, Any]]) -> Optional[str]:
    from .colors import HEX, brand_palette
    if not spec:
        return None
    if HEX.match(spec):
        return "#" + HEX.match(spec).group(1).upper()
    pal = brand_palette(brand or {})
    return pal.get(spec, "").upper() or None


def visual_file(film: Film, scene: Dict[str, Any]) -> Optional[Path]:
    v = scene.get("visuel") or {}
    if v.get("type") == "generation":
        g = film.generations().get(scene["id"])
        if g and g.get("prompt_sha") == _sha(v.get("prompt")) and Path(g["fichier"]).exists():
            return Path(g["fichier"])
    if v.get("fichier"):
        return film.resolve(v["fichier"])
    return None


def verify(film: Film, voices: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    brief = film.brief()
    issues: List[Dict[str, Any]] = []
    if brief.get("schema") != BRIEF_SCHEMA:
        issues.append(_issue("erreur", None, f"brief.json : schema {BRIEF_SCHEMA} attendu"))
    if brief.get("format") not in FORMATS:
        issues.append(_issue("erreur", None, f"brief.json : format {brief.get('format')!r} inconnu"))
    vx = brief.get("voix") or {}
    allowed_engines = {"say", "aucune", "voix-enregistree", "kokoro-onnx", "piper", "espeak-ng", "elevenlabs"}
    if vx.get("moteur") not in allowed_engines:
        issues.append(_issue("erreur", None, f"brief.json : voix.moteur inconnu ({', '.join(sorted(allowed_engines))})"))
    elif vx.get("moteur") == "say" and voices is not None and vx.get("nom") not in voices:
        issues.append(_issue("erreur", None, f"voix {vx.get('nom')!r} absente de cette machine (say -v '?')"))
    try:
        brand = film.brand()
    except KeyError as e:
        brand = None
        issues.append(_issue("erreur", None, str(e)))
    if brief.get("musique") and not film.resolve(brief["musique"]).is_file():
        issues.append(_issue("erreur", None, f"musique introuvable : {brief['musique']}"))
    try:
        script = film.script()
    except (FilmError, json.JSONDecodeError) as e:
        return {"problemes": issues + [_issue("erreur", None, f"script.json : {e}")], "duree_estimee_s": None}
    if script.get("schema") != SCRIPT_SCHEMA:
        issues.append(_issue("erreur", None, f"script.json : schema {SCRIPT_SCHEMA} attendu"))
    scenes = script.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        issues.append(_issue("erreur", None, "script.json : aucune scène"))
        return {"problemes": issues, "duree_estimee_s": None}
    seen = set()
    forbidden = [w.lower() for w in (brand or {}).get("interdits", [])]
    total = 0.0
    for i, s in enumerate(scenes):
        sid = s.get("id") if isinstance(s, dict) else None
        if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", sid):
            issues.append(_issue("erreur", None, f"scène n°{i + 1} : id manquant ou invalide (lettres, chiffres, - _)"))
            continue
        if sid in seen:
            issues.append(_issue("erreur", sid, "id en double"))
        seen.add(sid)
        narr = s.get("narration", "")
        if not isinstance(narr, str):
            issues.append(_issue("erreur", sid, "narration : texte attendu"))
            narr = ""
        dur = s.get("duree_s")
        if dur is not None and (isinstance(dur, bool) or not isinstance(dur, (int, float)) or not 0.5 <= dur <= 600):
            issues.append(_issue("erreur", sid, "duree_s : nombre entre 0,5 et 600"))
            dur = None
        if not narr.strip() and not dur:
            issues.append(_issue("erreur", sid, "ni narration ni duree_s : durée inconnue"))
        if narr.strip() and vx.get("moteur") == "aucune" and not dur:
            issues.append(_issue("erreur", sid, "voix « aucune » : indiquer duree_s"))
        if dur and narr.strip() and word_count(narr) / max(dur - LEAD - TAIL, 0.1) > MAX_WPS:
            issues.append(_issue("alerte", sid, f"{word_count(narr)} mots en {dur:g} s : débit trop rapide "
                                                f"(> {MAX_WPS:g} mots/s) ; la durée sera allongée au rendu"))
        text = narr + " " + (s.get("texte_ecran") or "")
        figures = [m.group(0).strip() for m in FIGURE.finditer(text)]
        if figures and not s.get("sources"):
            nums = list(dict.fromkeys(figures))[:4]
            issues.append(_issue("alerte", sid, "chiffre sans source (" + ", ".join(nums) +
                                 ") : ajouter « sources » (lien + date) ou retirer le chiffre"))
        for w in forbidden:
            if w and w in text.lower():
                issues.append(_issue("alerte", sid, f"terme interdit par la marque : « {w} »"))
        if s.get("texte_ecran"):
            issues.append(_issue("info", sid, "texte_ecran non incrusté par le rendu (pas de drawtext) : "
                                              "à réaliser en motion (HyperFrames)"))
        v = s.get("visuel") or {}
        t = v.get("type")
        if t not in VISUALS:
            issues.append(_issue("erreur", sid, f"visuel.type : {', '.join(VISUALS)}"))
        elif t == "couleur":
            if not resolve_color(v.get("couleur"), brand):
                issues.append(_issue("erreur", sid, f"couleur {v.get('couleur')!r} : #RRGGBB ou nom de couleur de la marque"))
        elif t == "generation" and not v.get("prompt"):
            issues.append(_issue("erreur", sid, "visuel generation : « prompt » manquant"))
        elif t in ("image", "video", "motion") and not v.get("fichier"):
            issues.append(_issue("erreur", sid, f"visuel {t} : « fichier » manquant"))
        if t in ("image", "video", "motion", "generation"):
            f = visual_file(film, s)
            if f is None or not f.is_file():
                lvl = "alerte" if t in ("generation", "motion") else "erreur"
                issues.append(_issue(lvl, sid, f"visuel {t} pas encore disponible"
                                     + (f" ({f})" if f else "") + " : remplacé par un aplat au rendu"
                                     if lvl == "alerte" else f"fichier introuvable : {v.get('fichier')}"))
        if s.get("audio") and not film.resolve(s["audio"]).is_file():
            issues.append(_issue("erreur", sid, f"audio introuvable : {s['audio']}"))
        total += float(dur or 0) if s.get("audio") else estimated_duration(s)
    target = brief.get("duree_cible_s")
    if target:
        if abs(total - target) > 0.2 * target:
            issues.append(_issue("alerte", None, f"durée estimée {total:.0f} s pour {target:g} s visées (± 20 %)"))
    if brief.get("format") in ("shorts",) and total > 180:
        issues.append(_issue("alerte", None, f"durée estimée {total:.0f} s : un Short dépasse 180 s"))
    return {"problemes": issues, "duree_estimee_s": round(total, 1), "scenes": len(scenes)}


# ---------------------------------------------------------------------------- voix
def say_voices() -> List[str]:
    if not trusted_which("say"):
        return []
    rc, out = run(["say", "-v", "?"], timeout=30)
    names = []
    for line in out.splitlines():
        m = re.match(r"^(.+?)\s{2,}[a-z]{2}_[A-Z]{2}", line)
        if m:
            names.append(m.group(1).strip())
    return names


def chunks(text: str, max_chars: int = 84) -> List[Tuple[str, bool]]:
    """Découpe une narration en répliques (≤ max_chars, coupe aux fins de phrase, puis aux virgules, puis aux
    mots). Renvoie (texte, fin_de_phrase)."""
    out: List[Tuple[str, bool]] = []
    for sent in re.findall(r"[^.!?…]+[.!?…]*[»\"')]*", re.sub(r"\s+", " ", text or "").strip()):
        sent = sent.strip()
        if not sent:
            continue
        pieces = [sent]
        if len(sent) > max_chars:
            pieces = []
            cur = ""
            for w in sent.split(" "):
                if cur and len(cur) + 1 + len(w) > max_chars:
                    pieces.append(cur)
                    cur = w
                elif cur and re.search(r"[,;:]$", cur) and len(cur) > max_chars * 0.55:
                    pieces.append(cur)
                    cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                pieces.append(cur)
        for j, p in enumerate(pieces):
            out.append((p, j == len(pieces) - 1))
    return out


def _read_wav(path: Path) -> array.array:
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SR:
            raise ValueError(f"{path} : WAV mono 16 bits {SR} Hz attendu")
        data = array.array("h")
        data.frombytes(w.readframes(w.getnframes()))
    return data


def _write_wav(path: Path, samples: array.array) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples.tobytes())


def synth(text: str, voice: str, work: Path, rate: Optional[int] = None) -> array.array:
    """Une réplique lue par `say`, silences de début et de fin retirés, en PCM mono 48 kHz."""
    txt = work / "t.txt"
    raw = work / "raw.aiff"
    out = work / "s.wav"
    txt.write_text(text, encoding="utf-8")
    cmd = ["say", "-v", voice, "-f", str(txt), "-o", str(raw)]
    if rate:
        cmd += ["-r", str(int(rate))]
    rc, log = run(cmd, timeout=300)
    if rc != 0 or not raw.exists():
        raise RuntimeError(f"say a échoué : {log.strip()[-200:]}")
    trim = ("silenceremove=start_periods=1:start_threshold=-55dB:start_silence=0.02,areverse,"
            "silenceremove=start_periods=1:start_threshold=-55dB:start_silence=0.02,areverse")
    rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-af", trim,
                   "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(out)], timeout=300)
    if rc != 0:
        raise RuntimeError(f"conversion de la voix impossible : {log.strip()[-200:]}")
    data = _read_wav(out)
    for p in (txt, raw, out):
        p.unlink(missing_ok=True)
    if not data:
        raise RuntimeError(f"la synthèse de « {text[:40]} » est vide")
    return data


# ---------------------------------------------------------------------------- rendu d'une scène
def _scale_pad(w: int, h: int, fps: int, pad: str) -> str:
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x{pad[1:]},"
            f"setsar=1,fps={fps},format=yuv420p")


def render_scene(film: Film, scene: Dict[str, Any], ctx: Dict[str, Any], cache: Path) -> Dict[str, Any]:
    """Rend une scène dans le cache (ou la réutilise). Renvoie images, durée, répliques relatives, alertes."""
    w, h, fps = ctx["width"], ctx["height"], ctx["fps"]
    vis = dict(scene.get("visuel") or {})
    vfile = visual_file(film, scene)
    alerts: List[str] = []
    color = resolve_color(vis.get("couleur"), ctx["brand"]) or ctx["fond"]
    kind = vis.get("type")
    if kind in ("image", "video", "generation", "motion"):
        if vfile is None or not vfile.is_file():
            alerts.append(f"visuel {kind} indisponible : aplat {ctx['fond']} à la place")
            kind, color = "couleur", ctx["fond"]
        else:
            kind = "image" if vfile.suffix.lower() in IMAGE_EXT else "video"
    key_src = {"v": RENDER_VERSION, "scene": scene, "w": w, "h": h, "fps": fps, "voix": ctx["voix"],
               "couleur": color, "fond": ctx["fond"], "visuel": _file_sig(vfile) if kind in ("image", "video") else None,
               "audio": _file_sig(film.resolve(scene["audio"])) if scene.get("audio") else None}
    key = _sha(key_src)[:20]
    meta_p, mp4 = cache / f"{key}.json", cache / f"{key}.mp4"
    if meta_p.exists() and mp4.exists():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        meta["cache"] = True
        return meta
    work = cache / f"{key}.work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        cues: List[Dict[str, Any]] = []
        pieces: List[Tuple[int, array.array]] = []
        speech_end = 0.0
        vx = ctx["voix"]
        if scene.get("audio"):
            src = film.resolve(scene["audio"])
            tmp = work / "audio.wav"
            rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar",
                           str(SR), "-c:a", "pcm_s16le", str(tmp)], timeout=600)
            if rc != 0:
                raise RuntimeError(f"audio illisible : {src}")
            data = _read_wav(tmp)
            pieces.append((int(LEAD * SR), data))
            speech_end = LEAD + len(data) / SR
            if scene.get("narration"):
                alerts.append("voix enregistrée : pas de sous-titres exacts pour cette scène "
                              "(video-kit sous-titres sur le rendu)")
        elif vx.get("moteur") == "say" and (scene.get("narration") or "").strip():
            t = LEAD
            parts = chunks(scene["narration"])
            for i, (text, sentence_end) in enumerate(parts):
                data = synth(text, vx["nom"], work, vx.get("debit"))
                start = int(round(t * SR))
                pieces.append((start, data))
                end = start / SR + len(data) / SR
                cues.append({"start": start / SR, "end": end, "text": text})
                t = end + (GAP_SENTENCE if sentence_end else GAP_CHUNK)
            speech_end = cues[-1]["end"]
        elif vx.get("moteur") not in (None, "aucune", "say") and (scene.get("narration") or "").strip():
            from .voices import apply_pronunciation, resolve_voice_rights, synthesize
            wav_v = work / "voice_studio.wav"
            vres = synthesize(
                scene["narration"], wav_v,
                provider_id=vx["moteur"],
                lang=ctx.get("lang", "fr"),
                voice=vx.get("nom"),
                speed=float(vx.get("vitesse") or 1.0),
                lexicon=vx.get("lexique"),
                use_cache=True,
            )
            data = _read_wav(wav_v)
            pieces.append((int(LEAD * SR), data))
            for c in vres.get("cues") or []:
                cues.append({"start": LEAD + c["start"], "end": LEAD + c["end"], "text": c["text"]})
            speech_end = LEAD + len(data) / SR
            rights = resolve_voice_rights(vx["moteur"], vx.get("nom"))
            if not rights["commercial_allowed"]:
                alerts.append(f"voix {vx['moteur']} ({rights['commercial_status']}) : vérifier obligations ({rights['license']})")
        need = speech_end + TAIL if speech_end else 0.0
        dur = max(float(scene.get("duree_s") or 0), need)
        if scene.get("duree_s") and need > float(scene["duree_s"]) + 1e-6:
            alerts.append(f"narration plus longue que duree_s : {need:.2f} s au lieu de {scene['duree_s']:g} s")
        frames = max(1, int(-(-Fraction(dur).limit_denominator(1000) * fps // 1)))  # arrondi supérieur
        dur_exact = frames / fps
        n = int(round(dur_exact * SR))
        mix = array.array("h", bytes(2 * n))
        for start, data in pieces:
            seg = data[: max(0, n - start)]
            mix[start:start + len(seg)] = seg
        wav = work / "scene.wav"
        _write_wav(wav, mix)
        if kind == "couleur":
            vin = ["-f", "lavfi", "-i", f"color=c=0x{color[1:]}:s={w}x{h}:r={fps}"]
            vf = f"setsar=1,format=yuv420p"
        elif kind == "image":
            vin = ["-loop", "1", "-framerate", str(fps), "-i", str(vfile)]
            vf = _scale_pad(w, h, fps, ctx["fond"])
        else:
            start = float(vis.get("debut") or 0)
            vin = ["-ss", f"{start:.3f}", "-i", str(vfile)]
            vf = _scale_pad(w, h, fps, ctx["fond"]) + f",tpad=stop_mode=clone:stop_duration={dur_exact:.3f}"
        tmp_mp4 = work / "scene.mp4"
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *vin, "-i", str(wav), "-map", "0:v:0",
               "-map", "1:a:0", "-vf", vf, "-frames:v", str(frames), "-c:v", "libx264", "-preset", "medium",
               "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
               "-t", f"{dur_exact:.6f}", str(tmp_mp4)]
        rc, log = run(cmd, timeout=3600)
        if rc != 0:
            raise RuntimeError(f"rendu de la scène {scene['id']} impossible : {log.strip()[-300:]}")
        os.replace(tmp_mp4, mp4)
        meta = {"id": scene["id"], "fichier": str(mp4), "images": frames, "duree_s": round(dur_exact, 6),
                "repliques": cues, "alertes": alerts, "visuel": kind, "empreinte": key}
        _write_json(meta_p, meta)
        meta["cache"] = False
        return meta
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------- rendu du film
def _cues_for_film(scene_cues: List[Dict[str, Any]], max_chars: int, max_cps: float = 20.0,
                   min_dur: float = 0.8, min_gap: float = 0.08) -> List[Dict[str, Any]]:
    """Le début de chaque réplique est exact (début de sa synthèse). La fin peut être prolongée dans la pause
    qui suit, jusqu'à la durée de lecture nécessaire (min_dur, max_cps), sans chevaucher la réplique suivante."""
    out = []
    for i, c in enumerate(scene_cues):
        need = max(min_dur, len(c["text"]) / max_cps)
        end = c["end"]
        if end - c["start"] < need:
            nxt = scene_cues[i + 1]["start"] if i + 1 < len(scene_cues) else None
            end = c["start"] + need if nxt is None else max(end, min(c["start"] + need, nxt - min_gap))
        out.append({"start": c["start"], "end": end, "lines": C.split_lines(c["text"], max_chars),
                    "words": [{"mot": c["text"], "debut": c["start"], "fin": end}]})
    return out


def _next_version(film: Film) -> Tuple[int, Path]:
    d = film.root / "rendus"
    d.mkdir(exist_ok=True)
    nums = [int(p.name[1:]) for p in d.glob("v[0-9][0-9][0-9]")]
    v = max(nums, default=0) + 1
    out = d / f"v{v:03d}"
    out.mkdir()
    return v, out


def render(film: Film, fps: int = 30, qc: bool = True) -> Dict[str, Any]:
    from .timeline import Clip, Timeline
    from .workflows import export_all
    t0 = time.monotonic()
    voices = say_voices()
    check = verify(film, voices if voices else None)
    errors = [p for p in check["problemes"] if p["niveau"] == "erreur"]
    if errors:
        raise FilmError("script à corriger avant le rendu :\n  " + "\n  ".join(
            f"[{p['scene'] or 'film'}] {p['message']}" for p in errors))
    brief, script = film.brief(), film.script()
    vx = brief.get("voix") or {}
    if vx.get("moteur") == "say" and not voices:
        raise FilmError("`say` introuvable (macOS) : utiliser voix.moteur = aucune avec des durées")
    brand = film.brand()
    w, h = FORMATS[brief["format"]]
    fond = resolve_color("fond", brand) or "#000000"
    ctx = {"width": w, "height": h, "fps": fps, "brand": brand, "voix": vx, "fond": fond,
           "lang": brief.get("langue") or "fr"}
    cache = film.root / "cache"
    cache.mkdir(exist_ok=True)
    version, out = _next_version(film)
    scenes_meta, film_cues, alerts = [], [], []
    t = 0.0
    clips = []
    for s in script["scenes"]:
        meta = render_scene(film, s, ctx, cache)
        meta["debut_s"] = round(t, 6)
        for c in meta["repliques"]:
            film_cues.append({**c, "start": t + c["start"], "end": t + c["end"]})
        alerts += [f"[{s['id']}] {a}" for a in meta["alertes"]]
        clips.append(Clip(meta["fichier"], 0, meta["images"], name=s["id"]))
        scenes_meta.append({k: meta[k] for k in ("id", "debut_s", "duree_s", "images", "visuel", "empreinte", "cache")})
        t += meta["duree_s"]
    for s in script["scenes"]:
        if s.get("texte_ecran"):
            alerts.append(f"[{s['id']}] texte à l'écran non incrusté : « {s['texte_ecran'][:60]} »")
    tl = Timeline(brief.get("titre") or "film", Fraction(fps), w, h, clips,
                  {"source": "video-kit realiser", "version": version})
    exports = export_all(tl, out / "film", {c.media: c.src_out / fps for c in clips})
    raw = out / "film.brut.mp4"
    rc, log = tl.render(raw)
    if rc != 0:
        raise FilmError(f"assemblage impossible : {log.strip()[-300:]}")
    st = (brand or {}).get("sous_titres") or {}
    max_chars = int(st.get("max_caracteres_ligne") or 42)
    cues = _cues_for_film(film_cues, max_chars, float(st.get("max_caracteres_seconde") or 20))
    files = {"timeline": exports["timeline"], "otio": exports["otio"], "edl": exports["edl"], "fcpxml": exports["fcpxml"]}
    if cues:
        files.update(C.write_all(cues, out / "film", w, h, brand, brief["format"]))
    current = raw
    music = film.resolve(brief["musique"]) if brief.get("musique") else None
    if music:
        from .audio import duck
        voice_wav, mixed = out / "voix.wav", out / "mix.wav"
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(current), "-vn", "-c:a", "pcm_s16le",
             str(voice_wav)], timeout=3600)
        duck(str(voice_wav), str(music), mixed)
        withmusic = out / "film.musique.mp4"
        rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(current), "-i", str(mixed),
                       "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(withmusic)],
                      timeout=3600)
        if rc != 0:
            raise FilmError(f"mixage musique impossible : {log.strip()[-300:]}")
        for p in (voice_wav, mixed):
            p.unlink(missing_ok=True)
        current = withmusic
    target = float(((brand or {}).get("habillage_sonore") or {}).get("loudness_lufs") or -14)
    has_sound = bool(film_cues) or bool(music) or any(s.get("audio") for s in script["scenes"])
    norm = None
    if has_sound:
        from .audio import normalize
        normed = out / "film.norm.mp4"
        norm = normalize(str(current), normed, target)
        current = normed
    else:
        alerts.append("aucun son (ni voix ni musique) : la vidéo sera muette")
    final = out / "film.mp4"
    apple_voice = vx.get("moteur") == "say" and bool(film_cues)
    voice_publishable = not apple_voice
    meta_args: List[str] = []
    if apple_voice:
        meta_args = ["-metadata", f"comment={APPLE_VOICE_MARK}"]
        alerts.append("voix système Apple (say) : maquette à usage personnel et non commercial seulement "
                      "(licence macOS §2.F) ; remplacer la voix avant toute publication")
    elif vx.get("moteur") not in (None, "aucune", "say") and bool(film_cues):
        from .voices import resolve_voice_rights, voice_tag_for_metadata
        vrights = resolve_voice_rights(vx["moteur"], vx.get("nom"))
        voice_publishable = bool(vrights["commercial_allowed"])
        meta_args = ["-metadata", f"comment={voice_tag_for_metadata(vx['moteur'], vrights['commercial_status'])}"]
        if not voice_publishable:
            alerts.append(f"voix {vx['moteur']} ({vrights['commercial_status']}) : publication commerciale bloquée")
    if cues:
        lang = LANG3.get((brief.get("langue") or "fr")[:2], "und")
        rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(current), "-i", files["srt"],
                       "-map", "0:v", "-map", "0:a", "-map", "1:0", "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text",
                       "-metadata:s:s:0", f"language={lang}", *meta_args, "-movflags", "+faststart", str(final)],
                      timeout=3600)
        if rc != 0:
            raise FilmError(f"ajout de la piste de sous-titres impossible : {log.strip()[-300:]}")
    elif meta_args:
        rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(current), "-map", "0",
                       "-c", "copy", *meta_args, "-movflags", "+faststart", str(final)], timeout=3600)
        if rc != 0:
            raise FilmError(f"écriture du fichier final impossible : {log.strip()[-300:]}")
    else:
        shutil.copy2(current, final)
    for p in {raw, current} - {final}:
        Path(p).unlink(missing_ok=True)
    for p in out.glob("film.*.mp4"):
        p.unlink(missing_ok=True)
    files["video"] = str(final)
    result = {"version": version, "date": now_iso(), "dossier": str(out), "duree_s": round(t, 3),
              "scenes": scenes_meta, "scenes_recalculees": sum(1 for s in scenes_meta if not s["cache"]),
              "repliques": len(cues), "fichiers": files, "alertes": alerts,
              "verification": check["problemes"], "sonie": (norm or {}).get("apres"),
              "voix": vx, "publication_autorisee_voix": voice_publishable,
              "script_sha256": _sha(script), "brief_sha256": _sha(brief)}
    if qc:
        from .qc import run_qc
        qbrief: Dict[str, Any] = {"preset": brief["format"]}
        if brand:
            from .brand import qc_overrides
            qbrief.update(qc_overrides(brand))
        if not has_sound:
            qbrief["require_audio"] = True
        rep = run_qc(final, qbrief, Path(files["srt"]) if cues else None)
        _write_json(out / "qc.json", rep.to_dict())
        result["qc"] = {"verdict": rep.verdict, "code": rep.exit_code,
                        "problemes": [c for c in rep.checks if not c["ok"]]}
    result["temps_calcul_s"] = round(time.monotonic() - t0, 1)
    _write_json(out / "rendu.json", result)
    _update_feedback_after_render(film, script, version)
    return result


# ---------------------------------------------------------------------------- retours
def _scene_hashes(script: Dict[str, Any]) -> Dict[str, str]:
    return {s["id"]: _sha(s) for s in script.get("scenes", []) if isinstance(s, dict) and "id" in s}


def add_feedback(film: Film, note: str, scene: Optional[str] = None, source: str = "utilisateur",
                 remember: bool = False) -> Dict[str, Any]:
    note = (note or "").strip()
    if not note:
        raise FilmError("retour vide")
    script = film.script()
    hashes = _scene_hashes(script)
    if scene and scene not in hashes:
        raise FilmError(f"scène inconnue : {scene} ({', '.join(hashes)})")
    rs = film.retours()
    renders = film.renders()
    entry = {"id": max((r["id"] for r in rs), default=0) + 1, "date": now_iso(), "scene": scene, "note": note,
             "source": source, "version_vue": int(renders[-1].name[1:]) if renders else None,
             "empreinte_scene": hashes.get(scene) if scene else _sha(script), "statut": "ouvert"}
    if remember:
        from .memory import Memory
        with Memory() as mem:
            entry["memoire_id"] = mem.add("correction", f"film {film.brief().get('titre')} — {scene or 'général'}",
                                          note, source=source, projet=str(film.root))
    rs.append(entry)
    _write_json(film.root / "retours.json", rs)
    return entry


def close_feedback(film: Film, fid: int, statut: str = "clos") -> Dict[str, Any]:
    rs = film.retours()
    for r in rs:
        if r["id"] == fid:
            r["statut"] = statut
            r["clos_le"] = now_iso()
            _write_json(film.root / "retours.json", rs)
            return r
    raise FilmError(f"retour inconnu : {fid}")


def _update_feedback_after_render(film: Film, script: Dict[str, Any], version: int) -> None:
    """Un retour ouvert dont la scène (ou le script, pour un retour général) a changé depuis passe
    « à vérifier » : le changement existe, mais seul l'utilisateur dit s'il répond au retour."""
    rs = film.retours()
    if not rs:
        return
    hashes = _scene_hashes(script)
    whole = _sha(script)
    changed = False
    for r in rs:
        if r["statut"] != "ouvert":
            continue
        now = hashes.get(r["scene"]) if r["scene"] else whole
        if now != r["empreinte_scene"]:
            r["statut"] = "a_verifier"
            r["modifie_dans"] = version
            changed = True
    if changed:
        _write_json(film.root / "retours.json", rs)


# ---------------------------------------------------------------------------- état, comparaison
def status(film: Film) -> Dict[str, Any]:
    check = verify(film, say_voices() or None)
    renders = film.renders()
    last = json.loads((renders[-1] / "rendu.json").read_text(encoding="utf-8")) if renders else None
    rs = film.retours()
    return {"film": str(film.root), "titre": film.brief().get("titre"), "verification": check,
            "dernier_rendu": {k: last[k] for k in ("version", "date", "duree_s", "scenes_recalculees")}
            | {"qc": (last.get("qc") or {}).get("verdict"), "video": last["fichiers"]["video"]} if last else None,
            "retours_ouverts": [r for r in rs if r["statut"] == "ouvert"],
            "retours_a_verifier": [r for r in rs if r["statut"] == "a_verifier"]}


def compare(film: Film, a: Optional[int] = None, b: Optional[int] = None) -> Dict[str, Any]:
    renders = {int(p.name[1:]): p for p in film.renders()}
    if len(renders) < 2 and (a is None or b is None):
        raise FilmError("il faut au moins deux rendus")
    nums = sorted(renders)
    a = a if a is not None else nums[-2]
    b = b if b is not None else nums[-1]
    if a not in renders or b not in renders:
        raise FilmError(f"rendus disponibles : {', '.join(f'v{n:03d}' for n in nums)}")
    ra = json.loads((renders[a] / "rendu.json").read_text(encoding="utf-8"))
    rb = json.loads((renders[b] / "rendu.json").read_text(encoding="utf-8"))
    sa = {s["id"]: s for s in ra["scenes"]}
    sb = {s["id"]: s for s in rb["scenes"]}
    rows = []
    for sid in list(dict.fromkeys(list(sa) + list(sb))):
        x, y = sa.get(sid), sb.get(sid)
        state = "ajoutee" if x is None else "retiree" if y is None else (
            "identique" if x["empreinte"] == y["empreinte"] else "modifiee")
        rows.append({"scene": sid, "etat": state, "duree_avant": x and x["duree_s"], "duree_apres": y and y["duree_s"]})
    return {"de": a, "vers": b, "scenes": rows, "duree_avant": ra["duree_s"], "duree_apres": rb["duree_s"],
            "qc_avant": (ra.get("qc") or {}).get("verdict"), "qc_apres": (rb.get("qc") or {}).get("verdict")}


# ---------------------------------------------------------------------------- storyboard
def storyboard(film: Film) -> Dict[str, Any]:
    brief, script = film.brief(), film.script()
    check = verify(film, say_voices() or None)
    brand = None
    try:
        brand = film.brand()
    except KeyError:
        pass
    w, h = FORMATS.get(brief.get("format"), (1920, 1080))
    thumbs = film.root / "storyboard_images"
    thumbs.mkdir(exist_ok=True)
    fond = resolve_color("fond", brand) or "#000000"
    texte = resolve_color("texte", brand) or "#FFFFFF"
    by_scene: Dict[Optional[str], List[Dict[str, Any]]] = {}
    for p in check["problemes"]:
        by_scene.setdefault(p["scene"], []).append(p)
    cards, t = [], 0.0
    e = html.escape
    for s in script.get("scenes", []):
        v = s.get("visuel") or {}
        bg = resolve_color(v.get("couleur"), brand) or fond
        img = ""
        f = visual_file(film, s)
        if f and f.is_file():
            dst = thumbs / f"{s['id']}.jpg"
            seek = float(v.get("debut") or 0)
            args = ["-ss", f"{seek:.3f}"] if f.suffix.lower() not in IMAGE_EXT else []
            rc, _ = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args, "-i", str(f), "-frames:v", "1",
                         "-vf", "scale=480:-2", str(dst)], timeout=120)
            if rc == 0:
                img = f'<img src="storyboard_images/{e(dst.name)}" alt="">'
        d = estimated_duration(s)
        notes = "".join(f'<li class="{e(p["niveau"])}">{e(p["message"])}</li>' for p in by_scene.get(s["id"], []))
        sources = "".join(f"<li>{e(str(x))}</li>" for x in s.get("sources") or [])
        cards.append(
            f'<section class="card"><div class="frame" style="background:{e(bg)};aspect-ratio:{w}/{h}">{img}'
            f'<p class="ecran" style="color:{e(texte)}">{e(s.get("texte_ecran") or "")}</p></div>'
            f'<div class="meta"><h2>{e(s["id"])} · {t:.1f} → {t + d:.1f} s</h2>'
            f'<p class="type">visuel : {e(str(v.get("type")))}{" — " + e(v.get("prompt", "")) if v.get("prompt") else ""}</p>'
            f'<p class="narr">{e(s.get("narration") or "(sans narration)")}</p>'
            + (f'<ul class="src">{sources}</ul>' if sources else "") + (f"<ul>{notes}</ul>" if notes else "")
            + "</div></section>")
        t += d
    general = "".join(f'<li class="{e(p["niveau"])}">{e(p["message"])}</li>' for p in by_scene.get(None, []))
    doc = f"""<!DOCTYPE html>
<html lang="{e((brief.get('langue') or 'fr')[:2])}"><head><meta charset="utf-8">
<title>Storyboard — {e(brief.get('titre') or '')}</title>
<style>
body{{font:15px/1.45 system-ui,-apple-system,sans-serif;margin:24px;color:#1a1a1a;background:#fafafa}}
h1{{font-size:22px;margin:0 0 4px}} .sub{{color:#555;margin:0 0 20px}}
.card{{display:grid;grid-template-columns:minmax(200px,360px) 1fr;gap:18px;background:#fff;border:1px solid #ddd;
border-radius:8px;padding:14px;margin-bottom:14px}}
.frame{{position:relative;border-radius:4px;overflow:hidden;max-height:420px}}
.frame img{{width:100%;height:100%;object-fit:contain;display:block}}
.ecran{{position:absolute;left:6%;right:6%;bottom:8%;margin:0;font-weight:700;font-size:18px;text-shadow:0 1px 3px #0008}}
h2{{font-size:16px;margin:0 0 6px}} .type{{color:#555;margin:0 0 8px}} .narr{{white-space:pre-wrap}}
li.erreur{{color:#b00020}} li.alerte{{color:#8a5a00}} li.info{{color:#555}} .src{{font-size:13px;color:#335}}
</style></head><body>
<h1>{e(brief.get('titre') or '')}</h1>
<p class="sub">{e(brief.get('format') or '')} · {w}×{h} · durée estimée {check.get('duree_estimee_s')} s
{('pour ' + e(str(brief.get('duree_cible_s'))) + ' s visées') if brief.get('duree_cible_s') else ''} ·
storyboard généré le {e(_dt.date.today().isoformat())} (durées estimées : le rendu mesure les vraies)</p>
{('<ul>' + general + '</ul>') if general else ''}
{''.join(cards)}
</body></html>
"""
    out = film.root / "storyboard.html"
    out.write_text(doc, encoding="utf-8")
    return {"storyboard": str(out), "scenes": len(cards), "duree_estimee_s": check.get("duree_estimee_s"),
            "problemes": check["problemes"]}


# ---------------------------------------------------------------------------- génération des visuels
def generate_visuals(film: Film, workflow: Path, server: str, confirm: bool, estimated_cost: Optional[float],
                     currency: str = "EUR", provider: str = "ComfyUI", seed: Optional[int] = None) -> Dict[str, Any]:
    """Génère, scène par scène, les visuels `generation` qui n'existent pas encore pour leur prompt actuel.
    Le coût estimé s'entend par scène."""
    from .generation import generate, placeholders, load_workflow
    from .memory import Memory
    script = film.script()
    gens = film.generations()
    need = [s for s in script["scenes"] if (s.get("visuel") or {}).get("type") == "generation"
            and visual_file(film, s) is None]
    keys = placeholders(load_workflow(workflow))
    if "prompt" not in keys:
        raise FilmError("le workflow doit contenir {{prompt}}")
    done, out_dir = [], film.root / "generations"
    with Memory() as mem:
        def rec(amount: float, dev: str, prov: str, detail: str) -> None:
            mem.add_expense(prov, amount, dev, source="video-kit realiser generer (estimation)",
                            projet=str(film.root), detail=detail)
        for s in need:
            vals: Dict[str, Any] = {"prompt": s["visuel"]["prompt"]}
            if "negatif" in keys:
                vals["negatif"] = s["visuel"].get("negatif", "")
            if "graine" in keys:
                vals["graine"] = int(s["visuel"].get("graine", seed if seed is not None else 0))
            res = generate(workflow, vals, out_dir / s["id"], server, estimated_cost, currency, provider, confirm,
                           mem.budget_status(), rec)
            first = res["fichiers"][0]["fichier"]
            gens[s["id"]] = {"fichier": first, "prompt_sha": _sha(s["visuel"]["prompt"]), "date": now_iso(),
                             "prompt_id": res["prompt_id"], "tous": [f["fichier"] for f in res["fichiers"]]}
            _write_json(film.root / "generations.json", gens)
            done.append({"scene": s["id"], "fichier": first})
    return {"generes": done, "deja_disponibles": [s["id"] for s in script["scenes"]
                                                  if (s.get("visuel") or {}).get("type") == "generation"
                                                  and s not in need]}
