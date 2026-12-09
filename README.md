<div align="center">

<img src="docs/assets/banner.svg" alt="Kit montage vidéo pour Claude Code : tu demandes, Claude réalise, le kit vérifie." width="100%">

<br>

[![CI](https://github.com/eulogep/kit-montage-video/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/eulogep/kit-montage-video/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-3.0.0-FF5A36?style=flat-square)
![Tests Python](https://img.shields.io/badge/tests_Python-196%2F196-3FD0C9?style=flat-square)
![Budget par défaut](https://img.shields.io/badge/budget_par_d%C3%A9faut-0_%E2%82%AC-6D5BFF?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.9%2B-C64BFF?style=flat-square)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-FFFFFF?style=flat-square)](LICENSE)

### Produis des vidéos YouTube, Shorts et TikTok avec Claude Code.<br>Sans tournage, avec des outils gratuits et locaux, et la preuve que c'est bien fait.

[**Installer**](#-installation) ·
[**Ce que tu peux demander**](#-ce-que-tu-peux-demander) ·
[**Comment ça marche**](#-de-lidée-au-dossier-de-publication) ·
[**Preuves**](#-des-preuves-pas-des-promesses) ·
[**Garde-fous**](#-les-garde-fous) ·
[**Guide Imran**](docs/GUIDE_IMRAN.md) ·
[**Reprise EMP**](START_HERE.md) ·
[**Documentation**](#-documentation)

</div>

---

## ✨ En une phrase

Tu parles à Claude comme à un monteur. Le kit lui donne **les bons outils** (ffmpeg, Whisper, HyperFrames, Remotion,
Blender, voix locales), **un plan** pour chaque demande, et **un contrôle qualité indépendant** qui mesure le
résultat avant de te dire « c'est prêt ». La vidéo finie arrive dans un dossier **A-PUBLIER**, avec titre,
description, tags, miniatures et sous-titres prêts à copier-coller. **C'est toi qui publies.**

```text
$ bin/video-kit plan "coupe les silences de interview.mp4 et ajoute des sous-titres"
Plan pour : coupe les silences de interview.mp4 et ajoute des sous-titres
  • Couper les silences (timeline non destructive, rendu ffmpeg)  [suppression-silences ; gratuit]
  • Transcription et sous-titres SRT (whisper.cpp, local)  [transcription ; gratuit]
  • Montage et export avec ffmpeg (couper, assembler, recadrer, incruster)  [montage-ffmpeg ; gratuit]
  • Contrôle qualité d'un export (format, noir, figé, son, sous-titres, palette, VMAF/SSIM)  [controle-qualite ; gratuit]
Skills à charger : aucune
Outils : video-kit montage, video-kit sous-titres, whisper-cli, ffmpeg, ffprobe, video-kit qc
Budget : 0.0 EUR disponibles ce mois-ci (aucune action payante possible)
Matériel : transcription : whisper.cpp, modèle ggml-base.bin, accélération Metal (Apple Silicon)
…
```

<sub>Sortie réelle (extrait) de la commande, telle qu'elle s'affiche dans le terminal.</sub>

---

## 🚀 Installation

<table>
<tr>
<td width="50%" valign="top">

### 🍎 Mac (M1 ou plus récent conseillé)

**Le plus simple : laisse Claude Code tout faire.** Colle ceci dans Claude Code :

```text
Clone https://github.com/eulogep/kit-montage-video dans ~/kit-montage-video, puis lance ./install.sh et dis-moi quand c'est fini.
```

**Ou dans le Terminal :**

```bash
git clone https://github.com/eulogep/kit-montage-video.git ~/kit-montage-video \
  && cd ~/kit-montage-video && ./install.sh
```

</td>
<td width="50%" valign="top">

### 🪟 Windows 10 / 11

**Avec Claude Code.** Colle ceci dans Claude Code :

```text
Clone https://github.com/eulogep/kit-montage-video dans mon dossier utilisateur, puis lance install.ps1 avec PowerShell et dis-moi quand c'est fini.
```

**Ou dans PowerShell :**

```powershell
git clone https://github.com/eulogep/kit-montage-video.git "$env:USERPROFILE\kit-montage-video"; cd "$env:USERPROFILE\kit-montage-video"; powershell -ExecutionPolicy Bypass -File .\install.ps1
```

> ⚠️ Le chemin Windows **n'a pas encore été testé sur une vraie machine Windows**.

</td>
</tr>
</table>

<details>
<summary><b>Options d'installation, profils et cas particuliers</b></summary>

<br>

**Mac**
- Profils : `./install.sh --profil minimal|standard|montage|motion|audio|analyse|ia|complet` (défaut : `complet`).
  `./install.sh --no-extras` reste accepté (= `--profil standard`).
- `./install.sh --dry-run` affiche le plan sans rien modifier.
- L'installation peut demander ton mot de passe Mac (pour Homebrew). Tu peux la relancer sans risque : seul ce qui
  manque est installé.
- Mac Intel : ffmpeg et yt-dlp n'ont pas de binaire Homebrew précompilé, la compilation peut être longue (non testé).
- CLI seule, installée globalement (sans dépendance, Python 3.9+) : `pipx install .` ou
  `pip install --no-build-isolation --no-deps .`. Une formule Homebrew est dans `packaging/homebrew/video-kit.rb`.

**Windows**
- Pas de Git ? Bouton vert **Code → Download ZIP** sur GitHub, décompresse, puis clic droit sur `install.ps1` →
  **Exécuter avec PowerShell**.
- `-DryRun` affiche le plan sans rien modifier ; `-Profil standard` (ou `-SansExtras`) pour une installation légère.
- Les outils sont installés avec `winget` (ffmpeg, yt-dlp, Python, Node, Git, Blender, OBS). Les voix locales
  Kokoro et Supertonic ne sont installées que sur Mac.

**Après l'installation (Mac et Windows)**
- Le dossier **A-PUBLIER** s'ouvre tout seul dans le Finder ou l'Explorateur.
- Vérifie l'installation : `bin/video-kit doctor`, ou demande à Claude « lance le diagnostic du kit ».
- Plugin optionnel, **dans Claude Code** (puis quitte et relance Claude Code) :
  ```text
  /plugin marketplace add DojoCodingLabs/remotion-superpowers
  /plugin install remotion-superpowers@remotion-superpowers
  ```
- Le plugin **ecc** (everything-claude-code) n'est plus recommandé par défaut : il ajoute 328 skills, 72 agents et
  des hooks qui chevauchent ce kit (voir [SKILLS_REGISTRY.md](docs/SKILLS_REGISTRY.md)).

</details>

---

## 🎬 Ce que tu peux demander

<table>
<tr>
<td width="33%" valign="top">

### ✂️ Monter
- Couper les silences et les « euh »
- **Monter par le texte** : tu corriges la transcription, la vidéo suit
- Exports **OTIO, EDL, FCPXML** pour ton logiciel de montage
- Rendu à l'image près, originaux jamais touchés

</td>
<td width="33%" valign="top">

### 🎨 Créer
- Motion design en HTML/GSAP avec **HyperFrames** (~450 blocs prêts)
- Vidéos en React avec **Remotion**
- 3D « toon » avec **Blender**
- Génération d'images avec **ComfyUI** en local

</td>
<td width="33%" valign="top">

### 🎙️ Écouter
- Sous-titres **SRT, VTT, ASS**, karaoké, style de ta marque
- Son à **−14 LUFS** en deux passes
- Débruitage, musique baissée sous la voix
- Voix off locales (Kokoro, Supertonic)

</td>
</tr>
<tr>
<td valign="top">

### 🎥 Réaliser
- Du **brief** au script, puis au storyboard et à la maquette
- Chaque chiffre du script doit avoir **sa source**
- Tes retours, scène par scène : seule la scène modifiée est recalculée

</td>
<td valign="top">

### 🔬 Contrôler
- Format, images noires ou figées, sonie, sous-titres
- **Couleurs de ta marque** (CIEDE2000) et contraste WCAG
- Qualité perceptuelle **VMAF, SSIM, PSNR**
- Claude **regarde** la vidéo (`watch-video`)
- **Tableau de bord** : la prochaine action de chaque projet

</td>
<td valign="top">

### 📦 Publier
- Une fiche de création pour chaque chaîne
- Pour chaque vidéo : titre, description, tags, **3 miniatures**, sous-titres
- Titres, SEO et Shorts avec `youtube-marketing`
- **Rien n'est envoyé** sur YouTube ou TikTok

</td>
</tr>
</table>

**Exemples de demandes à Claude**

> « Crée une chaîne YouTube *Le Pourquoi des Choses* et prépare sa fiche dans A-PUBLIER »
> « Fais une vidéo HyperFrames de 30 s en 9:16 pour présenter mon produit »
> « Regarde cette vidéo et juge mon montage : &lt;lien&gt; »
> « Coupe les silences de mon enregistrement et ajoute des sous-titres style TikTok »
> « Réalise un Short de 40 s à partir de ce brief, montre-moi le storyboard avant le rendu »
> « Génère une voix off anglaise avec Kokoro pour ce script »
> « Où en suis-je ? Montre-moi le tableau de bord »

---

## 🧭 De l'idée au dossier de publication

```mermaid
flowchart LR
    A["💬 Ta demande"] --> B["🧭 video-kit plan<br/>skills, outils, coûts"]
    B --> C["✍️ Script + storyboard<br/>chaque chiffre sourcé"]
    C --> D{"👀 Tu valides"}
    D -- "retours" --> C
    D -- "ok" --> E["🎬 Montage · motion<br/>voix · sous-titres"]
    E --> F["🔬 video-kit qc<br/>mesures"]
    F --> G["👁️ watch-video<br/>Claude regarde"]
    G --> H["📁 A-PUBLIER"]
    H --> I["🙋 Tu publies toi-même"]

    B -. payant .-> P["💸 Bloqué sans<br/>accord ni budget"]
    F -. "non conforme" .-> E

    classDef you fill:#FF5A36,stroke:#FF5A36,color:#fff;
    classDef kit fill:#1B1535,stroke:#6D5BFF,color:#fff;
    classDef stop fill:#2A0F1E,stroke:#FF3B30,color:#fff,stroke-dasharray:4 3;
    class A,D,I you;
    class B,C,E,F,G,H kit;
    class P stop;
```

Toute vidéo finie passe par la skill **`a-publier`**, qui relance le contrôle qualité et **refuse une vidéo non
conforme**. Elle refuse aussi une maquette dont la voix vient de `say`, la voix système de macOS (voir les
garde-fous).

```text
~/Downloads/A-PUBLIER/
├── LISEZ-MOI.md                         ← toutes les chaînes et vidéos prêtes
└── Ma Chaîne/
    ├── 00-CHAINE/0-CREER-LA-CHAINE.md   ← nom, @, description, mots-clés, bio, images
    ├── 01-titre-de-la-video/
    │   ├── 0-TOUT-COPIER.md             ← titre, description, tags, réglages Studio, faits vérifiés
    │   ├── 1-VIDEO.mp4
    │   ├── 2-MINIATURE-A-recommandee.png · 3-miniature-B-pour-le-test.png · 4-miniature-C-de-reserve.png
    │   └── 5-sous-titres-FR.srt
    └── publie/                          ← déplace ici une vidéo une fois en ligne
```

<sub>Emplacement : `~/Downloads/A-PUBLIER` sur Mac, `C:\Users\<toi>\Downloads\A-PUBLIER` sur Windows.</sub>

---

## 📊 Des preuves, pas des promesses

Chaque fonction du kit a été **mesurée**, et chaque test a été mis à l'épreuve : on a injecté des défauts
volontaires dans le code pour vérifier que les tests les détectent.

| Ce qui est mesuré | Résultat |
|---|---|
| ✂️ Coupe des silences : bords retrouvés (3 voix, avec et sans bruit) | **0 à 15 ms** d'écart |
| 🎞️ Maquette du réalisateur, 5 scènes | **812 images sur 812** attendues |
| 💬 Début des sous-titres de la maquette contre le début réel de la parole | **+3 à +13 ms** |
| 🔊 Son final | **−14,0 LUFS**, crête −1,0 dBTP |
| 📝 Transcription whisper.cpp, modèle base, Apple Silicon | **15,8× plus rapide** que le temps réel |
| 👁️ `watch-video` sur un montage rapide : plans dont Claude voit au moins une image | **58,6 % → 96,6 %**, même coût par plan |
| 🧠 Instructions de skills à lire, selon le plan (médiane de 21 demandes testées) | **4 240** caractères au lieu de 57 761 |
| 🔁 Rendu après modification d'une seule scène | **10,4 s** au lieu de 18,9 s |
| 🎚️ Qualité perceptuelle H.264, CRF 23 contre l'original sans perte | **VMAF 96,74** · SSIM 0,9956 |
| ⏱️ Benchmarks répétés (5 essais) : dispersion des temps | coefficient de variation **≤ 6,3 %** |
| ♻️ Réinstallation sans changement | **0,53 s, aucune action** |
| 🧭 Savoir où en sont 4 films, 2 projets, le budget et les marques | **1 commande** au lieu de 13, 0,74 s au lieu de 3,50 s |

| Tests | Résultat |
|---|---|
| Tests Python du kit | **173 / 173** sous Python 3.15 ; 172 + 1 ignoré sous Python 3.9 |
| Défauts injectés volontairement (P2, P3, P4, P5) | **15/15, 19/19, 18/18, 22/22 détectés** |
| CI GitHub (macOS + Ubuntu) | tests, shellcheck, registre des skills, SBOM, empaquetage |
| Tests Node des skills HyperFrames embarquées | 456 / 498 ; les 38 échecs viennent des tests eux-mêmes (dont 30 cassés par une espace dans le chemin du disque de test), [causes vérifiées une à une](docs/TEST_REPORT.md) |

> [!NOTE]
> Ces mesures portent sur des **médias synthétiques** (mires FFmpeg, voix de synthèse macOS), générés sur un seul Mac
> Apple Silicon. Elles sont reproductibles et sans droits d'auteur, mais ne prédisent pas le résultat sur tes propres
> tournages. Tous les chiffres, avec leur méthode : [BENCHMARKS.md](docs/BENCHMARKS.md) · [TEST_REPORT.md](docs/TEST_REPORT.md).

---

## 🔐 Les garde-fous

Le kit ajoute à `~/.claude/CLAUDE.md` un **bloc de règles délimité**, sauvegardé avant toute modification et retiré
à la désinstallation. Ces règles s'appliquent dans tous tes dossiers.

| | Règle | Comment elle est tenue |
|---|---|---|
| 💸 | **Aucune dépense sans ton accord** | Budget mensuel **à 0 € par défaut**, alerte à 80 %. ComfyUI sur un serveur distant exige ton accord explicite, un coût déclaré et un budget suffisant ; sinon le kit refuse (code de sortie 4) et rien n'est envoyé. |
| 📤 | **Aucun envoi sans ton accord** | Aucun média privé envoyé à un service en ligne. Aucune publication automatique : c'est toi qui publies. |
| 🧾 | **Aucun chiffre inventé** | Dans un script, chaque chiffre doit avoir sa source. `youtube-marketing` n'affiche aucune statistique sans connecteur autorisé. |
| 🎞️ | **Tes originaux restent intacts** | Projets organisés en dossiers raw, bronze, silver et gold : le kit ne travaille que sur des copies. `projet verifier` compare les originaux à leur empreinte SHA-256. |
| ↩️ | **Tout est annulable** | `rollback` et `uninstall` déplacent les fichiers dans une sauvegarde au lieu de les effacer. |
| 🔒 | **Rien n'est installé à l'aveugle** | Versions épinglées avec empreintes SHA-256, téléchargements limités à une liste de domaines, nomenclature des composants (SBOM CycloneDX), télémétrie HyperFrames et Remotion désactivée. |
| ⚖️ | **Licences respectées** | La licence macOS (§2.F) réserve la voix `say` à un usage personnel : `a-publier` refuse les maquettes qui l'utilisent. Remotion demande une licence payante au-delà de 3 salariés. |

---

## 🧰 Commandes du kit

<details>
<summary><b>Voir toutes les commandes <code>bin/video-kit</code></b></summary>

```bash
# Installation et santé
bin/video-kit doctor              # diagnostic (+ --integrite pour vérifier les SHA-256 des modèles)
bin/video-kit status              # ce qui est installé, par quelle transaction
bin/video-kit profiles            # contenu de chaque profil
bin/video-kit update              # réappliquer les versions épinglées (après git pull)
bin/video-kit rollback            # annuler la dernière installation (rien n'est effacé)
bin/video-kit uninstall           # retirer ce que le kit a installé (annulable)

# Préparer
bin/video-kit tableau                                      # où en suis-je : actions classées, films, projets, budget (--ouvrir : page)
bin/video-kit plan "coupe les silences de interview.mp4"   # skills, outils, coûts et vérifications pour une demande
bin/video-kit projet creer ~/Videos/mon-projet             # projet raw/bronze/silver/gold, originaux vérifiables
bin/video-kit marque creer "Ma marque"                     # identité de marque → design.md lu par HyperFrames
bin/video-kit memoire liste                                # mémoire locale (préférences, recettes, erreurs)
bin/video-kit budget --definir 10                          # budget mensuel (0 par défaut) · --rapport · --video <dossier> · --corriger ID · --csv

# Monter
bin/video-kit montage silences m001 --projet ~/Videos/mon-projet   # coupe des silences → timeline + OTIO/EDL/FCPXML
bin/video-kit montage texte m001 --projet ~/Videos/mon-projet --hesitations   # montage par le texte, « euh » retirés
bin/video-kit sous-titres m001 --projet ~/Videos/mon-projet --preset shorts   # SRT, VTT, ASS (style de marque)
bin/video-kit audio normaliser voix.wav voix-14.wav        # −14 LUFS en 2 passes (aussi : mesurer, debruiter, ducking)

# Réaliser et générer
bin/video-kit realiser creer ~/Videos/film --titre "Mon film" --format shorts   # brief → script → storyboard → maquette → qc
bin/video-kit generer lancer --workflow wf-api.json --valeur prompt="…" --sortie images/   # ComfyUI local (distant : accord + budget)

# Contrôler et mesurer
bin/video-kit qc export.mp4 --brief shorts --srt st.srt [--reference master.mov]   # contrôle qualité (+ VMAF/SSIM/PSNR)
bin/video-kit qc film.mp4 --brief youtube --marque "Ma marque"   # + couleurs de la marque (mesure ; --palette-min pour alerter)
bin/video-kit benchmark --repetitions 5 --warmup   # mesures répétées (médiane, écart-type, CV%, VMAF) et --comparer

# Chaîne d'approvisionnement
bin/video-kit sbom --verifier     # nomenclature CycloneDX 1.5 (composants, SHA-256, licences, --provenance)
bin/video-kit package --wheel dist/  # empaquetage pip/pipx sans dépendance (ou --homebrew pour un tap)
```

Guide pas à pas pour monteurs non développeurs : [USER_GUIDE.md](docs/USER_GUIDE.md).

</details>

---

## 📦 Ce qui est installé

<details>
<summary><b>Outils système</b> : ffmpeg, Whisper, yt-dlp, Node, Blender, OBS…</summary>

<br>

| Outil | Rôle |
|---|---|
| `ffmpeg` + `ffmpeg-full` | Découpe, encodage, sous-titres incrustés, texte, audio |
| `yt-dlp` | Télécharger des vidéos YouTube, TikTok, Instagram… |
| `whisper-cpp` + `openai-whisper` | Transcription et sous-titres au mot près |
| `node` | Pour Remotion et HyperFrames |
| `uv` + `python@3.13` | Outils Python (auto-editor, scenedetect, TTS) |
| `tesseract` | Lire le texte dans une image (OCR) |
| `rubberband` | Accélérer ou ralentir une voix sans changer sa hauteur |
| `espeak-ng` | Synthèse vocale de secours |
| **Blender**, **OBS** | 3D (scènes « toon », objets) · enregistrement d'écran |

</details>

<details>
<summary><b>Modèles locaux</b> dans <code>~/.claude/models/</code></summary>

<br>

- **Whisper** : `ggml-base.bin` (rapide), `ggml-large-v3-turbo-q5_0.bin` (précis)
- **Kokoro** : `kokoro/kokoro-v1.0.onnx` + `voices-v1.0.bin` (voix anglaises gratuites, en local)
- **Supertonic** (voix FR/EN) : téléchargé au premier usage

Les paquets Python sont dans `~/.claude/video-venv` (`source ~/.claude/video-venv/bin/activate`), installés depuis un
verrou avec empreintes (`manifests/python/requirements.lock`). Toutes les versions et empreintes SHA-256 sont dans
`manifests/components.json`. La télémétrie HyperFrames est désactivée par défaut (`--telemetrie` pour la garder).

</details>

<details>
<summary><b>Skills Claude Code</b> dans <code>~/.claude/skills/</code></summary>

<br>

| Skill | Rôle |
|---|---|
| **`a-publier`** | Crée `~/Downloads/A-PUBLIER/<Chaîne>/` : fiche de création de chaîne, puis un dossier par vidéo avec `0-TOUT-COPIER.md` (titre, description, tags, réglages), la vidéo, 3 miniatures et les sous-titres. Inclut le module qualité. |
| `hyperframes` (+ `hyperframes-cli`, `hyperframes-registry`) | Vidéos composées en HTML/GSAP, rendues en MP4 : explainers, lancements, données, vertical, sous-titres, ~450 blocs prêts à l'emploi |
| `media-use` | Musique, effets sonores, logos, voix off, transcription, étalonnage, mixage (voie gratuite locale ou HeyGen payante) |
| `reverse-any-video`, `style-sampling` | Profil `complet` seulement : **fonctions HyperFrames Pro (abonnement payant)** pour reconstruire une vidéo ou produire un épisode dans un style éprouvé |
| `remotion-best-practices` | Vidéo en React avec Remotion (licence payante pour une entreprise de plus de 3 salariés) |
| `watch-video` | Claude « regarde » une vidéo : une image par plan, planches de l'accroche, transcription, mesures de rythme |
| `youtube-marketing` | Titres, miniatures, SEO, Shorts ; toute écriture sur ta chaîne demande ta confirmation |

**Plugin optionnel** : `remotion-superpowers` (musique, voix, stock Pexels, sous-titres TikTok, transitions ; certaines
fonctions demandent des clés API **payantes**, à régler avec `/setup`).
**Serveur MCP** : `remotion-documentation`, la doc Remotion à jour, sans compte.

</details>

<details>
<summary><b>Comptes : qu'est-ce qui est obligatoire ?</b></summary>

<br>

| | Obligatoire ? |
|---|---|
| GitHub | **Non** (dépôt public) |
| Claude Code (abonnement Claude Pro/Max ou clé API) | **Oui** |
| Homebrew | Installé automatiquement |
| ElevenLabs, Pexels, Suno, etc. | Non, seulement pour des fonctions payantes optionnelles |

</details>

---

## 🧪 Ce qui n'est pas encore prouvé

Ce qui n'a pas été testé est dit tel quel :

- **Windows** et **Mac Intel** : non testés sur une vraie machine.
- **Import dans Resolve, Premiere, Final Cut ou Kdenlive** : non testé. Les exports sont seulement relus par
  OpenTimelineIO.
- **ComfyUI** : testé seulement contre un serveur simulé, construit à partir de son code source.
- **Voix publiable** : la voix `say` sert aux maquettes. Pour publier, utilise ta propre voix enregistrée ou une
  voix dont la licence le permet.
- **Texte à l'écran** : ne s'incruste dans l'image qu'avec `ffmpeg-full`.
- **Rythme musical** (`watch-video`) : mesuré seulement sur des impulsions synthétiques, pas sur de la vraie musique.
- **Durée d'une installation complète** : non mesurée.
- **Tableau de bord** : affichage vérifié dans WebKit (aperçu macOS) seulement, pas encore essayé par des monteurs.

---

## 🏗️ Sous le capot

Claude Code reste l'interface. Le kit n'ajoute **pas** un second agent : il ajoute des **outils déterministes et
testés**, des **manifestes** qui décrivent ce qui est disponible, et des **règles** pour Claude. Tout ce qui peut être
calculé (installer, vérifier, mesurer, contrôler, planifier) l'est par du code, pas par un modèle. Le code du kit
n'utilise que la bibliothèque standard de Python.

```text
bin/video-kit ──> tools/video_kit/
   installer · doctor · qc · bench · registry          P0  fondations
   planner · memory · brand · project                  P1  plan, mémoire, marque
   timeline · editing · captions · audio · workflows   P2  montage, sous-titres, audio
   colors · generation · director                      P3  réalisateur, couleurs, ComfyUI
   quality · costs · sbom · packaging_tool             P4  VMAF, coûts, SBOM, paquets
   dashboard                                           P5  tableau de bord (lecture seule)
```

Pas d'éditeur maison : HyperFrames Studio sert au motion, et tes timelines s'ouvrent dans Resolve, Kdenlive ou
Final Cut. Chaque phase a son point de restauration (`restore/pre-p0` à `restore/pre-p5`)
([ROADMAP.md](docs/ROADMAP.md)).

---

## 📚 Documentation

| Pour… | Lire |
|---|---|
| Utiliser le kit sans être développeur | [USER_GUIDE.md](docs/USER_GUIDE.md) |
| Installer, annuler | [INSTALLATION.md](docs/INSTALLATION.md) · [ROLLBACK.md](docs/ROLLBACK.md) |
| Enchaîner les étapes d'une vidéo | [WORKFLOWS.md](docs/WORKFLOWS.md) |
| Comprendre l'architecture | [ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Sécurité et licences | [SECURITY.md](docs/SECURITY.md) · [LICENSE_AUDIT.md](docs/LICENSE_AUDIT.md) · [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |
| Vérifier les chiffres | [TEST_REPORT.md](docs/TEST_REPORT.md) · [BENCHMARKS.md](docs/BENCHMARKS.md) |
| Suivre les évolutions | [CHANGELOG.md](CHANGELOG.md) · [ROADMAP.md](docs/ROADMAP.md) · [PROJECT_AUDIT.md](docs/PROJECT_AUDIT.md) |
| Skills et serveurs MCP | [SKILLS_REGISTRY.md](docs/SKILLS_REGISTRY.md) · [MCP_REGISTRY.md](docs/MCP_REGISTRY.md) |

---

## 🙏 Crédits

- Kit d'origine : [imraninho366/kit-montage-video](https://github.com/imraninho366/kit-montage-video)
- HyperFrames : [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) (Apache-2.0 ; skills figées sur
  la version 0.10.25, CLI épinglé assorti)
- Remotion Superpowers : [DojoCodingLabs/remotion-superpowers](https://github.com/DojoCodingLabs/remotion-superpowers)
- ECC : [affaan-m/everything-claude-code](https://github.com/affaan-m/everything-claude-code)
- Kokoro ONNX : [thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) · Supertonic :
  [supertone-inc/supertonic](https://github.com/supertone-inc/supertonic) (modèle sous licence OpenRAIL-M)

Licences et mentions des composants tiers : [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Le code propre au kit est sous licence **MIT** ([LICENSE](LICENSE)).

<div align="center">

<br>

**Tu demandes. Claude réalise. Le kit vérifie. Tu publies.**

<sub>Fait pour Claude Code · traitement local par défaut · aucun service payant sans ton accord</sub>

</div>
