"""Format de projet vidéo : une source de vérité (project.json) et quatre étages.

  raw/     médias originaux, jamais modifiés (copie en lecture seule, ou simple référence) + empreinte SHA-256
  bronze/  dérivés techniques recalculables : proxys, audio 16 kHz pour la transcription
  silver/  décisions éditoriales : timeline, sous-titres corrigés, notes
  gold/    livrables : exports, rapports de contrôle qualité

`verifier` prouve que les originaux sont intacts (empreintes). La lecture seule de raw/ est une protection de plus,
pas une garantie : certains disques (exFAT) ignorent les permissions ; l'empreinte, elle, ne ment pas.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import now_iso, run, sha256_file, trusted_which

LAYERS = ("raw", "bronze", "silver", "gold")
PROJECT_FILE = "project.json"


def _probe(path: Path) -> Dict[str, Any]:
    if not trusted_which("ffprobe"):
        return {}
    rc, out = run(["ffprobe", "-v", "error", "-show_entries",
                   "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
                   "-of", "json", str(path)], timeout=120)
    if rc != 0:
        return {"lisible": False}
    try:
        d = json.loads(out)
    except ValueError:
        return {"lisible": False}
    info: Dict[str, Any] = {"lisible": True}
    try:
        info["duree_s"] = round(float(d.get("format", {}).get("duration")), 3)
    except (TypeError, ValueError):
        pass
    for s in d.get("streams", []):
        if s.get("codec_type") == "video" and "video" not in info:
            num, _, den = (s.get("r_frame_rate") or "0/1").partition("/")
            fps = float(num) / float(den or 1) if float(den or 1) else None
            info["video"] = {"codec": s.get("codec_name"), "largeur": s.get("width"), "hauteur": s.get("height"),
                             "fps": round(fps, 3) if fps else None}
        elif s.get("codec_type") == "audio" and "audio" not in info:
            info["audio"] = {"codec": s.get("codec_name")}
    return info


class Project:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        self.file = self.root / PROJECT_FILE

    # ------------------------------------------------------------------ création / lecture
    @classmethod
    def create(cls, root: Path, name: str, fps: Optional[float] = None, brand: Optional[str] = None) -> "Project":
        p = cls(root)
        if p.file.exists():
            raise FileExistsError(f"un projet existe déjà ici : {p.file}")
        p.root.mkdir(parents=True, exist_ok=True)
        for layer in LAYERS:
            (p.root / layer).mkdir(exist_ok=True)
        p.data = {"schema": 1, "nom": name, "cree": now_iso(), "fps": fps, "marque": brand,
                  "medias": [], "historique": []}
        p._log("creation", f"projet « {name} »")
        return p

    def load(self) -> "Project":
        if not self.file.exists():
            raise FileNotFoundError(f"pas de {PROJECT_FILE} dans {self.root} (video-kit projet creer)")
        with open(self.file, encoding="utf-8") as fh:
            self.data = json.load(fh)
        return self

    def save(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.file)

    def _log(self, action: str, detail: str) -> None:
        self.data["historique"].append({"date": now_iso(), "action": action, "detail": detail})
        self.save()

    # ------------------------------------------------------------------ import
    def import_media(self, src: Path, reference: bool = False) -> Dict[str, Any]:
        src = Path(src).expanduser().resolve()
        if not src.is_file():
            raise FileNotFoundError(f"fichier introuvable : {src}")
        before = sha256_file(src)
        for m in self.data["medias"]:
            if m["sha256"] == before:
                return {**m, "deja_present": True}
        mid = f"m{len(self.data['medias']) + 1:03d}"
        entry: Dict[str, Any] = {"id": mid, "nom_origine": src.name, "source": str(src), "sha256": before,
                                 "taille": src.stat().st_size, "importe_le": now_iso()}
        if reference:
            entry.update(mode="reference", chemin=str(src))
        else:
            safe = re.sub(r"[^\w.\-]+", "_", src.name)
            dest = self.root / "raw" / f"{mid}-{safe}"
            tmp = dest.with_name("." + dest.name + ".part")
            shutil.copyfile(src, tmp)  # copie du contenu seulement : l'original n'est ni déplacé ni modifié
            if sha256_file(tmp) != before:
                tmp.unlink()
                raise IOError(f"copie corrompue de {src} (empreinte différente) : import annulé")
            os.replace(tmp, dest)
            try:
                os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            except OSError:
                pass
            entry.update(mode="copie", chemin=str(dest.relative_to(self.root)))
        if sha256_file(src) != before:
            raise IOError(f"{src} a changé pendant l'import : recommencer")
        entry["probe"] = _probe(self.media_path(entry))
        self.data["medias"].append(entry)
        self._log("import", f"{mid} ← {src.name} ({entry['mode']})")
        return entry

    def media_path(self, m: Dict[str, Any]) -> Path:
        return Path(m["chemin"]) if m["mode"] == "reference" else self.root / m["chemin"]

    # ------------------------------------------------------------------ vérification
    def verify(self) -> Dict[str, Any]:
        ok, bad, missing, writable = [], [], [], []
        for m in self.data["medias"]:
            p = self.media_path(m)
            if not p.exists():
                missing.append(m["id"])
                continue
            if sha256_file(p) != m["sha256"]:
                bad.append(m["id"])
                continue
            ok.append(m["id"])
            if m["mode"] == "copie" and os.access(p, os.W_OK):
                writable.append(m["id"])
        layers = [l for l in LAYERS if not (self.root / l).is_dir()]
        return {"intacts": ok, "modifies": bad, "absents": missing, "modifiables": writable,
                "etages_manquants": layers, "ok": not bad and not missing and not layers}

    # ------------------------------------------------------------------ dérivés (bronze)
    def prepare(self, proxy_height: int = 540) -> List[str]:
        """Proxys légers et audio 16 kHz mono (entrée de whisper.cpp). Recalculables : jamais une source de vérité."""
        if not trusted_which("ffmpeg"):
            raise FileNotFoundError("ffmpeg introuvable : video-kit install")
        made = []
        for m in self.data["medias"]:
            src = self.media_path(m)
            probe = m.get("probe", {})
            if probe.get("video"):
                out = self.root / "bronze" / f"{m['id']}-proxy.mp4"
                if not out.exists():
                    rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
                                   "-vf", f"scale=-2:{proxy_height}", "-c:v", "libx264", "-preset", "veryfast",
                                   "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", str(out)],
                                  timeout=7200)
                    if rc != 0:
                        raise RuntimeError(f"proxy de {m['id']} : {log.strip()[-300:]}")
                    made.append(out.name)
            if probe.get("audio"):
                out = self.root / "bronze" / f"{m['id']}-16k.wav"
                if not out.exists():
                    rc, log = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn",
                                   "-ar", "16000", "-ac", "1", str(out)], timeout=3600)
                    if rc != 0:
                        raise RuntimeError(f"audio de {m['id']} : {log.strip()[-300:]}")
                    made.append(out.name)
        if made:
            self._log("preparation", ", ".join(made))
        return made

    def summary(self) -> Dict[str, Any]:
        files = {l: sorted(p.name for p in (self.root / l).iterdir() if not p.name.startswith("."))
                 for l in LAYERS if (self.root / l).is_dir()}
        return {"nom": self.data["nom"], "dossier": str(self.root), "fps": self.data.get("fps"),
                "marque": self.data.get("marque"), "medias": len(self.data["medias"]), "fichiers": files,
                "derniere_action": self.data["historique"][-1] if self.data["historique"] else None}
