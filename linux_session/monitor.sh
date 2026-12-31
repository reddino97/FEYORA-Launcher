#!/bin/sh
# Stampa il monitor principale del desktop: nome, larghezza, altezza, frequenza.
# Senza un monitor principale vale il primo collegato: "Screen 0" somma tutti i monitor.
command -v xrandr >/dev/null 2>&1 || exit 0
LC_ALL=C xrandr --current 2>/dev/null | awk '
  $2 == "connected" {
    if (primary) exit
    mode = ($3 == "primary") ? $4 : $3
    reading = 0
    if (mode !~ /^[1-9][0-9]*x[1-9][0-9]*[+]/) next
    if (chosen != "" && $3 != "primary") next
    primary = ($3 == "primary"); reading = 1; rate = 0
    split(mode, size, /[x+]/)
    # Xwayland di GNOME chiama HDMI-1 il connettore che il kernel chiama HDMI-A-1.
    name = $1; sub(/^HDMI-/, "HDMI-A-", name); sub(/^HDMI-A-A-/, "HDMI-A-", name)
    chosen = name " " size[1] " " size[2]
    next
  }
  reading && /\*/ {
    for (i = 2; i <= NF; i++) if ($i ~ /\*/) { rate = int($i + 0.5); break }
    reading = 0
  }
  END { if (chosen != "") print chosen, rate + 0 }'
