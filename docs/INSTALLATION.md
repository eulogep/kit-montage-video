# Installation

## En bref
```bash
git clone https://github.com/imraninho366/kit-montage-video.git ~/kit-montage-video
cd ~/kit-montage-video
./install.sh --dry-run          # voir ce qui sera installé, sans rien modifier
./install.sh                    # profil « complet » (comme avant)
```
Windows (PowerShell) : `powershell -ExecutionPolicy Bypass -File .\install.ps1` (**non testé**, voir plus bas).

## Profils
| Profil | Pour qui | Contenu principal |
|---|---|---|
| `minimal` | analyser et monter simplement | ffmpeg, yt-dlp, whisper.cpp + modèle base, Node, skills a-publier et watch-video |
| `standard` | = ancien `--no-extras` | minimal + ffmpeg-full, outils audio/OCR, modèle Whisper précis, HyperFrames, Remotion, MCP |
| `montage` | coupe des silences, scènes | minimal + ffmpeg-full, venv Python (auto-editor, scenedetect) |
| `motion` | motion design | minimal + skills HyperFrames/Remotion, CLI épinglés, MCP Remotion |
| `audio` | voix locales | minimal + venv, modèles Kokoro |
| `analyse` | analyse vidéo | minimal + OCR, modèle Whisper précis, scenedetect |
| `ia` | fournisseurs distants | minimal + SDK ElevenLabs/Gemini (aucun appel sans clé) |
| `complet` | tout | tous les profils + Blender + OBS |

`bin/video-kit profiles` affiche la liste exacte des composants de chaque profil.

## Commandes
| Commande | Effet |
|---|---|
| `bin/video-kit install --profil P [--dry-run] [--force] [--telemetrie] [--autoriser-sudo]` | installe (idempotent) |
| `bin/video-kit update [--verifier-upstream]` | réapplique les versions épinglées du kit (après `git pull`) ; affiche les versions plus récentes sans les installer |
| `bin/video-kit doctor [--integrite] [--json]` | diagnostic ; `--integrite` recalcule les SHA-256 des modèles |
| `bin/video-kit status` | profil installé, skills gérées, dernières transactions |
| `bin/video-kit rollback [--liste] [--transaction ID]` | annule la dernière installation (voir `ROLLBACK.md`) |
| `bin/video-kit uninstall [--modeles] [--paquets] [--dry-run]` | retire ce que le kit a installé |
| `bin/video-kit benchmark [--repetitions N --warmup \| --comparer a.json b.json]` | mesures répétées (médiane, écart-type, CV%, VMAF) et détection de régressions |
| `bin/video-kit qc fichier.mp4 [--brief youtube\|shorts\|tiktok\|brief.json] [--srt fichier.srt] [--reference master.mov]` | contrôle qualité (+ palette de marque, VMAF/SSIM/PSNR) |
| `bin/video-kit sbom [--profil P] [--verifier] [--provenance] [--sortie sbom.cdx.json]` | nomenclature CycloneDX 1.5 et audit des licences |
| `bin/video-kit package --wheel dist/ \| --homebrew formule.rb --url … --sha256 …` | construire le paquet `pip`/`pipx` ou générer une formule Homebrew |

## Installer `video-kit` globalement (`pipx` / `pip` / Homebrew)
Le paquet Python utilise un backend PEP 517 embarqué sans dépendance (`packaging/kit_build_backend.py`) qui inclut `manifests/`, `skills/` et `third_party/` :
```bash
pipx install .                                    # ou :
pip install --no-build-isolation --no-deps .      # hors ligne, Python 3.9+
```
Formule Homebrew pour un tap : `packaging/homebrew/video-kit.rb` (générée par `video-kit package --homebrew`, non publiée sur un tap tant que le propriétaire n'a pas créé de release).

Codes de sortie : 0 = tout va bien ; 1 = composants optionnels en échec ou alertes ; 2 = composant obligatoire en échec
ou point critique. Le message final ne dit « terminée et vérifiée » que si c'est vrai.

## Ce que l'installation garantit
- **Idempotente** : relancer ne change rien si tout est conforme (mesuré : 0,53 s, 0 action).
- **Non destructive** : une skill modifiée par vous ou mise à jour par `npx hyperframes skills update` n'est pas
  écrasée (`--force` pour la remplacer, avec sauvegarde) ; les sauvegardes vont dans `~/.claude/video-kit/backups/`,
  jamais dans `~/.claude/skills` (où Claude les chargerait en double).
- **Vérifiable** : modèles contrôlés par taille et SHA-256 ; paquets Python par empreintes ; chaque outil revérifié.
- **Réversible** : chaque action est journalisée dans `~/.claude/video-kit/state.json`.
- **Reproductible** : npm et Python épinglés ; Homebrew/apt/winget ne permettent pas d'épingler (version testée notée).

## Plateformes
| Plateforme | Statut | Remarques |
|---|---|---|
| macOS Apple Silicon | **testé** (macOS 26.2) | Homebrew dans `/opt/homebrew` |
| macOS Intel | non testé | Homebrew dans `/usr/local` (détecté). **Homebrew ne publie plus de binaires Intel** pour ffmpeg, ffmpeg-full, yt-dlp (vérifié sur l'API Homebrew le 2026-12-08) : compilation depuis les sources, très longue. Alternative : profil `minimal` et binaires officiels de FFmpeg/whisper.cpp. Blender 5.x : vérifier la compatibilité. |
| Linux (apt/dnf, ou Homebrew) | non testé (CI ubuntu prévue) | `sudo` jamais lancé sans `--autoriser-sudo` : sinon la commande à lancer est affichée. whisper.cpp : via Homebrew pour Linux ou binaires officiels. |
| Windows 10/11 | **non testé** | `install.ps1` installe Python via winget puis lance video-kit (paquets winget). whisper.cpp n'a pas de paquet winget : watch-video fonctionne sans transcription tant qu'il n'est pas installé à la main. Pas de bloc de profil shell. |
| WSL | non testé | suivre le chemin Linux. |

## Après l'installation
Plugins optionnels, à taper dans Claude Code :
```
/plugin marketplace add DojoCodingLabs/remotion-superpowers
/plugin install remotion-superpowers@remotion-superpowers
```
TwelveLabs et Replicate (dans ce plugin) sont payants. ECC n'est plus recommandé par défaut
(voir `docs/SKILLS_REGISTRY.md`).

## Télémétrie et version de HyperFrames
Par défaut le kit ajoute `HYPERFRAMES_NO_TELEMETRY=1` et `REMOTION_DISABLE_TELEMETRY=1` dans un bloc délimité de `~/.zshrc` (ou `~/.bashrc`) et lance
`hyperframes telemetry disable` (réglage persistant dans `~/.hyperframes/config.json`, sauvegardé avant). Pour garder
la télémétrie : `--telemetrie`. Le même bloc fixe `HYPERFRAMES_STANDALONE_CLI_VERSION` : sans lui, les skills
HyperFrames lanceraient la dernière version publiée du CLI au lieu de celle testée avec elles. Sous Windows (pas de
bloc de profil) : définir cette variable dans les variables d'environnement de l'utilisateur.

## Règles globales pour Claude
Le composant `claude-rules` (dans tous les profils) ajoute un bloc délimité à `~/.claude/CLAUDE.md` :
argent, envois, publication, vérité, originaux. Le reste du fichier n'est pas touché ; copie de sauvegarde avant
écriture ; retiré par `uninstall`, annulé par `rollback`.

## Mise à jour depuis une version antérieure du kit
`git pull` puis `bin/video-kit update`. Les skills installées par une ancienne version (même par l'ancien
`install.sh`, sans état) sont reconnues par leur empreinte (`manifests/skills-history.json`) et mises à jour ; les
7 skills que HyperFrames a retirées (`hyperframes-core`, `-animation`, `-keyframes`, `-creative`, `-studio`, `-audio`,
`general-video`) sont mises de côté. Une skill **modifiée par vous** n'est jamais touchée sans `--force`.
