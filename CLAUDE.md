# Kit montage vidéo — consignes pour Claude Code

Réponds en français, de façon directe et concrète.

## Si le kit n'est pas encore installé
`~/.claude/skills/a-publier` absent → lancer `./install.sh` depuis ce dossier (profil `complet` par défaut ;
`--profil minimal|standard|montage|motion|audio|analyse|ia` pour moins). Il peut demander le mot de passe Mac pour
Homebrew : prévenir l'utilisateur. Le bilan final dit exactement ce qui est installé, absent ou en échec :
le relayer tel quel, sans annoncer de succès si un composant obligatoire a échoué.

## Commandes du kit (`bin/video-kit`, depuis ce dossier)
- `doctor` : diagnostic (composants, modèles, skills modifiées, doublons, télémétrie HyperFrames/Remotion). `doctor --integrite` vérifie aussi les SHA-256.
- `status` · `profiles` · `benchmark [--repetitions N --warmup | --comparer avant.json apres.json]`.
- `qc <vidéo> --brief youtube|shorts|tiktok|<brief.json> [--srt st.srt] [--marque <nom>] [--reference <master> [--vmaf-min 85]]` : contrôle qualité indépendant (format, signal, sonie, sous-titres, palette, qualité perceptuelle VMAF/SSIM/PSNR).
- `rollback` (dernière installation) · `uninstall` : rien n'est supprimé, tout est déplacé dans `~/.claude/video-kit/backups`
  (seule exception, sur demande explicite : `uninstall --modeles` efface les modèles, re-téléchargeables).
- `update` : réapplique les versions épinglées ; `--verifier-upstream` affiche en plus les versions publiées plus récentes (information seulement).
- `plan "<demande>"` : capacités, skills à charger (seulement celles-là), outils manquants, coûts, vérifications.
  Le lancer avant un travail non trivial. Code 3 = demande non reconnue.
- `projet creer|importer|preparer|verifier|etat` : projet raw/bronze/silver/gold ; `verifier` prouve que les originaux sont intacts.
- `marque creer|afficher|verifier|appliquer --projet <dossier>` : identité de marque → `design.md` lu par HyperFrames ;
  `qc --marque <nom>` applique sa sonie et ses limites de sous-titres.
- `memoire ajouter|liste|valider|oublier|exporter` (toujours avec `--source`) ; `memoire erreur --commande … --message …`
  après un échec : **code 3 = la même erreur se répète, arrêter de réessayer** et analyser (ou appliquer la solution connue).
- `budget` : budget mensuel des services payants (0 par défaut = aucune action payante, seuil d'alerte 80 % par défaut) ;
  `budget --depense` note une dépense réelle ; `--corriger ID --montant … --source …` réconcilie une estimation avec la facture ;
  `--rapport`, `--liste`, `--video <dossier>` (coût par vidéo), `--csv <fichier.csv>`, `--plafond-projet`.
- `sbom [--profil …] [--verifier] [--provenance] [--sortie sbom.cdx.json]` : nomenclature CycloneDX 1.5 (composants, verrous Python, SHA-256, licences, bouteilles Homebrew).
- `package --wheel <dossier> | --homebrew <formule.rb> --url … --sha256 …` : empaquetage `pip`/`pipx` (PEP 517 sans dépendance) et formule Homebrew.
- `montage silences|texte|rendre|exporter` : montage non destructif → timeline + `.otio/.edl/.fcpxml` dans `silver/`,
  rendu dans `gold/` (`--qc`). `texte` sans option écrit un `.texte.txt` à retoucher ; `--hesitations` retire les « euh ».
  Un mot ajouté au texte est signalé, jamais fabriqué. Compatibilité Resolve/Premiere/FCP/Kdenlive **non testée** : le dire.
- `sous-titres <média>|--timeline <tl.json>` : SRT/VTT/ASS (`--preset`, `--marque`, `--karaoke`), contrôle intégré.
- `audio mesurer|normaliser|debruiter|ducking` : toujours un nouveau fichier ; refus d'écrire sur un original.
- `realiser creer|verifier|storyboard|rendre|retour|etat|comparer|generer <dossier>` : brief → script (écrit par
  Claude, **chaque chiffre avec sa source**) → storyboard à faire valider → maquette + qc → retours (l'utilisateur
  les clôt). Voix `say` = maquette à usage personnel (licence macOS §2.F) : ne jamais la proposer à la publication ;
  ne jamais passer `--voix-remplacee` à a-publier sans que l'utilisateur l'ait dit.
- `qc --marque <nom>` mesure aussi la part de la palette ; `marque verifier` le contraste WCAG.
- `tableau [--dossier <racine>] [--integrite] [--ouvrir] [--json]` : « où en suis-je ? » en une commande
  (prochaines actions classées avec leur commande, films, projets, budget, marques ; lecture seule ; code 1 =
  au moins une action bloquante). Le lancer au début d'une session de travail plutôt que `realiser etat` film par film.
- `animation creer|construire|voix|apercu|rendre|etat <dossier>` : animation de personnages (Studio web local) :
  storyboard → une voix par réplique (durées calées dessus) → vidéo parlée, bouches synchronisées, −14 LUFS, provenance.
  `say` = maquette non publiable ; `--dossier-audio` pour une voix enregistrée ou ElevenLabs (payant : accord + budget).
  Chaînes et médias dans `projets/` (jamais versionnés). What Mind Shows : `projets/what-mind-shows/`.
- `animation critique <dossier> [--video v.mp4]` : Visual Critic (P10) — signaux de plans pauvres (parole seule,
  compositions répétées, faits dits mais non montrés, scènes rendues quasi identiques) ; alertes à examiner, pas un
  jugement artistique. Runtime de scène déterministe : `tools/video_kit/scene_render.py video|images|check` (voir
  `docs/P10_VISUAL_STORYTELLING.md`). Choix de direction artistique = validation humaine.
- `animation diriger <dossier> [--grammaire g.json]` : Adaptive Visual Director (P10) → `silver/plan-visuel.json`
  (famille visuelle, plan et caméra, transitions, qui parle / qui écoute, ancres, sons, chaque choix justifié). Les
  scènes du runtime suivent ce plan ; rendu : `scene_render.py video <scene.js> <sortie> --workers 3 --sons <sons>`
  (sons procéduraux : `python -m video_kit.sfx bibliotheque|musique`), puis `audio normaliser … --crete -1.5` et `qc`.
- `scene_render.py spatial <scene.js> --module …` : contrôle spatial à l'écran après caméra (code 1 = critique :
  texte hors cadre ou masqué, visage coupé ou masqué, sous-titre sur une information, résidu). À lancer avant tout
  rendu d'une scène, puis regarder les planches. Exceptions déclarées dans la scène (`voulu`, `bord`, `porte`,
  `deco`) : voir `docs/P10_SPATIAL.md`. Un fondu finit à 0 (`life`), un gros plan se cadre sur la tête (`shotOn`).
- Rust : décision et mesures dans `docs/RUST.md` (pilote hors du chemin d'exécution) ; ne rien réécrire en Rust sans
  un gain mesuré sur le workflow complet.
- `voix choisir <adn.json> --usage maquette|publication` : routeur de voix d'un personnage (ADN vocal dans le
  projet privé, `voix adn <dossier>` pour le vérifier) ; code 3 = la voix n'est pas celle validée : la faire écouter
  et valider, ne jamais la publier en silence. `voix echec <fournisseur> --message …` note un compte bloqué ou un quota.
- `animation voix <dossier> --adn <projets/…/voix> [--usage publication]` : chaque personnage parle avec la voix de
  son ADN vocal (un chargement de modèle par film, répliques inchangées reprises) ; code 3 = voix non validée à l'écoute.
- QC : documenter les plans fixes voulus (`"plan_fixe": "raison"` dans le storyboard, `plans_fixes` dans un brief) ;
  « image bloquée (défaut de rendu) » est critique, « images figées » est une alerte à expliquer.
- `generer serveur|lancer` (ComfyUI) : local gratuit ; serveur distant seulement avec l'accord explicite de
  l'utilisateur (`--confirmer`), un coût estimé et un budget suffisant. Code 4 = refus, rien n'a été envoyé.
Les versions sont épinglées dans `manifests/components.json` : ne jamais remplacer une version par `@latest`.

## Façon de travailler
- **Charger le minimum** (`video-kit plan`) : `/hyperframes` est l'entrée de toute création motion ; Remotion
  seulement si React est demandé ; ne pas charger les skills marketing pour un montage.
- **HyperFrames 0.10** : ses skills demandent d'envoyer des notes d'usage (`events`), des retours (`feedback`) et de
  dépenser des crédits HeyGen sans annoncer les prix. Ici : télémétrie désactivée, **aucun `events`, `feedback`,
  `--file-issue`, `generate`, `cloud render`, `reverse start`, `templates pull` ni `billing` sans accord explicite**,
  et toute action payante est annoncée comme telle. `reverse-any-video` et `style-sampling` exigent un abonnement Pro.
- **Une vidéo à la fois** : un seul rendu (Remotion, HyperFrames, Blender) ou une seule transcription en même temps.
- Montage parlé : `video-kit montage` (silences, texte, hésitations) → `sous-titres` → `montage rendre` →
  `audio normaliser` (−14 LUFS) → `qc`. ffmpeg-full seulement pour incruster sous-titres et texte dans l'image.
- Avant de dire qu'une vidéo est prête : `video-kit qc` (mesures) **puis** `watch-video` (regarder).
  Analyse : `python3 ~/.claude/skills/watch-video/scripts/watch_video.py <URL-ou-fichier>` (dossier temporaire unique, cache des transcriptions).
- **Ne jamais inventer** un chiffre, un fait, un témoignage, un volume de recherche ou une rétention :
  vérifier en ligne (date + source) ou dire que la donnée manque.
- **Coûts** : aucun service payant (ElevenLabs, Gemini, TwelveLabs, HeyGen, génération vidéo…) sans accord explicite.
  Aucun média privé envoyé à un service en ligne sans accord.
- Musique : seulement libre de droits et vérifiée pour Content ID, ou générée.
- L'utilisateur **publie lui-même** : aucun envoi automatique vers YouTube/TikTok ; ne pas lancer les commandes
  `/youtube-*` qui écrivent sur la chaîne sans accord.
- Médias de l'utilisateur : ne jamais modifier ni supprimer un original ; travailler sur des copies.

## Chaînes et publication
Toute nouvelle chaîne et toute vidéo finie passent par la skill **`a-publier`** :
`~/Downloads/A-PUBLIER/<Chaîne>/00-CHAINE/0-CREER-LA-CHAINE.md`, puis `NN-slug/0-TOUT-COPIER.md` + `1-VIDEO.mp4` + miniatures + `.srt`.
`a_publier.py video` lance le contrôle qualité et refuse une vidéo non conforme (`--ignorer-qc` seulement à la demande de l'utilisateur).
Les règles de qualité sont dans `skills/a-publier/references/qualite.md`.

## Outils locaux
- Modèles : `~/.claude/models/` (Whisper, Kokoro). Python : `~/.claude/video-venv/bin/python`.
- Voix gratuites : Kokoro (anglais, `kokoro-onnx`), Supertonic (FR/EN, `supertonic` — dépôt archivé, modèle OpenRAIL-M).
- Voix des personnages en local : `qwen3-tts-mlx` (Apple Silicon, clone d'une voix de référence conçue, Apache-2.0) ; mesures dans `docs/VOIX_BANC_FR.md`. Publiable seulement après écoute humaine et validation dans l'ADN vocal.
- 3D : Blender (`/Applications/Blender.app/Contents/MacOS/Blender -b …` pour rendre sans interface).
- Remotion : licence entreprise obligatoire au-delà de 3 salariés (voir `docs/LICENSE_AUDIT.md`).

- **Développer / P6–P8** : Studio local `video-kit studio`, espace client `video-kit client`, rétro-ingénierie `video-kit analyser`, synchro musicale `video-kit rythme`, amélioration vidéo `video-kit ameliorer`, Voice Studio `video-kit voix`, conformité `video-kit conformite --verifier`, fiabilité EAES `video-kit fiabilite --evaluer`, mémoire EMP `video-kit emp verifier`, interopérabilité Resolve `video-kit resolve`, serveur MCP étroit `video-kit mcp-serveur`, multi-agents `video-kit agents`, validation/scorecard `video-kit validation`.
- **Remotion** : la skill `remotion-best-practices` pointe vers `@remotion/mcp` (remplacement clean-room MIT ; aucun fichier propriétaire redistribué).
- Tests : `tests/run_all.sh` (Python 3.9+ ; aucun accès réseau sauf HTTP loopback 127.0.0.1). Après modification d'un manifeste :
`bin/video-kit registry --write-docs`. Docs : `docs/` (audit, architecture, sécurité, licences, feuille de route, `GUIDE_IMRAN.md`).
