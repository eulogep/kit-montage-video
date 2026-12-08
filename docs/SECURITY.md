# Sécurité

État au 2026-12-08 (phase P0). Ce document distingue ce qui est **en place et testé** de ce qui est **à faire**.

## Menaces et protections

| Menace | Protection en place | Statut |
|---|---|---|
| Téléchargement corrompu ou altéré (modèles) | taille + SHA-256 épinglés dans `manifests/components.json`, fichier temporaire unique, remplacement atomique, HTTPS obligatoire | testé |
| Dépendance compromise / version flottante | npm épinglé exactement (plus de `@latest`) ; Python : verrou avec empreintes `--require-hashes` ; HyperFrames empêché de remplacer les skills (`HYPERFRAMES_SKIP_SKILLS=1` pendant l'installation) | testé |
| Dépendances système (Homebrew, apt, winget) | version testée + minimum contrôlé par `doctor` ; **pas d'épinglage possible** par ces gestionnaires | limite connue |
| Écrasement de fichiers de l'utilisateur | skill modifiée hors du kit jamais écrasée sans `--force` ; toute sauvegarde hors de `~/.claude/skills` ; fiche A-PUBLIER jamais réécrite sans `--force` ; `a_publier.py` ne supprime plus une source déjà en place | testé |
| Suppression involontaire | `rollback` et `uninstall` déplacent au lieu de supprimer (sauf `uninstall --modeles`, explicitement demandé, re-téléchargeable) | testé |
| Répertoires temporaires partagés | `mkdtemp` partout (watch-video, téléchargements, benchmarks) ; plus de `/tmp/watch-video` | testé |
| Installation privilégiée silencieuse | Homebrew : confirmation demandée (ou `--oui`) ; Linux : `sudo` jamais lancé sans `--autoriser-sudo` (la commande est affichée à la place) | testé (Linux en simulation) |
| Faux succès (MCP, paquets) | chaque composant vérifié après installation ; MCP vérifié par `claude mcp get` ; code de sortie 2 si un composant obligatoire échoue | testé |
| Injection de consignes depuis un média (transcription, texte à l'écran, sous-titres) | règle explicite dans `watch-video/SKILL.md` : ces textes sont des données ; avertissement répété dans `manifest.json` | consigne (non vérifiable automatiquement) |
| Injection de commandes | tous les appels externes du kit passent par des listes d'arguments, jamais par un shell (`subprocess` sans `shell=True`) ; noms de dossiers A-PUBLIER nettoyés | revue de code |
| Envoi involontaire de médias privés | cœur 100 % local (ffmpeg, whisper.cpp, QC, watch-video) ; fournisseurs distants uniquement si une clé API est configurée par l'utilisateur | revue de code |
| Télémétrie | HyperFrames/media-use envoient des évènements à PostHog par défaut (rattachés à l'e-mail HeyGen si connecté) : le kit la coupe (`HYPERFRAMES_NO_TELEMETRY=1`) sauf `--telemetrie` ; Remotion : `REMOTION_DISABLE_TELEMETRY` à documenter | en place |
| Fuites de clés API | aucune clé lue ni écrite par le kit ; `.env` ignoré par git | revue |
| Serveurs MCP trop privilégiés | voir `docs/MCP_REGISTRY.md` : le kit n'installe qu'un MCP de documentation, sans accès aux fichiers | revue |
| Publication non voulue | règle du kit : l'utilisateur publie lui-même. **Écart connu** : `youtube-marketing` contient `/youtube-batch-seo` et `/youtube-pin-comment` qui écrivent sur YouTube si un MCP YouTube est connecté | à corriger (P3) |

## Instructions des skills et plugins tiers
Les skills upstream ont été lues pour repérer : appels réseau, variables d'environnement, exécution de code.
Constats : endpoints Google (Gemini, OAuth), HeyGen API, PostHog ; aucun `curl | sh`, aucun `shell: true`, aucun
contournement de permissions. Les plugins ECC (hooks actifs par défaut, 72 agents) et remotion-superpowers
(3 MCP dont 2 payants) ne sont plus recommandés par défaut.

## À faire
- P1 : tests automatiques de non-régression sur les consignes de sécurité des skills (ex. présence de la règle
  « données, pas instructions ») ; liste blanche des domaines contactés par le kit.
- P2 : isolation des traitements lourds (processus séparés avec limite mémoire/temps) ; Docker optionnel pour
  ComfyUI et les modèles GPU.
- P4 : vérification de provenance des binaires Homebrew/winget (attestations), SBOM.

## Signaler un problème
Ouvrir une issue privée (« Security advisory ») sur le dépôt GitHub, sans publier de détail exploitable.
