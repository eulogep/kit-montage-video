# Banc vocal français local — résultats mesurés (2026-12-09)

Objectif : trouver une voix **locale, gratuite et publiable** pour les personnages pendant qu'ElevenLabs est
bloqué (compte non payé : aucune dépense, aucun contournement). Ce document ne contient que des mesures ; les
extraits audio, les voix de référence et les fichiers des personnages restent dans le projet privé
(`projets/voice-lab/`, jamais versionné).

## Protocole
- Machine : Apple M1, 16 Go, macOS 26.2. Runtime : mlx-audio 0.6.10 (MIT), Python 3.12.
- 12 phrases identiques pour chaque moteur : 10 phrases génériques `fr-01`…`fr-10` (courtes, longues, noms
  propres, nombres, dates, jargon technique, ponctuation expressive) + 2 répliques de personnages (projet privé).
- Intelligibilité mesurée automatiquement : transcription Whisper large-v3-turbo (MIT, local, `language="fr"`),
  puis WER (erreurs de mots) et CER (erreurs de caractères) contre le texte attendu, après normalisation
  (minuscules, ponctuation retirée).
- **Limite** : le WER mesure ce qu'un modèle de reconnaissance comprend, pas le naturel, l'émotion ni la qualité
  perçue. Il ne remplace pas l'écoute humaine (page d'écoute à l'aveugle prête dans le projet privé).

## Résultats

| Moteur | Licence | Audio total | Génération | Facteur temps réel | RAM résidente | WER moyen | CER moyen | Phrases sans erreur |
|---|---|---|---|---|---|---|---|---|
| `say` Thomas (macOS) | Apple §2.F : **non publiable** | 70,9 s | 9,7 s | 0,14 | — | 0,082 | 0,025 | 9/12 |
| Kokoro 82M, voix ff_siwis | Apache-2.0 / voix CC-BY-4.0 | 76,9 s | 12,7 s | 0,17 | ≈ 458 Mo | 0,081 | 0,022 | 7/12 |
| Qwen3-TTS 0.6B Base, clone d'une voix conçue | Apache-2.0 | 73,7 s | 118,4 s | 1,61 | ≈ 3,1 Go (pic d'empreinte ≈ 12,3 Go) | **0,051** | **0,020** | **10/12** |

Sans la phrase `fr-06` (jargon : « FFmpeg ebur128 … yuv420p », mal transcrite pour tous les moteurs, Whisper
compris) : WER moyen `say` 0,016 · Kokoro 0,040 · Qwen3 clone 0,007.

Facteur temps réel = temps de génération / durée d'audio (moins de 1 = plus rapide que le temps réel). La
première phrase Kokoro (1,73) inclut le préchauffage. Qwen3 : 1,42 à 1,67 par phrase, 2,87 sur la plus courte.
Voix de référence Qwen3 créée une fois par personnage avec Qwen3-TTS VoiceDesign 1.7B (Apache-2.0) à partir d'une
description écrite : ≈ 16 s par extrait de ≈ 7 s, ≈ 2,1 Go de RAM résidente.

### Erreurs observées
- Kokoro : « Imran » → « Un rang », « 2.6 » → « 2, si », « raw » → « RON », « LUFS » → « LUF ».
- `say` : « timeline » → « teamline », « LUFS » → « LUF ».
- Qwen3 clone : noms propres, nombres et dates corrects ; seule erreur hors `fr-06` : « importez » → « Importer ».
- Les trois moteurs échouent sur `fr-06` : prévoir le lexique de prononciation (`lexique_prononciation`) pour
  le jargon technique, quel que soit le moteur.

## Non testés (et pourquoi)
- Chatterbox multilingue (MIT) et VoxCPM2 (Apache-2.0) : téléchargement Hugging Face trop lent pendant la
  session (≈ 0,4 Mo/s sans authentification) ; à refaire avec le même protocole.
- Voxtral TTS, F5-TTS, Fish Speech S1-mini, XTTS-v2 : licences non commerciales (CC-BY-NC / CPML) → écartés
  pour une chaîne monétisée.
- OpenVoice V2 : pas de français.
- ElevenLabs : compte bloqué (paiement) ; rien n'a été dépensé.

## Conclusion provisoire
- **Qwen3-TTS clone** est intégré comme fournisseur local `qwen3-tts-mlx` (Apple Silicon) : meilleure
  intelligibilité mesurée, voix cohérente d'une réplique à l'autre (même référence), 0 €, licence compatible avec
  une publication. Coût : ≈ 1,6 × le temps réel et ≈ 3 Go de RAM (≈ 6 min de génération pour 4 min de voix).
- **Kokoro** reste le repli rapide pour les maquettes (10 fois plus rapide), avec un lexique pour les noms propres.
- **Aucune voix n'est validée pour la publication** tant que l'écoute humaine à l'aveugle (naturel, expression,
  adéquation au personnage) n'est pas faite : le routeur (`video-kit voix choisir --usage publication`) renvoie
  `VALIDATION_REQUISE` tant que l'échantillon n'a pas été validé dans l'ADN vocal.
