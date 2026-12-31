#!/bin/sh
# Dal desktop alla modalità gioco. Eseguito dal sistema con l'ambiente del desktop.
#   start.sh PID COMANDO...     PID del FEYORA aperto, che si chiude subito dopo (0 = nessuno)
# La nuova sessione legge da qui che cosa aprire: il servizio di sistema resta sempre uguale.
set -eu
umask 077
unit="feyora-gamemode@$(id -un).service"
if systemctl --quiet is-active "$unit"; then    # gia' aperta: basta tornarci
  exec loginctl activate "$(loginctl list-sessions --no-legend | awk '/ tty8 / { print $1 }')"
fi
here="$(cd "$(dirname "$0")" && pwd)"
state="$XDG_RUNTIME_DIR/feyora-gamemode"
mkdir -p "$state"
cp "$here/session.sh" "$here/close-steam.sh" "$state/"
printf '%s\n' "$1" > "$state/previous"
shift
printf '%s\0' "$@" > "$state/command"
env -0 > "$state/environment"
# Dentro Gamescope il monitor lo ha gia' letto run-gamescope.sh, dal desktop.
printf '%s\n' "${FEYORA_DESKTOP_MONITOR:-$(sh "$here/monitor.sh")}" > "$state/monitor"

# Lo Steam del desktop riceverebbe i giochi al posto di quello della nuova sessione.
sh "$here/close-steam.sh"
exec systemctl start "$unit"
