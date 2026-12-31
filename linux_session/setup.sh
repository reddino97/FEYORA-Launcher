#!/bin/sh
# Prepara il computer alla modalità gioco. Si esegue una volta sola, come amministratore:
#   sudo sh setup.sh            installa
#   sudo sh setup.sh remove     toglie tutto
# Installa un servizio di sistema, che apre una sessione dell'utente sullo schermo virtuale 8,
# e il permesso per l'utente di avviare e fermare soltanto la propria e di riavviare per
# Easy Anti-Cheat.
set -eu
umask 022
UNIT=/etc/systemd/system/feyora-gamemode@.service
RULE=/etc/polkit-1/rules.d/49-feyora-gamemode.rules

if [ "${1:-install}" = remove ]; then
  rm -f -- "$UNIT" "$RULE"
  systemctl daemon-reload
  exit 0
fi

mkdir -p /etc/systemd/system /etc/polkit-1/rules.d
cat > "$RULE" <<'EOF'
// FEYORA: ogni utente del computer apre e chiude la propria modalità gioco senza password.
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" && subject.local &&
            action.lookup("unit") == "feyora-gamemode@" + subject.user + ".service" &&
            (action.lookup("verb") == "start" || action.lookup("verb") == "stop")) {
        return polkit.Result.YES;
    }
});
// Riavvio per Easy Anti-Cheat: soltanto "boot"; il resto di eac-setup chiede la password.
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.policykit.exec" && subject.local &&
            action.lookup("program") == "/usr/bin/eac-setup" &&
            action.lookup("command_line") == "/usr/bin/eac-setup boot") {
        return polkit.Result.YES;
    }
});
EOF
cat > "$UNIT" <<'EOF'
# FEYORA modalità gioco, versione 2
[Unit]
Description=FEYORA, modalità gioco di %i
Wants=dbus.socket systemd-logind.service
After=dbus.socket systemd-logind.service systemd-user-sessions.service getty@tty8.service
Conflicts=getty@tty8.service
ConditionPathExists=/dev/tty0

[Service]
Type=simple
User=%i
# Una vera sessione di accesso: dà a Gamescope lo schermo, l'audio e i controller.
PAMName=login
Environment=XDG_SESSION_TYPE=wayland XDG_SESSION_CLASS=user XDG_SESSION_DESKTOP=feyora
WorkingDirectory=~
TTYPath=/dev/tty8
TTYReset=yes
TTYVHangup=yes
TTYVTDisallocate=yes
StandardInput=tty-fail
StandardOutput=journal
StandardError=journal
UtmpIdentifier=tty8
UtmpMode=user
TimeoutStopSec=15
# Le righe con il + passano da uno schermo virtuale all'altro, e richiedono l'amministratore.
ExecStartPre=+/bin/sh -c 'cat /sys/class/tty/tty0/active > /run/feyora-gamemode-desktop'
ExecStart=/bin/sh -c 'exec bash "$$XDG_RUNTIME_DIR/feyora-gamemode/session.sh"'
ExecStartPost=+/usr/bin/chvt 8
ExecStopPost=+/bin/sh -c 'read -r vt < /run/feyora-gamemode-desktop; read -r now < /sys/class/tty/tty0/active; [ "$$now" != tty8 ] || chvt "$${vt#tty}"'
EOF
systemctl daemon-reload
