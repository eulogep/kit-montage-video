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

## 2. Monter une vidéo parlée (voix → silences → sous-titres)
Outils : ffmpeg(-full), auto-editor (venv), whisper-cli.
```bash
ffmpeg -i voix.wav -af loudnorm=I=-14:TP=-1.5:LRA=11 voix-14.wav
~/.claude/video-venv/bin/auto-editor voix-14.wav --margin 0.2s -o voix-coupee.wav
whisper-cli -m ~/.claude/models/ggml-large-v3-turbo-q5_0.bin -f voix-coupee.wav -l fr -osrt -of sous-titres
```
Vérification : `bin/video-kit qc export.mp4 --brief youtube --srt sous-titres.srt`.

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
Skill : `youtube-marketing` (`/youtube-*`). Limites actuelles : profil WordPress/POSIMYTH codé en dur, données
live attendues mais non fournies par le kit. Ne jamais inventer de volume de recherche ou de statistique ; ne pas
utiliser les commandes qui écrivent sur YouTube (`/youtube-batch-seo`, `/youtube-pin-comment`) sans accord explicite.

## 6. Contrôler une machine
`bin/video-kit doctor` · `bin/video-kit status` · `bin/video-kit benchmark`.

## 7. Quand une commande échoue
```bash
bin/video-kit memoire erreur --commande "<commande>" --message "<1re ligne de l'erreur>"
```
Code 3 = cette erreur s'est déjà produite : ne pas réessayer à l'identique ; appliquer la solution connue si elle
est affichée, sinon changer d'approche ou demander. Une fois résolue :
`bin/video-kit memoire solution <signature> --contenu "<ce qui a marché>" --source "<mesure/utilisateur>"`.
