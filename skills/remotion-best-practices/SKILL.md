---
name: remotion-best-practices
description: >
  Bonnes pratiques Remotion (React / TypeScript vidéo) — skill locale sous licence MIT.
  À charger uniquement si React / Remotion est explicitement demandé (`motion-remotion`) ;
  sinon, utiliser `/hyperframes` par défaut.
---

# Remotion — guide de production sûr (skill locale MIT)

> Rédigée localement pour `kit-montage-video` sous licence **MIT**. Les fichiers de règles
> tiers (`remotion-dev/skills`, dépôt sans licence explicite) ont été retirés de la redistribution.

## 1. Quand utiliser Remotion vs HyperFrames
- **Par défaut** : `/hyperframes` couvre le motion design HTML/CSS/JS sous licence Apache-2.0.
- **Remotion** : uniquement lorsque l'utilisateur demande explicitement React / Remotion.

## 2. Licence commerciale Remotion (obligatoire à vérifier)
- `@remotion/cli` et `@remotion/mcp` sont soumis à la **Remotion License** (non open-source pour les entreprises).
- Gratuit pour les particuliers et entreprises de **3 salariés ou moins**.
- **Licence entreprise payante obligatoire** au-delà de 3 salariés (même pour usage interne).

## 3. Documentation officielle à jour (sans redistribution)
- Interroger le serveur MCP épinglé **`remotion-documentation`** (`@remotion/mcp@4.0.539`), configuré par `video-kit install`.
- Pour obtenir la skill upstream directement chez Remotion (installation directe utilisateur, non redistribuée par ce kit) :
  - `npx skills add remotion-dev/skills` ou `npx remotion skills add` (en vérifiant les termes du dépôt cible).

## 4. Garde-fous du kit sur un projet Remotion
1. **Télémétrie coupée** : conserver `REMOTION_DISABLE_TELEMETRY=1` (vérifié par `video-kit doctor`).
2. **Coûts** : ne jamais appeler de service TTS/vidéo payant (ElevenLabs, Lambdas cloud) sans budget (`video-kit budget`) ni accord humain explicite.
3. **Voix & médias** : utiliser une voix publiable vérifiée (`video-kit voix fournisseurs`) et vérifier les droits des médias importés.
4. **Rendu déterministe** : vérifier la durée, les FPS exacts, le format `yuv420p` et la sonie `-14 LUFS` avec :
   - `video-kit qc <export.mp4> --brief <youtube|shorts|tiktok> [--srt <fichier.srt>] [--commercial]`
   - puis inspection visuelle par `watch-video`.
