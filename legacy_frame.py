"""FEYORA Legacy: l'HUD dentro i fotogrammi del gioco, come l'overlay di Steam.

I ganci di frame_layer/ stanno nel gioco e si collegano qui. A ognuno si consegna una memoria
condivisa: FEYORA ci disegna l'HUD, il gancio lo incolla su ogni fotogramma e ne annota la
durata. Il formato e' quello di frame_layer/frame_shared.h.

Vulkan (e quindi Proton) trova il gancio da solo, con un layer registrato per l'utente mentre
FEYORA e' aperto: funziona anche se Steam era gia' acceso. A OpenGL serve LD_PRELOAD, che si
imposta solo per i giochi avviati direttamente da FEYORA.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import mmap
import os
import selectors
import shutil
import socket
import struct
import threading
import time

import paths

MAGIC, VERSION, HEADER = 0x52465946, 1, 4096
PANEL, COUNTER = range(2)               # i due piani dell'HUD
HELLO = struct.Struct("<IIQIIII")       # magic, versione, finestra, pid, larghezza, altezza, api
START = struct.Struct("<IIII")          # magic, versione, larghezza, altezza
HIDDEN, FPS_LIMIT, PRESENTED, PRESENTED_AT, TIMES = 16, 20, 24, 28, 32
TIMES_COUNT = 256
PLANES, PLANE_SIZE = TIMES + TIMES_COUNT * 4, 52
SEQUENCE, OPACITY, DRAWN, OFFSET, IMAGES = 0, 4, 8, 12, 20
MIN_SIZE, MAX_SIDE = (320, 200), 16384
MAX_CLIENTS = 16
ALIVE_MS = 1000         # senza fotogrammi da piu' tempo il gioco e' fermo: serve la finestra
STUCK_FRAMES = 10       # mostrati senza l'HUD: il gancio non riesce a disegnare
API = ("Vulkan", "OpenGL")


class GameFrame:
    """La superficie di un gioco collegato. Si disegna da un solo thread per piano."""

    def __init__(self, pid: int, width: int, height: int, api: int = 0):
        self.pid, self.size, self.api = pid, (width, height), api
        self.closed = self.broken = False
        capacities = [(width >> plane) * (height >> plane) * 4 for plane in (PANEL, COUNTER)]
        self.descriptor = os.memfd_create("feyora-hud", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        try:
            os.ftruncate(self.descriptor, HEADER + 2 * sum(capacities))
            # Non potra' piu' accorciarsi: leggere oltre la fine chiuderebbe il gioco.
            fcntl.fcntl(self.descriptor, fcntl.F_ADD_SEALS,
                        fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SEAL)
            self.memory = mmap.mmap(self.descriptor, 0)
        except OSError:
            os.close(self.descriptor)
            raise
        # Un intero allineato si scrive tutto insieme: il gioco non ne vede meta'.
        self._words = memoryview(self.memory)[:HEADER].cast("I")
        START.pack_into(self.memory, 0, MAGIC, VERSION, width, height)
        offset = HEADER
        for plane, capacity in enumerate(capacities):
            struct.pack_into("<II", self.memory, self._plane(plane) + OFFSET, offset, capacity)
            offset += 2 * capacity
        self._since: dict[int, tuple] = {}      # piano -> (fotogrammi, drawn) quando e' apparso
        self._read = 0

    @staticmethod
    def _plane(plane: int) -> int:
        return PLANES + plane * PLANE_SIZE

    def _get(self, offset: int) -> int:
        return self._words[offset // 4]

    def _set(self, offset: int, value: int) -> None:
        self._words[offset // 4] = value

    # ------------------------------------------------------------ verso il gioco
    def paint(self, plane: int, surface, x: int, y: int, area) -> None:
        """Consegna la parte `area` (x, y, larghezza, altezza) della superficie Cairo, che nel
        fotogramma comincia in (x, y)."""
        import cairo
        left, top = max(area.x, -x), max(area.y, -y)
        width = min(area.x + area.width, self.size[0] - x) - left
        height = min(area.y + area.height, self.size[1] - y) - top
        width, height = (min(side, whole >> plane) for side, whole in
                         zip((width, height), self.size))
        if width <= 0 or height <= 0 or self.closed:
            return
        place = self._plane(plane)
        sequence = (self._get(place + SEQUENCE) + 1) & 0xFFFFFFFF or 2      # 0 = mai disegnato
        offset, capacity = struct.unpack_from("<II", self.memory, place + OFFSET)
        start = offset + capacity * (sequence & 1)
        surface.flush()
        target = cairo.ImageSurface.create_for_data(
            memoryview(self.memory)[start:start + width * height * 4], cairo.FORMAT_ARGB32, width,
            height, width * 4)
        context = cairo.Context(target)
        context.set_operator(cairo.OPERATOR_SOURCE)
        context.set_source_surface(surface, -left, -top)
        context.paint()
        target.finish()
        struct.pack_into("<iiII", self.memory, place + IMAGES + 16 * (sequence & 1),
                         x + left, y + top, width, height)
        self._set(place + SEQUENCE, sequence)       # da qui in poi il gioco usa questa

    def set_opacity(self, plane: int, value: float) -> None:
        place = self._plane(plane)
        bits = struct.unpack("<I", struct.pack("<f", max(0.0, min(1.0, value))))[0]
        if bits and not self._get(place + OPACITY):
            self._since[plane] = self._get(PRESENTED), self._get(place + DRAWN)
        self._set(place + OPACITY, bits)

    def set_fps_limit(self, value: int) -> None:
        self._set(FPS_LIMIT, value)

    def hide(self, hidden: bool) -> None:
        self._set(HIDDEN, int(hidden))

    # ------------------------------------------------------------ dal gioco
    @property
    def presented(self) -> int:
        return self._get(PRESENTED)

    def alive(self) -> bool:
        """Il gioco sta mostrando fotogrammi, e l'HUD ci finisce davvero dentro."""
        now = time.monotonic_ns() // 1_000_000 & 0xFFFFFFFF
        return not (self.closed or self.broken) and bool(self._get(PRESENTED_AT)) and (
            now - self._get(PRESENTED_AT) & 0xFFFFFFFF) < ALIVE_MS

    def check(self, plane: int) -> None:
        """Se l'HUD non compare, da ora in poi per questo gioco si usa la finestra."""
        place = self._plane(plane)
        shown = self._get(place + OPACITY) and not self._get(HIDDEN)
        since, drawn = self._since.get(plane, (0, 0))
        if (shown and self._get(place + DRAWN) == drawn != self._get(place + SEQUENCE)
                and (self.presented - since & 0xFFFFFFFF) >= STUCK_FRAMES and not self.broken):
            self.broken = True
            logging.warning("HUD non disegnato dal gioco %s: si usa la finestra", self.pid)

    def times(self) -> list[float]:
        """Durata, in millisecondi, dei fotogrammi arrivati dall'ultima lettura."""
        count = self.presented
        first, self._read = max(self._read, count - TIMES_COUNT + 8), count
        return [self._get(TIMES + index % TIMES_COUNT * 4) / 1000
                for index in range(first, count)]


class FrameServer:
    """Aspetta i giochi su un socket. Non avviato, si comporta come se non ce ne fossero."""

    def __init__(self, name: str = ""):
        # Nome astratto (primo byte zero): si vede anche dai contenitori di Steam e dal Flatpak.
        self.name = name or f"feyora-frame-{os.getuid()}"
        self.fps_limit = 0
        self._lock = threading.Lock()
        self._games: dict[socket.socket, GameFrame] = {}
        self._thread = None

    def start(self, find_pid) -> None:
        """find_pid(risorsa X11) si chiama dal thread del server."""
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        try:
            listener.bind(f"\0{self.name}")
            listener.listen(MAX_CLIENTS)
        except OSError:
            listener.close()
            raise
        self._find_pid = find_pid
        self._awake, self._wake = os.pipe()
        self._thread = threading.Thread(target=self._run, args=(listener,), name="FeyoraGames",
                                        daemon=True)
        self._thread.start()

    def close(self) -> None:
        if self._thread:
            os.write(self._wake, b"q")
            self._thread.join(timeout=2)
            os.close(self._wake)
            self._thread = None

    def of(self, pid: int) -> GameFrame | None:
        """La superficie viva di quel processo: l'ultima, se ne ha piu' d'una."""
        with self._lock:
            games = [game for game in self._games.values() if pid and game.pid == pid]
        return next((game for game in reversed(games) if game.alive()), None)

    def set_fps_limit(self, value: int) -> None:
        with self._lock:
            self.fps_limit = value
            for game in self._games.values():
                game.set_fps_limit(value)

    @contextlib.contextmanager
    def hidden(self, pid: int):
        """Toglie l'HUD dai fotogrammi di quel gioco, per catturarne l'immagine."""
        game = self.of(pid)
        if not game:
            yield
            return
        game.hide(True)
        try:
            start, deadline = game.presented, time.monotonic() + 0.5
            # Qualche fotogramma puo' essere gia' in coda con l'HUD.
            while game.presented - start < 4 and time.monotonic() < deadline:
                time.sleep(0.004)
            yield
        finally:
            game.hide(False)

    # ------------------------------------------------------------ thread del server
    def _run(self, listener: socket.socket) -> None:
        with selectors.DefaultSelector() as selector, listener:
            selector.register(listener, selectors.EVENT_READ)
            selector.register(self._awake, selectors.EVENT_READ)
            waiting: set[socket.socket] = set()     # collegati, ma non si sono presentati
            while True:
                for key, _events in selector.select():
                    if key.fileobj == self._awake:
                        os.close(self._awake)
                        for connection in (*waiting, *self._games):
                            self._forget(connection)
                        return
                    if key.fileobj is listener:
                        connection, _address = listener.accept()
                        connection.setblocking(False)
                        if self._allowed(connection) and (
                                len(waiting) + len(self._games) < MAX_CLIENTS):
                            waiting.add(connection)
                            selector.register(connection, selectors.EVENT_READ)
                        else:
                            connection.close()
                        continue
                    connection = key.fileobj
                    if connection in waiting and self._welcome(connection):
                        waiting.discard(connection)
                        continue
                    waiting.discard(connection)     # chiuso, o non parla la nostra lingua
                    selector.unregister(connection)
                    self._forget(connection)

    @staticmethod
    def _allowed(connection: socket.socket) -> bool:
        """I socket astratti li raggiunge chiunque: valgono solo i processi dell'utente."""
        _pid, user, _group = struct.unpack("3i", connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return user == os.getuid()

    def _welcome(self, connection: socket.socket) -> bool:
        try:
            magic, version, window, pid, width, height, api = HELLO.unpack(
                connection.recv(HELLO.size + 1))
            if ((magic, version) != (MAGIC, VERSION) or width < MIN_SIZE[0]
                    or height < MIN_SIZE[1] or max(width, height) > MAX_SIDE or api >= len(API)):
                return False
            # Dentro un contenitore il gioco puo' conoscere un PID diverso: X11 sa quello vero.
            game = GameFrame(window and self._find_pid(window) or pid, width, height, api)
            game.set_fps_limit(self.fps_limit)
            try:
                socket.send_fds(connection, [b"F"], [game.descriptor])
            finally:
                os.close(game.descriptor)
        except (OSError, struct.error):
            return False
        with self._lock:
            self._games[connection] = game
        logging.info("HUD dentro il gioco: processo %s, %s, %sx%s", game.pid, API[api], width,
                     height)
        return True

    def _forget(self, connection: socket.socket) -> None:
        with self._lock:
            game = self._games.pop(connection, None)
        if game:
            game.closed = True      # la memoria si libera quando nessuno la usa piu'
        connection.close()


# ---------------------------------------------------------------- installazione dei ganci
BITS = ("64", "32")


def enabled() -> bool:
    """FEYORA_FRAME=0 lascia l'HUD nella sua finestra, senza nulla nei giochi."""
    return os.environ.get("FEYORA_FRAME") != "0"


def _folder() -> str:
    """Nella cartella dell'utente: quella dell'app non si vede dai contenitori di Steam."""
    return os.path.join(paths.USER_DIR, "frame")


def _library(part: str, bits: str) -> str:
    return f"libfeyora_frame_{part}.{bits}.so"


def _manifest(bits: str) -> str:
    return os.path.join(os.path.dirname(paths.USER_DIR), "vulkan", "implicit_layer.d",
                        f"feyora_frame.{bits}.json")


def _replace(path: str, write) -> None:
    """Il vecchio file resta intero per i giochi che lo stanno usando."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{os.getpid()}"
    try:
        write(temporary)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def install() -> bool:
    """Copia i ganci e registra il layer Vulkan. Falso se non sono stati compilati."""
    source = os.environ.get("FEYORA_FRAME_DIR") or os.path.join(paths.RES_DIR, "build", "frame")
    found = False
    for bits in BITS:
        for part in ("gl", "vulkan"):
            library = os.path.join(source, _library(part, bits))
            if os.path.isfile(library):
                _replace(os.path.join(_folder(), _library(part, bits)),
                         lambda path, library=library: shutil.copyfile(library, path))
        library = os.path.join(_folder(), _library("vulkan", bits))
        if not os.path.isfile(library):
            continue
        layer = {"file_format_version": "1.2.1", "layer": {
            "name": f"VK_LAYER_FEYORA_frame_{bits}", "type": "GLOBAL", "library_path": library,
            "library_arch": bits, "api_version": "1.4.0", "implementation_version": "1",
            "description": "FEYORA HUD", "disable_environment": {"DISABLE_FEYORA_FRAME": "1"}}}

        def write(path, layer=layer):
            with open(path, "w", encoding="utf-8") as file:
                json.dump(layer, file, indent=2)
        _replace(_manifest(bits), write)
        found = True
    return found


def uninstall() -> None:
    """A FEYORA chiuso nessun programma deve caricare il layer."""
    for bits in BITS:
        with contextlib.suppress(OSError):
            os.unlink(_manifest(bits))


def preload(environment: dict | None = None) -> dict | None:
    """L'ambiente di un gioco avviato da FEYORA, col gancio per OpenGL."""
    libraries = [os.path.join(_folder(), _library("gl", bits)) for bits in BITS]
    # In LD_PRELOAD spazi e due punti separano i file: con un percorso cosi' si rinuncia.
    libraries = [library for library in libraries
                 if os.path.isfile(library) and not set(library) & set(" :")]
    if not (enabled() and libraries):
        return environment
    environment = dict(os.environ if environment is None else environment)
    # Il caricatore salta da solo quella con i bit sbagliati.
    environment["LD_PRELOAD"] = ":".join(filter(None, (environment.get("LD_PRELOAD"), *libraries)))
    return environment
