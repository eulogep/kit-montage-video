# Creative Intelligence Library — pilote P7

Statut : IMPLEMENTED, validation CI et utilisateur à confirmer.

## Provenance
Catalogue : https://github.com/yihui-dev/awesome-opus5-5-videos
Commit : 92aee2f586ac0715cb3cbcb6384834f98a33383d.
Source : data/videos.json. Audit du 9 décembre 2026 : 703 identifiants uniques, 207 prompts marqués partiels, 418 recréations référencées. Catégories : motion 369, 3d 117, explainer 116, interactive 101. Ces indicateurs décrivent le catalogue et ne prouvent ni qualité ni reproductibilité.

Le dépôt source porte une licence MIT ; les droits des créations de tiers restent inconnus. Le manifeste ne contient ni prompts complets ni médias. Les liens ne sont pas téléchargés ni exécutés. Voir la notice de licence d'origine avant redistribution du catalogue dérivé.

## Utilisation
```bash
bin/video-kit creatif stats
bin/video-kit creatif chercher --categorie motion --tag gsap --limite 10
bin/video-kit creatif chercher --categorie 3d --tag threejs --recreation --complet
```
Résultat JSON déterministe, tri privilégiant les références non signalées partielles puis les recréations. Les filtres de tags sont cumulatifs. Le statut rights=unknown ne vaut pas permission. Le moteur ne génère pas de vidéo et n'évalue pas la pertinence sémantique.

## EAES / EMP / REA
Décision : étendre le CLI existant, catalogue local en lecture seule, sans modèle ni dépendance supplémentaire. Pas de nouveau stockage de mémoire ni de second orchestrateur. Les tests couvrent les totaux, les filtres, les limites et le point d'entrée CLI. Aucun benchmark de qualité créative ni rendu réel n'a été exécuté pendant cette livraison. Étape suivante : comparer des briefs avec et sans références, annoter des recettes originales et faire valider les rendus par Imran. N'intégrer au planificateur et au réalisateur qu'après preuve de bénéfice.

## Reprise et rollback
Base : f70b434f1682ba5c0fcf02eb5f23ad09065c7476.
Branche : video-agent-os/p7-creative-library-pilot.
Ne pas fusionner avant revue de conformité, CI et validation. Pour abandonner le pilote, fermer la PR sans fusion ; main reste intacte. Aucune migration de données utilisateur.
