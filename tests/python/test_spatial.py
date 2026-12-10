"""P10 polish : intelligence spatiale (tools/video_kit/spatial.py + relevé du runtime de scène).

Ce que ces tests établissent :
- chaque règle (texte hors cadre / hors zone sûre / trop petit, visage coupé / masqué, sous-titre masquant,
  collision de textes, résidu, élément trop petit, points focaux concurrents) se déclenche sur un relevé
  synthétique fautif et reste muette sur sa version correcte ;
- un résidu bref (fondu normal) n'est pas signalé, un résidu qui dure l'est ; les instants voisins sont regroupés ;
- (playwright) sur une vraie scène, les défauts observés sur l'extrait V2 sont reproduits et détectés **après la
  caméra** : un titre bien placé dans le décor mais sorti du cadre par une poussée de caméra, une carte posée sur un
  visage, un texte laissé à 10 % d'opacité, une annotation de 18 px, un sous-titre sur un texte ; leurs versions
  corrigées (cadre large, carte à côté, `life()` qui finit à 0, même texte agrandi par le zoom) ne le sont pas ;
- la commande `scene_render.py spatial` rend 1 s'il reste un défaut critique, 0 sinon.
"""
import importlib.util
import json
import subprocess
import unittest

from helpers import SandboxCase, KIT

from video_kit import animation as AN

SCENE_RENDER = KIT / "tools" / "video_kit" / "scene_render.py"
_spec = importlib.util.spec_from_file_location("vk_spatial_t", KIT / "tools" / "video_kit" / "spatial.py")
SP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SP)


def el(kind, x, y, w, h, label=None, alpha=1.0, seq=0, **kw):
    d = {"kind": kind, "label": label or kind, "x": x, "y": y, "w": w, "h": h, "alpha": alpha, "seq": seq}
    d.update(kw)
    return d


def rules(els):
    return sorted({r for r, _, _ in SP.frame_issues(els)})


class Rules(unittest.TestCase):
    def test_text_out_of_frame_and_safe_zone(self):
        self.assertEqual(rules([el("texte", 800, -40, 300, 80, size=60)]), ["texte_hors_cadre"])
        self.assertEqual(rules([el("texte", 800, 20, 300, 80, size=60)]), ["texte_hors_zone_sure"])
        self.assertEqual(rules([el("texte", 800, 200, 300, 80, size=60)]), [])

    def test_text_too_small_uses_screen_size(self):
        self.assertEqual(rules([el("texte", 800, 500, 100, 20, size=18)]), ["texte_trop_petit"])
        self.assertEqual(rules([el("texte", 800, 500, 100, 40, size=36)]), [])

    def test_face_cut_and_masked(self):
        self.assertEqual(rules([el("visage", -100, 300, 300, 280, "mindo")]), ["visage_coupe"])
        face = el("visage", 800, 300, 300, 280, "mindo", seq=1)
        card = el("accessoire", 850, 350, 300, 200, "avis", seq=2)
        self.assertIn("visage_masque", rules([face, card]))
        self.assertNotIn("visage_masque", rules([face, dict(card, x=1200)]))           # à côté
        self.assertNotIn("visage_masque", rules([face, dict(card, seq=0)]))            # derrière (dessiné avant)
        self.assertNotIn("visage_masque", rules([face, dict(card, porte=True)]))      # accessoire porté (écouteurs)

    def test_subtitle_over_information(self):
        sub = el("sous-titre", 500, 880, 920, 110)
        self.assertEqual(rules([sub, el("texte", 700, 900, 300, 60, size=50)]), ["sous_titre_masque"])
        self.assertEqual(rules([sub, el("texte", 700, 600, 300, 60, size=50)]), [])

    def test_text_hidden_by_later_face_or_prop(self):
        txt = el("texte", 700, 400, 300, 60, "Worth every cent", size=50, seq=1)
        self.assertIn("texte_masque", rules([txt, el("visage", 850, 300, 300, 280, "milo", seq=2)]))
        self.assertNotIn("texte_masque", rules([el("visage", 850, 300, 300, 280, "milo", seq=0), dict(txt, seq=1)]))
        self.assertNotIn("texte_masque", rules([txt, el("accessoire", 700, 380, 300, 30, "carte", seq=2)]))  # bord seulement

    def test_text_collision_and_focus(self):
        a, b = el("texte", 600, 400, 300, 60, "A", size=50), el("texte", 650, 410, 300, 60, "B", size=50)
        self.assertIn("collision_textes", rules([a, b]))
        foc = [el("texte", 200 + 500 * i, 400, 200, 60, f"F{i}", size=50, focus=True) for i in range(3)]
        self.assertIn("points_focaux", rules(foc))
        self.assertNotIn("points_focaux", rules(foc[:2]))

    def test_residue_and_ghost(self):
        self.assertEqual(rules([el("texte", 700, 400, 300, 60, alpha=0.1, size=50)]), ["residu"])
        self.assertEqual(rules([el("texte", 700, 400, 300, 60, alpha=0.1, size=50, ghost=True)]), [])

    def test_transition_frames_excluded_from_framing(self):
        self.assertEqual(rules([el("texte", 800, -40, 300, 80, size=60, trans=True)]), [])

    def test_not_defects_offscreen_bord_voulu_zero_size(self):
        self.assertEqual(rules([el("texte", 2000, 300, 300, 80, size=60)]), [])                     # hors champ
        self.assertEqual(rules([el("texte", 2000, 300, 300, 80, size=60, focus=True)]), ["focal_hors_cadre"])
        self.assertEqual(rules([el("visage", -100, 300, 300, 280, "milo", bord=True)]), [])        # entrée
        face = el("visage", 800, 300, 300, 280, "mindo", seq=1)
        self.assertEqual(rules([face, el("accessoire", 820, 450, 300, 200, "mur", seq=2, voulu=True)]), [])
        self.assertEqual(rules([el("texte", 800, 400, 0.0, 0.0, size=0.0)]), [])                   # échelle 0

    def test_small_prop(self):
        self.assertEqual(rules([el("accessoire", 900, 500, 30, 30, "pion")]), ["element_trop_petit"])
        self.assertEqual(rules([el("accessoire", 900, 500, 200, 200, "carte")]), [])


class Analyze(unittest.TestCase):
    def _samples(self, alphas, step=0.25):
        return [{"t": i * step, "elements": [el("texte", 700, 400, 300, 60, "titre", alpha=a, size=50)]}
                for i, a in enumerate(alphas)]

    def test_brief_fade_is_not_a_residue_lasting_one_is(self):
        brief = SP.analyze(self._samples([1, 0.2, 0, 0, 0, 0]))
        self.assertEqual(brief["critiques"], 0)
        lasting = SP.analyze(self._samples([1, 0.1, 0.1, 0.1, 0.1, 0]))
        self.assertEqual(lasting["critiques"], 1)
        p = lasting["problemes"][0]
        self.assertEqual((p["regle"], p["debut_s"], p["fin_s"]), ("residu", 0.25, 1.25))

    def test_transient_edge_crossing_is_an_alert_lasting_cut_is_critical(self):
        def samp(n):
            return [{"t": i * 0.25, "elements": [el("visage", -100 if i < n else 800, 300, 300, 280, "cortex")]}
                    for i in range(8)]
        brief = SP.analyze(samp(1))
        self.assertEqual((brief["critiques"], brief["problemes"][0]["detail"].get("transitoire")), (0, True))
        self.assertEqual(SP.analyze(samp(4))["critiques"], 1)
        # recul lent : la part visible croît à chaque instant → passage (alerte), pas une coupe
        sweep = [{"t": i * 0.25, "elements": [el("visage", -250 + 40 * i, 300, 300, 280, "cortex")]} for i in range(6)]
        rep = SP.analyze(sweep)
        self.assertEqual((rep["critiques"], rep["problemes"][0]["detail"].get("passage")), (0, True))

    def test_brief_alerts_are_motion_not_composition(self):
        a, b = el("texte", 600, 400, 300, 60, "A", size=50), el("texte", 650, 410, 300, 60, "B", size=50)
        s = [{"t": i * 0.25, "elements": [a, b] if i == 2 else [a]} for i in range(6)]
        self.assertEqual(SP.analyze(s)["alertes"], 0)
        s = [{"t": i * 0.25, "elements": [a, b] if 1 <= i <= 4 else [a]} for i in range(6)]
        self.assertEqual(SP.analyze(s)["alertes"], 1)

    def test_report_text(self):
        rep = SP.analyze(self._samples([1, 0.1, 0.1, 0.1, 0.1]))
        self.assertIn("residu", SP.to_text(rep))
        self.assertEqual(rep["schema"], "video-kit-spatial/1")


def _playwright_python():
    py = AN.render_python()
    try:
        ok = subprocess.run([py, "-c", "import playwright"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return py if ok else None


PW = _playwright_python()

# Une seconde par défaut observé sur l'extrait V2 (seconde paire = version corrigée de la même mise en page).
DEFECTS = r"""VK.scene({
  duration: 12, fps: 10, background: '#F4ECD8',
  draw(ctx, t, A) {
    const seg = Math.floor(t), fix = seg % 2 === 1;
    if (seg <= 1) {          // titre près du haut + poussée de caméra (31–34 s de l'extrait)
      ctx.save();
      A.camera(ctx, fix ? A.frameCam({ x: 960, y: 540, zoom: 1 }) : A.frameCam({ x: 960, y: 520, zoom: 1.3 }));
      A.text(ctx, 'THE 2-4-6 TEST', 960, 130, { size: 80 });                 // coupé à ~77 % par la poussée
      A.text(ctx, 'KEY IDEA', 960, -300, { size: 60, focus: !fix, nomark: fix });   // focal, sorti du cadre
      ctx.restore();
    } else if (seg <= 3) {   // carte d'avis posée sur le visage (4–10 s)
      A.mark(ctx, 'visage', 760, 300, 300, 285, { label: 'mindo' });
      const cx = fix ? 1250 : 800;
      ctx.fillStyle = '#fff'; A.rrect(ctx, cx, 360, 320, 200, 16); ctx.fill();
      A.mark(ctx, 'accessoire', cx, 360, 320, 200, { label: 'avis' });
    } else if (seg <= 5) {   // fondu à 1 − 0.9·p : 10 % restent (résidu de 37–41 s)
      const a = fix ? A.life(t, 4, 4.3, 0, 0.3) : (t < 4.3 ? 1 : 0.1);
      A.text(ctx, 'The 2-4-6 test', 960, 400, { size: 70, alpha: a });
    } else if (seg <= 7) {   // annotation du carnet à 18 px de scène ; corrigée : même texte sous un zoom ×2
      ctx.save();
      if (fix) A.camera(ctx, A.frameCam({ x: 960, y: 540, zoom: 2 }));
      A.text(ctx, 'P. Wason', 960, 540, { size: 18 });
      ctx.restore();
    } else if (seg <= 9) {   // texte posé dans la bande des sous-titres
      A.text(ctx, '20 $', 960, fix ? 600 : 935, { size: 60 });
      A.subtitle(ctx, 'He paid them twenty dollars.');
    } else {                 // trois points focaux qui se disputent l'œil
      ['A', 'B', 'C'].slice(0, fix ? 2 : 3).forEach((s, i) => A.text(ctx, s, 400 + 500 * i, 500, { size: 90, focus: true }));
    }
  }
});
"""

CLEAN = r"""VK.scene({
  duration: 2, fps: 10, background: '#F4ECD8',
  draw(ctx, t, A) {
    A.mark(ctx, 'visage', 500, 300, 300, 285, { label: 'mindo' });
    A.text(ctx, 'Confirmation', 1300, 400, { size: 64, alpha: A.life(t, 0, 1.4) });
    A.subtitle(ctx, 'A clean frame.');
  }
});
"""


@unittest.skipUnless(PW, "Python avec playwright absent")
class SpatialScene(SandboxCase):
    def _run(self, src, *extra):
        js = self.tmp / "scene.js"
        js.write_text(src, encoding="utf-8")
        out = self.tmp / "spatial.json"
        r = subprocess.run([PW, str(SCENE_RENDER), "spatial", str(js), "--pas", "0.25", "--sortie", str(out), *extra],
                           capture_output=True, text=True, timeout=300)
        self.assertTrue(out.exists(), r.stderr[-800:])
        return r, json.loads(out.read_text(encoding="utf-8"))

    def test_observed_defects_detected_after_camera_and_fixes_pass(self):
        r, rep = self._run(DEFECTS)
        self.assertEqual(r.returncode, 1, r.stdout[-800:])
        found = {}
        for p in rep["problemes"]:
            found.setdefault(p["regle"], []).append((p["debut_s"], p["fin_s"]))

        def in_seg(rule, s):
            return any(a < s + 1 and b > s for a, b in found.get(rule, []))
        self.assertTrue(in_seg("texte_hors_cadre", 0), found)
        self.assertTrue(in_seg("focal_hors_cadre", 0), found)
        self.assertTrue(in_seg("visage_masque", 2), found)
        self.assertTrue(in_seg("residu", 4), found)
        self.assertTrue(in_seg("texte_trop_petit", 6), found)
        self.assertTrue(in_seg("sous_titre_masque", 8), found)
        self.assertTrue(in_seg("points_focaux", 10), found)
        for rule in ("texte_hors_cadre", "focal_hors_cadre", "visage_masque", "residu", "texte_trop_petit", "sous_titre_masque",
                     "points_focaux"):
            for s in (1, 3, 5, 7, 9, 11):
                self.assertFalse(any(a >= s and b <= s + 1 for a, b in found.get(rule, [])),
                                 f"{rule} signalé sur la version corrigée {s}–{s + 1} s : {found[rule]}")

    def test_clean_scene_exits_zero_and_life_ends_at_zero(self):
        r, rep = self._run(CLEAN)
        self.assertEqual(r.returncode, 0, r.stdout[-800:])
        self.assertEqual(rep["critiques"], 0)
        self.assertNotIn("residu", {p["regle"] for p in rep["problemes"]})


# §5 cycle de vie : montage à l'heure, démontage à 0, transitions isolées
LIFECYCLE = r"""VK.scene({
  fps: 10, background: '#F4ECD8',
  shots: [
    { id: 'a', d: 2, draw(ctx, t, A) {
        const p = A.tw(t, 1.0, 1.4, 'outBack');                 // entrée à 1,0 s
        if (p > 0) { ctx.save(); ctx.scale(p, p); A.mark(ctx, 'accessoire', 400, 300, 300, 200, { label: 'carte' }); ctx.restore(); }
        A.text(ctx, 'fondu', 960, 700, { size: 60, alpha: A.life(t, 0, 1.6, 0.2, 0.3) });
        A.text(ctx, 'plan A', 960, 200, { size: 60 });
      } },
    { id: 'b', d: 2, trans: { type: 'crossfade', dur: 0.5 }, draw(ctx, t, A) { A.text(ctx, 'plan B', 960, 200, { size: 60 }); } }
  ]
});
"""


@unittest.skipUnless(PW, "Python avec playwright absent")
class Lifecycle(SandboxCase):
    def test_mount_unmount_and_transition_isolation(self):
        js = self.tmp / "cycle.js"
        js.write_text(LIFECYCLE, encoding="utf-8")
        out = self.tmp / "r.json"
        r = subprocess.run([PW, str(SCENE_RENDER), "spatial", str(js), "--instants", "0.5,1.0,1.2,1.8,2.2,2.6",
                            "--releves", "--sortie", str(out)], capture_output=True, text=True, timeout=300)
        self.assertTrue(out.exists(), r.stderr[-800:])
        rel = {s["t"]: s["elements"] for s in json.loads(out.read_text(encoding="utf-8"))["releves"]}
        labels = {t: {e["label"]: e for e in els if e["alpha"] > 0} for t, els in rel.items()}
        # monté seulement à son entrée : à 1,0 s pile la courbe vaut 0 (outBack(0) valait 2,2e-16)
        self.assertNotIn("carte", labels[0.5])
        self.assertNotIn("carte", labels[1.0])
        self.assertIn("carte", labels[1.2])
        # démonté à 0 après sa fin : pas de résidu
        self.assertIn("fondu", labels[1.2])
        self.assertNotIn("fondu", labels[1.8])
        # pendant la transition : les deux plans, marqués « trans » ; après : plus rien du plan A
        mid = [e for e in rel[2.2] if e["label"] in ("plan A", "plan B")]
        self.assertEqual({e["label"] for e in mid}, {"plan A", "plan B"})
        self.assertTrue(all(e["trans"] for e in mid))
        self.assertEqual({e["label"] for e in rel[2.6]}, {"plan B"})
        self.assertFalse(rel[2.6][0]["trans"])
        self.assertEqual(rel[2.6][0]["shot"], "b")


if __name__ == "__main__":
    unittest.main()
