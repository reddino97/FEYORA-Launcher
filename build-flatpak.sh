#!/usr/bin/env bash
# Crea dist/FEYORA.flatpak o, con --legacy, dist/FEYORA-Legacy.flatpak: lo stesso FEYORA, ma
# senza Gamescope, per i computer su cui non funziona. Richiede flatpak-builder, dal sistema o da Flathub:
#   flatpak install flathub org.flatpak.Builder org.gnome.Sdk//50
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
ID=org.feyora.Launcher
WORK="$ROOT/build/flatpak"
OUTPUT="$ROOT/dist/FEYORA.flatpak"
STATE="$WORK/state"                 # in comune: le dipendenze si scaricano una volta sola
MANIFEST="packaging/flatpak/$ID.yml"
LEGACY=0
if [[ "${1:-}" == --legacy ]]; then
  LEGACY=1
  ID=org.feyora.Legacy
  WORK="$ROOT/build/flatpak-legacy"
  OUTPUT="$ROOT/dist/FEYORA-Legacy.flatpak"
fi
SOURCE="$WORK/source"

if command -v flatpak-builder >/dev/null 2>&1; then
  BUILDER=(flatpak-builder)
elif flatpak info org.flatpak.Builder >/dev/null 2>&1; then
  BUILDER=(flatpak run "--filesystem=$ROOT" org.flatpak.Builder)
else
  echo "flatpak-builder non trovato: flatpak install flathub org.flatpak.Builder" >&2
  exit 1
fi

cd "$ROOT"
rm -rf -- "$SOURCE"
mkdir -p "$SOURCE" "$ROOT/dist"
for file in *.py; do
  case "$file" in
    build-*|gen_i18n.py|i18n_part*|test_*) ;;   # strumenti di sviluppo
    *) cp "$file" "$SOURCE/" ;;
  esac
done
cp -r --reflink=auto static vulkan_layer linux_session run-gamescope.sh "$SOURCE/"
cp packaging/flatpak/*.sh packaging/flatpak/*.desktop packaging/flatpak/*.xml "$SOURCE/"
# Elenco amici: facoltativo, si include solo se il Discord Social SDK e' sul computer.
SDK="${DISCORD_SOCIAL_SDK_ROOT:-$(scripts/build_discord_bridge.sh --sdk)}"
if [[ "${FEYORA_DISCORD_SOCIAL_ENABLED:-1}" != 0 && -f "$SDK/include/discordpp.h" ]]; then
  mkdir -p "$SOURCE/scripts" "$SOURCE/discord-sdk/lib/release"
  cp scripts/build_discord_bridge.sh "$SOURCE/scripts/"
  cp discord_social_bridge.cpp "$SOURCE/"
  cp -r "$SDK/include" "$SDK/License-Notices.txt" "$SOURCE/discord-sdk/"
  cp "$SDK/lib/release/libdiscord_partner_sdk.so" "$SOURCE/discord-sdk/lib/release/"
  echo "Elenco amici di Discord incluso"
else
  echo "Discord Social SDK non trovato: il Flatpak non avra' l'elenco amici"
fi
version="$(sed -n 's/^APP_VERSION = "\(.*\)"$/\1/p' server.py)"
sed -i "s/@VERSION@/$version/; s/@DATE@/$(date +%F)/" "$SOURCE/org.feyora.Launcher.metainfo.xml"
if [[ "$LEGACY" == 1 ]]; then
  # Cambiano solo il nome del pacchetto, le parti di Gamescope e l'interruttore FEYORA_LEGACY.
  for file in desktop metainfo.xml; do
    mv "$SOURCE/org.feyora.Launcher.$file" "$SOURCE/$ID.$file"
  done
  sed -i "s/org\.feyora\.Launcher/$ID/g; s/^Name=FEYORA$/Name=FEYORA Legacy/; s/gamescope;//
    s/^StartupWMClass=.*/StartupWMClass=$ID/; /^Actions=/d; /^\[Desktop Action/,\$d" "$SOURCE/$ID.desktop"
  sed -i "s/org\.feyora\.Launcher/$ID/g; s|<name>FEYORA</name>$|<name>FEYORA Legacy</name>|" \
    "$SOURCE/$ID.metainfo.xml"
  cp packaging/flatpak/python-packages.json "$WORK/"
  # I ganci per i giochi si compilano nel pacchetto, tranne quelli a 32 bit: l'SDK non li prevede.
  cp -r frame_layer "$SOURCE/"
  mkdir -p "$SOURCE/frame32"
  if ! frame_layer/build.sh "$SOURCE/frame32" 32; then
    rm -f -- "$SOURCE"/frame32/*
    echo "Manca un compilatore a 32 bit: in quei giochi l'HUD stara' in una finestra" >&2
  fi
  MANIFEST="$WORK/$ID.yml"
  sed "s/^id: .*/id: $ID/; s|path: ../../build/flatpak/source|path: source|
    s|^  - --socket=wayland$|  - --env=FEYORA_LEGACY=1\n  - --env=GDK_BACKEND=x11|
    s|^  - --talk-name=org.freedesktop.Flatpak$|&\n  # Nella sessione FEYORA, al posto di GNOME.\n  - --own-name=org.freedesktop.Notifications|
    /# solo con Gamescope: inizio/,/# solo con Gamescope: fine/c\\
      - frame_layer/build.sh /app/lib/feyora/frame 64\\
      - cp -a frame32/. /app/lib/feyora/frame/" \
    packaging/flatpak/org.feyora.Launcher.yml > "$MANIFEST"
fi

"${BUILDER[@]}" --user --force-clean --disable-rofiles-fuse --default-branch=stable \
  --state-dir="$STATE" --repo="$WORK/repo" "$WORK/app" "$MANIFEST"
flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
  "$WORK/repo" "$OUTPUT" "$ID" stable
echo "Flatpak creato: $OUTPUT"
