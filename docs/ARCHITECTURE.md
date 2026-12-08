# Architecture

## Principe directeur
Claude Code reste l'interface. Le kit n'ajoute **pas** un second agent qui concurrencerait le routage natif des
skills : il ajoute (1) un outillage déterministe et testé (`video-kit`), (2) des manifestes qui décrivent les
capacités disponibles, (3) des consignes de routage progressif dans `CLAUDE.md`. Tout ce qui peut être calculé
(installer, vérifier, mesurer, contrôler) l'est par du code, pas par un modèle.

## Aujourd'hui (après P0)

```
Claude Code ──lit──> CLAUDE.md (règles, routage progressif)
     │
     ├─ charge à la demande ─> skills/ (14) ──┬─ HyperFrames (11, upstream épinglé 0.8.87)
     │                                        ├─ remotion-best-practices (upstream)
     │                                        ├─ youtube-marketing (upstream)
     │                                        └─ a-publier, watch-video (locales)
     │
     └─ exécute ──> outils locaux : ffmpeg, whisper-cli, yt-dlp, npx hyperframes/remotion, Blender
                    bin/video-kit ──> tools/video_kit/
                                       ├─ installer  (transactions, rollback, uninstall)
                                       ├─ doctor     (diagnostic)
                                       ├─ qc         (contrôle qualité indépendant)
                                       ├─ bench      (mesures)
                                       └─ registry   (cohérence + docs générées)
                                            │
                              manifests/ ───┘  components.json   dépendances, versions, empreintes, profils
                                               skills.json       registre des skills (provenance, coûts, chevauchements)
                                               external-projects.json  décisions sur 55 projets externes
                                               python/requirements.lock  verrou avec empreintes
État machine : ~/.claude/video-kit/  state.json (transactions) · backups/ · cache/watch/ · benchmarks/
```

### Routage
Le routage reste celui de Claude Code (descriptions des skills) et de HyperFrames (`/hyperframes` est le point
d'entrée de toute création ; il route vers ses workflows). Le kit documente les frontières pour éviter la
concurrence : HyperFrames = moteur par défaut ; Remotion seulement si React est demandé ; watch-video = analyse
locale par défaut (TwelveLabs = payant, opt-in) ; a-publier = point de livraison unique (après `qc`).

### Contrôle qualité dans la chaîne
`rendu → video-kit qc → a-publier` : `a_publier.py video` lance le contrôle (preset youtube) et **refuse** de ranger
une vidéo non conforme, sauf `--ignorer-qc` explicite.

## Cible « Video Agent OS » (P1 → P5)

### Registre des capacités (P1)
Fusion des trois manifestes en `manifests/capabilities.json` avec, pour chaque capacité :
fonctionnalité · fournisseur · dépendances · version · disponibilité (calculée par `doctor`) · licence · coût ·
matériel requis · permissions (réseau, fichiers, envoi de médias) · alternatives · niveau de confiance (mesuré).

### Planificateur (P1) — `video-kit plan`
Commande déterministe (pas un LLM) : entrée = intention résumée, fichiers, contraintes (budget, confidentialité,
délai, format) ; sortie = plan JSON : skills à charger (et seulement celles-là), outils, fournisseurs autorisés,
coût estimé, étapes de vérification. Règles :
- fournisseur payant seulement si `budget > 0` configuré ; média privé jamais envoyé sans `autoriser_envoi` ;
- matériel : transcription whisper.cpp (Metal) sur Apple Silicon, faster-whisper sur NVIDIA ;
- limite d'itérations et détection de boucle (même commande échouée 2 fois → arrêt et analyse).
Claude appelle `video-kit plan`, puis exécute ; le plan est journalisé (traçabilité, coûts).

### Données de projet (P1-P2)
```
projet/
  project.json          source de vérité unique (versionnée, schéma)
  raw/                  médias originaux — jamais modifiés (lecture seule)
  bronze/               proxys, audio 16 kHz, transcriptions brutes, plans détectés
  silver/               timeline (OpenTimelineIO), décisions éditoriales, sous-titres corrigés
  gold/                 exports, rapports qc, livrables (→ A-PUBLIER)
```
Les temps sont exprimés en secondes rationnelles + fps du projet ; OTIO sert de pivot vers Resolve/Premiere/FCP
(compatibilité revendiquée seulement après import réel testé).

### Mémoire (P1)
SQLite local (`~/.claude/video-kit/memory.db`) : projets, préférences, recettes, styles, corrections, résultats
de rendu, coûts, erreurs et solutions validées. Chaque ligne porte sa **provenance** (source, date, projet,
validée par l'utilisateur ou non). Aucun média stocké : chemins et empreintes seulement. Commandes `memory list
/ forget / export / reset`. Recherche sémantique seulement si un besoin mesuré l'exige.

### Brand DNA (P3)
`brands/<nom>.json` (couleurs, polices, logos, rythme, transitions, style de sous-titres, habillage sonore,
interdits, exemples validés) ; import/export/réinitialisation ; consommé par les skills HyperFrames
(`frame.md`/`design.md`) et par `qc` (contrôle des couleurs et zones de sécurité).

### Boucle d'apprentissage (P3)
Proposition → rendu → prévisualisation → correction humaine → évaluation (`qc` + note) → mémorisation d'une règle ou
d'une recette → réutilisation. Aucune modification de modèle : uniquement configurations, recettes et exemples,
désactivables et supprimables.

### Interfaces (P5)
CLI d'abord. Un tableau de bord local (état, coûts, qc) seulement si l'usage le justifie ; pour le montage visuel,
évaluer HyperFrames Studio et OpenCut avant toute reconstruction.
