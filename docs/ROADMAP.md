# Feuille de route

Chaque étape a un **critère d'acceptation mesurable**. Rien n'est « fait » sans test ou mesure.

## P0 — Consolider l'existant ✅ (2026-12-08)
Audit, installateur fiable et réversible, versions épinglées, empreintes, contrôle qualité, watch-video corrigé,
tests (50 Python + 163 Node), documentation. Détails : `CHANGELOG.md`, `docs/TEST_REPORT.md`.

Reste ouvert en P0 (décisions du propriétaire) : licence du dépôt ; redistribution de remotion-best-practices ;
Higgsfield ; exécution de la CI (push) ; essais réels Windows, Linux, Mac Intel.

## P1 — Unifier le système
| Tâche | Critère d'acceptation |
|---|---|
| Migrer HyperFrames vers le jeu de skills upstream actuel (dont `reverse-any-video`, `style-sampling`), CLI épinglé assorti | `npx hyperframes skills check` sans erreur ; rendu de référence identique (`qc` conforme) ; tests Node upstream ≥ niveau actuel |
| `manifests/capabilities.json` + `video-kit plan` | 20 scénarios de routage testés (intention → skills chargées) ; jamais de fournisseur payant sans budget ; nombre de skills chargées mesuré avant/après |
| Mémoire SQLite avec provenance | tests : ajout, oubli, export, réinitialisation ; aucun média dans la base |
| Format de projet raw/bronze/silver/gold | les originaux restent intacts (empreinte vérifiée) après un montage complet |
| Adaptateurs Codex / OpenCode | installation testée dans chaque outil ; sinon non revendiqué |
| Exécuter la CI (macOS + Ubuntu) | badge vert ; un test Windows (runner windows-latest) pour `install.ps1 -DryRun` |

## P2 — Améliorer le montage
| Tâche | Critère |
|---|---|
| watch-video : OCR (tesseract), couleurs (signalstats), mouvement, rythme musical | précision mesurée sur un corpus autorisé ; tokens par minute de vidéo mesurés |
| Smart Editing : suppression des silences (auto-editor), montage par le texte, EDL/OTIO non destructif | durée gagnée mesurée ; original intact ; timeline réimportable |
| Caption Studio : whisperX (mot à mot), SRT/VTT/ASS, zones de sécurité | décalage moyen des mots mesuré ; `qc` des zones de sécurité |
| Audio : arnndn (FFmpeg) vs DeepFilterNet, loudnorm 2 passes, ducking | mesures avant/après (LUFS, crête, bruit) |
| Enhance : Real-ESRGAN / RIFE (binaires ncnn) | temps et qualité (VMAF) mesurés sur Apple Silicon |
| Remplaçant de supertonic (archivé) pour la voix FR | licence vérifiée ; qualité comparée à l'écoute |

## P3 — Intelligence créative
Video Reverse Engineering (à partir de `reverse-any-video` upstream), AI Film Director (brief → script →
storyboard → plan → rendu → qc), Brand DNA, boucle de feedback, généralisation de youtube-marketing
(profils créateur/entreprise/podcast… ; plus de chaîne codée en dur ; aucune statistique sans connecteur autorisé ;
suppression des commandes qui écrivent sur YouTube ou confirmation obligatoire), génération IA (ComfyUI local ou
distant, coûts estimés et cache).

## P4 — Industrialiser
Benchmarks répétés (moyenne, écart-type), coût par vidéo, exports OTIO/FCPXML/EDL testés dans Resolve et Kdenlive,
SBOM, packaging (Homebrew tap ou pipx), supervision des coûts.

## P5 — Expérience utilisateur
Tableau de bord local seulement si les utilisateurs en ont besoin ; évaluer HyperFrames Studio et OpenCut avant
toute reconstruction d'éditeur.
