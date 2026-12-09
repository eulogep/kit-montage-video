# Architecture

## Principe directeur
Claude Code reste l'interface. Le kit n'ajoute **pas** un second agent qui concurrencerait le routage natif des
skills : il ajoute (1) un outillage déterministe et testé (`video-kit`), (2) des manifestes qui décrivent les
capacités disponibles, (3) des règles globales pour Claude. Tout ce qui peut être calculé (installer, vérifier,
mesurer, contrôler, planifier) l'est par du code, pas par un modèle.

## État après P5

```
Claude Code ──lit──> ~/.claude/CLAUDE.md : bloc de règles du kit (argent, envois, vérité, originaux) — partout
     │               CLAUDE.md du dépôt : consignes détaillées quand on travaille dans le kit
     │
     ├─ demande ───> video-kit plan "<demande>" ──> capacités → skills à charger, outils manquants, coûts, vérifications
     │                                              (manifests/capabilities.json ; journalisé dans la mémoire)
     │
     ├─ charge ────> skills/ (10) ─┬─ HyperFrames v0.10.25 : hyperframes, hyperframes-cli, hyperframes-registry, media-use
     │                             │    (+ reverse-any-video, style-sampling : Pro, profil complet)
     │                             ├─ remotion-best-practices · youtube-marketing (amont)
     │                             └─ a-publier · watch-video (kit)
     │
     └─ exécute ──> ffmpeg, whisper-cli, yt-dlp, lanceur HyperFrames (CLI épinglé), Remotion, Blender
                    bin/video-kit ──> tools/video_kit/
                       installer · doctor · qc · bench · registry       (P0)
                       planner   · memory · brand · project             (P1)
                       timeline  · editing · captions · audio · workflows (P2)
                       colors    · generation · director                  (P3)
                       quality   · costs · sbom · packaging_tool          (P4)
                       dashboard                                          (P5)
                       core.run / trusted_which : programmes pris dans le PATH (0 shutil.which nu), groupe POSIX tué au timeout

manifests/  components.json (dépendances, versions, empreintes, domaines autorisés, profils, skills retirées)
            capabilities.json (28 capacités) · skills.json · skills-history.json · external-projects.json
            claude-rules.md · python/requirements.lock
packaging/  kit_build_backend.py (PEP 517 sans dépendance) · homebrew/video-kit.rb
~/.claude/video-kit/  state.json · memory.db · config.json (budget, seuils, plafonds) · espaces.json · tableau/ · marques/ · backups/ · cache/watch/ · benchmarks/
```

### Planificateur (`video-kit plan`)
Table de décision, pas un LLM. Étapes : mots-clés (sans accents, en début de mot ; mots-clés « faibles » seulement
faute de mieux) → exclusions (Remotion demandé écarte HyperFrames, sauf s'il est nommé) → capacités qui n'ont de
sens que dans un contexte (media-use, blocs du registre : seulement avec HyperFrames) → **blocage** de tout ce qui est
payant sans budget disponible et de tout ce qui envoie des médias sans `--autoriser-envoi`, avec l'alternative gratuite
→ contrôle qualité ajouté à toute production → skills, outils, composants manquants (vérification rapide sur la
machine, sans lancer de programme), matériel (modèle Whisper, accélération), étapes et vérifications.
Couverture : 21 scénarios testés. Mesure : instructions de skills prescrites, médiane 4 240 caractères contre
57 761 pour toutes les skills (docs/BENCHMARKS.md).

### Mémoire (`video-kit memoire`, `video-kit budget`)
SQLite local, sans dépendance. Tables : `memoires` (préférence, recette, style, correction, solution, rendu, projet,
note ; **source obligatoire**, validée ou non, projet), `erreurs` (signature normalisée commande + message ;
2 occurrences = boucle, code 3), `plans` (journal), `depenses`. Refus des octets nuls et du texte > 64 Kio : aucun média.
`oublier` efface réellement (VACUUM) ; `reinitialiser` déplace la base dans les sauvegardes ; export/import JSON qui
garde la provenance. Budget mensuel dans `config.json` (0 par défaut) ; les dépenses sont celles que l'on note : le kit
ne connaît aucun tarif et n'en invente pas.

### Identité de marque (`video-kit marque`)
`~/.claude/video-kit/marques/<slug>.json`, schéma validé (couleurs #RRGGBB, polices, logos, rythme, transitions,
sous-titres, sonie, interdits, exemples validés, provenance). Consommateurs : `appliquer` écrit le `design.md` que
HyperFrames lit à la racine d'un projet (format de ses presets) ; `qc --marque` applique sonie et limites de
sous-titres. Remplacement et suppression avec sauvegarde.

### Projet (`video-kit projet`)
```
projet/
  project.json   source de vérité (médias, empreintes SHA-256, probe, historique)
  raw/           originaux copiés en lecture seule (ou référencés) — jamais modifiés
  bronze/        dérivés recalculables : proxys 540p, audio 16 kHz mono
  silver/        décisions éditoriales (timeline, sous-titres corrigés)
  gold/          livrables, rapports qc
```
`verifier` recalcule les empreintes : c'est la garantie (la lecture seule est ignorée par certains disques, ex. exFAT).

### Montage non destructif (P2)
```
média (raw/ ou fichier) ──> editing : silences (ffmpeg silencedetect, seuil = milieu bruit/voix)
                            └─> mots (whisper.cpp -ml 1 -sow) ──> recalage sur l'énergie ──> hésitations / texte retouché
                     ──> Timeline (plans : média, entrée, sortie en images ; cadence exacte)
                            ├─> silver/<nom>.timeline.json · .otio · .edl · .fcpxml
                            ├─> captions : répliques → .srt · .vtt · .ass (style de marque) ; mots reportés sur le montage
                            └─> rendu ffmpeg (trim exact, mise au format, concat) ──> gold/<nom>.mp4 ──> qc
audio : mesurer · normaliser (2 passes) · debruiter (retard compensé) · ducking → toujours un nouveau fichier
```
Aucune écriture sur un original (`workflows.safe_dest`), aucun écrasement sans `--ecraser`, aucun envoi réseau.

### Réalisateur, couleurs, génération (P3)
```
brief.json + script.json (écrit par Claude/l'utilisateur) ──> verifier (durée, débit, chiffres sans source, interdits)
   ├─> storyboard.html (cartes échappées, vignettes)
   └─> rendre : par scène, empreinte → cache/<empreinte>.mp4 (visuel mis au format + voix `say` réplique par réplique)
          ──> Timeline (P2) ──> rendus/vNNN/ : film.mp4 (+ piste mov_text, marqueur « voix Apple »), .srt/.vtt/.ass,
              .otio/.edl/.fcpxml, rendu.json ──> ducking, loudnorm 2 passes ──> qc (+ palette de la marque)
retours.json : ouvert → à vérifier (scène modifiée) → clos (utilisateur) ; option mémoire « correction »
generation.py : workflow API ComfyUI + valeurs ──> authorise (local | https + confirmation + coût ≤ budget)
   ──> /prompt → /history → /view ──> fichiers + .provenance.json ; dépense estimée notée (même après échec)
colors.py : sRGB → Lab → CIEDE2000 ; pixels échantillonnés par ffmpeg ; contraste WCAG
```

### Industrialisation (P4)
```
quality.py : alignement cadence + AVTB (conteneurs différents) → VMAF + SSIM + PSNR en 1 décodage → qc --reference
bench.py   : répétitions + warmup → médiane, écart-type, IQR, CV%, instabilité · --comparer avant.json apres.json
costs.py   : supervision mensuelle (seuils d'alerte, plafonds projet, réconciliation factures) · coût par vidéo
             (SQLite + .provenance.json dédupliqués par prompt_id + temps de calcul local) · export CSV neutralisé
sbom.py    : CycloneDX 1.5 JSON (components.json + requirements.lock + skills live tree_hash + --provenance brew)
packaging  : pyproject.toml + backend PEP 517 sans dépendance (pip/pipx) + formule Homebrew · KIT_ROOT relocalisable
watch-video: rythme_audio (autocorrélation du flux d'énergie, 60–180 BPM, seuil d'amplitude anti-faux-positif)
```

### Interface (P5)
Trois niveaux étudiés (mission §13) :
1. **CLI interactive à menus** : écartée. Claude Code exécute les commandes sans terminal interactif ; un menu
   bloquerait l'agent. La CLI reste scriptable ; le résumé de `tableau` et son `--json` servent à Claude.
2. **Tableau de bord local** : retenu. Page HTML **statique**, régénérée par `video-kit tableau` : pas de serveur,
   pas de port, pas de JavaScript (CSP `default-src 'none'`), donc rien à exposer ni à maintenir en tâche de fond.
   Les données viennent des fichiers existants (`project.json`, `brief.json`, `script.json`, `rendus/*/rendu.json`,
   `retours.json`, `memory.db` ouverte seulement si elle existe, marques) : aucune nouvelle source de vérité, seule
   la liste `espaces.json` dit où regarder. Les « prochaines actions » sont des règles fixes (`collect_film`,
   `collect_project`, budget, mémoire, marques), chacune testée et vérifiée par mutation.
3. **Éditeur graphique** : non reconstruit. HyperFrames Studio couvre le motion (local) ; Resolve, Kdenlive et
   Final Cut reçoivent les exports OTIO/EDL/FCPXML ; OpenCut, en réécriture, n'offre pas encore d'import de
   timeline ni d'API. À revoir si cela change.

```
projet / realiser ──(chaque commande)──> espaces.json ──┐
tableau --dossier <racine> ──(découverte, 4 niveaux)────┤
                                                        ▼
               collect() : films · projets · budget · mémoire · marques · installation  (lecture seule)
                     ├─ to_text()  → terminal / Claude (actions groupées + commandes)     code 1 si bloquant
                     ├─ --json     → Claude, scripts
                     └─ to_html()  → ~/.claude/video-kit/tableau/index.html (statique, sans script)
```

### HyperFrames : version réellement exécutée
Les skills lancent le CLI par `skills/hyperframes/scripts/plugin-cli.mjs`, qui prend **la dernière version publiée**
sauf si `HYPERFRAMES_STANDALONE_CLI_VERSION` est défini. Le kit l'épingle (bloc du profil shell, valeur tirée de
`components.json`), désactive la télémétrie par variable **et** dans `~/.hyperframes/config.json` (sauvegardé,
rétabli par rollback), et met de côté les 7 skills retirées par l'amont si elles sont intactes.

## Cible (P2 → P5)
- **Compatibilité NLE** : import réel des exports dans Resolve, Kdenlive, Final Cut, Premiere avant toute revendication.
- **watch-video** : rythme musical ; OCR testé ; corpus réel autorisé pour mesurer la précision.
- **Boucle d'apprentissage** : correction humaine → `memoire ajouter --type correction` → recette validée, déjà
  proposée par `plan` (P2) ; reste à l'appliquer automatiquement après accord.
- **qc** de la marque : couleurs faites en P3 ; zones de sécurité restent à comparer à la charte.
- **Réalisateur** : voix publiable (Kokoro EN à brancher après installation testée ; voix FR sous licence à choisir
  à l'écoute) ; incrustation du texte à l'écran (ffmpeg-full ou motion).
- **Adaptateurs Codex / OpenCode** : seulement après installation testée dans ces outils (absents de la machine d'audit).
- Tableau de bord : fait en P5 (lecture seule). Éditeur intégré seulement si OpenCut ou un autre éditeur libre
  offre un import de timeline ou une API, ou si des monteurs montrent un besoin que les outils existants ne couvrent pas.

## Évolutions P6 → P8 (2026-12-09)
- **Gouvernance & continuité (`docs/EAES_EMP_REA.md`)** : `reliability.py` (EAES V4.3, `25/25`), `emp.py` (EMP V1.0), `jobs.py`, `hardware.py`.
- **Production Readiness (`docs/P6_PRODUCTION_READINESS.md`)** : `compliance.py` (`0` bloquant distribué), `voices.py`, `corpus.py`, `resolve.py`, `generation.py` durci, `qc.py` structuré.
- **Intelligence créative (`docs/P7_CREATIVE_INTELLIGENCE.md`)** : `reverse.py`, `beatsync.py`, `enhance.py`, veille étendue à 85 dépôts.
- **Studio professionnel (`docs/P8_PROFESSIONAL_STUDIO.md`)** : `studio.py` (`127.0.0.1` loopback + CSRF + Range), `workspace.py` (extension rétrocompatible `project.json`), `mcp_server.py` (7 outils métier étroits), `agents.py`, `validation.py`.
