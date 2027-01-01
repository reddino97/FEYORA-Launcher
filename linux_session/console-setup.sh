#!/bin/sh
# Accende il computer direttamente in FEYORA, senza password. Serve GDM. Come amministratore:
#   sudo sh console-setup.sh                                      installa
#   sudo sh /usr/local/lib/feyora-gamemode/setup.sh remove        rimette com'era
# Aggiunge la sessione "FEYORA" alla schermata di accesso e, per l'utente che lo chiede, attiva
# l'accesso automatico in quella sessione, come Impostazioni > Sistema > Utenti di GNOME. GNOME
# resta installato e selezionabile, la password dell'utente non cambia.
set -eu
umask 022
ROOT="${DESTDIR:-}"
LIBRARY="$ROOT/usr/local/lib/feyora-gamemode"
ENTRY="$ROOT/usr/share/wayland-sessions/feyora-gamescope.desktop"
PORTALS="$ROOT/usr/share/xdg-desktop-portal/feyora-gamescope-portals.conf"
uid="${PKEXEC_UID:-${SUDO_UID:-}}"
[ -n "$uid" ] && [ "$uid" != 0 ] || { echo "Utente non riconosciuto: usa sudo o pkexec" >&2; exit 1; }

account() {     # account METODO TIPO VALORE, sull'utente
  busctl call org.freedesktop.Accounts "$user" org.freedesktop.Accounts.User "$@" >/dev/null
}
user="$(busctl call org.freedesktop.Accounts /org/freedesktop/Accounts org.freedesktop.Accounts \
  FindUserById x "$uid" | cut -d '"' -f 2)"

remove() {
  if [ -f "$LIBRARY/automatic" ]; then account SetAutomaticLogin b false; fi
  account SetSession s gnome
  rm -f -- "$ENTRY" "$PORTALS" "$LIBRARY/session.sh" "$LIBRARY/close-steam.sh" \
    "$LIBRARY/setup.sh" "$LIBRARY/automatic"
  rmdir -- "$LIBRARY" 2>/dev/null || :
}
if [ "${1:-install}" = remove ]; then remove; exit 0; fi

here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$LIBRARY" "$(dirname "$ENTRY")" "$(dirname "$PORTALS")"
install -m 755 "$here/console-session.sh" "$LIBRARY/session.sh"
install -m 755 "$here/console-setup.sh" "$LIBRARY/setup.sh"
install -m 755 "$here/close-steam.sh" "$LIBRARY/close-steam.sh"
# Senza GNOME Shell le finestre per scegliere i file le apre la versione GTK.
printf '[preferred]\ndefault=gtk\n' > "$PORTALS"
cat > "$ENTRY" <<'EOS'
# FEYORA all'accensione, versione 1
[Desktop Entry]
Name=FEYORA
Comment=FEYORA da sola a schermo intero, in Gamescope
Exec=/usr/local/lib/feyora-gamemode/session.sh
TryExec=gamescope
Type=Application
DesktopNames=FEYORA-Gamescope;GNOME
EOS
# Se l'accesso automatico c'era gia', "remove" non lo toglie.
trap 'remove || :' EXIT
case "$(busctl get-property org.freedesktop.Accounts "$user" org.freedesktop.Accounts.User \
    AutomaticLogin)" in
  "b true") ;;
  *) : > "$LIBRARY/automatic"; account SetAutomaticLogin b true ;;
esac
account SetSession s feyora-gamescope
trap - EXIT
