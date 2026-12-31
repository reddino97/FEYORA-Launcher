#!/bin/sh
# Chiude Steam con calma, perche' salvi nel cloud, e aspetta al massimo 15 secondi.
running() { pgrep -u "$(id -u)" -x steam >/dev/null 2>&1; }
running || exit 0
steam -shutdown >/dev/null 2>&1 &
waited=0
while [ "$waited" -lt 30 ] && running; do
  sleep 0.5; waited=$((waited + 1))
done
