#!/usr/bin/env bash
# Kit montage vidéo pour Claude Code — installation (macOS Apple Silicon/Intel, Linux).
#
#   ./install.sh                      → profil « complet » (comme avant : tout, Blender et OBS compris)
#   ./install.sh --no-extras          → profil « standard » (ancien comportement de --no-extras)
#   ./install.sh --profil minimal     → minimal | standard | montage | motion | audio | analyse | ia | complet
#   ./install.sh --dry-run            → afficher le plan sans rien modifier
#   ./install.sh --oui                → accepter l'installation de Homebrew sans question
#
# Ce script ne fait qu'amorcer : il s'assure que Homebrew (macOS) et Python 3.9+ sont là, puis délègue à
# `bin/video-kit install`, qui est idempotent, vérifie chaque composant, journalise tout pour
# `video-kit rollback` et sort avec un code non nul si un composant obligatoire échoue.
set -euo pipefail

KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARGS=()
ASSUME_YES=0
DRY_RUN=0
for a in "$@"; do
  case "$a" in
    --no-extras) ARGS+=(--profil standard) ;;
    --oui|--yes) ASSUME_YES=1 ;;
    --dry-run) DRY_RUN=1; ARGS+=("$a") ;;
    *) ARGS+=("$a") ;;
  esac
done

err() { printf '\n✗ %s\n' "$1" >&2; }

# 1. Homebrew (macOS) ------------------------------------------------------------
find_brew() {
  local b
  for b in "$(command -v brew 2>/dev/null || true)" /opt/homebrew/bin/brew /usr/local/bin/brew /home/linuxbrew/.linuxbrew/bin/brew; do
    if [[ -n "$b" && -x "$b" ]]; then echo "$b"; return 0; fi
  done
  return 1
}

if [[ "$(uname -s)" == "Darwin" ]]; then
  if [[ "$(uname -m)" == "x86_64" ]]; then
    echo "⚠ Mac Intel détecté : Homebrew ne publie plus de binaires précompilés pour Intel ;"
    echo "  ffmpeg et whisper-cpp seront compilés depuis les sources (long). Voir docs/INSTALLATION.md."
  fi
  if ! BREW="$(find_brew)"; then
    if [[ $DRY_RUN == 1 ]]; then
      echo "→ Homebrew absent : il serait installé (installation privilégiée, mot de passe Mac demandé)."
    else
      echo "Homebrew est nécessaire. Son installateur officiel demande le mot de passe administrateur du Mac."
      if [[ $ASSUME_YES != 1 ]]; then
        if [[ ! -t 0 ]]; then
          err "Lancer ce script dans le Terminal (pour saisir le mot de passe), ou ajouter --oui."
          exit 2
        fi
        read -r -p "Installer Homebrew maintenant ? [o/N] " rep
        [[ "$rep" =~ ^[oOyY] ]] || { err "Installation annulée."; exit 1; }
      fi
      /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
      BREW="$(find_brew)" || { err "Homebrew introuvable après installation."; exit 2; }
    fi
  fi
  if [[ -n "${BREW:-}" ]]; then
    eval "$("$BREW" shellenv)"   # /opt/homebrew (Apple Silicon) ou /usr/local (Intel)
  fi
elif BREW="$(find_brew)"; then
  eval "$("$BREW" shellenv)"
fi

# 2. Python 3.9+ pour video-kit ---------------------------------------------------------------
PY=""
for cand in "$(command -v python3 2>/dev/null || true)" /usr/bin/python3; do
  if [[ -n "$cand" && -x "$cand" ]] && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
    PY="$cand"; break
  fi
done
if [[ -z "$PY" ]]; then
  if [[ "$(uname -s)" == "Darwin" ]]; then
    err "Python 3.9+ introuvable : lancer « xcode-select --install », puis relancer ./install.sh."
  else
    err "Python 3.9+ introuvable : installer le paquet python3 de la distribution, puis relancer ./install.sh."
  fi
  exit 2
fi

# 3. Installation proprement dite ----------------------------------------------------------
export VIDEO_KIT_PYTHON="$PY"
exec "$KIT_DIR/bin/video-kit" install ${ARGS[@]+"${ARGS[@]}"}
