"""Il firewall del PC e la porta di FEYORA Helper (solo Linux).

Molte distribuzioni bloccano ogni connessione in entrata: il telefono aspetta e la pagina
non si apre mai. Qui si legge se la porta e' chiusa e, solo quando l'utente lo chiede, la
si apre per la sola rete di casa; la password la chiede il sistema.
"""
import ipaddress
import logging
import re
import subprocess
import sys

import host

PORT = 28470                # fuori dall'intervallo che Linux assegna alle connessioni in uscita
PASSWORD_SECONDS = 120
_opened = set()             # reti aperte da qui: le regole non sempre si possono rileggere


def _text(path):
    try:
        with open(host.system_path(path), encoding="utf-8", errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def _ufw_active():
    return (re.search(r"^ENABLED=yes", _text("/etc/ufw/ufw.conf"), re.M | re.I) is not None
            and re.search(r'^DEFAULT_INPUT_POLICY="?ACCEPT', _text("/etc/default/ufw"), re.M) is None)


def _covers(ports, port):
    for part in ports.split(","):
        first, _separator, last = part.partition(":")
        if part == "any" or first.isdigit() and int(first) <= port <= int(last or first):
            return True
    return False


def _ufw_allows(port, network):
    for ports, source in re.findall(
            r"^### tuple ### (?:allow|limit) (?:tcp|any) (\S+) \S+ \S+ (\S+) .*\bin\b",
            _text("/etc/ufw/user.rules"), re.M):
        try:
            if _covers(ports, port) and network.subnet_of(ipaddress.ip_network(source, strict=False)):
                return True
        except (TypeError, ValueError):
            continue
    return False


def _firewalld(*arguments, seconds=5):
    try:
        return host.run(("firewall-cmd", *arguments), capture_output=True, text=True,
                        timeout=seconds, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _rule(port, network):
    return (f'rule family="ipv4" source address="{network}" '
            f'port port="{port}" protocol="tcp" accept')


def blocker(port, network):
    """Il nome del firewall che chiude la porta, o None."""
    if not sys.platform.startswith("linux") or (port, network) in _opened:
        return None
    if _ufw_active():
        return None if _ufw_allows(port, network) else "ufw"
    if host.which("firewall-cmd"):
        state = _firewalld("--state")
        if state and state.returncode == 0 and not any(
                answer and answer.returncode == 0 for answer in
                (_firewalld(f"--query-port={port}/tcp"),
                 _firewalld(f"--query-rich-rule={_rule(port, network)}"))):
            return "firewalld"
    return None


def _commands(name, port, network):
    if name == "ufw":
        return [("pkexec", "ufw", "allow", "from", str(network), "to", "any",
                 "port", str(port), "proto", "tcp", "comment", "FEYORA Helper")]
    rule = f"--add-rich-rule={_rule(port, network)}"
    return [("firewall-cmd", "--permanent", rule), ("firewall-cmd", rule)]


def manual_command(name, port, network):
    """Quello che l'utente puo' scrivere da solo in un terminale."""
    if name == "ufw":
        return f"sudo ufw allow from {network} to any port {port} proto tcp"
    return f"sudo firewall-cmd --add-rich-rule='{_rule(port, network)}'"


def allow(port, network):
    """Apre la porta per la rete indicata. Falso se la password manca o il comando fallisce."""
    name = blocker(port, network)
    if not name:
        return True
    for command in _commands(name, port, network):
        try:
            result = host.run(command, capture_output=True, text=True,
                              timeout=PASSWORD_SECONDS, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode:
            logging.warning("Porta di FEYORA Helper non aperta (%s): %s", result.returncode,
                            result.stderr.strip()[:200])
            return False
    _opened.add((port, network))
    return True
