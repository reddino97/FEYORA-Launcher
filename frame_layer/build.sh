#!/usr/bin/env bash
# Compila i ganci che disegnano l'HUD di FEYORA Legacy dentro i giochi:
#   frame_layer/build.sh CARTELLA [64] [32]
# I giochi a 32 bit richiedono un compilatore con -m32; senza, usano la finestra.
# Dopo una modifica a hud.vert o hud.frag: frame_layer/build.sh --shaders (serve glslc).
set -euo pipefail

SOURCE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [[ "${1:-}" == --shaders ]]; then
  {
    echo "/* Generato da build.sh --shaders: non modificare. */"
    for stage in vert frag; do
      echo "static const uint32_t hud_$stage[] = {"
      glslc -O --target-env=vulkan1.0 -mfmt=num "$SOURCE/hud.$stage" -o -
      echo "};"
    done
  } > "$SOURCE/hud_spirv.h"
  exit
fi

OUTPUT="${1:?cartella di destinazione}"
shift
mkdir -p "$OUTPUT"
for bits in "${@:-64}"; do
  for part in vulkan gl; do
    # Una glibc piu' vecchia di quella di chi compila deve poterli caricare: niente DT_RELR,
    # e nessun'altra libreria. I nomi interni restano nascosti al gioco.
    "${CC:-cc}" ${CFLAGS:-} "-m$bits" -std=gnu11 -O2 -fPIC -shared -fvisibility=hidden -Wall -Wextra \
      -Wl,-z,nopack-relative-relocs -Wl,--as-needed -Wl,--no-undefined \
      -o "$OUTPUT/libfeyora_frame_$part.$bits.so" "$SOURCE/frame_$part.c" -ldl -lpthread
  done
done
