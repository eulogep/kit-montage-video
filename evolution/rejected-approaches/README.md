# Approches étudiées et écartées (REA)

| Sujet | Approche écartée | Raison documentée (preuves) | Alternative retenue |
|---|---|---|---|
| Interface CLI | Menus interactifs bloquants | Claude Code / agents exécutent sans TTY interactif ; bloquerait l'automatisation | CLI scriptable (`--json`) + `video-kit tableau` + `video-kit studio` local |
| Reconstruction éditeur | Clone complet Premiere/Resolve ou intégration OpenCut actuelle | OpenCut en réécriture sans import timeline ni API stable au 2026-12-09 | Studio web local orienté intention/QC/revue + exports OTIO/EDL/FCPXML |
| Analyse rythmique | `essentia` (AGPL-3.0) / `aubio` (GPL-3.0) / `madmom` | Conflits de licence avec dépôt MIT ou dépendances Cython lourdes | Moteur DSP 3 bandes + DP Ellis en Python stdlib (`beatsync.py`) |
| Amélioration vidéo | `video2x` lié dans le code Python | Licence AGPL-3.0 | Filtres FFmpeg vérifiés (`lanczos+cas`, `hqdn3d`, `nlmeans`, `deshake`, `minterpolate`) + adaptateurs CLI en processus isolé pour binaires NCNN |
| Génération vidéo 16 Go | `HunyuanVideo` local | Licence Tencent exclut explicitement l'UE, le Royaume-Uni et la Corée du Sud | Rejeté (`BLOCKED`) ; ComfyUI via API HTTP avec pré-contrôle RAM/VRAM |
| Skill `remotion-best-practices` | Redistribution de la copie upstream `remotion-dev/skills` | Dépôt amont sans licence (`private: true`, droits réservés) | Skill locale clean-room MIT renvoyant au MCP officiel `@remotion/mcp` |
| Performance P10 (REA-014) | Cœur Rust pour le rendu ou l'orchestration | Profilage réel : par image 1080p, dessin 2,0 ms, PNG + transfert dans Chrome 28,1 ms, x264 8,5 ms ; enveloppe audio Python 41 ms par piste de 9,2 s ; le reste du temps va au modèle vocal (MLX) et à ffmpeg. Aucun goulot Python remplaçable | Différé ; pistes sans Rust à mesurer : pixels bruts au lieu du PNG base64, onglets parallèles |
