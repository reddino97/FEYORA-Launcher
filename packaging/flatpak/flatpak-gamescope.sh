#!/usr/bin/env bash
# Eseguito dal sistema: apre Gamescope e, al suo interno, il Flatpak di FEYORA.
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export FEYORA_FLATPAK_ID="$1"
if ! command -v gamescope >/dev/null 2>&1; then
  message="Per aprire FEYORA con l'overlay installa Gamescope sul sistema."
  echo "$message" >&2
  command -v notify-send >/dev/null 2>&1 && notify-send -a FEYORA -i "$FEYORA_FLATPAK_ID" FEYORA "$message"
  exit 1
fi
# L'unica parte di XDG_RUNTIME_DIR visibile anche dalla sandbox.
SHARED="$XDG_RUNTIME_DIR/app/$FEYORA_FLATPAK_ID"
mkdir -p "$SHARED"
export FEYORA_HUD_STATE_PATH="$SHARED/feyora-vulkan-hud-state"
export FEYORA_HOST_ENVIRONMENT="$SHARED/feyora-session-$$"
export FEYORA_APPIMAGE_EXECUTABLE="$HERE/flatpak-session.sh"
trap 'rm -f -- "$FEYORA_HOST_ENVIRONMENT"' EXIT
"$HERE/run-gamescope.sh"
