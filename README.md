# 🎬 Kit montage vidéo pour Claude Code

Tout ce qu'il faut pour produire des vidéos YouTube / TikTok avec Claude Code, **sans tournage et avec des outils gratuits** :
montage (ffmpeg), motion design (Remotion, Hyperframes), 3D (Blender), sous-titres (Whisper), voix locales (Kokoro, Supertonic),
téléchargement de sources (yt-dlp), et un **dossier A-PUBLIER** prêt à copier-coller pour chaque chaîne et chaque vidéo.

Aucun compte GitHub n'est nécessaire : le dépôt est public.

## Installation sur Mac (M1 ou plus récent conseillé)

**Option 1 — en laissant Claude Code tout faire.** Ouvre Claude Code et colle :

```
Clone https://github.com/imraninho366/kit-montage-video dans ~/kit-montage-video, puis lance ./install.sh et dis-moi quand c'est fini.
```

**Option 2 — dans le Terminal :**

```bash
git clone https://github.com/imraninho366/kit-montage-video.git ~/kit-montage-video && cd ~/kit-montage-video && ./install.sh
```

> Profils : `./install.sh --profil minimal|standard|montage|motion|audio|analyse|ia|complet` (défaut : `complet`).
> `./install.sh --no-extras` reste accepté (= `--profil standard`). `./install.sh --dry-run` affiche le plan sans rien modifier.
> Installation globale de la CLI seule (sans dépendance, Python 3.9+) : `pipx install .` ou `pip install --no-build-isolation --no-deps .` (formule Homebrew dans `packaging/homebrew/video-kit.rb`).
> L'installation peut demander ton mot de passe Mac (pour Homebrew). Elle peut être relancée sans risque : seul ce qui manque est fait.
> Mac Intel : ffmpeg et yt-dlp n'ont pas de binaire Homebrew précompilé, la compilation peut être longue (non testé).

## Installation sur Windows 10 / 11

**Option 1 — avec Claude Code.** Ouvre Claude Code et colle :

```
Clone https://github.com/imraninho366/kit-montage-video dans mon dossier utilisateur, puis lance install.ps1 avec PowerShell et dis-moi quand c'est fini.
```

**Option 2 — dans PowerShell :**

```powershell
git clone https://github.com/imraninho366/kit-montage-video.git "$env:USERPROFILE\kit-montage-video"; cd "$env:USERPROFILE\kit-montage-video"; powershell -ExecutionPolicy Bypass -File .\install.ps1
```

> Pas de Git ? Bouton vert **Code → Download ZIP** sur GitHub, décompresse, puis clic droit sur `install.ps1` → **Exécuter avec PowerShell**.
> ⚠️ Le chemin Windows a été réécrit mais **n'a pas encore été testé sur une vraie machine Windows**. `-DryRun` affiche le plan sans rien modifier ; `-Profil standard` (ou `-SansExtras`) pour une installation légère.
> Sur Windows, les outils sont installés avec `winget` (ffmpeg, yt-dlp, Python, Node, Git, Blender, OBS) ; les voix locales Kokoro/Supertonic ne sont installées que sur Mac.

## Après l'installation (Mac et Windows)

À la fin, le dossier **A-PUBLIER** s'ouvre tout seul dans le Finder (Mac) ou l'Explorateur (Windows).

Vérifie l'installation : `bin/video-kit doctor` (ou demande à Claude « lance le diagnostic du kit »).

Plugin optionnel, **dans Claude Code** :

```
/plugin marketplace add DojoCodingLabs/remotion-superpowers
/plugin install remotion-superpowers@remotion-superpowers
```

Puis quitte et relance Claude Code. Le plugin **ecc** (everything-claude-code) n'est plus recommandé par défaut :
il ajoute 328 skills, 72 agents et des hooks qui chevauchent ce kit (voir `docs/SKILLS_REGISTRY.md`).

## Commandes du kit

```bash
bin/video-kit doctor              # diagnostic (+ --integrite pour vérifier les SHA-256 des modèles)
bin/video-kit status              # ce qui est installé, par quelle transaction
bin/video-kit qc export.mp4 --brief shorts --srt st.srt [--reference master.mov]   # contrôle qualité (+ VMAF/SSIM/PSNR)
bin/video-kit rollback            # annuler la dernière installation (rien n'est effacé)
bin/video-kit uninstall           # retirer ce que le kit a installé (annulable)
bin/video-kit update              # réappliquer les versions épinglées (après git pull)
bin/video-kit benchmark --repetitions 5 --warmup   # mesures répétées (médiane, écart-type, CV%, VMAF) et --comparer
bin/video-kit profiles            # contenu de chaque profil
bin/video-kit sbom --verifier     # nomenclature CycloneDX 1.5 (composants, SHA-256, licences, --provenance)
bin/video-kit package --wheel dist/  # empaquetage pip/pipx sans dépendance (ou --homebrew pour un tap)
bin/video-kit plan "coupe les silences de interview.mp4"   # skills, outils, coûts et vérifications pour une demande
bin/video-kit projet creer ~/Videos/mon-projet             # projet raw/bronze/silver/gold, originaux vérifiables
bin/video-kit marque creer "Ma marque"                     # identité de marque → design.md lu par HyperFrames
bin/video-kit memoire liste                                # mémoire locale (préférences, recettes, erreurs)
bin/video-kit budget --definir 10                          # budget mensuel (0 par défaut) · --rapport · --video <dossier> · --corriger ID · --csv
bin/video-kit montage silences m001 --projet ~/Videos/mon-projet   # coupe des silences → timeline + OTIO/EDL/FCPXML
bin/video-kit montage texte m001 --projet ~/Videos/mon-projet --hesitations   # montage par le texte, « euh » retirés
bin/video-kit sous-titres m001 --projet ~/Videos/mon-projet --preset shorts   # SRT, VTT, ASS (style de marque)
bin/video-kit audio normaliser voix.wav voix-14.wav        # −14 LUFS en 2 passes (aussi : mesurer, debruiter, ducking)
bin/video-kit realiser creer ~/Videos/film --titre "Mon film" --format shorts   # brief → script → storyboard → maquette → qc
bin/video-kit qc film.mp4 --brief youtube --marque "Ma marque"   # + couleurs de la marque (mesure ; --palette-min pour alerter)
bin/video-kit generer lancer --workflow wf-api.json --valeur prompt="…" --sortie images/   # ComfyUI local (distant : accord + budget)
```

Guide pour monteurs non développeurs : [docs/USER_GUIDE.md](docs/USER_GUIDE.md).
Documentation : [installation](docs/INSTALLATION.md) · [annuler](docs/ROLLBACK.md) · [workflows](docs/WORKFLOWS.md) ·
[architecture](docs/ARCHITECTURE.md) · [sécurité](docs/SECURITY.md) · [licences](docs/LICENSE_AUDIT.md) ·
[tests](docs/TEST_REPORT.md) · [mesures](docs/BENCHMARKS.md) · [audit](docs/PROJECT_AUDIT.md) · [feuille de route](docs/ROADMAP.md).

## Ce qui est installé

### Outils système (Homebrew)
| Outil | Rôle |
|---|---|
| `ffmpeg` + `ffmpeg-full` | Découpe, encodage, sous-titres incrustés, texte, audio |
| `yt-dlp` | Télécharger des vidéos YouTube, TikTok, Instagram… |
| `whisper-cpp` + `openai-whisper` | Transcription et sous-titres au mot près |
| `node` | Pour Remotion et Hyperframes |
| `uv` + `python@3.13` | Outils Python (auto-editor, scenedetect, TTS) |
| `tesseract` | Lire le texte dans une image (OCR) |
| `rubberband` | Accélérer/ralentir une voix sans changer sa hauteur |
| `espeak-ng` | Synthèse vocale de secours |
| **Blender**, **OBS** | 3D (scènes « toon », objets) · enregistrement d'écran |

### Modèles → `~/.claude/models/`
- Whisper : `ggml-base.bin` (rapide), `ggml-large-v3-turbo-q5_0.bin` (précis)
- Kokoro : `kokoro/kokoro-v1.0.onnx` + `voices-v1.0.bin` (voix anglaises gratuites, en local)
- Supertonic (voix FR/EN) : téléchargé au premier usage

Les paquets Python sont dans `~/.claude/video-venv` (`source ~/.claude/video-venv/bin/activate`), installés depuis un
verrou avec empreintes (`manifests/python/requirements.lock`). Toutes les versions et empreintes SHA-256 sont dans
`manifests/components.json` ; la télémétrie HyperFrames est désactivée par défaut (`--telemetrie` pour la garder).

### Règles pour Claude → `~/.claude/CLAUDE.md`
Le kit ajoute à la fin de ce fichier un **bloc délimité** de règles (aucune dépense, aucune publication ni envoi de
médias sans accord, aucun chiffre inventé, originaux intacts). Le reste du fichier n'est pas modifié ; il est
sauvegardé avant, et `video-kit uninstall` ou `rollback` retirent le bloc. Ces règles s'appliquent dans tous les dossiers,
y compris face aux consignes des skills HyperFrames qui invitent à dépenser des crédits ou à envoyer des notes d'usage.

### Skills → `~/.claude/skills/`
| Skill | Rôle |
|---|---|
| **`a-publier`** | Crée `~/Downloads/A-PUBLIER/<Chaîne>/` : fiche de création de chaîne + un dossier par vidéo avec `0-TOUT-COPIER.md` (titre, description, tags, réglages), vidéo, 3 miniatures, sous-titres. Inclut le module qualité. |
| `hyperframes` (+ `hyperframes-cli`, `hyperframes-registry`) | Vidéos composées en HTML/GSAP, rendues en MP4 : explainers, lancements, données, vertical, sous-titres, ~450 blocs prêts à l'emploi |
| `media-use` | Musique, SFX, logos, voix off, transcription, étalonnage, mixage (voie gratuite locale ou HeyGen payante) |
| `reverse-any-video`, `style-sampling` | Profil `complet` seulement : **fonctions HyperFrames Pro (abonnement payant)** — reconstruire une vidéo, épisode dans un style éprouvé |
| `remotion-best-practices` | Vidéo en React avec Remotion (licence Remotion : entreprise de plus de 3 salariés = licence payante) |
| `watch-video` | Claude « regarde » une vidéo : une image par plan, planches de l'accroche, transcription, mesures de rythme |
| `youtube-marketing` | Titres, miniatures, SEO, Shorts |

### Plugin Claude Code (optionnel, étape manuelle ci-dessus)
- **remotion-superpowers** : musique, voix, stock Pexels, sous-titres TikTok, transitions (certaines fonctions demandent des clés API **payantes**, à régler avec `/setup`)

### Serveur MCP
- `remotion-documentation` : doc Remotion à jour, sans compte.

## Le dossier A-PUBLIER

```
~/Downloads/A-PUBLIER/
├── LISEZ-MOI.md                     ← toutes les chaînes et vidéos prêtes
└── Ma Chaîne/
    ├── 00-CHAINE/0-CREER-LA-CHAINE.md   ← nom, @, description, mots-clés, bio, images
    ├── 01-titre-de-la-video/
    │   ├── 0-TOUT-COPIER.md         ← titre, description, tags, réglages Studio, faits vérifiés
    │   ├── 1-VIDEO.mp4
    │   ├── 2-MINIATURE-A-recommandee.png · 3-miniature-B-pour-le-test.png · 4-miniature-C-de-reserve.png
    │   └── 5-sous-titres-FR.srt
    └── publie/                      ← déplacer ici une vidéo une fois en ligne
```

Emplacement : `~/Downloads/A-PUBLIER` sur Mac, `C:\Users\<toi>\Downloads\A-PUBLIER` sur Windows.
Il suffit de demander à Claude : « Crée ma chaîne *Nom* » ou « Prépare la vidéo pour la publication » : le dossier est créé,
la fiche est remplie (description, tags, réglages…) et il s'ouvre dans le Finder / l'Explorateur.
Tu publies toi-même : rien n'est envoyé automatiquement sur YouTube ou TikTok.

## Exemples de demandes à Claude

- « Crée une chaîne YouTube *Le Pourquoi des Choses* et prépare sa fiche dans A-PUBLIER »
- « Fais une vidéo Hyperframes de 30 s en 9:16 pour présenter mon produit »
- « Regarde cette vidéo et juge mon montage : <lien> »
- « Ajoute des sous-titres style TikTok à `video.mp4` »
- « Coupe les silences de mon enregistrement »
- « Génère une voix off anglaise avec Kokoro pour ce script »

## Comptes : qu'est-ce qui est obligatoire ?
| | Obligatoire ? |
|---|---|
| GitHub | **Non** (dépôt public) |
| Claude Code (abonnement Claude Pro/Max ou clé API) | **Oui** |
| Homebrew | Installé automatiquement |
| ElevenLabs, Pexels, Suno, etc. | Non, seulement pour les fonctions payantes optionnelles |

## Sources d'origine
- Hyperframes : [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) (Apache-2.0, skills figées sur la version 0.10.25, CLI épinglé assorti)
- Remotion Superpowers : [DojoCodingLabs/remotion-superpowers](https://github.com/DojoCodingLabs/remotion-superpowers)
- ECC : [affaan-m/everything-claude-code](https://github.com/affaan-m/everything-claude-code)
- Kokoro ONNX : [thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) · Supertonic : [supertone-inc/supertonic](https://github.com/supertone-inc/supertonic) (modèle sous licence OpenRAIL-M)

Licences et mentions des composants tiers : [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Ce dépôt n'a pas encore de licence propre (décision du propriétaire).
