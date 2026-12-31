#!/usr/bin/env bash
# Sessione "FEYORA" di FEYORA Legacy: solo Mutter e FEYORA, senza il resto di GNOME.
# La schermata di accesso esegue la copia installata da legacy-setup.sh, che funziona anche se
# il pacchetto di FEYORA e' rotto: dopo due avvii falliti apre GNOME.
#   session.sh           la sessione
#   session.sh inside    eseguito da Mutter: apre FEYORA
STEADY=20               # secondi dopo i quali un avvio e' riuscito
PATIENCE="${FEYORA_SESSION_PATIENCE:-120}"      # quanto si aspetta che FEYORA compaia

folder="${XDG_DATA_HOME:-$HOME/.local/share}/FEYORA"
state="$folder/session"
requests="$XDG_RUNTIME_DIR/feyora-gamemode"

if [[ "${1:-}" == inside ]]; then
  # WAYLAND_DISPLAY vuoto fa usare X11 a tutto cio' che si apre: l'overlay vede solo quello.
  export FEYORA_LEGACY=1 FEYORA_GAMEMODE=1 WAYLAND_DISPLAY=
  dbus-update-activation-environment --systemd DISPLAY XAUTHORITY WAYLAND_DISPLAY \
    XDG_CURRENT_DESKTOP XDG_SESSION_TYPE
  command=()
  [[ ! -f "$state/command" ]] || mapfile -d '' -t command < "$state/command"
  ((${#command[@]})) || command=(flatpak org.feyora.Legacy)
  [[ "${command[0]}" == flatpak ]] || exec "${command[@]}"
  # L'ambiente di questa sessione: host.py lo ridara' ai giochi, fuori dalla sandbox.
  umask 077
  shared="$XDG_RUNTIME_DIR/app/${command[1]}"
  mkdir -p "$shared"
  env -0 > "$shared/feyora-session"
  exec flatpak run --env=FEYORA_GAMEMODE=1 "--env=XDG_SESSION_ID=${XDG_SESSION_ID:-}" \
    "--env=FEYORA_HOST_ENVIRONMENT=$shared/feyora-session" "${command[1]}"
fi

mkdir -p "$state" "$requests"
exec > "$folder/gamemode.log" 2>&1
echo "Sessione FEYORA: $(date '+%F %T')"

forget_screen() {       # cio' che resta acceso fra una sessione e l'altra userebbe lo schermo vecchio
  systemctl --user stop xdg-desktop-portal.service xdg-desktop-portal-gtk.service \
    xdg-desktop-portal-gnome.service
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
    "La sessione FEYORA non si è avviata. Dettagli in $folder/gamemode.log") &
  exec gnome-session
}

close_all() { kill "-$1" -- "-$screen" 2>/dev/null; }

read -r failures < "$state/failures" 2>/dev/null
[[ "$failures" =~ ^[0-9]$ ]] || failures=0
while :; do
  ((failures < 2)) || open_gnome "FEYORA non si è avviata due volte di seguito"
  count $((failures + 1))
  forget_screen
  rm -f -- "$requests/request"
  mkfifo -m 600 "$requests/request"
  exec 3<> "$requests/request"
  started=$SECONDS ready="" closing="" gnome=""
  setsid mutter --wayland --display-server -- bash "$(readlink -f "$0")" inside 3>&- &
  screen=$!
  trap 'close_all TERM; wait "$screen"; exit 0' TERM INT HUP

  while kill -0 "$screen" 2>/dev/null; do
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
    if [[ -n "$closing" ]]; then
      ((SECONDS - closing < 10)) || close_all TERM
      ((SECONDS - closing < 14)) || close_all KILL
    fi
  done
  wait "$screen"
  code=$?
  trap - TERM INT HUP
  close_all TERM        # cio' che Mutter ha lasciato aperto
  exec 3>&-
  rm -f -- "$requests/request"
  echo "Fine, codice $code dopo $((SECONDS - started)) secondi"
  [[ -z "$gnome" ]] || open_gnome
  if [[ -n "$ready" && "$code" == 0 ]]; then    # chiusa dall'utente: schermata di accesso
    count 0
    forget_screen
    exit 0
  fi
done
