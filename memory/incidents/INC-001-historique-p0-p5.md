# Journal des incidents (reprise P0–P5 et P6.0)

- **INC-001 (P0)** : `a_publier.py` pouvait supprimer la source quand `--video` pointait déjà dans `A-PUBLIER`. Corrigé par `src.samefile(dst)` + test de non-régression.
- **INC-002 (P0/P1)** : Sauvegardes `*.bak.*` laissées dans `~/.claude/skills` chargées en double par Claude Code. Corrigé par déplacement vers `~/.claude/video-kit/backups/`.
- **INC-003 (P2/exFAT)** : Sur `/Volumes/WISSAL LRC` (exFAT), granularité de mtime à 1 s et bits lecture seule POSIX ignorés → `PYTHONDONTWRITEBYTECODE=1` obligatoire en tests/mutations ; SHA-256 dans `project.py` comme preuve d'intégrité réelle.
- **INC-004 (P4)** : Différence de `framesync` entre `.mkv` (`tb=1/1000`) et `.mp4` (`tb=1/15360`) faussant VMAF de 20 pts → corrigé dans `quality.py` (`settb=AVTB,setpts=N/(fps*TB)`).
- **INC-005 (CI Linux/macOS P4-P5)** : `aselect` sur WAV cassé sous FFmpeg 6.1 Ubuntu → remplacé par `atrim` ; tests `say` ignorés en CI headless ; test Node upstream `bgm.test.mjs` instable toléré à `max_fail: 1`.
- **INC-006 (P6.0)** : Python 3.15.2 Homebrew a `pyexpat` cassé et `platform.mac_ver() == ''` ; `ffmpeg -encoders` possède 6 caractères de drapeaux incluant `D`/`X` (pas seulement `.`/`F`) ; `prores_videotoolbox` échoue sur micro-test 2 images 64x64 alors que `h264_videotoolbox` et `hevc_videotoolbox` réussissent.
