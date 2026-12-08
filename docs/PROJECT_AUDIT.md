# Audit du kit montage vidéo — phase P0

> Audit réalisé en P0 (état du dépôt avant modifications). Évolutions depuis : `CHANGELOG.md` (P1 : HyperFrames 0.10.25,
> planificateur, mémoire, marques, projets).

Audit réalisé le 2026-12-08 sur `imraninho366/kit-montage-video` @ `5b4660a` (branche `main`),
comparé à l'archive `kit-montage-video-main (1).zip` fournie. Machine de vérification : macOS 26.2,
Apple Silicon (arm64), 16 Go, ffmpeg 9.0.1, whisper.cpp 1.9.6, Node 26.8.1, Python 3.15.2.

Les preuves (commandes, sorties) sont rappelées pour chaque constat. Rien n'est affirmé sans vérification ;
ce qui n'a pas pu être testé est marqué **non testé**.

## 1. Cartographie de l'existant

| Élément | Contenu | Origine |
|---|---|---|
| `install.sh` (121 lignes) | Homebrew, 13 formules, 2 casks, Claude Code, copie des skills, modèles Whisper/Kokoro, venv Python, MCP Remotion, A-PUBLIER | local |
| `install.ps1` (96 lignes) | winget (ffmpeg, yt-dlp, Python, Node, Git, Blender, OBS), skills, modèles Whisper, pip | local |
| `skills/` (14 skills, 474 fichiers) | voir `docs/SKILLS_REGISTRY.md` | 2 locales, 12 upstream |
| Tests | 26 fichiers `*.test.mjs` (163 tests) + 1 `*_test.py` | tous upstream (HyperFrames) |
| CI, LICENSE, CHANGELOG | absents | — |

**L'archive ZIP n'est pas la version actuelle du dépôt** : le dépôt a depuis retiré les 4 skills Higgsfield
(commit `c23e750`), ajouté `a-publier`, `install.ps1` et `CLAUDE.md`. Le ZIP contenait 18 skills, le dépôt 14.

### Provenance des skills (vérifiée par empreinte git)

La provenance a été établie en comparant `git hash-object` de chaque fichier aux versions historiques upstream.

| Skills | Source | Instantané |
|---|---|---|
| hyperframes, -core, -animation, -keyframes, -creative, -cli, -registry, -studio, -audio, general-video, media-use | heygen-com/hyperframes (Apache-2.0) | commit `0c2c424` (2026-09-28) et `2195db5` (2026-09-29) = CLI **0.8.87** ; aucune modification locale |
| remotion-best-practices | remotion-dev/skills | commit `937ffb3` (2026-02-26) ; **dépôt sans licence** |
| youtube-marketing | adityaarsharma/youtube-marketing-skills (MIT) | copie (licence conservée dans `LICENCE-amont.txt`) |
| a-publier, watch-video | développées dans ce dépôt | — |

## 2. Vérification des constats du premier audit

| # | Constat initial | Verdict | Preuve |
|---|---|---|---|
| 1 | Installation principalement réservée à macOS | **Partiellement corrigé avant cet audit, mais incomplet** | `install.ps1` existe (commit `e11a688`) mais n'installe ni whisper.cpp (`whisper-cli`, utilisé par watch-video) ni les voix ; watch-video utilisait `/tmp/…` (invalide sous Windows). Aucun support Linux. |
| 2 | Chemin Homebrew incompatible Mac Intel | **Confirmé, et plus large** | `eval "$(/opt/homebrew/bin/brew shellenv)"` en dur (ligne 20) : sur Intel Homebrew est dans `/usr/local` → échec, script arrêté par `set -e`. De plus l'API Homebrew ne publie **aucun binaire Intel** pour ffmpeg, ffmpeg-full, yt-dlp (bouteilles : arm64_tahoe/sequoia/golden_gate, linux) : compilation depuis les sources. |
| 3 | Dépendances `@latest` | **Confirmé, avec incohérence** | `hyperframes@latest`, `@remotion/cli@latest`, `@remotion/mcp@latest`. Le CLI latest (0.10.24) n'est pas celui des skills embarquées (0.8.87) alors que HyperFrames déclare que « les skills sont versionnées avec le CLI ». Les paquets Python n'étaient pas épinglés. |
| 4 | Erreurs ignorées par `\|\| true` | **Confirmé** | lignes 83, 87, 103 ; et `brew install X && ok \|\| echo ⚠` (ligne 29) avale l'échec d'outils indispensables (ffmpeg, whisper-cpp). Le message final « Installation terminée » est inconditionnel ; le code de sortie vaut 0 même si ffmpeg a échoué. |
| 5 | Messages de réussite MCP trompeurs | **Confirmé** | ligne 103-104 : `claude mcp add … >/dev/null 2>&1 \|\| true` puis `ok "remotion-documentation"` toujours affiché. Même chose dans `install.ps1` (ligne 72-73). |
| 6 | Modèles Whisper sans contrôle d'intégrité | **Confirmé** (et modèles Kokoro aussi) | `curl -L --fail -o …` sans empreinte ; un téléchargement interrompu laisse un fichier partiel au nom définitif, ensuite considéré « déjà présent ». |
| 7 | Répertoire temporaire fixe pour Watch Video | **Confirmé** | `mkdir -p /tmp/watch-video && cd /tmp/watch-video` : collisions entre analyses simultanées, données d'un autre utilisateur lisibles, et la vidéo locale était **copiée** (`cp`), doublant l'espace disque. |
| 8 | Pas de licence générale | **Confirmé** | `gh api repos/imraninho366/kit-montage-video` → `license: null`. Sans licence, personne n'a juridiquement le droit de réutiliser le code local. **Décision du propriétaire requise.** |
| 9 | Pas de CI | **Confirmé** | aucun dossier `.github/`. |
| 10 | Pas de rollback centralisé | **Confirmé, avec un effet de bord** | les anciennes versions sont renommées `<skill>.bak.<horodatage>` **dans** `~/.claude/skills/` : Claude Code y trouve un `SKILL.md` avec le même `name` → skills en double chargées (contexte gaspillé, routage ambigu). Aucun mécanisme pour restaurer. |
| 11 | Chevauchements Skills / HyperFrames / Remotion / ECC | **Confirmé et chiffré** | ECC v2.2.3 : 328 skills, 72 agents, hooks actifs par défaut, dont ~11 skills vidéo qui recouvrent HyperFrames/Remotion (remotion-video-creation, motion-*, video-editing). remotion-superpowers : 14 skills + 3 MCP (dont TwelveLabs et Replicate payants). |
| 12 | YouTube Marketing orientée WordPress | **Confirmé, et plus problématique** | profil codé en dur de la chaîne POSIMYTH (abonnés, code promo YOUTUBE10, heures IST) ; exige des données live (MCP youtube-analytics, DataForSEO) non installées ; `/youtube-batch-seo` et `/youtube-pin-comment` **écrivent sur YouTube**, contre la règle du kit « l'utilisateur publie lui-même ». |
| 13 | Dépendances à des comptes ou clés API | **Confirmé** | variables lues par les scripts : `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`, `ELEVENLABS_API_KEY`, `HEYGEN_API_KEY`, `HYPERFRAMES_API_KEY` ; plugins : `TWELVELABS_API_KEY`, `PEXELS_API_KEY`, `REPLICATE_API_TOKEN`. Aucune n'est requise pour le cœur local. |

Premier audit : « 25 tests réussis ». **Réalité : 26 fichiers, 163 tests ; 151 réussis, 10 échecs, 2 ignorés**
(détail et causes dans `docs/TEST_REPORT.md`).

## 3. Constats supplémentaires

| Gravité | Constat | Preuve / effet |
|---|---|---|
| **Élevée** | `a_publier.py` peut supprimer la vidéo à ranger | `lier()` fait `dst.unlink()` avant de lier `src` ; si `--video` désigne déjà le fichier rangé, la source est supprimée puis introuvable (plantage ; perte totale si le fichier était une copie sur un autre disque). Reproduit par un test (échoue sur l'ancien code). |
| **Élevée** | Relancer `install.sh` rétrograde les skills | copie inconditionnelle de l'instantané : une skill mise à jour par `npx hyperframes skills update` ou modifiée par l'utilisateur est remplacée par l'ancienne version. |
| Moyenne | Télémétrie active par défaut | `media-use/scripts/lib/telemetry.mjs` envoie des évènements à PostHog (`us.i.posthog.com`) ; si l'utilisateur est connecté à HeyGen, l'usage est rattaché à son e-mail. Désactivable par `HYPERFRAMES_NO_TELEMETRY=1` ou `DO_NOT_TRACK=1`. |
| Moyenne | Skill sans licence redistribuée | `remotion-best-practices` vient de `remotion-dev/skills`, dépôt sans fichier LICENSE ni champ `license` (paquet `private`). |
| Moyenne | Dépendance archivée | `supertonic` (voix FR) : dépôt archivé (`supertone-oss-archive/supertonic`). |
| Moyenne | Python Homebrew cassé non détecté | sur la machine d'audit, `python@3.13` de Homebrew a `platform.mac_ver()` vide ; `uv` le refuse. L'ancien script masquait l'échec de `uv venv` par `\|\| true`. |
| Faible | `openai-whisper` installé sans usage | aucune skill n'appelle la CLI `whisper` ; ~2 Go (PyTorch), redondant avec whisper.cpp. |
| Faible | Bogue upstream des tests sur chemin avec espace | `new URL(...).pathname` (5 tests media-use) : échoue si le chemin contient un espace (fréquent sous Windows : `C:\Users\Prénom Nom`). Toujours présent sur `main` upstream. |

## 4. Ce qui a été corrigé en P0

Voir `CHANGELOG.md` pour la liste complète, `docs/TEST_REPORT.md` pour les preuves.

- Installateur `video-kit` (Python standard) : profils, versions épinglées, empreintes SHA-256, verrou Python avec
  empreintes, idempotence, journal de transactions, `rollback`, `uninstall`, `doctor`, code de sortie honnête,
  détection Apple Silicon / Intel / Linux / Windows, sudo jamais utilisé sans autorisation explicite.
- Les copies de sauvegarde ne sont plus créées dans `~/.claude/skills` ; les anciennes `*.bak.*` en sont sorties.
- Les skills modifiées hors du kit ne sont plus écrasées (sauf `--force`, avec sauvegarde).
- MCP : déclaration vérifiée par `claude mcp get` avant d'afficher un succès.
- Télémétrie HyperFrames/media-use coupée par défaut (`--telemetrie` pour la garder).
- `watch-video` : dossier temporaire unique, source jamais copiée ni modifiée, échantillonnage adaptatif par plan,
  cache, mesures objectives, règles contre l'injection de consignes et contre les affirmations de rétention.
- `a-publier` : bogue de suppression corrigé ; contrôle qualité avant rangement (refus si non conforme).
- Contrôle qualité indépendant (`video-kit qc`).
- 48 tests Python ajoutés, lanceur global, CI GitHub Actions (rédigée, **non exécutée** : pas de droit de push).

## 5. Décisions qui reviennent au propriétaire du dépôt

1. **Licence** du code local (`a-publier`, `watch-video`, `tools/`, scripts d'installation).
2. **remotion-best-practices** : continuer à la redistribuer (droits incertains) ou la faire installer depuis
   l'upstream (`npx skills add remotion-dev/skills`) sans la copier dans le dépôt.
3. **Higgsfield** : la mission demande de préserver ces skills, mais le propriétaire les a retirées (`c23e750`).
   Elles n'ont pas été réintroduites.
4. **youtube-marketing** : la garder telle quelle, la généraliser (P3) ou la retirer du profil par défaut.
5. **Migration HyperFrames** vers le nouveau jeu de skills upstream (avec `reverse-any-video`) : P1.
