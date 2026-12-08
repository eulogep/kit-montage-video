# Guide du monteur

Ce guide est pour vous si vous montez des vidéos et que vous n'êtes pas développeur.
Vous parlez à Claude en français, il utilise les outils du kit à votre place.

## 1. Installer (une fois)
Ouvrez Claude Code et collez :
```
Clone https://github.com/imraninho366/kit-montage-video dans ~/kit-montage-video, puis lance ./install.sh et dis-moi quand c'est fini.
```
- Le Mac demande parfois votre mot de passe (pour Homebrew, l'installateur d'outils). C'est normal.
- À la fin, le kit affiche un **bilan** : « installation terminée et vérifiée », ou la liste de ce qui manque.
- Vous pouvez relancer l'installation sans risque : elle ne refait que ce qui manque.

## 2. Vérifier que tout marche
Demandez à Claude : « Lance le diagnostic du kit ». Il exécute `video-kit doctor` et vous dit ce qui va et ce qui
manque, avec la commande pour corriger.

## 3. Ce que vous pouvez demander
| Vous voulez… | Dites par exemple |
|---|---|
| Faire analyser une vidéo | « Regarde cette vidéo et dis-moi ce qui cloche dans le montage : <lien ou fichier> » |
| Couper les silences | « Coupe les silences de `interview.mp4` » |
| Des sous-titres | « Ajoute des sous-titres style TikTok à `video.mp4` » |
| Une vidéo animée | « Fais une vidéo HyperFrames de 30 s en 9:16 pour présenter mon produit » |
| Une voix off gratuite | « Génère une voix off anglaise avec Kokoro pour ce script » |
| Vérifier un export | « Contrôle `export.mp4` pour YouTube Shorts » |
| Préparer la publication | « Prépare la vidéo pour la publication sur ma chaîne *Nom* » |

## 4. Le contrôle qualité
Avant de vous dire qu'une vidéo est prête, Claude lance un contrôle automatique : durée, format, image noire ou
figée, son trop fort ou saturé, sous-titres qui dépassent ou qui défilent trop vite.
- **CONFORME** : rien à signaler.
- **CONFORME AVEC ALERTES** : à regarder (ex. un plan fixe de 4 s : normal si voulu).
- **NON CONFORME** : la vidéo n'est pas rangée dans A-PUBLIER tant que le problème n'est pas corrigé.

## 5. Le dossier A-PUBLIER
Dans `Téléchargements/A-PUBLIER/<votre chaîne>/` : une fiche pour créer la chaîne, puis un dossier par vidéo avec
`0-TOUT-COPIER.md` (titre, description, tags, réglages à coller dans YouTube Studio), la vidéo, 3 miniatures et
les sous-titres. **Vous publiez vous-même** : rien n'est envoyé sur YouTube ou TikTok.

## 6. Ce qui coûte de l'argent
Tout ce qui est installé par défaut est gratuit et fonctionne sur votre ordinateur. Certains services sont payants
(génération de vidéo ou de voix en ligne, analyse vidéo TwelveLabs…) : Claude doit vous demander votre accord avant
de les utiliser. Si on vous demande une « clé API », c'est un service en ligne, souvent payant.

## 7. Annuler une installation
Demandez « Annule la dernière installation du kit ». Claude lance `video-kit rollback` : tout revient comme avant,
et rien n'est effacé (les fichiers retirés sont mis de côté dans `~/.claude/video-kit/backups`).

## 8. Vos vidéos restent à vous
Les analyses et transcriptions se font sur votre ordinateur. Le kit garde en cache les transcriptions (pour aller
plus vite la fois suivante), jamais les images ni les vidéos.
