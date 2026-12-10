# P10 : Visual Storytelling Intelligence

Statut, au 2026-12-10 :
- **livré** : outil de diagnostic (Visual Critic) et runtime de scène déterministe ;
- **en attente** : validation artistique humaine du choix de direction ;
- **pas commencé** : moteur de scènes généralisé.

Pour : les mainteneurs du kit et tout agent qui reprend P10. Le pilote est un projet privé : ce document n'en donne
que des mesures agrégées.

## Problème
Une vidéo animée peut être techniquement conforme (format, sonie, voix calée, aucune image bloquée) et pourtant
*raconter mal* : les personnages parlent, mais rien de ce qu'ils disent n'est montré. Le QC de P0–P9 ne mesure pas
cela.

## Baseline mesurée (film pilote privé de 48 scènes, 247 s, rendu P10.0)
- Compositions et décor : 28 compositions distinctes, 8 fonds unis.
- Accessoires, intentions visuelles et caméra : aucun.
- Scènes « parole seule » : 79 %.
- Événement visuel : aucun en 247 s.
- Faits énoncés sans être montrés (années, nombres, études) : 10.
- Images rendues : 12 scènes visuellement quasi identiques à la précédente.

## Cause racine
1. **Pas de couche d'intention visuelle** : le storyboard va de la réplique aux personnages puis à l'animation.
   Aucune étape ne demande « que doit-on voir pendant cette phrase ? ».
2. **Vocabulaire du moteur trop pauvre** : un seul accessoire animé, des fonds unis, pas de caméra, pas de décor.
3. **Rendu non déterministe** : le Studio enregistre en temps réel (MediaRecorder). Deux rendus ne sont pas
   identiques, et une image précise ne peut pas être reproduite pour la juger.

## Ce qui est livré

### `video-kit animation critique <dossier> [--video v.mp4] [--json]` : Visual Critic
Signaux **objectifs à examiner, jamais des défauts automatiques ni un score artistique** :
- compositions distinctes, suites de ≥ 3 scènes à composition identique, fonds distincts ;
- scènes « parole seule » : sans accessoire, titre, bulle, `visual` ni `plan_fixe` ;
- répliques porteuses d'un fait (année, nombre, %, « study », « étude »…) sans représentation visuelle ;
- plus longue durée sans événement visuel ;
- sur la vidéo rendue :
  - image du milieu de chaque scène, comparée à la précédente (miniature 32×18, seuil 6,0 sur 255) ;
  - planche de toutes les scènes (`bronze/critique/planche-scenes.png`).

Module : `tools/video_kit/visual_critic.py`. Un plan minimaliste voulu se déclare et n'est plus signalé :
`"plan_fixe": "raison"` ou `"visual": {"intention": "…"}`.

### Champs optionnels du storyboard (rétrocompatibles)
- `visual` : ce que le spectateur doit voir et pourquoi. Il est lu par le critique ; le Studio l'ignore.
- `camera` : mouvement voulu. Il est lu par le critique et **n'est pas encore rendu par le Studio**.

Un storyboard sans ces champs se construit et se rend exactement comme avant.

### Runtime de scène déterministe
Fichiers : `tools/video_kit/scene_runtime/runtime.js` et `tools/video_kit/scene_render.py`.

Principe : `image(t) = f(t, paramètres, assets, graine)`.
- Chaque image est rendue par `VK.renderAt(i / fps)` : aucune horloge, aucune capture en temps réel.
- Deux rendus du même instant donnent les mêmes pixels (`scene_render.py check`).
- API de scène : courbes d'animation, interpolation, images clés, caméra (point visé et zoom), aléatoire à graine,
  texte, sous-titre en zone sûre, étoiles et cadres arrondis.
- **Événements calés sur les mots** : `at('01', 'five')` donne le début réplique + début du mot (horodatage des mots
  par Whisper). Un mot introuvable **fait échouer le rendu** : jamais de désynchronisation silencieuse.
- **Bouches** : une enveloppe RMS par piste est précalculée en Python (1 valeur par image, seuil de silence, lissage).
  La synchronisation reste fondée sur le volume ; il n'y a pas de visèmes.
- **Isolation** : le réseau est bloqué. Seuls les fichiers déclarés (runtime, modules, scène) et `data:` sont lus.
- **Provenance** (`<sortie>.provenance.json`) :
  - empreintes de la scène, du runtime, des modules et des pistes audio ;
  - événements relevés ;
  - empreinte d'une image par seconde ;
  - temps de rendu ;
  - empreinte de la sortie.
- Modules de personnages : n'importe quel script de dessin déterministe peut être chargé avec `--module`, par
  exemple les personnages d'un Studio de chaîne, réutilisés tels quels.

```
scene_render.py video  <scene.js> <sortie.mp4> [--module m.js …]
scene_render.py images <scene.js> <dossier> --instants 1.0,4.5 [--module …]
scene_render.py check  <scene.js> --instants 2.0 [--module …]
```
Il faut un Python avec playwright (`animation.render_python()`) et ffmpeg. Le kit lui-même n'en dépend pas.

## Prototype de comparaison (pilote privé, même moment de 11,8 s, même voix)
Trois directions artistiques originales ont été rendues avec le runtime et comparées à la V1 :
- A, monde mental ;
- B, infographie dessinée ;
- C, théâtre de lumière.

| | V1 | A | B | C |
|---|---|---|---|---|
| Événements visuels calés sur les mots | 0 | 5 | 5 | 6 |
| Différence moyenne entre images espacées de 0,5 s (0–255) | 0,29 | 11,61 | 1,66 | 5,66 |
| Intervalles quasi statiques sur 21 | 20 | 4 | 8 | 5 |
| Temps de rendu de 11,8 s de vidéo (Mac M1) | non mesuré | 12,5 s | 9,8 s | 16,2 s |

Ces chiffres mesurent l'**activité visuelle, pas la qualité**. Le choix de direction relève d'une **validation
humaine** (en attente).

## Méthode d'étude des références
Les principes viennent de chaînes éducatives animées connues. Méthode :
- noter le procédé (métaphore filée, objet qui incarne l'idée, chiffre rendu physique, caméra qui guide l'œil) ;
- ne jamais copier un personnage, un décor, une palette ou un plan ;
- ne rien télécharger.

Cette étude reste **partielle** : aucune analyse image par image n'a été faite.

## Rust : décision (REA-014)
Mesures, par image de 1080p dans le runtime (Mac M1, scène A) :

| Étape | Coût |
|---|---|
| Dessin canvas | 2,0 ms |
| Dessin + encodage PNG + transfert base64 (dans Chrome) | 28,1 ms |
| Encodage x264 | 8,5 ms, en flux parallèle |
| Enveloppe audio en Python | 41 ms pour 9,2 s d'audio, par piste et une seule fois |

Ailleurs, le temps va au modèle vocal (MLX, 505,7 s pour 48 répliques), à Chrome et à ffmpeg (QC : 34,5 s pour
247 s). **Aucun goulot n'est dans le code Python remplaçable par Rust** : Rust est différé, sans prototype.

Piste d'optimisation sans Rust, à mesurer avant d'adopter :
- lire les pixels bruts plutôt que de passer par du PNG en base64 ;
- ou lancer plusieurs onglets en parallèle.

## Suite (dans l'ordre, chaque étape avec rendu réel et benchmark avant/après)
1. **Choix humain** de la direction (ou d'un hybride).
2. Prototype vertical sur 3 séquences : mise en situation, expérience, métaphore.
3. Bibliothèque de scènes réutilisables : figures récurrentes, transitions, accessoires.
4. Production de la V2 complète, rendue **à côté** de la V1, jamais par-dessus.
5. Généralisation à un second film.
6. Intégration au Studio et à `animation rendre`.
7. Industrialisation.

Fusion dans `main` seulement après validation artistique humaine.
