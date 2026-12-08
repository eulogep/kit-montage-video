"""Timeline non destructive : une piste de plans (source + point d'entrée + point de sortie), en images exactes.

- Les temps sont des nombres d'images à la cadence de la timeline (fractions exactes : 30000/1001 reste exact).
- Exports : OpenTimelineIO (JSON natif, sans dépendance), EDL CMX 3600, FCPXML 1.8. Le rendu ffmpeg (« conform »)
  sert de preuve : la vidéo produite doit avoir exactement la durée et les coupes de la timeline.
- Les médias ne sont jamais modifiés : la timeline ne fait que les référencer.
"""
from __future__ import annotations

import json
import math
import os
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, unquote, urlparse

from .core import now_iso, run, trusted_which

SCHEMA = "video-kit-timeline/1"


def parse_rate(value: Any) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if isinstance(value, str) and "/" in value:
        n, d = value.split("/", 1)
        return Fraction(int(n), int(d))
    f = float(value)
    for std in (Fraction(24000, 1001), Fraction(30000, 1001), Fraction(60000, 1001)):
        if abs(f - float(std)) < 0.001:
            return std
    return Fraction(f).limit_denominator(1001)


class Clip:
    """Un plan : `media` (chemin absolu), de `src_in` à `src_out` exclu, en images de la timeline."""

    def __init__(self, media: str, src_in: int, src_out: int, name: Optional[str] = None,
                 has_audio: bool = True, has_video: bool = True):
        if src_out <= src_in or src_in < 0:
            raise ValueError(f"plan invalide : {src_in} → {src_out}")
        self.media = str(media)
        self.src_in, self.src_out = int(src_in), int(src_out)
        self.name = name or Path(media).stem
        self.has_audio, self.has_video = has_audio, has_video

    @property
    def frames(self) -> int:
        return self.src_out - self.src_in

    def to_dict(self) -> Dict[str, Any]:
        return {"media": self.media, "in": self.src_in, "out": self.src_out, "name": self.name,
                "audio": self.has_audio, "video": self.has_video}


class Timeline:
    def __init__(self, name: str, rate: Any, width: int = 1920, height: int = 1080,
                 clips: Optional[List[Clip]] = None, metadata: Optional[Dict[str, Any]] = None):
        self.name = name
        self.rate = parse_rate(rate)
        self.width, self.height = int(width), int(height)
        self.clips: List[Clip] = clips or []
        self.metadata = metadata or {}

    # ------------------------------------------------------------------ temps
    def frames(self, seconds: float) -> int:
        """Secondes → images (arrondi à l'image la plus proche)."""
        return int(round(Fraction(seconds).limit_denominator(1000000) * self.rate))

    def seconds(self, frames: int) -> Fraction:
        return Fraction(frames) / self.rate

    @property
    def duration_frames(self) -> int:
        return sum(c.frames for c in self.clips)

    def record_starts(self) -> List[int]:
        out, t = [], 0
        for c in self.clips:
            out.append(t)
            t += c.frames
        return out

    def cut_points(self) -> List[float]:
        """Instants des coupes dans la timeline (secondes), sans 0 ni la fin."""
        return [float(self.seconds(t)) for t in self.record_starts()[1:]]

    def add(self, media: str, start_s: float, end_s: float, **kw: Any) -> Clip:
        a, b = self.frames(start_s), self.frames(end_s)
        clip = Clip(media, a, b, **kw)
        self.clips.append(clip)
        return clip

    # ------------------------------------------------------------------ format natif
    def to_dict(self) -> Dict[str, Any]:
        return {"schema": SCHEMA, "name": self.name, "rate": f"{self.rate.numerator}/{self.rate.denominator}",
                "width": self.width, "height": self.height, "clips": [c.to_dict() for c in self.clips],
                "metadata": self.metadata}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Timeline":
        if d.get("schema") != SCHEMA:
            raise ValueError(f"format de timeline inconnu : {d.get('schema')}")
        tl = cls(d["name"], d["rate"], d["width"], d["height"], metadata=d.get("metadata", {}))
        tl.clips = [Clip(c["media"], c["in"], c["out"], c.get("name"), c.get("audio", True), c.get("video", True))
                    for c in d["clips"]]
        return tl

    def save(self, path: Path) -> Path:
        path = Path(path)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, path: Path) -> "Timeline":
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))

    # ------------------------------------------------------------------ OpenTimelineIO
    def _rt(self, frames: int) -> Dict[str, Any]:
        return {"OTIO_SCHEMA": "RationalTime.1", "rate": float(self.rate), "value": float(frames)}

    def _range(self, start: int, dur: int) -> Dict[str, Any]:
        return {"OTIO_SCHEMA": "TimeRange.1", "duration": self._rt(dur), "start_time": self._rt(start)}

    def to_otio(self, media_durations: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
        """`media_durations` (secondes par média) remplit available_range, attendu par certains adaptateurs."""
        media_durations = media_durations or {}

        def available(media: str) -> Optional[Dict[str, Any]]:
            dur = media_durations.get(media)
            return self._range(0, self.frames(dur)) if dur else None

        def track(kind: str) -> Dict[str, Any]:
            children = []
            for c in self.clips:
                if (kind == "Video" and not c.has_video) or (kind == "Audio" and not c.has_audio):
                    children.append({"OTIO_SCHEMA": "Gap.1", "metadata": {}, "name": "", "effects": [],
                                     "markers": [], "enabled": True, "source_range": self._range(0, c.frames)})
                    continue
                children.append({
                    "OTIO_SCHEMA": "Clip.2", "metadata": {}, "name": c.name,
                    "source_range": self._range(c.src_in, c.frames), "effects": [], "markers": [], "enabled": True,
                    "media_references": {"DEFAULT_MEDIA": {
                        "OTIO_SCHEMA": "ExternalReference.1", "metadata": {}, "name": Path(c.media).name,
                        "available_range": available(c.media), "available_image_bounds": None,
                        "target_url": Path(c.media).resolve().as_uri()}},
                    "active_media_reference_key": "DEFAULT_MEDIA"})
            return {"OTIO_SCHEMA": "Track.1", "metadata": {}, "name": "V1" if kind == "Video" else "A1",
                    "source_range": None, "effects": [], "markers": [], "enabled": True, "children": children,
                    "kind": kind}
        return {"OTIO_SCHEMA": "Timeline.1", "metadata": {"video-kit": {"exporte_le": now_iso(), **self.metadata}},
                "name": self.name, "global_start_time": None,
                "tracks": {"OTIO_SCHEMA": "Stack.1", "metadata": {}, "name": "tracks", "source_range": None,
                           "effects": [], "markers": [], "enabled": True,
                           "children": [track("Video"), track("Audio")]}}

    @classmethod
    def from_otio(cls, data: Dict[str, Any], width: int = 1920, height: int = 1080) -> "Timeline":
        """Relit la piste vidéo d'un fichier OTIO (le nôtre ou un autre logiciel) : plans à références externes."""
        if data.get("OTIO_SCHEMA", "").split(".")[0] != "Timeline":
            raise ValueError("ce fichier n'est pas une timeline OTIO")
        tracks = [t for t in data["tracks"]["children"] if t.get("kind") == "Video"]
        if not tracks:
            raise ValueError("aucune piste vidéo")
        rate = None
        clips: List[Clip] = []
        for item in tracks[0]["children"]:
            schema = item["OTIO_SCHEMA"].split(".")[0]
            sr = item.get("source_range")
            if schema != "Clip" or not sr:
                raise ValueError(f"élément non pris en charge dans la piste : {item['OTIO_SCHEMA']}")
            r = parse_rate(sr["duration"]["rate"])
            rate = rate or r
            if r != rate:
                raise ValueError("cadences mélangées dans la piste")
            refs = item.get("media_references") or {"DEFAULT_MEDIA": item.get("media_reference")}
            ref = refs[item.get("active_media_reference_key", "DEFAULT_MEDIA")]
            url = urlparse(ref["target_url"])
            media = unquote(url.path) if url.scheme == "file" else ref["target_url"]
            start, dur = round(sr["start_time"]["value"]), round(sr["duration"]["value"])
            clips.append(Clip(media, start, start + dur, item.get("name")))
        return cls(data.get("name", "timeline"), rate or 30, width, height, clips)

    # ------------------------------------------------------------------ EDL CMX 3600
    def _tc(self, frames: int) -> str:
        fps = int(round(float(self.rate)))  # timecode non-drop : base entière
        f = frames % fps
        s = frames // fps
        return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}:{f:02d}"

    def to_edl(self) -> str:
        lines = [f"TITLE: {self.name[:70]}", "FCM: NON-DROP FRAME", ""]
        rec = 0
        for i, c in enumerate(self.clips, 1):
            # bobine : 8 caractères alphanumériques tirés du nom de fichier (même règle que l'adaptateur OTIO)
            reel = "".join(ch for ch in Path(c.media).name if ch.isascii() and ch.isalnum())[:8] or "AX"
            chan = "B" if c.has_audio and c.has_video else ("V" if c.has_video else "A")
            lines.append(f"{i:03d}  {reel:<8} {chan:<5} C        {self._tc(c.src_in)} {self._tc(c.src_out)} "
                         f"{self._tc(rec)} {self._tc(rec + c.frames)}")
            lines.append(f"* FROM CLIP NAME: {Path(c.media).name}")
            lines.append(f"* FROM CLIP: {Path(c.media).resolve().as_uri()}")
            lines.append("")
            rec += c.frames
        return "\n".join(lines)

    # ------------------------------------------------------------------ FCPXML 1.8 (forme écrite par l'adaptateur OTIO)
    def _ft(self, frames: int) -> str:
        """Temps FCPXML exact : multiple de la durée d'une image."""
        t = Fraction(frames) / self.rate
        return f"{t.numerator}/{t.denominator}s" if t.denominator != 1 else f"{t.numerator}s"

    def to_fcpxml(self, media_durations: Optional[Dict[str, float]] = None) -> str:
        media_durations = media_durations or {}
        root = ET.Element("fcpxml", version="1.8")
        res = ET.SubElement(root, "resources")
        fd = Fraction(1) / self.rate
        ET.SubElement(res, "format", id="r0", width=str(self.width), height=str(self.height),
                      frameDuration=f"{fd.numerator}/{fd.denominator}s", name="video-kit")
        assets: Dict[str, str] = {}
        for c in self.clips:
            if c.media in assets:
                continue
            aid = f"r{len(assets) + 1}"
            assets[c.media] = aid
            dur = media_durations.get(c.media)
            dur_frames = max(self.frames(dur) if dur else 0, max(x.src_out for x in self.clips if x.media == c.media))
            ET.SubElement(res, "asset", id=aid, name=Path(c.media).stem, start="0s", duration=self._ft(dur_frames),
                          hasVideo="1" if c.has_video else "0", hasAudio="1" if c.has_audio else "0", format="r0",
                          src=Path(c.media).resolve().as_uri())
        lib = ET.SubElement(root, "library")
        ev = ET.SubElement(lib, "event", name="video-kit")
        pr = ET.SubElement(ev, "project", name=self.name)
        seq = ET.SubElement(pr, "sequence", format="r0", duration=self._ft(self.duration_frames), tcStart="0s",
                            tcFormat="NDF")
        spine = ET.SubElement(seq, "spine")
        for c, rec in zip(self.clips, self.record_starts()):
            ET.SubElement(spine, "asset-clip", ref=assets[c.media], name=c.name, offset=self._ft(rec),
                          start=self._ft(c.src_in), duration=self._ft(c.frames), format="r0", tcFormat="NDF")
        ET.indent(root) if hasattr(ET, "indent") else None
        return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(root, encoding="unicode") + "\n"

    # ------------------------------------------------------------------ rendu (conform)
    def render(self, out: Path, crf: int = 18, preset: str = "medium", timeout: int = 7200) -> Tuple[int, str]:
        """Rend la timeline : chaque plan est découpé à l'image près, mis au format de la timeline, puis concaténé.
        Sortie H.264 + AAC 48 kHz. Les sources ne sont jamais modifiées."""
        if not self.clips:
            raise ValueError("timeline vide")
        if not trusted_which("ffmpeg"):
            raise FileNotFoundError("ffmpeg introuvable")
        inputs: List[str] = []
        idx: Dict[str, int] = {}
        for c in self.clips:
            if c.media not in idx:
                idx[c.media] = len(idx)
                inputs += ["-i", c.media]
        rate = f"{self.rate.numerator}/{self.rate.denominator}"
        parts, labels = [], []
        for n, c in enumerate(self.clips):
            i = idx[c.media]
            a, b = self.seconds(c.src_in), self.seconds(c.src_out)
            dur = float(b - a)
            # trim en secondes exactes (image de début incluse, image de fin exclue), puis cadence et format communs
            parts.append(f"[{i}:v]trim=start={float(a):.6f}:end={float(b):.6f},setpts=PTS-STARTPTS,fps={rate},"
                         f"scale={self.width}:{self.height}:force_original_aspect_ratio=decrease,"
                         f"pad={self.width}:{self.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
                         f"trim=end_frame={c.frames}[v{n}]")
            if c.has_audio:
                parts.append(f"[{i}:a]atrim=start={float(a):.6f}:end={float(b):.6f},asetpts=PTS-STARTPTS,"
                             f"aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={dur:.6f},"
                             f"atrim=end={dur:.6f}[a{n}]")
            else:
                parts.append(f"anullsrc=r=48000:cl=stereo,atrim=end={dur:.6f}[a{n}]")
            labels.append(f"[v{n}][a{n}]")
        parts.append("".join(labels) + f"concat=n={len(self.clips)}:v=1:a=1[v][a]")
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", ";".join(parts),
               "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
               "-pix_fmt", "yuv420p", "-r", rate, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
        return run(cmd, timeout=timeout)


def media_has_audio(path: str) -> bool:
    rc, out = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
                   path], timeout=60)
    return rc == 0 and bool(out.strip())


def media_info(path: str) -> Dict[str, Any]:
    rc, out = run(["ffprobe", "-v", "error", "-show_entries",
                   "format=duration:stream=codec_type,width,height,r_frame_rate", "-of", "json", path], timeout=60)
    if rc != 0:
        raise ValueError(f"illisible : {path}")
    d = json.loads(out)
    info: Dict[str, Any] = {"duration": float(d["format"].get("duration", 0) or 0), "audio": False, "video": False}
    for s in d.get("streams", []):
        if s.get("codec_type") == "video" and not info["video"]:
            info.update(video=True, width=s.get("width"), height=s.get("height"),
                        rate=parse_rate(s.get("r_frame_rate", "30/1")))
        elif s.get("codec_type") == "audio":
            info["audio"] = True
    return info
