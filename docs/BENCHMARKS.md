# Benchmarks

Toutes les valeurs ci-dessous ont été **mesurées** le 2026-12-08 sur : macOS 26.2, Apple Silicon (arm64),
16 Go de mémoire unifiée, ffmpeg 9.0.1, whisper.cpp 1.9.6, Node 26.8.1. Médias **synthétiques** générés localement
(mires FFmpeg, voix de synthèse macOS `say`) : reproductibles, sans droits d'auteur, mais pas représentatifs de
tous les tournages réels. Une seule exécution par mesure (pas de moyenne) : ordre de grandeur, pas vérité absolue.

Reproduire : `bin/video-kit benchmark` (résultats JSON dans `~/.claude/video-kit/benchmarks/`) et
`python3 tests/bench/watch_compare.py`.

## Ligne de base de la machine (`video-kit benchmark --secondes 30`)

| Mesure | Durée média | Temps | Vitesse | Mémoire max (un processus) |
|---|---|---|---|---|
| Encodage FFmpeg H.264 1080p30 (preset medium) | 30 s | 6,82 s | 4,4× temps réel | 1 626 Mo |
| Contrôle qualité `video-kit qc` (1 décodage complet) | 30 s | 1,58 s | 19× temps réel | — |
| watch-video : préparation (plans, planches, images) | 30 s | 2,05 s | — | 118 Mo |
| Transcription whisper.cpp, modèle base, anglais | 30,3 s | 1,93 s | **15,8× temps réel** | 410 Mo |

WER de la transcription sur le script lu : 0,0 — voix de synthèse claire, **non représentatif** d'une voix réelle.

## Rendu des moteurs (tests d'intégration réels)

| Moteur | Contenu | Temps | Mémoire max (un processus) |
|---|---|---|---|
| HyperFrames 0.8.87 (`render -q draft`) | 10 s, 1080×1920, titre animé GSAP | 26,3 s (dont lancement de Chrome) | 199 Mo* |
| Remotion 4.0.549 (`render --codec h264`) | 5 s, 1080×1920, composition React | 29,1 s | 1 336 Mo |
| Remotion : `npm install` du projet minimal | — | 14,4 s | — |

\* `/usr/bin/time` rapporte le maximum d'un seul processus ; les processus Chrome de HyperFrames ne sont pas additionnés.

## watch-video : avant / après (vidéo à montage rapide)

Vidéo synthétique de 60 s, 29 plans de 0,8 à 3,5 s (graine fixe 42). Planches du hook identiques avant/après, non comptées.
Tokens image estimés avec la formule d'Anthropic (largeur × hauteur / 750).

| | Avant (1 image / 3,5 s) | Après (une image par plan, seuil 0,2, 360 px) |
|---|---|---|
| Plans ayant au moins une image | **58,6 %** (17/29) | **96,6 %** (28/29) |
| Images envoyées à Claude | 17 | 28 |
| Tokens image estimés | 1 649 | 2 716 |
| Tokens par plan couvert | ≈ 97 | ≈ 97 |
| Temps de calcul | 0,14 s | 1,34 s |
| Coupes détectées / réelles | — | 27 / 28 (rappel 0,857, précision 0,889) |

Lecture : l'ancienne méthode ne montrait **aucune image de 41 % des plans** d'un montage rapide. La nouvelle
les couvre presque tous pour le même coût par plan ; le coût total augmente avec le nombre de plans, borné par
`--max-images` (40 par défaut). En 480 px (`--largeur 480`, utile pour lire un texte incrusté) : 4 844 tokens.

Choix du seuil de détection (même vidéo) :

| Seuil | Couverture | Rappel | Précision |
|---|---|---|---|
| 0,15 | 0,966 | 0,857 | 0,889 |
| **0,2 (retenu)** | 0,966 | 0,857 | 0,889 |
| 0,3 (premier choix) | 0,897 | 0,750 | 0,875 |
| 0,4 | 0,897 | 0,750 | 0,875 |

Limite : mires très contrastées. Sur de vraies images (mouvements de caméra, flashs), un seuil bas peut ajouter de
fausses coupes ; à re-mesurer sur un corpus autorisé en P2.

## Installation

| Mesure | Avant | Après |
|---|---|---|
| Installation partielle réelle (2 composants de skills, profil shell, modèle 148 Mo) | — | 19,3 s |
| Réexécution sans changement | ancien script : recopie toutes les skills et crée des `.bak` | **0,53 s, 0 action** |
| Venv Python complet (70 paquets, Python 3.13 téléchargé par uv) | non épinglé | 108 s, versions et empreintes fixes |

Le temps d'une installation complète réelle (Homebrew, Blender, OBS) n'a pas été mesuré : elle aurait modifié la
machine d'audit. Le README annonçait 15 à 40 min ; non vérifié.

## Non mesuré (P2/P4)
GPU (pas d'outil fiable de mesure GPU par processus sur macOS sans privilèges), coût par vidéo et tokens réels
d'une session Claude (nécessite les journaux d'usage), qualité perceptuelle des exports (VMAF disponible dans
ffmpeg : à intégrer), modèles Whisper plus gros, faster-whisper, DeepFilterNet, Real-ESRGAN.


## P1 — HyperFrames 0.10.25 et planificateur (2026-12-08)

### Rendu HyperFrames : 0.10.25 contre 0.8.87 (même composition, 1080×1920, 10 s, qualité draft)
| Essai | 0.10.25 (lanceur des skills) | 0.8.87 (`npx hyperframes@0.8.87`) |
|---|---|---|
| 1er (à froid) | 44,6 s | — |
| 1 | 7,4 s | échec (code 1) après 40,7 s |
| 2 | 78,1 s | 70,4 s |
| 3 | 8,1 s | 9,7 s |

Forte variabilité non expliquée (deux essais vers 70–80 s, un sur chaque version) : **aucune conclusion de vitesse**
n'est tirée. À refaire en P4 avec médiane et écart-type sur 10 essais. La mesure P0 (26,3 s) était un essai unique.

### Contexte chargé par les skills (mesuré sur les fichiers)
| | Fin de P0 (HyperFrames 0.8.87) | Fin de P1 (0.10.25) |
|---|---|---|
| Fichiers `SKILL.md` | 15 | 10 |
| Descriptions (toujours présentes dans le contexte de Claude Code) | 3 621 caractères | **2 452 caractères (−32 %)** |
| Corps de tous les `SKILL.md` (chargés à l'appel) | 178 763 caractères | **57 177 caractères (−68 %)** |

### Instructions prescrites par `video-kit plan` (21 scénarios de `tests/python/test_p1.py`)
Somme des `SKILL.md` à charger selon le plan : médiane **4 240** octets, moyenne 6 026, maximum 21 980, contre
57 761 pour toutes les skills ; 10 scénarios sur 21 n’en demandent aucune (outils seuls). Estimation ≈ 4 caractères
par token. C'est ce que le plan **prescrit**, pas une mesure de ce que Claude charge réellement.
