# Guide d'utilisation pour Imran — Video Agent OS Studio

Ce guide s'adresse à un monteur vidéo sans connaissances techniques avancées. Il décrit **uniquement** ce qui fonctionne dès aujourd'hui et précise honnêtement ce qui reste à brancher ou tester selon votre ordinateur.

---

## 1. Installer le kit et vérifier votre poste

1. Ouvrez le terminal et lancez l'installation depuis le dossier du kit (`./install.sh` sur Mac/Linux ou `./install.ps1` sur Windows).
2. Vérifiez votre ordinateur avec le diagnostic :
   ```bash
   video-kit doctor
   ```
   Il vérifie FFmpeg, Python, vos profils et ce qui est réellement utilisable sur votre machine. **Règle absolue : le budget payant est à 0 € par défaut — aucune dépense ni envoi externe ne se fait sans votre accord explicite.**

## 2. Ouvrir le Studio visuel ou le tableau de bord

- **Studio interactif local** (lancement sur votre machine uniquement, bouton « Couper les silences », lecteur vidéo, commentaires horodatés) :
  ```bash
  video-kit studio
  ```
- **Vue d'ensemble lecture seule** (sans serveur, page HTML simple) :
  ```bash
  video-kit tableau
  ```

## 3. Créer un projet et importer vos vidéos sans risque

```bash
video-kit projet creer ~/Videos/MonClient --nom "Campagne Noël"
video-kit projet importer ~/Videos/MonClient rush1.mp4 rush2.mp4
```
Vos fichiers d'origine vont dans `raw/` avec une empreinte SHA-256 : le kit **ne modifie jamais vos originaux** (`video-kit projet verifier ~/Videos/MonClient` le contrôle à tout moment).

## 4. Monter automatiquement et corriger

- **Retirer les silences** :
  ```bash
  video-kit montage silences m001 --projet ~/Videos/MonClient --rendre
  ```
- **Monter par le texte / retirer les « euh »** (nécessite un modèle `whisper.cpp` installé localement) :
  ```bash
  video-kit montage texte m001 --hesitations --projet ~/Videos/MonClient --rendre
  ```
- **Exemples de demandes en langage naturel** à taper à Claude Code / Codex / OpenCode ou dans le Studio :
  - *« Coupe les silences de ma vidéo dans mon projet sans toucher à l'original »*
  - *« Nettoie le son et normalise pour YouTube »*
  - *« Prépare des sous-titres français pour mon montage »*
  - *« Vérifie si ce fichier est prêt pour YouTube »*

## 5. Sous-titres et nettoyage audio

- **Sous-titres SRT / VTT / ASS** :
  ```bash
  video-kit sous-titres mon-montage.mp4 --preset shorts --langue fr
  ```
- **Normaliser le son (-14 LUFS) et débruiter** :
  ```bash
  video-kit audio normaliser source.mp4 propre.mp4
  video-kit audio debruiter source.mp4 sans-bruit.mp4
  video-kit audio ducking voix.wav musique.mp3 mix.m4a
  ```

## 6. Analyser une vidéo de référence, synchroniser une musique et améliorer l'image

- **Analyser une vidéo de référence** (pour comprendre son rythme et créer une nouvelle version originale avec vos propres plans) :
  ```bash
  video-kit analyser reference.mp4 --recette recette.json --reconstruire storyboard --dossier ./mon-storyboard
  ```
- **Synchroniser un montage sur une musique** (7 styles : `energique`, `cinematique`, `publicitaire`, `sportif`, `clip_musical`, `documentaire`, `calme`) :
  ```bash
  video-kit rythme analyser musique.mp3
  video-kit rythme monter musique.mp3 --clips plan1.mp4 plan2.mp4 --style energique --sortie ./silver/montage
  ```
- **Améliorer une vidéo** (toujours tester d'abord sur un court extrait `--extrait 3` avant de lancer toute la vidéo) :
  ```bash
  video-kit ameliorer analyser rush.mp4
  video-kit ameliorer restaurer rush.mp4 --sortie ./silver/rush_propre.mp4 --extrait 3
  video-kit ameliorer upscale rush.mp4 --sortie ./gold/rush_hd.mp4 --extrait 3
  ```

## 7. Voix IA publiables FR/EN

La voix macOS `say` sert uniquement de maquette (elle est refusée automatiquement à la livraison commerciale). Pour vérifier les moteurs autorisés :
```bash
video-kit voix fournisseurs
```
Lorsque les moteurs locaux publiables (`kokoro-onnx` ou `piper` avec leurs poids installés) ou vos propres voix enregistrées sont présents, utilisez `video-kit voix synthetiser ...`.

## 8. Gérer vos clients, retours, droits et livraisons

```bash
video-kit client creer acme --nom "Atelier Acme"
video-kit client attacher ~/Videos/MonClient --client acme --objectif "Film 60s"
video-kit client droits ~/Videos/MonClient --media m001 --licence "Client propriétaire" --commercial
video-kit client version ~/Videos/MonClient --fichier ~/Videos/MonClient/gold/v1.mp4
video-kit client commenter ~/Videos/MonClient --version v001 --auteur "Client" --temps 12.5 --texte "Baisser la musique"
video-kit client resoudre ~/Videos/MonClient --commentaire c001 --validateur Imran
video-kit client approuver ~/Videos/MonClient --version v001 --validateur Imran --commercial
video-kit client livrer ~/Videos/MonClient --version v001
```
**Important** : tant qu'un commentaire est ouvert ou « à vérifier », ou qu'un média n'a pas de droits commerciaux validés, la livraison commerciale est bloquée par sécurité.

## 9. Exporter vers DaVinci Resolve, vérifier les droits et reprendre un projet

- **Export Resolve** : tout montage `video-kit montage` génère `.otio`, `.edl` et `.fcpxml` dans `silver/`. Générer un script d'import Resolve :
  ```bash
  video-kit resolve script-import ./silver/montage.otio --sortie import_resolve.py
  ```
  *Limite honnête actuelle* : la conformité syntaxique est testée automatiquement, mais l'import direct dans le logiciel DaVinci Resolve installé sur votre poste reste à tester avec vous.
- **Vérifier les droits des composants et médias** : `video-kit conformite --verifier` et `video-kit qc sortie.mp4 --brief youtube --commercial`.
- **Reprendre un projet ou mémoriser vos préférences** :
  ```bash
  video-kit emp verifier
  video-kit validation preferences lister
  ```
  Vos préférences enregistrées restent modifiables ou supprimables à tout moment (`modifier`, `desactiver`, `supprimer`).

## 10. En cas d'erreur

1. Lancez `video-kit doctor` pour repérer un outil manquant.
2. Si une installation s'est mal passée : `video-kit rollback` revient exactement à l'état précédent.
3. Si une action est refusée avec `ESCALATE` ou `DECLINE`, c'est volontaire pour protéger votre budget (0 €), vos originaux ou la confidentialité de vos rushs.
