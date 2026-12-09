# Mentions des composants tiers

Ce fichier liste les composants de tiers **redistribués dans ce dépôt** et leurs licences. Les outils seulement
installés (FFmpeg, Blender, Remotion…) sont listés dans `docs/LICENSE_AUDIT.md`. Vérifié le 2026-12-08.

## HyperFrames (HeyGen)
- Dossiers : `skills/hyperframes`, `hyperframes-cli`, `hyperframes-registry`, `media-use`, `reverse-any-video`,
  `style-sampling`.
- Source : https://github.com/heygen-com/hyperframes, tag v0.10.25 (commit a3881de du 2026-12-08), CLI 0.10.25.
- Licence : Apache License 2.0 — texte complet : `third_party/licenses/hyperframes-LICENSE.txt`.
  Le projet amont ne publie pas de fichier NOTICE. Fichiers non modifiés par ce kit.
- `skills/a-publier/scripts/trusted_program.py` et `skills/watch-video/scripts/trusted_program.py` : copies de
  `skills/media-use/audio/scripts/trusted_program.py` (Apache-2.0) ; seule modification : deux lignes d'en-tête
  indiquant la provenance.
- Effets sonores et polices éventuellement inclus dans `media-use` et `hyperframes/assets` : distribués par l'amont
  sous la même licence, sans provenance par fichier pour les sons. À vérifier avant un usage commercial.

## Polices (dans `skills/hyperframes/assets/frame-presets/code-editorial/fonts/`)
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
`skills/a-publier`, `skills/watch-video`, `tools/video_kit`, `packaging/`, `bin/`, `install.sh`, `install.ps1`, `tests/`,
`manifests/` : licence **MIT** (voir [LICENSE](LICENSE)).


## Creative reference catalog (P7 pilot)
Metadata derived from https://github.com/yihui-dev/awesome-opus5-5-videos at 92aee2f586ac0715cb3cbcb6384834f98a33383d. MIT notice: `third_party/licenses/awesome-opus5-5-videos-LICENSE.txt`. Third-party creative works and prompts are not redistributed; their rights remain unverified.
