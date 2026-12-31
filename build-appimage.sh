#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PYTHON="${PYTHON:-python3}"
APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
CPP="${CXX:-c++}"
APPDIR_TEMPLATE="$ROOT/build/feyora-appimage.XXXXXX"

if ! command -v "$APPIMAGETOOL" >/dev/null 2>&1; then
  echo "appimagetool non trovato. Imposta APPIMAGETOOL al suo percorso." >&2
  exit 1
fi

cd "$ROOT"
"$PYTHON" -m pip install -r requirements.txt pyinstaller
"$PYTHON" -m PyInstaller --noconfirm --clean \
  --name FEYORA --windowed --add-data "$ROOT/static:static" \
  --distpath build/linux-dist --workpath build/linux-work \
  --specpath build/linux-work main.py

if ! command -v "$CPP" >/dev/null 2>&1; then
  echo "Serve un compilatore C++ ($CPP) per includere il layer Gamescope." >&2
  exit 1
fi
if [[ ! -f /usr/include/vulkan/vulkan.h || ! -f /usr/include/vulkan/vk_layer.h ||
      ! -f /usr/include/GL/gl.h || ! -f /usr/include/GL/glx.h ]]; then
  echo "Header Vulkan/OpenGL mancanti. Su Arch/CachyOS: sudo pacman -S vulkan-headers libglvnd" >&2
  exit 1
fi

STAGING="$(mktemp -d "$APPDIR_TEMPLATE")"
trap 'rm -rf -- "$STAGING"' EXIT
APPDIR="$STAGING/FEYORA.AppDir"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/feyora"
cp -a "$ROOT/build/linux-dist/FEYORA" "$APPDIR/usr/lib/FEYORA"
mkdir -p "$APPDIR/usr/lib/FEYORA/gamescope-vulkan"
"$CPP" -std=c++20 -O2 -fPIC -shared -Wall -Wextra \
  -Wno-missing-field-initializers \
  -o "$APPDIR/usr/lib/FEYORA/gamescope-vulkan/libfeyora_gamescope_hud.so" \
  "$ROOT/vulkan_layer/feyora_vulkan_layer.cpp" \
  -ldl
"$CPP" -std=c++20 -O2 -fPIC -shared -Wall -Wextra \
  -o "$APPDIR/usr/lib/FEYORA/gamescope-vulkan/libfeyora_gamescope_glx.so" \
  "$ROOT/vulkan_layer/feyora_glx_hook.cpp" \
  -lGL -ldl
cp "$ROOT/vulkan_layer/VK_LAYER_FEYORA_gamescope_hud.json" \
  "$APPDIR/usr/lib/FEYORA/gamescope-vulkan/"
install -Dm755 "$ROOT/packaging/linux/AppRun" "$APPDIR/AppRun"
install -Dm644 "$ROOT/packaging/linux/FEYORA.desktop" "$APPDIR/FEYORA.desktop"
install -Dm644 "$ROOT/static/icon.png" "$APPDIR/FEYORA.png"
install -Dm755 "$ROOT/run-gamescope.sh" "$APPDIR/usr/share/feyora/run-gamescope.sh"
install -Dm644 -t "$APPDIR/usr/share/feyora/linux_session" "$ROOT"/linux_session/*.sh
install -Dm755 "$ROOT/run-steam-overlay.sh" "$APPDIR/usr/share/feyora/run-steam-overlay.sh"

OUTPUT="$ROOT/dist/FEYORA-x86_64.AppImage"
mkdir -p "$ROOT/dist"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 \
  "$APPIMAGETOOL" "$APPDIR" "$OUTPUT"
echo "AppImage creato: $OUTPUT"
