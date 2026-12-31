#!/usr/bin/env bash
# Modalità gioco: FEYORA da sola sullo schermo, senza desktop, come in SteamOS.
# Eseguito dal servizio feyora-gamemode@. Quando finisce si torna al desktop, rimasto aperto.
state="$(dirname "$(readlink -f "$0")")"

# L'ambiente e' quello del desktop, tranne cio' che riguarda il suo schermo.
while IFS= read -r -d '' entry; do
  case "${entry%%=*}" in
    FEYORA_DATA_DIR) export "$entry" ;;
    *[!A-Za-z0-9_]* | DISPLAY | WAYLAND_DISPLAY | XAUTHORITY | XDG_SESSION_* | XDG_SEAT* | XDG_VTNR | \
    XDG_ACTIVATION_TOKEN | SESSION_MANAGER | DESKTOP_* | GNOME_SETUP_* | GDK_BACKEND | \
    SDL_VIDEODRIVER | QT_QPA_PLATFORM | INVOCATION_ID | JOURNAL_STREAM | MANAGERPID* | \
    SYSTEMD_* | NOTIFY_SOCKET | LISTEN_* | LIBEI_SOCKET | *GAMESCOPE* | FEYORA_* | STEAM_* | PWD | OLDPWD | SHLVL | _) ;;
    *) export "$entry" ;;
  esac
done < "$state/environment"
mapfile -d '' -t command < "$state/command"
read -r name width height rate < "$state/monitor"
read -r previous < "$state/previous"

log="${XDG_DATA_HOME:-$HOME/.local/share}/FEYORA/gamemode.log"
mkdir -p "$(dirname "$log")"
exec > "$log" 2>&1
echo "Modalità gioco: $(date '+%F %T'), monitor ${name:-predefinito} ${width:-} ${height:-} ${rate:-}"

export FEYORA_GAMEMODE=1 FEYORA_GAMEMODE_MONITOR="${name:-} ${width:-0} ${height:-0} ${rate:-0}"
export FEYORA_GAMESCOPE_BACKEND="${FEYORA_GAMEMODE_BACKEND:-drm}"
# Il monitor si chiede a logind per questa sessione, non al servizio seatd.
export LIBSEAT_BACKEND=logind XDG_SESSION_TYPE=wayland

# Le due copie di FEYORA usano gli stessi dati: aspetta che quella del desktop sia chiusa.
for _ in {1..80}; do
  [[ "$previous" -gt 0 ]] && kill -0 "$previous" 2>/dev/null || break
  sleep 0.1
done

# Il desktop non deve bloccare lo schermo mentre si gioca: al ritorno chiederebbe la password.
awake=""
if command -v gnome-session-inhibit >/dev/null 2>&1; then
  gnome-session-inhibit --inhibit idle --reason "Modalità gioco di FEYORA" sleep infinity &
  awake=$!
fi

rm -f -- "$state/request"
mkfifo -m 600 "$state/request"
exec 3<> "$state/request"
started=$SECONDS closing=""
setsid "${command[@]}" 3>&- &
feyora=$!
close_all() { kill "-$1" -- "-$feyora" 2>/dev/null; }
trap 'close_all TERM' TERM INT HUP

# Richieste dell'overlay. Spegnere e sospendere passano da qui perche' solo questa e' la
# sessione attiva: a un programma del desktop il sistema chiederebbe la password.
while kill -0 "$feyora" 2>/dev/null; do
  if read -r -t 1 -u 3 request; then
    echo "Richiesta: $request"
    case "$request" in
      suspend | poweroff | reboot) systemctl "$request" ;;
      desktop) closing=$SECONDS ;;      # FEYORA si sta gia' chiudendo da sola
    esac
  fi
  # Un gioco bloccato non deve trattenere l'utente su uno schermo nero.
  if [[ -n "$closing" ]]; then
    ((SECONDS - closing < 10)) || close_all TERM
    ((SECONDS - closing < 14)) || close_all KILL
  fi
done
wait "$feyora"
code=$?
exec 3>&-
rm -f -- "$state/request"

# Steam resterebbe acceso, senza schermo, e riceverebbe i giochi aperti poi dal desktop.
sh "$state/close-steam.sh"
[[ -z "$awake" ]] || kill -- "$awake" 2>/dev/null
echo "Fine, codice $code dopo $((SECONDS - started)) secondi"
if [[ "$code" -ne 0 ]] && ((SECONDS - started < 15)) && command -v notify-send >/dev/null 2>&1; then
  notify-send -a FEYORA FEYORA "La modalità gioco non si è avviata. Dettagli in $log"
fi
exit "$code"
