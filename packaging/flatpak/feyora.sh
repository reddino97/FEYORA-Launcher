#!/bin/sh
# Comando del Flatpak. FEYORA si apre in Gamescope, dove funziona l'overlay attuale; senza
# Gamescope, o con --window, si apre in una finestra normale.
set -eu

# Le cartelle sono quelle dell'utente, non quelle private della sandbox: il profilo e' lo
# stesso di FEYORA installato in altro modo e gli emulatori ritrovano la configurazione.
export XDG_DATA_HOME="${HOST_XDG_DATA_HOME:-$HOME/.local/share}"
export XDG_CONFIG_HOME="${HOST_XDG_CONFIG_HOME:-$HOME/.config}"
export XDG_CACHE_HOME="${HOST_XDG_CACHE_HOME:-$HOME/.cache}"
export FEYORA_DATA_DIR="${FEYORA_DATA_DIR:-$XDG_DATA_HOME/FEYORA/data}"
export FEYORA_GAMESCOPE_LAYER_DIR=/app/lib/feyora/gamescope-vulkan

if [ "${FEYORA_LEGACY:-}" = 1 ]; then    # FEYORA Legacy: niente Gamescope, sta sul desktop
  export FEYORA_FRAME_DIR=/app/lib/feyora/frame       # l'HUD dentro i giochi
  exec python3 /app/share/feyora/main.py "$@"
fi

mode=auto
case "${1:-}" in
  --gamescope) mode=gamescope; shift ;;
  --window) mode=window; shift ;;
esac
# Gia' dentro Gamescope (il nostro o quello di una sessione di gioco), senza Wayland o con
# altri argomenti non se ne apre un altro.
if [ "$mode" = auto ]; then
  if [ "$#" -gt 0 ] || [ -n "${FEYORA_GAMESCOPE_SESSION:-}" ] || [ -n "${GAMESCOPE_WAYLAND_DISPLAY:-}" ] ||
     [ -z "${WAYLAND_DISPLAY:-}" ] ||
     ! flatpak-spawn --host sh -c 'command -v gamescope' >/dev/null 2>&1; then
    mode=window
  fi
fi

if [ "$mode" != window ]; then
  files="$(sed -n 's/^app-path=//p' /.flatpak-info)"
  started="$(date +%s)"
  # Gamescope e' quello del sistema: si avvia fuori e riapre FEYORA al suo interno.
  code=0
  flatpak-spawn --host --watch-bus ${WAYLAND_DISPLAY:+"--env=WAYLAND_DISPLAY=$WAYLAND_DISPLAY"} \
    "--env=FEYORA_DATA_DIR=$FEYORA_DATA_DIR" \
    "$files/share/feyora/flatpak-gamescope.sh" "$FLATPAK_ID" || code=$?
  # Se Gamescope non riesce a partire, FEYORA deve aprirsi comunque.
  if [ "$mode" = gamescope ] || [ "$code" = 0 ] || [ "$(($(date +%s) - started))" -ge 5 ]; then
    exit "$code"
  fi
  echo "Gamescope non si e' avviato: FEYORA si apre in una finestra." >&2
fi
exec python3 /app/share/feyora/main.py "$@"
