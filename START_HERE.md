# START HERE — Video Agent OS (`kit-montage-video`)

Ce point d'entrée permet à n'importe quel développeur ou agent IA (**Claude Code**, **Codex**, **OpenCode**, etc.) de reprendre le projet sans dépendre de l'historique d'une conversation.

## 1. Mission du produit
- **Utilisateur cible** : Imran, monteur vidéo (workflow réel, pas développeur système).
- **Finalité** : transformer une intention créative en production audiovisuelle vérifiée (`Intention → Brief → Direction artistique → Script → Storyboard → Médias → Montage → Motion → Audio → QC → Validation humaine → Livraison → Feedback → Apprentissage`).
- **Source de vérité des projets** : `project.json` (format `raw/` / `bronze/` / `silver/` / `gold/`) + mémoire métier SQLite (`~/.claude/video-kit/memory.db`).

## 2. Vérifier la santé du projet en 3 commandes
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/python -p 'test_*.py'
bin/video-kit emp verifier
bin/video-kit fiabilite --evaluer
```

## 3. Carte des fichiers clés (EMP V1.0 + EAES V4.3)
- **Consignes agents** : `AGENTS.md` (universel) · `CLAUDE.md` (Claude Code) · `manifests/claude-rules.md` (global)
- **Mémoire d'ingénierie versionnée** : `manifests/project-memory.json` · `memory/project-state.md` · `memory/constraints/garde-fous.md` · `memory/decisions/` · `memory/incidents/` · `memory/open-questions/`
- **Checkpoints & REA** : `checkpoints/manifest.json` · `evolution/experiments/` · `evolution/rejected-approaches/`
- **Preuves reproduites** : `evidence/benchmarks/` · `docs/TEST_REPORT.md` · `docs/BENCHMARKS.md`
- **Noyau Python 3.9+ (stdlib)** : `tools/video_kit/` (exécutable via `bin/video-kit`)
- **Guide destiné à Imran** : `docs/GUIDE_IMRAN.md` (et `docs/USER_GUIDE.md`)

## 4. Règles critiques
1. **Budget par défaut = 0 €** : aucune action payante ni appel API facturable sans budget défini + validation humaine.
2. **Originaux intacts** : ne jamais modifier/écraser un original (`raw/`), travailler par timeline et nouveaux fichiers.
3. **Confidentialité & publication** : aucun envoi de média privé sans `--autoriser-envoi` + accord humain ; aucune publication automatique.
4. **Honnêteté des preuves (`L0`–`L8`)** : `SIMULATED` ou `NOT_TESTED` ne vaut jamais `VERIFIED`.
5. **Après 3 échecs répétés** sur un même problème : stopper la boucle, analyser la cause racine et escalader.
