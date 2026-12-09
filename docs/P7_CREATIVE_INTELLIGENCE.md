# Phase P7 — Creative Intelligence (`2.7.0-p7`)

Regroupe les modules 7 à 10 livrés sur `video-agent-os/p7-creative-intelligence` (tag `restore/pre-p8`).

## 1. Video Reverse Engineering (`tools/video_kit/reverse.py`, `video-kit analyser`)
- Produit un schéma versionné `VideoAnalysis` (plans, transitions `coupe_franche`/`fondu_probable`, luminance/saturation/contraste/palette, mouvement estimé, événements audio, sections narratives) en séparant strictement `observed_patterns` et `inferred_patterns` (aucune rétention ou métrique plateforme fabriquée).
- OCR optionnel (`--ocr` si `tesseract` présent) neutralisé par `sanitize_untrusted_text`.
- Produit une `CreativeRecipe` puis des reconstructions originales (`storyboard`, `ffmpeg`, `hyperframes`, `remotion`) accompagnées de l'interdiction explicite de copier une œuvre protégée.

## 2. Synchronisation musicale avancée (`tools/video_kit/beatsync.py`, `video-kit rythme`)
- Enveloppe d'attaques 3 bandes (100 Hz) en Python standard pur + autocorrélation pondérée anti-octave (prior log-normal 118 BPM) + suivi de battements par programmation dynamique d'Ellis + phase des temps forts + détection de changements de tempo, ruptures, drops et silences musicaux.
- 7 styles éditoriaux (`energique`, `cinematique`, `publicitaire`, `sportif`, `clip_musical`, `documentaire`, `calme`) respectant `min_plan_s`, la variété des clips, l'importance des plans et la respiration sur basse énergie.
- Benchmark `docs/benchmarks/p7-creative-intelligence.json` (7 genres synthétiques contrôlés) : corrige l'erreur d'octave de l'estimateur naïf sur `afro_108` (`107,39 BPM` erreur `0,61`, F1 `0,971` vs `214,77 BPM`), détecte le drop sur `electro_drop_128` et le changement de tempo sur `tempo_variable_96_132`. **Limite** : corpus synthétique (L4/L5), à valider sur enregistrements polyphoniques commerciaux autorisés.

## 3. Video Enhancement Engine (`tools/video_kit/enhance.py`, `video-kit ameliorer`)
- Moteurs FFmpeg vérifiés (`lanczos+cas`, `bicubic`, `minterpolate`, `deshake`/`vidstab`, `hqdn3d`, `nlmeans`, `eq`) et détection CLI optionnelle (`realesrgan-ncnn-vulkan`, `rife-ncnn-vulkan`).
- Prévisualisation courte (`--extrait N`), mesure du scintillement temporel et protection absolue des originaux (`safe_dest` + `.provenance.json`).
- Comparatif sur master 720p dégradé : `ffmpeg-lanczos-cas` obtient `VMAF 66,07` contre `63,80` en `bicubic` (médiane `0,600 s`, CV `4,7 %` sur 3 répétitions après warmup).

## 4. Veille GitHub structurée (`manifests/external-projects.json`)
- Inventaire élargi à `85` dépôts vérifiés via l'API GitHub (2026-12-08 / 2026-12-09) avec décisions explicites `ADOPT`, `ADAPT`, `REUSE_CONCEPT`, `INTEGRATE_AS_SERVICE`, `WATCH`, `DEFER`, `REJECT` (ex. `fish-speech`, `essentia` AGPL, `immich` AGPL, `electron` rejetés).
