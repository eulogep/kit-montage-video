# Phase P6 — Production Readiness (`2.6.0-p6`)

Regroupe les modules 1 à 6 livrés sur `video-agent-os/p6-production-readiness` (tag `restore/pre-p7`).

## 1. Conformité licences (`tools/video_kit/compliance.py`, `manifests/license-compliance.json`)
- Audit des composants tiers selon les statuts `VERIFIED`, `CONDITIONAL`, `UNKNOWN`, `RESTRICTED`, `BLOCKED` (`UNKNOWN` n'autorise jamais un usage commercial).
- Retrait de `skills/remotion-best-practices/rules/` (issu du dépôt privé sans licence `remotion-dev/skills`) sans réécriture de l'historique Git ; remplacement clean-room MIT pointant vers `@remotion/mcp` + verrou de non-régression dans `packaging/kit_build_backend.py`.
- Documentation exacte de provenance : `skills/media-use/audio/assets/sfx/CREDITS.md` (`CONDITIONAL` — licence Pixabay Content) et Fish Speech Community License 1.0 (`RESTRICTED` < 500 k$/an).

## 2. Voice Studio FR/EN (`tools/video_kit/voices.py`, `manifests/voice-providers.json`)
- Fournisseurs enregistrés de manière interchangeable (`kokoro-onnx`, `piper`, `say`, `openai-tts`, `elevenlabs`), lexique de prononciation et pauses par paragraphes.
- Marquage technique `video-kit:voix:<id>:<statut>` vérifié par `skills/a-publier/scripts/a_publier.py` : aucune voix de maquette macOS `say` (`RESTRICTED`) ou sans preuve de droits ne passe en livraison commerciale.
- Clonage vocal bloqué sans preuve explicite de consentement ; fournisseurs distants bloqués sans `--confirmer` et budget suffisant.
- **Limite honnête** : les poids locaux Kokoro ONNX / Piper et l'écoute humaine d'Imran ne sont pas encore exécutés sur ce poste (`NOT_TESTED`, L4).

## 3. Corpus médias réels & QC étendu (`tools/video_kit/corpus.py`, `tools/video_kit/qc.py`)
- Manifestes SHA-256 séparant explicitement `calibration` et `validation` afin de ne pas sur-ajuster les paramètres sur le jeu de test.
- `qc.py` étendu avec contrôles structurés (`PASS`, `WARNING`, `FAIL`, `NOT_APPLICABLE`, `NOT_TESTED` — jamais assimilé à `PASS`), `--commercial` et dérogations horodatées explicites (`--derogation`).

## 4. Compatibilité Windows & DaVinci Resolve (`install.ps1`, `.github/workflows/ci.yml`, `resolve.py`, `timeline.py`)
- `core.py` étendu pour la RAM Windows (`GlobalMemoryStatusEx`) et terminaison d'arbre (`taskkill /F /T /PID`) ; `timeline.py` supporte `file:///C:/...` et UNC, timecodes non nuls, vitesse et relocalisation.
- Suite de conformité syntaxique OTIO / EDL / FCPXML (11 cas dans `resolve.py`, parseur XML `HTMLParser` tolérant l'environnement Python 3.15).
- **Limites honnêtes** : CI Windows configurée mais exécution Windows physique et import direct dans DaVinci Resolve GUI restent `NOT_TESTED` (`L4`).

## 5. ComfyUI durci (`tools/video_kit/generation.py`, `manifests/comfyui-workflows.json`)
- Registre de workflows (`txt2img`, `img2img`, `broll`, `thumbnail`, `img2vid`), empreinte SHA-256 du graphe, pré-vérification RAM/budget, file `/queue`, annulation `/interrupt` et cache opt-in (`--cache`).
- **Limite honnête** : validé contre un serveur HTTP simulé en Python (`SIMULATED`, `L4`), aucun serveur ComfyUI/GPU réel testé localement.
