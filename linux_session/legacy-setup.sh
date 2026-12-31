#!/bin/sh
# Aggiunge "FEYORA" alle sessioni della schermata di accesso, per FEYORA Legacy.
#   sudo sh legacy-setup.sh                              installa
#   sudo sh /usr/local/lib/feyora/setup.sh remove        toglie tutto
# GNOME resta installato e selezionabile: non cambia nient'altro.
set -eu
umask 022
ROOT="${DESTDIR:-}"
LIBRARY="$ROOT/usr/local/lib/feyora"
ENTRY="$ROOT/usr/share/wayland-sessions/feyora.desktop"
PORTALS="$ROOT/usr/share/xdg-desktop-portal/feyora-portals.conf"

if [ "${1:-install}" = remove ]; then
  rm -f -- "$ENTRY" "$PORTALS" "$LIBRARY/session.sh" "$LIBRARY/setup.sh"
  rmdir -- "$LIBRARY" 2>/dev/null || :
  exit 0
fi

here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$LIBRARY" "$(dirname "$ENTRY")" "$(dirname "$PORTALS")"
install -m 755 "$here/legacy-session.sh" "$LIBRARY/session.sh"
install -m 755 "$here/legacy-setup.sh" "$LIBRARY/setup.sh"
# Senza GNOME Shell le finestre per scegliere i file le apre la versione GTK.
printf '[preferred]\ndefault=gtk\n' > "$PORTALS"
# Per ultima: finche' manca, la schermata di accesso non propone la sessione.
cat > "$ENTRY" <<'EOS'
# FEYORA sessione, versione 1
[Desktop Entry]
Name=FEYORA
Comment=FEYORA da sola a schermo intero
Exec=/usr/local/lib/feyora/session.sh
TryExec=mutter
Type=Application
DesktopNames=FEYORA;GNOME
EOS
