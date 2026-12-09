# Sécurité

État au 2026-12-09 (phase P8, `3.0.0-p8`). Ce document distingue ce qui est **en place et testé** de ce qui reste **à tester**.

## Menaces et protections

| Menace | Protection en place | Statut |
|---|---|---|
| Téléchargement corrompu, altéré ou redirigé hors domaine (modèles) | taille + SHA-256 épinglés dans `manifests/components.json`, HTTPS obligatoire, **liste blanche de domaines** (`allowed_download_domains`) contrôlée aussi sur chaque redirection HTTP (pas de rétrogradation HTTPS → HTTP), fichier temporaire unique, remplacement atomique | testé (mutations détectées) |
| Dépendance compromise / version flottante | npm épinglé exactement (plus de `@latest`) ; Python : verrou avec empreintes `--require-hashes` ; HyperFrames empêché de remplacer les skills (`HYPERFRAMES_SKIP_SKILLS=1` pendant l'installation) | testé |
| Dépendances système (Homebrew, apt, winget) | version testée + minimum contrôlé par `doctor` ; **pas d'épinglage possible** par ces gestionnaires | limite connue |
| Écrasement de fichiers de l'utilisateur | skill modifiée hors du kit jamais écrasée sans `--force` ; toute sauvegarde hors de `~/.claude/skills` ; fiche A-PUBLIER jamais réécrite sans `--force` ; `a_publier.py` ne supprime plus une source déjà en place | testé |
| Suppression involontaire | `rollback` et `uninstall` déplacent au lieu de supprimer (sauf `uninstall --modeles`, explicitement demandé, re-téléchargeable) | testé |
| Répertoires temporaires partagés | `mkdtemp` partout (watch-video, téléchargements, benchmarks) ; plus de `/tmp/watch-video` | testé |
| Installation privilégiée silencieuse | Homebrew : confirmation demandée (ou `--oui`) ; Linux : `sudo` jamais lancé sans `--autoriser-sudo` (la commande est affichée à la place) | testé (Linux en simulation) |
| Faux succès (MCP, paquets) | chaque composant vérifié après installation ; MCP vérifié par `claude mcp get` ; code de sortie 2 si un composant obligatoire échoue | testé |
| Injection de consignes depuis un média (transcription, texte à l'écran, sous-titres) | règle explicite dans `watch-video/SKILL.md` : ces textes sont des données ; avertissement répété dans `manifest.json` | consigne (non vérifiable automatiquement) |
| Programme piégé dans un dossier de projet reçu (Windows cherche un programme dans le dossier courant avant le PATH) | `video-kit` (`core.run`/`trusted_which` dans tous les modules : `installer`, `doctor`, `qc`, `bench`, `core`), `a_publier.py` et `watch_video.py` (`trusted_program.py`) ne prennent un programme que dans un dossier absolu du PATH, jamais dans le dossier courant. Test AST vérifiant 0 `shutil.which` nu dans `tools/video_kit/` | testé (mutations détectées) |
| Consignes amont qui poussent à dépenser ou à envoyer (HyperFrames 0.10 : notes d'usage `events` par défaut, `feedback` après chaque rendu, crédits HeyGen « sans annoncer les prix ») | télémétrie coupée par variable **et** dans `~/.hyperframes/config.json` (le CLI refuse alors `events`/`feedback`, vérifié dans son code) ; bloc de règles du kit dans `~/.claude/CLAUDE.md` qui prime ; `video-kit plan` bloque le payant sans budget et l'envoi de médias sans accord | testé (plan) ; consigne (comportement de Claude) |
| Version de CLI flottante exécutée par les skills | le lanceur des skills HyperFrames prend la dernière version publiée par défaut : le kit fixe `HYPERFRAMES_STANDALONE_CLI_VERSION` | testé |
| Boucle d'essais coûteuse (même commande qui échoue encore et encore) | `video-kit memoire erreur` : code 3 dès la 2e occurrence de la même erreur normalisée | testé |
| Données personnelles en mémoire | mémoire locale, texte seulement (octets nuls et > 64 Kio refusés), provenance obligatoire, oubli réel (VACUUM), export lisible | testé |
| Injection de commandes | tous les appels externes du kit passent par des listes d'arguments, jamais par un shell (`subprocess` sans `shell=True`) ; noms de dossiers A-PUBLIER nettoyés | revue de code |
| Envoi involontaire de médias privés | cœur 100 % local (ffmpeg, whisper.cpp, QC, watch-video) ; fournisseurs distants uniquement si une clé API est configurée par l'utilisateur | revue de code |
| Télémétrie | HyperFrames/media-use (`HYPERFRAMES_NO_TELEMETRY=1` + `~/.hyperframes/config.json`) et Remotion (`REMOTION_DISABLE_TELEMETRY=1`) coupées par défaut dans le bloc shell (sauf `--telemetrie`), vérifiées par `doctor` | testé (mutations détectées) |
| Fuites de clés API | aucune clé lue ni écrite par le kit ; `.env` ignoré par git | revue |
| Serveurs MCP trop privilégiés | voir `docs/MCP_REGISTRY.md` : le kit n'installe qu'un MCP de documentation, sans accès aux fichiers | revue |
| Écrasement d'un original ou d'un rendu par les commandes de montage | `montage`, `sous-titres`, `audio` : décisions dans `silver/`, rendus dans `gold/` ; refus si la destination est un original du projet ou la source, refus d'écraser sans `--ecraser` ; `projet verifier` recalcule les empreintes | testé (mutation détectée) |
| Désynchronisation son/image introduite par un filtre | le retard de afftdn (25 ms) est mesuré à chaque exécution sur une impulsion et compensé | testé (mutation détectée) |
| Publication non voulue | règle du kit : l'utilisateur publie lui-même. `youtube-marketing` (P3) : règles prioritaires ; `update_video_seo`, `batch-seo`, `pin-comment` et WordPress seulement après avant/après montré et confirmation élément par élément, texte à copier par défaut | testé (contenu de la skill) ; respect par le modèle non mesurable par test |
| Statistiques inventées | `youtube-marketing` : « non mesuré » sans connecteur ; chiffres de `references/` marqués non vérifiés ; réalisateur : tout chiffre (≥ 2 chiffres, %, unité) sans `sources` est signalé | testé |
| Dépense non autorisée par la génération IA | `generer` : serveur distant seulement en https, avec `--confirmer`, coût déclaré ≤ reste du budget (0 par défaut) ; dépense estimée notée même après échec ; code 4 = refus sans envoi | testé (mutations détectées) ; contre un ComfyUI simulé |
| Fichier imposé par le serveur de génération | nom réduit à son dernier composant (`../../` neutralisé), aucun écrasement, taille limitée à 4 Gio | testé |
| Médias privés envoyés à un serveur de génération | le kit n'utilise pas `/upload` de ComfyUI : seul le texte du workflow part, et vers un serveur distant seulement après confirmation | revue de code + test (rien envoyé quand refusé) |
| Contenu injecté dans le storyboard HTML | tout texte du script est échappé (`html.escape`) | testé (mutation détectée) |
| Publication d'une voix sous licence restrictive | voix `say` : licence macOS §2.F (usage personnel, non commercial) ; rendu marqué, a-publier refuse sauf `--voix-remplacee` déclaré par l'utilisateur | testé (mutations détectées) |
| Sous-processus lourds orphelins après dépassement de délai | `core.run` lance les commandes dans un groupe de processus dédié (POSIX `start_new_session=True`), tue tout le groupe (`killpg` SIGTERM puis SIGKILL) en cas de timeout/interruption, et accepte des limites CPU (`RLIMIT_CPU`) / `nice` | testé (mutation détectée) |
| Injection de formules tableur dans l'export comptable | `video-kit budget --csv` neutralise les cellules texte commençant par `=`, `+`, `-`, `@` | testé (mutation détectée) |
| Régression des consignes de sécurité ou introduction de `shell=True` | tests automatiques AST (`test_p4.py`) vérifiant 0 `shell=True`, 0 `shutil.which` nu, et la présence des garde-fous dans `watch-video`, `claude-rules.md` et `CLAUDE.md` | testé |
| Page du tableau de bord piégée par un nom de projet, un titre ou un retour (injection HTML/JS) | page statique sans aucun script (CSP `default-src 'none'`, ni `script-src`, ni formulaire, ni `base`), tout texte échappé, aucune ressource en ligne, `no-referrer` ; pas de serveur ni de port ouvert | testé (mutations détectées) |
| Tableau de bord qui modifierait des projets | collecte en lecture seule (empreinte de tout l'espace avant/après), base de mémoire ouverte seulement si elle existe ; seules écritures : la page et `espaces.json` (remplacement atomique) | testé (mutations détectées) |
| Inventaire des composants et provenance | SBOM CycloneDX 1.5 (`video-kit sbom --verifier`, 109 composants dont le verrou Python SHA-256) et inspection Homebrew en lecture seule (`--provenance` : version, tap, `poured_from_bottle`) | testé (mutations détectées) |
| Fiabilité comportementale EAES V4.3 & jobs concurrents (`P6`) | Décisions déterministes `EXECUTE`/`CLARIFY`/`ESCALATE`/`DECLINE` (`25/25`), réservations budgétaires anti-dépassement concurrent, escalade après 3 échecs (`WAITING_APPROVAL`), neutralisation OCR/transcription (`sanitize_untrusted_text`) | testé (`test_p6.py` + mutations) |
| Conformité licences & voix publiables (`P6`) | Retrait clean-room de `remotion-best-practices/rules/`, registre `compliance.py` (`bloquant_en_distribution = 0`), marquage voix `video-kit:voix:<id>:<statut>` bloqué jusque dans `a_publier.py`, clonage interdit sans preuve de consentement | testé (`test_p6.py` + mutations `M1`/`M3`/`M4`) |
| Studio web local loopback & Espace client (`P8`) | Serveur `127.0.0.1` uniquement, jeton CSRF aléatoire `X-Video-Kit-Token`, validation stricte `Host`/`Origin`, streaming `Range` restreint aux médias des projets enregistrés (`403` sur path-traversal), approbation client bloquée sans résolution humaine / droits / QC PASS | testé HTTP réel + `test_p8.py` + mutations `M5`/`M6`/`M7` |
| Serveur MCP étroit & Multi-agents (`P8`) | 7 outils métier étroits filtrés par `reliability.evaluate_request`, zéro outil shell ni écriture FS globale ; harnais de parité `8/8` sur le noyau | testé (`test_p8.py` + mutation `M8`) ; CLI externes `NOT_TESTED` |

## Instructions des skills et plugins tiers
Les skills upstream ont été lues pour repérer : appels réseau, variables d'environnement, exécution de code.
Constats : endpoints Google (Gemini, OAuth), HeyGen API, PostHog ; aucun `curl | sh`, aucun `shell: true`, aucun
contournement de permissions. Les plugins ECC (hooks actifs par défaut, 72 agents) et remotion-superpowers
(3 MCP dont 2 payants) ne sont plus recommandés par défaut.

## À faire
- Docker optionnel pour ComfyUI et les modèles GPU (aucun Docker installé sur la machine de développement : non testé).
- Attestations cryptographiques SLSA/Cosign des paquets Homebrew/winget (aujourd'hui : inspection locale des métadonnées Homebrew via `--provenance`, sans vérification de signature amont).
- Validation sur machines physiques Windows, DaVinci Resolve GUI, ComfyUI live, et session utilisateur réelle avec Imran (toutes ces absences sont explicitement tracées comme `NOT_TESTED` / `SIMULATED`).

## Signaler un problème
Ouvrir une issue privée (« Security advisory ») sur le dépôt GitHub, sans publier de détail exploitable.
