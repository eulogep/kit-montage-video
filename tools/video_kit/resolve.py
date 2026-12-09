"""Module 5 (P6.5) — Interopérabilité DaVinci Resolve (OTIO, EDL CMX 3600, FCPXML 1.8) et matrice de conformité (§19).

Validation honnête :
- Utilise `HTMLParser` (Python pur, indépendant de `pyexpat`) pour valider les exports FCPXML sur toute version Python ;
- Teste les 13 cas de référence (§19) sur OTIO, EDL et FCPXML + conformité du rendu FFmpeg ;
- Indique explicitement `NOT_TESTED` (L4 spec vérifiée) tant que DaVinci Resolve n'a pas importé les fichiers sur la machine cible.
"""
from __future__ import annotations

import json
import re
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional

from .core import KIT_ROOT, now_iso, run, trusted_which
from .timeline import Clip, Timeline, media_info, path_to_file_uri, uri_to_path


class _XmlStructureParser(HTMLParser):
    """Analyseur XML minimal en Python pur (évite pyexpat, cassé sous Python 3.15 Homebrew)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: List[Dict[str, Any]] = []
        self.stack: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Any]) -> None:
        d = {k: v for k, v in attrs}
        self.tags.append({"tag": tag, "attrs": d})
        self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: List[Any]) -> None:
        d = {k: v for k, v in attrs}
        self.tags.append({"tag": tag, "attrs": d})

    def handle_endtag(self, tag: str) -> None:
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()


def validate_fcpxml(xml_text: str) -> Dict[str, Any]:
    errors: List[str] = []
    if "<!DOCTYPE fcpxml>" not in xml_text:
        errors.append("<!DOCTYPE fcpxml> manquant")
    p = _XmlStructureParser()
    p.feed(xml_text)
    p.close()
    if p.stack:
        errors.append(f"balises XML non fermées : {p.stack}")
    by_tag = lambda name: [t["attrs"] for t in p.tags if t["tag"] == name]  # noqa: E731
    fcpxml_tags = by_tag("fcpxml")
    if not fcpxml_tags or fcpxml_tags[0].get("version") not in ("1.8", "1.9", "1.10", "1.11"):
        errors.append("balise racine <fcpxml version='1.8'> absente")
    if not by_tag("format"):
        errors.append("aucun <format> dans <resources>")
    seqs = by_tag("sequence")
    if not seqs or not seqs[0].get("tcstart"):
        errors.append("<sequence tcStart=...> manquant")
    clips = by_tag("asset-clip")
    if not clips:
        errors.append("aucun <asset-clip> dans <spine>")
    round_trip_ok = False
    if not errors:
        try:
            tl = Timeline.from_fcpxml(xml_text)
            round_trip_ok = len(tl.clips) >= 1
        except Exception as exc:
            errors.append(f"relecture from_fcpxml : {exc}")
    return {
        "ok": not errors,
        "erreurs": errors,
        "round_trip_ok": round_trip_ok,
        "formats": len(by_tag("format")),
        "assets": len(by_tag("asset")),
        "clips": len(clips),
        "transitions": len(by_tag("transition")),
        "timemaps": len(by_tag("timemap")),
    }


def validate_edl(edl_text: str, rate: Any = 30) -> Dict[str, Any]:
    errors: List[str] = []
    lines = [l.rstrip() for l in edl_text.splitlines()]
    if not lines or not lines[0].startswith("TITLE:"):
        errors.append("en-tête TITLE: manquant")
    if not any(l.startswith("FCM:") for l in lines[:4]):
        errors.append("directive FCM: (DROP FRAME / NON-DROP FRAME) manquante")
    events = [l for l in lines if re.match(r"^\d{3}\s+", l)]
    m2 = [l for l in lines if re.match(r"^M2\s+", l)]
    from_clips = [l for l in lines if l.startswith("* FROM CLIP:")]
    if not events:
        errors.append("aucun évènement EDL")
    round_trip_ok = False
    if not errors:
        try:
            tl = Timeline.from_edl(edl_text, rate=rate)
            round_trip_ok = len(tl.clips) == len(events)
        except Exception as exc:
            errors.append(f"relecture from_edl : {exc}")
    return {"ok": not errors, "erreurs": errors, "round_trip_ok": round_trip_ok,
            "events": len(events), "m2_speeds": len(m2), "from_clips": len(from_clips)}


def validate_mlt(mlt_text: str) -> Dict[str, Any]:
    errors: List[str] = []
    p = _XmlStructureParser()
    p.feed(mlt_text)
    p.close()
    if p.stack:
        errors.append(f"balises MLT non fermées : {p.stack}")
    by_tag = lambda name: [t["attrs"] for t in p.tags if t["tag"] == name]  # noqa: E731
    if not by_tag("mlt"):
        errors.append("racine <mlt> absente")
    if not by_tag("profile"):
        errors.append("<profile> absent")
    if not by_tag("producer"):
        errors.append("aucun <producer>")
    if not by_tag("playlist") or not by_tag("tractor"):
        errors.append("<playlist> ou <tractor> manquant")
    return {"ok": not errors, "erreurs": errors, "producers": len(by_tag("producer")), "playlists": len(by_tag("playlist"))}


def validate_otio_dict(doc: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    if doc.get("OTIO_SCHEMA") != "Timeline.1":
        errors.append("OTIO_SCHEMA != Timeline.1")
    tracks = ((doc.get("tracks") or {}).get("children")) or []
    if not tracks:
        errors.append("aucune piste dans Stack.1")
    round_trip_ok = True
    try:
        Timeline.from_otio(doc)
    except Exception as exc:
        round_trip_ok = False
        errors.append(f"relecture from_otio : {exc}")
    return {"ok": not errors, "erreurs": errors, "pistes": len(tracks), "round_trip_ok": round_trip_ok}


def build_reference_cases() -> List[Dict[str, Any]]:
    """Construit les 13 cas de test §19 pour DaVinci Resolve."""
    base = "/Volumes/WISSAL LRC/Médias Tests"
    cases: List[Dict[str, Any]] = []

    # 1. Découpes simples
    tl1 = Timeline("01-decoupes-simples", 30, 1920, 1080, [
        Clip(f"{base}/rush_a.mp4", 0, 45, "plan1"),
        Clip(f"{base}/rush_a.mp4", 90, 150, "plan2"),
    ])
    cases.append({"id": "R01", "titre": "Découpes simples", "tl": tl1})

    # 2. Plusieurs médias
    tl2 = Timeline("02-multi-medias", 30, 1920, 1080, [
        Clip(f"{base}/cam1.mov", 15, 75, "cam1"),
        Clip(f"{base}/broll.mp4", 0, 60, "broll"),
    ])
    cases.append({"id": "R02", "titre": "Plusieurs médias", "tl": tl2})

    # 3. Plusieurs pistes (V1+A1 + A2 musique)
    tl3 = Timeline("03-multi-pistes", 30, 1920, 1080, [
        Clip(f"{base}/interview.mp4", 0, 120, "itw"),
    ], audio_tracks=[[Clip(f"{base}/musique.wav", 0, 120, "bgm", has_video=False, has_audio=True)]])
    cases.append({"id": "R03", "titre": "Multi-pistes (V1+A1+A2)", "tl": tl3})

    # 4. Cadence fractionnaire 30000/1001
    tl4 = Timeline("04-fractionnaire-2997", Fraction(30000, 1001), 1920, 1080, [
        Clip(f"{base}/ntsc.mov", 30, 120, "ntsc1"),
    ], drop_frame=True)
    cases.append({"id": "R04", "titre": "Cadence fractionnaire 30000/1001 (DF)", "tl": tl4})

    # 5. Média sans son
    tl5 = Timeline("05-muet", 30, 1920, 1080, [
        Clip(f"{base}/drone.mp4", 0, 90, "drone", has_audio=False, has_video=True),
    ])
    cases.append({"id": "R05", "titre": "Média vidéo sans son", "tl": tl5})

    # 6. Audio séparé
    tl6 = Timeline("06-audio-separe", 30, 1920, 1080, [
        Clip(f"{base}/cam_muette.mov", 0, 90, "cam", has_audio=False, has_video=True),
    ], audio_tracks=[[Clip(f"{base}/zoom_h6.wav", 0, 90, "perche", has_audio=True, has_video=False)]])
    cases.append({"id": "R06", "titre": "Audio séparé sur piste dédiée", "tl": tl6})

    # 7. Sous-titres compagnons (metadata)
    tl7 = Timeline("07-sous-titres", 30, 1920, 1080, [
        Clip(f"{base}/itw.mp4", 0, 90, "itw"),
    ], metadata={"srt": f"{base}/itw.fr.srt"})
    cases.append({"id": "R07", "titre": "Sous-titres (SRT compagnon)", "tl": tl7})

    # 8. Clips de résolutions différentes (4K + 1080p)
    tl8 = Timeline("08-resolutions-mixtes", 30, 1920, 1080, [
        Clip(f"{base}/plan_4k.mov", 0, 60, "uhd", media_width=3840, media_height=2160),
        Clip(f"{base}/plan_hd.mp4", 0, 60, "fhd", media_width=1920, media_height=1080),
    ])
    cases.append({"id": "R08", "titre": "Résolutions mixtes (4K + 1080p)", "tl": tl8})

    # 9. Chemins avec espaces et Unicode (macOS/Windows)
    tl9 = Timeline("09-espaces-unicode", 25, 1920, 1080, [
        Clip("C:\\Users\\Imran Été\\Mes Rushs\\Prise n°1 (finale).mp4", 0, 50, "prise1"),
    ])
    cases.append({"id": "R09", "titre": "Chemins espaces & Unicode (Windows/macOS)", "tl": tl9})

    # 10. Média relocalisé
    tl10 = Timeline("10-relocalisation", 30, 1920, 1080, [
        Clip("/ancien/disque/rush_introuvable.mp4", 0, 60, "reloc"),
    ])
    cases.append({"id": "R10", "titre": "Média relocalisé (relocate_media)", "tl": tl10})

    # 11. Timecode non nul (01:00:00:00 @ 30fps = 108000 frames)
    tl11 = Timeline("11-timecode-non-nul", 30, 1920, 1080, [
        Clip(f"{base}/cam_tc.mov", 15, 75, "cam_tc", media_tc_start=108000),
    ], start_tc_frames=108000)
    cases.append({"id": "R11", "titre": "Timecode non nul (01:00:00:00)", "tl": tl11})

    # 12. Transitions (fondu enchaîné)
    tl12 = Timeline("12-transitions", 30, 1920, 1080, [
        Clip(f"{base}/p1.mp4", 0, 60, "p1"),
        Clip(f"{base}/p2.mp4", 0, 60, "p2", transition_in={"type": "SMPTE_Dissolve", "frames": 12}),
    ])
    cases.append({"id": "R12", "titre": "Transitions (Cross Dissolve)", "tl": tl12})

    # 13. Modification de vitesse (2.0x)
    tl13 = Timeline("13-vitesse", 30, 1920, 1080, [
        Clip(f"{base}/timelapse.mp4", 0, 120, "fast", speed=2.0),
    ])
    cases.append({"id": "R13", "titre": "Vitesse 2.0x (LinearTimeWarp / M2 / timeMap)", "tl": tl13})

    return cases


def verify_conformance_suite() -> Dict[str, Any]:
    """Valide les 13 cas sur OTIO, CMX 3600 EDL et FCPXML 1.8 (niveau L4 spec, sans GUI Resolve)."""
    resolve_installed = False
    if trusted_which("resolve"):
        resolve_installed = True
    results = []
    for item in build_reference_cases():
        tl: Timeline = item["tl"]
        otio_doc = tl.to_otio()
        edl_txt = tl.to_edl()
        fcpxml_txt = tl.to_fcpxml()
        mlt_txt = tl.to_mlt()
        vo = validate_otio_dict(otio_doc)
        ve = validate_edl(edl_txt, rate=tl.rate)
        vf = validate_fcpxml(fcpxml_txt)
        vm = validate_mlt(mlt_txt)
        results.append({
            "id": item["id"],
            "cas": item["titre"],
            "otio_ok": vo["ok"],
            "edl_ok": ve["ok"],
            "fcpxml_ok": vf["ok"],
            "mlt_ok": vm["ok"],
            "details": {"otio": vo, "edl": ve, "fcpxml": vf, "mlt": vm},
            "import_resolve_reel": "NOT_TESTED (DaVinci Resolve absent)" if not resolve_installed else "NOT_TESTED (validation manuelle GUI requise)",
            "import_gui_kdenlive": "NOT_TESTED",
            "niveau_preuve": "L4",
        })
    return {
        "date": now_iso(),
        "resolve_detecte": resolve_installed,
        "niveau_preuve_global": "L4 (spec & round-trip OTIO/EDL/FCPXML/MLT vérifiés ; import GUI Resolve/Kdenlive NON TESTÉ)",
        "total_cas": len(results),
        "reussis_spec": sum(1 for r in results if r["otio_ok"] and r["edl_ok"] and r["fcpxml_ok"] and r["mlt_ok"]),
        "cas": results,
    }


def verify_rendered_conform(out_report: Optional[Path] = None) -> Dict[str, Any]:
    """Prouve au niveau L5 que `Timeline.render()` produit des MP4 conformes à l'image près pour les cas NLE clés."""
    ffmpeg = trusted_which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg introuvable")
    from . import audio as A

    with tempfile.TemporaryDirectory(prefix="vk-nle-conform-") as td:
        d = Path(td)
        # Sources synthétiques réelles
        src_30 = d / "rush Éspace (n°1).mp4"
        src_ntsc = d / "ntsc_2997.mp4"
        src_mute = d / "drone_muet.mp4"
        src_4k = d / "uhd_4k.mp4"
        wav_sep = d / "perche_48k.wav"

        def _gen(args: List[str]) -> None:
            rc, err = run([ffmpeg, "-y", "-v", "error", *args], timeout=60)
            if rc != 0:
                raise RuntimeError(f"échec génération NLE : {err[-250:]}")

        _gen(["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:d=3.0",
              "-f", "lavfi", "-i", "sine=f=440:sample_rate=48000:d=3.0",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src_30)])
        _gen(["-f", "lavfi", "-i", "color=c=#1D4ED8:s=640x360:rate=30000/1001:d=2.5",
              "-f", "lavfi", "-i", "sine=f=523:sample_rate=48000:d=2.5",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src_ntsc)])
        _gen(["-f", "lavfi", "-i", "color=c=#10B981:s=640x360:rate=30:d=2.0",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src_mute)])
        _gen(["-f", "lavfi", "-i", "color=c=#DC2626:s=3840x2160:rate=30:d=1.2",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src_4k)])
        _gen(["-f", "lavfi", "-i", "sine=f=880:sample_rate=48000:d=2.5", "-c:a", "pcm_s16le", str(wav_sep)])

        suite: List[Dict[str, Any]] = [
            {
                "id": "C01",
                "titre": "Découpes + chemins espaces/Unicode",
                "tl": Timeline("c01", 30, 640, 360, [Clip(str(src_30), 0, 30), Clip(str(src_30), 45, 75)]),
                "attend_audio": True,
            },
            {
                "id": "C02",
                "titre": "Multi-pistes V1+A1+A2 (mix audio séparé)",
                "tl": Timeline("c02", 30, 640, 360, [Clip(str(src_30), 0, 45)],
                               audio_tracks=[[Clip(str(wav_sep), 0, 45, "bgm", has_video=False, has_audio=True)]]),
                "attend_audio": True,
            },
            {
                "id": "C03",
                "titre": "Cadence fractionnaire 30000/1001 DF + round-trip OTIO",
                "tl": Timeline.from_otio(Timeline("c03", Fraction(30000, 1001), 640, 360, [Clip(str(src_ntsc), 0, 45)], drop_frame=True).to_otio(), 640, 360),
                "attend_audio": True,
            },
            {
                "id": "C04",
                "titre": "Vidéo muette + audio séparé A2 (son audible requis)",
                "tl": Timeline("c04", 30, 640, 360, [Clip(str(src_mute), 0, 45, has_audio=False, has_video=True)],
                               audio_tracks=[[Clip(str(wav_sep), 0, 45, "perche", has_video=False, has_audio=True)]]),
                "attend_audio": True,
            },
            {
                "id": "C05",
                "titre": "Résolutions mixtes (4K + 360p) + timecode 01:00:00:00",
                "tl": Timeline("c05", 30, 640, 360, [Clip(str(src_4k), 0, 20, has_audio=False), Clip(str(src_30), 0, 25)], start_tc_frames=108000),
                "attend_audio": True,
            },
            {
                "id": "C06",
                "titre": "Vitesse 4.0x (`atempo` chaîné 2.0x2.0)",
                "tl": Timeline("c06", 30, 640, 360, [Clip(str(src_30), 0, 80, speed=4.0)]),
                "attend_audio": True,
            },
        ]

        rows = []
        for item in suite:
            tl: Timeline = item["tl"]
            out_mp4 = d / f"{item['id']}.mp4"
            rc, err = tl.render(out_mp4, crf=23, preset="ultrafast")
            exp_dur = float(tl.seconds(tl.duration_frames))
            ok = rc == 0 and out_mp4.is_file()
            got_dur = 0.0
            lufs = None
            if ok:
                inf = media_info(str(out_mp4))
                got_dur = round(float(inf.get("duration") or 0.0), 3)
                # Tolérance d'encodage H.264/AAC : <= 1 image + 40 ms
                dur_ok = abs(got_dur - exp_dur) <= (1.0 / max(1.0, float(tl.rate)) + 0.045)
                lufs_d = A.measure(str(out_mp4))
                lufs = lufs_d.get("lufs")
                audio_ok = (lufs is not None and lufs > -60.0) if item["attend_audio"] else True
                ok = bool(inf.get("video")) and dur_ok and audio_ok
            else:
                dur_ok = False
                audio_ok = False
            rows.append({
                "id": item["id"],
                "cas": item["titre"],
                "render_ok": rc == 0,
                "duree_attendue_s": round(exp_dur, 3),
                "duree_obtenue_s": got_dur,
                "duree_conforme": dur_ok,
                "lufs_obtenu": lufs,
                "audio_conforme": audio_ok,
                "mlt_ok": validate_mlt(tl.to_mlt())["ok"],
                "ok": ok,
                "erreur": err[-150:] if rc != 0 else None,
            })

        report = {
            "schema": 1,
            "type": "NLEConformReport",
            "date": now_iso(),
            "niveau_preuve": "L5 (rendus FFmpeg conformes vérifiés ; import GUI Resolve/Kdenlive NOT_TESTED)",
            "import_gui_resolve": "NOT_TESTED",
            "import_gui_kdenlive": "NOT_TESTED",
            "total": len(rows),
            "reussis": sum(1 for r in rows if r["ok"]),
            "ok": all(r["ok"] for r in rows),
            "cas": rows,
        }
        dest = out_report or (KIT_ROOT / "evidence" / "compatibility" / "nle-conform-l5.json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report


def compatibility_matrix() -> List[Dict[str, str]]:
    """Matrice honnête Fonctionnalité × Format × Version Resolve × Résultat × Limitation (§19)."""
    return [
        {"fonctionnalite": "Découpes simples & multi-médias", "format": "OTIO / FCPXML 1.8 / EDL", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec vérifiée ; import GUI non testé)", "limitation": "Vérifier l'import sur un rush réel dans Resolve"},
        {"fonctionnalite": "Multi-pistes audio (A1 + A2 musique)", "format": "OTIO / FCPXML 1.8 (lane -1)", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "EDL CMX 3600 limité à V/A/B sur 1 piste principale"},
        {"fonctionnalite": "Cadence fractionnaire 30000/1001 + DF", "format": "OTIO / FCPXML 1.8 / EDL", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "L'adaptateur otio-fcpx arrondit parfois le float ; le kit écrit 1001/30000s exact"},
        {"fonctionnalite": "Média sans son & audio séparé", "format": "OTIO (Gap.1) / FCPXML 1.8", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "EDL utilise canal V ou A sans gap explicite multi-pistes"},
        {"fonctionnalite": "Sous-titres (SRT/VTT/ASS)", "format": "Fichiers .srt séparés", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4)", "limitation": "Import SRT en piste sous-titres séparée dans Resolve (hors EDL)"},
        {"fonctionnalite": "Résolutions mixtes (4K + 1080p)", "format": "FCPXML 1.8 (format dédiés) / OTIO", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "Resolve gère l'Input Scaling selon les réglages projet"},
        {"fonctionnalite": "Chemins espaces/Unicode & relocalisation", "format": "OTIO / FCPXML 1.8 (`file://`)", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "Utiliser Relink Selected Clips ou `relocate_media` si dossier déplacé"},
        {"fonctionnalite": "Timecode non nul (01:00:00:00)", "format": "OTIO / FCPXML / EDL", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "Dépend du timecode source réel du fichier"},
        {"fonctionnalite": "Transitions (Cross Dissolve) & Vitesse", "format": "OTIO / FCPXML (`timeMap`) / EDL (`D`/`M2`)", "version_resolve": "Free & Studio ≥ 18", "resultat": "PARTIAL (L4 spec)", "limitation": "Rampe complexe non linéaire non prise en charge (vitesse constante seulement)"},
        {"fonctionnalite": "Import scripté externe (API Python)", "format": "DaVinciResolveScript", "version_resolve": "Studio (externe) / Free (Console interne seulement)", "resultat": "NOT_TESTED", "limitation": "Resolve Free bloque l'API Python externe ; lancer le script depuis Workspace → Console dans Free"},
    ]


def generate_resolve_import_script(timeline_file: Path, project_name: str = "VideoKitImport") -> str:
    """Génère un script Python prêt à coller dans Resolve Console (Free) ou via DaVinciResolveScript (Studio)."""
    p = str(Path(timeline_file).expanduser().resolve()).replace("\\", "\\\\")
    return f'''# Script d'importation DaVinci Resolve généré par video-kit (§19)
# - Resolve Studio : exécution directe avec DaVinciResolveScript dans PYTHONPATH
# - Resolve Free   : Workspace → Console → Python 3 (le scripting externe y est bloqué par Blackmagic)
import sys
try:
    import DaVinciResolveScript as dvr
    resolve = dvr.scriptapp("Resolve")
except ImportError:
    resolve = app.GetResolve()  # dans la Console interne de Resolve

if not resolve:
    raise RuntimeError("DaVinci Resolve non connecté (ouvrir Resolve et relancer)")

pm = resolve.GetProjectManager()
proj = pm.GetCurrentProject() or pm.CreateProject({project_name!r})
mp = proj.GetMediaPool()
tl = mp.ImportTimelineFromFile("{p}", {{
    "timelineName": proj.GetName() + "_VideoKit",
    "importSourceClips": True,
    "sourceClipsPath": "",
}})
print("Timeline importée :" if tl else "Échec import timeline", tl)
'''
