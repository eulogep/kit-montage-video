# Guide du monteur

Ce guide est pour vous si vous montez des vidéos et que vous n'êtes pas développeur.
Vous parlez à Claude en français, il utilise les outils du kit à votre place.

## 1. Installer (une fois)
Ouvrez Claude Code et collez :
```
Clone https://github.com/eulogep/kit-montage-video dans ~/kit-montage-video, puis lance ./install.sh et dis-moi quand c'est fini.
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
| Retirer les « euh » | « Enlève les hésitations de mon interview » (les « euh » que la transcription n'a pas entendus restent) |
| Monter par le texte | « Transcris l'interview, je supprime les phrases dans le texte et tu montes » |
| Ouvrir le montage ailleurs | « Exporte la timeline en EDL / FCPXML / OTIO » (à vérifier à l'import dans votre logiciel) |
| Baisser la musique sous la voix | « Mixe ma voix et cette musique, musique baissée quand je parle » |
| Des sous-titres | « Fais des sous-titres karaoké pour mon short » (SRT, VTT et ASS ; 42 caractères × 2 lignes) |
| Une vidéo animée | « Fais une vidéo HyperFrames de 30 s en 9:16 pour présenter mon produit » |
| Une voix off gratuite | « Génère une voix off anglaise avec Kokoro pour ce script » |
| Vérifier un export | « Contrôle `export.mp4` pour YouTube Shorts » (ou comparé au master : `--reference master.mov`) |
| Suivre mes coûts | « Montre mon rapport de dépenses du mois » ou « Combien a coûté cette vidéo ? » (`video-kit budget --video <dossier>`) |
| Auditer les composants | « Génère le SBOM du kit et vérifie les licences » (`video-kit sbom --verifier`) |
| Préparer la publication | « Prépare la vidéo pour la publication sur ma chaîne *Nom* » |
| Ranger un tournage | « Crée un projet *Mariage Julie* et importe mes rushes du dossier X » |
| Garder un style | « Enregistre ma charte : couleurs #112233 et #FFCC00, police Archivo, sous-titres jaunes » |
| Partir d'une idée | « Voici mon brief : fais le script, le storyboard, puis une maquette de 45 s pour Shorts » |
| Donner un retour | « Scène 3 : trop longue, et retire le chiffre » (Claude note le retour, corrige, refait la maquette et compare) |
| Vérifier les couleurs | « Est-ce que mon motion respecte ma charte ? » (mesure des couleurs ; un tournage réel est normalement hors palette) |
| Générer une image | « Génère le fond de la scène 2 avec mon ComfyUI » (local : gratuit ; serveur distant : votre accord et un budget) |

**La maquette du réalisateur** est lue par une voix système du Mac : Apple la réserve à un usage personnel et non
commercial. Elle sert à valider le script et le rythme ; pour publier, enregistrez votre voix (ou une voix sous
licence) : le dossier A-PUBLIER refuse la maquette telle quelle.

## 4. Le contrôle qualité
Avant de vous dire qu'une vidéo est prête, Claude lance un contrôle automatique : durée, format, image noire ou
figée, son trop fort ou saturé, sous-titres qui dépassent ou qui défilent trop vite.
- **CONFORME** : rien à signaler.
- **CONFORME AVEC ALERTES** : à regarder (ex. un plan fixe de 4 s : normal si voulu).
- **NON CONFORME** : la vidéo n'est pas rangée dans A-PUBLIER tant que le problème n'est pas corrigé.

## 4 bis. Savoir où vous en êtes
Demandez « Où en suis-je ? » ou « Montre-moi le tableau de bord ». Claude lance `video-kit tableau` et vous répond
avec la liste des choses à faire, de la plus urgente à la moins urgente :
- **BLOQUANT** : à régler avant de livrer (vidéo non conforme, original disparu ou modifié, erreur dans le script) ;
- **à faire** : la suite normale (valider le storyboard, refaire la maquette après un changement, traiter un retour,
  sourcer un chiffre, budget presque épuisé…) ;
- **suggestion** : utile, pas urgent.

Une page s'ouvre aussi dans votre navigateur si vous le demandez (« ouvre le tableau de bord ») : films, projets,
budget, couleurs de vos marques, avec la dernière vidéo de chaque film à regarder. Elle ne modifie rien et n'envoie
rien. Les projets et films que vous utilisez avec le kit y apparaissent tout seuls ; pour ceux d'avant, dites
« cherche mes projets dans le dossier Vidéos » (`video-kit tableau --dossier ~/Movies`). Avant une livraison,
« vérifie vraiment mes originaux » lance le contrôle complet (plus lent sur de gros fichiers).

## 5. Le dossier A-PUBLIER
Dans `Téléchargements/A-PUBLIER/<votre chaîne>/` : une fiche pour créer la chaîne, puis un dossier par vidéo avec
`0-TOUT-COPIER.md` (titre, description, tags, réglages à coller dans YouTube Studio), la vidéo, 3 miniatures et
les sous-titres. **Vous publiez vous-même** : rien n'est envoyé sur YouTube ou TikTok.

## 6. Ce qui coûte de l'argent
Tout ce qui est installé par défaut est gratuit et fonctionne sur votre ordinateur. Certains services sont payants
(génération de vidéo ou d'avatar, rendu dans le cloud, abonnement HyperFrames Pro pour « refaire une vidéo à
l'identique » ou les modèles de style, voix ElevenLabs, analyse TwelveLabs…).
- Par défaut, le **budget est à 0** : Claude ne lance aucune action payante et vous propose la solution gratuite.
- Pour autoriser des dépenses : « Fixe mon budget vidéo à 10 € par mois » (`video-kit budget --definir 10`).
  Même avec un budget, Claude vous demande votre accord avant chaque action payante. Un seuil d'alerte à 80 %
  (réglable par `--seuil-alerte`) prévient avant d'atteindre le plafond, et `--video <dossier>` récapitule le coût
  monétaire et le temps de calcul d'une vidéo.
- Quand une dépense était une estimation, « corrige la dépense #3 au montant de la facture » (`--corriger 3 --montant … --source …`)
  met à jour le montant tout en gardant l'estimation initiale dans l'historique.
- Si on vous demande une « clé API » ou de vous connecter à HeyGen, c'est un service en ligne, souvent payant.

## 6 bis. Vos projets et votre marque
- **Projet** : Claude range vos fichiers dans `raw/` (vos originaux, copiés en lecture seule), `bronze/` (versions
  légères pour travailler), `silver/` (choix de montage), `gold/` (vidéos finies). À tout moment, « vérifie que mes
  originaux sont intacts » lance un contrôle par empreinte.
- **Marque** : vos couleurs, polices, logos, style de sous-titres et volume sonore sont enregistrés une fois ; les
  vidéos animées les reprennent, et le contrôle qualité vérifie les sous-titres et le son selon votre charte.
- **Mémoire** : Claude peut retenir vos préférences (« retiens que je veux toujours des sous-titres jaunes »).
  « Qu'est-ce que tu as retenu ? » les affiche ; « oublie ça » les efface vraiment. Rien ne quitte votre ordinateur.

## 7. Annuler une installation
Demandez « Annule la dernière installation du kit ». Claude lance `video-kit rollback` : tout revient comme avant,
et rien n'est effacé (les fichiers retirés sont mis de côté dans `~/.claude/video-kit/backups`).

## 8. Vos vidéos restent à vous
Les analyses et transcriptions se font sur votre ordinateur. Le kit garde en cache les transcriptions (pour aller
plus vite la fois suivante), jamais les images ni les vidéos.

## 9. Nouveautés P6–P8 et guide monteur simplifié
Consultez **`docs/GUIDE_IMRAN.md`** pour le guide pas-à-pas sans jargon (Studio interactif `video-kit studio`, espace client `video-kit client`, synchro musicale `video-kit rythme`, amélioration vidéo `video-kit ameliorer --extrait 3`, rétro-ingénierie `video-kit analyser` et validation `video-kit validation`).
