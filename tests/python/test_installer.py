"""Installation, idempotence, non-destruction, rollback, désinstallation (HOME isolé)."""
import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import KIT, LocalServer, SandboxCase

from video_kit import core, download, installer
from video_kit.core import Paths, resolve_profile, tree_hash


def install(home, comps, **kw):
    opts = installer.Options(only=comps, open_folder=False, **kw)
    return installer.Installer(opts, paths=Paths(home)).run()


class TestProfiles(unittest.TestCase):
    def test_every_profile_resolves(self):
        m = core.load_components()
        for name in m["profiles"]:
            comps = resolve_profile(m, name)
            self.assertEqual(len(comps), len(set(comps)), name)

    def test_diamond_inclusion_is_not_a_cycle(self):
        m = {"profiles": {"a": {"components": ["x"]}, "b": {"includes": ["a"]}, "c": {"includes": ["a"]},
                          "d": {"includes": ["b", "c"]}}, "components": {"x": {}}}
        self.assertEqual(resolve_profile(m, "d"), ["x"])

    def test_real_cycle_is_refused(self):
        m = {"profiles": {"a": {"includes": ["b"]}, "b": {"includes": ["a"]}}, "components": {}}
        with self.assertRaises(ValueError):
            resolve_profile(m, "a")

    def test_complet_is_superset_of_legacy_install(self):
        legacy = {"ffmpeg", "ffmpeg-full", "yt-dlp", "whisper-cpp", "openai-whisper", "node", "python", "uv",
                  "espeak-ng", "tesseract", "rubberband", "git", "gh", "blender", "obs", "claude-code",
                  "model-whisper-base", "model-whisper-turbo", "model-kokoro", "model-kokoro-voices",
                  "python-venv", "npm-hyperframes", "npm-remotion", "mcp-remotion-documentation"}
        self.assertTrue(legacy <= set(resolve_profile(core.load_components(), "complet")))

    def test_all_skills_installed_by_complet(self):
        m = core.load_components()
        comps = resolve_profile(m, "complet")
        skills = {s for c in comps if m["components"][c]["kind"] == "skills" for s in m["components"][c]["skills"]}
        on_disk = {p.name for p in (KIT / "skills").iterdir() if p.is_dir()}
        self.assertEqual(skills, on_disk)

    def test_no_floating_versions(self):
        m = core.load_components()
        for cid, c in m["components"].items():
            spec = c.get("spec") or " ".join(c.get("command", []))
            self.assertNotIn("@latest", spec, cid)
            if c["kind"] == "download":
                self.assertRegex(c["sha256"], r"^[0-9a-f]{64}$", cid)
                self.assertTrue(c["url"].startswith("https://"), cid)

    def test_python_lock_has_hashes(self):
        lock = (KIT / "manifests/python/requirements.lock").read_text(encoding="utf-8")
        pkgs = [l for l in lock.splitlines() if l and not l.startswith((" ", "#"))]
        self.assertGreater(len(pkgs), 10)
        self.assertEqual(lock.count("--hash=sha256:") >= len(pkgs), True)


class TestPlatformRequirements(SandboxCase):
    def _run_as(self, os_name):
        from video_kit.core import Platform
        manifest = core.load_components()
        manifest["components"]["outil-test"] = {"kind": "package", "required": True,
                                                "required_platforms": ["darwin", "linux"],
                                                "packages": {"brew": "x"}, "check": {"cmd": ["vk-outil-inexistant"]}}
        mpath = self.tmp / "c.json"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        plat = Platform()
        plat.os, plat.pm = os_name, "winget" if os_name == "win32" else "none"
        opts = installer.Options(only=["outil-test"], open_folder=False, manifest=mpath)
        inst = installer.Installer(opts, paths=Paths(self.home), plat=plat)
        return inst.run(), inst.results["outil-test"]["status"]

    def test_required_only_where_a_package_exists(self):
        self.assertEqual(self._run_as("win32"), (0, installer.MANUAL))
        self.assertEqual(self._run_as("darwin"), (2, installer.FAILED))


class TestDownload(SandboxCase):
    def setUp(self):
        super().setUp()
        self.srv_root = self.tmp / "srv"
        self.srv_root.mkdir()
        self.payload = os.urandom(300_000)
        (self.srv_root / "m.bin").write_bytes(self.payload)
        self.sha = hashlib.sha256(self.payload).hexdigest()
        self.srv = LocalServer(self.srv_root)

    def tearDown(self):
        self.srv.close()
        super().tearDown()

    def test_good_download(self):
        dest = self.tmp / "out" / "m.bin"
        download.verified_download(f"{self.srv.url}/m.bin", dest, self.sha, len(self.payload))
        self.assertEqual(dest.read_bytes(), self.payload)

    def test_bad_hash_leaves_no_file(self):
        dest = self.tmp / "out" / "m.bin"
        with self.assertRaises(download.IntegrityError):
            download.verified_download(f"{self.srv.url}/m.bin", dest, "0" * 64, len(self.payload))
        self.assertFalse(dest.exists())
        self.assertEqual(list((self.tmp / "out").iterdir()), [], "aucun fichier partiel")

    def test_bad_size(self):
        with self.assertRaises(download.IntegrityError):
            download.verified_download(f"{self.srv.url}/m.bin", self.tmp / "x.bin", self.sha, 1)

    def test_plain_http_refused(self):
        with self.assertRaises(ValueError):
            download.verified_download("http://example.com/x", self.tmp / "x", self.sha)

    def test_download_component_and_corrupted_replacement(self):
        manifest = core.load_components()
        manifest["components"]["model-test"] = {"kind": "download", "required": True,
                                                "url": f"{self.srv.url}/m.bin", "dest": "{models}/m.bin",
                                                "size": len(self.payload), "sha256": self.sha}
        mpath = self.tmp / "components.json"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        dest = self.home / ".claude/models/m.bin"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"corrompu")
        rc = install(self.home, ["model-test"], manifest=mpath)
        self.assertEqual(rc, 0)
        self.assertEqual(dest.read_bytes(), self.payload)
        backups = list((self.home / ".claude/video-kit/backups").rglob("m.bin"))
        self.assertEqual([b.read_bytes() for b in backups], [b"corrompu"], "l'ancien fichier est mis de côté")

    def test_failed_required_download_gives_nonzero_exit(self):
        manifest = core.load_components()
        manifest["components"]["model-test"] = {"kind": "download", "required": True,
                                                "url": f"{self.srv.url}/m.bin", "dest": "{models}/m.bin",
                                                "size": len(self.payload), "sha256": "f" * 64}
        mpath = self.tmp / "components.json"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(install(self.home, ["model-test"], manifest=mpath), 2)


class TestSkillsInstall(SandboxCase):
    def test_install_idempotent_and_exact(self):
        self.assertEqual(install(self.home, ["skills-core"]), 0)
        for name in ("a-publier", "watch-video"):
            self.assertEqual(tree_hash(self.home / ".claude/skills" / name), tree_hash(KIT / "skills" / name))
        state = json.loads((self.home / ".claude/video-kit/state.json").read_text(encoding="utf-8"))
        n_actions = len(state["transactions"][-1]["actions"])
        self.assertEqual(install(self.home, ["skills-core"]), 0)
        state = json.loads((self.home / ".claude/video-kit/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["transactions"][-1]["actions"], [], "2e passage : aucune action")
        self.assertGreater(n_actions, 0)

    def test_skill_modified_outside_kit_is_kept(self):
        install(self.home, ["skills-core"])
        md = self.home / ".claude/skills/watch-video/SKILL.md"
        md.write_text(md.read_text(encoding="utf-8") + "\n# modifié par l'utilisateur\n", encoding="utf-8")
        install(self.home, ["skills-core"])
        self.assertIn("modifié par l'utilisateur", md.read_text(encoding="utf-8"))

    def test_force_replaces_with_backup_outside_skills_dir(self):
        install(self.home, ["skills-core"])
        md = self.home / ".claude/skills/watch-video/SKILL.md"
        md.write_text("version utilisateur", encoding="utf-8")
        install(self.home, ["skills-core"], force=True)
        self.assertNotEqual(md.read_text(encoding="utf-8"), "version utilisateur")
        saved = list((self.home / ".claude/video-kit/backups").rglob("watch-video/SKILL.md"))
        self.assertEqual([p.read_text(encoding="utf-8") for p in saved], ["version utilisateur"])
        self.assertFalse(any(".bak" in p.name for p in (self.home / ".claude/skills").iterdir()))

    def test_legacy_bak_dirs_are_moved_out(self):
        legacy = self.home / ".claude/skills/hyperframes.bak.1700000000"
        legacy.mkdir(parents=True)
        (legacy / "SKILL.md").write_text("---\nname: hyperframes\ndescription: x\n---\n", encoding="utf-8")
        install(self.home, ["skills-core"])
        self.assertFalse(legacy.exists())
        self.assertTrue(list((self.home / ".claude/video-kit/backups").rglob("hyperframes.bak.1700000000")))

    def test_a_publier_index_stays_in_sandbox(self):
        os.environ.pop("A_PUBLIER_DIR")
        install(self.home, ["skills-core"])
        self.assertTrue((self.home / "Downloads/A-PUBLIER/LISEZ-MOI.md").exists())


class TestShellProfile(SandboxCase):
    @unittest.skipIf(os.name == "nt", "Windows : l'installeur ne modifie aucun profil shell (étape « shell-profile » ignorée, voir docs/INSTALLATION.md)")
    def test_block_added_legacy_line_migrated_and_idempotent(self):
        rc = self.home / ".zshrc"
        original = 'export FOO=1\nexport PATH="/opt/homebrew/opt/ffmpeg-full/bin:$PATH"  # ffmpeg-full (kit montage vidéo)\n'
        rc.write_text(original, encoding="utf-8")
        install(self.home, ["shell-profile"])
        text = rc.read_text(encoding="utf-8")
        self.assertIn(installer.BLOCK_BEGIN, text)
        self.assertIn("export FOO=1", text)
        self.assertNotIn("# ffmpeg-full (kit montage vidéo)", text, "ancienne ligne migrée dans le bloc")
        self.assertIn("HYPERFRAMES_NO_TELEMETRY=1", text)
        install(self.home, ["shell-profile"])
        self.assertEqual(rc.read_text(encoding="utf-8"), text)
        self.assertEqual(rc.read_text(encoding="utf-8").count(installer.BLOCK_BEGIN), 1)

    @unittest.skipIf(os.name == "nt", "Windows : l'installeur ne modifie aucun profil shell (étape « shell-profile » ignorée, voir docs/INSTALLATION.md)")
    def test_telemetry_flag_keeps_telemetry(self):
        install(self.home, ["shell-profile"], telemetry=True)
        self.assertNotIn("HYPERFRAMES_NO_TELEMETRY", (self.home / ".zshrc").read_text(encoding="utf-8"))


    @unittest.skipUnless(os.name == "nt", "comportement propre à Windows")
    def test_windows_leaves_shell_profiles_untouched(self):
        install(self.home, ["shell-profile"])
        for name in (".zshrc", ".bashrc", ".bash_profile"):
            self.assertFalse((self.home / name).exists(), name)


class TestRollbackUninstall(SandboxCase):
    def test_rollback_restores_previous_state_without_deleting(self):
        rc = self.home / ".zshrc"
        rc.write_text("export FOO=1\n", encoding="utf-8")
        legacy = self.home / ".claude/skills/old.bak.123"
        legacy.mkdir(parents=True)
        install(self.home, ["skills-core", "shell-profile"])
        md = self.home / ".claude/skills/watch-video/SKILL.md"
        md.write_text("modif après installation", encoding="utf-8")
        self.assertEqual(installer.rollback(paths=Paths(self.home)), 0)
        self.assertEqual(rc.read_text(encoding="utf-8"), "export FOO=1\n")
        self.assertTrue(legacy.exists(), "ancienne sauvegarde remise en place")
        self.assertFalse((self.home / ".claude/skills/watch-video").exists())
        kept = list((self.home / ".claude/video-kit/backups").rglob("watch-video/SKILL.md"))
        self.assertEqual([p.read_text(encoding="utf-8") for p in kept], ["modif après installation"],
                         "le rollback ne détruit pas les modifications")
        self.assertEqual(installer.rollback(paths=Paths(self.home)), 0, "rien d'autre à annuler")

    def test_rollback_of_forced_update_restores_user_version(self):
        install(self.home, ["skills-core"])
        md = self.home / ".claude/skills/watch-video/SKILL.md"
        md.write_text("version utilisateur", encoding="utf-8")
        install(self.home, ["skills-core"], force=True)
        installer.rollback(paths=Paths(self.home))
        self.assertEqual(md.read_text(encoding="utf-8"), "version utilisateur")

    def test_uninstall_keeps_modified_skills_and_is_reversible(self):
        install(self.home, ["skills-core", "shell-profile"])
        md = self.home / ".claude/skills/a-publier/SKILL.md"
        md.write_text("perso", encoding="utf-8")
        self.assertEqual(installer.uninstall(paths=Paths(self.home)), 0)
        self.assertFalse((self.home / ".claude/skills/watch-video").exists())
        self.assertEqual(md.read_text(encoding="utf-8"), "perso", "skill modifiée conservée")
        if os.name == "nt":  # aucun profil shell n'est écrit sous Windows
            self.assertFalse((self.home / ".zshrc").exists())
        else:
            self.assertNotIn(installer.BLOCK_BEGIN, (self.home / ".zshrc").read_text(encoding="utf-8"))
        installer.rollback(paths=Paths(self.home))
        self.assertTrue((self.home / ".claude/skills/watch-video/SKILL.md").exists(), "désinstallation annulable")

    def test_uninstall_dry_run_changes_nothing(self):
        install(self.home, ["skills-core"])
        before = tree_hash(self.home / ".claude/skills")
        installer.uninstall(paths=Paths(self.home), dry_run=True)
        self.assertEqual(tree_hash(self.home / ".claude/skills"), before)


class TestCli(SandboxCase):
    def _cli(self, *args):
        env = {**os.environ, "PYTHONPATH": str(KIT / "tools")}
        return subprocess.run([sys.executable, "-m", "video_kit", *args], capture_output=True, text=True, env=env, encoding="utf-8")

    def test_dry_run_creates_nothing(self):
        r = self._cli("install", "--profil", "complet", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_registry_consistent(self):
        r = self._cli("registry")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_generated_docs_are_up_to_date(self):
        from video_kit.registry import render_external, render_markdown
        self.assertEqual((KIT / "docs/SKILLS_REGISTRY.md").read_text(encoding="utf-8"), render_markdown(),
                         "relancer : bin/video-kit registry --write-docs")
        self.assertEqual((KIT / "docs/REPOSITORY_AUDIT.md").read_text(encoding="utf-8"), render_external())

    def test_uninstall_refuses_without_confirmation_when_not_a_tty(self):
        r = subprocess.run([sys.executable, "-m", "video_kit", "uninstall"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": str(KIT / "tools")}, encoding="utf-8")
        self.assertEqual(r.returncode, 2)

    def test_uninstall_refuses_when_tty_stdin_hits_eof(self):
        # Sous Windows, NUL passe pour un terminal : isatty() vrai, puis fin de fichier à la lecture.
        import io
        from unittest import mock
        from video_kit import cli

        class FakeTty(io.StringIO):
            def isatty(self):
                return True

        with mock.patch.object(sys, "stdin", FakeTty("")), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            rc = cli.main(["uninstall"])
        self.assertEqual(rc, 2)
        self.assertIn("Refusé", out.getvalue())

    def test_doctor_json(self):
        r = self._cli("doctor", "--json", "--profil", "minimal")
        rep = json.loads(r.stdout)
        self.assertIn(rep["exit_code"], (0, 1, 2))
        self.assertEqual(r.returncode, rep["exit_code"])


if __name__ == "__main__":
    unittest.main()
