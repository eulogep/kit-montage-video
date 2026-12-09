# Décisions architecturales (P6 → P8)

## ADR-001 — Résolution `remotion-best-practices` (Clean-Room MIT)
- **Problème** : `skills/remotion-best-practices/rules/` provenait de `remotion-dev/skills` (dépôt sans fichier `LICENSE`, `private: true` dans `package.json`). Redistribuer ces fichiers sous MIT violait la règle bloquante P6.1.
- **Options** : (1) Conserver tel quel (`BLOCKED`), (2) Supprimer totalement la skill (casse `test_p1.py` / capacité `motion-remotion`), (3) Remplacer par une skill originale locale MIT renvoyant au MCP officiel `@remotion/mcp` + installation upstream à la demande.
- **Décision** : Option 3 (clean-room MIT). Les règles copiées d'amont sont retirées de l'arbre de travail ; l'historique Git public n'est pas réécrit sans autorisation ; `skills-history.json` garde l'empreinte historique pour la migration sans perte.

## ADR-002 — Beat Sync DSP sans dépendance AGPL/lourde
- **Problème** : `essentia` est AGPL-3.0, `aubio` GPL-3.0, `madmom` exige Python/Cython anciens et peu maintenus, `librosa` tire scipy/numba/llvmlite lourds.
- **Décision** : Moteur DSP 3 bandes + programmation dynamique Ellis (2007) en Python 3.9 stdlib (`beatsync.py`) lisant PCM 16 kHz via `ffmpeg`. Zéro conflit de licence, reproductible, mesurable contre un benchmark multi-genres.

## ADR-003 — Studio interactif local HTTP loopback vs Electron/Tauri
- **Problème** : Construire une app Electron/Tauri imposerait Node/Rust en build et dupliquerait l'état ou exigerait un serveur lourd pour un gain non démontré.
- **Décision** : Conserver `dashboard.py` (`video-kit tableau`) en HTML statique sans JS (`default-src 'none'`), et ajouter `studio.py` (`video-kit studio`) en serveur HTTP local `127.0.0.1` Python stdlib protégé par jeton CSRF, `Origin`/`Host` loopback, whitelist strict des médias de projets enregistrés, et streaming HTTP `Range`. Zéro duplication métier, 100 % portable.

## ADR-004 — Parseur XML pur Python pour FCPXML sous Python 3.15 Homebrew
- **Incident constaté** : Sous macOS 26.2 + `/opt/homebrew/bin/python3` (3.15.2), `xml.etree.ElementTree.fromstring()` échoue (`ImportError: pyexpat` symbole absent), contrairement à `/usr/bin/python3` (3.9.6).
- **Décision** : Toute validation FCPXML côté code/test utilise `html.parser.HTMLParser` (ou fallback automatique depuis `ET.fromstring`) pour garantir le passage sur 3.9.6 ET 3.15.2.
