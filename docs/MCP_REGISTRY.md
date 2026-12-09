# Registre des serveurs MCP

| Serveur | Installé par | Commande (épinglée) | Accès | Réseau | Coût | Clé |
|---|---|---|---|---|---|---|
| `remotion-documentation` | `video-kit install` (profils standard, motion, complet), portée utilisateur | `npx -y @remotion/mcp@4.0.539` | documentation Remotion (lecture) ; l'upstream annonce aussi la gestion de licence Remotion via Stripe Checkout (action de l'utilisateur) | remotion.dev | gratuit | aucune |
| `TwelveLabs` | plugin remotion-superpowers (manuel) | `twelvelabs-mcp@1.0.0` | envoie des vidéos à TwelveLabs pour analyse | api TwelveLabs | **payant** | `TWELVELABS_API_KEY` |
| `Pexels` | plugin remotion-superpowers (manuel) | `@hanoak/pexels-mcp-server@1.0.2` | recherche de médias libres | api.pexels.com | gratuit (quota) | `PEXELS_API_KEY` |
| `Replicate` | plugin remotion-superpowers (manuel) | `replicate-mcp@0.9.0` | lance des modèles distants | api.replicate.com | **payant** | `REPLICATE_API_TOKEN` |
| `youtube-analytics` | **non fourni** (attendu par youtube-marketing) | — | lecture et **écriture** sur la chaîne YouTube | API YouTube | quotas | OAuth Google |
| `video-agent-os-mcp` (`video-kit mcp-serveur`) | intégré en P8 (`tools/video_kit/mcp_server.py`) | `python3 -m video_kit.cli mcp-serveur` | **7 outils métier étroits** (`list_capabilities`, `plan_mission`, `project_status`, `budget_status`, `run_qc_check`, `compliance_audit`, `review_comments`), zéro outil shell/FS | stdio local uniquement | gratuit | aucune |

## Règles
- Le kit ne déclare un MCP qu'après vérification (`claude mcp get <nom>` doit réussir) ; sinon il l'indique en échec.
- `video-kit rollback` / `uninstall` retirent uniquement les MCP que le kit a lui-même ajoutés.
- Les MCP payants (TwelveLabs, Replicate) ou qui envoient des médias à un tiers ne doivent être activés qu'avec un
  budget et l'accord explicite de l'utilisateur ; les médias privés ne doivent pas leur être envoyés sans accord.
- Compatibilité : `video-kit agents exporter --cible codex|opencode` génère `.codex/config.toml` et `opencode.json` pointant vers `video-kit mcp-serveur`. Les CLI `claude`, `codex` et `opencode` n'étant pas installées localement, leur test en session interactive reste `NOT_TESTED` (`8/8` scénarios vérifiés sur le noyau partagé).
