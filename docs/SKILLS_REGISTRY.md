# Registre des skills

> Fichier généré par `python3 -m tools.video_kit registry --write-docs` depuis `manifests/skills.json`
> et `manifests/components.json`. Ne pas modifier à la main. Vérifié le 2026-12-09.

## Vue d'ensemble

| Skill | Origine | Licence | Composant (profils) | Réseau | Coût |
|---|---|---|---|---|---|
| `a-publier` | locale | MIT | `skills-core` (minimal, standard, montage, motion, audio, analyse, ia, complet) | aucun | gratuit |
| `hyperframes` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | npm ; note d'usage `events` (bloquée : télémétrie désactivée par le kit) | gratuit en local ; rendu cloud et médias HeyGen payants (crédits) |
| `hyperframes-cli` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | npm ; rendu cloud optionnel ; `feedback` (bloqué : télémétrie désactivée) | gratuit en local ; cloud render payant (crédits HeyGen) |
| `hyperframes-registry` | upstream `hyperframes` | Apache-2.0 | `skills-motion` (standard, motion, complet) | registre HyperFrames | gratuit |
| `media-use` | upstream `hyperframes` | Apache-2.0 | `skills-media` (montage, motion, audio, ia, complet) | HeyGen (si connecté), Openverse, CDN HeyGen (LUT), télémétrie PostHog (désactivée par le kit) | gratuit en local ; `generate` consomme des crédits HeyGen ; consigne amont « ne pas annoncer les prix » remplacée par la règle du kit (annoncer et demander) |
| `remotion-best-practices` | locale | MIT | `skills-motion` (standard, motion, complet) | npm / MCP remotion-documentation | Remotion License : licence entreprise au-delà de 3 salariés |
| `reverse-any-video` | upstream `hyperframes` | Apache-2.0 (skill) ; fonction HyperFrames Pro | `skills-hyperframes-pro` (complet) | API HeyGen (vérification Pro), rendu cloud, re-tournage HeyGen des personnes | abonnement HyperFrames Pro + crédits HeyGen |
| `style-sampling` | upstream `hyperframes` | Apache-2.0 (skill) ; modèles de style HyperFrames Pro | `skills-hyperframes-pro` (complet) | API HeyGen | abonnement HyperFrames Pro + crédits HeyGen |
| `watch-video` | locale | MIT | `skills-core` (minimal, standard, montage, motion, audio, analyse, ia, complet) | plateforme vidéo si URL | gratuit |
| `youtube-marketing` | upstream `youtube-marketing-skills` | MIT | `skills-marketing` (standard, complet) | API YouTube et DataForSEO si connectées | DataForSEO payant ; API YouTube gratuite avec quotas |

## Sources upstream

### hyperframes
- Dépôt : https://github.com/heygen-com/hyperframes
- Instantané : `a3881de5e5` (2026-12-08), CLI 0.10.25
- Licence : Apache-2.0
- Mise à jour : Mécanisme natif : `npx hyperframes skills check|update` (skills versionnées avec le CLI ; la mise à jour est une action de l'utilisateur). Le kit fige le jeu de base du tag v0.10.25 et épingle le CLI assorti (npx + HYPERFRAMES_STANDALONE_CLI_VERSION, lu par le lanceur scripts/plugin-cli.mjs). Mettre à jour = nouvel instantané testé (rendu de référence + tests Node), jamais `skills update` seul : le kit conserverait alors les skills modifiées hors de lui.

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

### `hyperframes`
- Rôle : Point d'entrée de toute vidéo HyperFrames : contrat de rendu, boucle de travail (check, snapshot, preview avant rendu), références par type de vidéo (lancement, explainer, musique, données, vertical, 3D, personnage), mouvement, look, sous-titres, son. Absorbe les anciennes hyperframes-core/-animation/-keyframes/-creative/-studio et general-video.
- Déclencheurs : faire/animer/rendre une vidéo, motion graphic, explainer, sous-titres, HyperFrames
- Outils requis : node, npx hyperframes (via scripts/plugin-cli.mjs), ffmpeg
- Écrit dans : dossier du projet
- Fournisseurs externes : HeyGen (optionnel, crédits)
- Chevauchements : remotion-best-practices (autre moteur) : HyperFrames est le moteur par défaut sauf demande explicite de React/Remotion
- ⚠️ Route vers des workflows chargés à la demande (faceless-explainer, pr-to-video, product-launch-video, motion-graphics…) via `npx hyperframes skills update <nom>` : nécessite le réseau.

### `hyperframes-cli`
- Rôle : CLI : init, check, snapshot, preview, render, cloud render, historique de projet, lecture du JSON et reprise sur erreur.
- Déclencheurs : render, preview, erreur de rendu
- Outils requis : npx hyperframes
- Écrit dans : dossier du projet
- Fournisseurs externes : HeyGen cloud

### `hyperframes-registry`
- Rôle : ~450 blocs et composants prêts à l'emploi (transitions, titres, sous-titres, graphiques, cartes, 3D). À consulter avant de recréer un effet nommé.
- Déclencheurs : effet nommé, bloc, composant
- Outils requis : npx hyperframes
- Écrit dans : dossier du projet

### `media-use`
- Rôle : Médias pour une vidéo HyperFrames : musique, SFX, images, icônes, logos, voix off, avatar, vidéo générée, transcription, détourage, étalonnage ; mixage (ancienne hyperframes-audio). Chemin gratuit local ou HeyGen.
- Déclencheurs : musique, SFX, voix off, LUT, transcription
- Outils requis : node, npx hyperframes media-use, ffmpeg, whisper.cpp, kokoro-onnx (voix gratuite)
- Écrit dans : dossier du projet, ~/.media (cache global)
- Fournisseurs externes : HeyGen (crédits), Google Gemini (GEMINI_API_KEY), ElevenLabs (ELEVENLABS_API_KEY)
- Chevauchements : remotion-superpowers add-music/add-voiceover/find-footage (Pexels, Replicate…)

### `remotion-best-practices`
- Rôle : Bonnes pratiques Remotion (vidéo en React) : skill locale clean-room MIT renvoyant au MCP officiel @remotion/mcp (sans redistribuer remotion-dev/skills).
- Déclencheurs : Remotion, React video
- Outils requis : node, npx remotion
- Écrit dans : dossier du projet
- Chevauchements : remotion-superpowers remotion-production; ECC remotion-video-creation; MCP remotion-documentation
- ⚠️ Les règles détaillées upstream peuvent être installées directement par l'utilisateur (`npx skills add remotion-dev/skills`) ou lues via MCP remotion-documentation.

### `reverse-any-video`
- Rôle : Reconstruire une vidéo en projet HyperFrames éditable, comparé image par image à l'original (coupes, calques, timing).
- Déclencheurs : refaire / reproduire / copier une vidéo, reverse
- Outils requis : npx hyperframes reverse|measure|diff, ffmpeg
- Écrit dans : dossier du projet
- Fournisseurs externes : HeyGen (Pro, crédits)
- Chevauchements : watch-video (analyse locale gratuite, sans reconstruction)

### `style-sampling`
- Rôle : Nouvel épisode dans un style éprouvé (5 modèles : Collage, Finance, Science animée, Marque 3D, True crime 3D) sur le sujet de l'utilisateur.
- Déclencheurs : un épisode de, dans le style de
- Outils requis : npx hyperframes templates|media-use
- Écrit dans : dossier du projet
- Fournisseurs externes : HeyGen (Pro, crédits)
- Chevauchements : hyperframes references/look.md (style d'après une référence, gratuit)

### `watch-video`
- Rôle : Faire « voir » une vidéo à Claude : planches d'images + transcription alignée.
- Déclencheurs : /watch-video, regarde cette vidéo, juge mon montage
- Outils requis : ffmpeg, ffprobe, yt-dlp, whisper-cli, python3
- Écrit dans : dossier temporaire unique (mktemp)
- Chevauchements : ECC video-editing / remotion-superpowers analyze-footage (TwelveLabs, payant) : watch-video reste l'option locale par défaut

### `youtube-marketing`
- Rôle : SEO, scripts, hooks, miniatures, Shorts, calendrier ; 22 sous-commandes /youtube-*. Généralisée par le kit (P3) : règles prioritaires en tête de SKILL.md, profil POSIMYTH et horaires IST retirés, écritures sous confirmation, chiffres de references/ signalés comme non vérifiés (modifications locales de la copie MIT).
- Déclencheurs : /youtube-*, marketing YouTube
- Outils requis : MCP youtube-analytics (non fourni), DataForSEO (non fourni)
- Écrit dans : aucun par défaut (texte) ; YouTube/WordPress seulement après confirmation explicite élément par élément
- Fournisseurs externes : DataForSEO, YouTube Data/Analytics API, WordPress
- Chevauchements : a-publier (fiches de publication)
- ⚠️ Sans connecteur (MCP youtube-analytics, DataForSEO, non fournis par le kit), les commandes d'analyse ne produisent que des hypothèses marquées « non mesuré ».
- ⚠️ Les sous-skills restent orientées tutoriels WordPress/Elementor dans leurs exemples (texte amont) ; seules les règles du kit et les données codées en dur ont été corrigées.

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
