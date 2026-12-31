"""Porta la password al programma di polkit che la controlla. Eseguito dal sistema, non dalla
sandbox, con la sola libreria standard:

    python3 -I polkit_relay.py UID

Da stdin arrivano il cookie della richiesta e poi le risposte; su stdout escono le domande di PAM
e alla fine SUCCESS o FAILURE. La password passa soltanto da qui: niente registri, niente file.
"""
import os
import pwd
import socket
import subprocess
import sys
import threading

SOCKET = "/run/polkit/agent-helper.socket"
HELPERS = ("/usr/lib/polkit-1/polkit-agent-helper-1", "/usr/libexec/polkit-agent-helper-1",
           "/usr/lib/policykit-1/polkit-agent-helper-1")


def connect(name):
    """(da leggere, da scrivere) del programma di polkit."""
    connection = socket.socket(socket.AF_UNIX)
    try:
        connection.connect(SOCKET)
    except OSError:     # polkit meno recente: un programma con i permessi di amministratore
        helper = next(path for path in HELPERS if os.path.exists(path))
        process = subprocess.Popen([helper, name], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        return process.stdout, process.stdin
    stream = connection.makefile("rwb")
    stream.write(name.encode() + b"\n")
    stream.flush()
    return stream, stream


def forward(writer):
    for line in sys.stdin.buffer:
        writer.write(line)
        writer.flush()
    os._exit(1)         # richiesta annullata, o FEYORA chiusa


def main():
    reader, writer = connect(pwd.getpwuid(int(sys.argv[1])).pw_name)
    threading.Thread(target=forward, args=(writer,), daemon=True).start()
    for line in reader:
        sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        if line.strip() in (b"SUCCESS", b"FAILURE"):
            break
    os._exit(0)         # il thread resta in attesa di stdin


if __name__ == "__main__":
    main()
