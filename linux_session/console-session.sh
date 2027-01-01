#!/usr/bin/env bash
# Sessione "FEYORA" della schermata di accesso: Gamescope e FEYORA senza GNOME, come SteamOS.
# GDM esegue la copia installata da console-setup.sh, che funziona anche se il pacchetto di
# FEYORA e' rotto: dopo due avvii falliti apre GNOME. "Torna al desktop" apre GNOME qui, nello
# stesso accesso; da GNOME si rientra con la modalità gioco (session.sh), che lo lascia aperto.
STEADY=20               # secondi dopo i quali un avvio e' riuscito
PATIENCE="${FEYORA_SESSION_PATIENCE:-90}"       # quanto si aspetta che FEYORA compaia

# GDM non legge i file dell'utente: come fa GNOME, si passa dalla sua shell di accesso.
self="$(readlink -f "$0")"
if [[ -z "${FEYORA_SESSION_SHELL:-}" ]]; then
  export FEYORA_SESSION_SHELL=1
  case "${SHELL##*/}" in
    "" | false | nologin) ;;
    *) [[ ! -x "$SHELL" ]] || exec "$SHELL" -l -c "exec bash '$self'" ;;
  esac
fi
unset FEYORA_SESSION_SHELL

library="$(dirname "$self")"
folder="${XDG_DATA_HOME:-$HOME/.local/share}/FEYORA"
state="$folder/console"
requests="$XDG_RUNTIME_DIR/feyora-gamemode"
mkdir -p "$state" "$requests"
exec > "$folder/gamemode.log" 2>&1
echo "Sessione FEYORA all'accensione: $(date '+%F %T')"

forget_screen() {       # cio' che resta acceso fra una sessione e l'altra userebbe lo schermo vecchio
  systemctl --user stop xdg-desktop-portal.service xdg-desktop-portal-gtk.service \
    xdg-desktop-portal-gnome.service flatpak-session-helper.service flatpak-portal.service
  systemctl --user unset-environment DISPLAY XAUTHORITY WAYLAND_DISPLAY
} 2>/dev/null

count() {               # sul disco, perche' un blocco totale si risolve spegnendo il computer
  failures=$1
  echo "$failures" > "$state/failures"
  sync "$state/failures"
}

open_gnome() {          # nello stesso accesso, senza chiedere di nuovo la password
  echo "Apro GNOME${1:+: $1}"
  count 0
  forget_screen
  export XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_DESKTOP=gnome DESKTOP_SESSION=gnome
  [[ -z "${1:-}" ]] || (sleep 15; notify-send -a FEYORA FEYORA \
    "FEYORA non si è avviata. Dettagli in $folder/gamemode.log") &
  exec gnome-session
}

close_all() { kill "-$1" -- "-$feyora" 2>/dev/null; }

next=""
if [[ -f "$state/next" ]]; then         # vale per un solo avvio
  read -r next < "$state/next"
  rm -f -- "$state/next"
  sync "$state"
fi
[[ "$next" != gnome ]] || open_gnome

# Cio' che il sistema aggiunge alle sessioni (environment.d), per esempio le app Flatpak.
while IFS='=' read -r name value; do
  case "$name" in
    "" | *[!A-Za-z0-9_]* | DISPLAY | WAYLAND_DISPLAY | XAUTHORITY | XDG_SESSION_* | XDG_CURRENT_DESKTOP | \
    XDG_SEAT* | XDG_VTNR | DESKTOP_* | GNOME_* | SESSION_MANAGER | *GAMESCOPE* | FEYORA_* | STEAM_*) ;;
    *) [[ -n "${!name+x}" || "$value" == \$\'* ]] || export "$name=$value" ;;
  esac
done < <(systemctl --user show-environment 2>/dev/null)

failures=0
[[ ! -f "$state/failures" ]] || read -r failures < "$state/failures"
[[ "$failures" =~ ^[0-9]$ ]] || failures=0
while :; do
  ((failures < 2)) || open_gnome "due avvii falliti di seguito"
  count $((failures + 1))
  forget_screen

  command=()
  [[ ! -f "$state/command" ]] || mapfile -d '' -t command < "$state/command"
  if [[ "${command[0]:-}" == flatpak ]]; then   # la cartella cambia a ogni aggiornamento
    command=("$(flatpak info --show-location "${command[1]}")/files/share/feyora/flatpak-gamescope.sh" \
      "${command[1]}")
  fi
  command -v -- "${command[0]:-}" >/dev/null || open_gnome "FEYORA non trovata: ${command[0]:-}"
  monitor=""
  [[ ! -f "$state/monitor" ]] || read -r monitor < "$state/monitor"
  echo "Monitor: ${monitor:-predefinito}"

  rm -f -- "$requests/request"
  mkfifo -m 600 "$requests/request"
  exec 3<> "$requests/request"
  started=$SECONDS ready="" closing="" gnome=""
  # Il monitor si chiede a logind per questa sessione, non al servizio seatd.
  setsid env FEYORA_GAMEMODE=1 FEYORA_GAMEMODE_ALONE=1 "FEYORA_GAMEMODE_MONITOR=$monitor" \
    "FEYORA_GAMESCOPE_BACKEND=${FEYORA_GAMEMODE_BACKEND:-drm}" \
    LIBSEAT_BACKEND=logind XDG_SESSION_TYPE=wayland "${command[@]}" 3>&- &
  feyora=$!
  trap 'close_all TERM; wait "$feyora"; exit 0' TERM INT HUP

  while kill -0 "$feyora" 2>/dev/null; do
    if read -r -t 1 -u 3 request; then
      echo "Richiesta: $request"
      case "$request" in
        ready) ready=$SECONDS ;;
        suspend | poweroff | reboot) count 0; systemctl "$request" ;;
        desktop) gnome=1; closing=${closing:-$SECONDS} ;;   # FEYORA si sta gia' chiudendo da sola
      esac
    fi
    if [[ -n "$ready" ]] && ((failures && SECONDS - ready >= STEADY)); then count 0; fi
    if [[ -z "$ready$closing" ]] && ((SECONDS - started >= PATIENCE)); then
      echo "FEYORA non è comparsa in $PATIENCE secondi"
      closing=$((SECONDS - 10))
    fi
    # Un gioco bloccato non deve trattenere l'utente su uno schermo nero.
    if [[ -n "$closing" ]]; then
      ((SECONDS - closing < 10)) || close_all TERM
      ((SECONDS - closing < 14)) || close_all KILL
    fi
  done
  wait "$feyora"
  code=$?
  trap - TERM INT HUP
  close_all TERM        # cio' che Gamescope ha lasciato aperto
  exec 3>&-
  rm -f -- "$requests/request"
  # Steam resterebbe acceso, senza schermo, e riceverebbe i giochi aperti poi dal desktop.
  sh "$library/close-steam.sh"
  echo "Fine, codice $code dopo $((SECONDS - started)) secondi"
  [[ -z "$gnome" ]] || open_gnome
  [[ -z "$ready" || "$code" != 0 ]] || open_gnome       # chiusa dall'utente
done
