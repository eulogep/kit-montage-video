"""Enchaînements des commandes `montage`, `sous-titres` et `audio` : où lire, où écrire, quoi vérifier.

Règles communes :
- un média est un fichier ou un identifiant de projet (m001…) avec --projet ;
- dans un projet : décisions (timelines, mots, sous-titres) → silver/, rendus → gold/ ; hors projet : --sortie ;
- jamais d'écriture sur un original ni d'écrasement silencieux (refus si la destination existe, sauf --ecraser) ;
- les mots transcrits sont mis en cache à côté des décisions (même fichier, même modèle, même langue).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import captions as C
from . import editing as E
from .core import Paths, now_iso
from .timeline import Timeline, media_info


class Workspace:
    def __init__(self, project: Optional[str] = None, out: Optional[str] = None):
        self.project = None
        if project:
            from .project import Project
            self.project = Project(Path(project)).load()
        self.out = Path(out).expanduser().resolve() if out else None

    def media(self, ref: str) -> Path:
        if self.project:
            for m in self.project.data["medias"]:
                if ref in (m["id"], m["nom_origine"]):
                    return self.project.media_path(m)
        p = Path(ref).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"média introuvable : {ref}")
        return p

    def originals(self) -> List[Path]:
        if not self.project:
            return []
        return [self.project.media_path(m).resolve() for m in self.project.data["medias"]]

    def dir(self, layer: str) -> Path:
        if self.out:
            d = self.out
        elif self.project:
            d = self.project.root / layer
        else:
            raise ValueError("indiquer --projet <dossier> ou --sortie <dossier>")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def log(self, action: str, detail: str) -> None:
        if self.project:
            self.project._log(action, detail)


def safe_dest(dst: Path, sources: Sequence[Path], overwrite: bool = False) -> Path:
    dst = Path(dst).expanduser().resolve()
    for s in sources:
        if dst == Path(s).resolve():
            raise ValueError(f"refus : la destination est un original ({dst})")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"{dst} existe déjà (--ecraser pour le remplacer)")
    dst.parent.mkdir(parents=True, exist_ok=True)
    return dst


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------- mots
def words_for(media: Path, folder: Path, model: Optional[str], lang: str, refine: bool = True,
              paths: Optional[Paths] = None) -> Tuple[List[Dict[str, Any]], Path]:
    """Mots horodatés de `media` (cache : <dossier>/<nom>.mots.json, invalidé si le fichier, le modèle ou la
    langue changent). Recalés sur l'énergie et hésitations replacées (voir editing.py) sauf refine=False."""
    paths = paths or Paths()
    mdl = E.find_model(paths.models, model)
    if not mdl:
        raise FileNotFoundError(f"aucun modèle whisper.cpp dans {paths.models} (video-kit install --profil audio)")
    st = media.stat()
    key = {"fichier": str(media), "taille": st.st_size, "modifie": int(st.st_mtime), "modele": mdl.name,
           "langue": lang, "recale": E.REFINE_VERSION if refine else False}
    cache = folder / f"{media.stem}.mots.json"
    if cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("cle") == key:
                return data["mots"], cache
        except (ValueError, KeyError):
            pass
    words = E.transcribe_words(str(media), mdl, lang, folder)
    if refine:
        env = E.envelope(str(media))
        words = E.relocate_fillers(E.refine_words(words, env), env, lang if lang != "auto" else "auto")
    _write_json(cache, {"cle": key, "cree": now_iso(), "mots": words})
    return words, cache


# ---------------------------------------------------------------------------- montage
def export_all(tl: Timeline, base: Path, durations: Optional[Dict[str, float]] = None,
               include_mlt: bool = False) -> Dict[str, str]:
    with_ext = lambda ext: base.with_name(base.name + ext)  # noqa: E731 (le nom contient déjà des points)
    files = {"timeline": with_ext(".timeline.json"), "otio": with_ext(".otio"), "edl": with_ext(".edl"),
             "fcpxml": with_ext(".fcpxml")}
    if include_mlt:
        files["mlt"] = with_ext(".mlt")
    tl.save(files["timeline"])
    _write_json(files["otio"], tl.to_otio(durations))
    files["edl"].write_text(tl.to_edl() + "\n", encoding="utf-8")
    files["fcpxml"].write_text(tl.to_fcpxml(durations), encoding="utf-8")
    if include_mlt:
        files["mlt"].write_text(tl.to_mlt(durations), encoding="utf-8")
    return {k: str(v) for k, v in files.items()}


def cut_silences(ws: Workspace, ref: str, threshold: Optional[float], min_silence: float, margin: float,
                 min_keep: float) -> Dict[str, Any]:
    media = ws.media(ref)
    info = media_info(str(media))
    if not info["audio"]:
        raise ValueError("pas de piste audio : impossible de trouver les silences")
    env = E.envelope(str(media))
    thr = E.suggest_threshold(env) if threshold is None else threshold
    sil = E.detect_silences(str(media), thr, min_silence)
    keeps = E.keeps_from_silences(sil, info["duration"], margin, min_keep)
    tl = E.timeline_from_keeps(str(media), keeps, f"{media.stem} — sans silences", info,
                               f"silences > {min_silence} s sous {thr} dBFS, marge {margin} s")
    base = ws.dir("silver") / f"{media.stem}.sans-silences"
    files = export_all(tl, base, {str(media): info["duration"]})
    res = {"source": str(media), "seuil_db": thr, "silences": len(sil), **E.summary(tl, info["duration"]),
           "fichiers": files}
    ws.log("montage silences", f"{media.name} : {res['gain_s']} s retirées ({res['gain_pct']} %)")
    return res


def cut_text(ws: Workspace, ref: str, model: Optional[str], lang: str, fillers: bool,
             edited: Optional[str], pause_max: float = 0.3) -> Dict[str, Any]:
    media = ws.media(ref)
    info = media_info(str(media))
    folder = ws.dir("silver")
    words, cache = words_for(media, folder, model, lang)
    text_file = folder / f"{media.stem}.texte.txt"
    if not text_file.exists():
        text_file.write_text(" ".join(w["mot"] for w in words) + "\n", encoding="utf-8")
    if not fillers and not edited:
        return {"source": str(media), "mots": len(words), "transcription": str(cache), "texte_a_modifier": str(text_file),
                "suite": f"supprimer des mots dans {text_file.name}, puis : video-kit montage texte {ref} "
                         + (f"--projet {ws.project.root} " if ws.project else f"--sortie {folder} ")
                         + f"--texte {text_file}"}
    keep = [True] * len(words)
    stats: Dict[str, Any] = {}
    if edited:
        keep, stats = E.align_edit(words, Path(edited).read_text(encoding="utf-8"))
    removed_fillers = []
    if fillers:
        for i, w in enumerate(words):
            if keep[i] and E.is_filler(w["mot"], lang if lang != "auto" else "auto"):
                keep[i] = False
                removed_fillers.append({"mot": w["mot"], "debut": w["debut"], "replace": bool(w.get("deplace"))})
    keeps = E.keeps_from_words(words, keep, info["duration"], join_gap=pause_max)
    reason = "texte retouché" if edited else "hésitations retirées"
    tl = E.timeline_from_keeps(str(media), keeps, f"{media.stem} — {reason}", info, reason)
    base = folder / f"{media.stem}.{'texte' if edited else 'sans-hesitations'}"
    files = export_all(tl, base, {str(media): info["duration"]})
    res = {"source": str(media), **E.summary(tl, info["duration"]), "alignement": stats or None,
           "hesitations_retirees": removed_fillers, "fichiers": files}
    if stats.get("non_trouves"):
        res["avertissement"] = ("mots ajoutés ou modifiés dans le texte : ils n'existent pas dans l'enregistrement et "
                                f"ne peuvent pas être montés ({', '.join(stats['non_trouves'][:10])})")
    ws.log("montage texte", f"{media.name} : {reason}, {res['gain_s']} s retirées")
    return res


def render(ws: Workspace, timeline_path: str, dst: Optional[str], overwrite: bool) -> Dict[str, Any]:
    tl = Timeline.load(Path(timeline_path))
    sources = [Path(c.media) for c in tl.clips] + ws.originals()
    out = Path(dst) if dst else ws.dir("gold") / (Path(timeline_path).name.replace(".timeline.json", "") + ".mp4")
    out = safe_dest(out, sources, overwrite)
    rc, log = tl.render(out)
    if rc != 0:
        raise ValueError(f"rendu impossible : {log.strip()[-400:]}")
    got = media_info(str(out))["duration"]
    want = float(tl.seconds(tl.duration_frames))
    ws.log("montage rendre", f"{out.name} ({got:.2f} s)")
    return {"sortie": str(out), "duree": round(got, 3), "duree_timeline": round(want, 3),
            "ecart_s": round(got - want, 3)}


# ---------------------------------------------------------------------------- sous-titres
def subtitles(ws: Workspace, ref: str, timeline_path: Optional[str], model: Optional[str], lang: str,
              brand: Optional[str], preset: str, karaoke: bool, max_chars: Optional[int],
              max_cps: Optional[float]) -> Dict[str, Any]:
    folder = ws.dir("silver")
    b = None
    if brand:
        from .brand import BrandStore
        b = BrandStore(Paths()).get(brand)
    st = (b or {}).get("sous_titres", {}) or {}
    max_chars = max_chars or st.get("max_caracteres_ligne") or 42
    max_cps = max_cps or st.get("max_caracteres_seconde") or 20.0
    if timeline_path:
        tl = Timeline.load(Path(timeline_path))
        words: List[Dict[str, Any]] = []
        cache: Dict[str, List[Dict[str, Any]]] = {}
        for clip, rec in zip(tl.clips, tl.record_starts()):
            if clip.media not in cache:
                cache[clip.media] = words_for(Path(clip.media), folder, model, lang)[0]
            a, bb = float(tl.seconds(clip.src_in)), float(tl.seconds(clip.src_out))
            words += C.shift_words(cache[clip.media], [(a, bb)], float(tl.seconds(rec)))
        width, height, name, duration = tl.width, tl.height, Path(timeline_path).name.replace(".timeline.json", ""), \
            float(tl.seconds(tl.duration_frames))
    else:
        media = ws.media(ref)
        info = media_info(str(media))
        words = words_for(media, folder, model, lang)[0]
        width, height, name, duration = info.get("width") or 1920, info.get("height") or 1080, media.stem, info["duration"]
    cues = C.build_cues(words, max_chars=max_chars, max_cps=max_cps)
    files = C.write_all(cues, folder / f"{name}.sous-titres", width, height, b, preset, karaoke)
    from .qc import Report, check_subtitles
    rep = Report(Path(files["srt"]))
    check_subtitles(rep, Path(files["srt"]), duration, max_chars, max_cps)
    ws.log("sous-titres", f"{name} : {len(cues)} répliques")
    return {"repliques": len(cues), "fichiers": files,
            "controle": [{"ok": c["ok"], "verification": c["check"], "detail": c["detail"]} for c in rep.checks]}
