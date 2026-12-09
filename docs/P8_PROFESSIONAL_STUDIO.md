# Phase P8 — Professional Studio (`3.0.0-p8` → `3.1.0-p8`)

Regroupe les modules 11 à 14 livrés sur `video-agent-os/p8-professional-studio`.

## 1. Étude UX & Interface interactive (`tools/video_kit/studio.py`, `video-kit studio`)

### Trois directions étudiées
1. **Studio centré projets** (explorateur RAW/Bronze/Silver/Gold + statuts) : clair pour l'archivage, mais trop passif pour lancer rapidement une tâche de montage.
2. **Studio centré intentions** (champ langage naturel + actions métier) : réduit l'effort initial, mais manque de repères visuels temps réel pour la prévisualisation.
3. **Studio centré workflows agentiques** (graphes de nœuds et logs techniques) : puissant pour un développeur, trop complexe et jargonnant pour Imran.

### Choix retenu
Architecture **hybride Intention → Plan EAES → Prévisualisation vidéo + Actions 1 clic + Retours horodatés → QC → Livraison**, servie en HTTP local `127.0.0.1` uniquement sans dépendance externe (`dashboard.py` P5 conservé 100 % statique/sans JS). Libellés métier accessibles (*« Couper les silences »*, *« Nettoyer le son »*, *« Aperçu amélioration 3 s »*, *« Contrôle qualité »*), Undo/Redo éditorial (`silver/.studio-history/`), thème sombre/clair WCAG AA (`14/14` couples ≥ 4,5:1 vérifiés), `prefers-reduced-motion`, raccourcis clavier (`Espace`/`J`/`K`/`L`, `M`, `/`, `Ctrl+Z`).
- **Preuves visuelles & workflow E2E (`L6` technique)** : `tools/dev/bench_p8_studio.py` exécute le parcours 10 étapes par requêtes HTTP loopback (`10/10 OK` en `1,013 s`, `docs/benchmarks/p8-studio-workflow.json`) et génère 3 captures Chrome headless (`evidence/visual-reviews/studio-dark-1440x900.png`, `studio-light-1440x900.png`, `studio-tablet-768x1024.png`).
- **Sécurité vérifiée** : liaison loopback, vérification stricte `Host`/`Origin`, jeton CSRF aléatoire `X-Video-Kit-Token` sur tous les `POST`, création/import et streaming `Range` (`206`) limités strictement aux dossiers autorisés (`403` sur path-traversal / hors-racine).

## 2. Espace client local (`tools/video_kit/workspace.py`, `video-kit client`)
- Extension rétrocompatible de `project.json["espace_client"]` et registre local `~/.claude/video-kit/clients.json`.
- Modèle unifié : client, brief, `droits` par média, versions (`v001`…), commentaires horodatés / par scène / par image, transition automatique `ouvert → a_verifier` lors d'un nouveau rendu (jamais `resolu` sans `resolve_comment` humain), blocage technique d'approbation si commentaires ouverts, QC `FAIL` ou droits commerciaux manquants, assemblage de livraison vérifié par SHA-256.

## 3. Compatibilité multi-agents & MCP étroit (`mcp_server.py`, `agents.py`)
- Serveur MCP stdio JSON-RPC 2.0 exposant uniquement 7 outils métier étroits (`list_capabilities`, `plan_mission`, `project_status`, `budget_status`, `run_qc_check`, `compliance_audit`, `review_comments`), zéro outil shell/FS, décisions filtrées par `reliability.evaluate_request`.
- Adaptateurs réversibles Claude Code (`CLAUDE.md`), Codex (`AGENTS.md`, `.codex/config.toml`) et OpenCode (`AGENTS.md`, `opencode.json`) testés sur le harnais de parité 8 scénarios (`8/8` sur le noyau partagé). **Limite honnête** : les CLI `claude`, `codex`, `opencode` étant absentes de cette machine, leur exécution en session réelle reste `NOT_TESTED` (`L4`).

## 4. Validation utilisateur & Guide (`validation.py`, `docs/GUIDE_IMRAN.md`)
- Protocole chronométré manuel vs assisté (temps actif, préparation, attente, rendu, correction), évaluation UX sur 5 critères, préférences SQLite modifiables/désactivables/supprimables, Scorecard §44 et guide dédié sans jargon `docs/GUIDE_IMRAN.md`.
- **Limite honnête** : aucune session humaine réelle d'Imran n'ayant encore été tenue, le niveau `L7` et la productivité restent honnêtement marqués `NOT_TESTED`.
