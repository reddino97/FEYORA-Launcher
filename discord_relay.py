"""Trova e apre il canale locale di Discord, il socket discord-ipc-N.

In Flatpak la sandbox non vede quel socket: discord_presence.py esegue questo file sul
sistema, che collega il socket ai propri ingresso e uscita. Usa solo la libreria standard,
perche' gira con il Python del sistema.
"""
import os
import select
import socket
import sys

# Discord e i client compatibili installati come Flatpak o Snap usano una sottocartella.
FOLDERS = ("", "app/com.discordapp.Discord", "app/com.discordapp.DiscordCanary",
           "app/dev.vencord.Vesktop", "app/app.legcord.Legcord", "snap.discord")
CHANNELS = 10


def socket_paths(environment=None):
    environment = os.environ if environment is None else environment
    roots = [environment.get(name) for name in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")]
    return [os.path.join(root, folder, f"discord-ipc-{number}")
            for root in dict.fromkeys(filter(None, [*roots, "/tmp"]))
            for folder in FOLDERS for number in range(CHANNELS)]


def connect(paths=None):
    """Il socket di Discord, o None se Discord e' chiuso."""
    for path in socket_paths() if paths is None else paths:
        try:
            if os.stat(path).st_uid != os.getuid():   # in /tmp potrebbe crearlo un altro utente
                continue
        except OSError:
            continue
        channel = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        channel.settimeout(5)
        try:
            channel.connect(path)
            return channel
        except OSError:   # il file resta anche dopo la chiusura di Discord
            channel.close()
    return None


def relay(channel, incoming, outgoing):
    """Passa i dati nei due versi finche' una delle parti chiude."""
    while True:
        for source in select.select([channel, incoming], [], [])[0]:
            data = channel.recv(65536) if source is channel else os.read(incoming, 65536)
            if not data:
                return
            if source is incoming:
                channel.sendall(data)
            while source is channel and data:
                data = data[os.write(outgoing, data):]


if __name__ == "__main__":
    found = connect()
    if found is None:
        sys.exit(1)
    try:
        relay(found, 0, 1)
    except OSError:
        pass
