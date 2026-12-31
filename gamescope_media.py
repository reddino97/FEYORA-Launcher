"""Lettori musicali, copertine e preferenze dell'overlay Linux.

Tutto puo' bloccare per qualche istante: va usato dal thread di lavoro dell'overlay.
"""
from __future__ import annotations

import array
import glob
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.request
from urllib.parse import unquote, urlsplit

import desktop_apps
import host
import session

MPRIS, MPRIS_PATH = "org.mpris.MediaPlayer2", "/org/mpris/MediaPlayer2"
MAX_PICTURE_BYTES = 6 * 1024 * 1024
COVER_HEIGHT = 184        # il doppio di quanto occupa nel pannello: resta nitida in 4K
PREVIEW_HEIGHT, ICON_SIZE = 270, 96     # miniatura e icona di una finestra


class OverlayError(RuntimeError):
    """Errore con un codice traducibile, da mostrare nel pannello."""


def _run(*command, timeout=4) -> str:
    try:
        result = host.run(command, capture_output=True, text=True, timeout=timeout,
                                check=False, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OverlayError("unavailable") from exc
    if result.returncode:
        logging.warning("Comando overlay fallito: %s: %s", command[0], result.stderr.strip()[:160])
        raise OverlayError("failed")
    return result.stdout


def read_json(path: str | None) -> dict:
    try:
        with open(path or "", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: str, data: dict) -> None:
    temporary = f"{path}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    except OSError as exc:
        raise OverlayError("failed") from exc


# ---------------------------------------------------------------- copertine
def _image_modules():
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf
    return Gdk, GdkPixbuf


def _surface(pixbuf):
    Gdk, _pixbuf = _image_modules()
    return Gdk.cairo_surface_create_from_pixbuf(pixbuf, 1, None)


def _fill(pixbuf, width: int, height: int):
    """Ritaglia al centro e ridimensiona, senza deformare."""
    _gdk, GdkPixbuf = _image_modules()
    scale = max(width / pixbuf.get_width(), height / pixbuf.get_height())
    inner_width = max(1, min(pixbuf.get_width(), round(width / scale)))
    inner_height = max(1, min(pixbuf.get_height(), round(height / scale)))
    return pixbuf.new_subpixbuf(
        (pixbuf.get_width() - inner_width) // 2, (pixbuf.get_height() - inner_height) // 2,
        inner_width, inner_height).scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)


def _decode(data: bytes):
    _gdk, GdkPixbuf = _image_modules()
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(data)
    finally:
        loader.close()
    return loader.get_pixbuf()


def _read(source: str) -> bytes:
    """File locale oppure immagine https (le copertine di Spotify sono online)."""
    parts = urlsplit(source)
    if parts.scheme == "https":
        request = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=6) as response:
            data = response.read(MAX_PICTURE_BYTES + 1)
    elif parts.scheme in ("", "file"):
        with open(unquote(parts.path) if parts.scheme else source, "rb") as file:
            data = file.read(MAX_PICTURE_BYTES + 1)
    else:
        raise ValueError("origine non supportata")
    if len(data) > MAX_PICTURE_BYTES:
        raise ValueError("immagine troppo grande")
    return data


def load_preview(path: str) -> object:
    """Miniatura di una cattura dello schermo."""
    image = _decode(_read(path))
    width = round(image.get_width() * PREVIEW_HEIGHT / image.get_height())
    return _surface(_fill(image, width, PREVIEW_HEIGHT))


def window_icon(values: list[int]) -> object:
    """Icona di una finestra dalla proprieta' _NET_WM_ICON; None se non c'e' o e' guasta.

    Sono piu' misure di seguito: larghezza, altezza e poi i pixel come 0xAARRGGBB.
    """
    sizes, start = [], 0
    while start + 2 <= len(values):
        width, height = values[start], values[start + 1]
        if not 0 < width <= 1024 or not 0 < height <= 1024:
            break
        if start + 2 + width * height <= len(values):
            sizes.append((width, height, start + 2))
        start += 2 + width * height
    if not sizes:
        return None
    # La piu' piccola che basta, altrimenti la piu' grande.
    large = [item for item in sizes if item[0] >= ICON_SIZE]
    width, height, start = min(large) if large else max(sizes)
    pixels = array.array("I")
    for value in values[start:start + width * height]:
        alpha = value >> 24 & 0xFF
        # Cairo vuole i colori gia' moltiplicati per l'opacita'.
        pixels.append(alpha << 24 | (value >> 16 & 0xFF) * alpha // 255 << 16
                      | (value >> 8 & 0xFF) * alpha // 255 << 8 | (value & 0xFF) * alpha // 255)
    import cairo
    return cairo.ImageSurface.create_for_data(
        bytearray(pixels.tobytes()), cairo.FORMAT_ARGB32, width, height, width * 4)


def load_picture(source: str) -> object:
    """Copertina come superficie Cairo, quadrata o piu' stretta."""
    image = _decode(_read(source))
    width = max(1, round(image.get_width() * COVER_HEIGHT / image.get_height()))
    return _surface(_fill(image, min(width, COVER_HEIGHT), COVER_HEIGHT))


class PictureLoader:
    """Carica in un thread a parte: una rete lenta non ferma i comandi del pannello."""

    def __init__(self):
        self.on_ready = lambda: None
        self._cache: dict[str, object] = {}

    def get(self, source: str) -> object:
        """None finche' non e' pronta."""
        if not source:
            return None
        if source not in self._cache:
            while len(self._cache) >= 8:
                del self._cache[next(iter(self._cache))]
            self._cache[source] = None
            threading.Thread(target=self._load, args=(source,), daemon=True,
                             name="FeyoraOverlayPicture").start()
        return self._cache[source]

    def _load(self, source: str) -> None:
        try:
            self._cache[source] = load_picture(source)
        except Exception as exc:   # rete assente, formato ignoto: resta il segnaposto
            logging.info("Copertina non disponibile: %s", type(exc).__name__)
            return
        self.on_ready()


# ---------------------------------------------------------------- lettori
def _bus_call(name, path, interface, method, arguments=None):
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return bus.call_sync(name, path, interface, method, arguments, None,
                             Gio.DBusCallFlags.NONE, 800, None).unpack()
    except GLib.Error as exc:
        raise OverlayError("no_player") from exc


def _properties(bus: str, interface: str) -> dict:
    from gi.repository import GLib
    return _bus_call(bus, MPRIS_PATH, "org.freedesktop.DBus.Properties", "GetAll",
                     GLib.Variant("(s)", (interface,)))[0]


def _music_app(identifier: str, path: str) -> dict | None:
    """Legge un file .desktop; None se non e' un lettore musicale da mostrare."""
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            text = file.read()
    except OSError:
        return None
    main = text.partition("[Desktop Entry]")[2].partition("\n[")[0]
    values = dict(re.findall(r"^(\w+)\s*=\s*(.*?)\s*$", main, re.M))
    kinds = set(values.get("Categories", "").split(";"))
    if ("true" in (values.get("NoDisplay"), values.get("Hidden")) or "Mixer" in kinds
            or not values.get("Name")
            or not ("Music" in kinds or {"Audio", "Player"} <= kinds)):
        return None
    # "Spotify (Launcher)" -> "Spotify"
    return {"id": identifier, "window": values.get("StartupWMClass", "").lower(),
            "name": re.sub(r"\s*\(.*?\)\s*$", "", values["Name"]) or values["Name"]}


def _is_same(app: dict, player: dict) -> bool:
    stem, entry = app["id"].removesuffix(".desktop").lower(), player["entry"].lower()
    return app["name"].lower() == player["name"].lower() or bool(entry) and (
        entry in (stem, stem.rsplit(".", 1)[-1]) or stem.startswith(entry + "-"))


def _window_names(app: dict) -> set[str]:
    stem = app["id"].removesuffix(".desktop").lower()
    return {stem, stem.rsplit(".", 1)[-1], app["window"]} - {""}


def _process(bus: str) -> int:
    """Il processo di un lettore aperto."""
    from gi.repository import GLib
    return _bus_call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                     "GetConnectionUnixProcessID", GLib.Variant("(s)", (bus,)))[0]


class MediaPlayers:
    """Lettori aperti (standard MPRIS: Spotify, browser...) e lettori installati."""

    def __init__(self, preferences: dict, save):
        self.preferences, self._save = preferences, save
        self._identities: dict[str, dict] = {}
        self._installed: list[dict] | None = None

    def installed(self, refresh: bool = False) -> list[dict]:
        if self._installed is None or refresh:
            found: dict[str, dict | None] = {}
            for folder in desktop_apps.application_folders():
                for path in glob.glob(f"{folder}/**/*.desktop", recursive=True):
                    name = os.path.relpath(path, folder).replace(os.sep, "-")
                    if name not in found:   # la prima cartella ha la precedenza
                        found[name] = _music_app(name, path)
            self._installed = sorted(filter(None, found.values()),
                                     key=lambda item: item["name"].lower())
        return self._installed

    def open_players(self) -> list[dict]:
        """Prima chi sta suonando, poi i lettori veri e propri, infine browser e altro."""
        try:
            names = _bus_call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                              "org.freedesktop.DBus", "ListNames")[0]
        except OverlayError:
            return []
        buses = [name for name in names if name.startswith(MPRIS + ".")]
        self._identities = {bus: value for bus, value in self._identities.items() if bus in buses}
        players = []
        for bus in buses:
            try:
                values = _properties(bus, MPRIS + ".Player")
                if bus not in self._identities:
                    self._identities[bus] = _properties(bus, MPRIS)
            except OverlayError:
                continue
            players.append(self._player(bus, values, self._identities[bus]))
        return sorted(players, key=lambda item: (not item["playing"], not item["dedicated"],
                                                 item["name"].lower()))

    def _player(self, bus: str, values: dict, identity: dict) -> dict:
        def seconds(value):
            return value / 1e6 if isinstance(value, (int, float)) and value > 0 else 0.0

        metadata = values.get("Metadata") or {}
        base = bus.removeprefix(MPRIS + ".").split(".")[0]
        player = {"bus": bus, "name": str(identity.get("Identity") or base.capitalize()),
                  "entry": str(identity.get("DesktopEntry") or base),
                  "can_raise": bool(identity.get("CanRaise")),
                  "can_quit": bool(identity.get("CanQuit")),
                  "playing": values.get("PlaybackStatus") == "Playing",
                  "title": str(metadata.get("xesam:title") or ""),
                  "artist": ", ".join(map(str, metadata.get("xesam:artist") or [])),
                  "art": str(metadata.get("mpris:artUrl") or ""),
                  "position": seconds(values.get("Position")),
                  "length": seconds(metadata.get("mpris:length"))}
        app = next((item for item in self.installed() if _is_same(item, player)), None)
        return {**player, "key": app["id"] if app else base, "dedicated": bool(app)}

    def current(self, players: list[dict] | None = None) -> dict | None:
        """Il lettore scelto dall'utente se e' aperto, altrimenti quello che suona."""
        players = self.open_players() if players is None else players
        return next((item for item in players if item["key"] == self.preferences.get("player")),
                    players[0] if players else None)

    def control(self, method: str, player: dict | None = None) -> None:
        player = player or self.current()
        if not player:
            raise OverlayError("no_player")
        _bus_call(player["bus"], MPRIS_PATH, MPRIS + ".Player", method)

    def favourite(self) -> dict | None:
        """Lettore del pulsante "Apri": quello scelto, poi Spotify, poi uno qualsiasi."""
        apps = self.installed()
        chosen = self.preferences.get("player")
        return next((item for item in apps if item["id"] == chosen), None) or next(
            (item for item in apps if "spotify" in item["id"].lower()), apps[0] if apps else None)

    def owns(self, window_class: str) -> bool:
        """Vero se la finestra con questa WM_CLASS e' di un lettore installato."""
        names = set(filter(None, window_class.lower().split("\0")))
        return any(names & _window_names(item) for item in self.installed())

    def find(self, key: str) -> dict | None:
        """Il lettore, se e' aperto."""
        return next((item for item in self.open_players() if item["key"] == key), None)

    def names(self, key: str) -> set[str]:
        """Le WM_CLASS che possono avere le sue finestre."""
        return next((_window_names(item) for item in self.installed() if item["id"] == key), set())

    @staticmethod
    def on_desktop(player: dict) -> bool:
        """Vero se e' aperto fuori da FEYORA, dove il controller non arriva."""
        return not session.legacy() and host.has_environment(_process(player["bus"]), "FEYORA_GAMESCOPE_SESSION=1") is False

    @staticmethod
    def raise_window(player: dict) -> None:
        if player["can_raise"]:
            _bus_call(player["bus"], MPRIS_PATH, MPRIS, "Raise")

    def leave_desktop(self, player: dict, seconds: float = 8) -> None:
        """Chiude il lettore aperto sul desktop: ne resta aperto uno solo per volta."""
        try:
            process = host.psutil.Process(_process(player["bus"]))
            if player["can_quit"]:
                _bus_call(player["bus"], MPRIS_PATH, MPRIS, "Quit")
            else:
                process.terminate()
            # Finche' il processo vive, riaprirlo mostrerebbe ancora quello del desktop.
            deadline, insist = time.monotonic() + seconds, time.monotonic() + seconds / 2
            while host.psutil.Process(process.pid).name():
                if time.monotonic() >= deadline:
                    raise OverlayError("failed")
                if time.monotonic() >= insist:
                    process.terminate()
                time.sleep(0.2)
        except host.psutil.Error:
            pass        # si e' chiuso

    def launch(self, key: str) -> None:
        """Lo apre nel Gamescope di FEYORA, dove si usa anche col controller."""
        if not any(item["id"] == key for item in self.installed()):
            raise OverlayError("no_player_app")
        try:
            command, folder = desktop_apps.command(key)
            process = host.popen(command, cwd=folder, close_fds=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ValueError) as exc:
            raise OverlayError("failed") from exc
        threading.Thread(target=process.wait, name="FeyoraPlayerWait", daemon=True).start()

    def choose(self, key: str) -> None:
        self.preferences["player"] = key
        self._save()
