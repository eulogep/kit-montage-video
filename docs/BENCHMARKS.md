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

## Non mesuré (P4+)
GPU (pas d'outil fiable de mesure GPU par processus sur macOS sans privilèges), tokens réels d'une session Claude
(nécessite les journaux d'usage), modèles Whisper plus gros, faster-whisper, DeepFilterNet, Real-ESRGAN,
compatibilité réelle Resolve/Premiere/FCP/Kdenlive, rythme audio sur musiques commerciales complexes.

## P5 — Tableau de bord (2026-12-09)
Données brutes : `docs/benchmarks/p5-tableau.json`. Reproduire : `python3 tools/dev/bench_p5.py --work <dossier vide>`.

**Espace de travail** (synthétique, HOME isolé) : 4 films (rendus réels, retours, script modifié après rendu, chiffre
sans source, film sans rendu), 2 projets (l'un monté par la coupe des silences et rendu, l'autre dont l'original
référencé a disparu), 2 marques (l'une peu lisible), mémoire, erreur répétée, budget de 10 € dont 8,50 € estimés.

### Supervision : commandes du kit avant P5 contre `video-kit tableau` (médiane de 5 essais)
| | Avant (P4) | `tableau` (texte) | `tableau` (texte + page) |
|---|---|---|---|
| Commandes à lancer | 13 (`realiser etat` ×4, `projet verifier` + `etat` ×2, `budget --rapport`, `memoire liste`, `memoire erreurs`, `marque verifier` ×2) | **1** | **1** |
| Chemins de dossiers à connaître | 6 | **0** | 0 |
| Temps | 3,50 s | **0,74 s** | 0,77 s |
| Sortie à lire (≈ tokens lus par Claude : octets / 4) | 5 315 octets | **4 284 octets** | idem + page de 19 Ko |
| Questions de supervision couvertes (13) | 9 | **13** | 13 |

Les 4 questions sans commande avant P5 : le dernier rendu correspond-il encore au script ? le storyboard est-il à
jour ? la maquette est-elle publiable (voix) ? quelle est la prochaine action, avec quelle commande ? Le volume lu
baisse peu (−19 %) : le gain est surtout le nombre de commandes et l'absence de chemins à retrouver.

### Montée en charge (copies du film rendu et du projet monté)
| Films + projets | Découverte (`--dossier`) | `tableau` (médiane de 3) | Page |
|---|---|---|---|
| 5 + 5 | 0,75 s | 0,77 s | 24 Ko |
| 20 + 20 | 0,78 s | 0,79 s | 67 Ko |
| 50 + 50 | 0,87 s | 0,82 s | 153 Ko |

Le temps est dominé par le lancement de Python et la liste des voix `say` (lue une fois) ; le contrôle rapide des
originaux ne lit que leur taille. `--integrite` (SHA-256) n'est pas mesuré ici : il dépend de la taille des médias.

## P4 — Industrialisation, VMAF/SSIM/PSNR, benchmarks répétés et rythme audio (2026-12-09)
Données brutes : `docs/benchmarks/p4-industrialisation.json`. Reproduire :
`python3 tools/dev/bench_p4.py --work <dossier vide> --secondes 10 --repetitions 5`.

### Benchmarks répétés (5 essais après 1 essai à blanc ignoré, mire 10 s 1080p30)
| Mesure | Médiane | Moyenne | Écart-type | IQR | CV % | RSS médian |
|---|---|---|---|---|---|---|
| Encodage FFmpeg H.264 1080p30 (`medium`) | **2,774 s** (3,6× temps réel) | 2,720 s | 0,099 s | 0,180 s | 3,6 % | 1 179,1 Mo |
| Contrôle qualité `video-kit qc` | **0,645 s** | 0,668 s | 0,042 s | 0,079 s | 6,3 % | — |
| `watch-video` (plans, planches, mesures, sans cache) | **1,573 s** | 1,567 s | 0,024 s | 0,042 s | 1,5 % | 116,9 Mo |

Toutes les mesures locales ont un CV ≤ 6,3 % (stables, seuil d'instabilité fixé à 15 % pour n ≥ 3).

### Qualité perceptuelle H.264 contre référence sans perte FFV1 (720p30, 3 s, `testsrc2`, un seul décodage)
| CRF | Temps encodage | Taille | VMAF (`libvmaf`) | SSIM | PSNR |
|---|---|---|---|---|---|
| 18 | 0,530 s | 1 774,6 Ko | **98,40** | 0,9984 | 49,75 dB |
| 23 | 0,480 s | 1 152,4 Ko | **96,74** | 0,9956 | 44,58 dB |
| 28 | 0,436 s | 555,5 Ko | **93,03** | 0,9871 | 39,72 dB |
| 35 | 0,390 s | 248,6 Ko | **83,28** | 0,9761 | 36,21 dB |
| 42 | 0,356 s | 166,5 Ko | **64,72** | 0,9618 | 33,76 dB |

Note technique : la normalisation `fps=<ref>,settb=AVTB,setpts=N/(<ref>*TB)` est indispensable entre conteneurs
différents (`.mkv` base de temps 1/1000 vs `.mp4` 1/15360) : sans elle, `libvmaf` mesurait 78,94 au lieu de 98,53
sur un encodage CRF 18 (détecté et corrigé pendant les tests P4).

### SBOM CycloneDX 1.5 et empaquetage PEP 517
- SBOM profil `complet` (avec `--provenance` Homebrew en lecture seule) : **109 composants** (dont 70 paquets PyPI
  verrouillés, 10 skills avec empreinte d'arborescence, 4 modèles), **85 avec SHA-256**, généré et vérifié en **1,14 s**.
- Wheel PEP 517 sans dépendance (`kit_montage_video-2.4.0-py3-none-any.whl`) : construit en **0,22 s**, **2 451 Ko**
  (code + `manifests/` + `skills/` + `third_party/`), installé et exécuté hors dépôt via `pip install --no-build-isolation --no-deps .`.

### watch-video : périodicité rythmique audio (`rythme_audio`, pas de 10 ms + lissage triangulaire 30 ms)
| Signal synthétique (8 s) | Vérité (BPM) | Mesuré (BPM) | Écart | Régularité |
|---|---|---|---|---|
| Impulsions 90 BPM | 90,0 | **89,8** | −0,2 | 0,928 |
| Impulsions 120 BPM | 120,0 | **119,9** | −0,1 | 0,963 |
| Impulsions 140 BPM | 140,0 | **139,8** | −0,2 | 0,975 |
| Sinus continu 440 Hz (sans rythme) | aucun | **`null`** | — | 0,000 |

Limite : impulsions synthétiques propres. Sur des morceaux réels (polyphonie, changements de tempo, parole sur musique),
la précision n'a pas été mesurée.


## P3 — Couleurs de marque et réalisateur (2026-12-09)
Données brutes : `docs/benchmarks/p3-couleurs-realisateur.json`. Reproduire :
`python3 tools/dev/bench_p3.py --work <dossier vide> --modele <ggml-large-v3-turbo-q5_0.bin>`.

### Fidélité des couleurs (aplat encodé en H.264 4:2:0, relu par `video-kit`)
| Fichier | ΔE00 entre couleur relue et vraie couleur (7 couleurs) |
|---|---|
| sans étiquette de couleur | 0,47 à 0,76 |
| étiqueté BT.709 | 0,73 à 3,0 (pire : #111827, très sombre) |

Tolérance par défaut de la palette : ΔE00 ≤ 10, donc bien au-dessus de l'erreur de la chaîne de lecture. Part de
palette sur compositions connues : moitié primaire / moitié secondaire → **100 %** (50 / 50) ; vert pur → **0 %**
(listé hors palette à 100 %) ; mire testsrc2 → 14 % (sa bande orange). Un tournage réel sera presque entièrement
« hors palette » : la mesure n'a de sens que pour du graphisme, d'où l'absence d'alerte par défaut.

### Réalisateur (film de 5 scènes, 27,07 s, voix Thomas, 1920×1080, 30 i/s)
| Mesure | Résultat |
|---|---|
| Images | 812 rendues pour 812 attendues |
| Début de chaque réplique (7) contre début de parole mesuré sur le son final | +3 à +13 ms (médiane 6 ms) ; silence numérique dans les 150 ms qui précèdent |
| Sonie finale | −14,0 LUFS, crête −1,0 dBTP |
| Whisper relit le film et le compare au script | 5,4 % d'erreurs de mots (large-v3-turbo) ; 23,2 % (base) |
| Temps : 1er rendu / sans changement / une scène modifiée | 18,9 / 9,0 / 10,4 s (2e essai : 20,3 / 10,0 / 11,2 s) |
| qc | conforme avec alertes (plans fixes voulus, signalés « images figées ») |

Le temps « sans changement » (≈ 9 s) est l'assemblage, la normalisation en 2 passes et le contrôle : les scènes
viennent du cache. Deux essais seulement : ordre de grandeur, pas une mesure de performance (P4).
Le corpus est de la voix de synthèse : le minutage exact des répliques vient de ce que chaque réplique est
synthétisée à part ; il ne dit rien des sous-titres d'une voix enregistrée (voir P2).

## P2 — Montage, sous-titres, audio (2026-12-08)
Données brutes : `docs/benchmarks/p2-montage-sous-titres.json`, `docs/benchmarks/p2-audio.json`.
Reproduire : `python3 tools/dev/bench_p2.py --work <dossier> --modele <ggml-base.bin> --modele <turbo>` et
`python3 tools/dev/bench_audio.py --work <dossier> --parole <dossier>/fr-thomas.wav`.

**Corpus** : 16 phrases (3 voix macOS : Thomas et Amélie en français, Samantha en anglais ; 119 mots, dont
5 hésitations écrites « euh/hum/um/uh »), chaque mot synthétisé seul, rogné à son énergie et placé à un instant
connu (80 ms entre les mots, 1,2 s entre les phrases), sans bruit puis avec un bruit rose (≈ −37 dBFS dans les pauses).
**Limite** : ce n'est pas de la parole naturelle ; les mots séparés par de courts silences favorisent le recalage sur
l'énergie. Les chiffres sont une borne optimiste ; aucune vidéo réelle d'utilisateur n'a été utilisée.

### Coupe des silences (seuil calculé automatiquement)
| Corpus | Seuil auto | Plages trouvées | Écart des bords (médiane / max) |
|---|---|---|---|
| fr-thomas/propre | -60.0 dBFS | 6/6 | 0 / 0 ms |
| fr-thomas/bruit | -36.7 dBFS | 6/6 | 5 / 8 ms |
| fr-amelie/propre | -60.0 dBFS | 5/5 | 0 / 1 ms |
| fr-amelie/bruit | -36.4 dBFS | 5/5 | 6 / 15 ms |
| en-samantha/propre | -60.0 dBFS | 5/5 | 0 / 0 ms |
| en-samantha/bruit | -37.3 dBFS | 5/5 | 5 / 8 ms |

Vidéo d'essai de 29,6 s (parole bruitée sur mire) : 5,9 s retirées (20 %), rendu de 23,68 s = durée de la timeline.

### Mots, sous-titres et montage par le texte (whisper.cpp, Apple Silicon)
| Corpus | Modèle | Durée | Débuts ≤ 100 ms brut → recalé | Début médian brut → recalé | Répliques : début médian brut → recalé | Hésitations transcrites / retirées / vraies | Vrais mots intacts brut → recalé |
|---|---|---|---|---|---|---|---|
| fr-thomas/propre | base | 1.41 s | 28 % → 58 % | 220 → 0 ms | 860 → 225 ms | 2 / 1 / 2 | 42 → 42 / 42 |
| fr-thomas/propre | turbo q5 | 3.59 s | 14 % → 33 % | 460 → 380 ms | 10 → 10 ms | 2 / 1 / 2 | 41 → 42 / 42 |
| fr-thomas/bruit | base | 1.27 s | 21 % → 55 % | 230 → 35 ms | 565 → 0 ms | 2 / 2 / 2 | 42 → 42 / 42 |
| fr-thomas/bruit | turbo q5 | 3.49 s | 24 % → 38 % | 325 → 230 ms | 595 → 5 ms | 0 / 0 / 2 | 42 → 42 / 42 |
| fr-amelie/propre | base | 1.02 s | 16 % → 37 % | 330 → 310 ms | 630 → 0 ms | 0 / 0 / 1 | 39 → 39 / 39 |
| fr-amelie/propre | turbo q5 | 3.3 s | 8 % → 26 % | 610 → 480 ms | 30 → 0 ms | 0 / 0 / 1 | 37 → 39 / 39 |
| fr-amelie/bruit | base | 1.02 s | 21 % → 45 % | 310 → 260 ms | 630 → 500 ms | 0 / 0 / 1 | 39 → 39 / 39 |
| fr-amelie/bruit | turbo q5 | 3.75 s | 8 % → 18 % | 545 → 430 ms | 130 → 10 ms | 0 / 0 / 1 | 35 → 39 / 39 |
| en-samantha/propre | base | 1.12 s | 18 % → 64 % | 290 → 0 ms | 175 → 0 ms | 2 / 0 / 2 | 33 → 33 / 33 |
| en-samantha/propre | turbo q5 | 3.15 s | 11 % → 26 % | 740 → 490 ms | 30 → 0 ms | 2 / 1 / 2 | 32 → 33 / 33 |
| en-samantha/bruit | base | 0.67 s | 41 % → 68 % | 175 → 10 ms | 35 → 10 ms | 2 / 1 / 2 | 33 → 33 / 33 |
| en-samantha/bruit | turbo q5 | 3.09 s | 20 % → 71 % | 190 → 10 ms | 510 → 10 ms | 2 / 1 / 2 | 33 → 33 / 33 |

Lecture :
- Les horodatages mot à mot de whisper.cpp sont imprécis (médiane 175 à 740 ms) ; le recalage sur l'énergie les
  améliore dans les 12 conditions sans jamais faire pire en médiane, mais le 90e centile reste de 410 à 960 ms :
  quand Whisper se trompe d'un mot entier, le recalage local ne le rattrape pas.
- Sous-titres : sur les 12 conditions, début des répliques à 7,5 ms en médiane des médianes (342 ms sans recalage) ;
  18 répliques sur 66 commencent encore plus de 100 ms trop tôt, aucune plus de 100 ms trop tard.
- Le modèle turbo transcrit mieux le texte (« et » au lieu de « est ») mais **horodate moins bien** que base sur ce
  corpus et prend 3 fois plus de temps : ne pas généraliser à la parole naturelle sans mesure.
- Hésitations : Whisper en omet (14 transcrites sur 20) ; le kit retire 7 des 14 transcrites (aucune sans
  recalage, car Whisper les place souvent dans le silence qui précède) ; aucun vrai mot n'est entamé (456/456 avec
  recalage, 448/456 sans).
- Garde-fou « mot de moins de 40 ms » : ajouté après mesure (répliques en avance > 100 ms : 26/75 → 18/66 ; aucune
  condition pire qu'avec Whisper brut ; fin des mots un peu moins précise : médiane 132 → 252 ms).

### Audio (signaux synthétiques, 48 kHz)
| Signal | Avant | 1 passe | 2 passes | Crête 2 passes |
|---|---|---|---|---|
| voix | -17.0 LUFS | -14.6 | -14.2 | -1.0 dBTP |
| voix forte (+14 dB, limitée) | -9.9 LUFS | -14.0 | -14.0 | -3.4 dBTP |
| voix faible (−18 dB) | -35.0 LUFS | -14.6 | -14.2 | -1.0 dBTP |
| passage calme puis fort | -10.0 LUFS | -14.3 | -13.9 | -3.3 dBTP |
| accord synthétique | -14.9 LUFS | -14.0 | -14.0 | -7.2 dBTP |
| bruit rose | -34.6 LUFS | -14.0 | -14.0 | -0.9 dBTP |

Cible −14 LUFS : écart maximal 0,2 LU en 2 passes, 0,6 LU en 1 passe ; crête vraie toujours ≤ −0,9 dBTP.

| Bruit ajouté | RSB avant | afftdn auto 12 dB | auto 24 dB | profil appris 12 dB | profil 24 dB |
|---|---|---|---|---|---|
| faible (pauses −54,2 dBFS) | 37,0 dB | 38,0 dB (pauses −57,2) | 38,0 dB (−57,5) | 38,8 dB (−60,9) | 38,9 dB (−62,1) |
| fort (pauses −44,6 dBFS) | 27,5 dB | 28,5 dB (−46,1) | 28,5 dB (−46,2) | 28,3 dB (−46,3) | 28,3 dB (−46,4) |

RSB mesuré contre la voix propre connue (gain optimal). Le débruitage ffmpeg est **modeste** (+1 à +1,9 dB) ; la
parole n'est pas atténuée (±0,03 dB). **afftdn retarde le son de 25 ms** (mesuré à 16, 22,05, 44,1, 48 et 96 kHz) :
sans compensation, le son serait décalé de l'image ; le kit mesure ce retard sur une impulsion et le compense
(décalage résiduel 0 échantillon). arnndn et DeepFilterNet : non évalués (modèles à télécharger et épingler).

Ducking (voix + accord à −6 dB) : musique **13,5 dB plus basse** pendant la parole, revenue à son niveau dans les
pauses (écart 13,4 dB) ; mélange −17 LUFS, crête −2,7 dBTP (à normaliser ensuite).

### watch-video : mesures par plan
Vidéo de 3 plans (gris fixe, rouge fixe, mire animée) + salves sonores à 1,0 et 4,5 s : coupe 4,0 s détectée par le
score de scène ; coupe 2,0 s **manquée** par le score de scène (deux aplats de luminance proche) et signalée dans
`coupes_probables_non_comptees` (saut 163) ; aucun faux signalement sur une rampe de luminance continue ; mouvement
4,7 (mire) contre 0,7 (plans fixes) ; pics audio aux secondes 1 et 4.

### OpenTimelineIO : relecture des exports
| Export | Lecteur | Résultat |
|---|---|---|
| `.otio` (30 et 29,97 i/s) | opentimelineio 0.18.1 | plans, points d'entrée et durées identiques |
| `.edl` | otio-cmx3600-adapter | identiques ; timecodes identiques à ceux que l'adaptateur écrit lui-même (30 i/s) |
| `.fcpxml` 30 i/s | otio-fcpx-xml-adapter | identiques |
| `.fcpxml` 29,97 i/s | otio-fcpx-xml-adapter | décalage d'une image à la relecture : l'adaptateur arrondit la cadence à 29 (et écrit lui-même `frameDuration=""`) ; nos temps sont exacts (`1001/30000s`) et identiques, au rationnel près, à ceux qu'il écrit |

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

## P7 — Benchmarks Beat Sync, Enhancement et Reverse Engineering (2026-12-09)

Fichier brut complet : `docs/benchmarks/p7-creative-intelligence.json` (reproduit par `tools/dev/bench_p7.py` sur Darwin arm64 M1, Python 3.15.2, FFmpeg 9.0.1).

### Beat Sync 3-bandes + Ellis DP contre estimateur naïf (7 genres synthétiques)
| Morceau | BPM réel | Legacy naïf | BeatSync P7 | Erreur P7 | F1 battements (tol. 75 ms) | Événements |
|---|---|---|---|---|---|---|
| `hip_hop_92` | 92,0 | 91,12 | 92,52 | 0,52 | 1,000 (méd. 3,5 ms) | — |
| `pop_120` | 120,0 | 120,27 | 120,27 | 0,27 | 1,000 (méd. 3,5 ms) | — |
| `electro_drop_128` | 128,0 | 130,73 | 127,95 | 0,05 | 0,909 (méd. 2,5 ms) | **1 drop détecté** |
| `afro_108` | 108,0 | **214,77** (err. octave) | 107,39 | 0,61 | 0,971 (méd. 4,0 ms) | octave corrigée |
| `instrumental_84` | 84,0 | 83,52 | 83,52 | 0,48 | 0,963 (méd. 4,0 ms) | — |
| `acoustique_100` | 100,0 | 100,23 | 100,23 | 0,23 | 1,000 (méd. 3,0 ms) | — |
| `tempo_variable_96_132` | 96 → 132 | 130,73 | 130,73 | — | 0,697 (méd. 4,0 ms) | **1 changement de tempo** |

### Video Enhancement sur master 720p dégradé (360p + bruit)
| Moteur | Temps médian | VMAF | SSIM | Scintillement temporel |
|---|---|---|---|---|
| `ffmpeg-bicubic` | 0,374 s | 63,802 | **0,9455** | 0,00009 |
| `ffmpeg-lanczos-cas` | 0,600 s (3 rép. + warmup, CV 4,7 %) | **66,070** (+2,27) | 0,9439 | 0,00009 |

### Reverse Engineering (`ref_3_shots.mp4`)
- 3 plans réels détectés sur 3 (`0,175 s`), tempo retrouvé à `120,27 BPM` pour `120,0`, palette `#DA2523`, `#0FB77E`, `#1B3888`. Limite : médias synthétiques contrôlés ; validation sur corpus réel commercial restant à faire.

## P6 & P8 (3.1.0-p8) — Conformité NLE `L5`, Corpus Vocal/Vidéo & Parcours Studio 10 étapes (2026-12-09)

- **Conformité rendue Multi-NLE (`evidence/compatibility/nle-conform-l5.json`)** : `video-kit resolve verifier` = **13/13** round-trip OTIO/EDL/FCPXML/MLT ; `video-kit resolve conformer` = **6/6 rendus FFmpeg L5** conformes en durée (`±1 image`) et signal audio (incluant `C03` 29,97 DF `1,502 s`, `C04` vidéo muette + A2 audible `-21,3 LUFS`, `C06` vitesse `4,0x` `0,667 s`).
- **Parcours Studio 10 étapes & WCAG AA (`docs/benchmarks/p8-studio-workflow.json`)** : **10/10 étapes HTTP loopback OK (`1,013 s`)**, **14/14 couples contraste WCAG AA ≥ 4,5:1** (`dark` & `light`), et **3 captures Chrome headless** enregistrées dans `evidence/visual-reviews/`.
- **Corpus audio/vidéo réel local & Voice Studio (`docs/benchmarks/p6-real-corpus-and-voices.json`)** :
  - `jfk.wav` (domaine public) : normalisation `-14,1 LUFS`, ducking réel SFX Pixabay (`chime.mp3`) mesuré à `-13,6 LUFS` (`LRA 3,9 LU`, crête `-3,5 dBTP`). Note : le stub Homebrew `for-tests-ggml-tiny.bin` (575 Ko) ne transcrit 0 mot sans modèle complet.
  - Voice Studio FR/EN (`say`) : 10 énoncés `fr-01` à `fr-10`, latence médiane `0,929 s`, RTF `0,131–0,424`, dérive `0,0 s`, blocage commercial `True`.
  - Corpus `8` vidéos (`3` calibration / `5` validation) : `5/5` validation `F1 silences = 1,0`, `100 %` pauses narratives préservées, `0,0 %` parole perdue, originaux `100 %` intacts.
