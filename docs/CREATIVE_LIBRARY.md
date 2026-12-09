# Creative Intelligence Library — pilote P7

Statut : IMPLEMENTED — intégré dans la 3.2.0 (fusion revue de la PR #1, branche `video-agent-os/p9-consolidation`).
Validation utilisateur (Imran) et preuve de bénéfice créatif : **non faites**.

Revue d'intégration (2026-12-09) : les 703 entrées ont été recomparées champ par champ à `data/videos.json` de l'amont
au commit épinglé (0 écart ; 207 partielles, 418 recréations) ; licence MIT identique à l'amont ; aucun champ `prompt`,
aucun média. La branche partait de la v2.5.0 : seuls ses 7 fichiers ont été repris, la commande `creatif` a été
rattachée au CLI 3.2 (import paresseux) sans toucher P6–P9.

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
Fusionné après revue de conformité et CI. Retrait : `git revert -m 1 <commit de fusion>` (aucune migration de données
utilisateur ; aucun autre module n'en dépend). Point de restauration : tag `restore/pre-p9-consolidation`.
