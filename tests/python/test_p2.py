"""P2 : timeline et exports, montage intelligent, sous-titres, audio, mesures de watch-video, recettes du plan.

Les médias sont synthétiques et leur vérité est connue : la luminance de chaque image vaut 16 + 2 × son numéro,
ce qui permet de vérifier un rendu à l'image près ; les sons sont placés à des instants choisis.
"""
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from helpers import KIT, SandboxCase, ffmpeg, needs_ffmpeg

from video_kit import audio as A
from video_kit import captions as C
from video_kit import editing as E
from video_kit.planner import make_plan, match_recipes, load_capabilities
from video_kit.timeline import Clip, Timeline, media_info, parse_rate


@functools.lru_cache(maxsize=None)
def p2_media() -> Path:
    d = Path(tempfile.mkdtemp(prefix="vk-p2-"))
    for name, rate, size, dur in (("idx30", "30", "320x180", 4), ("idx2997", "30000/1001", "640x360", 4),
                                  ("idx_muet", "30000/1001", "1280x720", 2)):
        args = ["-f", "lavfi", "-i", f"color=c=black:s={size}:r={rate}:d={dur},format=yuv420p,"
                                     "geq=lum='16+2*N':cb=128:cr=128"]
        if name != "idx_muet":
            args += ["-f", "lavfi", "-i", f"sine=f=440:d={dur}:sample_rate=44100"]
        ffmpeg(*args, "-c:v", "libx264", "-crf", "1", "-g", "1", *(["-c:a", "aac", "-shortest"] if name != "idx_muet" else []),
               str(d / f"{name}.mp4"))
    # parole simulée : salves de 1 kHz à des instants connus, silence numérique entre elles
    bursts = [(0.5, 1.7), (2.9, 4.1), (5.5, 6.2)]
    expr = "+".join(f"between(t,{a},{b})" for a, b in bursts)
    ffmpeg("-f", "lavfi", "-i", f"aevalsrc='0.3*sin(2*PI*1000*t)*({expr})':s=48000:d=7", str(d / "salves.wav"))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=7", "-i", str(d / "salves.wav"), "-c:v", "libx264",
           "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(d / "interview.mp4"))
    # trois plans de vérité connue : gris fixe, rouge fixe (coupe que le score de scène ne voit pas), mire animée
    ffmpeg("-f", "lavfi", "-i", "color=c=0x3c3c3c:s=640x360:r=30:d=2", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=30:d=2",
           "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-f", "lavfi", "-i",
           "aevalsrc='0.01*sin(2*PI*300*t)+0.5*sin(2*PI*800*t)*(between(t,1,1.3)+between(t,4.5,4.8))':s=48000:d=6",
           "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0,format=yuv420p[v]", "-map", "[v]", "-map", "3",
           "-c:v", "libx264", "-crf", "18", "-c:a", "aac", str(d / "plans.mp4"))
    return d


def frame_indices(path: Path):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf",
                          "signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8").stdout
    return [round((float(v) - 16) / 2) for v in re.findall(r"YAVG=([\d.]+)", out)]


# ------------------------------------------------------------------------------------------------ timeline
class TestTimelineModel(unittest.TestCase):
    def test_rates_and_frames(self):
        self.assertEqual(parse_rate(29.97), Fraction(30000, 1001))
        self.assertEqual(parse_rate("25/1"), 25)
        tl = Timeline("t", "30000/1001")
        self.assertEqual(tl.frames(1.001), 30)
        self.assertEqual(tl.seconds(30), Fraction(1001, 1000))
        with self.assertRaises(ValueError):
            Clip("/x.mp4", 10, 10)

    def test_edl_timecodes(self):
        tl = Timeline("essai", 30, clips=[Clip("/m/a.mp4", 10, 40), Clip("/m/a.mp4", 70, 100), Clip("/m/b.mov", 5, 15)])
        edl = tl.to_edl()
        self.assertIn("001  amp4     B     C        00:00:00:10 00:00:01:10 00:00:00:00 00:00:01:00", edl)
        self.assertIn("003  bmov     B     C        00:00:00:05 00:00:00:15 00:00:02:00 00:00:02:10", edl)
        self.assertIn("FCM: NON-DROP FRAME", edl)

    def test_fcpxml_times_are_exact_frame_multiples(self):
        tl = Timeline("ntsc", "30000/1001", 640, 360, [Clip("/m/a.mp4", 3, 33), Clip("/m/b.mp4", 20, 45)])
        xml = tl.to_fcpxml()
        # lecture par expressions régulières : le module XML (pyexpat) de certains Python Homebrew est cassé
        attrs = lambda tag: [dict(re.findall(r'(\w+)="([^"]*)"', m)) for m in re.findall(rf"<{tag} ([^>]*)/?>", xml)]  # noqa: E731
        self.assertEqual(attrs("fcpxml")[0]["version"], "1.8")
        self.assertEqual(attrs("format")[0]["frameDuration"], "1001/30000s")

        def frames(v):
            return Fraction(v.rstrip("s")) * Fraction(30000, 1001)
        got = [(frames(c["offset"]), frames(c["start"]), frames(c["duration"])) for c in attrs("asset-clip")]
        self.assertEqual(got, [(0, 3, 30), (30, 20, 25)])
        self.assertTrue(all(a["src"].startswith("file:///") for a in attrs("asset")))
        try:
            ET.fromstring(xml.split("\n", 2)[2])  # XML bien formé, si le parseur est disponible
        except ImportError:
            pass

    def test_otio_roundtrip(self):
        # Chemins absolus de la plateforme (« /m/a b.mp4 » sous POSIX, « D:\\m\\a b.mp4 » sous Windows).
        a, c = os.path.abspath("/m/a b.mp4"), os.path.abspath("/m/c.mp4")
        tl = Timeline("rt", "30000/1001", 640, 360, [Clip(a, 3, 33), Clip(c, 20, 45, has_audio=False)])
        data = json.loads(json.dumps(tl.to_otio({a: 4.0})))
        self.assertEqual(data["OTIO_SCHEMA"], "Timeline.1")
        audio = data["tracks"]["children"][1]["children"]
        self.assertEqual([x["OTIO_SCHEMA"] for x in audio], ["Clip.2", "Gap.1"])
        back = Timeline.from_otio(data, 640, 360)
        self.assertEqual([(c.media, c.src_in, c.src_out) for c in back.clips],
                         [(a, 3, 33), (c, 20, 45)])
        self.assertEqual(back.rate, Fraction(30000, 1001))

    @unittest.skipUnless(os.environ.get("OTIO_PYTHON"), "OTIO_PYTHON (interpréteur avec opentimelineio) non défini")
    def test_reference_reader_opentimelineio(self):
        """Relecture par la bibliothèque de référence et ses adaptateurs (si disponible)."""
        tmp = Path(tempfile.mkdtemp())
        try:
            tl = Timeline("ref", 30, 320, 180, [Clip("/m/a.mp4", 10, 40), Clip("/m/a.mp4", 70, 100)])
            (tmp / "t.otio").write_text(json.dumps(tl.to_otio({"/m/a.mp4": 4.0})), encoding="utf-8")
            (tmp / "t.edl").write_text(tl.to_edl(), encoding="utf-8")
            (tmp / "t.fcpxml").write_text(tl.to_fcpxml({"/m/a.mp4": 4.0}), encoding="utf-8")
            code = ("import opentimelineio as o,sys,json\n"
                    "r=[]\n"
                    "for f,kw in (('t.otio',{}),('t.edl',{'rate':30}),('t.fcpxml',{})):\n"
                    "  t=o.adapters.read_from_file(sys.argv[1]+'/'+f,**kw)\n"
                    "  t=t if isinstance(t,o.schema.Timeline) else t[0]\n"
                    "  r.append([(c.source_range.start_time.to_frames(),c.source_range.duration.to_frames()) for c in t.video_tracks()[0] if isinstance(c,o.schema.Clip)])\n"
                    "print(json.dumps(r))")
            out = subprocess.run([os.environ["OTIO_PYTHON"], "-c", code, str(tmp)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(json.loads(out.stdout), [[[10, 30], [70, 30]]] * 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@needs_ffmpeg
class TestTimelineRender(SandboxCase):
    def test_render_is_frame_exact_30(self):
        src = str(p2_media() / "idx30.mp4")
        tl = Timeline("t", 30, 320, 180, [Clip(src, 10, 40), Clip(src, 70, 100), Clip(src, 5, 15)])
        out = self.tmp / "o.mp4"
        rc, log = tl.render(out, preset="ultrafast")
        self.assertEqual(rc, 0, log)
        self.assertEqual(frame_indices(out), list(range(10, 40)) + list(range(70, 100)) + list(range(5, 15)))

    def test_render_ntsc_mixed_sizes_and_silent_clip(self):
        d = p2_media()
        tl = Timeline("n", "30000/1001", 640, 360, [Clip(str(d / "idx2997.mp4"), 3, 33),
                                                     Clip(str(d / "idx_muet.mp4"), 20, 45, has_audio=False),
                                                     Clip(str(d / "idx2997.mp4"), 90, 119)])
        out = self.tmp / "n.mp4"
        rc, log = tl.render(out, preset="ultrafast")
        self.assertEqual(rc, 0, log)
        self.assertEqual(frame_indices(out), list(range(3, 33)) + list(range(20, 45)) + list(range(90, 119)))
        info = media_info(str(out))
        self.assertEqual((info["width"], info["height"], info["rate"]), (640, 360, Fraction(30000, 1001)))
        sil = E.detect_silences(str(out), -60, 0.3)
        self.assertEqual(len(sil), 1)
        self.assertAlmostEqual(sil[0][0], 30 * 1001 / 30000, delta=0.03)
        self.assertAlmostEqual(sil[0][1], 55 * 1001 / 30000, delta=0.03)


# ------------------------------------------------------------------------------------------------ montage
class TestEditingLogic(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(E.merge([(0, 1), (1.1, 2), (5, 6)], gap=0.2), [(0, 2), (5, 6)])
        self.assertEqual(E.complement([(1, 2), (3, 4)], 5), [(0.0, 1), (2, 3), (4, 5)])
        keeps = E.keeps_from_silences([(0, 0.5), (1.7, 2.9), (4.1, 5.5), (6.2, 7)], 7, margin=0.1, min_keep=0.25)
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b in keeps], [(0.4, 1.8), (2.8, 4.2), (5.4, 6.3)])

    def test_threshold_between_floor_and_voice(self):
        env = [-120.0] * 50 + [-20.0] * 50
        self.assertEqual(E.suggest_threshold(env), -60.0)  # borné
        env = [-50.0] * 50 + [-20.0] * 50
        self.assertEqual(E.suggest_threshold(env), -35.0)

    def test_refine_moves_word_out_of_silence_and_keeps_tiny_tails(self):
        env = [-120.0] * 100 + [-20.0] * 50 + [-120.0] * 100 + [-20.0] * 30 + [-120.0] * 20
        words = [{"mot": "un", "debut": 0.6, "fin": 1.6}, {"mot": "deux", "debut": 2.3, "fin": 2.9}]
        r = E.refine_words(words, env, threshold_db=-40)
        self.assertEqual((r[0]["debut"], r[0]["fin"]), (1.0, 1.5))
        self.assertEqual((r[1]["debut"], r[1]["fin"]), (2.5, 2.8))
        # une fin de mot voisin de 10 ms n'est pas prise pour le mot : on garde l'estimation Whisper
        env2 = [-20.0] * 101 + [-120.0] * 99
        r2 = E.refine_words([{"mot": "a", "debut": 0.0, "fin": 1.0}, {"mot": "b", "debut": 1.0, "fin": 1.5}], env2,
                            threshold_db=-40)
        self.assertEqual((r2[1]["debut"], r2[1]["fin"]), (1.01, 1.5))  # jamais avant la fin du mot précédent

    def test_relocate_filler(self):
        # euh (1.0-1.3) puis alors (1.4-1.9) ; Whisper : « euh » dans le silence, « alors » couvre les deux
        env = [-120.0] * 100 + [-20.0] * 30 + [-120.0] * 10 + [-20.0] * 50 + [-120.0] * 50
        words = [{"mot": "Euh,", "debut": 0.5, "fin": 0.9}, {"mot": "alors", "debut": 0.9, "fin": 1.9}]
        r = E.relocate_fillers(words, env, "fr", threshold_db=-40)
        self.assertEqual((r[0]["debut"], r[0]["fin"], r[1]["debut"]), (1.0, 1.3, 1.4))
        self.assertTrue(r[0]["deplace"])
        # un mot normal n'est jamais déplacé
        words[0]["mot"] = "Bonjour"
        self.assertEqual(E.relocate_fillers(words, env, "fr", threshold_db=-40), words)

    def test_fillers_and_edit_alignment(self):
        self.assertTrue(E.is_filler("Euh,", "fr") and E.is_filler("euuuh", "fr") and E.is_filler("Um", "en"))
        self.assertFalse(E.is_filler("bien", "fr"))
        words = [{"mot": m, "debut": i, "fin": i + 0.5} for i, m in enumerate("Bonjour à tous, euh, bienvenue ici.".split())]
        keep, st = E.align_edit(words, "Bonjour à tous bienvenue formidable")
        self.assertEqual(keep, [True, True, True, False, True, False])
        self.assertEqual(st["non_trouves"], ["formidable"])
        ranges = E.keeps_from_words(words, keep, 6.0, margin=0.0, join_gap=0.6)
        self.assertEqual(ranges, [(0, 2.5), (4, 4.5)])


@needs_ffmpeg
class TestSilenceCut(SandboxCase):
    def test_detected_bounds_match_truth(self):
        wav = str(p2_media() / "salves.wav")
        sil = E.detect_silences(wav, E.suggest_threshold(E.envelope(wav)), 0.4)
        keeps = E.keeps_from_silences(sil, 7.0, margin=0.0, min_keep=0.25, join_gap=0.0)
        truth = [(0.5, 1.7), (2.9, 4.1), (5.5, 6.2)]
        self.assertEqual(len(keeps), 3)
        for (a, b), (x, y) in zip(keeps, truth):
            self.assertAlmostEqual(a, x, delta=0.02)
            self.assertAlmostEqual(b, y, delta=0.02)

    def test_cli_project_cut_render_and_originals(self):
        from video_kit.cli import main
        proj = self.tmp / "projet"
        self.assertEqual(main(["projet", "creer", str(proj)]), 0)
        self.assertEqual(main(["projet", "importer", str(proj), str(p2_media() / "interview.mp4")]), 0)
        self.assertEqual(main(["montage", "silences", "m001", "--projet", str(proj)]), 0)
        tlf = proj / "silver" / "m001-interview.sans-silences.timeline.json"
        for ext in (".otio", ".edl", ".fcpxml"):
            self.assertTrue((proj / "silver" / ("m001-interview.sans-silences" + ext)).exists(), ext)
        tl = Timeline.load(tlf)
        self.assertEqual(len(tl.clips), 3)
        self.assertEqual(main(["montage", "rendre", str(tlf), "--projet", str(proj)]), 0)
        out = proj / "gold" / "m001-interview.sans-silences.mp4"
        self.assertAlmostEqual(media_info(str(out))["duration"], float(tl.seconds(tl.duration_frames)), delta=0.05)
        # second rendu : refus d'écraser ; écriture sur un original : refus
        self.assertEqual(main(["montage", "rendre", str(tlf), "--projet", str(proj)]), 2)
        raw = next((proj / "raw").iterdir())
        self.assertEqual(main(["audio", "normaliser", str(raw), str(raw), "--ecraser"]), 2)
        self.assertEqual(main(["projet", "verifier", str(proj)]), 0)


class TestSafeDestination(SandboxCase):
    def test_refuses_original_and_silent_overwrite(self):
        from video_kit.workflows import safe_dest
        orig = self.tmp / "original.mp4"
        orig.write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "original"):
            safe_dest(orig, [orig], overwrite=True)
        other = self.tmp / "rendu.mp4"
        other.write_bytes(b"y")
        with self.assertRaises(FileExistsError):
            safe_dest(other, [orig])
        self.assertEqual(safe_dest(other, [orig], overwrite=True), other.resolve())
        self.assertEqual(safe_dest(self.tmp / "sous" / "dossier" / "n.mp4", [orig]).parent.is_dir(), True)


# ------------------------------------------------------------------------------------------------ sous-titres
def _words(text, start=0.0, dur=0.3, gap=0.1):
    out, t = [], start
    for w in text.split():
        out.append({"mot": w, "debut": round(t, 3), "fin": round(t + dur, 3)})
        t += dur + gap
    return out


class TestCaptions(unittest.TestCase):
    def test_cues_respect_limits(self):
        words = _words("Bonjour à tous et bienvenue sur la chaîne. Aujourd'hui nous allons parler longuement du "
                       "montage vidéo, des sous-titres lisibles sur mobile et de la vitesse de lecture idéale pour "
                       "les spectateurs pressés qui regardent sans le son.")
        cues = C.build_cues(words)
        self.assertGreater(len(cues), 2)
        for c in cues:
            self.assertLessEqual(len(c["lines"]), 2)
            self.assertTrue(all(len(l) <= 42 for l in c["lines"]), c["lines"])
            self.assertLessEqual(len(c["text"]) / (c["end"] - c["start"]), 20.0 + 1e-6)
        self.assertTrue(cues[0]["text"].endswith("chaîne."))
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a["end"], b["start"])

    def test_pause_splits_and_line_balance(self):
        w = _words("Premier bloc") + _words("second bloc", start=3.0)
        self.assertEqual([c["text"] for c in C.build_cues(w)], ["Premier bloc", "second bloc"])
        self.assertEqual(C.split_lines("Coupez les silences, et gardez le rythme de la vidéo."),
                         ["Coupez les silences,", "et gardez le rythme de la vidéo."])

    def test_formats(self):
        cues = C.build_cues(_words("Bonjour à tous. Voici <le> {test} --> fin."))
        srt, vtt = C.to_srt(cues), C.to_vtt(cues)
        self.assertTrue(srt.startswith("1\n00:00:00,000 --> "))
        self.assertTrue(vtt.startswith("WEBVTT\n\n00:00:00.000 --> "))
        self.assertIn("&lt;le&gt;", vtt)
        self.assertIn("--&gt;", vtt)
        ass = C.to_ass(cues, 1080, 1920, None, "shorts", karaoke=True)
        self.assertIn("PlayResY: 1920", ass)
        self.assertIn(",480,1", ass)  # marge basse « shorts » : 25 % de 1920
        self.assertIn("(test)", ass)  # accolades = balises ASS : neutralisées dans le texte
        self.assertIn("(test)", C.to_ass(cues, 1920, 1080))
        for line in ass.splitlines():
            if line.startswith("Dialogue:"):
                ks = sum(int(k) for k in re.findall(r"\\k(\d+)", line))
                start, end = [sum(float(x) * m for x, m in zip(t.split(":"), (3600, 60, 1))) for t in line.split(",")[1:3]]
                self.assertAlmostEqual(ks / 100, end - start, delta=0.03)

    def test_brand_style(self):
        brand = {"couleurs": {"primaire": "#FF0000", "texte": "#00FF00"},
                 "sous_titres": {"police": "Inter", "taille_px": 64, "contour": "#000000", "position": "haut"}}
        s = C.ass_style(brand, 1920, 1080)
        self.assertEqual((s["font"], s["size"], s["primary"], s["karaoke"], s["align"]),
                         ("Inter", 64, "&H0000FF00", "&H000000FF", 8))

    def test_shift_words_onto_edit(self):
        words = _words("a b c d e f", dur=0.5, gap=0.5)  # a 0-0.5, b 1-1.5, … f 5-5.5
        got = C.shift_words(words, [(0.0, 1.6), (3.9, 5.6)])
        self.assertEqual([(w["mot"], w["debut"]) for w in got], [("a", 0.0), ("b", 1.0), ("e", 1.7), ("f", 2.7)])
        # mot à cheval sur une coupe : gardé s'il en reste au moins la moitié (c : 60 %), retiré sinon (d : 20 %)
        got = C.shift_words(words, [(0.0, 2.3), (3.4, 4.6)])
        self.assertEqual([w["mot"] for w in got], ["a", "b", "c", "e"])
        self.assertEqual((got[2]["debut"], got[2]["fin"]), (2.0, 2.3))

    @needs_ffmpeg
    def test_ffmpeg_reads_all_formats(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            cues = C.build_cues(_words("Bonjour à tous. Voici le premier conseil, coupez les silences."))
            files = C.write_all(cues, tmp / "st", 1920, 1080, karaoke=True)
            for f in files.values():
                out = tmp / (Path(f).suffix[1:] + ".srt")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f, str(out)], check=True)
                self.assertEqual(out.read_text(encoding="utf-8").count("-->"), len(cues), f)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ audio
@needs_ffmpeg
class TestAudio(SandboxCase):
    def test_two_pass_normalization(self):
        src = self.tmp / "faible.wav"
        ffmpeg("-i", str(p2_media() / "salves.wav"), "-af", "volume=-20dB", str(src))
        r = A.normalize(str(src), self.tmp / "n.wav", -16.0)
        self.assertAlmostEqual(r["apres"]["lufs"], -16.0, delta=0.5)
        self.assertLessEqual(r["apres"]["true_peak"], -0.9)
        # son continu trop fort : la seconde passe applique la mesure de la première (gain linéaire)
        loud = self.tmp / "fort.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=f=440:d=6:sample_rate=48000", "-af", "volume=12dB", str(loud))
        r = A.normalize(str(loud), self.tmp / "n2.wav", -16.0)
        self.assertAlmostEqual(r["apres"]["lufs"], -16.0, delta=0.3)
        self.assertAlmostEqual(float(r["mesure_entree"]["input_i"]), -9.75, delta=0.3)

    def test_denoise_keeps_sync(self):
        imp = self.tmp / "imp.wav"
        ffmpeg("-f", "lavfi", "-i", "aevalsrc='if(eq(n,24000),0.9,0)':s=48000:d=1", str(imp))
        self.assertGreater(A.filter_latency("afftdn=nr=12:nf=-50:tn=1", 48000), 0)
        res = A.denoise(str(imp), self.tmp / "d.wav")
        self.assertGreater(res["retard_compense_echantillons"], 0)
        import array
        import wave
        with wave.open(str(self.tmp / "d.wav")) as w:
            data = array.array("h", w.readframes(w.getnframes()))
            self.assertEqual(w.getnframes(), 48000)
        peak = max(range(len(data)), key=lambda k: abs(data[k]))
        self.assertLessEqual(abs(peak - 24000), 2)

    def test_ducking_lowers_music_under_voice(self):
        d = p2_media()
        music = self.tmp / "m.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=f=220:d=3:sample_rate=48000", "-af", "volume=-6dB", str(music))
        A.duck(str(d / "salves.wav"), str(music), self.tmp / "mix.wav", music_out=self.tmp / "mo.wav")
        speech = A.level_in(str(self.tmp / "mo.wav"), [(3.2, 4.0)])
        pause = A.level_in(str(self.tmp / "mo.wav"), [(4.8, 5.4)])
        self.assertGreater(pause - speech, 6.0, f"pause={pause}, speech={speech}")
        self.assertAlmostEqual(media_info(str(self.tmp / "mix.wav"))["duration"], 7.0, delta=0.05)


# ------------------------------------------------------------------------------------------------ watch-video
@needs_ffmpeg
class TestWatchVideoMeasures(SandboxCase):
    def test_per_shot_measures_and_probable_cut(self):
        out = self.tmp / "wv"
        r = subprocess.run([sys.executable, str(KIT / "skills/watch-video/scripts/watch_video.py"),
                            str(p2_media() / "plans.mp4"), "--out", str(out), "--no-transcript", "--sans-cache"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        cuts = m["plans_debuts_s"] + [c["t"] for c in m["coupes_probables_non_comptees"]]
        for t in (2.0, 4.0):
            self.assertTrue(any(abs(c - t) < 0.25 for c in cuts), (t, cuts))
        moving = [p for p in m["mesures_par_plan"] if p["debut"] >= 3.9]
        static = [p for p in m["mesures_par_plan"] if p["fin"] <= 4.1]
        self.assertGreater(moving[0]["mouvement"], 3 * max(p["mouvement"] for p in static))
        self.assertEqual(m["energie_audio_par_minute"][0]["pics_s"], [1, 4])
        self.assertEqual(m["ocr"], "non demandé (--ocr)")


# ------------------------------------------------------------------------------------------------ plan
P2_SCENARIOS = [
    ("Enlève les euh et les hésitations de mon interview", ["montage-texte", "controle-qualite"]),
    ("Exporte la timeline en EDL pour DaVinci Resolve", ["timeline-logiciels"]),
    ("Fais des sous-titres karaoké pour mon short", ["transcription"]),
    ("Baisse la musique sous la voix", ["nettoyage-audio"]),
]


class TestPlannerP2(SandboxCase):
    def test_routing(self):
        for text, required in P2_SCENARIOS:
            with self.subTest(text):
                ids = [c["id"] for c in make_plan(text, check_machine=False)["capacites"]]
                for r in required:
                    self.assertIn(r, ids)
                self.assertNotIn("motion-hyperframes", ids)

    def test_validated_recipes_only(self):
        table = load_capabilities()["capabilities"]
        recipes = [
            {"id": 1, "type": "recette", "valide": 1, "sujet": "Silences interview", "contenu": "marge 0.2 s, seuil -40"},
            {"id": 2, "type": "recette", "valide": 0, "sujet": "silences (non validée)", "contenu": "marge 0"},
            {"id": 3, "type": "recette", "valide": 1, "sujet": "Intro animée", "contenu": "hyperframes, 5 s"},
            {"id": 4, "type": "preference", "valide": 1, "sujet": "silence", "contenu": "x"},
        ]
        got = match_recipes(recipes, ["suppression-silences", "controle-qualite"], table)
        self.assertEqual([r["id"] for r in got], [1])
        self.assertEqual(got[0]["capacites"], ["suppression-silences"])
        p = make_plan("Coupe les silences de mon interview", check_machine=False, recipes=recipes)
        self.assertEqual([r["id"] for r in p["recettes_validees"]], [1])


if __name__ == "__main__":
    unittest.main()
