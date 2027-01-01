#!/bin/sh
# check       esce con 0 se Steam e' aperto davvero.
# [secondi]   lo chiude con calma, perche' salvi nel cloud, e aspetta al massimo cosi' (15).
#
# Il nome del processo non basta: se lo schermo su cui stava sparisce, Steam muore e puo' lasciare
# un processo che si chiama come lui e non risponde piu'. Come fa steam.sh, conta chi tiene aperto
# steam.pipe; "steam -shutdown" senza nessuno in ascolto ne avvierebbe un altro.
processes() { pgrep -u "$(id -u)" -x steam 2>/dev/null; }

answers() {
  for pid in $(processes); do
    [ -z "$(find "/proc/$pid/fd" -lname '*/steam.pipe' 2>/dev/null)" ] || return 0
  done
  return 1
}

# Appena avviato, o mentre si aggiorna, non risponde ancora.
starting() {
  for pid in $(processes); do
    case "$(ps -o stat= -p "$pid")" in Z* | "") continue ;; esac
    age="$(ps -o etimes= -p "$pid")"
    limit=90
    ! tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q -- '-child-update-ui' || limit=1800
    [ "${age:-0}" -ge "$limit" ] || return 0
  done
  return 1
}

if [ "${1:-}" = check ]; then
  answers || starting
  exit
fi

[ -n "$(processes)" ] || exit 0
left=$((${1:-15} * 2))
pause() { sleep 0.5; left=$((left - 1)); }

while [ "$left" -gt 0 ] && ! answers && starting; do pause; done
if answers; then
  steam -shutdown >/dev/null 2>&1 &
  while [ "$left" -gt 0 ] && answers; do pause; done
  ! answers || exit 1
elif starting; then
  exit 1
fi

# Resta al piu' qualche processo senza client: gli si lascia il tempo di uscire da se'.
left=6
while [ "$left" -gt 0 ] && [ -n "$(processes)" ]; do pause; done
! pgrep -u "$(id -u)" -f '[S]teamLaunch AppId=' >/dev/null 2>&1 || exit 0
for signal in TERM KILL; do
  for pid in $(processes); do kill -s "$signal" "$pid" 2>/dev/null; done
  left=4
  while [ "$left" -gt 0 ] && [ -n "$(processes)" ]; do pause; done
done
exit 0
