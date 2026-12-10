# Retour arrière (rollback)

## Annuler une installation
```bash
bin/video-kit rollback --liste      # transactions : id, date, résultat, nombre d'actions
bin/video-kit rollback --dry-run    # ce qui serait annulé
bin/video-kit rollback              # annule la dernière transaction non annulée
bin/video-kit rollback --transaction 20261208-201517-4a7f
```
Répéter `rollback` remonte les transactions une par une.

## Ce qui est annulé
| Action journalisée | Annulation |
|---|---|
| skill installée ou remplacée | la version du kit est mise de côté ; l'ancienne version (sauvegardée) est remise |
| ancienne copie `*.bak.*` sortie de `~/.claude/skills` | remise à sa place |
| modèle téléchargé / remplacé | mis de côté ; l'ancien fichier éventuel est remis |
| venv Python créé / remplacé | idem |
| bloc ajouté dans `~/.zshrc` | fichier restauré depuis sa copie |
| bloc de règles ajouté dans `~/.claude/CLAUDE.md` | fichier restauré depuis sa copie (ou retiré s'il a été créé par le kit) |
| télémétrie HyperFrames désactivée (`~/.hyperframes/config.json`) | configuration précédente restaurée |
| skill retirée par l'amont mise de côté (ex. `hyperframes-core`) | remise à sa place |
| MCP déclaré par le kit | `claude mcp remove --scope user <nom>` |
| paquet système (Homebrew, winget, apt) | **laissé en place** (peut servir ailleurs) ; `video-kit uninstall --paquets` retire ceux que le kit a installés |

**Rien n'est supprimé** : ce qui est retiré — y compris des modifications faites après l'installation — est
déplacé dans `~/.claude/video-kit/backups/annule-<transaction>/`. Vider ce dossier à la main quand vous êtes sûr.

## Si l'état est perdu ou corrompu
`state.json` illisible est mis de côté (`state.corrompu-xxxx.json`) et un état vierge est créé. Les sauvegardes
restent dans `~/.claude/video-kit/backups/<transaction>/` et peuvent être recopiées à la main.

## Revenir à l'ancien kit (avant P0 / avant P6 / P7 / P8)
Le dépôt contient les tags de restauration vérifiés :
- `git checkout restore/pre-p0` (avant consolidation P0)
- `git checkout restore/pre-p6` (état `2.5.0-p5` sur `main` @ `f70b434`)
- `git checkout restore/pre-p7` (état `2.6.0-p6` fin de P6)
- `git checkout restore/pre-p8` (état `2.7.0-p7` fin de P7)
- `git checkout restore/pre-p9` (état `3.1.0-p8` @ `8f68555`, avant l'animation de personnages)
- `git checkout restore/pre-p9-consolidation` (état `3.2.0-p9` @ `fc137e4`, avant les correctifs Windows et la PR #1)
- Retirer seulement la bibliothèque de références créatives : `git revert -m 1 2f2c265` (aucune donnée utilisateur ;
  aucun autre module n'en dépend).
- `git checkout restore/pre-p9-2` (état `3.2.0-p9.1` @ `b28c056`, avant ADN vocal, routeur, QC des images figées,
  recettes et `qwen3-tts-mlx`). Les ADN vocaux et références des personnages sont dans `projets/` (non versionné) :
  un retour arrière du code ne les touche pas.
- `git checkout restore/pre-p10-0` (état `3.2.0-p9.2` @ `6e674b9`, avant les voix par ADN dans `animation voix`).
- `git checkout restore/pre-p10-visuel` (état `3.3.0-p10` @ `aa7a930`, avant le Visual Critic et le runtime de scène).
- `git checkout restore/pre-p10-director` (état `3.4.0-p10` @ `8392035`, avant le Director, la caméra, les sons, le
  rendu parallèle et le pilote Rust). Le pilote Rust n'est pas installé par le kit : `rustup self uninstall` retire
  la chaîne si on ne la veut plus.
- `git checkout restore/pre-p10-polish` (état `3.5.0-p10` @ `d3eb9a0`, avant la Spatial Intelligence, `life`,
  `shotOn` et la borne exacte d'`outBack`). Les rendus v2a et v2b des extraits sont dans `projets/` (non versionné).

Tous ces retours se font sur une branche (`git switch -c retour <tag>`), jamais par `push --force` sur `main`.

## Mémoire, marques, projets
- `video-kit memoire reinitialiser` déplace `memory.db` et `config.json` dans `backups/memoire-<date>/` ; les recopier
  pour revenir en arrière. `memoire oublier <id>` est, lui, définitif (demande explicite, confirmation).
- `video-kit marque supprimer` et `marque importer --remplacer` gardent l'ancienne version dans `backups/marques-<date>/`.
- `video-kit marque appliquer --force` renomme le `design.md`/`frame.md` existant en `*.avant-video-kit-<date>`.
- Un projet ne modifie jamais ses originaux : `video-kit projet verifier` le prouve ; `bronze/` est recalculable.
