# Journal des modifications

## 2.0.0-p0 — 2026-12-08 (branche `video-agent-os/p0`, point de restauration : tag `restore/pre-p0`)

### Ajouté
- `bin/video-kit` (Python standard, 3.9+) : `install`, `update`, `doctor`, `status`, `rollback`, `uninstall`, `qc`,
  `benchmark`, `registry`, `profiles`.
- Profils d'installation : minimal, standard, montage, motion, audio, analyse, ia, complet.
- Installation **transactionnelle** : journal `~/.claude/video-kit/state.json` ; `rollback` sans aucune suppression
  (déplacement vers `~/.claude/video-kit/backups`) ; désinstallation elle-même annulable.
- Versions épinglées (`manifests/components.json`) : hyperframes 0.8.87 (cohérent avec les skills embarquées),
  @remotion/cli 4.0.549, @remotion/mcp 4.0.539 ; verrou Python universel avec empreintes (70 paquets).
- Téléchargements vérifiés (HTTPS, taille, SHA-256, fichier partiel jamais laissé en place) pour Whisper et Kokoro.
- Contrôle qualité `video-kit qc` : écran noir, image figée, erreurs de décodage, désynchronisation audio/vidéo,
  loudness (LUFS, crête vraie), conformité au brief (durée, résolution, format, cadence, codecs), sous-titres.
- `watch-video/scripts/watch_video.py` : une image par plan (détection de coupes), planches de l'accroche, mesures de
  rythme, transcription, cache des transcriptions, dossier temporaire unique.
- Registres : `manifests/skills.json` (provenance, coûts, chevauchements), `manifests/external-projects.json`
  (55 projets évalués avec décision et justification).
- Tests : 50 tests Python (installation, téléchargements, rollback, qc, watch-video, a-publier), exécuteur
  `tests/run_all.sh` qui tolère nommément les 10 échecs upstream connus ; CI GitHub Actions (non encore exécutée).
- Documentation : `docs/` (audit, architecture, installation, guide du monteur, workflows, sécurité, licences, MCP,
  tests, mesures, rollback, feuille de route), `THIRD_PARTY_NOTICES.md`, licence Apache-2.0 de HyperFrames.

### Modifié
- `install.sh` / `install.ps1` : simples amorces vers `video-kit install` (`--no-extras` = `--profil standard`).
  Homebrew n'est plus installé sans confirmation ; plus aucune version `@latest`.
- La ligne `ffmpeg-full` de `.zshrc` est remplacée par un bloc délimité (migration automatique, sauvegarde du fichier).
- Télémétrie HyperFrames désactivée par défaut (`--telemetrie` pour la garder).
- Les anciennes sauvegardes `~/.claude/skills/*.bak.*` (chargées en double par Claude Code) sont déplacées hors du
  dossier des skills.
- Les skills modifiées par l'utilisateur ne sont plus écrasées (sauf `--force`, avec sauvegarde).
- `a-publier` : contrôle qualité avant de ranger une vidéo (`--ignorer-qc` pour forcer).
- `watch-video` : plus de chemin `/tmp/watch-video` partagé ; une image par plan au lieu d'un échantillonnage fixe
  (couverture des plans mesurée : 58,6 % → 96,6 %).
- Plugin `ecc` retiré des recommandations par défaut (328 skills, 72 agents et hooks qui chevauchent le kit).

### Corrigé
- `a-publier` supprimait la vidéo source quand elle était déjà à sa place de destination.
- `a-publier` : `import json` manquant.
- Rollback : une skill modifiée après l'installation était supprimée (corrigé avant toute diffusion).
- Faux positif « écran noir » sur un titre clair sur fond noir.
- Windows : un composant obligatoire non disponible sous Windows (whisper-cpp) faisait échouer toute installation.

### Connu / non résolu
- Chemin Windows, Linux réel et Mac Intel non testés sur machine réelle.
- 10 tests Node upstream en échec (espace dans le chemin, monorepo absent, workflows non embarqués) — non modifiés.
- Licence du dépôt, redistribution de `remotion-best-practices` : décisions du propriétaire.

## Versions antérieures
Voir l'historique git (`82d6083` → `5b4660a`).
