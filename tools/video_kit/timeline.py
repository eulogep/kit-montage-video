"""Timeline non destructive : pistes de plans (source + entrée + sortie), en images exactes.

- Les temps sont des nombres d'images à la cadence de la timeline (fractions exactes : 30000/1001 reste exact).
- Exports : OpenTimelineIO (JSON natif, sans dépendance), EDL CMX 3600, FCPXML 1.8. Le rendu ffmpeg (« conform »)
  sert de preuve : la vidéo produite doit avoir exactement la durée et les coupes de la timeline.
- Prise en charge avancée : timecodes non nuls, drop-frame, multi-pistes audio (A1/A2…), résolutions mixtes,
  transitions (fondu enchaîné), vitesse variable, chemins avec espaces/Unicode/Windows, relocalisation.
- Les médias ne sont jamais modifiés : la timeline ne fait que les référencer.
"""
from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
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


def path_to_file_uri(path_str: str) -> str:
    """Convertit un chemin POSIX ou Windows (`C:\\...`, UNC `\\\\srv\\share\\...`) en URI `file://` valide."""
    s = str(path_str)
    if re.match(r"^[A-Za-z]:[\\/]", s):
        norm = s.replace("\\", "/")
        return "file:///" + quote(norm, safe="/:")
    if s.startswith("\\\\"):
        parts = s.lstrip("\\").replace("\\", "/")
        srv, _, rest = parts.partition("/")
        return f"file://{srv}/{quote(rest, safe='/')}"
    return Path(s).expanduser().resolve().as_uri()


def uri_to_path(uri_or_path: str, os_name: Optional[str] = None) -> str:
    """Convertit une URI `file://` (POSIX, Windows `file:///C:/...` ou UNC `file://srv/...`) en chemin local."""
    target_os = os_name or os.name
    u = urlparse(uri_or_path)
    if u.scheme != "file":
        return uri_or_path
    p = unquote(u.path or "")
    if u.netloc and u.netloc.lower() != "localhost":
        if target_os == "nt":
            return "\\\\" + u.netloc + p.replace("/", "\\")
        return "//" + u.netloc + p
    if re.match(r"^/[A-Za-z]:/", p):
        win = p[1:]
        return win.replace("/", "\\") if target_os == "nt" else win
    return p


class Clip:
    """Un plan : `media` (chemin absolu), de `src_in` à `src_out` exclu, en images de la timeline."""

    def __init__(
        self,
        media: str,
        src_in: int,
        src_out: int,
        name: Optional[str] = None,
        has_audio: bool = True,
        has_video: bool = True,
        media_tc_start: int = 0,
        speed: float = 1.0,
        transition_in: Optional[Dict[str, Any]] = None,
        media_width: Optional[int] = None,
        media_height: Optional[int] = None,
    ):
        if src_out <= src_in or src_in < 0:
            raise ValueError(f"plan invalide : {src_in} → {src_out}")
        if float(speed) <= 0:
            raise ValueError(f"vitesse invalide : {speed}")
        self.media = str(media)
        self.src_in, self.src_out = int(src_in), int(src_out)
        self.name = name or Path(media.replace("\\", "/")).stem
        self.has_audio, self.has_video = bool(has_audio), bool(has_video)
        self.media_tc_start = int(media_tc_start)
        self.speed = float(speed)
        if transition_in:
            tr = dict(transition_in)
            if "frames" not in tr and "duration_frames" in tr:
                tr["frames"] = int(tr["duration_frames"])
            self.transition_in: Optional[Dict[str, Any]] = tr
        else:
            self.transition_in = None
        self.media_width = int(media_width) if media_width else None
        self.media_height = int(media_height) if media_height else None

    @property
    def frames(self) -> int:
        if abs(self.speed - 1.0) > 1e-4:
            return max(1, int(round((self.src_out - self.src_in) / self.speed)))
        return self.src_out - self.src_in

    @property
    def source_frames(self) -> int:
        return self.src_out - self.src_in

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "media": self.media,
            "in": self.src_in,
            "out": self.src_out,
            "name": self.name,
            "audio": self.has_audio,
            "video": self.has_video,
        }
        if self.media_tc_start:
            d["media_tc_start"] = self.media_tc_start
        if abs(self.speed - 1.0) > 1e-4:
            d["speed"] = self.speed
        if self.transition_in:
            d["transition_in"] = self.transition_in
        if self.media_width and self.media_height:
            d["media_width"] = self.media_width
            d["media_height"] = self.media_height
        return d


class Timeline:
    def __init__(
        self,
        name: str,
        rate: Any,
        width: int = 1920,
        height: int = 1080,
        clips: Optional[List[Clip]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        start_tc_frames: int = 0,
        drop_frame: bool = False,
        audio_tracks: Optional[List[List[Clip]]] = None,
    ):
        self.name = name
        self.rate = parse_rate(rate)
        self.width, self.height = int(width), int(height)
        self.clips: List[Clip] = clips or []
        self.metadata = metadata or {}
        self.start_tc_frames = int(start_tc_frames)
        self.drop_frame = bool(drop_frame)
        self.audio_tracks: List[List[Clip]] = list(audio_tracks or [])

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

    def relocate_media(self, search_dirs: Sequence[Path], mapping: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Relocalise les médias manquants par table explicite ou recherche par nom de fichier dans `search_dirs`."""
        mapping = mapping or {}
        index: Dict[str, Path] = {}
        for d in search_dirs:
            dp = Path(d).expanduser()
            if dp.is_dir():
                for p in dp.rglob("*"):
                    if p.is_file() and p.name not in index:
                        index[p.name] = p.resolve()
        relocated: List[Dict[str, str]] = []
        missing: List[str] = []
        all_clips = list(self.clips) + [c for tr in self.audio_tracks for c in tr]
        for c in all_clips:
            cur = Path(c.media)
            if cur.is_file():
                continue
            target = mapping.get(c.media) or mapping.get(cur.name)
            if target and Path(target).is_file():
                resolved = str(Path(target).expanduser().resolve())
                relocated.append({"avant": c.media, "apres": resolved})
                c.media = resolved
            elif cur.name in index:
                resolved = str(index[cur.name])
                relocated.append({"avant": c.media, "apres": resolved})
                c.media = resolved
            else:
                missing.append(c.media)
        return {"relocalises": relocated, "manquants": sorted(set(missing)), "ok": not missing}

    # ------------------------------------------------------------------ format natif
    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "schema": SCHEMA,
            "name": self.name,
            "rate": f"{self.rate.numerator}/{self.rate.denominator}",
            "width": self.width,
            "height": self.height,
            "clips": [c.to_dict() for c in self.clips],
            "metadata": self.metadata,
        }
        if self.start_tc_frames:
            d["start_tc_frames"] = self.start_tc_frames
        if self.drop_frame:
            d["drop_frame"] = True
        if self.audio_tracks:
            d["audio_tracks"] = [[c.to_dict() for c in tr] for tr in self.audio_tracks]
        return d

    @classmethod
    def _clip_from_dict(cls, c: Dict[str, Any]) -> Clip:
        return Clip(
            c["media"], c["in"], c["out"], c.get("name"),
            c.get("audio", True), c.get("video", True),
            media_tc_start=c.get("media_tc_start", 0),
            speed=c.get("speed", 1.0),
            transition_in=c.get("transition_in"),
            media_width=c.get("media_width"),
            media_height=c.get("media_height"),
        )

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Timeline":
        if d.get("schema") != SCHEMA:
            raise ValueError(f"format de timeline inconnu : {d.get('schema')}")
        tl = cls(
            d["name"], d["rate"], d["width"], d["height"],
            metadata=d.get("metadata", {}),
            start_tc_frames=d.get("start_tc_frames", 0),
            drop_frame=d.get("drop_frame", False),
            audio_tracks=[[cls._clip_from_dict(c) for c in tr] for tr in (d.get("audio_tracks") or [])],
        )
        tl.clips = [cls._clip_from_dict(c) for c in d["clips"]]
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

    def _otio_clip(self, c: Clip, media_durations: Dict[str, float]) -> Dict[str, Any]:
        dur = media_durations.get(c.media)
        avail = self._range(c.media_tc_start, self.frames(dur)) if dur else None
        effects = []
        if abs(c.speed - 1.0) > 1e-4:
            effects.append({
                "OTIO_SCHEMA": "LinearTimeWarp.1",
                "metadata": {},
                "name": "speed",
                "effect_name": "LinearTimeWarp",
                "time_scalar": float(c.speed),
            })
        return {
            "OTIO_SCHEMA": "Clip.2",
            "metadata": {},
            "name": c.name,
            "source_range": self._range(c.src_in, c.source_frames),
            "effects": effects,
            "markers": [],
            "enabled": True,
            "media_references": {
                "DEFAULT_MEDIA": {
                    "OTIO_SCHEMA": "ExternalReference.1",
                    "metadata": {},
                    "name": Path(c.media.replace("\\", "/")).name,
                    "available_range": avail,
                    "available_image_bounds": None,
                    "target_url": path_to_file_uri(c.media),
                }
            },
            "active_media_reference_key": "DEFAULT_MEDIA",
        }

    def to_otio(self, media_durations: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
        """`media_durations` (secondes par média) remplit available_range, attendu par certains adaptateurs."""
        media_durations = media_durations or {}

        def track(kind: str, track_name: str, clip_list: Sequence[Clip]) -> Dict[str, Any]:
            children = []
            for c in clip_list:
                if (kind == "Video" and not c.has_video) or (kind == "Audio" and not c.has_audio):
                    children.append({"OTIO_SCHEMA": "Gap.1", "metadata": {}, "name": "", "effects": [],
                                     "markers": [], "enabled": True, "source_range": self._range(0, c.frames)})
                    continue
                if kind == "Video" and c.transition_in:
                    tr_f = max(1, int(c.transition_in.get("frames", 12)))
                    half = tr_f // 2
                    children.append({
                        "OTIO_SCHEMA": "Transition.1",
                        "metadata": {},
                        "name": c.transition_in.get("type", "SMPTE_Dissolve"),
                        "transition_type": "SMPTE_Dissolve",
                        "in_offset": self._rt(half),
                        "out_offset": self._rt(tr_f - half),
                    })
                children.append(self._otio_clip(c, media_durations))
            return {"OTIO_SCHEMA": "Track.1", "metadata": {}, "name": track_name,
                    "source_range": None, "effects": [], "markers": [], "enabled": True, "children": children,
                    "kind": kind}

        tracks = [track("Video", "V1", self.clips), track("Audio", "A1", self.clips)]
        for idx, extra_tr in enumerate(self.audio_tracks, 2):
            tracks.append(track("Audio", f"A{idx}", extra_tr))

        return {
            "OTIO_SCHEMA": "Timeline.1",
            "metadata": {"video-kit": {"exporte_le": now_iso(), **self.metadata}},
            "name": self.name,
            "global_start_time": self._rt(self.start_tc_frames) if self.start_tc_frames else None,
            "tracks": {
                "OTIO_SCHEMA": "Stack.1", "metadata": {}, "name": "tracks",
                "source_range": None, "effects": [], "markers": [], "enabled": True,
                "children": tracks,
            },
        }

    @classmethod
    def from_otio(cls, data: Dict[str, Any], width: int = 1920, height: int = 1080) -> "Timeline":
        """Relit une timeline OTIO (y compris URIs Windows `file:///C:/...`, transitions, vitesses)."""
        if data.get("OTIO_SCHEMA", "").split(".")[0] != "Timeline":
            raise ValueError("ce fichier n'est pas une timeline OTIO")
        v_tracks = [t for t in data["tracks"]["children"] if t.get("kind") == "Video"]
        a_tracks = [t for t in data["tracks"]["children"] if t.get("kind") == "Audio"]
        if not v_tracks:
            raise ValueError("aucune piste vidéo")
        a1_children = list(a_tracks[0].get("children") or []) if a_tracks else []
        rate = None
        clips: List[Clip] = []
        pending_transition: Optional[Dict[str, Any]] = None
        clip_pos = 0
        for item in v_tracks[0]["children"]:
            schema = item["OTIO_SCHEMA"].split(".")[0]
            if schema == "Transition":
                in_f = round((item.get("in_offset") or {}).get("value", 6))
                out_f = round((item.get("out_offset") or {}).get("value", 6))
                pending_transition = {"type": item.get("transition_type", "SMPTE_Dissolve"), "frames": in_f + out_f}
                continue
            sr = item.get("source_range")
            if schema == "Gap":
                # Piste V1 muette à cet emplacement ; s'il existe un clip audio en A1, le préserver
                if clip_pos < len(a1_children) and a1_children[clip_pos].get("OTIO_SCHEMA", "").startswith("Clip"):
                    ac = a1_children[clip_pos]
                    asr = ac.get("source_range")
                    if asr:
                        r = parse_rate(asr["duration"]["rate"])
                        rate = rate or r
                        refs = ac.get("media_references") or {"DEFAULT_MEDIA": ac.get("media_reference")}
                        ref = refs[ac.get("active_media_reference_key", "DEFAULT_MEDIA")]
                        a_start = round(asr["start_time"]["value"])
                        a_dur = round(asr["duration"]["value"])
                        clips.append(Clip(uri_to_path(ref["target_url"]), a_start, a_start + a_dur, ac.get("name"),
                                          has_audio=True, has_video=False))
                clip_pos += 1
                pending_transition = None
                continue
            if schema != "Clip" or not sr:
                raise ValueError(f"élément non pris en charge dans la piste : {item['OTIO_SCHEMA']}")
            r = parse_rate(sr["duration"]["rate"])
            rate = rate or r
            if r != rate:
                raise ValueError("cadences mélangées dans la piste")
            refs = item.get("media_references") or {"DEFAULT_MEDIA": item.get("media_reference")}
            ref = refs[item.get("active_media_reference_key", "DEFAULT_MEDIA")]
            media = uri_to_path(ref["target_url"])
            start, dur = round(sr["start_time"]["value"]), round(sr["duration"]["value"])
            has_audio = True
            if clip_pos < len(a1_children) and a1_children[clip_pos].get("OTIO_SCHEMA", "").startswith("Gap"):
                has_audio = False
            speed = 1.0
            for eff in item.get("effects") or []:
                if eff.get("effect_name") == "LinearTimeWarp" and eff.get("time_scalar"):
                    speed = float(eff["time_scalar"])
            clips.append(Clip(media, start, start + dur, item.get("name"),
                              has_audio=has_audio, has_video=True, speed=speed, transition_in=pending_transition))
            pending_transition = None
            clip_pos += 1

        extra_audio: List[List[Clip]] = []
        for tr in a_tracks[1:]:
            tr_clips: List[Clip] = []
            for item in tr.get("children") or []:
                if not item.get("OTIO_SCHEMA", "").startswith("Clip"):
                    continue
                sr = item.get("source_range")
                if not sr:
                    continue
                refs = item.get("media_references") or {"DEFAULT_MEDIA": item.get("media_reference")}
                ref = refs[item.get("active_media_reference_key", "DEFAULT_MEDIA")]
                start, dur = round(sr["start_time"]["value"]), round(sr["duration"]["value"])
                tr_clips.append(Clip(uri_to_path(ref["target_url"]), start, start + dur, item.get("name"),
                                     has_audio=True, has_video=False))
            if tr_clips:
                extra_audio.append(tr_clips)

        gs = data.get("global_start_time")
        start_tc = round(gs["value"]) if isinstance(gs, dict) and gs.get("value") is not None else 0
        return cls(data.get("name", "timeline"), rate or 30, width, height, clips,
                   start_tc_frames=start_tc, audio_tracks=extra_audio)

    # ------------------------------------------------------------------ EDL CMX 3600
    def _tc(self, frames: int) -> str:
        fps = max(1, int(round(float(self.rate))))
        sep = ";" if self.drop_frame else ":"
        f = frames % fps
        s = frames // fps
        return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}{sep}{f:02d}"

    def to_edl(self) -> str:
        lines = [f"TITLE: {self.name[:70]}", f"FCM: {'DROP FRAME' if self.drop_frame else 'NON-DROP FRAME'}", ""]
        rec = self.start_tc_frames
        for i, c in enumerate(self.clips, 1):
            reel = "".join(ch for ch in Path(c.media.replace("\\", "/")).name if ch.isascii() and ch.isalnum())[:8] or "AX"
            chan = "B" if c.has_audio and c.has_video else ("V" if c.has_video else "A")
            src_a = c.media_tc_start + c.src_in
            src_b = c.media_tc_start + c.src_out
            tr_kind = f"D    {int(c.transition_in.get('frames', 12)):03d}" if c.transition_in else "C       "
            lines.append(f"{i:03d}  {reel:<8} {chan:<5} {tr_kind} {self._tc(src_a)} {self._tc(src_b)} "
                         f"{self._tc(rec)} {self._tc(rec + c.frames)}")
            if abs(c.speed - 1.0) > 1e-4:
                lines.append(f"M2   {reel:<8} {round(float(self.rate) * c.speed, 1):06.1f}  {self._tc(src_a)}")
            clip_name = Path(c.media.replace("\\", "/")).name
            lines.append(f"* FROM CLIP NAME: {clip_name}")
            lines.append(f"* FROM CLIP: {path_to_file_uri(c.media)}")
            lines.append("")
            rec += c.frames
        return "\n".join(lines)

    # ------------------------------------------------------------------ FCPXML 1.8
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
        fmt_ids: Dict[Tuple[int, int], str] = {(self.width, self.height): "r0"}
        assets: Dict[str, str] = {}
        asset_fmt: Dict[str, str] = {}

        def _reg_asset(c: Clip, clip_pool: Sequence[Clip]) -> str:
            if c.media in assets:
                return assets[c.media]
            fmt_id = "r0"
            if c.media_width and c.media_height:
                key = (c.media_width, c.media_height)
                if key not in fmt_ids:
                    fmt_id = f"rf{len(fmt_ids)}"
                    fmt_ids[key] = fmt_id
                    ET.SubElement(res, "format", id=fmt_id, width=str(c.media_width), height=str(c.media_height),
                                  frameDuration=f"{fd.numerator}/{fd.denominator}s",
                                  name=f"vk-{c.media_width}x{c.media_height}")
                else:
                    fmt_id = fmt_ids[key]
            aid = f"r{len(assets) + 1}"
            assets[c.media] = aid
            asset_fmt[c.media] = fmt_id
            dur = media_durations.get(c.media)
            dur_frames = max(self.frames(dur) if dur else 0,
                             max((x.src_out for x in clip_pool if x.media == c.media), default=c.src_out))
            tc_start = self._ft(c.media_tc_start) if c.media_tc_start else "0s"
            ET.SubElement(res, "asset", id=aid, name=Path(c.media.replace("\\", "/")).stem,
                          start=tc_start, duration=self._ft(dur_frames),
                          hasVideo="1" if c.has_video else "0", hasAudio="1" if c.has_audio else "0",
                          format=fmt_id, src=path_to_file_uri(c.media))
            return aid

        all_clips = list(self.clips) + [c for tr in self.audio_tracks for c in tr]
        for c in all_clips:
            _reg_asset(c, all_clips)

        lib = ET.SubElement(root, "library")
        ev = ET.SubElement(lib, "event", name="video-kit")
        pr = ET.SubElement(ev, "project", name=self.name)
        tc_fmt = "DF" if self.drop_frame else "NDF"
        seq = ET.SubElement(pr, "sequence", format="r0", duration=self._ft(self.duration_frames),
                            tcStart=self._ft(self.start_tc_frames), tcFormat=tc_fmt)
        spine = ET.SubElement(seq, "spine")
        for idx, (c, rec) in enumerate(zip(self.clips, self.record_starts())):
            if c.transition_in:
                tr_f = max(1, int(c.transition_in.get("frames", 12)))
                ET.SubElement(spine, "transition", name="Cross Dissolve",
                              offset=self._ft(self.start_tc_frames + rec), duration=self._ft(tr_f))
            ac = ET.SubElement(spine, "asset-clip", ref=assets[c.media], name=c.name,
                               offset=self._ft(self.start_tc_frames + rec),
                               start=self._ft(c.media_tc_start + c.src_in),
                               duration=self._ft(c.frames),
                               format=asset_fmt[c.media], tcFormat=tc_fmt)
            if abs(c.speed - 1.0) > 1e-4:
                tm = ET.SubElement(ac, "timeMap")
                ET.SubElement(tm, "timept", time="0s", value=self._ft(c.media_tc_start + c.src_in), interp="linear")
                ET.SubElement(tm, "timept", time=self._ft(c.frames), value=self._ft(c.media_tc_start + c.src_out), interp="linear")
            if idx == 0 and self.audio_tracks:
                for lane_idx, extra_tr in enumerate(self.audio_tracks, 1):
                    lane_off = 0
                    for ac_extra in extra_tr:
                        ET.SubElement(ac, "asset-clip", ref=assets[ac_extra.media], name=ac_extra.name,
                                      lane=f"-{lane_idx}", offset=self._ft(lane_off),
                                      start=self._ft(ac_extra.media_tc_start + ac_extra.src_in),
                                      duration=self._ft(ac_extra.frames))
                        lane_off += ac_extra.frames
        ET.indent(root) if hasattr(ET, "indent") else None
        return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(root, encoding="unicode") + "\n"

    # ------------------------------------------------------------------ relecteurs EDL & FCPXML + export MLT
    @classmethod
    def from_edl(cls, edl_text: str, rate: Any = 30, width: int = 1920, height: int = 1080) -> "Timeline":
        """Relit une EDL CMX 3600 générée par le kit (y compris DROP FRAME, transitions D, vitesses M2, URI)."""
        r = parse_rate(rate)
        fps = max(1, int(round(float(r))))

        def _parse_tc(tc: str) -> int:
            hh, mm, ss, ff = [int(x) for x in tc.replace(";", ":").split(":")]
            return ((hh * 3600) + (mm * 60) + ss) * fps + ff

        title = "timeline"
        drop_frame = False
        events: List[Dict[str, Any]] = []
        for raw in edl_text.splitlines():
            line = raw.strip()
            if line.startswith("TITLE:"):
                title = line[6:].strip() or title
            elif line.startswith("FCM:"):
                drop_frame = "DROP FRAME" in line and "NON-DROP" not in line
            else:
                m = re.match(
                    r"^(\d{3})\s+(\S+)\s+(\S+)\s+([CD](?:\s+\d{3})?)\s+"
                    r"(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+"
                    r"(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+(\d{2}:\d{2}:\d{2}[:;]\d{2})$",
                    line,
                )
                if m:
                    tr_raw = m.group(4).strip()
                    tr = None
                    if tr_raw.startswith("D"):
                        tr = {"type": "SMPTE_Dissolve", "frames": int(tr_raw.split()[-1])}
                    events.append({
                        "reel": m.group(2),
                        "chan": m.group(3),
                        "transition": tr,
                        "src_in": _parse_tc(m.group(5)),
                        "src_out": _parse_tc(m.group(6)),
                        "rec_in": _parse_tc(m.group(7)),
                        "rec_out": _parse_tc(m.group(8)),
                        "speed": 1.0,
                        "media": m.group(2),
                        "name": m.group(2),
                    })
                elif events and line.startswith("M2"):
                    toks = line.split()
                    if len(toks) >= 3:
                        try:
                            events[-1]["speed"] = max(0.01, float(toks[2]) / float(r))
                        except ValueError:
                            pass
                elif events and line.startswith("* FROM CLIP NAME:"):
                    events[-1]["name"] = line.split(":", 1)[1].strip()
                elif events and line.startswith("* FROM CLIP:"):
                    events[-1]["media"] = uri_to_path(line.split(":", 1)[1].strip())

        if not events:
            raise ValueError("aucun évènement lisible dans l'EDL")
        start_tc = events[0]["rec_in"]
        clips: List[Clip] = []
        for ev in events:
            ch = ev["chan"]
            clips.append(Clip(
                ev["media"], ev["src_in"], ev["src_out"], name=ev["name"],
                has_audio=("B" in ch or "A" in ch), has_video=("B" in ch or "V" in ch),
                speed=ev["speed"], transition_in=ev["transition"],
            ))
        return cls(title, r, width, height, clips, start_tc_frames=start_tc, drop_frame=drop_frame)

    @classmethod
    def from_fcpxml(cls, xml_text: str) -> "Timeline":
        """Relit un FCPXML 1.8 en Python pur (`HTMLParser`, indépendant de `pyexpat`)."""
        class _FcpxmlReader(HTMLParser):
            def __init__(self) -> None:
                super().__init__(convert_charrefs=True)
                self.formats: Dict[str, Dict[str, str]] = {}
                self.assets: Dict[str, Dict[str, str]] = {}
                self.seq: Dict[str, str] = {}
                self.project_name = "timeline"
                self.main_items: List[Dict[str, Any]] = []
                self.lane_clips: Dict[str, List[Dict[str, Any]]] = {}
                self._cur_main: Optional[Dict[str, Any]] = None
                self._depth = 0
                self._clip_depth = -1

            def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
                self._depth += 1
                a = {k.lower(): (v or "") for k, v in attrs}
                if tag == "format" and a.get("id"):
                    self.formats[a["id"]] = a
                elif tag == "asset" and a.get("id"):
                    self.assets[a["id"]] = a
                elif tag == "project" and a.get("name"):
                    self.project_name = a["name"]
                elif tag == "sequence":
                    self.seq = a
                elif tag == "transition":
                    self.main_items.append({"tag": "transition", "attrs": a})
                elif tag == "asset-clip":
                    item = {"tag": "asset-clip", "attrs": a, "timepts": []}
                    lane = a.get("lane")
                    if lane:
                        self.lane_clips.setdefault(lane, []).append(item)
                    else:
                        self.main_items.append(item)
                        self._cur_main = item
                        self._clip_depth = self._depth
                elif tag == "timept" and self._cur_main is not None:
                    self._cur_main["timepts"].append(a)

            def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
                self.handle_starttag(tag, attrs)
                self.handle_endtag(tag)

            def handle_endtag(self, tag: str) -> None:
                if self._depth == self._clip_depth:
                    self._cur_main = None
                    self._clip_depth = -1
                self._depth = max(0, self._depth - 1)

        rd = _FcpxmlReader()
        rd.feed(xml_text)
        rd.close()
        if not rd.seq or not rd.formats:
            raise ValueError("FCPXML invalide : <sequence> ou <format> manquant")

        fmt0 = rd.formats.get(rd.seq.get("format", "r0")) or next(iter(rd.formats.values()))
        fd_str = (fmt0.get("frameduration") or "1/30s").rstrip("s")
        rate = parse_rate(1) / parse_rate(fd_str)
        width = int(fmt0.get("width") or 1920)
        height = int(fmt0.get("height") or 1080)

        def _to_frames(val: str) -> int:
            s = (val or "0s").rstrip("s")
            frac = parse_rate(s) if "/" in s else Fraction(float(s)).limit_denominator(100000)
            return int(round(frac * rate))

        def _build_clip(attrs: Dict[str, str], timepts: Sequence[Dict[str, str]], tr_in: Optional[Dict[str, Any]]) -> Clip:
            ref = rd.assets.get(attrs.get("ref", ""))
            if not ref:
                raise ValueError(f"asset manquant : {attrs.get('ref')}")
            media = uri_to_path(ref.get("src", ""))
            tc_start = _to_frames(ref.get("start", "0s"))
            start_f = max(0, _to_frames(attrs.get("start", "0s")) - tc_start)
            dur_f = max(1, _to_frames(attrs.get("duration", "1s")))
            speed = 1.0
            if len(timepts) >= 2:
                t0 = _to_frames(timepts[0].get("time", "0s"))
                t1 = _to_frames(timepts[-1].get("time", "1s"))
                v0 = _to_frames(timepts[0].get("value", "0s"))
                v1 = _to_frames(timepts[-1].get("value", "1s"))
                if t1 > t0 and v1 > v0:
                    speed = (v1 - v0) / float(t1 - t0)
            src_frames = max(1, int(round(dur_f * speed)))
            af = rd.formats.get(attrs.get("format") or ref.get("format") or "", {})
            mw = int(af["width"]) if af.get("width") else None
            mh = int(af["height"]) if af.get("height") else None
            return Clip(
                media, start_f, start_f + src_frames,
                name=attrs.get("name") or ref.get("name"),
                has_audio=(ref.get("hasaudio", "1") == "1"),
                has_video=(ref.get("hasvideo", "1") == "1"),
                media_tc_start=tc_start, speed=speed, transition_in=tr_in,
                media_width=mw, media_height=mh,
            )

        clips: List[Clip] = []
        pending_tr: Optional[Dict[str, Any]] = None
        for item in rd.main_items:
            if item["tag"] == "transition":
                pending_tr = {"type": "SMPTE_Dissolve", "frames": max(1, _to_frames(item["attrs"].get("duration", "12/30s")))}
                continue
            clips.append(_build_clip(item["attrs"], item["timepts"], pending_tr))
            pending_tr = None

        extra_audio: List[List[Clip]] = []
        for lane in sorted(rd.lane_clips):
            extra_audio.append([_build_clip(it["attrs"], it["timepts"], None) for it in rd.lane_clips[lane]])

        start_tc = _to_frames(rd.seq.get("tcstart", "0s"))
        drop_df = rd.seq.get("tcformat", "NDF").upper() == "DF"
        return cls(rd.project_name, rate, width, height, clips, start_tc_frames=start_tc, drop_frame=drop_df, audio_tracks=extra_audio)

    def to_mlt(self, media_durations: Optional[Dict[str, float]] = None) -> str:
        """Exporte la timeline au format XML MLT 7.0 (compatible Kdenlive / Shotcut / melt)."""
        media_durations = media_durations or {}
        root = ET.Element("mlt", LC_NUMERIC="C", version="7.0.0", title=self.name)
        ET.SubElement(
            root, "profile",
            description="video-kit",
            width=str(self.width), height=str(self.height),
            progressive="1", sample_aspect_num="1", sample_aspect_den="1",
            display_aspect_num=str(self.width), display_aspect_den=str(self.height),
            frame_rate_num=str(self.rate.numerator), frame_rate_den=str(self.rate.denominator),
        )
        all_clips = list(self.clips) + [c for tr in self.audio_tracks for c in tr]
        producers: Dict[str, str] = {}
        for c in all_clips:
            if c.media in producers:
                continue
            pid = f"producer{len(producers)}"
            producers[c.media] = pid
            pr = ET.SubElement(root, "producer", id=pid)
            ET.SubElement(pr, "property", name="resource").text = c.media
            dur_s = media_durations.get(c.media)
            if dur_s:
                ET.SubElement(pr, "property", name="length").text = str(max(1, self.frames(dur_s)))

        pl_v1 = ET.SubElement(root, "playlist", id="playlist_v1")
        for c in self.clips:
            ET.SubElement(pl_v1, "entry", producer=producers[c.media],
                          **{"in": str(c.src_in), "out": str(max(c.src_in, c.src_out - 1))})

        track_ids = ["playlist_v1"]
        for idx, extra_tr in enumerate(self.audio_tracks, 2):
            pid = f"playlist_a{idx}"
            pl = ET.SubElement(root, "playlist", id=pid)
            for c in extra_tr:
                ET.SubElement(pl, "entry", producer=producers[c.media],
                              **{"in": str(c.src_in), "out": str(max(c.src_in, c.src_out - 1))})
            track_ids.append(pid)

        tractor = ET.SubElement(root, "tractor", id="tractor0")
        for tid in track_ids:
            ET.SubElement(tractor, "track", producer=tid)
        ET.indent(root) if hasattr(ET, "indent") else None
        return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"

    # ------------------------------------------------------------------ rendu (conform)
    @staticmethod
    def _atempo_chain(speed: float) -> str:
        """Chaîne de filtres FFmpeg `atempo` valides [0.5, 2.0] pour toute vitesse > 0."""
        s = float(speed)
        if abs(s - 1.0) <= 1e-4:
            return ""
        factors: List[float] = []
        while s > 2.0:
            factors.append(2.0)
            s /= 2.0
        while s < 0.5:
            factors.append(0.5)
            s /= 0.5
        factors.append(s)
        return "".join(f",atempo={f:.4f}" for f in factors)

    def render(self, out: Path, crf: int = 18, preset: str = "medium", timeout: int = 7200) -> Tuple[int, str]:
        """Rend la timeline : chaque plan est découpé à l'image près, mis au format de la timeline, puis concaténé.
        Prend en charge les vitesses > 2x / < 0.5x et les pistes audio additionnelles (`self.audio_tracks`).
        Sortie H.264 + AAC 48 kHz. Les sources ne sont jamais modifiées."""
        if not self.clips:
            raise ValueError("timeline vide")
        if not trusted_which("ffmpeg"):
            raise FileNotFoundError("ffmpeg introuvable")
        all_media = list(self.clips) + [c for tr in self.audio_tracks for c in tr]
        inputs: List[str] = []
        idx: Dict[str, int] = {}
        for c in all_media:
            if c.media not in idx:
                idx[c.media] = len(idx)
                inputs += ["-i", c.media]
        rate = f"{self.rate.numerator}/{self.rate.denominator}"
        parts, labels = [], []
        for n, c in enumerate(self.clips):
            i = idx[c.media]
            a, b = self.seconds(c.src_in), self.seconds(c.src_out)
            dur = float(b - a) / c.speed
            pts_expr = f"(PTS-STARTPTS)/{c.speed:.6f}" if abs(c.speed - 1.0) > 1e-4 else "PTS-STARTPTS"
            if c.has_video:
                parts.append(f"[{i}:v]trim=start={float(a):.6f}:end={float(b):.6f},setpts={pts_expr},fps={rate},"
                             f"scale={self.width}:{self.height}:force_original_aspect_ratio=decrease,"
                             f"pad={self.width}:{self.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
                             f"trim=end_frame={c.frames}[v{n}]")
            else:
                parts.append(f"color=c=black:s={self.width}x{self.height}:r={rate},format=yuv420p,"
                             f"trim=end_frame={c.frames}[v{n}]")
            if c.has_audio:
                atempo = self._atempo_chain(c.speed)
                parts.append(f"[{i}:a]atrim=start={float(a):.6f}:end={float(b):.6f},asetpts=PTS-STARTPTS{atempo},"
                             f"aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={dur:.6f},"
                             f"atrim=end={dur:.6f}[a{n}]")
            else:
                parts.append(f"anullsrc=r=48000:cl=stereo,atrim=end={dur:.6f}[a{n}]")
            labels.append(f"[v{n}][a{n}]")
        main_a_label = "[a]" if not self.audio_tracks else "[amain]"
        parts.append("".join(labels) + f"concat=n={len(self.clips)}:v=1:a=1[v]{main_a_label}")

        if self.audio_tracks:
            tot_dur = float(self.seconds(self.duration_frames))
            mix_labels = ["[amain]"]
            for t_idx, tr in enumerate(self.audio_tracks, 1):
                if not tr:
                    continue
                t_segs = []
                for c_idx, ac in enumerate(tr):
                    mi = idx[ac.media]
                    aa, ab = self.seconds(ac.src_in), self.seconds(ac.src_out)
                    adur = float(ab - aa) / ac.speed
                    atempo = self._atempo_chain(ac.speed)
                    lbl = f"[xa{t_idx}_{c_idx}]"
                    parts.append(f"[{mi}:a]atrim=start={float(aa):.6f}:end={float(ab):.6f},asetpts=PTS-STARTPTS{atempo},"
                                 f"aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={adur:.6f},"
                                 f"atrim=end={adur:.6f}{lbl}")
                    t_segs.append(lbl)
                tr_out = f"[ax{t_idx}]"
                parts.append("".join(t_segs) + f"concat=n={len(t_segs)}:v=0:a=1,apad=whole_dur={tot_dur:.6f},atrim=end={tot_dur:.6f}{tr_out}")
                mix_labels.append(tr_out)
            if len(mix_labels) > 1:
                parts.append("".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0[a]")
            else:
                parts.append("[amain]acopy[a]")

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
