"""Discord dal launcher: mostra a cosa si gioca e apre il programma.

Parla con il Discord installato nel computer attraverso il suo canale locale
(https://docs.discord.com/developers/topics/rpc). Non servono password ne' token e, finche'
l'utente non attiva l'opzione, a Discord non viene inviato nulla.
"""
import json
import logging
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import uuid

import discord_relay
import host
import session
from discord_social import APPLICATION_ID

HANDSHAKE, FRAME, CLOSE, PING, PONG = range(5)
POLL_SECONDS = 5            # quanto spesso cercare Discord e controllare il gioco
REFRESH_SECONDS = 15        # Discord accetta 5 aggiornamenti ogni 20 secondi
REJECTED_SECONDS = 60       # attesa prima di riprovare dopo un rifiuto
MAX_MESSAGE = 1024 * 1024
WINDOWS = sys.platform == "win32"

# Comando, ID del Flatpak, nome.
CLIENTS = (("discord", "com.discordapp.Discord", "Discord"),
           ("vesktop", "dev.vencord.Vesktop", "Vesktop"),
           ("discord-canary", "com.discordapp.DiscordCanary", "Discord Canary"),
           ("discord-ptb", "", "Discord PTB"),
           ("legcord", "app.legcord.Legcord", "Legcord"),
           ("equibop", "", "Equibop"))
HOME = "discord://-/channels/@me"       # la pagina degli amici
# Opzione che Discord ignora: riconosce quello aperto dentro FEYORA. Le variabili d'ambiente
# non servono, perche' Discord le cancella.
MARK = "--feyora-gamescope"
PROCESSES = {"discord", "discordcanary", "discordptb", "discord.exe", "vesktop", "vesktop.bin",
             "legcord", "equibop", "equibop.bin", "discord-canary", "discord-ptb"}


class DiscordError(OSError):
    """Discord ha rifiutato il collegamento o la richiesta."""


# ---------------------------------------------------------------- canale locale
class _Pipe:
    """Le named pipe di Windows con i metodi dei socket usati qui."""

    def __init__(self, path):
        self._file = open(path, "r+b", buffering=0)
        self.recv, self.sendall, self.close = self._file.read, self._file.write, self._file.close


def _open_channel():
    if WINDOWS:
        for number in range(discord_relay.CHANNELS):
            try:
                return _Pipe(rf"\\?\pipe\discord-ipc-{number}")
            except OSError:
                continue
        return None
    if not host.SANDBOXED:
        return discord_relay.connect()
    if not running():
        return None
    ours, theirs = socket.socketpair()
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "discord_relay.py")
    with theirs:
        process = host.popen(["python3", "-I", script], stdin=theirs, stdout=theirs,
                             stderr=subprocess.DEVNULL)
    # Termina da solo quando si chiude il socket: qui basta raccoglierlo.
    threading.Thread(target=process.wait, name="FeyoraDiscordRelay", daemon=True).start()
    ours.settimeout(5)
    return ours


class Connection:
    def __init__(self, channel):
        self._channel = channel
        self.user = {}
        try:
            self._send(HANDSHAKE, {"v": 1, "client_id": str(APPLICATION_ID)})
            ready = self._receive(lambda message: message.get("evt") == "READY")
            self.user = _public_user((ready.get("data") or {}).get("user") or {})
        except BaseException:
            self.close()
            raise

    def _send(self, kind, payload):
        data = json.dumps(payload).encode()
        self._channel.sendall(struct.pack("<II", kind, len(data)) + data)

    def _read(self, size):
        data = b""
        while len(data) < size:
            part = self._channel.recv(size - len(data))
            if not part:
                raise ConnectionError("Discord ha chiuso il collegamento")
            data += part
        return data

    def _receive(self, wanted):
        for _attempt in range(50):
            kind, size = struct.unpack("<II", self._read(8))
            if size > MAX_MESSAGE:
                raise ConnectionError("Risposta di Discord non valida")
            try:
                message = json.loads(self._read(size) or b"{}")
            except ValueError as exc:
                raise ConnectionError("Risposta di Discord non valida") from exc
            if kind == PING:
                self._send(PONG, message)
            elif kind == CLOSE:
                raise DiscordError(str(message.get("message") or "Collegamento rifiutato"))
            elif kind == FRAME and wanted(message):
                return message
        raise ConnectionError("Discord non ha risposto")

    def set_activity(self, activity):
        nonce = str(uuid.uuid4())
        self._send(FRAME, {"cmd": "SET_ACTIVITY", "nonce": nonce,
                           "args": {"pid": max(host.pid(), 1), "activity": activity}})
        answer = self._receive(lambda message: message.get("nonce") == nonce)
        if answer.get("evt") == "ERROR":
            raise DiscordError(str((answer.get("data") or {}).get("message") or "Attività rifiutata"))

    def close(self):
        try:
            self._channel.close()
        except OSError:
            pass


def _public_user(user):
    number, avatar = str(user.get("id") or ""), str(user.get("avatar") or "")
    picture = (f"https://cdn.discordapp.com/avatars/{number}/{avatar}.png?size=128"
               if number.isdigit() and avatar.replace("_", "").isalnum() else "")
    return {"name": str(user.get("global_name") or user.get("username") or ""), "avatar": picture}


def activities(game):
    """Le descrizioni del gioco da provare in ordine, dalla piu' ricca alla piu' semplice.

    I Discord meno recenti e i client alternativi rifiutano i campi che non conoscono.
    """
    name = str(game["name"])[:128].ljust(2)
    simple = {"type": 0, "details": name, "timestamps": {"start": int(game["started"])}}
    cover = str(game.get("cover") or "")
    if cover.startswith("https://") and len(cover) <= 256:
        simple["assets"] = {"large_image": cover, "large_text": name}
    # status_display_type 2: sotto il nome dell'utente compare il titolo del gioco.
    return ({**simple, "name": name, "status_display_type": 2},
            {**simple, "status_display_type": 2}, simple,
            {key: value for key, value in simple.items() if key != "assets"})


# ---------------------------------------------------------------- attivita'
class Presence:
    """Un solo thread, attivo finche' l'opzione e' accesa, tiene aggiornato Discord."""

    def __init__(self, current_game, open_channel=_open_channel, clock=time.monotonic):
        self._current_game, self._open, self._clock = current_game, open_channel, clock
        self._changed = threading.Event()
        self._lock = threading.Lock()
        self._thread = None
        self.enabled = False
        self.user, self.error = None, ""
        self._connection = self._shown = None
        self._sent_at = self._retry_at = 0.0
        self._level = 0

    def configure(self, enabled):
        with self._lock:
            if enabled and not self.enabled:
                self._retry_at = 0.0
            self.enabled = bool(enabled)
            self._changed.set()
            if self.enabled and not (self._thread and self._thread.is_alive()):
                self._thread = threading.Thread(target=self._run, name="FeyoraDiscord", daemon=True)
                self._thread.start()

    def wake(self):
        """Il gioco in corso e' cambiato."""
        self._changed.set()

    def stop(self):
        thread = self._thread
        self.configure(False)
        if thread:
            thread.join(timeout=2)

    def _run(self):
        while True:
            self._changed.clear()
            with self._lock:
                if not self.enabled:
                    self._disconnect()
                    self._thread = None
                    return
            try:
                self.update()
            except Exception:
                logging.exception("Attività Discord interrotta")
                self._disconnect()
            self._changed.wait(POLL_SECONDS)

    def update(self):
        """Un passo: si collega se serve e manda il gioco in corso."""
        now = self._clock()
        try:
            if self._connection is None:
                if now < self._retry_at:
                    return
                channel = self._open()
                if channel is None:
                    self.error = ""
                    return
                self._connection = Connection(channel)
                self.user, self.error, self._shown = self._connection.user, "", None
                logging.info("Discord collegato")
            game = self._current_game()
            if game != self._shown or now - self._sent_at >= REFRESH_SECONDS:
                self._send(game)
                self._shown, self._sent_at = game, now
        except DiscordError as exc:
            logging.warning("Discord ha rifiutato la richiesta: %s", exc)
            self._disconnect()
            self.error, self._retry_at = str(exc), now + REJECTED_SECONDS
        except OSError as exc:
            logging.info("Discord scollegato: %s", exc)
            self._disconnect()

    def _send(self, game):
        choices = activities(game) if game else (None,)
        first = min(self._level, len(choices) - 1)
        for level in range(first, len(choices)):
            try:
                self._connection.set_activity(choices[level])
            except DiscordError:
                if level == len(choices) - 1:
                    raise
            else:
                if game:
                    self._level = level
                return

    def _disconnect(self):
        # Discord toglie l'attivita' da solo quando il collegamento si chiude.
        connection, self._connection = self._connection, None
        self.user = None
        if connection:
            connection.close()


# ---------------------------------------------------------------- programma
def running():
    return bool(_processes())


def _processes():
    return [item for item in host.psutil.process_iter(["name"])
            if str(item.info.get("name") or "").lower() in PROCESSES]


def place():
    """"here" se Discord e' nel Gamescope di FEYORA, "desktop" se e' altrove, None se e' chiuso."""
    if session.legacy():    # FEYORA e' sul desktop anche lei
        return "here" if running() else None
    found = False
    for item in _processes():
        try:
            if MARK in item.cmdline():
                return "here"
            found = True
        except host.psutil.Error:   # appena terminato
            continue
    return "desktop" if found else None


def open_here(address="", minimized=False):
    """Apre Discord nel Gamescope di FEYORA; se c'e' gia', gli chiede di mostrarsi."""
    found = client()
    if not found:
        return False
    command = [*found[1], "--ozone-platform=x11", MARK, *(["--start-minimized"] if minimized else []),
               *(["--url", "--", address] if address else [])]
    process = host.popen(command, close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=process.wait, name="FeyoraDiscordWait", daemon=True).start()
    return True


def leave_desktop(seconds=8):
    """Chiude il Discord del desktop. Falso se resta aperto."""
    for item in _processes():
        try:
            item.terminate()
        except host.psutil.Error:   # chiudendo il primo si chiudono anche gli altri
            pass
    deadline = time.monotonic() + seconds
    while running():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)
    return True


def client():
    """(nome, comando) del Discord installato, o None."""
    if WINDOWS:
        return "Discord", None
    folders = ("/var/lib/flatpak/exports/bin",
               os.path.expanduser("~/.local/share/flatpak/exports/bin"))
    for program, identifier, name in CLIENTS:
        path = host.which(program)
        if path:
            return name, [path]
        if identifier and any(os.path.lexists(os.path.join(folder, identifier))
                              for folder in folders):
            return name, ["flatpak", "run", identifier]
    return None


def open_client(minimized=False, address=""):
    """Mostra Discord sul desktop, o lo avvia ridotto a icona. Falso se non e' installato."""
    found = client()
    if not found:
        return False
    command = [*found[1], *(["--start-minimized"] if minimized else []),
               *(["--url", "--", address] if address else [])]
    if host.which("systemd-run"):
        # systemd conosce lo schermo del desktop: dentro Gamescope Discord coprirebbe il gioco.
        result = host.run(["systemd-run", "--user", "--collect", "--quiet",
                           "--property=ExitType=cgroup", *command], capture_output=True,
                          text=True, timeout=10, check=False)
        if result.returncode == 0:
            return True
        logging.warning("systemd-run non ha aperto Discord: %s", result.stderr.strip()[:160])
    host.popen(command, close_fds=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True
