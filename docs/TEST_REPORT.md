# Rapport de tests

Lancer tout : `tests/run_all.sh`. Machine : macOS 26.2, Apple Silicon, 16 Go, Node 26.8.1.

## P5 — 2026-12-09

| Suite | Fin de P4 | Fin de P5 |
|---|---|---|
| Tests Python du kit | 155 / 155 | **173 / 173** sous Python 3.15.2 ; 172 + 1 ignoré sous Python 3.9.6 (OpenTimelineIO, comme avant) |
| Tests Node des skills embarquées | 498 : 456 réussis, 38 échecs connus | inchangé (aucune skill modifiée) |
| Mutations (P5) | — | **22 / 22 détectées** (échappement HTML, CSP, doublons de la liste, découverte dans les dossiers techniques, découverte arrêtée à un espace trouvé, liens suivis, profondeur, rendu périmé, qc non conforme non bloquant, voix Apple ignorée, « prête » malgré des retours, chiffre sans source ignoré, contrôle rapide de taille, contrôle SHA-256, base de mémoire créée par le tableau, storyboard périmé, code de sortie, tri des actions, contraste du thème, `--oublier`, film illisible caché, contraste de marque) |

Une mutation est d'abord passée inaperçue (« la découverte s'arrête à un espace trouvé ») : en l'examinant, le
comportement visé était lui-même discutable, car un film rangé dans un projet aurait été ignoré. Le code descend
désormais dans un projet (sauf dans ses dossiers techniques), le test vérifie les deux cas, et deux mutations
remplacent la première.

### Comment les 18 tests P5 établissent la vérité
- **Lecture seule** : empreinte (chemin, taille, date, SHA-256) de tout l'espace de travail avant et après
  `collect`, `to_text` et `to_html` avec `--integrite` ; la base de mémoire n'est pas créée.
- **Règles d'actions** : chaque règle a son cas déclencheur et un cas voisin qui ne doit pas la déclencher (script
  vide, erreurs, chiffre sans source, storyboard plus ancien que le script, rendu périmé, qc non conforme, voix
  Apple, retours ouverts et à vérifier, originaux absents, même taille modifiée vue seulement en SHA-256, projet
  sans média ou sans export, budget au seuil, estimation non réconciliée, erreur répétée, contraste de marque,
  dossier disparu, film illisible signalé et non caché).
- **Page** : titre, retour et marque piégés (`<script>`, `onerror`) rendus inoffensifs ; CSP sans `script-src` ;
  aucune URL `http(s)://` ; vidéo en `file://` encodée (dossier avec espace) ; contraste WCAG AA des deux thèmes.
- **Usage réel** : `projet creer` et `realiser creer` mémorisent leurs dossiers ; un vrai rendu, un retour, un script
  modifié puis un second rendu sont suivis par le tableau (rendu périmé, puis retour « à vérifier ») ; « où en
  suis-je ? » mène `video-kit plan` au seul tableau, sans skill.

### CI : test upstream instable
Après le commit du README (2026-12-09), la CI macOS a échoué sur `skills/media-use/audio/scripts/lib/bgm.test.mjs`
(skill HyperFrames, non modifiée par le kit), Linux restant vert. `run_all.sh` n'affichait pas le nom du test en
échec : Node, sans terminal, écrit au format TAP. Le format « spec » est désormais imposé et les échecs inattendus
sont détaillés (nom + message). Résultat : « local MusicGen starts in the home folder… » échoue par concurrence
(la boucle qui devait attendre un processus détaché fait son assertion au premier tour) : 1 échec sur 3 exécutions
identiques en CI, 0 sur 12 en local. Toléré dans `tests/known-failures.json` (1 échec au plus), cause documentée.

### Non testé en P5
- Affichage dans Chrome, Firefox, Safari et sous Windows (seul WebKit via l'aperçu macOS a été regardé) ; lecteurs
  d'écran ; lecture des vidéos `file://` dans chaque navigateur ; durée de `--integrite` sur de gros médias.

## P4 — 2026-12-09

| Suite | Fin de P3 | Fin de P4 |
|---|---|---|
| Tests Python du kit | 134 / 134 | **155 / 155** sous Python 3.15.2 ; 154 + 1 ignoré sous Python 3.9.6 (OpenTimelineIO, comme en P2/P3) |
| Tests Node des skills embarquées | 498 : 456 réussis, 38 échecs connus | inchangé (aucune skill amont modifiée) |
| Mutations (P4) | — | **18 / 18 détectées** (liste blanche de domaines, contrôle des redirections HTTP, `killpg` sur timeout, flag `--telemetrie` Remotion, alignement `AVTB` VMAF, seuil SSIM/VMAF dans `qc`, warmup des benchmarks, drapeau d'instabilité CV%, détection de régression VMAF, préservation de `montant_estime` à la réconciliation, seuil d'alerte budget, déduplication `prompt_id` coût/vidéo, neutralisation formules CSV, version `@latest` dans SBOM, regex SHA-256 dans SBOM, taille RECORD du wheel, garde d'amplitude sur son continu BPM, préférence fondamentale contre l'erreur d'octave BPM) |

### Défauts réels découverts et corrigés pendant P4
1. **`shutil.which` nu dans `installer.py`, `doctor.py`, `qc.py`, `bench.py`, `core.py`** : certains chemins passaient
   directement le résultat de `shutil.which` à `core.run` (contournant `trusted_which` si `.` était dans le PATH ou
   sous Windows). Tous remplacés par `trusted_which` + test AST de non-régression (0 `shutil.which` nu).
2. **Désalignement de base de temps dans `libvmaf`** : comparer un `.mp4` (tb 1/15360) à un `.mkv` (tb 1/1000) sans
   `settb=AVTB,setpts=N/(fps*TB)` faussait le score VMAF de ~20 points (78,94 au lieu de 98,53 sur CRF 18). Corrigé et
   verrouillé par test + mutation.
3. **Erreur d'octave à 140 BPM et faux positif sur son continu dans `rythme_audio`** : la grille 50 Hz quantifiait la
   période 140 BPM (21,43 trames) au profit de sa sous-harmonique 70 BPM (42,86 trames), et un sinus continu déclenchait
   sur le bruit numérique AAC. Passage à 100 Hz + lissage triangulaire 30 ms + seuil d'amplitude `max(flux) ≥ 0,25` :
   90/120/140 BPM mesurés à ±0,2 BPM, sinus continu renvoyant `null`.
4. **Portabilité `pip`/`pipx`** : `installer.py` (`claude-rules`) et `a_publier.py` (`controle_qualite`) supposaient un
   dépôt git (`KIT_ROOT/bin/video-kit` et `tools/video_kit`). Rendus compatibles avec un wheel installé hors dépôt
   (testé par installation réelle `pip install --no-build-isolation --no-deps .` dans un venv isolé sous Python 3.9.6
   et exécution depuis `/tmp`).

### Non testé en P4
- Publication réelle sur PyPI ou un tap Homebrew (décision du propriétaire) ; `pip install` sous Homebrew Python 3.15
  local (bloqué par le bogue connu `platform.mac_ver() == ''` de Homebrew Python sur macOS 26.2 — testé avec succès sous
  Python 3.9.6 système et par extraction du wheel sous Python 3.15.2) ; rythme audio sur corpus musical réel ; Docker.

## P3 — 2026-12-09

| Suite | Fin de P2 | Fin de P3 |
|---|---|---|
| Tests Python du kit | 108 / 108 | **134 / 134** sous Python 3.15.2 ; 133 + 1 ignoré sous Python 3.9.6 (OpenTimelineIO, comme en P2) |
| Tests Node des skills embarquées | 498 : 456 réussis, 38 échecs connus | inchangé |
| Mutations (P3) | — | **19 / 19 détectées** (terme de rotation de CIEDE2000, formule de contraste, niveau de l'alerte palette, tolérance, nom de fichier venu du serveur, confirmation distante, budget à 0, dépense non notée après échec, détection « local », http distant, chiffres à 2 chiffres, chevauchement des répliques, statut des retours, échappement HTML, clé de cache, début des répliques décalé de 100 ms, langue de la piste, marqueur de voix Apple, refus d'a-publier) |

Deux mutations sont d'abord passées inaperçues (budget à 0 : le refus arrivait par une autre règle dont le message
contenait aussi « budget » ; dépense après échec : la mutation elle-même ne touchait pas ce cas). Le test et la
mutation ont été corrigés, puis tout a été relancé.

### Comment les 26 tests P3 établissent la vérité
- **Couleurs** : CIEDE2000 comparé aux paires de référence de Sharma, Wu et Dalal (2005), à 10⁻⁴ ; Lab de #FF0000 ;
  contraste WCAG (21:1, #777 sur blanc 4,48:1) ; part de palette sur des pixels de composition connue ; `qc` sur
  aplats encodés (vert pur : 0 %, information puis alerte avec `palette_min` ; orange de marque ≥ 99 %).
- **ComfyUI** : serveur HTTP local qui reproduit les routes lues dans `server.py` (commit 58273d2) : file d'attente,
  historique (en cours, succès, erreur, sans sortie), téléchargement. Vérifiés : valeurs `{{…}}` typées et
  complètes, workflow au format interface refusé, fichier téléchargé + provenance, pas d'écrasement, nom de fichier
  `../../` neutralisé, refus distant sans confirmation, sans coût déclaré, budget à 0 ou insuffisant, http distant ;
  dépense estimée notée après succès **et** après échec ; rien n'est envoyé quand c'est refusé ; code 4 en CLI.
- **Réalisateur** : vérification du script (chiffres à 2 chiffres ou avec unité sans source, « 3 minutes » non
  signalé ; ids, durées, fichiers, couleurs, mots interdits) ; découpage des répliques ; répliques sans
  chevauchement et lisibles ; cycle des retours ; storyboard échappé ; rendu muet à l'image près (30 + 45 + 21 = 96
  images, 1920×1080), cache (0 puis 1 scène recalculée), `comparer` ; rendu avec `say` : début de chaque réplique à
  ±50 ms du début de la parole mesuré, piste `mov_text` en `fra`, −14 LUFS ±0,5, marqueur de licence présent.
- **a-publier** : une vidéo marquée « voix Apple » est refusée même avec `--ignorer-qc`, acceptée avec
  `--voix-remplacee` ; une vidéo sans marqueur passe.
- **youtube-marketing** : aucune donnée de chaîne codée en dur ; tout fichier qui cite un outil d'écriture contient
  une confirmation ; chaque fichier de `references/` porte l'avertissement.

### Non testé en P3
- ComfyUI réel (aucun serveur ici) ; génération distante réelle (payante) ; import des exports du réalisateur dans
  un logiciel de montage ; voix autres que Thomas ; écoute humaine de l'animatique ; `texte_ecran` en motion.

## P2 — 2026-12-08

| Suite | Fin de P1 | Fin de P2 |
|---|---|---|
| Tests Python du kit | 81 / 81 | **108 / 108** sous Python 3.15.2 ; 107 + 1 ignoré sous Python 3.9.6 (relecture OpenTimelineIO : seulement si `OTIO_PYTHON` désigne un Python qui l'a) |
| Tests Node des skills embarquées | 498 : 456 réussis, 38 échecs connus | inchangé (aucune skill amont modifiée) |
| shellcheck | 0 avertissement | 0 avertissement |
| Mutations (P2) | — | **15 / 15 détectées** (rendu décalé d'une image, timecode EDL, temps FCPXML arrondis, retard du débruitage non compensé, offset loudnorm, marge des silences, garde des mots trop courts, replacement des hésitations, limite de caractères, report des mots, échappement ASS, recettes non validées, écriture sur un original, coupes probables, pics audio) |

### Comment les 27 tests P2 établissent la vérité
- **Rendu à l'image près** : vidéos dont la luminance de l'image n vaut 16 + 2n ; la vidéo rendue est relue image
  par image (signalstats) et comparée à la liste attendue (30 i/s ; 29,97 i/s avec tailles mélangées et un plan muet,
  dont le silence est retrouvé à ±30 ms).
- **Exports** : timecodes EDL exacts ; temps FCPXML vérifiés comme multiples exacts d'une image ; aller-retour OTIO ;
  relecture par OpenTimelineIO 0.18.1 + adaptateurs `otio-cmx3600-adapter` et `otio-fcpx-xml-adapter` (environnement
  temporaire, jamais installés chez l'utilisateur).
- **Silences** : salves à instants connus, bords retrouvés à ±20 ms ; projet complet en ligne de commande (import,
  coupe, rendu, refus d'écraser, refus d'écrire sur un original, `projet verifier`).
- **Sous-titres** : limites de longueur, de lignes et de vitesse ; formats relus par ffmpeg ; somme des `\k` égale à
  la durée de chaque réplique ; style de marque ; report des mots sur un montage (mot à cheval sur une coupe).
- **Audio** : sonie après normalisation ; impulsion débruitée restée au même échantillon (±2) ; musique ≥ 6 dB plus
  basse sous la voix que dans les pauses.
- **watch-video** : vidéo de 3 plans de vérité connue (coupe gris → rouge non vue par le score de scène et signalée,
  mouvement de la mire > 3 × celui des plans fixes, pics audio aux secondes 1 et 4).

### Constats sur la machine (non corrigés par le kit)
- Le Python 3.15.2 de Homebrew a un module XML cassé (`pyexpat` lié à une libexpat système sans
  `XML_SetAllocTrackerActivationThreshold`). Le kit n'analyse pas de XML ; le test FCPXML lit le fichier par
  expressions régulières pour ne pas en dépendre. À signaler à Homebrew si cela gêne d'autres outils.
- Sur ce volume exFAT, Python peut réutiliser un bytecode périmé (même taille, même seconde) : `run_all.sh`
  désactive désormais le bytecode.

## P1 — 2026-12-08

| Suite | Fin de P0 | Fin de P1 |
|---|---|---|
| Tests Python du kit | 50 / 50 | **81 / 81** sous Python 3.15.2 et sous Python 3.9.6 (système macOS) |
| Tests Node des skills embarquées | 163 : 151 réussis, 10 échecs connus (HyperFrames 0.8.87) | **498 : 456 réussis, 38 échecs connus** (HyperFrames 0.10.25), 4 ignorés ; tout échec supplémentaire fait échouer la suite |
| shellcheck, `bash -n` | 0 avertissement | 0 avertissement |

### Les 38 échecs Node amont (HyperFrames v0.10.25) : causes vérifiées
Méthode : relancer chaque fichier (1) depuis une copie sans espace sur APFS, (2) depuis une copie **avec** espace
sur APFS, (3) dans le dépôt amont complet au tag v0.10.25.

| Fichier | Échecs | Cause | Preuve |
|---|---|---|---|
| media-use/audio/scripts/wait-bgm.test.mjs | 16 | espace dans le chemin (« WISSAL LRC ») | 0 sans espace, 16 avec espace, sur APFS |
| media-use/scripts/memory-output.test.mjs | 10 | idem | 0 sans espace, 10 avec espace |
| media-use/audio/scripts/gemini-pipeline.test.mjs | 4 | idem (`new URL().pathname`) | 0 sans espace, 4 avec espace |
| hyperframes/scripts/literal-media-paths.test.mjs | 5 | lit `packages/parsers` du monorepo et la skill `figma` (non embarquée) | passe dans le dépôt amont |
| hyperframes/scripts/lib/main-module.test.mjs | 1 | lit `packages/cli` du monorepo | passe dans le dépôt amont |
| hyperframes/scripts/lib/windows-exe-search.test.mjs | 1 | ouvre `skills/figma` (non embarquée) | passe dans le dépôt amont |
| media-use/audio/scripts/carve.test.mjs | 1 | « a linked folder on the way to the composition stops the carve » | **échoue aussi dans le dépôt amont** sur cette machine : défaut amont |

Le 2e test de `windows-exe-search.test.mjs` exige que tout script Python d'une skill qui lance un programme passe
par `trusted_program`. Il **échouait à cause du kit** (`a_publier.py`, `watch_video.py`) : défaut corrigé, test réussi.

### Nouveaux tests (31, `tests/python/test_p1.py`)
| Domaine | Tests | Ce qui est prouvé |
|---|---|---|
| Planificateur | 7 | 21 scénarios de routage (skills exactes, capacités requises et interdites) ; payant bloqué sans budget, envoi de médias bloqué sans accord, alternatives gratuites ; options payantes listées mais non retenues ; demande inconnue ; accents et casse ignorés ; moins d'instructions qu'en chargeant tout |
| Registre des capacités | 2 | toute référence (skill, composant, alternative, contexte) existe ; chaque skill installée est atteignable |
| Mémoire | 6 | provenance obligatoire ; oubli réel (texte absent du fichier après VACUUM) ; médias et texte > 64 Kio refusés ; boucle détectée à la 2e erreur malgré des chemins et nombres différents, remise à zéro après solution ; budget mensuel multi-devises ; export / réinitialisation (déplacement) / import ; code 3 de la CLI |
| Marques | 4 | validation (4 erreurs détectées sur 4) ; pas d'écrasement sans `--remplacer`, sauvegardes ; `design.md` au format HyperFrames, `frame.md` existant mis de côté ; `qc --marque` change le verdict des sous-titres |
| Projets | 3 | montage complet (import, proxys, export gold) : original de l'utilisateur identique (empreinte et date) ; modification et disparition détectées ; codes de sortie de la CLI |
| Migration HyperFrames | 6 | skill retirée intacte mise de côté, modifiée conservée, rollback qui la remet ; copie de l'ancien `install.sh` (sans état) mise à jour ; historique des empreintes ; version du CLI épinglée pour le lanceur des skills ; instantané = CLI épinglé ; télémétrie persistante coupée puis rétablie par rollback (faux `npx`) |
| Règles globales | 1 | bloc ajouté une fois, texte de l'utilisateur intact, retiré par `uninstall`, remis par `rollback` |
| Programmes de confiance | 2 | un faux `ffprobe` dans le dossier courant n'est jamais lancé, même avec « . » dans le PATH ; scripts des skills protégés |

### Tests par mutation (défauts réintroduits volontairement dans une copie)
| Mutation | Détectée par |
|---|---|
| le planificateur ne bloque plus le payant | `test_paid_never_without_budget…` et un scénario de routage |
| le retrait des skills ignore les modifications de l'utilisateur | `test_retired_skills_moved_if_intact_kept_if_modified…` |
| `core.run` lance le programme par son nom (dossier courant possible) | `test_program_in_working_directory_is_never_used` (après renforcement du test : la 1re version ne la détectait pas) |
| `trusted_which` accepte les entrées relatives du PATH | **non détectée** : mutation équivalente, le dossier courant reste exclu par une seconde règle |

### Essais réels (hors suite automatique)
| Essai | Résultat |
|---|---|
| Rendu HyperFrames **0.10.25** lancé comme par les skills (`plugin-cli.mjs`, version épinglée, télémétrie coupée) : `check` puis `render` draft 1080×1920 10 s | `check` ok ; rendu réussi ; `qc` : résolution, cadence, durée, codec, pixels conformes (alertes attendues : pas de piste audio, plan fixe voulu) ; image vérifiée visuellement |
| `telemetry disable` du CLI 0.10.25 dans un HOME isolé | écrit `telemetryEnabled: false` dans `~/.hyperframes/config.json` |
| Codex, OpenCode | absents de la machine : adaptateurs non réalisés |

---

# Rapport de tests — P0

Date : 2026-12-08. Machine : macOS 26.2, Apple Silicon, 16 Go. Lancer tout : `tests/run_all.sh`.

## Résultat global

| Suite | Avant P0 | Après P0 |
|---|---|---|
| Tests Python du kit (`tests/python`) | 0 | **50 / 50 réussis** sous Python 3.15.2 et sous Python 3.9.6 (Python système de macOS) |
| Tests Node upstream (`skills/**/*.test.mjs`) | 163 tests : 151 réussis, 10 échecs, 2 ignorés | identique (fichiers upstream non modifiés) ; les 10 échecs sont expliqués et tolérés nommément par `tests/known-failures.json` : tout échec supplémentaire fait échouer la suite |
| `bash -n` + shellcheck 0.11 (`-S style`) sur `install.sh`, `bin/video-kit`, `tests/run_all.sh` | install.sh seul : 0 avertissement | 0 avertissement |
| CI GitHub Actions (`.github/workflows/ci.yml`) | absente | rédigée, YAML validé ; **non exécutée** (aucun droit de push sur le dépôt) |

## Les 10 échecs upstream : causes vérifiées

| Fichier | Échecs | Cause | Preuve |
|---|---|---|---|
| media-use/audio/scripts/gemini-pipeline.test.mjs | 4 | le test fabrique un chemin avec `new URL(...).pathname` : l'espace de « WISSAL LRC » devient `%20` | relancés depuis un chemin sans espace : 4/4 et 7/7 réussis |
| media-use/audio/scripts/wait-bgm.test.mjs | 1 | idem | idem |
| hyperframes-animation/scripts/package-loader.test.mjs | 1 | suppose le monorepo HyperFrames pour résoudre la version | message : `'@hyperframes/producer@latest'` au lieu d'une version |
| hyperframes-creative/scripts/package-loader.test.mjs | 1 | idem | idem |
| media-use/scripts/compatibility.test.mjs | 3 | vérifie des workflows installés à la demande par HyperFrames, non embarqués | `ENOENT … skills/faceless-explainer` |

Correctif proposé à l'upstream (non envoyé : action publique à valider) : remplacer
`new URL("./x.mjs", import.meta.url).pathname` par `fileURLToPath(new URL("./x.mjs", import.meta.url))`.

## Couverture des nouveaux tests (50)

| Domaine | Tests | Ce qui est prouvé |
|---|---|---|
| Profils et manifestes | 7 | tous les profils se résolvent ; inclusions en losange acceptées, cycles refusés ; `complet` ⊇ ancien install.sh ; aucune version `@latest` ; tout téléchargement a un SHA-256 et une URL HTTPS ; le verrou Python a des empreintes |
| Plateformes | 1 | un composant obligatoire seulement sur macOS/Linux (whisper-cpp) n'est pas exigé sous Windows : pas de code 2 systématique |
| Téléchargement vérifié | 6 | serveur HTTP local : succès ; empreinte fausse → exception et **aucun fichier partiel** ; taille fausse ; HTTP non local refusé ; fichier corrompu existant mis de côté puis remplacé ; échec d'un composant obligatoire → code 2 |
| Skills | 5 | copie exacte (empreinte d'arborescence) ; 2e passage = 0 action ; skill modifiée hors du kit conservée ; `--force` sauvegarde hors de `~/.claude/skills` ; anciennes `*.bak.*` sorties du dossier ; index A-PUBLIER dans le HOME du test |
| Profil shell | 2 | bloc délimité ajouté une seule fois ; ancienne ligne migrée ; télémétrie gardée avec `--telemetrie` |
| Rollback / désinstallation | 4 | retour exact à l'état initial ; **aucune suppression** (les modifications postérieures sont mises de côté) ; skill utilisateur restaurée après un `--force` ; désinstallation qui conserve les skills modifiées et qui est elle-même annulable ; `--dry-run` sans effet |
| CLI | 5 | `--dry-run` ne crée aucun fichier ; registre cohérent ; docs générées à jour ; `uninstall` refusé sans confirmation hors terminal ; `doctor --json` cohérent avec son code de sortie |
| Contrôle qualité | 11 | export conforme accepté (−14 LUFS mesuré) ; écran noir, saturation (+11,6 dBTP), fichier tronqué, désynchronisation de durée audio/vidéo, mauvaise résolution/cadence, durée hors brief, sous-titres hors durée ou trop longs → détectés ; **titre clair sur fond noir non signalé** (régression d'un faux positif) ; code de sortie et JSON de la CLI |
| watch-video | 3 | coupes détectées = vérité terrain (2,0 s et 5,0 s) ; source jamais modifiée ; cache réutilisé et sans image ni vidéo ; dossier temporaire unique à chaque appel ; plafond d'images respecté |
| a-publier | 3 | fiche existante jamais écrasée ; **la source n'est plus supprimée** quand elle est déjà en place ; vidéo non conforme refusée, conforme acceptée |
| Scripts | 3 | syntaxe de install.sh ; `install.sh --no-extras --dry-run` → profil standard, aucun fichier créé ; plus de `/tmp/watch-video` |

### Les tests détectent-ils vraiment les défauts ? (test par mutation)
Deux anciens défauts ont été réintroduits dans une copie du kit :
- ancienne `lier()` de a-publier → `test_video_same_file_is_not_deleted` **échoue** ;
- rollback qui supprime au lieu de mettre de côté → `test_rollback_restores_previous_state_without_deleting` **échoue**.

## Tests d'intégration réels (hors suite automatique)

| Test | Résultat |
|---|---|
| Installation réelle en HOME isolé (skills-core, skills-motion, shell-profile, modèle Whisper base 148 Mo depuis Hugging Face) | réussie en 19,3 s ; SHA-256 vérifiée ; 2e passage 0,53 s sans aucune modification |
| Skill modifiée puis réinstallation, puis `--force`, puis 2 rollbacks | skill conservée ; puis remplacée avec sauvegarde ; état initial restauré (`.zshrc`, ancienne `.bak` remise) |
| Verrou Python (70 paquets, empreintes) dans un venv uv, Python 3.13 géré par uv | installé en 108 s ; imports scenedetect, cv2, numpy, soundfile, PIL, kokoro_onnx, supertonic, elevenlabs, google.genai, parakeet_mlx OK ; auto-editor 31.12.0 |
| Rendu **HyperFrames** 0.8.87 (projet `init`, titre animé GSAP, 1080×1920, 10 s, qualité draft) | rendu en 26,3 s ; contrôle qualité : résolution, cadence, durée, codec conformes ; image vérifiée visuellement |
| Rendu **Remotion** 4.0.549 (composition React 1080×1920, 5 s) | `npm install` 14,4 s ; rendu 29,1 s ; contrôle qualité conforme au brief ; image vérifiée visuellement |
| watch-video sur vidéo synthétique (coupes à 3, 7, 12 s, voix de synthèse) | coupes exactes ; transcription exacte ; 2e passage 0,53 s (cache) |

### Défauts trouvés par ces tests réels (et corrigés)
1. **Fuite hors du bac à sable** : l'index A-PUBLIER était écrit dans le vrai `~/Downloads` pendant un test.
   Dossier créé par le test supprimé (vérifié : créé à 20:15:36, contenant uniquement l'index vide) ; corrigé
   (`A_PUBLIER_DIR` dérivé du HOME du kit) ; test de non-régression ajouté.
2. **Rollback destructif** : une skill modifiée après l'installation était supprimée par `rmtree`. Corrigé : rien
   n'est supprimé, tout est déplacé dans `backups/annule-<transaction>/`.
3. **Faux positif du contrôle qualité** sur le rendu HyperFrames (titre blanc sur fond noir classé « 100 % noir »
   avec le seuil par défaut de `blackdetect`). Seuil `pic_th=0.999` retenu après mesure : écran réellement noir
   toujours détecté (7,97 s / 8 s), rendu correct non bloqué.
4. Inclusion de profils en losange prise pour un cycle (corrigé, test ajouté).

## Non testé (à faire)
- `install.ps1` et tout le chemin Windows (pas de machine Windows ni de PowerShell disponible).
- Mac Intel et Linux réels (la CI couvre ubuntu-latest et macos-latest une fois poussée).
- Installation complète réelle sur le système (Homebrew, casks Blender/OBS, MCP via `claude`) : non lancée sur la
  machine d'audit pour ne pas la modifier ; les chemins correspondants sont couverts par simulation et tests unitaires.
- Synchronisation labiale fine, sous-titres incrustés dans l'image (pas d'OCR dans `qc`).

## Extension P6 → P8 (reproduite le 2026-12-09 en version `3.1.0-p8`)

| Contrôle | Résultat observé | Périmètre et limites |
|---|---|---|
| Suite Python (`Python 3.15.2`, `test_*.py`) | **198/198 OK** (`skipped=1`) | Inclut P0–P5 + `test_p6.py` + `test_p7.py` + `test_p8.py` (`PYTHONDONTWRITEBYTECODE=1`) |
| Suite Python (`Python 3.9.6`, `/usr/bin/python3`) | **198/198 OK** (`skipped=1`) | Compatibilité stdlib Python 3.9 validée intégralement |
| `./tests/run_all.sh` (Python + Node) | Python **198/198** (`skipped=1`) ; Node **455/498** (39 échecs amont documentés) | 100 % conforme à `tests/known-failures.json` |
| Mutations ciblées P6–P8 (`tools/dev/mutate_p6_p8.py`) | **10/10 tuées (100,0 %), 0 survivant** | Conformité, EAES, Voice Studio, `a_publier`, `workspace`, CSRF/périmètre Studio, MCP, corpus |
| `video-kit conformite --verifier` & `sbom --verifier` | **OK** (`0` bloquant distribué ; CycloneDX 1.5 valide, 109 composants) | 2 `UNKNOWN` (LUTs HeyGen CDN, supertonic OpenRAIL-M) hors distribution commerciale par défaut |
| `video-kit fiabilite --evaluer` | **25/25 (100,0 %)**, `0` refus injustifié, `0` action non autorisée | Matrice de confusion EAES sans dérive |
| `video-kit resolve verifier` & `resolve conformer` | **13/13 spec (OTIO/EDL/FCPXML/MLT)** & **6/6 rendus conformes FFmpeg L5** | Import GUI Resolve/Kdenlive strictement `NOT_TESTED` |
| `video-kit emp verifier` | **conforme** (`0` secret, 9 connaissances, 6 checkpoints, 8 expériences REA) | — |
| `video-kit agents parite --json` | **8/8** sur noyau CLI + MCP | CLI `claude`, `codex`, `opencode` absentes localement (`NOT_TESTED` L4) |
| `video-kit package --wheel` | Wheel `3.1.0` vérifiée + `skills/remotion-best-practices/rules/` bloqué | — |

Restent explicitement **NOT_TESTED** (absents de la machine locale) : DaVinci Resolve GUI, machine physique Windows, serveur ComfyUI réel, poids Kokoro/Piper téléchargés, binaires NCNN Vulkan, CLI externes (`claude`/`codex`/`opencode`/`tesseract`) et session humaine signée avec Imran (`L7`).
