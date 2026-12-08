# Mentions des composants tiers

Ce fichier liste les composants de tiers **redistribués dans ce dépôt** et leurs licences. Les outils seulement
installés (FFmpeg, Blender, Remotion…) sont listés dans `docs/LICENSE_AUDIT.md`. Vérifié le 2026-12-08.

## HyperFrames (HeyGen)
- Dossiers : `skills/hyperframes`, `hyperframes-core`, `hyperframes-animation`, `hyperframes-keyframes`,
  `hyperframes-audio`, `hyperframes-creative`, `hyperframes-cli`, `hyperframes-registry`, `hyperframes-studio`,
  `general-video`, `media-use`.
- Source : https://github.com/heygen-com/hyperframes (commit 0c2c424 du 2026-09-28 ; `media-use` au commit 2195db5,
  correspondant au CLI 0.8.87).
- Licence : Apache License 2.0 — texte complet : `third_party/licenses/hyperframes-LICENSE.txt`.
  Le projet amont ne publie pas de fichier NOTICE. Fichiers non modifiés par ce kit.
- Effets sonores (`media-use/audio/assets/sfx`, 19 MP3) : distribués par l'amont sous la même licence, sans
  provenance par fichier. À vérifier avant un usage commercial.

## Polices (dans `skills/hyperframes-creative/frame-presets/code-editorial/fonts/`)
- EB Garamond, Inter, JetBrains Mono : SIL Open Font License 1.1 — textes : `OFL-eb-garamond.txt`, `OFL-inter.txt`,
  `OFL-jetbrains-mono.txt` dans le même dossier.

## YouTube Marketing Skills
- Dossier : `skills/youtube-marketing`.
- Source : https://github.com/adityaarsharma/youtube-marketing-skills (copie manuelle, sans mécanisme de mise à jour).
- Licence : MIT — avis de copyright conservé dans `LICENCE-amont.txt`.

## Remotion best practices
- Dossier : `skills/remotion-best-practices`.
- Source : https://github.com/remotion-dev/skills (commit 937ffb3 du 2026-02-26).
- Licence : **aucune licence publiée par l'amont**. La redistribution n'est pas explicitement autorisée ;
  décision du propriétaire du dépôt requise (retirer le dossier et l'installer depuis l'amont, ou obtenir l'accord
  de Remotion). Voir `docs/LICENSE_AUDIT.md`.

## Code propre au kit
`skills/a-publier`, `skills/watch-video`, `tools/video_kit`, `bin/`, `install.sh`, `install.ps1`, `tests/`,
`manifests/` : pas encore de licence (décision du propriétaire).
