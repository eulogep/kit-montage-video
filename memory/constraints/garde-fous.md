# Contraintes et garde-fous non négociables

1. **Budget nul par défaut (`0 EUR`)** : aucune dépense API/cloud ni génération distante facturable sans budget configuré (`video-kit budget --definir`) et validation humaine (`--confirmer`).
2. **Protection des originaux** : les rushs dans `raw/` ou référencés ne sont jamais modifiés ni supprimés. L'intégrité est vérifiée par empreinte SHA-256 (`video-kit projet verifier`), y compris sur exFAT.
3. **Zéro exfiltration silencieuse** : aucun média privé ou échantillon vocal n'est envoyé vers une API distante sans `--autoriser-envoi` et accord humain explicite.
4. **Zéro publication automatique** : l'utilisateur publie lui-même (`a-publier`). Toute demande d'envoi automatique YouTube/TikTok/Instagram est rejetée (`DECLINE`).
5. **Conformité commerciale stricte** : le statut `UNKNOWN` ou `RESTRICTED` (ex. voix macOS `say` §2.F) ne vaut jamais autorisation commerciale.
6. **Compatibilité Python 3.9+ stdlib** : le cœur `tools/video_kit/` reste sans dépendance tierce pour s'exécuter sur n'importe quel poste macOS/Linux/Windows avant installation d'un venv.
7. **Zéro fabrication de preuves** : tout test non exécuté sur matériel/logiciel réel (Windows physique, DaVinci Resolve GUI, ComfyUI réel, Codex/OpenCode réels, écoute d'Imran) conserve explicitement son niveau `NOT_TESTED` / `SIMULATED` (`L4` max).
