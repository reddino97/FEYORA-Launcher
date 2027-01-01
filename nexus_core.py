"""Installa i giochi Xbox con Nexus senza aprirne la finestra (Linux).

Nexus Launcher separa la finestra dal programma che lavora, il suo "Core": `nexus-launcher
--rust-core PROFILO` riceve richieste e risponde con cornici di quattro byte di lunghezza e JSON.
Qui FEYORA sta al posto della finestra: accesso Microsoft, licenze, file e registrazione del gioco
restano a Nexus, e in Nexus il gioco compare come se l'avesse installato l'utente.

E' un protocollo interno e puo' cambiare: se il saluto non e' quello atteso FEYORA rinuncia e apre
la finestra di Nexus, come faceva prima.
https://github.com/domsvoboda/nexus-launcher (licenza MIT)
"""
from __future__ import annotations

import itertools
import json
import logging
import os
import queue
import re
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import host
import launch_options
import paths
import scanner
import xbox_library

PROTOCOL = "nexus-native-1"
NEEDED = {"get-snapshot", "account-refresh", "install-plan", "start-install", "pause-download",
          "resume-download", "cancel-download", "download-cancel-options", "shutdown"}
LARGEST = 16 * 1024 * 1024
ACTIVE = {"running", "queued"}
IDLE = 20               # secondi senza lavoro dopo i quali il Core si chiude
ROOM = 1.05             # il gioco installato occupa poco piu' di quanto si scarica
SAFE_LIBRARY = ("Games", "Xbox")    # nella cartella personale, dove serve (vedi _steady_library)


class CoreError(Exception):
    """Il motivo, come chiave da tradurre: space, installed, signin, busy, failed. `window` dice
    che serve la finestra di Nexus."""

    def __init__(self, reason="failed", window=False):
        super().__init__(reason)
        self.window = window


_REASONS = {"INSTALL_ACCOUNT_REQUIRED": ("signin", True), "INSTALL_ALREADY_QUEUED": ("installed", False),
            "INSTALL_RESUME_UNAVAILABLE": ("failed", True), "INSTALL_QUEUE_UNAVAILABLE": ("busy", True)}


def _command(profile: Path, launcher: str) -> list[str]:
    home = str(Path.home())
    environment = {
        "HOME": home, "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
        "XDG_DATA_HOME": str(profile.parent.parent),
        "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}",
        "NEXUS_CORE_LOCALE_MARKET": xbox_library._market(profile)}
    return ["/usr/bin/env", "-i", *(f"{key}={value}" for key, value in environment.items()),
            launcher, "--rust-core", str(profile)]


class _Core:
    def __init__(self, profile: Path, launcher: str):
        self.snapshot: dict = {}
        self.closed = False
        self._answers: dict[str, queue.Queue] = {}
        self._numbers = itertools.count(1)
        self._writing = threading.Lock()
        self._ready = queue.Queue()
        self._process = host.popen(_command(profile, launcher), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, close_fds=True)
        threading.Thread(target=self._read, name="feyora-nexus", daemon=True).start()
        try:
            hello = self._ready.get(timeout=20)
        except queue.Empty:
            hello = None
        if (not hello or hello.get("v") != 1 or hello.get("protocol") != PROTOCOL
                or not NEEDED <= set(hello.get("implementedMethods") or ())):
            self.close()
            raise CoreError("failed", window=True)
        self.methods = set(hello["implementedMethods"])
        self.snapshot = self.ask("get-snapshot")

    def _exactly(self, size: int) -> bytes:
        data = self._process.stdout.read(size)
        if len(data) < size:
            raise EOFError
        return data

    def _read(self) -> None:
        try:
            while True:
                size = struct.unpack(">I", self._exactly(4))[0]
                if size > LARGEST:
                    raise ValueError("cornice troppo grande")
                message = json.loads(self._exactly(size))
                kind = message.get("kind")
                if kind == "ready":
                    self._ready.put(message)
                elif kind == "response" and (waiting := self._answers.pop(str(message.get("id")), None)):
                    waiting.put(message)
                elif kind == "event" and message.get("name") == "snapshot":
                    self.snapshot = message.get("data") or {}
        except (EOFError, OSError, ValueError, AttributeError):
            pass
        self.closed = True
        self._ready.put(None)
        for waiting in list(self._answers.values()):
            waiting.put(None)

    def ask(self, method: str, *arguments, timeout: float = 30):
        number, answer = f"feyora-{next(self._numbers)}", queue.Queue()
        self._answers[number] = answer
        body = json.dumps({"v": 1, "kind": "request", "id": number, "window": "main",
                           "method": method, "args": list(arguments)}).encode()
        try:
            with self._writing:
                self._process.stdin.write(struct.pack(">I", len(body)) + body)
                self._process.stdin.flush()
            reply = None if self.closed else answer.get(timeout=timeout)
        except (OSError, ValueError, queue.Empty):
            reply = None
        finally:
            self._answers.pop(number, None)
        if reply is None:
            raise CoreError("failed")
        if reply.get("ok") is not True:
            error = reply.get("error") or {}
            logging.warning("Nexus ha rifiutato %s: %s", method, error.get("code"))
            problem = CoreError(*_REASONS.get(error.get("code"), ("failed", False)))
            problem.retry = error.get("code") in ("STALE", "PROFILE_BUSY")
            problem.download = error.get("downloadId")
            raise problem
        return reply.get("result")

    def rows(self) -> list[dict]:
        rows = self.snapshot.get("downloads")
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    def _hang_up(self) -> None:
        for stream in (self._process.stdin, self._process.stdout):
            try:
                stream.close()
            except OSError:
                pass

    def close(self) -> None:
        """Il Core mette al sicuro cio' che sta scaricando, che poi riprende da li'."""
        if not self.closed:
            try:
                self.ask("shutdown", timeout=10)
            except CoreError as exc:        # vuole sapere che il download in corso e' noto
                if download := getattr(exc, "download", None):
                    try:
                        self.ask("shutdown", download, timeout=10)
                    except CoreError:
                        pass
        try:
            self._process.stdin.close()     # anche da solo basta a farlo finire con ordine
        except OSError:
            pass
        try:
            self._process.wait(10)
            self._hang_up()
        except subprocess.TimeoutExpired:       # sta ancora mettendo al sicuro i file: finira' da solo
            logging.info("Nexus finisce di chiudere il download")
        self.closed = True


_lock = threading.RLock()
_core: _Core | None = None
_busy_until = 0.0
_wanted: dict[str, str] = {}        # {prodotto o gioco: id} di cio' che FEYORA deve portare a termine
_failed: dict[str, dict] = {}       # {id: riga} da mostrare finche' non la si toglie
_updates: dict[str, dict] = {}      # {gioco: riga} degli aggiornamenti trovati all'accensione
_refused = False                    # questo Nexus parla un'altra lingua


def _remember() -> None:
    """Cio' che resta da finire si ritrova alla prossima accensione."""
    try:
        with open(_notes(), "w", encoding="utf-8") as file:
            json.dump(_wanted, file)
    except OSError:
        logging.warning("Download Xbox non annotati", exc_info=True)


def _notes() -> str:
    return os.path.join(paths.DATA_DIR, "nexus_downloads.json")


def _program():
    profile = scanner._nexus_profile_dir()
    launcher = scanner.nexus_launcher()
    return (profile, launcher) if profile and launcher and xbox_library._backend(profile) else None


def available() -> bool:
    """True se FEYORA puo' installare da se'. Con Nexus aperto comanda la sua finestra."""
    return (sys.platform.startswith("linux") and not _refused and bool(_program())
            and not launch_options.client_running("nexus"))


def _wait_for_previous() -> None:
    """Due Core insieme non possono: uno appena chiuso puo' metterci ancora un po'."""
    for _ in range(90):
        if not launch_options._pgrep("-f", "nexus.* [-]-rust-core "):
            return
        time.sleep(1)
    raise CoreError("busy", window=True)


def _open() -> _Core:
    global _core, _busy_until, _refused
    with _lock:
        _busy_until = time.monotonic() + IDLE
        if _core is None or _core.closed:
            program = _program()
            if not program:
                raise CoreError("signin", window=True)
            if launch_options.client_running("nexus"):
                raise CoreError("busy", window=True)
            _wait_for_previous()
            try:
                _core = _Core(*program)
            except CoreError:
                _refused = True
                raise
            except OSError as exc:
                raise CoreError("failed", window=True) from exc
            threading.Thread(target=_watch, args=(_core,), name="feyora-nexus-idle", daemon=True).start()
        return _core


def _watch(core: _Core) -> None:
    """Chiude il Core quando non ha piu' niente da fare."""
    global _busy_until
    while not core.closed:
        time.sleep(2)
        with _lock:
            _settle(core)
            if any(row.get("status") in ACTIVE for row in core.rows()) or core.snapshot.get("ownedInstallActive"):
                _busy_until = time.monotonic() + IDLE
            elif time.monotonic() > _busy_until:
                core.close()


def _settle(core: _Core) -> None:
    """Dimentica cio' che e' finito, perche' non si riprovi alla prossima accensione."""
    states = {row.get("id"): row.get("status") for row in core.rows()}
    for product, number in list(_wanted.items()):
        state = states.get(number)
        if state in ("completed", "cancelled", "failed"):
            if state == "failed":
                _failed[number] = next(row for row in core.rows() if row.get("id") == number)
            del _wanted[product]
            _updates.pop(product, None)
            _remember()


def _signed_in(core: _Core) -> None:
    """Aspetta che Nexus abbia riletto l'account: prima rifiuta ogni richiesta."""
    account = core.ask("account-refresh", timeout=45)
    if not isinstance(account, dict) or not account.get("stored"):
        raise CoreError("signin", window=True)


def _plan(core: _Core, product: str) -> dict:
    for attempt in range(4):
        try:
            return core.ask("install-plan", product, timeout=60)
        except CoreError as exc:
            if attempt == 3 or not getattr(exc, "retry", False):
                raise
            time.sleep(1.5)
    raise CoreError("failed")


def install(product: str, place: str | None = None) -> dict | None:
    """Avvia l'installazione. Con piu' cartelle dei giochi e nessuna scelta ritorna la scelta da
    fare, {"size", "places"}, come installs.request."""
    core = _open()
    _signed_in(core)
    _steady_library(core)
    plan = _plan(core, product)
    choices = [choice for choice in plan.get("choices") or [] if choice.get("contentId")]
    if not choices:
        raise CoreError("failed", window=True)
    choice = next((item for item in choices if item.get("productId") == product), choices[0])
    size = int(choice.get("downloadBytes") or 0)
    places = [{"id": spot["id"], "main": spot["id"] == "default",
               "label": "" if spot["id"] == "default" else spot.get("name") or spot.get("path"),
               "free": spot.get("availableBytes") or 0, "total": spot.get("totalBytes") or 0,
               "enough": (spot.get("availableBytes") or 0) > size * ROOM, "preferred": bool(spot.get("default"))}
              for spot in (plan.get("gameLibraries") or {}).get("locations") or [] if spot.get("available")]
    places = _one_per_disk(places, plan)
    places.sort(key=lambda spot: (not spot["enough"], not spot.pop("preferred"), -spot["free"]))
    if place is None and len(places) > 1:
        return {"size": size, "places": places}
    chosen = next((spot for spot in places if place in (None, spot["id"])), None)
    if chosen is None:
        raise CoreError("failed", window=True)
    if not chosen["enough"]:
        raise CoreError("space")
    answer = core.ask("start-install", {
        "productId": product, "selectedContentId": choice["contentId"],
        "selectionMarket": plan["market"], "libraryId": chosen["id"], "selectedAddons": []})
    for number in [number for number, row in _failed.items() if row.get("productId") == product]:
        del _failed[number]
    _wanted[product] = answer["id"]
    _remember()
    logging.info("Installazione affidata a Nexus: prodotto=%s", product)
    return None


def _disk_kind(path: str) -> str:
    try:
        return host.run(["stat", "-f", "-c", "%T", path], capture_output=True, text=True,
                        timeout=5, check=False).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _steady_library(core: _Core) -> None:
    """Nexus riconosce i giochi dal numero del disco, che con btrfs cambia a ogni accensione: nella
    sua cartella predefinita un download interrotto andrebbe perso. Le cartelle aggiunte hanno un
    contrassegno e non ne risentono, quindi con btrfs se ne aggiunge una."""
    spots = (core.snapshot.get("gameLibraries") or {}).get("locations") or []
    own = next((spot for spot in spots if spot.get("id") == "default"), None)
    if not own or "add-game-library" not in core.methods or _disk_kind(own["path"]) != "btrfs":
        return
    try:
        device = os.stat(own["path"]).st_dev
        if any(spot["id"] != "default" and spot.get("available") and os.stat(spot["path"]).st_dev == device
               for spot in spots):
            return
        folder = os.path.join(os.path.realpath(Path.home()), *SAFE_LIBRARY)
        os.makedirs(folder, mode=0o755, exist_ok=True)
        if os.stat(folder).st_dev == device:
            core.ask("add-game-library", folder)
    except (OSError, CoreError):        # si puo' sempre usare quella predefinita
        logging.warning("Cartella dei giochi Xbox non aggiunta", exc_info=True)


def _one_per_disk(places: list[dict], plan: dict) -> list[dict]:
    """Un posto per disco. Fra due sullo stesso si tiene quello aggiunto, che ha il contrassegno."""
    folders = {spot["id"]: spot.get("path")
               for spot in (plan.get("gameLibraries") or {}).get("locations") or []}
    disks: dict = {}
    for place in sorted(places, key=lambda place: not place["main"]):
        try:
            device = os.stat(folders[place["id"]]).st_dev
        except (OSError, TypeError):
            device = place["id"]
        former = disks.get(device)
        if former and former["main"]:
            place = {**place, "main": True, "label": "", "preferred": former["preferred"] or place["preferred"]}
        elif former:
            continue
        disks[device] = place
    return list(disks.values())


def _row(core: _Core, product: str) -> dict:
    """Il download di un prodotto: quello vivo, se ce n'e' anche di vecchi."""
    rows = [row for row in core.rows()
            if product in (row.get("gameId"), row.get("productId"), row.get("baseProductId"))]
    found = ([row for row in rows if row.get("status") in ACTIVE | {"paused"}]
             or [row for row in rows if row.get("id") == _wanted.get(product)] or rows[-1:])
    if not found:
        raise CoreError("failed")
    return found[0]


def pause(product: str) -> None:
    core = _open()
    core.ask("pause-download", _row(core, product)["id"])


def resume(product: str) -> None:
    core = _open()
    _signed_in(core)
    row = _row(core, product)
    if row.get("status") == "failed":       # fermato prima che ci fosse qualcosa da riprendere
        install(product)
        return
    if row.get("status") == "paused":
        core.ask("resume-download", row["id"])
    _wanted[product] = row["id"]
    _remember()


def cancel(product: str) -> None:
    """Annulla e toglie i file scaricati fin li'."""
    core = _open()
    row = _row(core, product)
    _wanted.pop(product, None)
    _remember()
    if row.get("kind") == "update" or row.get("waiting") and not row.get("destination"):
        core.ask("cancel-download", row["id"], "keep")
        return
    options = core.ask("download-cancel-options", row["id"], timeout=60)
    if not options.get("review"):
        raise CoreError("busy")
    core.ask("cancel-download", row["id"], "delete-files", options["review"], timeout=120)


def forget(product: str) -> None:
    for number in [number for number, row in _failed.items()
                   if product in (row.get("productId"), row.get("gameId"))]:
        del _failed[number]
    if _wanted.pop(product, None):
        _remember()


def find_updates() -> None:
    """Chiede a Nexus quali giochi installati hanno una versione nuova, senza scaricarla."""
    core = _open()
    if not {"check-game-updates", "update-installed-game"} <= core.methods or not core.snapshot.get("games"):
        return
    _signed_in(core)
    core.ask("check-game-updates", timeout=60)
    for _ in range(60):
        found = core.snapshot.get("gameUpdates") or {}
        if found and not any(state.get("checking") for state in found.values()):
            break
        time.sleep(1)
    else:
        return
    _updates.clear()
    _updates.update({game["id"]: {"id": game["id"], "gameId": game["id"], "kind": "update",
                                  "title": game.get("title"), "productId": game.get("storeId"),
                                  "status": "available"}
                     for game in core.snapshot["games"] if (found.get(game["id"]) or {}).get("available")})


def update(game: str) -> None:
    core = _open()
    _signed_in(core)
    _wanted[game] = core.ask("update-installed-game", game)["id"]
    _remember()


def release() -> bool:
    """Una partita o la finestra di Nexus hanno bisogno del suo profilo: il download si ferma e
    riprende quando hanno finito. True se ce n'era uno."""
    with _lock:
        core = _core
        if core is None or core.closed:
            return False
        _settle(core)
        core.close()
    if _wanted:
        threading.Thread(target=_when_free, name="feyora-nexus-resume", daemon=True).start()
    return bool(_wanted)


def _when_free(appears: float = 90, pause: float = 5) -> None:
    """Aspetta che Nexus si apra e poi si chiuda, quindi riprende."""
    deadline = time.monotonic() + appears
    try:
        while time.monotonic() < deadline and not launch_options.client_running("nexus"):
            time.sleep(pause)
        while launch_options.client_running("nexus"):
            time.sleep(pause)
    except launch_options.OptionsError:
        return
    resume_all()


def resume_all() -> None:
    for product in list(_wanted):
        try:
            if available():
                resume(product)
        except CoreError:
            logging.warning("Download Xbox non ripreso: %s", product)


def start() -> None:
    """All'accensione: riprende cio' che era rimasto a meta'."""
    try:
        with open(_notes(), encoding="utf-8") as file:
            saved = json.load(file)
    except (OSError, ValueError):
        return
    if isinstance(saved, dict):
        _wanted.update({str(product): str(number) for product, number in saved.items()})
    if _wanted:
        threading.Thread(target=resume_all, name="feyora-nexus-resume", daemon=True).start()


def downloads() -> list[dict] | None:
    """Le righe da mostrare, o None se FEYORA non ha niente in mano e si guarda solo Nexus."""
    core = _core
    if core and not core.closed and _lock.acquire(blocking=False):
        try:
            _settle(core)
        finally:
            _lock.release()
    live = [] if core is None or core.closed else [
        row for row in core.rows() if row.get("status") in ACTIVE
        or row.get("status") == "paused" and (not row.get("recovered") or row.get("id") in _wanted.values())]
    shown = {row.get("gameId") for row in live}
    idle = []
    if not live:        # fermi finche' Nexus e' occupato
        idle = [{"id": number, "productId": product.partition("-")[0], "status": "paused", "held": True,
                 "gameId": product if "-" in product else None} for product, number in _wanted.items()]
    rows = (live + idle + list(_failed.values())
            + [row for game, row in _updates.items() if game not in shown and game not in _wanted])
    return rows or (None if core is None or core.closed else [])
