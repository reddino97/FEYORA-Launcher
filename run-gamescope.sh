#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PYTHON="${PYTHON:-python3}"
LAYER_DIR="${FEYORA_GAMESCOPE_LAYER_DIR:-$ROOT/build/gamescope-vulkan}"
LAYER_NAME="VK_LAYER_FEYORA_gamescope_hud"
# L'overlay e' una finestra di Gamescope. Con 1 si usa invece il vecchio renderer
# Vulkan/GLX, che disegna dentro il processo del gioco.
ENABLE_VULKAN_HUD="${FEYORA_ENABLE_VULKAN_HUD_LAYER:-0}"
GAMESCOPE_BACKEND="${FEYORA_GAMESCOPE_BACKEND:-wayland}"

APP_COMMAND=()
if [[ -n "${FEYORA_APPIMAGE_EXECUTABLE:-}" ]]; then
  if [[ ! -x "$FEYORA_APPIMAGE_EXECUTABLE" ]]; then
    echo "Eseguibile FEYORA AppImage non trovato: $FEYORA_APPIMAGE_EXECUTABLE" >&2
    exit 1
  fi
  APP_COMMAND=("$FEYORA_APPIMAGE_EXECUTABLE")
else
  if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Interprete Python non trovato: $PYTHON" >&2
    exit 1
  fi
  APP_COMMAND=("$PYTHON" "$ROOT/main.py")
fi

if ! command -v gamescope >/dev/null 2>&1; then
  echo "Gamescope non è installato o non è nel PATH." >&2
  exit 1
fi
if [[ "$ENABLE_VULKAN_HUD" == "1" ]]; then
  if [[ ! -f "$LAYER_DIR/libfeyora_gamescope_hud.so" ||
        ! -f "$LAYER_DIR/libfeyora_gamescope_glx.so" ||
        ! -f "$LAYER_DIR/$LAYER_NAME.json" ]]; then
    echo "Layer Vulkan FEYORA non compilato. Esegui: bash build-gamescope-vulkan-layer.sh" >&2
    exit 1
  fi
fi
if [[ -z "${XDG_RUNTIME_DIR:-}" ]]; then
  echo "XDG_RUNTIME_DIR non è impostato nella sessione desktop." >&2
  exit 1
fi

SCREEN=(-f)
if [[ "${FEYORA_GAMEMODE:-0}" == "1" ]]; then
  # Modalità gioco: Gamescope comanda il monitor, con la risoluzione che aveva sul desktop.
  read -r OUTPUT WIDTH HEIGHT RATE <<< "${FEYORA_GAMEMODE_MONITOR:-}"
  SCREEN=(--hide-cursor-delay 3000)
  if [[ "${HEIGHT:-0}" -gt 0 ]]; then
    SCREEN+=(-O "$OUTPUT" -W "$WIDTH" -H "$HEIGHT" -w "$WIDTH" -h "$HEIGHT")
    [[ "${RATE:-0}" -gt 0 ]] && SCREEN+=(-r "$RATE")
  fi
else
  # Serve anche a chi da qui passera' alla modalità gioco.
  FEYORA_DESKTOP_MONITOR="$(sh "$ROOT/linux_session/monitor.sh")"
  export FEYORA_DESKTOP_MONITOR
  read -r _ WIDTH HEIGHT _ <<< "$FEYORA_DESKTOP_MONITOR"
  if [[ -n "${HEIGHT:-}" ]]; then
    SCREEN+=(-w "$WIDTH" -h "$HEIGHT")
    echo "Risoluzione Gamescope rilevata: ${WIDTH}x${HEIGHT}"
  else
    echo "Risoluzione non rilevata con xrandr; Gamescope userà il suo default." >&2
  fi
fi

# Gamescope non eredita la tastiera del desktop: senza dirlo, sarebbe sempre quella americana.
if [[ -z "${XKB_DEFAULT_LAYOUT:-}" ]]; then
  read -r LAYOUT VARIANT <<< "$(sh "$ROOT/linux_session/keyboard.sh")" || true
  if [[ -n "${LAYOUT:-}" ]]; then
    export XKB_DEFAULT_LAYOUT="$LAYOUT" XKB_DEFAULT_VARIANT="${VARIANT:-}"
  fi
fi

export FEYORA_GAMESCOPE_SESSION=1
if [[ -z "${FEYORA_APPIMAGE_EXECUTABLE:-}" ]]; then
  export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
fi
export FEYORA_HUD_STATE_PATH="${FEYORA_HUD_STATE_PATH:-$XDG_RUNTIME_DIR/feyora-vulkan-hud-state}"

ORIGINAL_VK_INSTANCE_LAYERS="${VK_INSTANCE_LAYERS:-}"
ORIGINAL_VK_ADD_LAYER_PATH="${VK_ADD_LAYER_PATH:-}"
ORIGINAL_LD_PRELOAD="${LD_PRELOAD:-}"
# Gamescope rimuove WAYLAND_DISPLAY, ma GTK ripiega su wayland-0 (il desktop) e la
# finestra di FEYORA si aprirebbe fuori da Gamescope. Il valore vuoto lo impedisce.
CHILD_ENV=(env "WAYLAND_DISPLAY=")
# Gamescope si dichiara desktop, e xdg-open passerebbe ogni indirizzo a Steam.
if [[ -n "${XDG_CURRENT_DESKTOP:-}" ]]; then
  CHILD_ENV+=("XDG_CURRENT_DESKTOP=$XDG_CURRENT_DESKTOP")
fi
if [[ "$ENABLE_VULKAN_HUD" == "1" ]]; then
  CHILD_ENV+=("VK_ADD_LAYER_PATH=$LAYER_DIR${ORIGINAL_VK_ADD_LAYER_PATH:+:$ORIGINAL_VK_ADD_LAYER_PATH}")
  CHILD_ENV+=("VK_INSTANCE_LAYERS=${ORIGINAL_VK_INSTANCE_LAYERS:+$ORIGINAL_VK_INSTANCE_LAYERS:}$LAYER_NAME")
  CHILD_ENV+=("LD_PRELOAD=${ORIGINAL_LD_PRELOAD:+$ORIGINAL_LD_PRELOAD:}$LAYER_DIR/libfeyora_gamescope_glx.so")
elif [[ -n "$ORIGINAL_VK_INSTANCE_LAYERS" ]]; then
  CHILD_ENV+=("VK_INSTANCE_LAYERS=$ORIGINAL_VK_INSTANCE_LAYERS")
fi
if [[ "$ENABLE_VULKAN_HUD" != "1" && -n "$ORIGINAL_VK_ADD_LAYER_PATH" ]]; then
  CHILD_ENV+=("VK_ADD_LAYER_PATH=$ORIGINAL_VK_ADD_LAYER_PATH")
fi
if [[ "$ENABLE_VULKAN_HUD" != "1" && -n "$ORIGINAL_LD_PRELOAD" ]]; then
  CHILD_ENV+=("LD_PRELOAD=$ORIGINAL_LD_PRELOAD")
fi
CHILD_ENV+=("FEYORA_GAMESCOPE_HUD_LAYER=$ENABLE_VULKAN_HUD")

if [[ "${FEYORA_GAMEMODE_ALONE:-0}" == "1" ]]; then
  # Senza GNOME: portali e portachiavi, che avvia il sistema, devono aprirsi qui dentro.
  # shellcheck disable=SC2016
  CHILD_ENV+=(sh -c 'dbus-update-activation-environment --systemd DISPLAY WAYLAND_DISPLAY \
    XDG_CURRENT_DESKTOP XDG_SESSION_TYPE XDG_SESSION_ID; exec "$@"' sh)
fi

trap 'rm -f -- "$FEYORA_HUD_STATE_PATH"' EXIT
gamescope --backend "$GAMESCOPE_BACKEND" "${SCREEN[@]}" -- \
  "${CHILD_ENV[@]}" "${APP_COMMAND[@]}"
