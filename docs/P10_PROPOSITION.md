# P10 — Production d'animation autonome (proposition)

Statut : **PROPOSITION** (rien n'est implémenté par ce document). Date : 2026-12-09.
Pour : Euloge (décision), Imran (monteur pilote), et tout agent qui reprend le kit.

## Objectif
Passer d'un sujet à une vidéo animée prête pour `A-PUBLIER`, avec des contrôles automatiques entre les étapes et
**deux validations humaines obligatoires** : le script et le storyboard d'un côté, la vidéo finale de l'autre.
La publication sur YouTube reste faite par l'utilisateur.

Contrainte de conception : **aucun nouvel orchestrateur lourd**. P10 enchaîne les commandes qui existent déjà
(`realiser`, `animation`, `voix`, `creatif`, `qc`, `a-publier`). Il ajoute seulement un fichier d'état par vidéo et
les étapes qui manquent.

## Chaîne de production

| # | Étape | Existant | Manque (P10) | Contrôle automatique | Validation |
|---|---|---|---|---|---|
| 1 | Sujet | `plan "<demande>"` | — | demande reconnue (code 3 sinon) | — |
| 2 | Recherche | skill de la chaîne (sources réelles) | fiche `sources.json` (URL, date, citation) | chaque chiffre du script a une source | — |
| 3 | Sources | `realiser verifier` (chiffres sourcés) | vérification qu'une URL répond, faite hors ligne si possible | 0 chiffre sans source | — |
| 4 | Script | `realiser creer` (script.json) | — | longueur, rythme (mots/s), CTA | **humaine** |
| 5 | Storyboard | `animation construire` + `apercu` | `creatif suggerer` (fait, non validé) | personnages ↔ répliques, cartons, plans fixes documentés | **humaine** (avec 4) |
| 6 | Direction artistique | `marque`, design.md | palette du projet → Studio | contraste WCAG AA | — |
| 7 | Casting vocal | `voix choisir` (ADN + routeur) | fournisseur local publiable (voir banc vocal) | droits, langue, empreinte validée | **humaine** (une fois par personnage) |
| 8 | Animation | `animation voix` + `rendre` | — | voix non périmées, durées calées | — |
| 9 | Montage | `montage`, `sous-titres`, `audio normaliser` | musique libre vérifiée | −14 LUFS, crête ≤ −1 dBTP | — |
| 10 | QC | `qc` (+ contexte storyboard) | lecture par l'agent de 3 à 4 images (watch-video) | défaut de rendu = bloquant | — |
| 11 | Correction | `realiser retour` | boucle limitée à 2 passes automatiques | même erreur deux fois → arrêt (`memoire erreur`, code 3) | — |
| 12 | Validation humaine | — | fiche de validation (lien vidéo, QC, droits) | — | **humaine** |
| 13 | A-PUBLIER | `a-publier video` (QC intégré) | — | refus si QC non conforme ou voix non publiable | publication par l'utilisateur |

## Ce qui est générique, ce qui est configuration
- **Générique (dans le kit, public)** : les commandes, les schémas (`video-kit-animation/1`,
  `video-kit-voice-dna/1`), le routeur de voix, le QC, les recettes créatives, l'état de production.
- **Configuration (projet privé, jamais versionné)** : la chaîne (ton, public, CTA), les personnages et leur ADN
  vocal, le Studio de la chaîne, les storyboards, les médias. What Mind Shows devient un dossier
  `projets/what-mind-shows/` + une skill ; Imran peut créer le sien sans toucher au kit.
- Dette identifiée : `animation.py` connaît encore les types de personnages du Studio What Mind Shows
  (`SPEAKER_OF` : mindo, victor, milo) et le Studio par défaut. P10 les déplace dans la configuration du projet
  (`animation.json` → `personnages`), avec ces valeurs comme repli pour les projets existants.

## Unique ajout structurant : l'état de production
`<vidéo>/production.json` (schéma `video-kit-production/1`) : étape courante, sorties de chaque étape avec leur
empreinte, validations humaines (qui, quand, sur quelle empreinte), dépenses. Une étape dont l'entrée a changé
redevient « à refaire » (même principe que les voix périmées en P9). Commande : `video-kit production
etat|suivant|valider <dossier>` ; `suivant` exécute la prochaine étape automatique et s'arrête à chaque validation.

## Jalons proposés
1. **P10.0** : voix locale publiable par personnage (fournisseur `mlx-audio` dans le Voice Studio si le banc vocal
   et l'écoute le justifient) et `animation voix --adn`.
2. **P10.1** : `production.json` + `production etat|suivant|valider` sur les étapes 4 à 13.
3. **P10.2** : personnages et Studio en configuration de projet (retrait de la dette ci-dessus).
4. **P10.3** : pilote réel de bout en bout sur une vidéo What Mind Shows **et** une vidéo d'Imran (autre format),
   mesures : temps humain, nombre de corrections, QC, écoute.

## Hors périmètre (volontairement)
Publication automatique, génération vidéo distante payante sans accord, clonage d'une voix réelle sans
consentement écrit, second système de mémoire, agent autonome qui modifie le kit lui-même.

## Risques
- Une voix générée trop proche d'une personne réelle : ADN vocal + écoute humaine + provenance.
- Boucle de correction qui tourne à vide : 2 passes maximum, arrêt sur erreur répétée.
- Faux sentiment de qualité : les contrôles automatiques ne remplacent pas les deux validations humaines.
