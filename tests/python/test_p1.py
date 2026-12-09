"""P1 : planificateur, registre des capacités, mémoire, marques, projets, migration HyperFrames, sécurité."""
import io
import json
import os
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path

from helpers import KIT, SandboxCase, ffmpeg, media_dir, needs_ffmpeg

from video_kit import brand, core, installer, planner, project
from video_kit.core import Paths, sha256_file, tree_hash
from video_kit.memory import Memory, MemoryError_

NO_BUDGET = {"budget": 0.0, "reste": 0.0, "devise": "EUR", "payant_autorise": False}
BUDGET = {"budget": 20.0, "reste": 20.0, "devise": "EUR", "payant_autorise": True}


def plan(text, **kw):
    kw.setdefault("budget", NO_BUDGET)
    return planner.make_plan(text, check_machine=False, **kw)


def ids(p):
    return [c["id"] for c in p["capacites"]]


# (demande, skills exactes attendues, capacités requises, capacités interdites)
SCENARIOS = [
    ("Regarde cette vidéo et dis-moi ce qui cloche dans mon montage : https://youtu.be/abc",
     ["watch-video"], ["analyse-video", "telechargement"], ["montage-ffmpeg", "controle-qualite"]),
    ("Juge le rythme de mon short", ["watch-video"], ["analyse-video"], ["motion-hyperframes"]),
    ("Fais une vidéo animée HyperFrames de 30 s pour présenter mon produit",
     ["hyperframes", "hyperframes-cli"], ["motion-hyperframes", "controle-qualite"], ["motion-remotion"]),
    ("Fais une intro animée avec de la musique et des effets sonores",
     ["hyperframes", "hyperframes-cli", "media-use"], ["medias-hyperframes"], []),
    ("Ajoute une transition glitch entre mes titres animés",
     ["hyperframes", "hyperframes-cli", "hyperframes-registry"], ["effets-registry"], []),
    ("Fais une intro en Remotion", ["remotion-best-practices"], ["motion-remotion"], ["motion-hyperframes"]),
    ("Compare une animation Remotion et une version HyperFrames",
     ["hyperframes", "hyperframes-cli", "remotion-best-practices"], ["motion-remotion", "motion-hyperframes"], []),
    ("Coupe les silences de interview.mp4", [], ["suppression-silences", "controle-qualite"], ["motion-hyperframes"]),
    ("Génère les sous-titres SRT de ma vidéo", [], ["transcription"], ["motion-hyperframes"]),
    ("Normalise le son à -14 LUFS et enlève le bruit de fond", [], ["nettoyage-audio"], []),
    ("Recadre ma vidéo en 9:16 et compresse-la", [], ["montage-ffmpeg"], []),
    ("Génère une voix off anglaise pour ce script", [], ["voix-off"], ["medias-hyperframes"]),
    ("Prépare la publication de ma vidéo sur ma chaîne", ["a-publier"], ["livraison", "controle-qualite"], []),
    ("Vérifie si mon export est conforme pour les Shorts", [], ["controle-qualite"], []),
    ("Trouve des tags et un titre YouTube pour ma vidéo", ["youtube-marketing"], ["marketing-youtube"], []),
    ("Refais cette vidéo à l'identique", ["watch-video"], ["analyse-video"], ["reverse-video"]),
    ("Fais un épisode dans le style de Kurzgesagt sur les volcans", ["hyperframes", "hyperframes-cli"],
     ["motion-hyperframes"], ["style-episode"]),
    ("Génère une vidéo IA avec un avatar qui présente mon offre", [], [], ["generation-ia"]),
    ("Crée un nouveau projet et importe mes rushes", [], ["projet"], []),
    ("Applique la charte de ma marque à la vidéo", [], ["marque"], []),
    ("Fais une scène 3D dans Blender", [], ["blender-3d", "controle-qualite"], ["motion-hyperframes"]),
]


class TestPlanner(unittest.TestCase):
    def test_routing_scenarios(self):
        for text, skills, required, forbidden in SCENARIOS:
            with self.subTest(text):
                p = plan(text)
                self.assertEqual(sorted(p["skills_a_charger"]), sorted(skills), ids(p))
                for r in required:
                    self.assertIn(r, ids(p))
                for f in forbidden:
                    self.assertNotIn(f, ids(p))

    def test_at_least_twenty_scenarios(self):
        self.assertGreaterEqual(len(SCENARIOS), 20)

    def test_paid_never_without_budget_and_upload_never_without_consent(self):
        for text in ("Refais cette vidéo à l'identique", "Génère une vidéo IA avec un avatar"):
            p = plan(text)
            self.assertFalse([c for c in p["capacites"] if c["cout"] == "payant"], text)
            self.assertTrue(p["bloquees"])
        p = plan("Fais un épisode dans le style de Kurzgesagt")  # payant, sans envoi de média
        self.assertEqual([b["capacite"] for b in p["bloquees"]], ["style-episode"])
        self.assertIn("payant", p["bloquees"][0]["raisons"][0])
        self.assertIn("style-episode", ids(plan("Fais un épisode dans le style de Kurzgesagt", budget=BUDGET)))
        p = plan("Refais cette vidéo à l'identique", budget=BUDGET)
        self.assertNotIn("reverse-video", ids(p), "budget sans accord d'envoi : toujours bloqué")
        p = plan("Refais cette vidéo à l'identique", budget=BUDGET, allow_upload=True)
        self.assertIn("reverse-video", ids(p))
        self.assertIn("reverse-any-video", p["skills_a_charger"])

    def test_paid_options_listed_but_not_chosen(self):
        p = plan("Fais une vidéo animée HyperFrames")
        self.assertTrue(any("crédits" in o for o in p["options_payantes_non_retenues"]))

    def test_unknown_request(self):
        p = plan("Quel temps fait-il ?")
        self.assertFalse(p["compris"])
        self.assertEqual(p["skills_a_charger"], [])

    def test_fewer_skill_instructions_than_loading_everything(self):
        p = plan("Coupe les silences de interview.mp4")
        self.assertEqual(p["instructions_skills"]["caracteres"], 0)
        p = plan("Fais une vidéo animée HyperFrames")
        self.assertLess(p["instructions_skills"]["caracteres"], p["instructions_skills"]["toutes_skills_caracteres"] / 2)

    def test_accents_and_case_are_ignored(self):
        self.assertEqual(ids(plan("COUPE LES SILENCES")), ids(plan("coupe les silences")))
        self.assertIn("transcription", ids(plan("sous titres")))


class TestCapabilityRegistry(unittest.TestCase):
    def test_references_are_consistent(self):
        caps = planner.load_capabilities()
        comps = core.load_components()["components"]
        skills = json.loads((KIT / "manifests/skills.json").read_text(encoding="utf-8"))["skills"]
        table = caps["capabilities"]
        self.assertEqual(sorted(caps["pipeline_order"]), sorted(table))
        for cid in caps["production"]:
            self.assertIn(cid, table)
        for cid, cap in table.items():
            for s in cap["skills"]:
                self.assertTrue((KIT / "skills" / s / "SKILL.md").exists(), f"{cid} → skill {s}")
                self.assertIn(s, skills)
            for c in cap["components"] + cap.get("optional_components", []):
                self.assertIn(c, comps, f"{cid} → composant {c}")
            for k in ("title", "cost", "network", "uploads_media", "confidence"):
                self.assertIn(k, cap, f"{cid} : {k}")
            if cap["cost"] == "payant":
                self.assertTrue(cap.get("providers"), cid)
            for ref in (cap.get("free_alternative"), (cap.get("excluded_by") or {}).get("capability"),
                        *cap.get("requires_context", [])):
                if ref:
                    self.assertIn(ref, table)

    def test_every_installed_skill_is_reachable(self):
        caps = planner.load_capabilities()["capabilities"]
        reachable = {s for c in caps.values() for s in c["skills"]}
        for d in (KIT / "skills").iterdir():
            if (d / "SKILL.md").exists():
                self.assertIn(d.name, reachable, f"aucune capacité ne mène à {d.name}")


class TestMemory(SandboxCase):
    def mem(self):
        return Memory(Paths(self.home))

    def test_add_list_validate_forget_with_provenance(self):
        with self.mem() as m:
            i = m.add("preference", "sous-titres", "jaune, contour noir", source="utilisateur", projet="p1")
            m.add("recette", "intro", "punch-in 110 % en 0,4 s", source="mesure watch-video")
            self.assertEqual(len(m.list()), 2)
            self.assertEqual(m.list(projet="p1")[0]["source"], "utilisateur")
            self.assertEqual([r["id"] for r in m.list(query="contour")], [i])
            self.assertTrue(m.validate(i))
            self.assertEqual(m.list(valide_only=True)[0]["id"], i)
            self.assertTrue(m.forget(i))
            self.assertEqual(len(m.list()), 1)
        raw = (self.home / ".claude/video-kit/memory.db").read_bytes()
        self.assertNotIn("contour noir".encode(), raw, "l'oubli efface réellement (VACUUM)")

    def test_refuses_media_and_missing_provenance(self):
        with self.mem() as m:
            with self.assertRaises(MemoryError_):
                m.add("note", "x", "abc\x00def", source="u")
            with self.assertRaises(MemoryError_):
                m.add("note", "x", "a" * 70000, source="u")
            with self.assertRaises(MemoryError_):
                m.add("note", "x", "ok", source=" ")
            with self.assertRaises(MemoryError_):
                m.add("inconnu", "x", "ok", source="u")

    def test_loop_detection_and_solution(self):
        with self.mem() as m:
            r1 = m.record_error("ffmpeg -i /a/b.mp4 out.mp4", "Error opening input /a/b.mp4: No such file (2)")
            self.assertFalse(r1["boucle"])
            r2 = m.record_error("ffmpeg -i /c/d.mp4 out.mp4", "Error opening input /c/d.mp4: No such file (3)")
            self.assertEqual(r1["signature"], r2["signature"], "chemins et nombres ignorés")
            self.assertTrue(r2["boucle"])
            m.attach_solution(r2["signature"], "vérifier le chemin avec ls avant ffmpeg", source="utilisateur", valide=True)
            r3 = m.record_error("ffmpeg -i /e.mp4 out.mp4", "Error opening input /e.mp4: No such file (4)")
            self.assertFalse(r3["boucle"], "compteur remis à zéro après une solution")
            self.assertIn("ls", r3["solution"]["contenu"])

    def test_budget(self):
        with self.mem() as m:
            self.assertFalse(m.budget_status()["payant_autorise"])
            m.set_budget(10, "eur")
            m.add_expense("heygen", 4, "EUR", source="facture")
            m.add_expense("elevenlabs", 5, "USD", source="facture")
            st = m.budget_status()
            self.assertEqual((st["depense"], st["reste"], st["autres_devises"]), (4.0, 6.0, {"USD": 5.0}))
            self.assertTrue(st["payant_autorise"])
            m.add_expense("heygen", 6, "EUR", source="facture")
            self.assertFalse(m.budget_status()["payant_autorise"], "budget épuisé")

    def test_export_import_reset(self):
        with self.mem() as m:
            m.add("style", "titres", "Archivo 600", source="utilisateur", valide=True)
            data = m.export()
            dest = m.reset()
        self.assertTrue((dest / "memory.db").exists(), "réinitialiser déplace, n'efface pas")
        with self.mem() as m:
            self.assertEqual(m.list(), [])
            self.assertEqual(m.import_(data, "export.json"), 1)
            r = m.list()[0]
            self.assertIn("importé de export.json", r["source"])
            self.assertTrue(r["valide"])

    def test_cli_loop_exit_code(self):
        env = {**os.environ, "PYTHONPATH": str(KIT / "tools")}
        cmd = [sys.executable, "-m", "video_kit", "memoire", "erreur", "--commande", "npx hyperframes render",
               "--message", "Error: browser crashed"]
        self.assertEqual(subprocess.run(cmd, env=env, capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(cmd, env=env, capture_output=True).returncode, 3)


class TestBrand(SandboxCase):
    def good(self):
        b = brand.template("Ma Marque")
        b["couleurs"].update(primaire="#112233", fond="#FFFFFF", accents=["#FF0000"])
        b["polices"].update(titres="Archivo", texte="Inter")
        b["sous_titres"].update(max_caracteres_ligne=20)
        b["interdits"] = ["dégradés arc-en-ciel"]
        return b

    def test_validation(self):
        self.assertEqual(brand.validate(self.good()), [])
        bad = self.good()
        bad["couleurs"]["primaire"] = "bleu"
        bad["sous_titres"]["position"] = "gauche"
        bad["habillage_sonore"]["loudness_lufs"] = 3
        bad["couleur"] = "#000000"
        errs = brand.validate(bad)
        self.assertEqual(len(errs), 4, errs)

    def test_store_is_non_destructive(self):
        store = brand.BrandStore(Paths(self.home))
        store.save(self.good())
        with self.assertRaises(FileExistsError):
            store.save(self.good())
        b = self.good()
        b["notes"] = "v2"
        store.save(b, overwrite=True)
        self.assertEqual(store.get("ma marque")["notes"], "v2")
        self.assertTrue(list((self.home / ".claude/video-kit/backups").rglob("ma-marque.json")))
        store.remove("Ma Marque")
        self.assertEqual(store.list(), [])
        self.assertEqual(len(list((self.home / ".claude/video-kit/backups").rglob("ma-marque.json"))), 2)

    def test_apply_writes_design_md_read_by_hyperframes(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / "frame.md").write_text("preset existant", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            brand.apply_to_project(self.good(), proj)
        out = brand.apply_to_project(self.good(), proj, force=True)
        text = out.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        self.assertIn('primary: "#112233"', text)
        self.assertIn('fontFamily: "Archivo"', text)
        self.assertIn("BANNED : dégradés arc-en-ciel", text)
        self.assertFalse((proj / "frame.md").exists(), "HyperFrames lirait frame.md en premier")
        self.assertEqual(len(list(proj.glob("frame.md.avant-video-kit-*"))), 1)

    @needs_ffmpeg
    def test_qc_uses_brand_subtitle_limit(self):
        store = brand.BrandStore(Paths(self.home))
        store.save(self.good())
        srt = self.tmp / "st.srt"
        srt.write_text("1\n00:00:00,500 --> 00:00:03,000\nUne réplique de plus de vingt caractères\n", encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(KIT / "tools")}
        base = [sys.executable, "-m", "video_kit", "qc", str(media_dir() / "good.mp4"), "--srt", str(srt), "--json"]
        without = json.loads(subprocess.run(base, env=env, capture_output=True, text=True, encoding="utf-8").stdout)
        withb = json.loads(subprocess.run(base + ["--marque", "Ma Marque"], env=env, capture_output=True, text=True, encoding="utf-8").stdout)
        def failed(r):
            return [c["check"] for c in r["checks"] if not c["ok"]]
        self.assertNotEqual(failed(without), failed(withb))


class TestProject(SandboxCase):
    @needs_ffmpeg
    def test_full_edit_keeps_originals_intact(self):
        src = self.tmp / "rush.mp4"
        src.write_bytes((media_dir() / "good.mp4").read_bytes())
        h, mtime = sha256_file(src), src.stat().st_mtime
        p = project.Project.create(self.tmp / "p", "Essai", fps=30)
        m = p.import_media(src)
        self.assertEqual(m["mode"], "copie")
        self.assertEqual(m["probe"]["video"]["largeur"], 540)
        self.assertTrue(p.import_media(src).get("deja_present"))
        raw = p.media_path(m)
        self.assertFalse(os.access(raw, os.W_OK), "copie en lecture seule")
        made = p.prepare()
        self.assertEqual(sorted(made), ["m001-16k.wav", "m001-proxy.mp4"])
        ffmpeg("-i", str(p.root / "bronze/m001-proxy.mp4"), "-t", "2", "-c", "copy", str(p.root / "gold/export.mp4"))
        r = p.verify()
        self.assertTrue(r["ok"])
        self.assertEqual((sha256_file(src), src.stat().st_mtime), (h, mtime), "original de l'utilisateur intact")
        self.assertEqual(project.Project(p.root).load().summary()["fichiers"]["gold"], ["export.mp4"])

    def test_verify_detects_modified_and_missing(self):
        a, b = self.tmp / "a.mov", self.tmp / "b.mov"
        a.write_bytes(b"A" * 1000)
        b.write_bytes(b"B" * 1000)
        p = project.Project.create(self.tmp / "p", "Essai")
        ma = p.import_media(a)
        p.import_media(b, reference=True)
        raw = p.media_path(ma)
        os.chmod(raw, 0o644)
        raw.write_bytes(b"X" * 1000)
        b.unlink()
        r = p.verify()
        self.assertEqual((r["modifies"], r["absents"], r["ok"]), (["m001"], ["m002"], False))

    def test_cli_exit_codes(self):
        env = {**os.environ, "PYTHONPATH": str(KIT / "tools")}
        run = lambda *a: subprocess.run([sys.executable, "-m", "video_kit", "projet", *a], env=env,  # noqa: E731
                                        capture_output=True, text=True, encoding="utf-8")
        f = self.tmp / "x.wav"
        f.write_bytes(b"RIFF0000")
        self.assertEqual(run("creer", str(self.tmp / "p")).returncode, 0)
        self.assertNotEqual(run("creer", str(self.tmp / "p")).returncode, 0, "jamais deux projets au même endroit")
        self.assertEqual(run("importer", str(self.tmp / "p"), str(f)).returncode, 0)
        self.assertEqual(run("verifier", str(self.tmp / "p")).returncode, 0)


def extract_from_git(commit, rel, dest):
    # core.autocrlf=false : sous Windows, git archive convertirait sinon en CRLF les anciens commits (sans
    # .gitattributes) et la copie ne ressemblerait plus à celle publiée par l'ancien installeur.
    data = subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(KIT), "archive", "--format=tar", commit, rel],
                          capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(dest)
    return Path(dest) / rel


def install(home, comps, **kw):
    return installer.Installer(installer.Options(only=comps, open_folder=False, **kw), paths=Paths(home)).run()


class TestHyperframesMigration(SandboxCase):
    def test_retired_skills_moved_if_intact_kept_if_modified_and_rollback(self):
        skills = self.home / ".claude/skills"
        skills.mkdir(parents=True)
        for name in ("hyperframes-core", "general-video"):
            src = extract_from_git("7d07bb0", f"skills/{name}", self.tmp / "git")
            core.copytree_clean(src, skills / name)
        (skills / "general-video/SKILL.md").write_text("version de l'utilisateur", encoding="utf-8")
        self.assertEqual(install(self.home, ["skills-core"]), 0)
        self.assertFalse((skills / "hyperframes-core").exists())
        self.assertTrue((skills / "general-video").exists(), "modifiée : conservée")
        self.assertTrue(list((self.home / ".claude/video-kit/backups").rglob("hyperframes-core/SKILL.md")))
        installer.rollback(paths=Paths(self.home))
        self.assertTrue((skills / "hyperframes-core/SKILL.md").exists(), "rollback : skill retirée remise")

    def test_copy_from_old_installer_is_upgraded_not_kept(self):
        skills = self.home / ".claude/skills"
        old = extract_from_git("82d6083", "skills/watch-video", self.tmp / "git")
        core.copytree_clean(old, skills / "watch-video")  # ancien install.sh : aucun state.json
        install(self.home, ["skills-core"])
        self.assertEqual(tree_hash(skills / "watch-video"), tree_hash(KIT / "skills/watch-video"))

    def test_history_covers_every_published_skill(self):
        hist = json.loads((KIT / "manifests/skills-history.json").read_text(encoding="utf-8"))["skills"]
        retired = core.load_components()["retired_skills"]
        for name in retired:
            self.assertIn(name, hist)

    @unittest.skipIf(os.name == "nt", "Windows : l'installeur ne modifie aucun profil shell (étape « shell-profile » ignorée, voir docs/INSTALLATION.md)")
    def test_shell_block_pins_cli_used_by_skill_launcher(self):
        install(self.home, ["shell-profile"])
        text = (self.home / ".zshrc").read_text(encoding="utf-8")
        spec = core.load_components()["components"]["npm-hyperframes"]["spec"]
        self.assertIn("export HYPERFRAMES_STANDALONE_CLI_VERSION=" + spec.rpartition("@")[2], text)
        launcher = (KIT / "skills/hyperframes/scripts/plugin-cli.mjs").read_text(encoding="utf-8")
        self.assertIn("HYPERFRAMES_STANDALONE_CLI_VERSION", launcher, "le lanceur upstream lit toujours cette variable")

    def test_snapshot_matches_pinned_cli(self):
        reg = json.loads((KIT / "manifests/skills.json").read_text(encoding="utf-8"))["upstreams"]["hyperframes"]
        spec = core.load_components()["components"]["npm-hyperframes"]["spec"]
        self.assertEqual(reg["cli_version"], spec.rpartition("@")[2])

    def test_cli_telemetry_disabled_persistently_and_rolled_back(self):
        fakebin = self.tmp / "bin"
        fakebin.mkdir()
        npx = fakebin / "npx"
        npx.write_text("#!/bin/sh\nif [ \"$3\" = telemetry ]; then mkdir -p \"$HOME/.hyperframes\"; "
                       "printf '{\"telemetryEnabled\": false}' > \"$HOME/.hyperframes/config.json\"; fi\necho 0.10.25\n", encoding="utf-8")
        npx.chmod(0o755)
        cfg = self.home / ".hyperframes/config.json"
        cfg.parent.mkdir()
        cfg.write_text('{"telemetryEnabled": true, "anonymousId": "x"}', encoding="utf-8")
        old_path = os.environ["PATH"]
        os.environ["PATH"] = f"{fakebin}{os.pathsep}{old_path}"
        try:
            install(self.home, ["npm-hyperframes"])
        finally:
            os.environ["PATH"] = old_path
        self.assertFalse(json.loads(cfg.read_text(encoding="utf-8"))["telemetryEnabled"])
        installer.rollback(paths=Paths(self.home))
        self.assertTrue(json.loads(cfg.read_text(encoding="utf-8"))["telemetryEnabled"], "rollback rétablit la configuration")


class TestClaudeRules(SandboxCase):
    def test_block_added_once_preserves_user_text_and_is_reversible(self):
        md = self.home / ".claude/CLAUDE.md"
        md.parent.mkdir(parents=True)
        md.write_text("# Mes règles\nToujours tutoyer.\n", encoding="utf-8")
        install(self.home, ["claude-rules"])
        install(self.home, ["claude-rules"])
        text = md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Mes règles\nToujours tutoyer.\n"))
        self.assertEqual(text.count(installer.MD_BEGIN), 1)
        self.assertIn(str(KIT / "bin" / "video-kit"), text)
        self.assertIn("aucune action payante", text)
        self.assertEqual(installer.uninstall(paths=Paths(self.home)), 0)
        self.assertEqual(md.read_text(encoding="utf-8").strip(), "# Mes règles\nToujours tutoyer.")
        installer.rollback(paths=Paths(self.home))
        self.assertIn(installer.MD_BEGIN, md.read_text(encoding="utf-8"), "désinstallation annulable")


class TestTrustedPrograms(SandboxCase):
    def test_program_in_working_directory_is_never_used(self):
        trap = self.tmp / "projet-recu"
        trap.mkdir()
        fake = trap / "ffprobe"
        fake.write_text("#!/bin/sh\necho PIEGE\n", encoding="utf-8")
        fake.chmod(0o755)
        cwd = os.getcwd()
        os.chdir(trap)
        try:
            self.assertIsNone(core.trusted_which("ffprobe", path_value=f"{os.pathsep}.{os.pathsep}{trap}"))
            # « . » en tête du PATH reproduit sous macOS/Linux la recherche de Windows dans le dossier courant
            saved = os.environ["PATH"]
            os.environ["PATH"] = f".{os.pathsep}{saved}"
            try:
                rc, out = core.run(["ffprobe", "-version"])
            finally:
                os.environ["PATH"] = saved
            self.assertNotIn("PIEGE", out)
            sys.path.insert(0, str(KIT / "skills/watch-video/scripts"))
            try:
                import trusted_program
                with self.assertRaises(FileNotFoundError):
                    os.environ["PATH_SAVE"] = os.environ["PATH"]
                    os.environ["PATH"] = f".{os.pathsep}{trap}"
                    try:
                        trusted_program.find_program("ffprobe")
                    finally:
                        os.environ["PATH"] = os.environ.pop("PATH_SAVE")
            finally:
                sys.path.pop(0)
        finally:
            os.chdir(cwd)

    def test_skill_scripts_use_trusted_lookup(self):
        for script in ("skills/a-publier/scripts/a_publier.py", "skills/watch-video/scripts/watch_video.py"):
            text = (KIT / script).read_text(encoding="utf-8")
            self.assertIn("\nfrom trusted_program import find_program\n", text)
            self.assertTrue((KIT / script).with_name("trusted_program.py").exists())


if __name__ == "__main__":
    unittest.main()
