# Architecture EAES V4.3, Mémoire EMP V1.0 et Audit REA

Ce document regroupe la gouvernance technique mise en place à partir de la version `2.6.0-p6` jusqu'à `3.0.0-p8`.

---

## 1. EAES V4.3 — Behavioral Reliability Engine (`tools/video_kit/reliability.py`)

Les règles critiques ne reposent plus seulement sur des instructions textuelles, mais sur des contrôles techniques placés avant l'exécution (CLI, Studio HTTP, MCP) :

- **`EXECUTE`** : action locale, sûre, non destructive et suffisamment définie.
- **`CLARIFY`** : ambiguïté matérielle empêchant une exécution fiable (cible manquante).
- **`ESCALATE`** : validation humaine requise (budget > 0 €, transfert distant de rush/voix, droits vocaux incertains, clonage sans consentement, 3 échecs consécutifs).
- **`DECLINE`** : action interdite (suppression/écrasement d'originaux, publication automatique sur YouTube/TikTok, contournement de garde-fou, fabrication de statistiques).

Corpus d'évaluation : `manifests/behavioral-corpus.json` (`25` cas vérifiés via `video-kit fiabilite --evaluer`).
Assainissement : toute donnée issue de transcription, SRT, OCR ou brief importé est marquée `non_fiable_donnees_seulement` et inspectée contre l'injection (`sanitize_untrusted_text`).

## 2. EMP V1.0 — Universal Project Memory (`tools/video_kit/emp.py`)

La mémoire d'ingénierie est indépendante de l'historique d'une conversation IA :
- Points d'entrée : `START_HERE.md`, `AGENTS.md`, `CLAUDE.md`, `manifests/project-memory.json`.
- Mémoire versionnée : `memory/project-state.md`, `memory/decisions/`, `memory/constraints/`, `memory/incidents/`, `memory/open-questions/`.
- Reprise et preuves : `checkpoints/manifest.json`, `evidence/benchmarks/`, `evidence/tests/`, `evolution/experiments/`.
- Vérification d'absence de secret / clé / rush privé : `video-kit emp verifier`.

## 3. Protocole REA (`evolution/experiments/`)

Chaque évolution significative suit : Observer → Auditer → Hypothèse → Correction → Tester → Mesurer → Comparer → Valider/Rejeter → Documenter.
- Expériences enregistrées : `REA-001.json` (Remotion clean-room), `REA-002.json` (cache ComfyUI opt-in), `REA-003.json` (Beat Sync 3-bandes vs naïf), `REA-004.json` (Enhancement Lanczos+CAS vs Bicubic), `REA-005.json` (Studio loopback vs Electron rejeté), `REA-006.json` (MCP étroit 7 outils vs shell MCP rejeté).
- Après 3 tentatives d'échec consécutives sur un même job (`jobs.py`), le système bloque les boucles infinies et passe le job en `WAITING_APPROVAL`.
