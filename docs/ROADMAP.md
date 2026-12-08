# Feuille de route

Chaque étape a un **critère d'acceptation mesurable**. Rien n'est « fait » sans test ou mesure.

## P0 — Consolider l'existant ✅ (2026-12-08)
Audit, installateur fiable et réversible, versions épinglées, empreintes, contrôle qualité, watch-video corrigé,
tests, documentation. Détails : `CHANGELOG.md`, `docs/TEST_REPORT.md`.

## P1 — Unifier le système ✅ en grande partie (2026-12-08)
| Tâche | Critère | Résultat |
|---|---|---|
| Migrer HyperFrames vers le jeu de skills actuel, CLI assorti | rendu de référence conforme ; tests Node ≥ niveau précédent | ✅ v0.10.25 ; rendu 1080×1920 conforme (`qc`), image vérifiée ; 456/498 tests Node, les 38 échecs expliqués (espace dans le chemin, monorepo absent, 1 défaut amont reproduit dans l'amont) |
| Version du CLI réellement exécutée par les skills | épinglée et testée | ✅ `HYPERFRAMES_STANDALONE_CLI_VERSION` (le lanceur amont prend sinon la dernière version) |
| Registre des capacités + `video-kit plan` | 20 scénarios ; jamais de payant sans budget ; mesure des skills chargées | ✅ 21 scénarios ; blocage payant/envoi testé et vérifié par mutation ; médiane 4 240 caractères d'instructions contre 57 761 |
| Mémoire SQLite avec provenance | ajout, oubli, export, réinitialisation ; aucun média | ✅ + détection de boucle d'erreurs, journal des plans, budget et dépenses |
| Brand DNA | import/export, validation, consommée | ✅ `design.md` lu par HyperFrames ; `qc --marque` |
| Format de projet raw/bronze/silver/gold | originaux intacts après un montage complet | ✅ test bout en bout (import, proxys, export gold, empreintes) |
| Règles globales pour Claude | appliquées hors du dossier du kit, réversibles | ✅ bloc délimité dans `~/.claude/CLAUDE.md` |
| Adaptateurs Codex / OpenCode | installation testée dans chaque outil | ⏸ outils absents de la machine : non fait, non revendiqué |
| Exécuter la CI (macOS + Ubuntu + Windows) | badge vert | ⏸ nécessite un push (décision du propriétaire) |
| Essais réels Windows, Linux, Mac Intel | installation complète réussie | ⏸ aucune machine disponible |

## P2 — Améliorer le montage ✅ en partie (2026-12-08)
| Tâche | Critère | Résultat |
|---|---|---|
| Timeline OTIO dans `silver/`, export EDL/FCPXML | réimport réel dans Resolve et Kdenlive | ⚠ exports relus **sans perte** par OpenTimelineIO 0.18.1 et ses adaptateurs CMX 3600 / FCP X ; rendu ffmpeg à l'image près (vérifié image par image). **Aucun logiciel de montage sur la machine : import réel non fait, compatibilité non revendiquée** |
| watch-video : OCR, couleurs, mouvement, rythme | précision mesurée | ⚠ luminance, saturation, mouvement, pics audio et coupes manquées vérifiés sur vidéo synthétique à vérité connue ; OCR codé mais **non testé** (tesseract absent) ; rythme musical non fait ; pas de corpus réel autorisé |
| Smart Editing non destructif | durée gagnée mesurée ; original intact | ✅ silences : 6/6 découpages corrects, bords ≤ 15 ms ; montage par le texte et hésitations : 456/456 vrais mots intacts, 7 hésitations sur 20 retirées (Whisper n'en transcrit que 14) ; `projet verifier` intact |
| Caption Studio : mot à mot, SRT/VTT/ASS, zones de sécurité | décalage moyen mesuré | ✅ début des répliques : médiane des médianes 342 → 7,5 ms avec recalage ; 18 répliques sur 66 encore en avance de plus de 100 ms ; ASS relu par ffmpeg. ⚠ incrustation non testée (ffmpeg-full absent) ; marges « zone sûre » = choix prudents, non vérifiés sur les plateformes |
| Audio : loudnorm 2 passes, débruitage, ducking | mesures avant/après | ✅ 2 passes ±0,2 LU (1 passe ±0,6) ; afftdn +1 à +1,9 dB de RSB, retard 25 ms compensé ; ducking −13,5 dB. ⏸ arnndn (modèle à télécharger et à épingler) et DeepFilterNet (PyTorch) non évalués |
| Enhance : Real-ESRGAN / RIFE | temps et VMAF mesurés | ⏸ non fait (binaires ncnn à évaluer, licences des modèles à vérifier) |
| Remplaçant de supertonic pour la voix FR | écoute comparative | ⏸ non fait : exige une écoute humaine |
| `plan` propose les recettes validées | test | ✅ seules les recettes validées sont proposées (test + mutation) |

## P3 — Intelligence créative
AI Film Director (brief → script → storyboard → rendu → qc), boucle de feedback, généralisation de
youtube-marketing (aucune statistique sans connecteur autorisé ; commandes d'écriture sous confirmation), qc des
couleurs de marque, génération IA (ComfyUI local ou distant, coûts notés dans `budget`).

## P4 — Industrialiser
Benchmarks répétés (médiane, écart-type — les rendus montrent déjà une forte variabilité), coût par vidéo, SBOM,
packaging (Homebrew tap ou pipx), supervision des coûts.

## P5 — Expérience utilisateur
Tableau de bord local seulement si les utilisateurs en ont besoin ; évaluer HyperFrames Studio et OpenCut avant
toute reconstruction d'éditeur.
