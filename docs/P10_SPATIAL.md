# P10 — Spatial Intelligence et cycle de vie des scènes

Contrôle **objectif** de la composition d'une scène du runtime (`tools/video_kit/scene_runtime/runtime.js`), à
l'écran, après caméra : il ne remplace pas le regard (les planches restent obligatoires), il trouve ce que l'œil
laisse passer sur 1 800 images et il le prouve par un test.

```
scene_render.py spatial <scene.js> [--module m.js …] [--pas 0.25 | --instants 1.0,4.5] [--json] [--sortie r.json] [--releves]
```
Code 1 = au moins un défaut critique. `--releves` joint les éléments relevés à chaque instant (débogage, tests).

## Pourquoi les défauts apparaissaient (causes racines, extrait de travail V2)

| Symptôme observé | Cause racine | Correction (pas un masque) |
|---|---|---|
| Carte d'avis sur le visage de Mindo ; titre coupé | Aucun modèle spatial : éléments placés en coordonnées de **scène**, sans connaître les visages ni le cadrage | Relevé des boîtes **à l'écran** (matrice réelle du canvas) ; mises en page recalculées à l'écran |
| Gros plans qui coupent les personnages | Cadrage calculé sur un **point**, pas sur le sujet | `shotOn(type, ancre)` : échelle déduite de la taille de la tête, visage sous le tiers haut ; contrechamp qui exclut entièrement l'autre personnage |
| Résidus entre scènes (« The 2-4-6 test » derrière le diagramme) | Fondus `1 − 0,9·p` : 8–14 % d'opacité restaient | `life(t, t0, t1)` : un élément a une fin et elle vaut **0** |
| Éléments montés avant leur entrée | `outBack(0)` valait 2,2·10⁻¹⁶ > 0 : les gardes `p <= 0` laissaient dessiner un objet à l'échelle ~0 | Courbe bornée exactement (0 et 1) |
| Annotations trop petites | Corps de texte fixé en pixels de scène, jamais vérifié après zoom | Corps relevé **à l'écran** (×échelle de la matrice), seuil 30 px en 1080p |
| Titre de l'esprit coupé par la poussée de caméra | Un titre posé dans le monde suit la caméra | Titres en espace écran, zone sûre |

## Règles

Critiques : `texte_hors_cadre`, `texte_masque`, `visage_masque`, `visage_coupe`, `sous_titre_masque`, `residu`,
`focal_hors_cadre`. Alertes : `texte_hors_zone_sure` (5 %), `texte_trop_petit` (< 30 px), `collision_textes`,
`element_trop_petit` (< 0,2 % de l'image), `points_focaux` (> 2).

Ce qui n'est **pas** un défaut (sinon l'outil pousserait à des images plates) :
- un élément **entièrement** hors champ et non focal (un insert exclut le décor) ; un élément `focus` hors champ,
  lui, est critique (« bien placé dans le décor, invisible après cadrage ») ;
- un passage de bord ou un recouvrement bref (< 0,5 s : un objet qui en survole un autre) → « transitoire » ; un
  passage plus long dont la part visible croît ou décroît sans cesse (recul de caméra, entrée) → « passage » ; un
  élément qui **reste** coupé (part visible stable) est critique ;
- les continuités voulues, déclarées : `voulu` (le mur qui monte devant le personnage est le propos), `bord` (un
  personnage qui entre dans le champ), `porte` (écouteurs, toque), `deco` (décor, filigrane), `ghost` (fantôme) ;
- les instants de transition (image composite volontairement déformée).

Les déclarations sont visibles dans le code de la scène, à côté de l'élément : un relecteur peut les contester.

## Cycle de vie (audit §5)

| Point audité | Constat | Statut |
|---|---|---|
| Montage | Courbes non bornées → montage avant l'heure | corrigé (`outBack`), test qui échoue sans la correction |
| Démontage / opacité | Fondus résiduels dans les scènes | `life()` ; règle `residu` (opacité 2–30 % pendant ≥ 0,4 s) |
| Transitions | Les deux plans sont dessinés dans des tampons ; éléments marqués `trans` | test : pendant = deux plans `trans`, après = plan B seul |
| Cache des tampons | `buffer()` remet matrice, opacité, contenu à zéro à chaque usage ; état de dessin isolé par `save/restore` par plan | conforme |
| État persistant entre images | `_shotId`, `_inTrans`, boîte de sous-titre remis à zéro à chaque `renderAt` | corrigé (`_shotId` n'était pas remis à zéro hors séquence de plans) |
| Déterminisme / timeline | `image = f(t)` ; `check` prouve les mêmes pixels après un autre instant | conforme (tests P10) |
| Chargement | Une erreur de script était masquée par l'échec de `VK.info` | l'erreur de chargement est dite telle quelle |

## Mesures (extraits de travail privés, pas 0,1 s)

| Extrait | Avant | Après | Remarques |
|---|---|---|---|
| Confirmation, répliques 01–12 (59,5 s) | v2a : 52 critiques (au pas 0,25 s, toutes règles) | v2b : **0 critique**, 8 alertes justifiées | QC conforme (−14,1 LUFS, −1,4 dBTP) ; v2a conservée |
| Généralisation « dissonance » (24 s) | 4 critiques (jamais vus à l'œil) | v2b : **0 critique**, 6 alertes | barres rendues quantitatives (ci-dessous) ; QC conforme |
| Généralisation « attention » (16,2 s) | 3 critiques (détectés sans réglage) | v2b : **0 critique**, 4 alertes | visage coupé par le **bas** dans le plan moyen, date sous le bord ; QC conforme |

Les règles se valident sur 17 tests (`tests/python/test_spatial.py`) : relevés synthétiques positifs et négatifs
pour chaque règle, une scène réelle qui reproduit chacun des défauts observés à côté de sa version corrigée, et
le test de cycle de vie.

## Exactitude scientifique (§8)

- **Festinger & Carlsmith (1959)**, *J. Abnormal and Social Psychology* 58, 203–210, texte de l'article
  (psychclassics.yorku.ca/Festinger/, lu le 2026-12-10) : « How enjoyable tasks were », échelle −5 … +5, 20 sujets
  analysés par condition ; contrôle −0,45, 1 $ +1,35, 20 $ −0,05 ; écart 1 $/20 $ t = 2,22, p < 0,03 (bilatéral).
  Les barres du carnet sont désormais **à l'échelle de ces valeurs**, avec l'échelle et l'effectif à l'écran (la
  version précédente montrait des barres relatives non chiffrées).
- **Wason (1960)**, *QJEP* 12(3), 129–140 : règle « any ascending sequence » et triple d'exemple 2-4-6 confirmés
  (sources secondaires ; l'article lui-même n'était pas accessible). **Non vérifié** : la nature (« students ») et
  le nombre des participants. À confirmer sur l'article avant publication.
