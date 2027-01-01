#!/bin/sh
# Stampa "disposizione variante" della tastiera, che Gamescope legge soltanto quando parte: quella
# scelta in FEYORA o, se non c'e', quella del sistema. Niente se non si riconosce.
SYMBOLS="${FEYORA_XKB_SYMBOLS:-/usr/share/X11/xkb/symbols}"

known() {       # una disposizione sbagliata impedirebbe a Gamescope di partire
  case "$1$2" in *[!a-z0-9_-]* | "") return 1 ;; esac
  [ -f "$SYMBOLS/$1" ] && { [ -z "$2" ] || grep -q "xkb_symbols \"$2\"" "$SYMBOLS/$1"; }
}
offer() {
  ! known "$1" "${2:-}" || { echo "$1${2:+ $2}"; exit 0; }
}

if [ "${1:-}" != system ] && [ -r "${FEYORA_DATA_DIR:-}/keyboard" ]; then
  read -r layout variant < "$FEYORA_DATA_DIR/keyboard" || :
  offer "$layout" "$variant"
fi
case "${XDG_CURRENT_DESKTOP:-}" in
  *GNOME*)      # [('xkb', 'us+intl'), ('xkb', 'it')]
    source="$(gsettings get org.gnome.desktop.input-sources sources 2>/dev/null |
      sed -n "s/^\[('xkb', '\([^']*\)').*/\1/p")"
    case "$source" in *+*) offer "${source%%+*}" "${source#*+}" ;; *) offer "$source" ;; esac ;;
esac
status="$(localectl status 2>/dev/null)"
layout="$(printf '%s\n' "$status" | sed -n 's/^ *X11 Layout: *\([^, ]*\).*/\1/p')"
variant="$(printf '%s\n' "$status" | sed -n 's/^ *X11 Variant: *\([^, ]*\).*/\1/p')"
offer "$layout" "$variant"
exit 0
