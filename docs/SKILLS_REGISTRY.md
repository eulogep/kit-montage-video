# Registre des skills

> Fichier généré par `python3 -m tools.video_kit registry --write-docs` depuis `manifests/skills.json`
> et `manifests/components.json`. Ne pas modifier à la main. Vérifié le 2026-12-08.

## Vue d'ensemble

| Skill | Origine | Licence | Composant (profils) | Réseau | Coût |
|---|---|---|---|---|---|
| `a-publier` | locale | à définir par le propriétaire du dépôt | `skills-core` (minimal, standard, montage, motion, audio, analyse, ia, complet) | aucun | gratuit |
| `general-video` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | aucun | gratuit |
| `hyperframes` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | npm ; télémétrie (désactivée par le kit) | gratuit en local ; rendu cloud HeyGen optionnel payant |
| `hyperframes-animation` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | aucun | gratuit |
| `hyperframes-audio` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | aucun | gratuit |
| `hyperframes-cli` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | npm ; rendu cloud/lambda optionnel | gratuit en local ; cloud HeyGen/AWS/GCP payant |
| `hyperframes-core` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | aucun | gratuit |
| `hyperframes-creative` | upstream `hyperframes` | Apache-2.0 (polices incluses : SIL OFL 1.1) | `skills-motion` (standard, motion, complet) | aucun | gratuit |
| `hyperframes-keyframes` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | aucun | gratuit |
| `hyperframes-registry` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | registre HyperFrames | gratuit |
| `hyperframes-studio` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | local | gratuit |
| `media-use` | upstream `hyperframes` | Apache-2.0 | `skills-media` (montage, motion, audio, ia, complet) | CDN HeyGen (LUT, BGM), API Gemini/ElevenLabs/HeyGen si clés, télémétrie PostHog (désactivée par le kit) | gratuit en local ; fournisseurs payants seulement si une clé est configurée |
| `remotion-best-practices` | upstream `remotion-skills` | NON DÉCLARÉE upstream — redistribution à valider | `skills-motion` (standard, motion, complet) | npm | Remotion License : licence entreprise au-delà de 3 salariés |
| `watch-video` | locale | à définir par le propriétaire du dépôt | `skills-core` (minimal, standard, montage, motion, audio, analyse, ia, complet) | plateforme vidéo si URL | gratuit |
| `youtube-marketing` | upstream `youtube-marketing-skills` | MIT | `skills-marketing` (standard, complet) | API YouTube et DataForSEO si connectées | DataForSEO payant ; API YouTube gratuite avec quotas |

## Sources upstream

### hyperframes
- Dépôt : https://github.com/heygen-com/hyperframes
- Instantané : `0c2c4248e6` (2026-09-28), CLI 0.8.87
- Licence : Apache-2.0
- Mise à jour : Mécanisme natif : `npx hyperframes skills check|update` (skills versionnées avec le CLI). Le kit fige l'instantané et épingle le CLI 0.8.87 en cohérence. L'upstream a depuis restructuré ses skills (workflows retirés le 2026-10-21, cœur actuel : hyperframes, hyperframes-cli, hyperframes-registry, media-use, reverse-any-video, style-sampling) : migration à planifier en bloc (voir docs/ROADMAP.md).

### remotion-skills
- Dépôt : https://github.com/remotion-dev/skills
- Instantané : `937ffb32b1` (2026-02-26)
- Licence : NON DÉCLARÉE (aucun fichier LICENSE dans le dépôt)
- Mise à jour : `npx skills add remotion-dev/skills` ; l'upstream a depuis éclaté la skill en remotion-* dans remotion-dev/remotion/packages/skills (Remotion License).

### youtube-marketing-skills
- Dépôt : https://github.com/adityaarsharma/youtube-marketing-skills
- Licence : MIT (Copyright (c) 2025-2026 Aditya Sharma, conservé dans skills/youtube-marketing/LICENCE-amont.txt)
- Mise à jour : Copie manuelle ; pas de mécanisme de mise à jour.

## Détail par skill

### `a-publier`
- Rôle : Dossier de publication ~/Downloads/A-PUBLIER (fiches chaîne/vidéo, fichiers rangés).
- Déclencheurs : crée ma chaîne, prépare la publication, dossier à publier
- Outils requis : python3, ffprobe
- Écrit dans : ~/Downloads/A-PUBLIER (ou $A_PUBLIER_DIR)
- Chevauchements : youtube-marketing (/youtube-metadata produit aussi titres/tags) : a-publier est le point de retrait, youtube-marketing peut alimenter son contenu

### `general-video`
- Rôle : Compositions HyperFrames libres et longues : sizzle reels, vidéos de marque, montages.
- Déclencheurs : vidéo de marque, montage long, flow: companion
- Outils requis : node
- Écrit dans : dossier du projet

### `hyperframes`
- Rôle : Point d'entrée obligatoire de HyperFrames : état du projet, entretien d'intention, routage vers un workflow.
- Déclencheurs : faire/animer/rendre une vidéo, motion graphic, HyperFrames
- Outils requis : node, npx hyperframes
- Écrit dans : dossier du projet
- Fournisseurs externes : HeyGen (optionnel)
- Chevauchements : remotion-best-practices (autre moteur) : HyperFrames est le moteur par défaut sauf demande explicite de React/Remotion; ECC remotion-video-creation, manim-video
- ⚠️ Route vers des workflows chargés à la demande (faceless-explainer, pr-to-video, product-launch-video, motion-graphics…) via `npx hyperframes skills update <nom>` : nécessite le réseau.

### `hyperframes-animation`
- Rôle : Règles de mouvement, blueprints de scènes, transitions, adaptateurs (GSAP, Lottie, Three.js…).
- Déclencheurs : animation, transition, blueprint
- Outils requis : node
- Écrit dans : dossier du projet
- Chevauchements : ECC motion-foundations/patterns/advanced (mêmes thèmes, génériques)

### `hyperframes-audio`
- Rôle : Mixage dans une composition : fondus, ducking, effets, automation.
- Déclencheurs : ducking, fondu, mixage
- Outils requis : node
- Écrit dans : dossier du projet
- Chevauchements : media-use (sourcing audio) : frontière nette documentée par l'upstream

### `hyperframes-cli`
- Rôle : Boucle CLI : init, lint, check, preview, render, doctor, transcribe, tts…
- Déclencheurs : render, preview, erreur de rendu
- Outils requis : npx hyperframes
- Écrit dans : dossier du projet
- Fournisseurs externes : HeyGen cloud, AWS Lambda, Google Cloud Run

### `hyperframes-core`
- Rôle : Contrat de composition HTML (data-*, pistes, déterminisme).
- Déclencheurs : chargé par /hyperframes
- Outils requis : node
- Écrit dans : dossier du projet

### `hyperframes-creative`
- Rôle : Direction créative : palettes, typographie, narration, presets de cadre.
- Déclencheurs : palette, typographie, style
- Outils requis : node, python3
- Écrit dans : dossier du projet

### `hyperframes-keyframes`
- Rôle : Images clés, zooms, mouvements de caméra seek-safe.
- Déclencheurs : punch-in, Ken Burns, keyframes
- Outils requis : node
- Écrit dans : dossier du projet

### `hyperframes-registry`
- Rôle : Blocs et composants prêts à l'emploi (effets nommés : glitch, grain, CRT…). À consulter avant de recréer un effet.
- Déclencheurs : effet nommé, bloc, composant
- Outils requis : npx hyperframes
- Écrit dans : dossier du projet

### `hyperframes-studio`
- Rôle : Collaboration dans HyperFrames Studio : plan, storyboard, zones de sécurité.
- Déclencheurs : Studio, storyboard
- Outils requis : npx hyperframes
- Écrit dans : dossier du projet

### `media-use`
- Rôle : Médias : musique, SFX, images, logos, voix (TTS), étalonnage/LUT, transcription ; registre (ledger) des médias.
- Déclencheurs : musique, SFX, voix off, LUT, transcription
- Outils requis : node, ffmpeg, python3, whisper.cpp / parakeet
- Écrit dans : dossier du projet, ~/.hyperframes (cache médias)
- Fournisseurs externes : Google Gemini (GEMINI_API_KEY), ElevenLabs (ELEVENLABS_API_KEY), HeyGen (HEYGEN_API_KEY), Google Cloud (GOOGLE_APPLICATION_CREDENTIALS)
- Chevauchements : remotion-superpowers add-music/add-voiceover/find-footage (Pexels, Replicate…)

### `remotion-best-practices`
- Rôle : Bonnes pratiques Remotion (vidéo en React).
- Déclencheurs : Remotion, React video
- Outils requis : node, npx remotion
- Écrit dans : dossier du projet
- Chevauchements : remotion-superpowers remotion-production; ECC remotion-video-creation; MCP remotion-documentation

### `watch-video`
- Rôle : Faire « voir » une vidéo à Claude : planches d'images + transcription alignée.
- Déclencheurs : /watch-video, regarde cette vidéo, juge mon montage
- Outils requis : ffmpeg, ffprobe, yt-dlp, whisper-cli, python3
- Écrit dans : dossier temporaire unique (mktemp)
- Chevauchements : ECC video-editing / remotion-superpowers analyze-footage (TwelveLabs, payant) : watch-video reste l'option locale par défaut

### `youtube-marketing`
- Rôle : SEO, scripts, hooks, miniatures, Shorts, calendrier ; 21 sous-commandes /youtube-*.
- Déclencheurs : /youtube-*, marketing YouTube
- Outils requis : MCP youtube-analytics (non fourni), DataForSEO (non fourni)
- Écrit dans : aucun (texte)
- Fournisseurs externes : DataForSEO, YouTube Data/Analytics API, WordPress
- Chevauchements : a-publier (fiches de publication)
- ⚠️ Profil codé en dur pour la chaîne POSIMYTH (WordPress/Elementor, code promo, horaires IST).
- ⚠️ Exige des données live (MCP youtube-analytics, DataForSEO) qui ne sont pas installés par le kit : sans elles, la règle « ne jamais générer de titres sans volume de mots-clés réel » bloque ou pousse à inventer.
- ⚠️ /youtube-batch-seo et /youtube-pin-comment écrivent sur YouTube, ce qui contredit la règle du kit « l'utilisateur publie lui-même ».

## Plugins Claude Code (non embarqués)

### remotion-superpowers
- repo : https://github.com/DojoCodingLabs/remotion-superpowers
- license : MIT
- install : manuel (/plugin marketplace add …)
- skills : 14
- Serveurs MCP démarrés : TwelveLabs (twelvelabs-mcp@1.0.0, TWELVELABS_API_KEY, payant); Pexels (@hanoak/pexels-mcp-server@1.0.2, PEXELS_API_KEY, gratuit avec clé); Replicate (replicate-mcp@0.9.0, REPLICATE_API_TOKEN, payant)
- **Recommandation** : Optionnel. Utile pour stock Pexels ; les générations Replicate/TwelveLabs sont payantes : n'activer qu'avec budget explicite.

### ecc
- repo : https://github.com/affaan-m/ECC (ancien nom everything-claude-code)
- license : MIT
- install : manuel (/plugin marketplace add affaan-m/everything-claude-code)
- skills : 328
- agents : 72
- hooks : activés par défaut (profil standard)
- version_seen : 2.2.3
- Skills vidéo : video-editing, remotion-video-creation, manim-video, motion-foundations, motion-patterns, motion-advanced, fal-ai-media, videodb, short-video-distribution, tasteforge-video, blender-motion-state-inspection
- **Recommandation** : Ne plus le recommander par défaut : 328 skills et des hooks d'ingénierie logicielle pour ~11 skills vidéo, dont plusieurs recouvrent HyperFrames/Remotion. Coût en contexte et risque de routage concurrent. À réserver aux besoins Manim.

## Skills retirées

- `higgsfield-generate` (commit c23e750) : Retirée par le propriétaire du dépôt (« Retire Higgsfield »). Source : https://github.com/higgsfield-ai/skills (MIT), service payant avec compte.
- `higgsfield-marketplace-cards` (commit c23e750) : idem
- `higgsfield-product-photoshoot` (commit c23e750) : idem
- `higgsfield-soul-id` (commit c23e750) : idem
