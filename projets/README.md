# projets/ — les chaînes et productions qui utilisent le kit

Chaque sous-dossier est une chaîne ou une production réelle qui s'appuie sur les outils du kit
(`video-kit animation`, `voix`, `qc`, `tableau`, `a-publier`…).

**Rien ici n'est versionné** (voir `.gitignore`) : médias, marques, personnages, notes commerciales et voix
restent sur la machine de l'utilisateur. Seul ce fichier est publié. Publier un projet demande son accord explicite.

Organisation conseillée pour une chaîne d'animation :

```
projets/<chaine>/
├── studio/            Studio web local de la chaîne (index.html, personnages dessinés en code)
├── skill/             source de la skill Claude de la chaîne (installée dans ~/.claude/skills)
├── <dossier-origine>/ documents d'origine (copie ; l'original n'est jamais modifié)
└── videos/<slug>/     un projet `video-kit animation` par vidéo
    ├── animation.json, storyboard.json, script.md, chapters.txt
    ├── voix/          une réplique par scène (scene-NN.wav)
    ├── silver/        projet Studio, voix off assemblée, aperçus
    └── gold/          vidéo finale + .provenance.json
```

Démarrer une vidéo : `bin/video-kit animation creer projets/<chaine>/videos/<slug> --nom "…" --studio projets/<chaine>/studio`.
