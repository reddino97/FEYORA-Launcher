#!/usr/bin/env bash
# FEYORA Legacy dal codice sorgente: sul desktop, con l'overlay ma senza Gamescope.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [[ -z "${DISPLAY:-}" ]]; then
  echo "Serve un desktop con X11 o Xwayland: DISPLAY non è impostato." >&2
  exit 1
fi
# I ganci che mettono l'HUD dentro i giochi. Senza compilatore resta in una finestra.
if [[ -z "$(find "$ROOT/build/frame/libfeyora_frame_vulkan.64.so" -newer "$ROOT/frame_layer/frame_vulkan.c" \
      -newer "$ROOT/frame_layer/frame_gl.c" -newer "$ROOT/frame_layer/frame_shared.h" 2>/dev/null)" ]]; then
  "$ROOT/frame_layer/build.sh" "$ROOT/build/frame" 64 ||
    echo "Ganci non compilati (servono un compilatore C e vulkan-headers): HUD in una finestra." >&2
  "$ROOT/frame_layer/build.sh" "$ROOT/build/frame" 32 2>/dev/null ||
    echo "Ganci a 32 bit non compilati: nei giochi a 32 bit l'HUD sta in una finestra." >&2
fi
# WAYLAND_DISPLAY vuoto, e non tolto, fa usare X11 anche a cio' che apre FEYORA: l'overlay
# riconosce solo quelle finestre.
exec env FEYORA_LEGACY=1 WAYLAND_DISPLAY= GDK_BACKEND=x11 "${PYTHON:-python3}" "$ROOT/main.py" "$@"
