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
| MCP déclaré par le kit | `claude mcp remove --scope user <nom>` |
| paquet système (Homebrew, winget, apt) | **laissé en place** (peut servir ailleurs) ; `video-kit uninstall --paquets` retire ceux que le kit a installés |

**Rien n'est supprimé** : ce qui est retiré — y compris des modifications faites après l'installation — est
déplacé dans `~/.claude/video-kit/backups/annule-<transaction>/`. Vider ce dossier à la main quand vous êtes sûr.

## Si l'état est perdu ou corrompu
`state.json` illisible est mis de côté (`state.corrompu-xxxx.json`) et un état vierge est créé. Les sauvegardes
restent dans `~/.claude/video-kit/backups/<transaction>/` et peuvent être recopiées à la main.

## Revenir à l'ancien kit (avant P0)
Le dépôt contient le tag `restore/pre-p0` : `git checkout restore/pre-p0`.
