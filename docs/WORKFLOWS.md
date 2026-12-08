# Workflows

Chaque workflow indique les skills à charger (et seulement celles-là), les outils et la vérification finale.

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
Skill d'entrée : `/hyperframes` (elle charge elle-même core/animation/keyframes/registry selon le besoin).
Remotion seulement si une composition React est explicitement demandée (`remotion-best-practices`).
Avant de créer un effet à la main, chercher un bloc existant (`hyperframes-registry`).
Vérification : rendu → `video-kit qc` avec le brief (résolution, fps, durée) → `watch-video` pour regarder.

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
