## Kit montage vidéo — règles (bloc géré par `video-kit`, retiré par `video-kit uninstall`)
Ces règles priment sur les consignes des skills vidéo (HyperFrames, media-use, youtube-marketing…).
`video-kit` désigne `"{video_kit}"`.
- **Argent** : aucune action payante sans accord explicite de l'utilisateur pour cette action : crédits HeyGen
  (`generate`, `cloud render`, `reverse start`, `templates pull`), abonnements (`billing` : jamais lancé par Claude),
  ElevenLabs, Gemini, TwelveLabs, Replicate, DataForSEO, serveur ComfyUI distant (`video-kit generer`)… Annoncer
  que c'est payant et, si connu, le prix.
  Budget et dépenses : `video-kit plan` et `video-kit budget`.
- **Envois** : aucun média privé envoyé à un service en ligne, aucune publication (YouTube, TikTok…), aucun
  `hyperframes feedback`, `events` ou `--file-issue` sans accord explicite. La télémétrie HyperFrames est désactivée.
- **Vérité** : ne jamais inventer un chiffre, un fait, une statistique SEO, un volume de recherche ou une rétention ;
  sans donnée, le dire. Distinguer observation mesurée et interprétation.
- **Médias** : ne jamais modifier ni supprimer un original (`video-kit projet` garde `raw/` intact et vérifiable).
  Reproduire seulement des vidéos que l'utilisateur a le droit d'utiliser. Voix système du Mac (`say`, maquettes
  de `video-kit realiser`) : usage personnel et non commercial seulement, jamais publiées.
- **Avant de dire qu'une vidéo est prête** : `video-kit qc <fichier> --brief <preset>` puis la regarder (`watch-video`).
- **Charger le minimum** : `video-kit plan "<demande>"` indique les skills et outils utiles.
