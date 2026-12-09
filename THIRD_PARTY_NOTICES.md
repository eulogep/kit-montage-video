# Mentions des composants tiers

Ce fichier liste les composants de tiers **redistribués dans ce dépôt** et leurs licences. Les outils seulement
installés (FFmpeg, Blender, Remotion, Piper, Kokoro…) sont détaillés dans `docs/LICENSE_AUDIT.md` et
`manifests/license-compliance.json`. Vérifié le 2026-12-09.

## HyperFrames (HeyGen)
- Dossiers : `skills/hyperframes`, `hyperframes-cli`, `hyperframes-registry`, `media-use`, `reverse-any-video`,
  `style-sampling`.
- Source : https://github.com/heygen-com/hyperframes, tag v0.10.25 (commit a3881de du 2026-12-08), CLI 0.10.25.
- Licence : Apache License 2.0 — texte complet : `third_party/licenses/hyperframes-LICENSE.txt`.
  Le projet amont ne publie pas de fichier NOTICE. Fichiers non modifiés par ce kit.
- `skills/a-publier/scripts/trusted_program.py` et `skills/watch-video/scripts/trusted_program.py` : copies de
  `skills/media-use/audio/scripts/trusted_program.py` (Apache-2.0) ; seule modification : deux lignes d'en-tête
  indiquant la provenance.
- **19 effets sonores MP3** (`skills/media-use/audio/assets/sfx/`) : sourcés depuis [Pixabay](https://pixabay.com/sound-effects/)
  selon `CREDITS.md` (licence **Pixabay Content License** : usage commercial et dérivé autorisé dans une vidéo,
  interdiction de revente isolée ; vérifier au cas par cas l'absence de conflit tiers avant diffusion commerciale).
- **LUT (`skills/media-use/luts/`)** : aucun `.cube` tiers redistribué dans le dépôt. Deux voies : `params` (génération
  locale déterministe `buildCube`) et CDN `https://static.heygen.ai/luts/` dont les conditions propres ne sont pas
  documentées (`UNKNOWN` tant que le client n'utilise pas `--local-only`).

## Polices (dans `skills/hyperframes/assets/frame-presets/code-editorial/fonts/`)
- EB Garamond, Inter, JetBrains Mono : SIL Open Font License 1.1 — textes : `OFL-eb-garamond.txt`, `OFL-inter.txt`,
  `OFL-jetbrains-mono.txt` dans le même dossier.

## YouTube Marketing Skills
- Dossier : `skills/youtube-marketing`.
- Source : https://github.com/adityaarsharma/youtube-marketing-skills (copie manuelle généralisée en P3).
- Licence : MIT — avis de copyright conservé dans `LICENCE-amont.txt`.

## Remotion best practices (résolution P6.1)
- Dossier : `skills/remotion-best-practices/SKILL.md`.
- Rédigée localement (**licence MIT** du kit). Les fichiers de règles copiés de `https://github.com/remotion-dev/skills`
  (dépôt sans licence publiée, `private: true`) ont été **retirés de la redistribution** en P6.1 et remplacés par le
  recours au serveur MCP officiel `@remotion/mcp` (ou installation manuelle directe par l'utilisateur depuis l'amont).
- L'utilisation de `@remotion/cli` reste soumise à la **Remotion License** (licence entreprise obligatoire au-delà de
  3 salariés).

## Code propre au kit
`skills/a-publier`, `skills/watch-video`, `skills/remotion-best-practices`, `tools/video_kit`, `tools/dev`,
`packaging/`, `bin/`, `install.sh`, `install.ps1`, `tests/`, `manifests/`, `memory/`, `checkpoints/`, `evidence/`,
`evolution/` : licence **MIT** (voir [LICENSE](LICENSE)).

## Catalogue de références créatives (pilote P7, PR #1)
- Fichier : `manifests/creative-references.json` (métadonnées seulement : identifiant, catégorie, tags, liens,
  indicateurs « partiel » et « recréation »).
- Dérivé de https://github.com/yihui-dev/awesome-opus5-5-videos (`data/videos.json`, commit
  92aee2f586ac0715cb3cbcb6384834f98a33383d du 2026-10-13). Licence **MIT** — avis conservé dans
  `third_party/licenses/awesome-opus5-5-videos-LICENSE.txt`.
- Aucun prompt, média ni code des créations référencées n'est redistribué ; leurs droits restent **inconnus**
  (`rights: unknown`) : une référence n'autorise aucune réutilisation.
