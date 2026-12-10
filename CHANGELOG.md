# Journal des modifications

## 3.6.0-p10 — 2026-12-10 (polish : Spatial Intelligence, tag avant : `restore/pre-p10-polish`)

### Ajouté
- **Spatial Intelligence** (`tools/video_kit/spatial.py`, `scene_render.py spatial <scene.js> [--pas|--instants]
  [--json] [--sortie] [--releves]`) : boîtes relevées **à l'écran** après caméra ; textes hors cadre ou masqués,
  visages coupés ou masqués, sous-titres sur une information, résidus, textes trop petits, collisions, points
  focaux ; transitoires, passages et continuités voulues distingués d'une coupe fixe. Voir `docs/P10_SPATIAL.md`.
- Runtime : `mark`, `life` (fin à 0), `shotOn` (cadrage sur la tête du sujet), `camPath` accepte `on:`.
- 17 tests (`tests/python/test_spatial.py`), dont une scène qui reproduit chacun des défauts observés et un test de
  cycle de vie (montage, démontage, transitions).

### Corrigé
- `outBack(0)` valait 2,2e-16 : des éléments étaient dessinés (échelle ~0) avant leur entrée.
- État de plan remis à zéro à chaque image ; une erreur de chargement de scène est dite telle quelle.

## 3.5.0-p10 — 2026-12-10 (branche `video-agent-os/p10-visual-storytelling`, tag avant : `restore/pre-p10-director`)

### Ajouté
- **Adaptive Visual Director** (`tools/video_kit/visual_director.py`, `video-kit animation diriger <dossier>
  [--grammaire g.json] [--json]` → `silver/plan-visuel.json`) : pour chaque scène, famille visuelle (théâtre
  narratif, carnet scientifique, immersion cognitive) choisie selon le sens par programmation dynamique, plan et
  mouvement de caméra avec leur intention, transition et sa raison (grandes transitions espacées ≥ 8 s), qui parle /
  qui écoute bouche fermée, ancres à montrer, sons, recettes ; chaque choix justifié ; grammaire JSON remplaçable ;
  déterministe ; aucune règle propre à un sujet.
- **Runtime** : caméra (`shot`, `camPath`, `parallax`), jeu des personnages (`antic`, `pulse`, `gaze`, `act`), plans
  enchaînés (`shots`) et transitions rendues (plongée, retour d'échelle, lumière-en-page, encre-vers-ombre,
  page-devient-scène, objet-vers-croquis…), écriture à l'encre (`ink`, `write`), sous-titres par morceaux
  (`caption`), indices sonores (`cue`).
- **Sons procéduraux** (`tools/video_kit/sfx.py`) : 9 bruitages et un lit musical par humeur, synthétisés (aucun
  échantillon tiers), et mixage dans `scene_render.py video --sons` (voix + musique atténuée sous les voix +
  bruitages).
- **Rendu parallèle** `scene_render.py video --workers N` (+ `--image jpeg`) : vidéo identique quel que soit N.
- **Visual Critic avancé** (`visual_critic.advanced`) : ancres du dialogue montrées, densité d'événements, son
  synchrone, transitions, profil de mouvement ; grille artistique de 10 critères laissée au jugement humain.
- **Pilote Rust** `rust/pilote-dsp/` (hors du chemin d'exécution) et `docs/RUST.md` : profil du workflow, audit de
  38 dépôts (Smelter et Kerf exclus par leur licence), protocole fixé avant mesure, banc, décision.

### Modifié
- `sfx.music` : même sortie à l'octet, 36–42 % plus rapide (constantes hors de la boucle).
- Lexique par défaut du Director sans mot propre à un sujet (plan du film pilote inchangé).

### Corrigé
- Mixage ffmpeg bloqué par intermittence (`apad` infini + `atrim`) : `apad=whole_dur` + délai maximal ; 12/12 contre
  1/3 avant. Révélé par le nouveau test de rendu parallèle.
- Rendu parallèle : l'échec d'un navigateur arrête l'encodeur et remonte l'erreur au lieu d'attendre sans fin.
- Director : le personnage qui parle était parfois pris par défaut (premier personnage) au lieu du nom du locuteur.

### Décidé
- **Rust : intégration rejetée** (REA-017). Lit musical 5 min : Rust 0,651 s contre 13,39 s (meilleur Python),
  sortie identique, mais gain sur le workflow ≤ 4,2 % (< seuil de 5 % fixé d'avance).
- Lip sync : audit Rhubarb (MIT), WhisperX (BSD-2), MFA (MIT) ; enveloppe de volume conservée (pas de visèmes
  affichables aujourd'hui).
- REA-015 (Director, ADOPT), REA-016 (rendu parallèle, ADOPT), REA-017 (Rust, REJECT ; Python optimisé ADOPT).

### Preuves
- `tests/python/test_p10_director.py` : 17 tests (sens → famille, locuteur, espacement, déterminisme, grammaire
  générique, commande, sons reproductibles, Rust = Python, critique avancée, caméra et plongée déterministes, rendu
  1 navigateur = 2 navigateurs, échec franc, confidentialité du dépôt). Suite complète : 285 tests Python (268 + 17).
- Pilote privé : extrait hybride de 59,5 s (35/41 ancres montrées contre 0/41 en V1 ; 28/118 intervalles quasi
  statiques contre 101/118) ; généralisation sur deux sujets non liés (8/8 et 5/5 ancres, QC conformes).
  Validation artistique humaine **en attente** : aucune production complète avant.

## 3.4.0-p10 — 2026-12-10 (branche `video-agent-os/p10-visual-storytelling`, tag avant : `restore/pre-p10-visuel`)

### Ajouté
- **Visual Critic** (`tools/video_kit/visual_critic.py`, `video-kit animation critique <dossier> [--video] [--json]`) :
  signaux objectifs de plans pauvres, à examiner (jamais un défaut automatique ni un score artistique) :
  compositions répétées (≥ 3 scènes), scènes « parole seule », faits dits mais non montrés, plus longue durée sans
  événement visuel ; sur la vidéo rendue, scènes quasi identiques à la précédente + planche de toutes les scènes.
- **Runtime de scène déterministe** (`tools/video_kit/scene_runtime/runtime.js`, `tools/video_kit/scene_render.py
  video|images|check`) : image = f(t), rendu image par image (sans capture temps réel), événements calés sur les
  mots (un mot absent fait échouer le rendu), bouches par enveloppe audio précalculée, réseau bloqué, provenance
  (empreintes scène/runtime/modules/pistes, événements, images, temps).
- Champs optionnels du storyboard `visual` (intention visuelle) et `camera`, lus par le critique ; le Studio ne rend
  pas encore `camera`. Storyboards existants inchangés.
- `docs/P10_VISUAL_STORYTELLING.md` : baseline, cause racine, runtime, comparaison, décision Rust, suite.

### Décidé
- **Rust différé** (REA-014) : le profilage ne montre aucun goulot dans du code Python remplaçable (le temps est dans
  Chrome, le modèle vocal et ffmpeg).

### Preuves
- `tests/python/test_p10_visual.py` : 11 tests (storyboard et vidéo synthétiques, enveloppe ; rendu réel avec
  playwright si présent, sinon ignoré) ; 9/9 mutations tuées.
- Pilote privé (48 scènes) : le critique retrouve les défauts vus à l'œil (79 % de parole seule, 0 événement visuel,
  10 faits non montrés, 12 scènes quasi identiques). Trois directions artistiques prototypées sur le même moment de
  11,8 s : 5 à 6 événements calés sur les mots contre 0 ; intervalles de 0,5 s quasi statiques 4–8/21 contre 20/21 ;
  rendu 9,8–16,2 s. Direction artistique **non validée** : choix humain en attente.

## 3.3.0-p10.0 — 2026-12-10 (branche `video-agent-os/p10-0-voix-adn`, tag avant : `restore/pre-p10-0`)

### Ajouté
- **`video-kit animation voix --adn <dossier> [--usage maquette|publication]`** : chaque personnage parle avec la
  voix choisie par le routeur de son ADN vocal (champ `locuteur`, ou nom « Dr. Cortex » ↔ `DR. CORTEX`). Maquette :
  repli automatique signalé (`replis_maquette`), jamais publiable. Publication : une voix non validée à l'écoute est
  refusée **avant toute synthèse** (code 3) ; sans voix publiable disponible : `AUCUNE_VOIX`.
- **Un seul chargement du modèle par film** (`voices.synthesize_batch`) : toutes les répliques absentes du cache
  d'une même voix de référence sont dites en un passage ; aucun chargement si tout est en cache.
- **Clé par réplique = texte + identité de voix + vitesse + lexique** (`cle_voix`) : une réplique inchangée est
  reprise telle quelle, seule une réplique modifiée est refaite (`reprises` / `synthetisees`).
- **Voix périmée si l'identité change** : une voix retirée de l'ADN, ou (publication) qui n'est plus celle validée,
  rend ses scènes périmées ; le rendu refuse alors une voix off désynchronisée ou non validée.
- **Référence vocale verrouillée** : une voix clonée déclare `reference_sha256` dans l'ADN ; un fichier de
  référence remplacé est refusé (« référence vocale modifiée », jamais utilisé en silence).

### Corrigé
- `voice_dna.load_cast` lisait tous les `.json` du dossier (dont les métadonnées `<ref>.json` des références) :
  seuls les fichiers qui déclarent le schéma `video-kit-voice-dna/1` sont des ADN ; un ADN invalide reste une erreur.
- `animation voix` avec `qwen3-tts-mlx` rechargeait le modèle à chaque réplique.

### Preuves
- `tests/python/test_p10_voix.py` : 10 tests (synthèse MLX simulée, toutes plateformes) ; 8/8 mutations tuées
  (reprise, refus en publication, péremption après changement d'ADN, référence remplacée, contrôle d'identité,
  maquette non publiable, cache du lot, filtre des ADN).
- Film réel « Confirmation Bias » (48 répliques, 3 personnages, voix conçues en anglais, projet privé) : 223,3 s de
  voix en 505,7 s avec 3 chargements du modèle (RSS max 2,76 Go) ; relance : 48 répliques reprises en 1,35 s ; rendu
  247,3 s CONFORME (−14,1 LUFS, −1,4 dBTP, aucune image bloquée) ; Whisper sur 6 répliques : WER 0,01.
  Qualité perçue **non validée** : écoute humaine en attente.

## 3.2.0-p9.2 — 2026-12-09 (branche `video-agent-os/p9-2-voix-qc`)

### Ajouté
- **ADN vocal des personnages** (`tools/video_kit/voice_dna.py`, schéma `video-kit-voice-dna/1`) : identité persistante
  (langue, description, ton, énergie, vitesse, prononciation, émotions, fournisseur préféré et alternatives, modèle,
  provenance, droits, consentement, échantillons validés). Le kit ne contient que le moteur ; les fichiers des
  personnages restent dans le projet privé. Une voix clonée d'une personne réelle exige une preuve de consentement.
- **Routeur de voix avec repli** (`video-kit voix choisir|adn|echec`) : détecte langue non prise en charge, licence
  incompatible, compte bloqué, crédit épuisé, budget insuffisant, service distant non autorisé, modèle absent, erreur
  réseau (échecs observés mémorisés 24 h). Maquette : repli automatique signalé. Publication : une voix dont
  l'empreinte diffère de celle validée n'est **jamais** substituée en silence (`VALIDATION_REQUISE`, code 3).
  Clé de cache par réplique (texte + empreinte de voix + vitesse + lexique).
- **QC des images figées en contexte** : chaque image figée ≥ 3 s est classée plan fixe voulu (documenté :
  `plans_fixes`), animation subtile (changements locaux mesurés par différence d'images, sous le seuil global de
  freezedetect), défaut de rendu (images identiques là où un personnage parle — `mouvement_attendu` — ou image
  bloquée jusqu'à la fin alors que le son continue : **critique**) ou image figée non expliquée (alerte).
  `video-kit animation rendre --qc` transmet ce contexte depuis le storyboard (`"plan_fixe": "raison"`).
  Sur la vidéo réelle « biais de confirmation » : 26 segments signalés « figés » par freezedetect, tous reconnus
  comme animation subtile (bouches, yeux, bras), vérifié à l'image.

- **Recettes créatives originales** (`manifests/creative-recipes.json`, 14 recettes : accroche par question, chiffre
  clé, barres, étapes, écran partagé, schéma de mécanisme, carte d'étude, déclic, carton de section, foule, appel à
  l'abonnement, coupes sur les temps, objet 3D, fond d'ambiance) et `video-kit creatif suggerer <storyboard.json>` :
  propositions scène par scène sur indices explicites (section, ponctuation, mots entiers, nombres, accessoires,
  cartons, brief), déterministes, avec les tags du catalogue pour l'inspiration. Statut NON_VALIDE : aucun bénéfice
  créatif mesuré ; le planificateur ne les impose pas.

- **Fournisseur vocal local `qwen3-tts-mlx`** (Qwen3-TTS 0.6B Base, Apache-2.0, via mlx-audio MIT en
  sous-processus, Apple Silicon, révision épinglée, hors ligne) : chaque réplique est dite par clonage d'une voix de
  référence du personnage (`<ref>.wav` + transcription `<ref>.txt` + origine `<ref>.json`). Une référence de personne
  réelle exige une preuve de consentement ; une voix conçue (VoiceDesign) la déclare. Un seul chargement du modèle
  pour toutes les répliques ; clé de cache incluant l'empreinte de la référence et le modèle ; provenance complète.
  Une vitesse ≠ 1 est signalée comme ignorée dans la provenance (jamais en silence).
- **Banc vocal FR** (`docs/VOIX_BANC_FR.md`) : say, Kokoro et Qwen3 clone sur 12 phrases identiques, intelligibilité
  mesurée par Whisper large-v3-turbo local (WER 0,082 / 0,081 / 0,051), temps et RAM mesurés sur M1. Aucune voix
  validée pour la publication tant que l'écoute humaine n'est pas faite.
- **Proposition P10** (`docs/P10_PROPOSITION.md`) : chaîne Sujet → … → A-PUBLIER, existant/manque par étape,
  dette identifiée, un seul ajout (`production.json`), jalons P10.0–P10.3.

### Preuves
- `tests/python/test_voice_dna.py` (14 tests, 6/6 mutations tuées après retrait d'une branche morte),
  `tests/python/test_qc_freeze.py` (9 tests dont 5 sur vidéos ffmpeg réelles, 7/7 mutations tuées),
  `test_p9` + 1 test (`qc_context`), `test_creative` + 2 tests (recettes), `tests/python/test_voice_mlx.py`
  (4 tests + 1 synthèse réelle si `VIDEO_KIT_TEST_MLX=1`). Suite : 247 tests OK (4 ignorés).

## 3.2.0-p9.1 — 2026-12-09 (branche `video-agent-os/p9-consolidation`, tag avant : `restore/pre-p9-consolidation`)

### Intégré
- **Bibliothèque de références créatives** (PR #1, pilote P7, `video-kit creatif stats|chercher`) : catalogue local en
  lecture seule de 703 références (motion 369, 3D 117, explainer 116, interactive 101 ; 207 prompts signalés partiels,
  418 recréations), métadonnées seulement, droits tiers `unknown`. Revue avant fusion : 0 écart avec l'amont épinglé,
  licence MIT conservée, branche v2.5.0 réconciliée sans écraser P6–P9 (voir `docs/CREATIVE_LIBRARY.md`).

### Corrigé (Windows — 19 échecs du CI depuis P8)
- **Encodage** : lectures/écritures de texte et sorties de sous-processus en UTF-8 explicite (`doctor`, `installer`,
  `core.run`, `bench`, Piper, `a-publier`, `watch-video`) ; sous Windows, la valeur par défaut cp1252 produisait du
  texte illisible (« dÃ©pense ») ou un `stdout` vide. Les tests lisent et écrivent aussi en UTF-8 explicite
  (sans `PYTHONUTF8`, qui masquerait ces défauts).
- **Fins de ligne** : `.gitattributes` (`eol=lf`) ; un clone Windows en CRLF changeait les empreintes SHA-256 des
  skills (`doctor --integrite`, migration, rollback) et cassait `install.sh`.
- **Stabilisation** (`ameliorer stabiliser`, vidstab) : fichier de transformations passé en nom relatif avec un
  dossier de travail ; le chemin absolu `C:\…` cassait l'analyse du filtre ffmpeg.
- **Confirmation** (`uninstall`, `_confirm`) : sous Windows, `NUL` se présente comme un terminal ; une fin de
  fichier vaut désormais refus (code 2) au lieu d'une erreur (code 1).
- **Tests propres à Unix** ignorés sous Windows avec leur raison (profil shell : l'installeur n'en modifie aucun
  sous Windows ; `install.sh` : Windows passe par `install.ps1`) ; ils restent exécutés sous macOS et Linux.
  Ajouts : refus sur fin de fichier, profils shell intacts sous Windows, scripts extraits en LF ; test OTIO avec
  des chemins absolus de la plateforme.

## 3.2.0-p9 — 2026-12-09 (branche `video-agent-os/p9-animation`, tag avant P9 : `restore/pre-p9`)

### Ajouté
- **Animation de personnages** (`tools/video_kit/animation.py`, `animation_render.py`, `video-kit animation
  creer|construire|voix|apercu|rendre|etat`) : storyboard JSON → projet Studio déterministe → une voix par réplique
  (Voice Studio local, ou fichiers `scene-NN.*` fournis : voix enregistrée ou générée ailleurs) → durée de chaque
  scène calée sur la voix (avance 0,15 s + voix + respiration 0,35 s) → voix off assemblée → rendu dans un Studio web
  local piloté par Chrome sans interface, voix chargée avant l'export (bouches des personnages qui parlent
  synchronisées par le Studio) → H.264/AAC, −14 LUFS, crête ≤ −1 dBTP, `.provenance.json` (droits de chaque voix,
  maquette ou publiable). Une réplique modifiée après la voix est signalée périmée et le rendu parlé est refusé.
- **Tableau de bord** : les projets d'animation sont découverts (`animation.json`), avec leurs prochaines actions
  (voix manquantes ou périmées, rendu, voix de maquette à remplacer, Studio introuvable = bloquant).
- **Planificateur** : capacité `animation-personnages` (`video-kit plan "anime une vidéo avec …"`).
- **`projets/`** : emplacement des chaînes qui utilisent le kit, jamais versionné (seul `projets/README.md` l'est).

### Preuves
- `tests/python/test_p9.py` : 11 tests (1 rendu réel ignoré sans Chrome/playwright ; exécuté ici avec
  `VIDEO_KIT_TEST_STUDIO` : vidéo parlée, `yuv420p`, crête ≤ −1 dBTP) ; 6/6 mutations tuées (durée, avance,
  péremption, bouche du locuteur, carte titre, scène muette) ; Python 3.9.6 et 3.15.2.
- Rendu réel d'un film de 48 scènes (voix `say`, maquette) : 4 min 37, 1920×1080, h264/aac, −14,0 LUFS ; le premier
  rendu a révélé `yuvj420p` et une crête à −0,8 dBTP, corrigés (conversion en plage TV, plafond −1,5 dBTP).

### Limites
- Voix ElevenLabs : chemin prévu (`--dossier-audio`), **non testé** de bout en bout (paiement du compte bloqué).
- Le Studio charge des polices Google Fonts ; sans réseau, polices de repli.
- Synchronisation labiale = ouverture de bouche selon le volume (pas de phonèmes).

## 3.1.0-p8 — 2026-12-09 (approfondissement sur `video-agent-os/p8-professional-studio`, tag `restore/pre-p8-1`)

### Ajouté & Corrigé
- **Interopérabilité Multi-NLE `L5`** (`timeline.py`, `resolve.py`, `workflows.py`, `beatsync.py`, `cli.py`) :
  - `Timeline.from_otio()` complet (`Gap.1` V1/A1 et `audio_tracks`), `Timeline.from_edl()`, `Timeline.from_fcpxml()` en Python pur (`HTMLParser`, zéro dépendance `pyexpat`), et export `Timeline.to_mlt()` (XML MLT 7.0 Kdenlive, `include_mlt=False` par défaut dans `workflows.export_all`).
  - `_atempo_chain()` décomposant toute vitesse extrême (`4.0x`, `0.25x`) en facteurs FFmpeg `[0,5 ; 2,0]`, mixage audio conditionnel (`amix` uniquement si `audio_tracks` non vide) et normalisation `transition_in.frames`.
  - **`video-kit resolve conformer`** (`evidence/compatibility/nle-conform-l5.json`) : 13/13 round-trip spec + **6/6 rendus FFmpeg conformes L5** (chemins espaces/Unicode, V1+A1+A2, `29,97` DF, vidéo muette + audio A2 audible, 4K+360p + TC `01:00:00:00`, vitesse `4x`). Import GUI Resolve/Kdenlive strictement laissé en `NOT_TESTED`.
- **Studio interactif 10 étapes, WCAG AA, Undo/Redo & Captures Chrome** (`studio.py`, `mcp_server.py`, `tools/dev/bench_p8_studio.py`) :
  - Correctif critique `qc.run_qc(brief={"preset": ...})` + `.to_dict()` dans `studio.py` (`/api/actions/qc`) et `mcp_server.py` (`run_qc_check`).
  - Routes sécurisées `/api/projects/create|import`, `/api/actions/proxy|clean-audio|enhance-preview|beatsync`, `/api/workspace/version|resolve|rights|approve|deliver`, `/api/workspace/undo|redo`.
  - Contraste **WCAG AA ≥ 4,5:1 vérifié (`14/14` couples)** sur `STUDIO_THEME_PALETTES` (`dark` & `light`), 3 captures Chrome réelles dans `evidence/visual-reviews/`, et benchmark 10 étapes `10/10 OK (1,013 s)` dans `docs/benchmarks/p8-studio-workflow.json`.
- **Corpus audio/vidéo local & Voice Studio** (`tools/dev/bench_p6_real_corpus.py`, `docs/benchmarks/p6-real-corpus-and-voices.json`) :
  - Mesures sur voix humaine `jfk.wav` (`-14,1 LUFS`), ducking réel SFX Pixabay `chime.mp3` (`-13,6 LUFS`), `10` énoncés FR/EN Voice Studio `say` (latence médiane `0,929 s`, blocage commercial `True`), et `8` vidéos (`5` validation à `F1 silences = 1,0`, `0 %` perte de parole utile, `tous_originaux_intacts = True`).
- **Tests & Mutations** : `198/198` tests Python verts (3.15.2 et 3.9.6), **`10/10` mutations tuées (`0` survivant)** dans `evidence/tests/mutations-p6-p8.json`, expériences `REA-007` et `REA-008`.

## 3.0.0-p8 — 2026-12-09 (branche `video-agent-os/p8-professional-studio`, tag avant P8 : `restore/pre-p8`)

### Ajouté
- **Studio web local interactif** (`tools/video_kit/studio.py`, `video-kit studio`) : serveur loopback `127.0.0.1` en Python stdlib sans CDN, jeton CSRF `X-Video-Kit-Token`, contrôle `Host`/`Origin`, streaming `Range` (`206`) limité aux médias des projets enregistrés (anti path-traversal `403`), thème sombre/clair WCAG AA, `prefers-reduced-motion`, raccourcis clavier (`Espace`/`J`/`K`/`L`/`M`/`/`). `video-kit tableau` (`dashboard.py`) reste 100 % statique/sans JS.
- **Espace client local** (`tools/video_kit/workspace.py`, `video-kit client`) : extension rétrocompatible de `project.json["espace_client"]` et `~/.claude/video-kit/clients.json` (brief, droits par média, versions, commentaires horodatés/scène/image, passage automatique `ouvert → a_verifier` sur nouveau rendu sans résolution automatique, approbation bloquée tant que non résolu/QC FAIL/droits manquants, livraison SHA-256).
- **Serveur MCP étroit & adaptateurs multi-agents** (`mcp_server.py`, `agents.py`) : stdio JSON-RPC 2.0 à 7 outils métier filtrés par `reliability.evaluate_request` (zéro outil shell/FS), générateurs Codex (`.codex/config.toml`) et OpenCode (`opencode.json`), harnais de parité `8/8` sur le noyau (CLI externes `NOT_TESTED` car absentes).
- **Validation utilisateur & Guide Imran** (`validation.py`, `docs/GUIDE_IMRAN.md`, `docs/P8_PROFESSIONAL_STUDIO.md`) : chronométrage manuel vs assisté, 5 critères UX, préférences SQLite modifiables/supprimables, Scorecard §44 honnête (`L7 NOT_TESTED` sans session signée).
- Tests : `tests/python/test_p8.py`, 196/196 tests Python verts (3.15.2 et 3.9.6), `8/8` mutations P6–P8 tuées (`tools/dev/mutate_p6_p8.py`).

## 2.7.0-p7 — 2026-12-09 (branche `video-agent-os/p7-creative-intelligence`, tag avant P7 : `restore/pre-p7`)

### Ajouté
- **Video Reverse Engineering** (`tools/video_kit/reverse.py`, `video-kit analyser`) : `VideoAnalysis` v1 (séparation `observed_patterns` / `inferred_patterns`, neutralisation OCR `sanitize_untrusted_text`), `CreativeRecipe` v1 et reconstruction originale (`storyboard`, `ffmpeg`, `hyperframes`, `remotion`).
- **Beat Sync multi-bande** (`tools/video_kit/beatsync.py`, `video-kit rythme`) : enveloppe 3 bandes 100 Hz stdlib, estimation anti-octave, suivi Ellis DP, temps forts, changements de tempo, drops/ruptures et 7 styles éditoriaux. Sur 7 genres synthétiques (`bench_p7.py`), corrige l'erreur d'octave sur `afro_108` (`107,39` BPM contre `214,77` naïf, F1 `0,971`).
- **Video Enhancement Engine** (`tools/video_kit/enhance.py`, `video-kit ameliorer`) : upscale/interpolation/stabilisation/restauration FFmpeg + adaptateurs CLI NCNN optionnels, `--extrait`, scintillement temporel et comparatif vérité terrain (`lanczos+cas` `VMAF 66,07` vs `bicubic` `63,80`, CV `4,7 %`).
- **Veille GitHub** (`manifests/external-projects.json`) portée à 85 dépôts vérifiés le 2026-12-09.

## 2.6.0-p6 — 2026-12-09 (branche `video-agent-os/p6-production-readiness`, tag avant P6 : `restore/pre-p6`)

### Ajouté
- **EAES V4.3 & EMP V1.0** (`reliability.py`, `emp.py`, `jobs.py`, `hardware.py`, `START_HERE.md`, `AGENTS.md`, `memory/`, `checkpoints/`) : décisions `EXECUTE`/`CLARIFY`/`ESCALATE`/`DECLINE` (corpus `25/25`), contrats de jobs idempotents + réservations budgétaires + arrêt après 3 échecs.
- **Conformité licences** (`compliance.py`, `manifests/license-compliance.json`) : retrait clean-room MIT de `skills/remotion-best-practices/rules/` (pointant vers `@remotion/mcp`), verrou packaging, provenance Pixabay des 19 SFX et restrictions Fish Speech.
- **Voice Studio FR/EN** (`voices.py`, `manifests/voice-providers.json`) : registre de fournisseurs publiables et blocage technique de `say` macOS / droits incertains / clonage sans consentement jusque dans `a_publier.py`.
- **Corpus réel, Windows, Resolve, ComfyUI & QC étendu** (`corpus.py`, `resolve.py`, `install.ps1`, `ci.yml`, `generation.py`, `qc.py`) : suite 11 cas OTIO/EDL/FCPXML, parseur XML `HTMLParser`, cache ComfyUI opt-in (`--cache`), QC `PASS/WARNING/FAIL/NOT_APPLICABLE/NOT_TESTED` + `--commercial` + `--derogation`.

## 2.5.0-p5 — 2026-12-09 (branche `video-agent-os/p5`, point de restauration : tag `restore/pre-p5`)

### Étude des trois niveaux d'interface (mission §13)
- **CLI interactive à menus** : écartée. Claude Code lance les commandes sans terminal interactif : un menu y
  bloquerait. La CLI reste non interactive ; `video-kit tableau` en donne le résumé texte (et `--json`).
- **Éditeur graphique de montage** : non reconstruit. Le motion a déjà son éditeur local, HyperFrames Studio
  (`npx hyperframes preview`, servi sur `localhost`, embarqué depuis P1) ; le montage passe par Resolve, Kdenlive ou
  Final Cut grâce aux exports OTIO/EDL/FCPXML (P2). OpenCut (licence MIT) est, au 2026-12-09, « being rewritten from
  the ground up » ; sa page ne documente aucun import de timeline, et son API, son mode sans interface et son
  serveur MCP sont annoncés « à venir » : rien à intégrer aujourd'hui.
- **Tableau de bord local de supervision** : construit, parce que le gain se mesure (13 commandes → 1, ci-dessous).

### Ajouté
- **`video-kit tableau`** (`tools/video_kit/dashboard.py`) : une page HTML statique
  (`~/.claude/video-kit/tableau/index.html`) et un résumé texte, **en lecture seule** : prochaines actions classées
  (bloquant, à faire, suggestion) avec la commande à lancer, films (vérification du script, storyboard périmé ou non,
  rendus et verdicts qc, rendu périmé si le script a changé, retours ouverts ou à vérifier, voix publiable ou non,
  lecteur vidéo), projets (originaux : contrôle rapide par la taille, `--integrite` pour SHA-256 ; timelines ;
  exports), budget et dépenses, marques (palette et contraste WCAG), mémoire et erreurs répétées, installation.
  Code de sortie 1 s'il existe au moins une action bloquante.
- Page sans serveur, sans port ouvert et **sans aucun script** (CSP `default-src 'none'`), sans ressource en ligne ;
  tout texte venu d'un projet est échappé ; thèmes sombre et clair au contraste WCAG AA vérifié par test ; navigation
  au clavier, lien d'évitement, tableaux avec en-têtes.
- **Liste des espaces** (`~/.claude/video-kit/espaces.json`) : `projet` et `realiser` y ajoutent le dossier utilisé ;
  `tableau --dossier <racine>` retrouve les projets et films existants (4 niveaux, sans suivre les liens ni entrer
  dans raw/bronze/silver/gold/rendus/cache) ; `tableau --oublier <dossier>` retire une entrée sans toucher au dossier.
- Capacité `tableau-de-bord` (28 capacités) : « où en suis-je ? », « prochaines actions », « tableau de bord ».
- `tools/dev/bench_p5.py`, résultats dans `docs/benchmarks/p5-tableau.json`.
- 18 tests (`tests/python/test_p5.py`, 173 au total), 22 mutations, toutes détectées.

### Modifié
- Un chiffre sans source ou un terme interdit par la marque devient une action « à faire » dans le tableau (le
  script le signalait déjà comme alerte).

### Connu / non résolu
- Le gain est mesuré en commandes, octets et secondes sur un espace synthétique ; aucune étude auprès de monteurs.
- Page vérifiée dans WebKit (aperçu macOS) seulement ; Chrome, Firefox, Windows et lecteurs d'écran non vérifiés.
- Le contrôle rapide des originaux ne voit pas une modification de même taille (test à l'appui) : `--integrite`
  avant une livraison ; son temps sur de gros médias n'est pas mesuré.
- Page statique : elle se régénère à chaque `video-kit tableau`, sans mise à jour en direct.

## 2.4.0-p4 — 2026-12-09 (branche `video-agent-os/p4`, point de restauration : tag `restore/pre-p4`)

### Ajouté
- **Qualité perceptuelle** (`tools/video_kit/quality.py`, `video-kit qc --reference <master> [--vmaf-min] [--ssim-min]`) :
  VMAF (`libvmaf` si compilé dans ffmpeg), SSIM et PSNR en un seul décodage par flux, avec normalisation de cadence et
  de base de temps (`settb=AVTB,setpts=N/(fps*TB)`) pour éviter les décalages entre conteneurs `.mkv`/`.mp4`/`.mov`.
- **Benchmarks répétés et détection de régressions** (`video-kit benchmark --repetitions N --warmup`, `--comparer avant.json apres.json`) :
  médiane, moyenne, écart-type, IQR, CV%, drapeau d'instabilité (> 15 % pour n ≥ 3), courbe qualité perceptuelle
  (CRF 23 vs CRF 35), code de sortie 1 sur régression de vitesse ou baisse VMAF.
- **Supervision des coûts et coût par vidéo** (`tools/video_kit/costs.py`, `memory.py`, `video-kit budget`) :
  seuil d'alerte mensuel (`--seuil-alerte`, 80 % par défaut, relayé dans `plan`), plafonds par projet (`--plafond-projet`),
  liste filtrable (`--liste`, `--mois`), rapport de supervision (`--rapport`), réconciliation estimation → facture réelle
  (`--corriger ID --montant … --source …`, en conservant `montant_estime`), calcul du coût par vidéo (`--video <dossier>`,
  déduplication SQLite/provenance par `prompt_id` + temps de calcul local + coût/min), export CSV neutralisé contre
  l'injection de formules (`--csv`).
- **SBOM CycloneDX 1.5 et audit licences/provenance** (`tools/video_kit/sbom.py`, `video-kit sbom --verifier [--provenance] [--sortie …]`) :
  109 composants (profil `complet`, dont 70 paquets du verrou Python SHA-256 et 10 skills avec empreinte d'arborescence),
  validation structurelle, signalement des licences manquantes ou restrictives, inspection Homebrew en lecture seule.
- **Empaquetage `pip`/`pipx` et Homebrew** (`pyproject.toml`, `packaging/kit_build_backend.py`, `packaging/homebrew/video-kit.rb`,
  `tools/video_kit/packaging_tool.py`, `video-kit package`) : backend PEP 517 sans dépendance embarquant `manifests/`,
  `skills/` et `third_party/` ; `KIT_ROOT` relocalisable ; `installer.py` et `a_publier.py` compatibles hors dépôt.
- **watch-video : rythme audio (`rythme_audio`)** : autocorrélation du flux d'énergie (pas 10 ms, lissage triangulaire
  30 ms, 60–180 BPM) et temps forts ; renvoie `bpm_estime: null` sur signal continu ou sans battement régulier.
- Capacités `supervision-couts` et `audit-sbom` (27 capacités) ; `controle-qualite` couvre VMAF/SSIM/PSNR.
- `tools/dev/bench_p4.py`, résultats dans `docs/benchmarks/p4-industrialisation.json`.
- 21 tests (`tests/python/test_p4.py`, 155 au total), 18 mutations, toutes détectées.

### Modifié / Sécurité
- **`trusted_which` généralisé** : tous les appels `shutil.which` restants dans `core.py`, `installer.py`, `doctor.py`,
  `qc.py` et `bench.py` remplacés par `trusted_which` (vérifié par test AST : 0 `shutil.which` nu, 0 `shell=True`).
- **Liste blanche de domaines et contrôle des redirections** (`download.py`, `manifests/components.json → allowed_download_domains`) :
  refus des domaines hors liste, des identifiants dans l'URL, des redirections vers des domaines externes et de toute
  rétrogradation HTTPS → HTTP.
- **Isolement des sous-processus** (`core.run`) : groupe de processus POSIX dédié (`start_new_session=True`), arrêt de
  tout l'arbre de processus (`killpg`) en cas de timeout ou d'interruption, limites optionnelles `RLIMIT_CPU` / `nice`.
- **Télémétrie Remotion** : `REMOTION_DISABLE_TELEMETRY=1` ajouté au bloc `shell-profile` (sauf `--telemetrie`) et
  affiché dans `video-kit doctor`.
- CI GitHub Actions : ajout de `video-kit sbom --verifier` et `video-kit package --wheel`.

### Connu / non résolu
- Publication PyPI / tap Homebrew : décision du propriétaire (et licence du dépôt à définir).
- Rythme audio testé sur impulsions synthétiques uniquement ; pas de corpus musical réel.
- Docker optionnel pour ComfyUI et attestations cryptographiques SLSA des paquets Homebrew non implémentés.

## 2.3.0-p3 — 2026-12-09 (branche `video-agent-os/p3`, point de restauration : tag `restore/pre-p3`)

### Ajouté
- **Réalisateur** `video-kit realiser creer|verifier|storyboard|rendre|retour|etat|comparer|generer`
  (`tools/video_kit/director.py`) : brief et script JSON ; vérification (durée visée, débit, chiffres sans source,
  mots interdits de la marque, fichiers, couleurs) ; `storyboard.html` ; animatique (aplats de marque, images,
  extraits, visuels générés ou motion déjà rendus ; voix `say` réplique par réplique, donc sous-titres exacts ;
  SRT/VTT/ASS + piste `mov_text` ; musique baissée sous la voix ; −14 LUFS ou sonie de la marque ; exports
  OTIO/EDL/FCPXML) ; qc automatique ; cache par scène ; versions `rendus/vNNN/`.
- **Boucle de retours** : retours par scène ou généraux, « à vérifier » quand la scène change, clôture par
  l'utilisateur, option mémoire (`correction`), comparaison de deux rendus.
- **QC des couleurs de marque** (`tools/video_kit/colors.py`) : CIEDE2000, contraste WCAG (`marque verifier`), part
  de palette et couleurs dominantes hors palette (`qc --marque`, `--palette-min`, `--tolerance`).
- **Génération ComfyUI** `video-kit generer serveur|lancer` (`tools/video_kit/generation.py`) : workflow au format
  API avec valeurs `{{nom}}` ; local gratuit ; distant seulement en https, avec `--confirmer`, coût déclaré et budget
  suffisant ; dépense estimée notée ; fiche de provenance par fichier ; aucun média local envoyé.
- Capacités `realisateur` et `generation-locale` (25 capacités) ; `controle-qualite` couvre la palette.
- `tools/dev/bench_p3.py`, résultats dans `docs/benchmarks/p3-couleurs-realisateur.json`.
- 26 tests (134 au total), 19 mutations, toutes détectées.

### Modifié
- **youtube-marketing généralisée** : règles du kit prioritaires (aucune statistique sans connecteur autorisé,
  hypothèses marquées, DataForSEO sous budget, écritures après confirmation élément par élément) ; profil POSIMYTH,
  horaires IST et produits nommés retirés ; `batch-seo`, `pin-comment`, `wp-post` (brouillon seulement) sous
  confirmation ; chiffres de `references/` signalés comme non vérifiés.
- **a-publier** refuse une vidéo marquée « voix système Apple » (licence macOS §2.F : usage personnel et non
  commercial) sauf `--voix-remplacee`, déclaration de l'utilisateur.

### Connu / non résolu
- ComfyUI testé seulement contre un serveur simulé. Le texte à l'écran n'est pas incrusté (pas de drawtext).
- Voix publiables : seulement une voix enregistrée (`audio` d'une scène) ; Kokoro (anglais) non branché au
  réalisateur faute d'installation pour le tester.

## 2.2.0-p2 — 2026-12-08 (branche `video-agent-os/p2`, point de restauration : tag `restore/pre-p2`)

### Ajouté
- **Timeline non destructive** (`tools/video_kit/timeline.py`) : plans en images exactes (cadences fractionnaires
  exactes, 30000/1001 compris), exports **OpenTimelineIO** (JSON, sans dépendance), **EDL CMX 3600** et
  **FCPXML 1.8**, relecture OTIO, rendu ffmpeg à l'image près (tailles et cadences mélangées, plans sans son).
- `video-kit montage silences|texte|rendre|exporter` : coupe des silences (seuil calculé sur l'enregistrement),
  montage par le texte (transcription locale mot à mot, texte retouché aligné, mots ajoutés signalés et jamais
  fabriqués), retrait des hésitations, rendu dans `gold/` avec `--qc`. Décisions dans `silver/`, originaux intacts.
- Recalage des mots Whisper sur l'énergie du signal et replacement des hésitations mal situées par Whisper
  (`editing.refine_words`, `relocate_fillers`), mesurés contre une vérité terrain.
- `video-kit sous-titres` (Caption Studio) : répliques ≤ 42 caractères × 2 lignes, ≤ 20 car./s, coupe aux fins de
  phrase et aux pauses ; SRT, WebVTT, ASS (style de marque, marges prudentes pour Shorts/TikTok, karaoké `\k`) ;
  sous-titres d'un montage (`--timeline`) ; contrôle intégré.
- `video-kit audio mesurer|normaliser|debruiter|ducking` : sonie EBU R128, loudnorm 2 passes, afftdn avec **retard
  du filtre mesuré et compensé**, profil de bruit appris, musique baissée sous la voix.
- watch-video : mesures par plan (luminance, saturation, teinte, mouvement), énergie audio par minute, coupes
  probables manquées par le score de scène, OCR optionnel (`--ocr`, tesseract, non testé).
- `video-kit plan` propose les **recettes validées** de la mémoire qui concernent les capacités retenues.
- Capacités `montage-texte` et `timeline-logiciels` ; `suppression-silences`, `nettoyage-audio`, `transcription`
  pointent vers les nouvelles commandes (23 capacités).
- Bancs d'essai reproductibles : `tools/dev/speech_truth.py` (parole de synthèse à vérité connue),
  `tools/dev/bench_p2.py`, `tools/dev/bench_audio.py` ; résultats dans `docs/benchmarks/`.
- 27 tests (108 au total), 15 mutations, toutes détectées.

### Corrigé
- `tests/run_all.sh` désactive le bytecode Python : sur exFAT, un `.pyc` de même taille pouvait masquer une
  modification faite dans la même seconde (constaté pendant les tests par mutation).

## 2.1.0-p1 — 2026-12-08 (branche `video-agent-os/p1`, point de restauration : tag `restore/pre-p1`)

### Ajouté
- `video-kit plan` : registre de 21 capacités (`manifests/capabilities.json`) → skills à charger, outils manquants,
  coûts, matériel, vérifications ; payant bloqué sans budget, envoi de médias bloqué sans accord, alternative gratuite.
- `video-kit memoire` (alias `memory`) : mémoire SQLite avec provenance, oubli réel, export/import, réinitialisation
  par déplacement, détection de boucle d'erreurs (code 3), journal des plans.
- `video-kit budget` : budget mensuel (0 par défaut) et dépenses notées.
- `video-kit marque` : identité de marque validée ; `appliquer` écrit le `design.md` lu par HyperFrames ; `qc --marque`.
- `video-kit projet` : projet raw/bronze/silver/gold, originaux en lecture seule et vérifiés par empreinte, proxys.
- Composant `claude-rules` : bloc de règles du kit dans `~/.claude/CLAUDE.md` (réversible), dans tous les profils.
- Composant `skills-hyperframes-pro` (profil complet) : `reverse-any-video`, `style-sampling` (abonnement payant).
- `doctor` : skills retirées encore présentes, version du CLI HyperFrames épinglée, règles globales, télémétrie persistante.
- 31 tests (81 au total), tests par mutation.

### Modifié
- **HyperFrames 0.8.87 → 0.10.25** (tag v0.10.25) : skills `hyperframes`, `hyperframes-cli`, `hyperframes-registry`,
  `media-use` mises à jour ; `hyperframes-core`, `-animation`, `-keyframes`, `-creative`, `-studio`, `-audio` et
  `general-video` retirées par l'amont (contenu repris dans `hyperframes/references` et `media-use/references`) et mises
  de côté à l'installation si intactes.
- Version du CLI exécutée par les skills épinglée (`HYPERFRAMES_STANDALONE_CLI_VERSION`) ; télémétrie coupée aussi de
  façon persistante (`~/.hyperframes/config.json`, sauvegardé).
- L'installateur reconnaît les copies installées par toute version antérieure du kit (`manifests/skills-history.json`)
  et les met à jour, au lieu de les prendre pour des modifications de l'utilisateur.
- `qc` : limites de sous-titres réglables par le brief (`subtitle_max_chars`, `subtitle_max_cps`).

### Corrigé
- Sécurité (Windows) : `a_publier.py`, `watch_video.py` et `video-kit` pouvaient lancer un `ffmpeg`/`ffprobe` piégé
  placé dans le dossier courant. Programmes désormais pris dans le PATH seulement (`trusted_program`).

### Connu / non résolu
- 38 échecs de tests Node amont, tous expliqués (`tests/known-failures.json`), dont 1 défaut amont reproduit dans l'amont.
- Adaptateurs Codex/OpenCode non réalisés (outils absents) ; CI non exécutée ; Windows, Linux, Mac Intel non testés.
- Temps de rendu très variables d'un essai à l'autre : pas de conclusion de performance.

## 2.0.0-p0 — 2026-12-08 (branche `video-agent-os/p0`, point de restauration : tag `restore/pre-p0`)

### Ajouté
- `bin/video-kit` (Python standard, 3.9+) : `install`, `update`, `doctor`, `status`, `rollback`, `uninstall`, `qc`,
  `benchmark`, `registry`, `profiles`.
- Profils d'installation : minimal, standard, montage, motion, audio, analyse, ia, complet.
- Installation **transactionnelle** : journal `~/.claude/video-kit/state.json` ; `rollback` sans aucune suppression
  (déplacement vers `~/.claude/video-kit/backups`) ; désinstallation elle-même annulable.
- Versions épinglées (`manifests/components.json`) : hyperframes 0.8.87 (cohérent avec les skills embarquées),
  @remotion/cli 4.0.549, @remotion/mcp 4.0.539 ; verrou Python universel avec empreintes (70 paquets).
- Téléchargements vérifiés (HTTPS, taille, SHA-256, fichier partiel jamais laissé en place) pour Whisper et Kokoro.
- Contrôle qualité `video-kit qc` : écran noir, image figée, erreurs de décodage, désynchronisation audio/vidéo,
  loudness (LUFS, crête vraie), conformité au brief (durée, résolution, format, cadence, codecs), sous-titres.
- `watch-video/scripts/watch_video.py` : une image par plan (détection de coupes), planches de l'accroche, mesures de
  rythme, transcription, cache des transcriptions, dossier temporaire unique.
- Registres : `manifests/skills.json` (provenance, coûts, chevauchements), `manifests/external-projects.json`
  (55 projets évalués avec décision et justification).
- Tests : 50 tests Python (installation, téléchargements, rollback, qc, watch-video, a-publier), exécuteur
  `tests/run_all.sh` qui tolère nommément les 10 échecs upstream connus ; CI GitHub Actions (non encore exécutée).
- Documentation : `docs/` (audit, architecture, installation, guide du monteur, workflows, sécurité, licences, MCP,
  tests, mesures, rollback, feuille de route), `THIRD_PARTY_NOTICES.md`, licence Apache-2.0 de HyperFrames.

### Modifié
- `install.sh` / `install.ps1` : simples amorces vers `video-kit install` (`--no-extras` = `--profil standard`).
  Homebrew n'est plus installé sans confirmation ; plus aucune version `@latest`.
- La ligne `ffmpeg-full` de `.zshrc` est remplacée par un bloc délimité (migration automatique, sauvegarde du fichier).
- Télémétrie HyperFrames désactivée par défaut (`--telemetrie` pour la garder).
- Les anciennes sauvegardes `~/.claude/skills/*.bak.*` (chargées en double par Claude Code) sont déplacées hors du
  dossier des skills.
- Les skills modifiées par l'utilisateur ne sont plus écrasées (sauf `--force`, avec sauvegarde).
- `a-publier` : contrôle qualité avant de ranger une vidéo (`--ignorer-qc` pour forcer).
- `watch-video` : plus de chemin `/tmp/watch-video` partagé ; une image par plan au lieu d'un échantillonnage fixe
  (couverture des plans mesurée : 58,6 % → 96,6 %).
- Plugin `ecc` retiré des recommandations par défaut (328 skills, 72 agents et hooks qui chevauchent le kit).

### Corrigé
- `a-publier` supprimait la vidéo source quand elle était déjà à sa place de destination.
- `a-publier` : `import json` manquant.
- Rollback : une skill modifiée après l'installation était supprimée (corrigé avant toute diffusion).
- Faux positif « écran noir » sur un titre clair sur fond noir.
- Windows : un composant obligatoire non disponible sous Windows (whisper-cpp) faisait échouer toute installation.

### Connu / non résolu
- Chemin Windows, Linux réel et Mac Intel non testés sur machine réelle.
- 10 tests Node upstream en échec (espace dans le chemin, monorepo absent, workflows non embarqués) — non modifiés.
- Licence du dépôt, redistribution de `remotion-best-practices` : décisions du propriétaire.

## Versions antérieures
Voir l'historique git (`82d6083` → `5b4660a`).
