# Audit des dépôts externes

> Généré par `video-kit registry --write-docs` depuis `manifests/external-projects.json`.
> Métadonnées via l'API GitHub (licence SPDX, étoiles, dernier push, archivage) le 2026-12-08/2026-12-09 ; licences non standard lues dans le fichier LICENSE. Aucune performance n'est revendiquée sans mesure dans docs/BENCHMARKS.md.

Décisions possibles : Intégrer · Service indépendant · CLI/API · Application indépendante · Inspiration · Alternative · Rejeter.

## Composants existants

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) | Apache-2.0 | 97481 | 2026-12-08 | **Intégrer** | skills + CLI npx épinglé | Moteur de motion design HTML par défaut ; Apache-2.0 ; très actif. Instantané figé (0c2c424) + CLI 0.8.87. L'upstream a restructuré ses skills (reverse-any-video, style-sampling) : migration groupée en P1, reverse-any-video recouvre le module Video Reverse Engineering. |
| [higgsfield-ai/skills](https://github.com/higgsfield-ai/skills) | MIT | 2168 | 2026-12-06 | **Alternative (fournisseur distant opt-in)** | skills + compte payant | MIT et actif, mais retiré du kit par son propriétaire (commit c23e750). Service payant avec compte : à réintroduire seulement sur décision du propriétaire, derrière un budget explicite. |
| [DojoCodingLabs/remotion-superpowers](https://github.com/DojoCodingLabs/remotion-superpowers) | MIT | 201 | 2026-12-08 | **Conserver comme alternative** | plugin Claude Code | MIT. Démarre 3 MCP tiers dont 2 payants (TwelveLabs, Replicate). Utile pour Pexels. Optionnel. |
| [affaan-m/everything-claude-code](https://github.com/affaan-m/everything-claude-code) | MIT | 319355 | 2026-12-07 | **Conserver comme alternative** | plugin Claude Code | MIT, 328 skills, 72 agents, hooks actifs par défaut : coût de contexte élevé pour ~11 skills vidéo qui recouvrent HyperFrames/Remotion. Plus recommandé par défaut ; utile pour Manim. |
| [remotion-dev/remotion](https://github.com/remotion-dev/remotion) | NOASSERTION | 78437 | 2026-12-08 | **Intégrer** | CLI npx épinglé + MCP doc | Moteur React. Rendu réel testé (29 s, 1,3 Go). Remotion License : licence entreprise obligatoire au-delà de 3 salariés. |
| [FFmpeg/FFmpeg](https://github.com/FFmpeg/FFmpeg) | NOASSERTION | 69142 | 2026-12-08 | **Intégrer** | CLI | Socle de tout le kit. LGPL/GPL selon compilation (Homebrew : GPL-3.0+). Contient déjà arnndn (RNNoise), loudnorm, ebur128, blackdetect, scdet. |
| [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp) | MIT | 56024 | 2026-12-08 | **Intégrer** | CLI whisper-cli | Transcription par défaut, locale et gratuite. Mesuré : 15,8× temps réel (modèle base, M-series). |
| [openai/whisper](https://github.com/openai/whisper) | MIT | 114433 | 2026-08-31 | **Alternative (hors profils légers)** | CLI Python | Redondant avec whisper.cpp, aucune skill ne l'appelle, ~2 Go (PyTorch). Gardé dans « complet » pour compatibilité. |
| [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense | 213936 | 2026-12-08 | **Intégrer** | CLI | Téléchargement des vidéos (usage autorisé uniquement). Unlicense, très actif. |
| [WyattBlue/auto-editor](https://github.com/WyattBlue/auto-editor) | Unlicense | 6365 | 2026-12-08 | **Intégrer** | CLI (venv) | Suppression des silences ; Unlicense ; actif. Déjà dans le verrou Python (31.12.0). |
| [Breakthrough/PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | BSD-3-Clause | 5789 | 2026-12-05 | **Conserver comme alternative** | CLI/API (venv) | BSD-3. Pour watch-video, le détecteur de scène de FFmpeg suffit (mesuré : précision 0,89, sans dépendance) ; PySceneDetect reste disponible pour les cas difficiles (fondus). |
| [thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | MIT | 2961 | 2026-09-01 | **Intégrer** | bibliothèque (venv) + modèles | MIT ; voix anglaises locales. Empreintes des modèles calculées par le kit (l'upstream n'en publie pas). |
| [supertone-inc/supertonic](https://github.com/supertone-inc/supertonic) (archivé) | MIT | 13755 | 2026-09-09 | **Conserver, remplacement à prévoir** | bibliothèque (venv) | Dépôt archivé (devenu supertone-oss-archive/supertonic) : plus de correctifs. Paquet PyPI 1.3.1 épinglé ; modèle OpenRAIL-M. Remplaçant FR à évaluer en P2. |

## Montage intelligent

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [MakeMyClip/editor](https://github.com/MakeMyClip/editor) | MIT | 88 | 2026-12-07 | **Inspiration** | — | 88 étoiles, jeune : pas de dépendance. |
| [OpenCut-app/OpenCut](https://github.com/OpenCut-app/OpenCut) | MIT | 100105 | 2026-09-24 | **À étudier pour P5 (interface)** | application | MIT, ~100 k étoiles. Candidat n° 1 si une interface de montage est justifiée, plutôt que d'en reconstruire une. Dernier push 2026-09-24 : surveiller la maintenance. |
| [fralapo/clippyme](https://github.com/fralapo/clippyme) | MIT | 81 | 2026-10-14 | **Inspiration** | — | 81 étoiles : idées pour Content Repurposing, pas de dépendance. |
| [Prekzursil/Reframe](https://github.com/Prekzursil/Reframe) | MIT | 5 | 2026-12-06 | **Rejeter** | — | 5 étoiles, maturité insuffisante. MediaPipe couvre le suivi de sujet. |
| [onetwothird/vedit](https://github.com/onetwothird/vedit) | MIT | 7 | 2026-12-08 | **Rejeter** | — | 7 étoiles, maturité insuffisante. |
| [modelscope/FunClip](https://github.com/modelscope/FunClip) | MIT | 6682 | 2026-12-08 | **Inspiration** | — | MIT, actif ; orienté ASR chinois (Paraformer) + LLM. Les principes (sélection par transcription) seront repris avec whisper.cpp. |
| [AcademySoftwareFoundation/OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | Apache-2.0 | 2147 | 2026-12-03 | **Intégrer (P2)** | bibliothèque Python | Apache-2.0, fondation ASWF. Format pivot de la couche Silver (timeline) et passerelle vers Resolve/Premiere/FCP. Compatibilité à prouver par des tests réels avant toute revendication. |
| [mifi/lossless-cut](https://github.com/mifi/lossless-cut) | GPL-2.0 | 46854 | 2026-12-07 | **Application indépendante** | application | GPL-2.0 : à recommander comme outil, pas à intégrer dans le code. |
| [Zulko/moviepy](https://github.com/Zulko/moviepy) | MIT | 15281 | 2026-08-26 | **Conserver comme alternative** | bibliothèque | MIT. FFmpeg direct est plus rapide et déjà présent ; pas de valeur ajoutée suffisante. |
| [mltframework/mlt](https://github.com/mltframework/mlt) | LGPL-2.1 | 1893 | 2026-12-07 | **Conserver comme alternative** | CLI melt | LGPL-2.1, moteur de Kdenlive : piste pour l'export vers Kdenlive (P4). |
| [GStreamer/gstreamer](https://github.com/GStreamer/gstreamer) | LGPL-2.1 / NOASSERTION | 3388 | 2026-12-09 | **DEFER** | moteur multimédia alternatif | Redondant avec FFmpeg déjà maîtrisé et présent sur macOS/Linux/Windows. |

## Audio et transcription

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT | 27347 | 2026-11-25 | **Intégrer (P2) comme alternative** | bibliothèque (venv) | MIT. Pertinent sur Linux/NVIDIA (CTranslate2) là où whisper.cpp+Metal est moins avantageux. À mesurer. |
| [m-bain/whisperX](https://github.com/m-bain/whisperX) | BSD-2-Clause | 26594 | 2026-11-21 | **Intégrer (P2) en service optionnel** | CLI | BSD-2. Alignement mot à mot et diarisation pour Caption Studio. La diarisation dépend de modèles pyannote soumis à acceptation sur Hugging Face. |
| [pyannote/pyannote-audio](https://github.com/pyannote/pyannote-audio) | MIT | 10885 | 2026-12-03 | **Via whisperX, opt-in** | bibliothèque | Code MIT ; modèles à accès conditionné (jeton Hugging Face) : jamais activé par défaut. |
| [SubtitleEdit/subtitleedit](https://github.com/SubtitleEdit/subtitleedit) | MIT | 15256 | 2026-12-08 | **Application indépendante** | application | MIT ; Windows (.NET). Recommandé pour la correction manuelle des sous-titres. |
| [Rikorose/DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) | NOASSERTION | 5200 | 2026-11-06 | **Intégrer (P2)** | CLI deepFilter | MIT/Apache-2.0. Débruitage de la voix local. À mesurer contre arnndn (déjà dans FFmpeg). |
| [Anjok07/ultimatevocalremovergui](https://github.com/Anjok07/ultimatevocalremovergui) | MIT | 27579 | 2026-10-06 | **Application indépendante** | application | MIT ; interface graphique. Pour l'automatisation, préférer python-audio-separator (MIT, actif). |
| [facebookresearch/demucs](https://github.com/facebookresearch/demucs) (archivé) | MIT | 10440 | 2024-04-24 | **Rejeter (archivé) → fork maintenu** | — | Archivé en 2024. Le fork adefossez/demucs (MIT) est actif (push 2026-10-26) ; python-audio-separator l'emballe. Évaluation en P2. |
| [xiph/rnnoise](https://github.com/xiph/rnnoise) | BSD-3-Clause | 5996 | 2025-02-22 | **Via FFmpeg** | filtre arnndn | BSD-3. Déjà disponible dans FFmpeg (filtre arnndn) : aucune dépendance de plus. |
| [audacity/audacity](https://github.com/audacity/audacity) | NOASSERTION | 19286 | 2026-12-08 | **Application indépendante** | application | GPL. Outil d'édition manuelle, pas d'intégration. |
| [adefossez/demucs](https://github.com/adefossez/demucs) | MIT | 3670 | 2026-10-26 | **À évaluer (P2)** | bibliothèque | Successeur maintenu de facebookresearch/demucs. |
| [nomadkaraoke/python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) | MIT | 1541 | 2026-12-01 | **À évaluer (P2)** | CLI/bibliothèque | Séparation voix/musique scriptable (modèles UVR/Demucs). |

## Amélioration vidéo

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [k4yt3x/video2x](https://github.com/k4yt3x/video2x) | AGPL-3.0 | 23020 | 2026-03-07 | **Service indépendant seulement** | CLI (processus séparé) | AGPL-3.0 : jamais lié au code du kit. Préférer les binaires ncnn-vulkan de Real-ESRGAN/RIFE (BSD/MIT). |
| [xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) | BSD-3-Clause | 38042 | 2024-08-06 | **Intégrer (P2) via binaire** | CLI realesrgan-ncnn-vulkan | BSD-3 ; stable (dernier push 2024-08). Upscaling local. À mesurer sur Apple Silicon. |
| [hzwer/ECCV2022-RIFE](https://github.com/hzwer/ECCV2022-RIFE) | MIT | 5766 | 2025-09-10 | **Intégrer (P2) via binaire** | CLI rife-ncnn-vulkan | MIT. Interpolation d'images. À mesurer. |
| [opencv/opencv](https://github.com/opencv/opencv) | Apache-2.0 | 91907 | 2026-12-08 | **Bibliothèque (déjà présente)** | bibliothèque | Apache-2.0 ; déjà tiré par PySceneDetect. |
| [google-ai-edge/mediapipe](https://github.com/google-ai-edge/mediapipe) | Apache-2.0 | 38071 | 2026-12-08 | **Intégrer (P2)** | bibliothèque | Apache-2.0. Suivi de visage/sujet pour le recadrage vertical (Content Repurposing). |
| [HandBrake/HandBrake](https://github.com/HandBrake/HandBrake) | NOASSERTION | 25283 | 2026-12-08 | **Application indépendante** | application | GPL-2.0. FFmpeg couvre l'encodage du kit. |

## Génération IA

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [Comfy-Org/ComfyUI](https://github.com/Comfy-Org/ComfyUI) | GPL-3.0 | 150510 | 2026-12-08 | **Service indépendant (opt-in)** | API locale ou distante | GPL-3.0 : piloté par son API, jamais lié. Génération locale seulement si le GPU le permet (16 Go unifiés : limité pour la vidéo). |
| [Wan-Video/Wan2.2](https://github.com/Wan-Video/Wan2.2) | Apache-2.0 | 19416 | 2026-09-21 | **Alternative via ComfyUI / GPU distant** | — | Apache-2.0 (code et poids). Trop lourd pour une machine 16 Go ; à réserver à un GPU autorisé. |
| [Lightricks/LTX-Video](https://github.com/Lightricks/LTX-Video) | Apache-2.0 | 11634 | 2026-11-02 | **Alternative via ComfyUI** | — | Code Apache-2.0 ; poids sous licences séparées (OpenRAIL-M pour 0.9.5, LTX-2.x Community License) : vérifier avant tout usage commercial. |
| [lllyasviel/FramePack](https://github.com/lllyasviel/FramePack) | Apache-2.0 | 17432 | 2025-10-16 | **Alternative (GPU NVIDIA)** | — | Apache-2.0 ; conçu pour GPU NVIDIA : pas sur Mac. |
| [guoyww/AnimateDiff](https://github.com/guoyww/AnimateDiff) | Apache-2.0 | 12307 | 2024-07-31 | **Rejeter** | — | Apache-2.0 mais inactif depuis 2024-07 ; dépassé par Wan/LTX. |
| [Tencent-Hunyuan/HunyuanVideo](https://github.com/Tencent-Hunyuan/HunyuanVideo) | NOASSERTION | 12883 | 2026-10-08 | **Rejeter** | — | Licence Tencent : « ne s'applique pas dans l'Union européenne, au Royaume-Uni et en Corée du Sud » — inutilisable pour un utilisateur en France. |

## Motion design

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [motion-canvas/motion-canvas](https://github.com/motion-canvas/motion-canvas) | MIT | 20835 | 2026-07-02 | **Inspiration** | — | MIT ; recouvre HyperFrames/Remotion : pas de troisième moteur. |
| [airbnb/lottie-web](https://github.com/airbnb/lottie-web) | MIT | 32849 | 2025-09-01 | **Via HyperFrames** | adaptateur existant | MIT ; déjà un adaptateur de hyperframes-animation. |
| [ManimCommunity/manim](https://github.com/ManimCommunity/manim) | MIT | 43732 | 2026-12-07 | **Conserver comme alternative** | CLI | MIT ; vidéos mathématiques (skill manim-video d'ECC). |
| [mrdoob/three.js](https://github.com/mrdoob/three.js) | MIT | 120684 | 2026-12-08 | **Via HyperFrames** | adaptateur existant | MIT ; déjà un adaptateur de hyperframes-animation. |
| [blender/blender](https://github.com/blender/blender) | NOASSERTION | 23252 | 2026-12-08 | **Intégrer (application, CLI -b)** | application | GPL ; déjà installé par le profil complet ; rendu sans interface. |
| [NatronGitHub/Natron](https://github.com/NatronGitHub/Natron) | GPL-2.0 | 5820 | 2026-12-08 | **Rejeter** | — | GPL-2.0 ; compositing redondant avec Blender/FFmpeg pour ce kit. |

## Inventaires

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [devanasolver/awesome-video-editing](https://github.com/devanasolver/awesome-video-editing) | NOASSERTION | 6 | 2026-10-17 | **Source d'inventaire** | — | Liste (6 étoiles, sans licence) : sert à repérer, pas à intégrer. |
| [ABO3SKRALMASAOODI/awesome-ai-video-editing](https://github.com/ABO3SKRALMASAOODI/awesome-ai-video-editing) | NOASSERTION | 6 | 2026-11-30 | **Source d'inventaire** | — | Liste (6 étoiles, sans licence). |

## Logiciels professionnels

| Projet | Licence (GitHub) | Étoiles | Dernier push | Décision | Mode | Justification |
|---|---|---|---|---|---|---|
| [KDE/kdenlive](https://github.com/KDE/kdenlive) | GPL-3.0 | 6277 | 2026-12-08 | **Cible d'export (P4)** | fichier projet MLT / OTIO | Éditeur libre ; export via OpenTimelineIO ou MLT à tester. |

NOASSERTION = licence non reconnue automatiquement par GitHub (licence spécifique) : voir docs/LICENSE_AUDIT.md.
