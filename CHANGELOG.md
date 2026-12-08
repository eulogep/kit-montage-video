# Journal des modifications

## 2.1.0-p1 — 2026-12-08 (branche `video-agent-os/p1`, point de restauration : tag `restore/pre-p1`)

### Ajouté
- `video-kit plan` : registre de 21 capacités (`manifests/capabilities.json`) → skills à charger, outils manquants,
  coûts, matériel, vérifications ; payant bloqué sans budget, envoi de médias bloqué sans accord, alternative gratuite.
- `video-kit memoire` (alias `memory`) : mémoire SQLite avec provenance, oubli réel, export/import, réinitialisation
  par déplacement, détection de boucle d'erreurs (code 3), journal des plans.
- `video-kit budget` : budget mensuel (0 par défaut) et dépenses notées.
- `video-kit marque` : identité de marque validée ; `appliquer` écrit le `design.md` lu par HyperFrames ; `qc --marque`.
- `video-kit projet` : projet raw/bronze/silver/gold, originaux en lecture seule et vérifiés par empreinte, proxys.
- Composant `claude-rules` : bloc de règles du kit dans `~/.claude/CLAUDE.md` (réversible), dans tous les profils.
- Composant `skills-hyperframes-pro` (profil complet) : `reverse-any-video`, `style-sampling` (abonnement payant).
- `doctor` : skills retirées encore présentes, version du CLI HyperFrames épinglée, règles globales, télémétrie persistante.
- 31 tests (81 au total), tests par mutation.

### Modifié
- **HyperFrames 0.8.87 → 0.10.25** (tag v0.10.25) : skills `hyperframes`, `hyperframes-cli`, `hyperframes-registry`,
  `media-use` mises à jour ; `hyperframes-core`, `-animation`, `-keyframes`, `-creative`, `-studio`, `-audio` et
  `general-video` retirées par l'amont (contenu repris dans `hyperframes/references` et `media-use/references`) et mises
  de côté à l'installation si intactes.
- Version du CLI exécutée par les skills épinglée (`HYPERFRAMES_STANDALONE_CLI_VERSION`) ; télémétrie coupée aussi de
  façon persistante (`~/.hyperframes/config.json`, sauvegardé).
- L'installateur reconnaît les copies installées par toute version antérieure du kit (`manifests/skills-history.json`)
  et les met à jour, au lieu de les prendre pour des modifications de l'utilisateur.
- `qc` : limites de sous-titres réglables par le brief (`subtitle_max_chars`, `subtitle_max_cps`).

### Corrigé
- Sécurité (Windows) : `a_publier.py`, `watch_video.py` et `video-kit` pouvaient lancer un `ffmpeg`/`ffprobe` piégé
  placé dans le dossier courant. Programmes désormais pris dans le PATH seulement (`trusted_program`).

### Connu / non résolu
- 38 échecs de tests Node amont, tous expliqués (`tests/known-failures.json`), dont 1 défaut amont reproduit dans l'amont.
- Adaptateurs Codex/OpenCode non réalisés (outils absents) ; CI non exécutée ; Windows, Linux, Mac Intel non testés.
- Temps de rendu très variables d'un essai à l'autre : pas de conclusion de performance.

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
