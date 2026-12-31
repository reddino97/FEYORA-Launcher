#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
OUTPUT="$ROOT/build/gamescope-vulkan"

if ! command -v c++ >/dev/null 2>&1; then
  echo "Serve un compilatore C++ (c++)." >&2
  exit 1
fi
if [[ ! -f /usr/include/vulkan/vulkan.h || ! -f /usr/include/vulkan/vk_layer.h ||
      ! -f /usr/include/GL/gl.h || ! -f /usr/include/GL/glx.h ]]; then
  echo "Header Vulkan/OpenGL mancanti. Su Arch/CachyOS: sudo pacman -S vulkan-headers libglvnd" >&2
  exit 1
fi

mkdir -p "$OUTPUT"
c++ -std=c++20 -O2 -fPIC -shared -Wall -Wextra \
  -Wno-missing-field-initializers \
  -o "$OUTPUT/libfeyora_gamescope_hud.so" \
  "$ROOT/vulkan_layer/feyora_vulkan_layer.cpp" \
  -ldl
c++ -std=c++20 -O2 -fPIC -shared -Wall -Wextra \
  -o "$OUTPUT/libfeyora_gamescope_glx.so" \
  "$ROOT/vulkan_layer/feyora_glx_hook.cpp" \
  -lGL -ldl
cp "$ROOT/vulkan_layer/VK_LAYER_FEYORA_gamescope_hud.json" \
  "$OUTPUT/VK_LAYER_FEYORA_gamescope_hud.json"
echo "Layer Vulkan FEYORA compilato in $OUTPUT"
