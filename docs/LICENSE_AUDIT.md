# Audit des licences

Vérifié le 2026-12-08 (API GitHub, fichiers LICENSE, métadonnées PyPI/Homebrew). Ceci n'est pas un avis juridique.

## 1. Le dépôt lui-même
**Licence MIT** ([LICENSE](../LICENSE), ajoutée le 2026-12-09). Couvre le code local du kit (`a-publier`,
`watch-video`, `tools/video_kit`, `packaging/`, `install.*`, `bin/`, `tests/`, `manifests/`). Les composants tiers
redistribués conservent leurs licences respectives (voir ci-dessous et `THIRD_PARTY_NOTICES.md`).

## 2. Composants redistribués dans le dépôt

| Composant | Licence | Obligations | Statut |
|---|---|---|---|
| Skills HyperFrames (6 dossiers, v0.10.25 depuis P1) | Apache-2.0 | joindre la licence (fait : `third_party/licenses/hyperframes-LICENSE.txt`) ; signaler les modifications (aucune) ; pas de NOTICE upstream | conforme |
| Polices dans hyperframes/assets/frame-presets (EB Garamond, Inter, JetBrains Mono) | SIL OFL 1.1 | garder le texte OFL (présent) ; ne pas vendre les polices seules | conforme |
| 19 MP3 d'effets sonores (media-use/audio/assets/sfx) | Pixabay Content License (`CREDITS.md`) | usage commercial/dérivé autorisé, attribution facultative, pas de revente isolée | **CONDITIONAL (documenté en P6)** |
| LUT de media-use | aucune LUT incluse : téléchargées à la demande depuis un CDN HeyGen (`luts/index.json`) | conditions du CDN non documentées (`UNKNOWN` hors distribution) | à vérifier avant usage commercial |
| `trusted_program.py` (copié dans a-publier et watch-video) | Apache-2.0 (HyperFrames) | mention de provenance en tête de fichier (fait) | conforme |
| youtube-marketing | MIT (Aditya Sharma) | garder l'avis de copyright (fait : `LICENCE-amont.txt`) | conforme |
| remotion-best-practices | MIT (clean-room P6 vers `@remotion/mcp`) | ancien dossier `rules/` supprimé sans réécrire l'historique ; verrou `kit_build_backend.py` | **résolu (`VERIFIED`, 0 bloquant distribué)** |

## 3. Composants installés (non redistribués)

| Composant | Licence | Point d'attention |
|---|---|---|
| FFmpeg (Homebrew) | GPL-3.0-or-later (build avec x264/x265) | utilisé en ligne de commande : pas d'obligation pour le kit ; redistribuer un binaire impliquerait la GPL |
| ffmpeg-full | GPL-3.0-or-later | idem |
| whisper.cpp, modèles Whisper | MIT | — |
| openai-whisper | MIT | — |
| yt-dlp, auto-editor | Unlicense | le téléchargement doit respecter les conditions des plateformes et le droit d'auteur |
| Node.js, gh | MIT | — |
| Python | PSF-2.0 | — |
| uv | Apache-2.0 OU MIT | — |
| espeak-ng | GPL-3.0-or-later | appelé en CLI |
| rubberband | GPL-2.0-or-later | appelé en CLI ; licence commerciale séparée si intégré dans un produit fermé |
| tesseract | Apache-2.0 | — |
| Blender | GPL-3.0-or-later | les fichiers produits appartiennent à l'utilisateur |
| OBS | GPL-2.0-or-later | — |
| **Remotion** (CLI, MCP) | **Remotion License** | gratuit pour particuliers et entreprises de **3 salariés ou moins** ; **licence entreprise obligatoire au-delà**, y compris pour un usage interne |
| HyperFrames CLI 0.10.25 | Apache-2.0 | rendu cloud, `reverse`, modèles de style : services HeyGen payants (HyperFrames Pro, crédits), soumis à leurs conditions |
| Kokoro-82M (modèle) | Apache-2.0 | — |
| kokoro-onnx | MIT | — |
| supertonic (paquet) | MIT ; **modèle OpenRAIL-M** | restrictions d'usage du modèle (pas d'usages interdits listés) ; dépôt archivé |
| PySceneDetect | BSD-3 ; opencv : Apache-2.0 | — |
| numpy, soundfile, pillow, requests, python-dotenv | BSD/MIT/MIT-CMU/Apache | — |
| elevenlabs, google-genai (SDK) | MIT, Apache-2.0 | l'usage des API est soumis aux conditions et tarifs des fournisseurs |
| parakeet-mlx, mlx | Apache-2.0 / MIT | — |

### Outils de développement (ni installés chez l'utilisateur, ni redistribués)
| Outil | Licence | Usage |
|---|---|---|
| OpenTimelineIO 0.18.1, otio-cmx3600-adapter, otio-fcpx-xml-adapter | Apache-2.0 | relire les exports du kit dans un environnement temporaire (validation) ; le kit écrit le format OTIO lui-même, sans dépendance |
| Voix système macOS (`say`) | licence macOS Tahoe 26, §2.F « Voices » : « personal, non-commercial use » ; publication, partage public et usage commercial exclus | fabriquer le corpus de mesure ; aucun fichier audio n'est livré (seuls les chiffres et le texte transcrit figurent dans `docs/benchmarks/`) |

### Utilisés par le kit sans être installés ni redistribués (P3)
| Élément | Licence | Ce que fait le kit | Statut |
|---|---|---|---|
| Voix système macOS (`say`), narration des maquettes de `video-kit realiser` | licence macOS §2.F (texte vérifié le 2026-12-09 dans https://www.apple.com/legal/sla/docs/macOSTahoe.pdf) | maquette locale seulement ; fichier marqué ; `a-publier` refuse de le ranger | **conforme si la maquette n'est pas publiée** ; publier exige une autre voix |
| ComfyUI | GPL-3.0 | appelé par HTTP (`video-kit generer`) ; ni copié, ni lié, ni installé | conforme (aucune redistribution) |
| Modèles utilisés dans ComfyUI (SDXL, Flux…) | variables (OpenRAIL++, licences non commerciales…) | choisis par l'utilisateur dans son workflow | **à vérifier par l'utilisateur avant tout usage commercial** ; la provenance de chaque fichier est notée |

## 4. Projets étudiés (non intégrés) — points bloquants
- **HunyuanVideo** : la licence Tencent « ne s'applique pas dans l'Union européenne, au Royaume-Uni et en Corée
  du Sud » → rejeté pour un utilisateur en France.
- **video2x** : AGPL-3.0 → seulement en processus séparé, jamais lié au code du kit.
- **ComfyUI** : GPL-3.0 → piloté par son API.
- **LTX-Video** : code Apache-2.0, **poids** sous licences séparées (OpenRAIL-M pour 0.9.5 ; LTX-2.x Community License).
- **pyannote** : code MIT, modèles à accès conditionné sur Hugging Face.
- **Audacity** / **lossless-cut** / **HandBrake** / **Natron** : applications GPL.
- **fishaudio/fish-speech** (`RESTRICTED`, Fish Audio Community License 1.0, plafond < 500 k$/an) et **MTG/essentia**, **immich-app/immich** (`AGPL-3.0`) : rejetés de l'intégration directe.

## 5. Contenus produits
Les licences des outils ne couvrent pas les **contenus** : musique (Content ID), images et vidéos de tiers,
voix clonées (consentement), marques. Règles du kit : musique libre de droits vérifiée ou générée ; jamais de
ressource protégée copiée lors d'une rétro-ingénierie ; mention « contenu modifié ou synthétique » sur YouTube.
