"""Animation de personnages (P9) : storyboard → projet Studio → voix par réplique → durées calées sur la voix →
voix off assemblée → rendu (aperçu ou vidéo parlée, bouches synchronisées par le Studio) → qc.

Le moteur est générique : il pilote n'importe quel « Studio » web local qui expose la même interface que
What Mind Shows Studio (index.html, #sceneList, #canvas, #fileAudio, #btnExport, projet en localStorage).
Les personnages, la charte et le Studio d'une chaîne restent dans le projet de la chaîne, pas dans le kit.

Garde-fous : aucun envoi réseau ; les voix passent par `voices.synthesize` (droits, cache, maquette `say`
non publiable) ou par des fichiers audio fournis (voix enregistrée, ou générée ailleurs avec accord) ; les
originaux ne sont jamais modifiés ; chaque rendu écrit sa provenance.
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import random
import re
import shutil
import sys
import unicodedata
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import Paths, atomic_write, now_iso, run, trusted_which

SCHEMA = "video-kit-animation/1"
MARKER = "animation.json"
STORYBOARD = "storyboard.json"
SR = 48000
DEFAULT_STUDIO = Path.home() / ".claude" / "skills" / "what-mind-shows-studio" / "assets" / "studio"
DEFAULT_STORE_KEY = "wms-studio-project-v1"
RENDER_SCRIPT = Path(__file__).with_name("animation_render.py")
AUDIO_EXT = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg")

BG = {
    "navy": "#1B3A6B", "blue": "#BFDDF7", "peach": "#F8E6D2", "sage": "#E3EEDC",
    "cream": "#FFF4D6", "pink": "#F3DDE6", "lavender": "#E4E0F5", "paper": "#FAF7F2", "night": "#22252E",
}
DARK_BGS = {"#1B3A6B", "#22252E"}
CREAM_TEXT, NAVY_TEXT = "#FFF4D6", "#1B2A4A"
SPEAKER_OF = {"mindo": "MINDO", "victor": "DR. CORTEX", "milo": "MILO", "extra": "FIGURANT"}
EXPRESSIONS = {"neutral", "happy", "excited", "surprised", "worried", "caught", "confused", "smug", "sad", "angry",
               "thinking", "aha"}
ACTIONS = {"idle", "talk", "wave", "point", "explain", "think", "nod", "shake", "shrink", "jump", "celebrate", "walk"}
ENTRANCES = {"none", "pop", "slide-left", "slide-right", "drop", "fade"}
TYPES = {"mindo", "victor", "milo", "extra"}
SILENT_SPEAKERS = {"", "ON SCREEN", "—", "-"}


class AnimationError(ValueError):
    """Storyboard invalide, projet absent ou étape impossible (message destiné à l'utilisateur)."""


class VoiceValidationRequired(AnimationError):
    """Publication demandée avec une voix différente de celle validée à l'écoute : rien n'est synthétisé."""

    def __init__(self, message: str, decisions: Dict[str, Any]):
        super().__init__(message)
        self.decisions = decisions


# ---------------------------------------------------------------- projet

def marker(root: Path) -> Path:
    return Path(root) / MARKER


def load(root: Path) -> Dict[str, Any]:
    p = marker(root)
    if not p.is_file():
        raise AnimationError(f"{root} n'est pas un projet d'animation ({MARKER} absent) : `video-kit animation creer`")
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise AnimationError(f"{p} : schéma {data.get('schema')!r} inattendu")
    return data


def save(root: Path, data: Dict[str, Any]) -> None:
    data["modifie"] = now_iso()
    atomic_write(marker(root), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def create(root: Path, name: str, lang: str = "en", studio: Optional[Path] = None,
           voices: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Crée un projet d'animation (ne touche à rien d'existant ; refuse si le dossier en est déjà un)."""
    root = Path(root).expanduser().resolve()
    if marker(root).exists():
        raise AnimationError(f"{root} est déjà un projet d'animation")
    for sub in ("voix", "silver", "gold"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {
        "schema": SCHEMA,
        "nom": name,
        "langue": lang,
        "studio": str(Path(studio).expanduser().resolve()) if studio else str(DEFAULT_STUDIO),
        "cle_stockage": DEFAULT_STORE_KEY,
        "voix_personnages": dict(voices or {}),
        "voix": None,
        "cree": now_iso(),
    }
    save(root, data)
    sb = root / STORYBOARD
    if not sb.exists():
        atomic_write(sb, json.dumps({"name": name, "words_per_second": 2.45, "scenes": []}, indent=1,
                                    ensure_ascii=False) + "\n")
    return data


# ---------------------------------------------------------------- storyboard → projet Studio

def words(t: str) -> int:
    return len(re.findall(r"[\w'’]+", t or ""))


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "projet"


def line_hash(scene: Dict[str, Any]) -> str:
    return hashlib.sha256(f"{scene.get('speaker', '')}|{scene.get('line', '')}".encode("utf-8")).hexdigest()[:16]


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AnimationError(f"storyboard : {msg}")


def _color(v: Optional[str], default: str) -> str:
    return BG.get(v, v) if v else default


def _char(c: Dict[str, Any], i: int, uid) -> Dict[str, Any]:
    t = c.get("type", "mindo")
    _check(t in TYPES, f"scène {i} : type de personnage inconnu {t!r}")
    expr = c.get("expression", c.get("expr", "neutral"))
    _check(expr in EXPRESSIONS, f"scène {i} : expression inconnue {expr!r}")
    act = c.get("action", "idle")
    _check(act in ACTIONS, f"scène {i} : action inconnue {act!r}")
    ent = c.get("enter", "none")
    _check(ent in ENTRANCES, f"scène {i} : entrée inconnue {ent!r}")
    x = float(c.get("x", 0.3 if t == "mindo" else 0.7))
    flip = c.get("flip")
    if flip is None:
        flip = x > 0.55
    return dict(id=uid(), type=t, x=x, y=float(c.get("y", 0.56)), scale=float(c.get("scale", 1)),
                expression=expr, action=act, enter=ent, flip=bool(flip),
                bubble=c.get("bubble", ""), look=float(c.get("look", 0)), speaking=False)


def _prop(p: Dict[str, Any], i: int, uid) -> Dict[str, Any]:
    _check(p.get("type", "chart") == "chart", f"scène {i} : seul l'accessoire \"chart\" existe")
    trend = p.get("trend", "down")
    _check(trend in ("down", "up", "volatile"), f"scène {i} : trend = down, up ou volatile")
    return dict(id=uid(), type="chart", x=float(p.get("x", 0.68)), y=float(p.get("y", 0.48)),
                scale=float(p.get("scale", 1)), trend=trend, label=p.get("label", ""),
                enter=p.get("enter", "pop"), tilt=float(p.get("tilt", 0)))


def default_duration(line: str, wps: float) -> float:
    return round(max(2.6, words(line) / wps + 0.9) * 2) / 2


def build_project(storyboard: Dict[str, Any], voice_durations: Optional[Dict[int, float]] = None) -> Dict[str, Any]:
    """Storyboard → projet Studio + script + chapitres. Déterministe (mêmes entrées → mêmes identifiants).
    `voice_durations` (numéro de scène → secondes) remplace la durée estimée quand la voix existe."""
    _check(isinstance(storyboard.get("scenes"), list) and storyboard["scenes"], "aucune scène")
    rng = random.Random(7)

    def uid() -> str:
        return "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(7))

    name = storyboard.get("name", "Animation")
    wps = float(storyboard.get("words_per_second", 2.45))
    voice_durations = voice_durations or {}
    scenes, md, chapters = [], [], []
    t, last_section, total_words = 0.0, None, 0
    for i, s in enumerate(storyboard["scenes"], 1):
        line = s.get("line", "")
        speaker = s.get("speaker", "")
        total_words += words(line)
        if i in voice_durations:
            dur = float(voice_durations[i])
        else:
            dur = float(s.get("duration") or default_duration(line, wps))
        _check(dur > 0, f"scène {i} : durée nulle")
        bg = _color(s.get("bg"), BG["blue"])
        title = s.get("title", "")
        caption = s["caption"] if "caption" in s else ("" if title else line)
        chars = [_char(c, i, uid) for c in s.get("chars", [])]
        for c in chars:
            c["speaking"] = SPEAKER_OF.get(c["type"]) == speaker.upper()
        scenes.append(dict(
            id=uid(), duration=dur, transition=s.get("transition", "cut"), bg=bg, bgImage=None,
            title=title, titlePos=s.get("titlePos", "right"), titleSize=float(s.get("titleSize", 1)),
            titleColor=_color(s.get("titleColor"), CREAM_TEXT if bg in DARK_BGS else NAVY_TEXT),
            caption=caption, characters=chars, props=[_prop(p, i, uid) for p in s.get("props", [])]))
        section = s.get("section") or last_section or "Intro"
        if section != last_section:
            mm, ss = divmod(int(t), 60)
            chapters.append(f"{mm}:{ss:02d} {section}")
            md.append(f"\n**{section.upper()}**\n")
            last_section = section
        if line:
            md.append(f"[{speaker or 'ON SCREEN'}] {line}")
        t += dur
    return {
        "project": dict(name=name, width=1920, height=1080, fps=30, scenes=scenes),
        "script": "\n\n".join(md).strip() + "\n",
        "chapters": "\n".join(chapters) + "\n",
        "duration_s": round(t, 3),
        "scenes": len(scenes),
        "words": total_words,
    }


def load_storyboard(root: Path) -> Dict[str, Any]:
    p = Path(root) / STORYBOARD
    if not p.is_file():
        raise AnimationError(f"{p} absent")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise AnimationError(f"{p} : JSON invalide ({exc})") from exc


def _accepted_identities(v: Dict[str, Any]) -> Optional[Dict[str, set]]:
    """Empreintes de voix encore acceptables par locuteur, d'après les ADN vocaux (None : voix sans ADN).
    Publication : seulement l'empreinte validée à l'écoute. Maquette : tout candidat encore déclaré dans l'ADN."""
    if not v.get("adn"):
        return None
    from . import voice_dna as VD
    folder = Path(v["adn"])
    try:
        cast = VD.load_cast(folder) if folder.is_dir() else {}
    except (VD.VoiceDNAError, ValueError):
        cast = {}
    out: Dict[str, set] = {}
    for speaker in {x.get("locuteur") for x in (v.get("scenes") or {}).values()}:
        dna = _speaker_dna(cast, speaker or "")
        if dna is None:
            out[speaker] = set()
            continue
        declared = {VD.identity_fingerprint(c) for c in [dna["fournisseur"]] + list(dna.get("alternatives") or [])}
        # publication : la voix validée, et seulement tant qu'elle reste déclarée dans l'ADN
        out[speaker] = declared & {dna.get("empreinte_validee")} if v.get("usage") == "publication" else declared
    return out


def _valid_voice_durations(data: Dict[str, Any], sb: Dict[str, Any]) -> Dict[str, Any]:
    """Durées vocales encore valables et scènes dont la voix est périmée : réplique modifiée, ou identité de voix
    qui n'est plus celle de l'ADN vocal du personnage (voix changée, référence remplacée, validation retirée)."""
    v = data.get("voix") or {}
    by_idx = {int(k): x for k, x in (v.get("scenes") or {}).items()}
    accepted = _accepted_identities(v)
    ok: Dict[int, float] = {}
    stale: List[int] = []
    for i, s in enumerate(sb.get("scenes", []), 1):
        x = by_idx.get(i)
        if not x:
            continue
        voice_ok = accepted is None or x.get("empreinte") in accepted.get(x.get("locuteur"), set())
        if x.get("hash") == line_hash(s) and voice_ok:
            ok[i] = float(x["duree_scene"])
        else:
            stale.append(i)
    return {"durees": ok, "perimees": stale}


def project_file(root: Path, sb: Optional[Dict[str, Any]] = None) -> Path:
    sb = sb or load_storyboard(root)
    return Path(root) / "silver" / f"{slug(sb.get('name', 'animation'))}.json"


def build(root: Path) -> Dict[str, Any]:
    root = Path(root).expanduser().resolve()
    data = load(root)
    sb = load_storyboard(root)
    vd = _valid_voice_durations(data, sb)
    res = build_project(sb, vd["durees"])
    pj = project_file(root, sb)
    pj.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(pj, json.dumps(res["project"], indent=1, ensure_ascii=False) + "\n")
    atomic_write(root / "script.md", res["script"])
    atomic_write(root / "chapters.txt", res["chapters"])
    return {"projet_studio": str(pj), "scenes": res["scenes"], "duree_s": res["duration_s"], "mots": res["words"],
            "scenes_calees_sur_voix": len(vd["durees"]), "voix_perimees": vd["perimees"]}


# ---------------------------------------------------------------- voix

def _wav_duration(p: Path) -> float:
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _to_pcm48k(src: Path, dst: Path) -> None:
    rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(SR),
                   "-c:a", "pcm_s16le", str(dst)], timeout=300)
    if rc != 0:
        raise AnimationError(f"conversion audio impossible ({src.name}) : {log.strip()[-200:]}")


def _find_audio(folder: Path, i: int) -> Optional[Path]:
    for ext in AUDIO_EXT:
        for name in (f"scene-{i:02d}{ext}", f"scene-{i:03d}{ext}", f"{i:02d}{ext}"):
            p = folder / name
            if p.is_file():
                return p
    return None


def _speaker_dna(cast: Dict[str, Dict[str, Any]], speaker: str) -> Optional[Dict[str, Any]]:
    """ADN du locuteur d'une réplique : champ `locuteur`, nom (« Dr. Cortex » ↔ DR. CORTEX) ou id."""
    sp = speaker.strip().upper()
    for d in cast.values():
        if sp and sp in {str(d.get("locuteur", "")).strip().upper(), str(d.get("nom", "")).strip().upper()}:
            return d
    for d in cast.values():
        if d["id"] == slug(speaker):
            return d
    return None


def _file_sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _resolve_candidate(cand: Dict[str, Any], base: Optional[Path]) -> Dict[str, Any]:
    """Voix effective d'un candidat. Une voix clonée pointe vers une référence dont l'empreinte SHA-256 est déclarée
    dans l'ADN : une référence remplacée ou absente change l'identité et est refusée (jamais en silence)."""
    c = dict(cand)
    if c.get("provider_id") == "qwen3-tts-mlx":
        if not c.get("voix"):
            raise AnimationError("qwen3-tts-mlx : `voix` (fichier de référence .wav) manquant dans l'ADN")
        ref = Path(str(c["voix"])).expanduser()
        if not ref.is_absolute() and base is not None:
            ref = base / ref
        if not ref.is_file():
            raise AnimationError(f"référence vocale introuvable : {ref}")
        sha = _file_sha256(ref)
        if base is not None and not c.get("reference_sha256"):
            raise AnimationError(f"ADN : déclarer \"reference_sha256\": \"{sha}\" pour {ref.name} (identité de la voix)")
        if c.get("reference_sha256") and c["reference_sha256"] != sha:
            raise AnimationError(f"référence vocale modifiée depuis l'ADN : {ref.name} (SHA-256 différent) — "
                                 "réécouter et revalider la voix")
        c["reference_sha256"] = sha
        c["voix"] = str(ref.resolve())
    return c


def _plan_voices(speakers: Sequence[str], engine: str, cast: Dict[str, str], adn_dir: Optional[Path], usage: str,
                 speed: float, paths: Optional[Paths]) -> Dict[str, Dict[str, Any]]:
    """Voix de chaque locuteur : routeur des ADN vocaux, ou moteur unique + `--voix LOCUTEUR=VOIX`."""
    from . import voice_dna as VD
    plan: Dict[str, Dict[str, Any]] = {}
    if adn_dir is None:
        for sp in speakers:
            c = _resolve_candidate({"provider_id": engine, "voix": cast.get(sp)}, None)
            plan[sp] = {"candidat": c, "empreinte": VD.identity_fingerprint(c), "vitesse": speed, "lexique": None,
                        "consentement": None, "statut": "MOTEUR_UNIQUE"}
        return plan
    try:
        dnas = VD.load_cast(adn_dir)
    except (VD.VoiceDNAError, ValueError) as exc:
        raise AnimationError(f"ADN vocal invalide : {exc}") from exc
    missing = [sp for sp in speakers if _speaker_dna(dnas, sp) is None]
    if missing:
        raise AnimationError(f"aucun ADN vocal pour {missing} dans {adn_dir} (champ `locuteur` ou `nom`)")
    blocked: Dict[str, Any] = {}
    for sp in speakers:
        dna = _speaker_dna(dnas, sp)
        r = VD.route(dna, usage, paths=paths)
        if r["statut"] in ("AUCUNE_VOIX", "VALIDATION_REQUISE"):
            blocked[sp] = {"statut": r["statut"], "message": r["message"], "rejets": r["rejets"]}
            continue
        c = _resolve_candidate(r["choix"], adn_dir)
        plan[sp] = {"candidat": c, "empreinte": r["choix"]["empreinte"], "vitesse": float(dna.get("vitesse", 1.0)),
                    "lexique": dna.get("prononciation") or None,
                    "consentement": (dna.get("consentement") or {}).get("preuve"), "statut": r["statut"],
                    "adn": dna["id"], "rejets": r["rejets"]}
    if blocked:
        detail = "; ".join(f"{sp} : {b['statut']} ({b['message']})" for sp, b in blocked.items())
        if any(b["statut"] == "VALIDATION_REQUISE" for b in blocked.values()):
            raise VoiceValidationRequired(f"voix non validée pour la publication — {detail}", blocked)
        raise AnimationError(f"aucune voix autorisée — {detail}")
    return plan


def voice(root: Path, engine: str = "say", voices: Optional[Dict[str, str]] = None, audio_dir: Optional[Path] = None,
          lead: float = 0.15, tail: float = 0.35, speed: float = 1.0, paths: Optional[Paths] = None,
          adn_dir: Optional[Path] = None, usage: str = "maquette") -> Dict[str, Any]:
    """Une voix par réplique (ADN vocaux des personnages via le routeur, moteur local du Voice Studio, ou fichiers
    `scene-NN.*` fournis), puis durée de chaque scène = voix + respirations, voix off assemblée dans
    silver/voix-off.wav et projet reconstruit. Une réplique dont le texte et la voix n'ont pas changé est reprise
    telle quelle ; les autres sont synthétisées en un seul passage par fournisseur (un chargement de modèle)."""
    from . import voice_dna as VD
    from . import voices as V
    if usage not in VD.USAGES:
        raise AnimationError(f"usage attendu : {', '.join(VD.USAGES)}")
    root = Path(root).expanduser().resolve()
    data = load(root)
    sb = load_storyboard(root)
    lang = data.get("langue", "en")
    cast = {**(data.get("voix_personnages") or {}), **(voices or {})}
    vdir = root / "voix"
    vdir.mkdir(exist_ok=True)
    if audio_dir is not None:
        audio_dir = Path(audio_dir).expanduser().resolve()
        if not audio_dir.is_dir():
            raise AnimationError(f"dossier audio introuvable : {audio_dir}")
    if adn_dir is not None:
        adn_dir = Path(adn_dir).expanduser().resolve()
        if not adn_dir.is_dir():
            raise AnimationError(f"dossier ADN vocal introuvable : {adn_dir}")
    lines = []
    for i, s in enumerate(sb.get("scenes", []), 1):
        line, speaker = (s.get("line") or "").strip(), (s.get("speaker") or "").strip().upper()
        if line and speaker not in SILENT_SPEAKERS:
            lines.append((i, s, line, speaker))
    plan = {} if audio_dir is not None else _plan_voices(sorted({sp for *_, sp in lines}), engine, cast, adn_dir,
                                                         usage, speed, paths)
    old = {int(k): x for k, x in ((data.get("voix") or {}).get("scenes") or {}).items()}
    scenes_meta: Dict[str, Any] = {}
    todo: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    missing: List[int] = []
    reused = 0
    for i, s, line, speaker in lines:
        out = vdir / f"scene-{i:02d}.wav"
        base = {"fichier": str(out.relative_to(root)), "locuteur": speaker, "hash": line_hash(s)}
        if audio_dir is not None:
            src = _find_audio(audio_dir, i)
            if src is None:
                missing.append(i)
                continue
            _to_pcm48k(src, out)
            scenes_meta[str(i)] = {**base, "fournisseur": "voix-enregistree", "voix": src.name,
                                   "droits": {"statut": "UNKNOWN", "publiable": None, "licence": "fourni par l'utilisateur"}}
            continue
        p = plan[speaker]
        key = VD.line_cache_key(line, p["candidat"], p["vitesse"], p["lexique"])
        meta = {**base, "cle_voix": key, "empreinte": p["empreinte"], "fournisseur": p["candidat"]["provider_id"]}
        prev = old.get(i) or {}
        if prev.get("cle_voix") == key and prev.get("droits") and out.is_file():
            scenes_meta[str(i)] = {**meta, "voix": prev.get("voix"), "droits": prev["droits"]}
            reused += 1
            continue
        scenes_meta[str(i)] = meta
        todo.setdefault(p["candidat"]["provider_id"], []).append(
            (i, {"text": line, "out": out, "voice": p["candidat"].get("voix"), "speed": p["vitesse"],
                 "lexicon": p["lexique"], "consent_proof": p["consentement"]}))
    if missing:
        raise AnimationError(f"fichiers audio absents pour les scènes {missing} (attendu : scene-NN.wav/.mp3 dans "
                             f"{audio_dir})")
    for provider_id, items in todo.items():
        provs = V.synthesize_batch([it for _, it in items], provider_id=provider_id, lang=lang, paths=paths)
        for (i, _), prov in zip(items, provs):
            scenes_meta[str(i)].update({"voix": prov.get("voice"), "droits": {
                "statut": prov.get("commercial_status"), "publiable": prov.get("publishable"),
                "licence": prov.get("license")}})
    rights: Dict[str, Any] = {}
    for x in scenes_meta.values():
        d = x.pop("droits")
        dur_voice = _wav_duration(root / x["fichier"])
        x.update({"duree_voix": round(dur_voice, 3), "duree_scene": round(lead + dur_voice + tail, 1), "droits": d})
        rights[f"{x['fournisseur']}/{Path(str(x.get('voix') or '-')).name}"] = d
    publishable = all(r.get("publiable") is True for r in rights.values()) if rights else False
    if adn_dir is not None and usage != "publication":
        publishable = False  # maquette : voix routées sans exigence de validation humaine
    personnages = {sp: {k: p.get(k) for k in ("adn", "statut", "empreinte", "rejets")} | {
        "fournisseur": p["candidat"]["provider_id"]} for sp, p in plan.items()}
    data["voix"] = {"moteur": "fichiers" if audio_dir else ("adn" if adn_dir else engine), "langue": lang,
                    "scenes": scenes_meta, "droits": rights, "avance_s": lead, "date": now_iso(),
                    "adn": str(adn_dir) if adn_dir else None, "usage": usage if adn_dir else None,
                    "personnages": personnages, "publiable": publishable}
    save(root, data)
    built = build(root)
    vo = assemble_voiceover(root)
    replis = [sp for sp, p in personnages.items() if p.get("statut") == "REPLI_AUTOMATIQUE"]
    return {**built, "voix_off": str(vo), "repliques": len(scenes_meta), "reprises": reused,
            "synthetisees": sum(len(v) for v in todo.values()), "droits": rights, "personnages": personnages,
            "replis_maquette": replis, "publiable": publishable}


def assemble_voiceover(root: Path) -> Path:
    """Place chaque réplique au début de sa scène (+ avance) dans une piste unique de la durée du film."""
    root = Path(root).expanduser().resolve()
    data = load(root)
    sb = load_storyboard(root)
    res = build_project(sb, _valid_voice_durations(data, sb)["durees"])
    starts, t = [], 0.0
    for sc in res["project"]["scenes"]:
        starts.append(t)
        t += sc["duration"]
    total = int(round(t * SR))
    mix = array.array("h", bytes(2 * total))
    v = data.get("voix") or {}
    lead = float(v.get("avance_s", 0.15))
    for k, meta in (v.get("scenes") or {}).items():
        i = int(k)
        if i > len(starts) or meta.get("hash") != line_hash(sb["scenes"][i - 1]):
            continue
        with wave.open(str(root / meta["fichier"]), "rb") as w:
            seg = array.array("h")
            seg.frombytes(w.readframes(w.getnframes()))
        s0 = int(round((starts[i - 1] + lead) * SR))
        seg = seg[: max(0, total - s0)]
        mix[s0:s0 + len(seg)] = seg
    out = root / "silver" / "voix-off.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(mix.tobytes())
    return out


# ---------------------------------------------------------------- rendu

def render_python() -> str:
    """Python qui a playwright (le kit lui-même n'en dépend pas)."""
    env = os.environ.get("VIDEO_KIT_PLAYWRIGHT_PYTHON")
    if env and Path(env).is_file():
        return env
    wms = Path.home() / ".claude" / "wms-venv" / "bin" / "python"
    return str(wms) if wms.is_file() else sys.executable


def _studio_index(data: Dict[str, Any]) -> Path:
    idx = Path(data.get("studio") or DEFAULT_STUDIO) / "index.html"
    if not idx.is_file():
        raise AnimationError(f"Studio introuvable : {idx} (champ \"studio\" de {MARKER})")
    return idx


def critique(root: Path, video: Optional[Path] = None, sheet: bool = True) -> Dict[str, Any]:
    """Visual Critic : signaux de plans pauvres (storyboard + images du dernier rendu ou de `video`). Lecture seule
    sauf la planche écrite dans bronze/critique/."""
    from . import visual_critic as VC
    root = Path(root).expanduser().resolve()
    data = load(root)
    sb = load_storyboard(root)
    res = build_project(sb, _valid_voice_durations(data, sb)["durees"])
    durations = [float(sc["duration"]) for sc in res["project"]["scenes"]]
    if video is None and (data.get("dernier_rendu") or {}).get("fichier"):
        cand = root / data["dernier_rendu"]["fichier"]
        video = cand if cand.is_file() else None
    out_sheet = None
    if video is not None and sheet:
        (root / "bronze" / "critique").mkdir(parents=True, exist_ok=True)
        out_sheet = root / "bronze" / "critique" / "planche-scenes.png"
    rep = VC.critique(sb, durations, Path(video) if video else None, out_sheet)
    rep["video"] = str(video) if video else None
    return rep


def direct(root: Path, grammar: Optional[Path] = None) -> Dict[str, Any]:
    """Adaptive Visual Director : plan de réalisation justifié scène par scène (familles, plans et caméra,
    transitions, jeu des personnages, ancres, sons), calé sur les durées réelles des voix. Écrit
    silver/plan-visuel.json ; ne dessine rien et ne modifie ni le storyboard ni les voix."""
    from . import visual_director as VD
    root = Path(root).expanduser().resolve()
    data = load(root)
    sb = load_storyboard(root)
    res = build_project(sb, _valid_voice_durations(data, sb)["durees"])
    durations = [float(sc["duration"]) for sc in res["project"]["scenes"]]
    plan = VD.direct(sb, durations, VD.load_grammar(Path(grammar)) if grammar else None)
    out = root / "silver" / "plan-visuel.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    plan["fichier"] = str(out)
    return plan


def _render_note(has_voice: bool, v: Dict[str, Any]) -> Optional[str]:
    """Pourquoi un rendu n'est pas publiable, en termes exacts (droits de la voix ou validation à l'écoute)."""
    if has_voice and v.get("publiable"):
        return None
    rights_ok = bool(v.get("droits")) and all(r.get("publiable") is True for r in v["droits"].values())
    if has_voice and v.get("adn") and rights_ok:
        return ("MAQUETTE : voix des ADN vocaux en usage maquette — faire écouter puis valider chaque voix, et "
                "relancer `animation voix --usage publication` avant publication")
    return "MAQUETTE : voix absente ou non publiable (ex. `say`, usage personnel) — remplacer avant publication"


def render(root: Path, preview: bool = False, scenes: Sequence[int] = (), mute: bool = False,
           normalize: bool = True) -> Dict[str, Any]:
    """Aperçu (PNG + planche) ou vidéo. La vidéo est parlée si la voix off existe (bouches synchronisées par le
    Studio), réencodée H.264/AAC, sonie normalisée à -14 LUFS, rangée dans gold/ avec sa provenance."""
    root = Path(root).expanduser().resolve()
    data = load(root)
    built = build(root)
    idx = _studio_index(data)
    py = render_python()
    pj = Path(built["projet_studio"])
    key = data.get("cle_stockage", DEFAULT_STORE_KEY)
    if preview:
        out_dir = root / "silver" / "apercu"
        cmd = [py, str(RENDER_SCRIPT), "preview", str(idx), str(pj), str(out_dir), "--cle", key]
        cmd += [str(int(x)) for x in scenes]
        rc, log = run(cmd, timeout=600)
        if rc != 0:
            raise AnimationError(f"aperçu impossible : {log.strip()[-400:]}")
        return {"apercu": str(out_dir), "planche": str(out_dir / "contact.png"), "journal": log.strip()[-400:]}
    if not trusted_which("ffmpeg"):
        raise AnimationError("ffmpeg absent")
    vo = root / "silver" / "voix-off.wav"
    has_voice = (not mute) and vo.is_file() and bool((data.get("voix") or {}).get("scenes"))
    if has_voice and built["voix_perimees"]:
        raise AnimationError(f"voix périmée pour les scènes {built['voix_perimees']} (réplique modifiée) : relancer "
                             "`video-kit animation voix`")
    if has_voice:
        assemble_voiceover(root)
    name = slug(load_storyboard(root).get("name", "animation"))
    raw = root / "silver" / f"{name}.export"
    cmd = [py, str(RENDER_SCRIPT), "video", str(idx), str(pj), str(raw), "--cle", key]
    if has_voice:
        cmd += ["--audio", str(vo)]
    rc, log = run(cmd, timeout=int(built["duree_s"] + 600))
    if rc != 0:
        raise AnimationError(f"rendu impossible : {log.strip()[-400:]}")
    exported = Path(log.strip().splitlines()[-1].split("EXPORT ", 1)[-1]) if "EXPORT " in log else None
    if not exported or not exported.is_file():
        raise AnimationError(f"export du Studio introuvable : {log.strip()[-300:]}")
    gold = root / "gold"
    gold.mkdir(exist_ok=True)
    enc = root / "silver" / f"{name}.h264.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(exported), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-vf", "scale=in_range=auto:out_range=tv,format=yuv420p", "-color_range", "tv", "-r", "30",
           "-movflags", "+faststart"]
    cmd += ["-c:a", "aac", "-b:a", "192k"] if has_voice else ["-an"]
    rc, log2 = run(cmd + [str(enc)], timeout=int(built["duree_s"] * 4 + 300))
    if rc != 0:
        raise AnimationError(f"encodage impossible : {log2.strip()[-300:]}")
    final = gold / f"{name}.mp4"
    loud = None
    if has_voice and normalize:
        from . import audio as A
        loud = A.normalize(str(enc), final, target=-14.0, true_peak=-1.5)  # marge : l'AAC dépasse un peu
        enc.unlink(missing_ok=True)
    else:
        shutil.move(str(enc), str(final))
    exported.unlink(missing_ok=True)
    v = data.get("voix") or {}
    prov = {
        "schema": "video-kit-animation-rendu/1", "fichier": str(final), "date": now_iso(),
        "studio": str(idx.parent), "projet_studio": str(pj), "duree_s": built["duree_s"], "scenes": built["scenes"],
        "voix": bool(has_voice), "moteur_voix": v.get("moteur") if has_voice else None,
        "droits_voix": v.get("droits") if has_voice else None,
        "publiable": bool(has_voice and v.get("publiable")),
        "note": _render_note(has_voice, v),
        "sonie": loud,
    }
    atomic_write(Path(str(final) + ".provenance.json"), json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
    data["dernier_rendu"] = {"fichier": str(final.relative_to(root)), "date": prov["date"], "voix": prov["voix"],
                             "publiable": prov["publiable"]}
    save(root, data)
    return prov


def qc_context(root: Path, mute: bool = False) -> Dict[str, Any]:
    """Contexte du contrôle qualité tiré du storyboard : plans fixes voulus (`"plan_fixe": "raison"` dans une
    scène) et intervalles où un personnage parle (sa bouche doit bouger : image identique = défaut de rendu)."""
    root = Path(root).expanduser().resolve()
    sb = load_storyboard(root)
    vd = _valid_voice_durations(load(root), sb)
    proj = build_project(sb, vd["durees"])["project"]
    fixed: List[Dict[str, Any]] = []
    moving: List[Dict[str, Any]] = []
    t = 0.0
    for i, (s, ps) in enumerate(zip(sb["scenes"], proj["scenes"]), 1):
        a, b = t, t + float(ps["duration"])
        why = s.get("plan_fixe")
        if why:
            fixed.append({"debut": a, "fin": b, "raison": why if isinstance(why, str) else f"scène {i} : plan fixe voulu"})
        speaker = (s.get("speaker") or "").strip().upper()
        if (not mute and s.get("line") and speaker not in SILENT_SPEAKERS
                and any(c.get("speaking") for c in ps["characters"]) and b - a > 1.0):
            moving.append({"debut": a + 0.3, "fin": b - 0.3, "raison": f"scène {i} : {speaker} parle"})
        t = b
    return {"plans_fixes": fixed, "mouvement_attendu": moving}


def status(root: Path) -> Dict[str, Any]:
    root = Path(root).expanduser().resolve()
    data = load(root)
    sb = load_storyboard(root)
    n = len(sb.get("scenes", []))
    spoken = sum(1 for s in sb.get("scenes", []) if (s.get("line") or "").strip()
                 and (s.get("speaker") or "").strip().upper() not in SILENT_SPEAKERS)
    vd = _valid_voice_durations(data, sb)
    actions: List[str] = []
    if n == 0:
        actions.append("écrire le storyboard (storyboard.json)")
    elif len(vd["durees"]) < spoken or vd["perimees"]:
        actions.append("`video-kit animation voix` (répliques sans voix ou périmées)")
    last = data.get("dernier_rendu")
    if n and not last:
        actions.append("`video-kit animation rendre`")
    elif last and not last.get("publiable"):
        actions.append("voix de maquette : enregistrer ou générer la voix finale avant publication")
    return {"nom": data.get("nom"), "langue": data.get("langue"), "scenes": n, "repliques": spoken,
            "repliques_avec_voix": len(vd["durees"]), "voix_perimees": vd["perimees"],
            "studio": data.get("studio"), "studio_present": (Path(data.get("studio", "")) / "index.html").is_file(),
            "dernier_rendu": last, "prochaines_actions": actions}
