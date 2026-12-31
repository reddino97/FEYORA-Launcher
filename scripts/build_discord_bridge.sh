#!/usr/bin/env bash
# Compila il collegamento facoltativo al Discord Social SDK (lista amici) in build/discord.
# Il pacchetto di Discord resta fuori dal progetto: vedi DISCORD_SOCIAL_SDK.md.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
VERSION=1.11.25943
SDK="${DISCORD_SOCIAL_SDK_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/discord-social-sdk/$VERSION/discord_social_sdk}"
if [[ "${1:-}" == --sdk ]]; then     # dice solo dove si aspetta l'SDK
  echo "$SDK"
  exit
fi
OUTPUT="${1:-$ROOT/build/discord}"

if [[ ! -f "$SDK/include/discordpp.h" || ! -f "$SDK/lib/release/libdiscord_partner_sdk.so" ]]; then
  echo "Discord Social SDK non trovato in $SDK" >&2
  exit 3
fi
mkdir -p "$OUTPUT"
"${CXX:-c++}" -std=c++20 -O2 -fPIC -shared -fvisibility=hidden -static-libstdc++ -static-libgcc \
  -I"$SDK/include" -o "$OUTPUT/libfeyora_discord.so" "$ROOT/discord_social_bridge.cpp" \
  -L"$SDK/lib/release" -ldiscord_partner_sdk -pthread -Wl,-rpath,'$ORIGIN' -Wl,--no-undefined
install -m755 "$SDK/lib/release/libdiscord_partner_sdk.so" "$OUTPUT/"
install -m644 "$SDK/License-Notices.txt" "$OUTPUT/Discord-SDK-License-Notices.txt"
echo "Collegamento a Discord compilato in $OUTPUT"
