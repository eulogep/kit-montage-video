# Rust dans Video Agent OS : profil, audit, pilote (P10)

Ce document réunit l'architecture, les mesures, la compatibilité et la sécurité du volet Rust
(au lieu de quatre fichiers `RUST_*` séparés). Règle de départ : Rust n'entre dans le kit que là où un gain
**mesuré** le justifie ; une fonction qui marche n'est jamais réécrite seulement pour changer de langage ;
toute partie Rust garde un repli Python, et l'installation `pip`/`pipx` sans compilateur reste possible.

## 1. Protocole fixé AVANT les mesures (2026-12-10, 19:33)

Seuils d'adoption, écrits avant la première mesure du pilote et non modifiés ensuite :

| Critère | Seuil |
|---|---|
| Gain sur l'opération (médiane, build `--release`) | ≥ 30 % par rapport au **meilleur** Python (actuel ou optimisé) |
| Gain sur le **workflow complet** d'une vidéo | ≥ 5 % du temps total, sinon l'intégration n'apporte rien de perceptible |
| Exactitude | sortie identique à l'octet près, ou écart borné et documenté (PCM : ≤ 1 LSB) |
| Variance | P95 ≤ 1,5 × médiane (sinon la mesure est refaite) |
| Mémoire | RSS de crête ≤ celle du Python |
| Coût | aucune dépendance obligatoire ; build hors ligne ; repli Python automatique |

Mesure : 7 exécutions (1 d'échauffement exclue) par variante ; médiane et P95 ; RSS de crête via
`/usr/bin/time -l` ; même machine (Apple M1, 8 cœurs, 16 Go), même entrée, un seul banc à la fois.
Décision : **adopter** seulement si tous les seuils sont tenus ; sinon REA de rejet (avec les chiffres) et
le prototype reste hors du chemin d'exécution.

## 2. Profil du workflow réel (avant tout choix de pilote)

Extrait « dissonance » (24 s de film, 4 répliques), Mac M1, une étape à la fois :

| Étape | Moteur | Temps | Part |
|---|---|---|---|
| Voix des 4 répliques (`animation voix --adn`) | Qwen3-TTS, MLX (Metal) | 50,4 s | 58 % |
| Rendu image par image, 720 images, 3 navigateurs | Chrome (canvas, PNG) + x264 | 17,7 s | 21 % |
| Horodatage des mots | Whisper large-v3-turbo, MLX | 11,3 s | 13 % |
| Normalisation −14 LUFS | ffmpeg | 2,6 s | 3 % |
| Lit musical procédural | **Python pur** (`sfx.music`) | 2,1 s | 2,4 % |
| QC | ffmpeg | 1,5 s | 2 % |
| Critique avancée (profil de mouvement) | ffmpeg + Python | 0,5 s | < 1 % |
| Enveloppes de bouche (4 pistes) | Python pur | 0,13 s | < 1 % |
| Plan du Director | Python pur | 0,1 s | < 1 % |

Lecture : 92 % du temps est dans des moteurs natifs déjà optimisés (MLX, Chrome, ffmpeg). Les remplacer reviendrait
à réécrire un composant qui fonctionne (exclu). Le plus gros calcul en **Python pur** est le lit musical : c'est le
seul candidat honnête pour un pilote, et il borne d'avance le gain possible sur le workflow à ≈ 2,4 % (plafond
même si Rust était infiniment rapide).

## 3. Audit des dépôts candidats (API GitHub, 2026-12-10)

Licence = fichier de licence lu quand GitHub n'identifie pas la licence. « Actif » = dernier push ≤ 2 mois.

| Dépôt | Licence | État | Pertinence pour le kit |
|---|---|---|---|
| software-mansion/smelter | **propriétaire** : hors ligne permissif, mais **intégration dans un logiciel distribué interdite** sans licence commerciale (dès 1 000 $/mois) ; temps réel limité | actif | **exclu** (le kit est distribué) |
| OrellBuehler/kerf | **PolyForm Noncommercial 1.0** | actif | **exclu** (chaîne monétisable) |
| zmwangx/rust-ffmpeg | WTFPL (lie FFmpeg : LGPL/GPL selon le build) | actif | non : le kit appelle déjà ffmpeg en processus |
| GStreamer/gstreamer-rs | MIT/Apache-2.0 (GStreamer : LGPL) | actif | non : pas de pipeline GStreamer |
| gausian-AI/Gausian_native_editor | Apache-2.0 | dernier push 2026-07 | non : application de montage complète |
| dromara/rsmedia | BSD-3 | actif | non : surcouche ffmpeg |
| gfx-rs/wgpu | Apache-2.0/MIT | actif | plus tard : rendu GPU hors navigateur (réécriture du runtime, exclue aujourd'hui) |
| gfx-rs/naga | Apache-2.0/MIT | **archivé** (fusionné dans wgpu) | non |
| bevyengine/bevy | MIT/Apache-2.0 | actif | non : moteur de jeu, trop gros pour des scènes 2D |
| linebender/vello | Apache-2.0/MIT | actif | plus tard : rasterisation 2D GPU (même réserve que wgpu) |
| linebender/resvg (ex RazrFalcon) | Apache-2.0/MIT | actif | possible : SVG → image sans navigateur |
| image-rs/image | MIT/Apache-2.0 | actif | possible si un traitement d'image Python devient un goulot |
| pdeljanov/Symphonia | MPL-2.0 | actif | non : ffmpeg décode déjà |
| ejmahler/RustFFT | MIT/Apache-2.0 | actif | possible pour l'analyse audio |
| HEnquist/rubato | MIT/Apache-2.0 | actif | non : ffmpeg rééchantillonne déjà |
| RustAudio/rodio, cpal | Apache-2.0 | actifs | non : pas de lecture audio en direct |
| RustAudio/dasp | MIT/Apache-2.0 | dernier push 2026-01 | possible pour du DSP (non nécessaire au pilote) |
| huggingface/candle, tracel-ai/burn, pykeio/ort, sonos/tract | Apache-2.0/MIT | actifs | non : la voix et Whisper tournent déjà sur MLX (Metal) ; aucun portage Qwen3-TTS connu ; non mesuré |
| rayon, crossbeam, serde, clap (MIT/Apache-2.0) ; tokio, tracing (MIT) | voir colonne 1 | actifs | outils de base si un module Rust est adopté |
| rusqlite | MIT | actif | non : aucun besoin identifié |
| BLAKE3-team/BLAKE3 | Apache-2.0/CC0 | actif | non : SHA-256 suffit (empreintes de provenance) |
| PyO3/pyo3, PyO3/maturin | Apache-2.0/MIT | actifs | voie d'intégration si un jour adopté (roue binaire facultative) |
| tauri-apps/tauri | Apache-2.0/MIT | actif | non : le Studio est une page locale sans dépendance |
| wasm-bindgen (déplacé vers l'organisation wasm-bindgen) | Apache-2.0/MIT | actif | possible plus tard : code Rust dans le runtime navigateur |
| criterion.rs, proptest, cargo-fuzz, cargo-deny | Apache-2.0/MIT | actifs (criterion : 2026-04) | outillage de banc, de test et d'audit si adoption |

Le pilote n'utilise **aucune** de ces dépendances : bibliothèque standard seulement (build hors ligne, rien à
auditer au-delà de la chaîne officielle).

## 4. Pilote réel : lit musical en Rust (`rust/pilote-dsp/`)

- Crate `vk-pilote-dsp` (bibliothèque standard seulement, `cargo build --release --offline`, binaire de 402 Ko),
  portage **fidèle** de `sfx.music` : mêmes formules, même ordre des opérations flottantes, même quantification.
- Trois variantes mesurées par `rust/pilote-dsp/bench/bench.py` (protocole §1) : Python d'origine, Python optimisé
  (constantes hors de la boucle, mêmes formules), Rust. Résultats bruts : `docs/benchmarks/p10-rust-pilote.json`.
- Chaîne : rustc/cargo 1.100.1 (rustup, profil minimal, sans sudo, sans modifier le profil du shell ; 469 Mo).

| Charge | Python d'origine | Python optimisé | Rust (release) |
|---|---|---|---|
| 24 s de musique (médiane / P95) | 2,109 s / 2,253 s | 1,351 s / 1,537 s | **0,070 s / 0,092 s** |
| RSS de crête | 69 Mo | 108,5 Mo | 10,2 Mo |
| 5 min de musique (médiane / P95) | 22,952 s / 25,203 s | 13,391 s / 13,680 s | **0,651 s / 0,659 s** |
| RSS de crête | 606 Mo | 1 097 Mo | 107,6 Mo |
| Sortie | référence | **identique à l'octet** | **identique à l'octet** |

(7 mesures après 1 échauffement ; le temps inclut le démarrage du processus. Pendant la charge de 24 s, deux
commandes légères — 0,1 s chacune — ont tourné en parallèle ; la charge de 5 min a tourné seule.)

### Confrontation aux seuils fixés d'avance

| Critère | Seuil | Mesure | Tenu ? |
|---|---|---|---|
| Gain sur l'opération vs meilleur Python | ≥ 30 % | 94,8 % (24 s) ; 95,1 % (5 min) | oui |
| Exactitude | identique ou ≤ 1 LSB | identique à l'octet | oui |
| Variance | P95 ≤ 1,5 × médiane | ≤ 1,31 × | oui |
| Mémoire | RSS ≤ Python | 108 Mo contre 606 Mo | oui |
| **Gain sur le workflow complet** | **≥ 5 %** | extrait de 24 s : 2,04 s sur ≈ 86 s = **2,4 %** ; film de 5 min : 22,3 s sur au moins 528 s (voix mesurée des 48 répliques 505,7 s + musique), soit **≤ 4,2 %**, en réalité moins (rendu, Whisper, QC en plus) | **non** |

### Décision (REA-017) : intégration Rust **rejetée** pour l'instant
Le pilote prouve que Rust est exact et ~20 fois plus rapide que le meilleur Python sur ce calcul, mais ce calcul
pèse trop peu dans une vidéo : le gain perçu resterait sous le seuil, pour le prix d'un compilateur ou d'une roue
binaire par plateforme. Le prototype reste **hors du chemin d'exécution** (`rust/pilote-dsp/`, non construit par
l'installation ni par la CI) pour être remesuré si un goulot Python plus lourd apparaît.

Retombée adoptée sans Rust : la variante **Python optimisée** remplace `sfx.music` (même sortie à l'octet,
5 min de musique en 13,55 s au lieu de 22,95 s, même RSS de 606 Mo une fois la quantification gardée en flux).

## 5. Compatibilité et sécurité

- **Compatibilité** : aucune partie Rust n'est requise ; `pip`/`pipx` et l'installation restent en pur Python
  (3.9+) ; le test qui compare Rust et Python est ignoré si le binaire n'est pas compilé.
- **Sécurité** : zéro dépendance tierce (rien à passer à `cargo-deny`) ; aucun code `unsafe` ; entrée = arguments de
  la ligne de commande seulement ; aucune entrée réseau. L'installeur rustup a été téléchargé dans un dossier isolé
  depuis `https://sh.rustup.rs` (TLS 1.2 imposé) et exécuté sans droits d'administrateur.
- **Retirer la chaîne Rust** : `rustup self uninstall` (supprime `~/.rustup` et `~/.cargo`) ; rien d'autre n'en dépend.

## 6. Quand réévaluer
- si un calcul en Python pur dépasse 10 % du temps d'une vidéo (le profil §2 se refait en une commande par étape) ;
- si le rendu quitte le navigateur (wgpu/vello) : décision d'architecture distincte, avec sa propre REA ;
- si l'outillage voix/transcription quitte MLX.
