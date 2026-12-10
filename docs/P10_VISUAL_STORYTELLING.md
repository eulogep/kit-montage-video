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

## Adaptive Visual Director (P10, suite)
`tools/video_kit/visual_director.py` ; commande `video-kit animation diriger <dossier> [--grammaire g.json] [--json]`
→ `silver/plan-visuel.json` (`video-kit-visual-plan/1`). Il ne dessine rien : il décide et **justifie**.

- **Analyse** de chaque réplique : situation concrète, contenu scientifique (étude, nombres), mécanisme, révélation,
  dialogue, interjection, abstraction, rôle narratif (ouverture, preuve, révélation, réaction, conclusion), durée.
- **Familles** (grammaire JSON remplaçable par projet ; celle par défaut ne nomme aucun sujet ni chaîne) :
  théâtre narratif (situations, interactions, humour), carnet scientifique (expériences, chiffres, démonstrations),
  immersion cognitive (mécanismes, révélations). Parts indicatives 45/30/25 % **jamais forcées**.
- **Choix de la suite** par programmation dynamique : changer de famille coûte (`cout_bascule`), sauf à un
  changement de section ; une réplique de réaction ou un échange entre les mêmes personnages garde la famille
  → pas de ping-pong de styles.
- **Pour chaque scène** : plan (large, moyen, gros plan, insert, champ-contrechamp) et mouvement avec son
  intention ; transition d'entrée et sa raison (plongée, retour d'échelle, lumière-en-page, encre-vers-ombre,
  page-devient-scène, objet-vers-croquis, coupe) ; grandes transitions espacées d'au moins 8 s, priorité aux
  ouvertures de section, sinon « raccord » motivé ; personnages : **qui parle** (table `locuteurs` de la grammaire,
  nom du personnage, correspondance du Studio) et **qui écoute, bouche fermée**, avec son jeu et son regard ;
  ancres visuelles (mots à montrer) ; sons ; recettes créatives compatibles ; moteur.
- Déterministe : même storyboard et mêmes durées → même plan.

## Caméra, jeu et transitions du runtime
- Caméra : `shot(type, cible)` (très large → très gros plan), `camPath(t, [...])` (zoom interpolé en log, cadrage
  borné à l'image), `parallax(...)`. Un mouvement n'est écrit que s'il a une intention (lire avec le personnage,
  révéler, isoler une réaction).
- Jeu des personnages **sans changer leur identité** : le module de dessin du Studio est réutilisé tel quel ;
  le runtime ajoute anticipation, pulsation, regard, inclinaison (`antic`, `pulse`, `gaze`, `act`). La bouche ne bouge
  que si le personnage dit sa propre réplique.
- Plans enchaînés (`shots`) avec transitions rendues image par image (`VK.transitions`), sous-titres découpés aux
  ponctuations (`caption`), indices sonores calés sur l'image (`cue`).

## Sons procéduraux et mixage
`tools/video_kit/sfx.py` : bruitages (pop, tic, crayon, coup sourd, souffles, page, accord, montée) et lit musical
par humeur, **synthétisés** (bibliothèque standard, aucun échantillon tiers, mêmes octets à chaque fois).
`scene_render.py video … --sons <bibliothèque>` mixe voix + musique (ducking par compression latérale) + bruitages
aux instants déclarés par la scène. C'est une **maquette sonore** honnête (rythme, accents, silences voulus) ;
une musique composée ou une banque libre vérifiée peut la remplacer.

## Rendu parallèle
`--workers N` : N navigateurs se partagent les images (i ≡ k mod N), un seul encodeur les écrit dans l'ordre.
La vidéo est **identique** quel que soit N (même empreinte de sortie). Scène de 354 images (M1) : 1 navigateur PNG
12,85 s ; 3 navigateurs PNG 8,46 s ; 4 navigateurs 9,0 s (pas mieux) ; 3 navigateurs JPEG 6,94 s (PSNR 47,2 dB
contre PNG). Défaut conservé : PNG (sans perte).

## Visual Critic avancé
`visual_critic.advanced(plan, provenance, mots, pistes, vidéo)` : **mesures objectives** séparées de la grille
**artistique** (10 critères : pertinence image/dialogue, métaphore, fidélité scientifique, lisibilité, composition,
cohérence, répétition, transitions, narration, charge cognitive), toujours remplie par un humain (`note: null`
par défaut, jamais devinée). Mesures : ancres du dialogue montrées à ±0,8 s, densité et pic d'événements, son
synchrone (±0,15 s), transitions, profil de mouvement (une passe ffmpeg).

## Extrait hybride (pilote privé, répliques 1–12, 59,5 s, mêmes voix de maquette)
| | V1 (Studio) | V2 (Director + runtime) |
|---|---|---|
| Événements visuels déclarés | 0 | 40 |
| Mots-clés du dialogue montrés (±0,8 s) | 0/41 | 35/41 |
| Événements avec son synchrone | — | 29/40 |
| Transitions | 0 | 4 |
| Différence moyenne entre images à 0,5 s (0–255) | 2,38 | 10,12 |
| Intervalles de 0,5 s quasi statiques | 101/118 | 28/118 |

Limite de la comparaison : la V1 ne déclare aucun événement (elle vient du Studio) ; seules les mesures de
mouvement sont strictement comparables. **Ces chiffres mesurent l'activité et le calage, pas la qualité** :
validation artistique humaine en attente.

## Généralisation (deux autres sujets, même code, aucune règle propre au sujet)
| Sujet (4 répliques) | Familles choisies | Ancres montrées | Événements | Durée | Rendu (3 navigateurs) | QC |
|---|---|---|---|---|---|---|
| Dissonance cognitive | théâtre → immersion (plongée) → carnet | 8/8 | 30 | 24,0 s | 17,7 s | conforme |
| Cécité attentionnelle | théâtre → carnet (objet-vers-croquis) → immersion | 5/5 | 15 | 16,2 s | 12,9 s | conforme |

Le Director, le runtime, les sons et le critique sont ceux du premier film ; seules les scènes sont écrites pour
chaque sujet. Faits sourcés (Festinger & Carlsmith 1959 ; Simons & Chabris 1999), aucune valeur inventée
(barres relatives, « about half » sans pourcentage).

## Lip sync : audit (rien d'intégré)
| Outil | Licence | Coût d'installation | Apport |
|---|---|---|---|
| Rhubarb Lip Sync 1.14 | MIT | binaire 87 Mo, hors ligne | formes de bouche (visèmes) |
| WhisperX | BSD-2 | torch 2.8 + pyannote (plusieurs Go, modèles à accès restreint) | alignement de mots |
| Montreal Forced Aligner | MIT | conda + Kaldi | alignement de phonèmes |

Les personnages ne savent afficher qu'une **ouverture** de bouche : un gain des visèmes ne serait mesurable
qu'après l'ajout de formes de bouche au module de dessin et une évaluation A/B à l'œil. Décision : enveloppe de
volume conservée (déjà nulle dans le silence, et seul le locuteur bouge les lèvres) ; Rhubarb est le candidat
du prochain pilote. Les horodatages de mots viennent déjà de Whisper (MLX).

## Rust
Voir `docs/RUST.md` : profil du workflow, audit des dépôts candidats, protocole fixé avant mesure, pilote réel
et décision (REA-017).

## Limites connues
- Le **Studio** et `animation rendre` ne rendent toujours pas la caméra : la caméra, les transitions et les sons
  vivent dans le runtime (`scene_render.py`). Intégration prévue : `animation rendre` sur une scène du runtime.
- Les scènes du runtime sont écrites à la main (par Claude) en suivant le plan ; le Director ne les génère pas.
- Références audiovisuelles : principes généraux seulement, aucune analyse image par image (rien téléchargé).
- Voix de maquette non validées à l'écoute : rien n'est publiable en l'état.

## Suite
1. **Validation artistique humaine** de l'extrait hybride (et des deux extraits de généralisation).
2. Si validée : V2 complète (48 scènes) avec les mêmes principes, rendue à côté de la V1.
3. Intégration du runtime à `animation rendre` ; bibliothèque de plans réutilisables.

Fusion dans `main` seulement après validation des résultats critiques.
