# État du projet Video Agent OS (EMP V1.0)

- **Branche de référence avant P6** : `main` @ `f70b434` (tag `restore/pre-p6`, version `2.5.0-p5`)
- **Branche active finale P8** : `video-agent-os/p8-professional-studio` (version `3.1.0-p8`, tags `restore/pre-p6`, `restore/pre-p7`, `restore/pre-p8`, `restore/pre-p8-1`)
- **Dernière vérification complète (2026-12-09)** :
  - Python 3.15.2 (`/opt/homebrew/bin/python3`) : **198/198 réussis** (`skipped=1`)
  - Python 3.9.6 (`/usr/bin/python3`) : **198/198 réussis** (`skipped=1`)
  - `./tests/run_all.sh` : Python **198/198** (`skipped=1`), Node **455/498** (39 échecs amont documentés dans `tests/known-failures.json`)
  - Mutations P6–P8 (`tools/dev/mutate_p6_p8.py`) : **10/10 tuées (100,0 %, 0 survivant)**
  - Conformité Multi-NLE : **13/13** round-trip OTIO/EDL/FCPXML/MLT + **6/6** rendus conformes FFmpeg L5 (`evidence/compatibility/nle-conform-l5.json`)
  - Studio E2E + Chrome : **10/10 étapes** (`1,013 s`), WCAG AA **14/14**, **3 captures PNG** (`evidence/visual-reviews/`)
  - CI GitHub Actions (`f70b434` sur `main`) : run `48228627539` (`macos-latest` + `ubuntu-latest`) = `success` ; job Windows ajouté dans `.github/workflows/ci.yml` (en attente de push propriétaire)
- **Matériel de référence** : macOS 26.2 arm64, Apple M1 (8 cœurs CPU, 7 GPU Metal 4), 16 Go RAM unifiée, workspace sur volume exFAT (`WISSAL LRC`, espace dans le chemin, 232,6 Go libres).
- **Outils absents localement (blocages assumés honnêtement)** : `claude`, `codex`, `opencode`, `DaVinci Resolve`, `ComfyUI` serveur live, `blender`, `tesseract`, `espeak-ng`, `piper`, `realesrgan-ncnn-vulkan`, `rife-ncnn-vulkan`, machine Windows physique.

## Cartographie de l'existant (Fonctionnalité → Commande → Module → Dépendance → Test → Doc → Risque → Preuve)
Voir aussi `docs/ARCHITECTURE.md`, `manifests/capabilities.json` et `docs/TEST_REPORT.md`.

| Fonctionnalité | Commande CLI | Module Python / Script | Dépendance externe | Tests | Documentation | Risque résiduel | Niveau de preuve |
|---|---|---|---|---|---|---|---|
| Installation / rollback / doctor | `video-kit install\|rollback\|doctor` | `installer.py`, `doctor.py`, `download.py` | Homebrew/apt/winget, uv, npm | `test_installer.py` | `INSTALLATION.md`, `ROLLBACK.md` | Windows réel non testé physiquement | L4–L5 (POSIX/CI), L2 (win32) |
| Planificateur & fiabilité EAES | `video-kit plan`, `video-kit fiabilite` | `planner.py`, `reliability.py` | Aucune (stdlib) | `test_p1.py`, `test_p6.py` | `ARCHITECTURE.md` | Routage par mots-clés hors LLM | L5 |
| Mémoire & coûts | `video-kit memoire`, `video-kit budget`, `video-kit jobs` | `memory.py`, `costs.py`, `jobs.py` | SQLite (stdlib) | `test_p1.py`, `test_p4.py`, `test_p6.py` | `USER_GUIDE.md` | Tarifs API externes déclaratifs | L5 |
| Projets & espace client | `video-kit projet`, `video-kit client` | `project.py`, `workspace.py` | `ffprobe`, `ffmpeg` | `test_p1.py`, `test_p8.py` | `WORKFLOWS.md` | Permissions POSIX ignorées sur exFAT (compensé par SHA-256) | L5 |
| Montage intelligent & timeline | `video-kit montage`, `video-kit sous-titres`, `video-kit resolve` | `editing.py`, `timeline.py`, `captions.py`, `workflows.py`, `resolve.py` | `ffmpeg`, `whisper-cli` | `test_p2.py`, `test_p6.py` | `WORKFLOWS.md`, `BENCHMARKS.md` | Import GUI Resolve non testé (Logiciel absent) | L5 (FFmpeg), L4 (OTIO/EDL/FCPXML) |
| Audio & Voice Studio | `video-kit audio`, `video-kit voix` | `audio.py`, `voices.py` | `ffmpeg`, (`kokoro-onnx`/`piper`/`say`) | `test_p2.py`, `test_p3.py`, `test_p6.py` | `LICENSE_AUDIT.md`, `BENCHMARKS.md` | Écoute humaine Imran en attente | L5 (DSP/`say`), L4 (Kokoro/Piper sans poids locaux) |
| Réalisateur & ComfyUI | `video-kit realiser`, `video-kit generer` | `director.py`, `generation.py`, `colors.py` | `ffmpeg`, ComfyUI HTTP | `test_p3.py`, `test_p6.py` | `WORKFLOWS.md`, `SECURITY.md` | Pas de serveur ComfyUI réel local ; pas de `drawtext` | L5 (rendu), L4 (ComfyUI simulé) |
| Qualité perceptuelle & QC | `video-kit qc`, `video-kit benchmark` | `qc.py`, `quality.py`, `bench.py` | `ffmpeg` (`libvmaf`, `ssim`, `psnr`, `ebur128`) | `test_p4.py`, `test_p6.py` | `TEST_REPORT.md`, `BENCHMARKS.md` | Pas d'OCR intégré des sous-titres brûlés | L5 |
| Licences, SBOM & packaging | `video-kit sbom`, `video-kit conformite`, `video-kit package` | `sbom.py`, `compliance.py`, `packaging_tool.py` | `brew` (opt.), `pip`/`pipx` | `test_p4.py`, `test_p6.py` | `LICENSE_AUDIT.md` | Modèles ComfyUI utilisateurs à vérifier au cas par cas | L5 |
| Tableau de bord & Studio UI | `video-kit tableau`, `video-kit studio` | `dashboard.py`, `studio.py` | Navigateur local | `test_p5.py`, `test_p8.py` | `ARCHITECTURE.md` | Validation ergonomie par Imran en attente | L5 |
| Watch Video & Reverse Eng. | `watch_video.py`, `video-kit analyser` | `watch_video.py`, `reverse.py` | `ffmpeg`, `whisper-cli`, (`tesseract`) | `test_media.py`, `test_p7.py` | `WORKFLOWS.md` | OCR non testé (`tesseract` absent) | L5 (FFmpeg), L2 (OCR) |
| Beat Sync & Video Enhance | `video-kit rythme`, `video-kit ameliorer` | `beatsync.py`, `enhance.py` | `ffmpeg`, (`realesrgan`/`rife` opt.) | `test_p7.py` | `BENCHMARKS.md` | Binaires neuronaux NCNN absents localement | L5 (FFmpeg), L4 (mock NCNN) |
| Multi-agents & validation | `video-kit agents`, `video-kit mcp-serveur`, `video-kit validation` | `agents.py`, `mcp_server.py`, `validation.py` | JSON-RPC stdio (`claude`/`codex`/`opencode`) | `test_p8.py` | `MCP_REGISTRY.md`, `GUIDE_IMRAN.md` | `codex` / `opencode` / `claude` absents de cette machine | L4 |
