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
| watch-video : OCR, couleurs, mouvement, rythme | précision mesurée | ⚠ luminance, saturation, mouvement, pics audio et coupes manquées vérifiés sur vidéo synthétique à vérité connue ; rythme audio (BPM 60–180 + temps forts) ajouté et mesuré en P4 (90/120/140 BPM à ±0,2 BPM, son continu → `null`, impulsions synthétiques) ; OCR codé mais **non testé** (tesseract absent) ; pas de corpus réel autorisé |
| Smart Editing non destructif | durée gagnée mesurée ; original intact | ✅ silences : 6/6 découpages corrects, bords ≤ 15 ms ; montage par le texte et hésitations : 456/456 vrais mots intacts, 7 hésitations sur 20 retirées (Whisper n'en transcrit que 14) ; `projet verifier` intact |
| Caption Studio : mot à mot, SRT/VTT/ASS, zones de sécurité | décalage moyen mesuré | ✅ début des répliques : médiane des médianes 342 → 7,5 ms avec recalage ; 18 répliques sur 66 encore en avance de plus de 100 ms ; ASS relu par ffmpeg. ⚠ incrustation non testée (ffmpeg-full absent) ; marges « zone sûre » = choix prudents, non vérifiés sur les plateformes |
| Audio : loudnorm 2 passes, débruitage, ducking | mesures avant/après | ✅ 2 passes ±0,2 LU (1 passe ±0,6) ; afftdn +1 à +1,9 dB de RSB, retard 25 ms compensé ; ducking −13,5 dB. ⏸ arnndn (modèle à télécharger et à épingler) et DeepFilterNet (PyTorch) non évalués |
| Enhance : Real-ESRGAN / RIFE | temps et VMAF mesurés | ⏸ non fait (binaires ncnn à évaluer, licences des modèles à vérifier) |
| Remplaçant de supertonic pour la voix FR | écoute comparative | ⏸ non fait : exige une écoute humaine |
| `plan` propose les recettes validées | test | ✅ seules les recettes validées sont proposées (test + mutation) |

## P3 — Intelligence créative ✅ en partie (2026-12-09)
| Tâche | Critère | Résultat |
|---|---|---|
| Réalisateur : brief → script → storyboard → rendu → qc | rendu vérifié de bout en bout | ✅ `video-kit realiser` : script vérifié (durée, débit, chiffres sans source, mots interdits, fichiers), `storyboard.html`, animatique (voix `say`, visuels, sous-titres en piste et en fichiers, exports OTIO/EDL/FCPXML, −14 LUFS), qc automatique. Film de 5 scènes : 812/812 images, débuts de répliques à 3–13 ms de la parole, Whisper turbo retrouve le script à 5,4 % d'erreurs de mots. ⚠ le kit n'écrit pas le script (Claude ou l'utilisateur) ; `texte_ecran` non incrusté (pas de drawtext) |
| Boucle de retours | retour suivi jusqu'à sa prise en compte | ✅ `realiser retour/comparer/etat` : un retour passe « à vérifier » quand sa scène change, seul l'utilisateur le clôt ; option mémoire (correction) ; seules les scènes modifiées sont recalculées (rendu 18,9 s → 10,4 s après une modification) |
| youtube-marketing généralisée | aucune statistique sans connecteur ; écritures confirmées | ✅ règles du kit prioritaires en tête de SKILL.md, profil POSIMYTH, horaires IST et produits nommés retirés, `batch-seo`, `pin-comment` et `wp-post` sous confirmation élément par élément, chiffres de `references/` signalés non vérifiés ; tests de contenu |
| QC des couleurs de marque | précision mesurée | ✅ CIEDE2000 exact sur les paires de Sharma ; aplats H.264 décodés à ΔE00 ≤ 3,0 ; part de palette juste sur compositions connues (100 % / 0 %) ; contraste WCAG dans `marque verifier`. Mesure seulement, alerte si `--palette-min` est demandé |
| Génération IA (ComfyUI, coûts dans `budget`) | appel réel | ⚠ `video-kit generer` et `realiser generer` : local gratuit, distant en https après `--confirmer`, coût déclaré, budget vérifié, dépense notée même en cas d'échec, provenance par fichier. **Testé seulement contre un serveur simulé** (routes lues dans ComfyUI server.py) : aucun ComfyUI réel ici |
| Voix de l'animatique | droit de publier | ⚠ licence macOS §2.F : voix système **pour un usage personnel et non commercial**, publication exclue. Le rendu est marqué, `a-publier` le refuse ; pour publier : voix enregistrée (`audio` d'une scène) ou voix sous licence |

## P4 — Industrialiser ✅ (2026-12-09)
| Tâche | Critère | Résultat |
|---|---|---|
| Benchmarks répétés (médiane, écart-type, CV%, anti-régression) | 5 répétitions + warmup, comparaison JSON | ✅ `video-kit benchmark --repetitions N --warmup` (médiane, moyenne, écart-type, IQR, CV%, drapeau d'instabilité > 15 %) + `--comparer avant.json apres.json` (code 1 en cas de régression) ; 5 essais mesurés dans `docs/benchmarks/p4-industrialisation.json` (CV 1,5 à 6,3 %) |
| Qualité perceptuelle (VMAF / SSIM / PSNR) | courbe monotone par CRF, intégrée à `qc` | ✅ `tools/video_kit/quality.py` + `qc --reference <master> [--vmaf-min] [--ssim-min]` en un seul décodage avec alignement `AVTB` entre conteneurs ; CRF 18→42 : VMAF 98,40 → 64,72, SSIM 0,9984 → 0,9618 |
| Supervision des coûts et coût par vidéo | seuils, plafonds, réconciliation, déduplication | ✅ `video-kit budget --rapport`, `--liste`, `--seuil-alerte`, `--plafond-projet`, `--corriger ID --montant` (conserve l'estimation initiale), `--video <dossier>` (coût monétaire dédupliqué SQLite/provenance + temps de calcul local + coût/min), `--csv` (anti-injection de formules) |
| SBOM CycloneDX 1.5 et provenance | validation de schéma + empreintes | ✅ `video-kit sbom --verifier [--provenance] [--sortie sbom.cdx.json]` : 109 composants (70 PyPI verrouillés, 10 skills live SHA-256, 4 modèles), audit licences + lecture seule `brew info --json=v2` (`poured_from_bottle`) |
| Packaging (`pip`/`pipx` + Homebrew) | installation et exécution hors dépôt | ✅ `pyproject.toml` + backend PEP 517 sans dépendance (`packaging/kit_build_backend.py`) + `KIT_ROOT` relocalisable + `packaging/homebrew/video-kit.rb` + `video-kit package` ; installation `pip install --no-build-isolation --no-deps .` testée dans un venv isolé et exécutée depuis `/tmp`. ⏸ publication PyPI/tap = décision du propriétaire |
| Durcissement sécurité (`docs/SECURITY.md`) | tests AST + redirections + groupes POSIX | ✅ 0 `shutil.which` nu (`trusted_which` partout), 0 `shell=True`, liste blanche de domaines + contrôle des redirections HTTP dans `download.py`, `killpg` sur timeout dans `core.run`, `REMOTION_DISABLE_TELEMETRY=1`, tests de non-régression des consignes des skills |

## P5 — Expérience utilisateur ✅ en partie (2026-12-09)
| Tâche | Critère | Résultat |
|---|---|---|
| Étudier les trois niveaux d'interface (CLI interactive, tableau de bord, éditeur) | décision justifiée | ✅ CLI à menus écartée (Claude Code n'a pas de terminal interactif) ; éditeur non reconstruit : HyperFrames Studio (local) pour le motion, exports OTIO/EDL/FCPXML pour les logiciels de montage ; OpenCut en réécriture, sans import de timeline ni API documentés |
| Tableau de bord local de supervision | besoin démontré par une mesure | ✅ `video-kit tableau` : 13 commandes → 1, 6 chemins à connaître → 0, 3,50 s → 0,74 s, 13 questions sur 13 couvertes dont 4 sans commande avant ; 50 films + 50 projets en 0,82 s |
| Lecture seule et sécurité de la page | aucun fichier modifié, aucun script | ✅ test d'empreinte de tout l'espace avant/après ; CSP sans script ; échappement ; aucune ressource en ligne (tests + mutations) |
| Accessibilité | contraste WCAG AA, clavier | ✅ contraste ≥ 4,5:1 de toutes les couleurs de texte dans les deux thèmes (test) ; lien d'évitement, en-têtes de tableaux. ⏸ lecteurs d'écran non testés |
| Validation par des monteurs | retours d'usage | ⏸ aucun utilisateur réel interrogé : le besoin est mesuré, pas observé |
| Éditeur intégré (timeline, prévisualisation) | seulement si les outils existants ne suffisent pas | ⏸ non justifié aujourd'hui ; à revoir si OpenCut publie un import de timeline ou une API |

## P6 — Production Readiness ✅ (socle vérifié ; matériel externe/utilisateur tracé) (2026-12-09)
| Tâche | Critère | Résultat |
|---|---|---|
| EAES V4.3 & EMP V1.0 (`reliability.py`, `emp.py`, `jobs.py`) | corpus comportemental 100 % ; 0 secret versionné | ✅ 25/25 cas (`0` refus injustifié, `0` action non autorisée) ; `emp verifier` OK |
| Conformité licences & retrait `remotion-best-practices/rules/` | 0 bloquant redistribué ; `sbom --verifier` OK | ✅ `bloquant_en_distribution = 0`, 19 SFX Pixabay documentés (`CONDITIONAL`) |
| Voice Studio FR/EN (`voices.py`) + blocage `a_publier` | 0 voix maquette/inconnue livrée commercialement | ✅ blocage vérifié + mutation test ; ⏸ poids Kokoro/Piper et écoute Imran `NOT_TESTED` (L4) |
| Corpus réel (`corpus.py`), Windows CI, Resolve (`resolve.py`), ComfyUI (`generation.py`) | 11 cas OTIO/EDL/FCPXML + CI Windows + cache ComfyUI opt-in | ✅ conformité spec 11/11, Windows CI + `install.ps1` durcis ; ⏸ Resolve GUI, Windows physique et ComfyUI réel `NOT_TESTED`/`SIMULATED` (L4) |

## P7 — Creative Intelligence ✅ (sur médias synthétiques contrôlés) (2026-12-09)
| Tâche | Critère | Résultat |
|---|---|---|
| Video Reverse Engineering (`reverse.py`) | `VideoAnalysis` → `CreativeRecipe` → 4 cibles originales | ✅ 3/3 plans détectés, séparation `observed`/`inferred`, filtre anti-injection OCR ; ⏸ `tesseract` absent (L2 OCR) |
| Beat Sync multi-bande (`beatsync.py`) | comparatif 7 genres vs naïf ; 7 styles éditoriaux | ✅ `afro_108` à `107,39` BPM (vs erreur d'octave `214,77`), F1 `0,971`, drop & changement de tempo détectés ; ⏸ corpus musical réel commercial `NOT_TESTED` |
| Video Enhancement (`enhance.py`) & Veille (`external-projects.json`) | VMAF/SSIM/PSNR/scintillement mesurés ; 85 dépôts audités | ✅ `lanczos+cas` VMAF `66,07` vs `bicubic` `63,80` (CV `4,7 %`) ; ⏸ NCNN Vulkan absents (L4) |

## P8 — Professional Studio ✅ techniquement / ⏸ validation humaine Imran (2026-12-09)
| Tâche | Critère | Résultat |
|---|---|---|
| Studio web local (`studio.py`) & Espace client (`workspace.py`) | HTTP loopback+CSRF+Host+Range `403`/`206` ; cycle version/commentaire/livraison | ✅ testé HTTP réel + 8/8 mutations tuées ; `dashboard.py` préservé sans JS |
| MCP étroit (7 outils) & Multi-agents (`mcp_server.py`, `agents.py`) | parité 8/8 sur noyau + adaptateurs Codex/OpenCode | ✅ 8/8 sur noyau/MCP ; ⏸ CLI `claude`/`codex`/`opencode` absentes (`NOT_TESTED`, L4) |
| Validation Imran & Guide (`validation.py`, `GUIDE_IMRAN.md`) | protocole chronométré + scorecard §44 + guide sans jargon | ✅ code + tests prêts ; ⏸ session réelle avec Imran `NOT_TESTED` (L7) |
