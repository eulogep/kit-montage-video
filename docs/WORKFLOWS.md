# Workflows

Chaque workflow indique les skills à charger (et seulement celles-là), les outils et la vérification finale.
Pour une demande quelconque : `bin/video-kit plan "<demande>"` donne la même chose, calculée sur la machine.

## 0. Démarrer un projet
```bash
bin/video-kit projet creer ~/Videos/interview --fps 30 --marque "Ma marque"
bin/video-kit projet importer ~/Videos/interview ~/Desktop/rush1.mov ~/Desktop/rush2.mov
bin/video-kit projet preparer ~/Videos/interview     # proxys 540p + audio 16 kHz dans bronze/
bin/video-kit projet verifier ~/Videos/interview     # originaux intacts ?
```
Travailler sur `bronze/` ; écrire les décisions dans `silver/` ; exporter dans `gold/`.

## 1. Analyser une vidéo (la sienne ou une référence autorisée)
Skill : `watch-video`. Outils : yt-dlp (si URL), ffmpeg, whisper-cli.
```bash
python3 ~/.claude/skills/watch-video/scripts/watch_video.py "<URL-ou-fichier>" --langue fr
```
Livrable : transcription corrigée, découpage plan par plan, mesures (coupes/min, plan moyen), interprétations
marquées comme telles, recette réutilisable. Jamais de chiffre de rétention sans statistiques de la plateforme.

## 2. Monter une vidéo parlée (silences → hésitations → sous-titres → son)
Tout est local et non destructif : les décisions vont dans `silver/`, les rendus dans `gold/`, l'original reste intact.
```bash
P=~/Videos/interview
bin/video-kit projet creer $P && bin/video-kit projet importer $P ~/Desktop/interview.mp4      # → m001
bin/video-kit montage silences m001 --projet $P               # timeline + .otio/.edl/.fcpxml dans silver/
bin/video-kit montage texte m001 --projet $P                  # transcription mot à mot → silver/m001-interview.texte.txt
#   supprimer des phrases dans ce .txt, puis :
bin/video-kit montage texte m001 --projet $P --texte $P/silver/m001-interview.texte.txt --hesitations
bin/video-kit sous-titres --timeline $P/silver/m001-interview.texte.timeline.json --projet $P --preset shorts --karaoke
bin/video-kit montage rendre $P/silver/m001-interview.texte.timeline.json --projet $P
bin/video-kit audio normaliser $P/gold/m001-interview.texte.mp4 $P/gold/final.mp4      # −14 LUFS, 2 passes
bin/video-kit qc $P/gold/final.mp4 --brief shorts --srt $P/silver/m001-interview.texte.sous-titres.srt
bin/video-kit projet verifier $P                              # preuve que l'original est intact
```
Autres outils audio : `audio debruiter <src> <dst> --profil 2.0:3.5` (passage de bruit seul ; gain modeste, à
écouter) · `audio ducking voix.wav musique.mp3 mix.wav`. Incruster les sous-titres `.ass` dans l'image demande
ffmpeg-full (non testé sur la machine de développement). Ouvrir le montage dans un logiciel de montage :
`.otio`, `.edl` ou `.fcpxml` de `silver/` (relus par OpenTimelineIO ; import dans chaque logiciel à vérifier).

## 3. Motion design
Skill d'entrée : `/hyperframes` (contrat, boucle de travail, références par type de vidéo) + `hyperframes-cli`.
Avant de créer un effet à la main, chercher un bloc existant (`hyperframes-registry`, ~450 blocs). Médias
(musique, SFX, logo, voix) : `media-use`, voie gratuite locale d'abord.
Remotion seulement si une composition React est explicitement demandée (`remotion-best-practices`).
Marque : `bin/video-kit marque appliquer "Ma marque" --projet <dossier>` écrit `design.md`, lu par HyperFrames.
Vérification : rendu → `video-kit qc --brief <brief.json> --marque "Ma marque"` → `watch-video` pour regarder.
Interdit sans accord : `cloud render`, `generate`, `feedback`, `events` (voir CLAUDE.md).

## 4. Livrer
Skill : `a-publier`. `a_publier.py video "<Chaîne>" "<Titre>" --video rendu.mp4 --miniatures a.png b.png c.png --srt st.srt`
lance le contrôle qualité ; une vidéo non conforme n'est pas rangée. Remplir ensuite `0-TOUT-COPIER.md`
sans inventer (faits vérifiés, date et source).

## 5. Marketing YouTube
Skill : `youtube-marketing` (`/youtube-*`), généralisée en P3 : ses « Règles du kit vidéo » en tête de `SKILL.md`
priment sur le reste. Profil de chaîne lu dans la marque ou la mémoire, jamais codé en dur. Sans connecteur autorisé
(MCP youtube-analytics, DataForSEO — non fournis par le kit) : aucune statistique, titres et tags marqués
« hypothèses sans volume mesuré ». DataForSEO est payant (budget). Écritures (`update_video_seo`, `batch-seo`,
`pin-comment`, WordPress) : avant/après montré, confirmation explicite élément par élément ; sinon texte à copier.

## 5 bis. Réaliser une vidéo à partir d'un brief (animatique)
1. `video-kit realiser creer ~/Videos/film --titre "…" --format shorts --marque "Ma marque" --duree 45`
2. Claude écrit `script.json` (scènes : `narration`, `visuel` couleur|image|video|generation|motion, `texte_ecran`,
   `duree_s`, `sources`, `audio` pour une voix enregistrée) **sans inventer** : tout chiffre porte sa source.
3. `video-kit realiser verifier ~/Videos/film` → corriger les erreurs ; lire les alertes (chiffres sans source,
   débit, mots interdits, durée).
4. `video-kit realiser storyboard ~/Videos/film` → faire valider `storyboard.html` par l'utilisateur.
5. Visuels générés (facultatif) : `video-kit realiser generer ~/Videos/film --workflow wf-api.json` (ComfyUI local ;
   distant : `--serveur https://… --confirmer --cout-estime …` après accord et avec budget).
6. `video-kit realiser rendre ~/Videos/film` → `rendus/vNNN/film.mp4` + sous-titres + exports + qc ; puis watch-video.
7. Retours : `video-kit realiser retour ~/Videos/film --scene s3 --note "…"` ; corriger `script.json` ; rendre ;
   `video-kit realiser comparer ~/Videos/film` ; l'utilisateur clôt (`--clore ID`).
La voix `say` est une **maquette** (licence macOS : usage personnel, non commercial) : a-publier la refuse. Pour
publier, remplacer la narration par une voix enregistrée (`audio` dans chaque scène) ou sous licence.
Texte à l'écran et animations : en motion (HyperFrames, §3), puis la scène passe en `visuel: motion`.

## 6. Contrôler une machine, les coûts et les composants
```bash
bin/video-kit tableau                                          # où en est-on : actions, films, projets, budget (code 1 = bloquant)
bin/video-kit tableau --dossier ~/Movies --ouvrir              # retrouver les projets existants, ouvrir la page
bin/video-kit tableau --integrite                              # originaux vérifiés par SHA-256 (avant livraison)
bin/video-kit doctor                                           # diagnostic complet (+ --integrite)
bin/video-kit benchmark --repetitions 5 --warmup               # mesures répétées + VMAF/SSIM/PSNR
bin/video-kit benchmark --comparer avant.json apres.json       # détection de régressions
bin/video-kit qc export.mp4 --brief youtube --reference master.mov --vmaf-min 85
bin/video-kit budget --rapport                                 # supervision par fournisseur et projet
bin/video-kit budget --video ~/Videos/film                     # coût par vidéo + temps de calcul local
bin/video-kit budget --corriger 1 --montant 1.10 --source "facture #42"
bin/video-kit sbom --verifier --provenance --sortie sbom.cdx.json
```

## 7. Quand une commande échoue
```bash
bin/video-kit memoire erreur --commande "<commande>" --message "<1re ligne de l'erreur>"
```
Code 3 = cette erreur s'est déjà produite : ne pas réessayer à l'identique ; appliquer la solution connue si elle
est affichée, sinon changer d'approche ou demander. Une fois résolue :
`bin/video-kit memoire solution <signature> --contenu "<ce qui a marché>" --source "<mesure/utilisateur>"`.

## 8. Workflows créatifs et studio (P6–P8)
```bash
bin/video-kit analyser ref.mp4 --recette recipe.json --reconstruire storyboard --dossier ./storyboard
bin/video-kit rythme monter musique.mp3 --clips p1.mp4 p2.mp4 --style energique --sortie ./silver/clip
bin/video-kit ameliorer restaurer rush.mp4 --sortie ./silver/rush_propre.mp4 --extrait 3
bin/video-kit studio --dossier ~/Videos/MonProjet
bin/video-kit client livrer ~/Videos/MonProjet --version v001
```
Voir `docs/P6_PRODUCTION_READINESS.md`, `docs/P7_CREATIVE_INTELLIGENCE.md` et `docs/P8_PROFESSIONAL_STUDIO.md`.
