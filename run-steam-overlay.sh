#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [[ -n "${FEYORA_GAMESCOPE_LAYER_DIR:-}" ]]; then
  LAYER_DIR="$FEYORA_GAMESCOPE_LAYER_DIR"
elif [[ -f "$ROOT/../../lib/FEYORA/gamescope-vulkan/libfeyora_gamescope_hud.so" ]]; then
  LAYER_DIR="$ROOT/../../lib/FEYORA/gamescope-vulkan"
else
  LAYER_DIR="$ROOT/build/gamescope-vulkan"
fi
LAYER_NAME="VK_LAYER_FEYORA_gamescope_hud"

if [[ ! -f "$LAYER_DIR/libfeyora_gamescope_hud.so" ||
      ! -f "$LAYER_DIR/libfeyora_gamescope_glx.so" ||
      ! -f "$LAYER_DIR/$LAYER_NAME.json" ]]; then
  echo "Renderer FEYORA non compilato. Esegui: bash build-gamescope-vulkan-layer.sh" >&2
  exit 1
fi
if [[ -z "${XDG_RUNTIME_DIR:-}" ]]; then
  echo "XDG_RUNTIME_DIR non è impostato nella sessione desktop." >&2
  exit 1
fi
if (($# == 0)); then
  steam_command="$(command -v steam || true)"
  if [[ -z "$steam_command" ]]; then
    echo "Steam non è nel PATH." >&2
    exit 1
  fi
  set -- "$steam_command" -tenfoot
fi
if pgrep -u "$UID" -f '/steam( |$)' >/dev/null 2>&1; then
  echo "Steam è già in esecuzione. Esci completamente da Steam e riavvialo con questo script." >&2
  exit 1
fi

export FEYORA_HUD_STATE_PATH="${FEYORA_HUD_STATE_PATH:-$XDG_RUNTIME_DIR/feyora-vulkan-hud-state}"
export VK_LAYER_PATH="$LAYER_DIR${VK_LAYER_PATH:+:$VK_LAYER_PATH}"
export VK_ADD_LAYER_PATH="$LAYER_DIR${VK_ADD_LAYER_PATH:+:$VK_ADD_LAYER_PATH}"
export VK_INSTANCE_LAYERS="${VK_INSTANCE_LAYERS:+$VK_INSTANCE_LAYERS:}$LAYER_NAME"
export LD_PRELOAD="${LD_PRELOAD:+$LD_PRELOAD:}$LAYER_DIR/libfeyora_gamescope_glx.so"

exec "$@"
