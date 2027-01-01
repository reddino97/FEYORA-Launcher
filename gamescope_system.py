"""Funzioni di sistema usate dall'overlay Linux: finestre, audio, musica, prestazioni.

Tutti i metodi possono bloccare per qualche istante: vanno chiamati dal thread di
lavoro dell'overlay, mai da quello GTK. Gli errori previsti sono OverlayError.
"""
from __future__ import annotations

import collections
import glob
import json
import logging
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

import discord_presence
import game_mode
import host
import paths
import reopen
import gamescope_osd as osd
import screenshots
from game_mods import MENU_KEYS, GameMods
from gamescope_bluetooth import Bluetooth
from gamescope_discord import DiscordWindow
from gamescope_launch import LoadingWindow
from gamescope_sound import STREAM_NAME as SOUND_STREAM
from gamescope_media import (MediaPlayers, OverlayError, PictureLoader, _run, load_preview,
                             read_json, window_icon, write_json)
from gamescope_network import Network
from gamescope_windows import SIZE_BEFORE, X11, Windows

psutil = host.psutil    # in Flatpak vede i processi del sistema, non quelli della sandbox

FPS_LIMITS = (0, 30, 40, 60, 90, 120)
FILTERS = {"linear": 0, "fsr": 2, "nis": 3, "pixel": 1}
CLOSE_SECONDS = 4       # quanto si aspetta una finestra chiusa con le buone
# Funzioni dello schermo: (richiesta, lo schermo la prevede), proprieta' lette da Gamescope.
SCREEN = {"vrr": ("GAMESCOPE_VRR_ENABLED", "GAMESCOPE_VRR_CAPABLE"),
          "hdr": ("GAMESCOPE_DISPLAY_HDR_ENABLED", "GAMESCOPE_DISPLAY_SUPPORTS_HDR")}
# Alcuni controller non dicono la percentuale, ma solo un livello.
BATTERY_LEVELS = {"Critical": 5, "Low": 15}
# Gamescope sfoca il gioco solo sotto cio' che e' trasparente (modalita' 1).
BLUR = {"GAMESCOPE_BLUR_RADIUS": 30, "GAMESCOPE_BLUR_FADE_DURATION": 120}
MAX_ICON = 1 << 19      # valori di _NET_WM_ICON: bastano per tutte le misure abituali
PNG_END = b"IEND\xaeB`\x82"
SHARPNESS = {"high": 2, "medium": 10, "low": 18}   # Gamescope: 0 = massima, 20 = minima
STEAM_PROCESSES = {"steam", "steamwebhelper", "steam.sh", "gameoverlayui"}
# Client e launcher: durante l'avvio di un gioco restano dietro. /proc tronca i nomi a 15 lettere.
CLIENT_PROCESSES = STEAM_PROCESSES | {
    "epicgameslauncher", "epicgameslaunch", "nexus-launcher", "heroic", "lutris", "faugus-launcher",
    "eadesktop.exe", "ealauncher.exe", "ubisoftconnect.exe", "ubisoftconnect.", "upc.exe",
    "uplaywebcore.exe", "uplaywebcore.ex", "battle.net.exe", "galaxyclient.exe", "galaxyclient.ex"}
CLIENT_WINDOWS = {"steam", "steamwebhelper", "epicgameslauncher", "org.xodusgaming.nexus",
                  "heroic", "net.lutris.lutris"}
# Come si presentano le voci di Discord e dei client compatibili nel mixer.
DISCORD_STREAMS = ("discord", "vesktop", "legcord", "equibop", "webrtc voiceengine")
DEFAULT_SINK, DEFAULT_SOURCE = "@DEFAULT_AUDIO_SINK@", "@DEFAULT_AUDIO_SOURCE@"
STEAM_FOLDERS = ("~/.local/share/Steam", "~/.steam/steam",
                 "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")
# Easy Anti-Cheat su CachyOS: https://wiki.cachyos.org/configuration/easy_anti_cheat/
EAC_SETUP, EAC_ENTRY = "/usr/bin/eac-setup", "cachyos-eac.conf"
EAC_PASSWORD_SECONDS = 180
EAC_STATE = f"""
[ -x {EAC_SETUP} ] && [ -f /usr/local/share/applications/cachyos-eac-boot.desktop ] || exit 1
tail -c +5 /sys/firmware/efi/efivars/LoaderEntrySelected-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f \
  2>/dev/null | tr -d '\\000'
exit 0"""
IMAGE_DEFAULTS = {"filter": "linear", "sharpness": "medium", "fps_limit": 0}


class GameSystem:
    def __init__(self, launcher_pid: int | None = None, settings_path: str | None = None,
                 preferences_path: str | None = None):
        self.x11 = self._connect()
        self.preferences_path = preferences_path
        self.preferences = read_json(preferences_path)
        self.windows = self._open_windows(self.x11)
        self.discord_window = DiscordWindow(self.x11, self.windows)
        self._icons: dict[int, object] = {}
        self._previews: dict[int, object] = {}
        # Tolto dall'ambiente: i programmi aperti dall'overlay non devono riceverlo.
        self._server = os.environ.pop("FEYORA_SERVER", "")
        self.players = MediaPlayers(self.preferences, self._save_preferences)
        self.pictures = PictureLoader()
        self.settings_path = settings_path
        self.remembered = self._load_remembered()
        self._applied_to = ""
        self._without_game = 0
        self.launcher_pid = launcher_pid or host.pid(os.getppid())
        self.launcher_window = 0
        self.run_as_admin = None    # in modalita' gioco la password la chiede FEYORA
        self.fps_limit = 0
        self.filter = "linear"
        self.sharpness = "medium"
        self._frames: osd.FrameTimes | None = None
        self._counting = False      # si aspetta che un gioco disegni
        self._gpu = self._find_gpu()
        self.network = Network()
        self.bluetooth = Bluetooth()
        self.mods = GameMods(os.path.join(paths.DATA_DIR, "mods"), self._read_number(
            f"{self._gpu}/ip_discovery/die/0/GC/0/major") or 0)
        psutil.cpu_percent(None)
        for name in SCREEN:
            if self.preferences.get(name):
                self._set_screen(name, True)

    # Gli agganci a Gamescope; legacy_overlay.py li sostituisce con quelli del desktop.
    def _connect(self):
        return X11()

    def _open_windows(self, x11):
        return Windows(x11)

    def _open_frames(self):
        return osd.FrameTimes()

    def _candidates(self) -> list[tuple[int, int]]:
        """Le finestre fra cui cercare il gioco."""
        return self._windows()

    def _save_preferences(self) -> None:
        if self.preferences_path:
            write_json(self.preferences_path, self.preferences)

    # ------------------------------------------------------------ finestre
    def _windows(self) -> list[tuple[int, int]]:
        """(finestra, pid) dalla usata piu' di recente, e intanto riconosce quella di FEYORA."""
        known = self.windows.known()
        self.launcher_window = next((window for window, pid in known if pid == self.launcher_pid),
                                    self.launcher_window)
        self.windows.base = self.launcher_window
        return known

    @staticmethod
    def _process_name(pid: int) -> str:
        """Vuoto se il processo non c'e' piu' o non si conosce."""
        try:
            return psutil.Process(pid).name().lower() if pid else ""
        except psutil.Error:
            return ""

    def game(self) -> dict | None:
        """La finestra piu' recente che non sia di FEYORA, di un client, di Discord o musica."""
        for window, pid in self._candidates():
            if (pid not in (self.launcher_pid, host.pid())
                    and not self.discord_window.owns(window)
                    and self._process_name(pid) and not self._is_client(window, pid)
                    and not self.is_player(window)):
                return {"window": window, "pid": pid, "title": self.x11.title(window) or "?"}
        return None

    def _is_client(self, window: int, pid: int) -> bool:
        return self._process_name(pid) in CLIENT_PROCESSES or not CLIENT_WINDOWS.isdisjoint(
            self.x11.window_class(window).split("\0"))

    def is_player(self, window: int) -> bool:
        kind = self.x11.window_class(window)
        return self.players.owns(kind) or "zenity" in kind.lower().split("\0") and (
            "spotify" in self.x11.title(window).lower())    # spotify-launcher che lo scarica

    def player_in_front(self) -> bool:
        front = self.windows.front()
        return bool(front) and self.is_player(front)

    def start_player(self, key: str) -> str:
        """Apre il lettore; "here" o "desktop" se c'era gia', e allora non lo si tocca."""
        player, names = self.players.find(key), self.players.names(key)
        if any(not names.isdisjoint(self.x11.window_class(window).lower().split("\0"))
               for window, _pid in self.windows.known()):
            return "here"
        if player:
            return "desktop" if self.players.on_desktop(player) else "here"
        self.players.launch(key)
        return ""

    def loading_windows(self, everything: bool = False) -> list[LoadingWindow]:
        """Tutte tranne FEYORA e il suo overlay, dalla piu' recente. Discord e la musica, che
        durante l'avvio di un gioco non c'entrano, solo con `everything`."""
        wide, tall = self.x11.size() or (0, 0)
        found = []
        for window, pid in self._windows():
            if pid in (self.launcher_pid, host.pid()) or not everything and (
                    self.discord_window.owns(window) or self.is_player(window)):
                continue
            # Vale la misura scelta dal programma: distingue i launcher dai giochi. Minecraft
            # si apre in una finestra piccola, ma e' gia' il gioco.
            width, height = (self.x11.cardinals(SIZE_BEFORE, window)
                             or self.x11.size(window) or (0, 0))
            big = width >= min(wide * .5, 1200) and height >= min(tall * .5, 680)
            found.append(LoadingWindow(
                window, pid, big or self.x11.title(window).startswith("Minecraft"),
                self._is_client(window, pid), self.windows.is_hidden(window),
                self.is_player(window)))
        return found

    def game_started(self, sure: bool) -> bool:
        """Lo dice a FEYORA; falso se per lei quella finestra non e' ancora il gioco."""
        try:
            return bool(self._ask_launcher(f"launch/started?sure={int(sure)}", "POST")["accepted"])
        except (OSError, ValueError, KeyError):
            return False

    def open_windows(self) -> list[dict]:
        """Tutte le finestre fra cui si puo' passare; quelle di dialogo seguono la loro."""
        known, front = self._windows(), self.windows.owner(self.windows.front())
        found = []
        for window, pid in known:
            if self.windows.owner(window) != window:
                continue
            launcher = pid == self.launcher_pid
            if window not in self._icons:
                self._icons[window] = window_icon(
                    self.x11.cardinals("_NET_WM_ICON", window, MAX_ICON))
            name = self.x11.window_class(window).strip("\0").split("\0")[-1]
            title = "FEYORA" if launcher else self.x11.title(window)
            found.append({
                "window": window, "title": title or name or "?", "front": window == front,
                "app": "" if name.startswith("steam_app") else name, "launcher": launcher,
                "discord": self.discord_window.owns(window),
                "icon": self._icons[window], "preview": self._previews.get(window)})
        for cache in (self._icons, self._previews):
            for window in cache.keys() - dict(known).keys():
                del cache[window]
        return found

    def front_window(self) -> tuple[int, int]:
        """(finestra, pid) di quella davanti; 0 se non c'e'."""
        window, known = self.windows.front(), dict(self._windows())
        return window, known.get(window, 0)

    def in_front(self, window: int) -> bool:
        return self.windows.owner(self.windows.front()) == window

    def choosing_file(self) -> bool:
        """Vero se davanti c'e' una finestra per scegliere un file o una cartella."""
        front = self.windows.front()
        return bool(front) and self.x11.role(front) == "GtkFileChooserDialog"

    def launcher_in_front(self) -> bool:
        if not self.launcher_window:
            self._windows()   # e' li' che si riconosce la finestra di FEYORA
        return bool(self.launcher_window) and self.windows.front() == self.launcher_window

    def show_window(self, window: int) -> None:
        if not self.windows.show(window):
            raise OverlayError("window_gone")

    def show_launcher(self) -> None:
        self._windows()
        if not self.launcher_window or not self.windows.show(self.launcher_window):
            raise OverlayError("unavailable")

    def show_game(self) -> None:
        game = self.game()
        if not game or not self.windows.show(game["window"]):
            raise OverlayError("no_game")

    def watch(self) -> None:
        """Da chiamare ogni secondo: segue l'apertura e la chiusura delle finestre."""
        self._windows()
        self.windows.follow()
        if (self.remembered or self._applied_to
                or any(getattr(self, name) != value for name, value in IMAGE_DEFAULTS.items())):
            self._apply_remembered(self.game())

    def close_game(self) -> None:
        game = self.game()
        if not game:
            raise OverlayError("no_game")
        self._end(self._game_processes(game["pid"]), game["title"])

    def close_window(self, window: int) -> bool:
        """La chiude con le buone; falso se e' ancora li', magari per una domanda."""
        self._refuse_own(window)
        if not self.x11.ask_to_close(window):
            return False
        deadline = time.monotonic() + CLOSE_SECONDS
        while window in dict(self._windows()):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.1)
        self.windows.follow()
        return True

    def force_close(self, window: int) -> None:
        """Termina il programma della finestra, con tutto quello che ha avviato."""
        pid = self._refuse_own(window)
        targets = self._steam_processes(pid) if self._process_name(pid) in STEAM_PROCESSES else (
            self._game_processes(pid) if pid else [])
        if targets:
            self._end(targets, self.x11.title(window))
        else:       # processo sconosciuto: si puo' solo staccarlo dallo schermo
            self.x11.disconnect(window)
        self.windows.follow()

    def _refuse_own(self, window: int) -> int:
        """Il pid della finestra, se non e' quella di FEYORA."""
        pid = dict(self._windows()).get(window)
        if pid is None:
            raise OverlayError("window_gone")
        if pid in (self.launcher_pid, host.pid()):
            raise OverlayError("unavailable")
        return pid

    def _end(self, targets: list, title: str) -> None:
        if not targets:
            raise OverlayError("failed")
        logging.info("Chiusura richiesta dall'overlay: %s (%s processi)", title, len(targets))
        for process in targets:
            try:
                process.terminate()
            except psutil.Error:
                pass
        _gone, alive = psutil.wait_procs(targets, timeout=4)
        for process in alive:
            try:
                process.kill()
            except psutil.Error:
                pass
        self.windows.follow()

    @staticmethod
    def _steam_reaper(pid: int) -> psutil.Process | None:
        """Steam avvia ogni gioco sotto un proprio "reaper": contiene solo quel gioco."""
        return next((item for item in psutil.Process(pid).parents()
                     if "SteamLaunch" in item.cmdline()), None)

    def _steam_command(self, game: dict) -> list[str]:
        """Il comando con cui Steam ha avviato il gioco; vuoto se non e' stato Steam."""
        reaper = self._steam_reaper(game["pid"])
        return reaper.cmdline() if reaper else []

    def game_mods(self, game: dict) -> dict | None:
        try:
            return self.mods.state(self._steam_command(game))
        except psutil.Error:
            return None

    def open_mod_menu(self, name: str) -> None:
        """Porta davanti il gioco e preme il tasto che apre il menu della mod."""
        self.show_game()
        self.x11.fake_key(MENU_KEYS[name])

    def game_details(self, game: dict) -> dict:
        """Da quando e' aperto e la sua copertina, se Steam ne ha una."""
        try:
            started = psutil.Process(game["pid"]).create_time()
            command = " ".join(self._steam_command(game))
        except psutil.Error:
            return {"started": None, "picture": None}
        app = re.search(r"\bAppId=(\d+)", command)
        return {"started": started,
                "picture": self.pictures.get(self._steam_cover(app.group(1))) if app else None}

    @staticmethod
    def _steam_cover(app_id: str) -> str:
        for folder in map(os.path.expanduser, STEAM_FOLDERS):
            cache = os.path.join(folder, "appcache", "librarycache")
            # Una cartella per gioco nelle versioni recenti, un prefisso nelle vecchie.
            cover = next((path for name in ("library_capsule", "library_600x900",
                                            "library_header", "header")
                          for pattern in (f"{cache}/{app_id}/**/{name}.jpg",
                                          f"{cache}/{app_id}_{name}.jpg")
                          for path in glob.iglob(pattern, recursive=True)), "")
            if cover:
                return cover
        return ""

    def _protected(self) -> set[int]:
        me = psutil.Process()
        return {me.pid, self.launcher_pid, *(item.pid for item in me.parents())}

    def _steam_processes(self, pid: int) -> list[psutil.Process]:
        """Il client Steam intero, senza i giochi che ha avviato."""
        try:
            process = psutil.Process(pid)
            root = [item for item in (process, *process.parents())
                    if item.name().lower() in STEAM_PROCESSES][-1]
            tree = [root, *root.children(recursive=True)]
            games = {child.pid for item in tree if "SteamLaunch" in item.cmdline()
                     for child in (item, *item.children(recursive=True))}
        except (psutil.Error, IndexError):
            return []
        # Se e' stato Steam ad aprire FEYORA, terminarlo la chiuderebbe.
        protected = self._protected()
        if protected & {item.pid for item in tree}:
            return []
        return [item for item in tree if item.pid not in games]

    def _game_processes(self, pid: int) -> list[psutil.Process]:
        protected = self._protected()
        try:
            process, reaper = psutil.Process(pid), self._steam_reaper(pid)
            targets = (reaper.children(recursive=True) if reaper
                       else [process, *process.children(recursive=True)])
        except psutil.Error:
            return []
        safe = []
        for item in targets:
            try:
                if (item.pid not in protected and item.uids().real == os.getuid()
                        and item.name().lower() not in STEAM_PROCESSES):
                    safe.append(item)
            except psutil.Error:
                continue
        return safe

    # ------------------------------------------------------------ audio e musica
    def volume(self, node: str = DEFAULT_SINK) -> tuple[int, bool] | None:
        try:
            output = _run("wpctl", "get-volume", node)
        except OverlayError:
            return None
        match = re.search(r"Volume:\s*(\d+(?:\.\d+)?)", output)
        return (round(float(match.group(1)) * 100), "[MUTED]" in output) if match else None

    def microphone(self) -> tuple[int, bool] | None:
        return self.volume(DEFAULT_SOURCE)

    def change_volume(self, action: str, *nodes: str) -> None:
        for node in nodes or (DEFAULT_SINK,):
            _run("wpctl", *{"down": ("set-volume", node, "5%-"),
                            "up": ("set-volume", "-l", "1.0", node, "5%+"),
                            "mute": ("set-mute", node, "toggle")}[action])

    def toggle_microphone(self) -> None:
        self.change_volume("mute", DEFAULT_SOURCE)

    def audio_devices(self) -> dict:
        """Uscite, microfoni e applicazioni che stanno suonando."""
        found = {"outputs": [], "inputs": [], "apps": [], "in_call": False}
        try:
            objects = json.loads(_run("pw-dump"))
        except (OverlayError, ValueError):
            return found
        defaults, nodes = {}, []
        for item in objects:
            if (item.get("props") or {}).get("metadata.name") == "default":
                defaults.update((entry["key"], entry["value"].get("name"))
                                for entry in item.get("metadata") or []
                                if isinstance(entry.get("value"), dict))
            info = item.get("info") or {}
            properties = info.get("props") or {}
            if properties.get("media.class"):
                nodes.append((str(item["id"]), properties, info.get("params") or {}))
        for kind, group, key in (("Audio/Sink", "outputs", "default.audio.sink"),
                                 ("Audio/Source", "inputs", "default.audio.source")):
            devices = [(number, values) for number, values, _params in nodes
                       if values["media.class"] in (kind, f"{kind}/Virtual")]
            short = [values.get("node.nick") for _number, values in devices]
            for number, values in devices:
                nick, full = values.get("node.nick"), values.get("node.description")
                name = nick if nick and short.count(nick) == 1 else full or nick
                found[group].append({
                    "id": number, "name": str(name or values.get("node.name") or number),
                    "default": values.get("node.name") == defaults.get(key),
                    "form": str(values.get("device.form-factor") or values.get("node.name") or "")})
        found["apps"] = self._playing_apps(nodes)
        # Discord ascolta il microfono solo durante una chiamata.
        found["in_call"] = any(values["media.class"] == "Stream/Input/Audio"
                               and self._is_discord(values) for _number, values, _params in nodes)
        return found

    @staticmethod
    def _is_discord(values: dict) -> bool:
        return any(str(values.get(name) or "").lower().startswith(DISCORD_STREAMS) for name in
                   ("application.name", "application.process.binary", "node.name"))

    def discord_place(self) -> str | None:
        """"here", "desktop" oppure None se e' chiuso."""
        return discord_presence.place()

    def _ask_launcher(self, path: str, method: str = "GET", timeout: float = 1):
        address, _space, cookie = self._server.partition(" ")
        if not address:
            raise OSError("FEYORA non raggiungibile")
        with urllib.request.urlopen(urllib.request.Request(
                f"{address}/api/{path}", method=method, headers={"Cookie": cookie}),
                timeout=timeout) as answer:
            return json.load(answer)

    @classmethod
    def _playing_apps(cls, nodes: list) -> list[dict]:
        apps: dict[str, dict] = {}
        for number, values, params in nodes:
            volumes = (params.get("Props") or [{}])[0]
            if values["media.class"] != "Stream/Output/Audio" or not volumes.get("channelVolumes"):
                continue
            if values.get("media.name") == SOUND_STREAM:   # i suoni dell'overlay stesso
                continue
            name = "Discord" if cls._is_discord(values) else str(
                values.get("application.name") or values.get("media.name")
                or values.get("node.name") or number)
            app = apps.setdefault(name, {"name": name, "ids": [], "muted": True, "volume": 0})
            app["ids"].append(number)
            app["muted"] = app["muted"] and bool(volumes.get("mute"))
            # PipeWire salva il volume lineare, wpctl e i mixer mostrano la radice cubica.
            level = max(volumes["channelVolumes"]) ** (1 / 3)
            app["volume"] = max(app["volume"], round(level * 100))
        return sorted(apps.values(), key=lambda item: item["name"].lower())

    def set_default_device(self, number: str) -> None:
        _run("wpctl", "set-default", number)

    def controller_battery(self, root: str = "/sys/class/power_supply") -> int | None:
        for folder in glob.glob(f"{root}/*"):
            if glob.glob(f"{folder}/device/input/input*/js*"):
                return self._read_number(f"{folder}/capacity")
        return None

    def controller_batteries(self, root: str = "/sys/class/power_supply") -> dict[str, int]:
        """{controller: percentuale} di quelli che si stanno scaricando."""
        found = {}
        for folder in glob.glob(f"{root}/*"):
            if (not glob.glob(f"{folder}/device/input/input*/js*")
                    or self._read_word(f"{folder}/status") in ("Charging", "Full")):
                continue
            percent = self._read_number(f"{folder}/capacity")
            if percent is None:
                percent = BATTERY_LEVELS.get(self._read_word(f"{folder}/capacity_level"))
            if percent is not None:
                found[os.path.basename(folder)] = percent
        return found

    # ------------------------------------------------------------ prestazioni
    @staticmethod
    def _read_word(path: str) -> str:
        try:
            with open(path, encoding="ascii") as file:
                return file.read().strip()
        except (OSError, ValueError):
            return ""

    @staticmethod
    def _read_number(path: str) -> int | None:
        try:
            with open(path, encoding="ascii") as file:
                return int(file.read())
        except (OSError, ValueError):
            return None

    def _find_gpu(self) -> str | None:
        cards = [os.path.dirname(path) for path in
                 glob.glob("/sys/class/drm/card*/device/gpu_busy_percent")]
        return max(cards, default=None,
                   key=lambda card: self._read_number(f"{card}/mem_info_vram_total") or 0)

    def performance(self) -> dict:
        memory = psutil.virtual_memory()
        temperatures = psutil.sensors_temperatures()
        cpu = next((temperatures[name][0].current for name in ("k10temp", "zenpower", "coretemp")
                    if temperatures.get(name)), None)
        data = {"cpu": psutil.cpu_percent(None), "cpu_temp": cpu,
                "ram": (memory.total - memory.available, memory.total), "gpu": None,
                "gpu_temp": None, "vram": None}
        if self._gpu:
            data["gpu"] = self._read_number(f"{self._gpu}/gpu_busy_percent")
            sensor = next(iter(glob.glob(f"{self._gpu}/hwmon/hwmon*/temp1_input")), "")
            value = self._read_number(sensor)
            data["gpu_temp"] = value / 1000 if value is not None else None
            used, total = (self._read_number(f"{self._gpu}/mem_info_vram_{kind}")
                           for kind in ("used", "total"))
            data["vram"] = (used, total) if used is not None and total else None
        return data

    @property
    def osd_level(self) -> str:
        level = self.preferences.get("osd_level")
        return level if level in osd.LEVELS else "off"

    @property
    def osd_position(self) -> str:
        position = self.preferences.get("osd_position")
        return position if position in osd.POSITIONS else osd.POSITIONS[0]

    def next_osd(self, name: str) -> None:
        """name = "level" oppure "position"."""
        values = osd.LEVELS if name == "level" else osd.POSITIONS
        current = getattr(self, f"osd_{name}")
        self.preferences[f"osd_{name}"] = values[(values.index(current) + 1) % len(values)]
        self._save_preferences()

    def osd_sample(self) -> osd.Sample | None:
        """Dati del contatore, o None se e' spento. Da leggere circa due volte al secondo."""
        if self.osd_level == "off":
            if not self._counting:
                self._frames = None
            return None
        self._frames = self._frames or self._open_frames()
        fps, frametime = self._frames.read()
        return osd.Sample(
            self.osd_level, self.osd_position, fps, frametime, tuple(self._frames.history),
            osd.rows(self.performance()) if self.osd_level == "full" else (),
            self._frames.output)

    def count_frames(self, active: bool) -> collections.Counter:
        """Fotogrammi arrivati finora da ogni processo. La coda ha un solo lettore: questo."""
        self._counting = active
        if not active:
            return collections.Counter()
        self._frames = self._frames or self._open_frames()
        self._frames.read()
        return self._frames.drawn

    def power_profile(self) -> str | None:
        try:
            return _run("powerprofilesctl", "get").strip() or None
        except OverlayError:
            return None

    def next_power_profile(self) -> None:
        available = re.findall(r"^[* ]*([a-z-]+):$", _run("powerprofilesctl", "list"), re.M)
        order = [name for name in ("power-saver", "balanced", "performance") if name in available]
        current = self.power_profile()
        if len(order) < 2 or current not in order:
            raise OverlayError("unavailable")
        _run("powerprofilesctl", "set", order[(order.index(current) + 1) % len(order)])

    # ------------------------------------------------------------ schermo
    def screen(self) -> dict:
        """Per VRR e HDR: se lo schermo li prevede e se sono accesi."""
        return {name: {"ready": any(self.x11.cardinals(capable)),
                       "on": bool(self.preferences.get(name))}
                for name, (_request, capable) in SCREEN.items()}

    def _set_screen(self, name: str, enabled: bool) -> None:
        self.x11.set_cardinal(SCREEN[name][0], int(enabled))

    def toggle_screen(self, name: str) -> bool:
        """La scelta resta per le prossime volte."""
        enabled = not self.preferences.get(name)
        self._set_screen(name, enabled)
        self.preferences[name] = enabled
        self._save_preferences()
        return enabled

    # ------------------------------------------------------------ immagine
    def fps_limits(self) -> tuple[int, ...]:
        """Gamescope sa solo dividere la frequenza dello schermo: a 60 Hz un limite di 40 resta 60.
        Si offrono quindi i valori che mantiene davvero."""
        refresh = next(iter(self.x11.cardinals("GAMESCOPE_DISPLAY_REFRESH_RATE_FEEDBACK")), 0)
        if refresh < 24:
            return FPS_LIMITS
        return (0, *sorted({refresh // part for part in (1, 2, 3, 4, 6, 8) if refresh // part >= 24}))

    def next_fps_limit(self) -> None:
        self.set_fps_limit(next((value for value in self.fps_limits() if value > self.fps_limit), 0))

    def set_fps_limit(self, value: int) -> None:
        if value:       # ricordato con un altro schermo: arrotonda come farebbe Gamescope
            limits = self.fps_limits()
            value = next((limit for limit in limits if limit >= value), limits[-1])
        _run("gamescopectl", "debug_set_fps_limit", str(value))
        self.fps_limit = value

    def can_limit_fps(self) -> bool:
        return True

    def set_filter(self, name: str) -> None:
        self.x11.set_cardinal("GAMESCOPE_NEW_SCALING_FILTER", FILTERS[name])
        self.x11.set_cardinal("GAMESCOPE_SHARPNESS", SHARPNESS[self.sharpness])
        self.filter = name

    def next_sharpness(self) -> None:
        names = list(SHARPNESS)
        self.sharpness = names[(names.index(self.sharpness) + 1) % len(names)]
        self.x11.set_cardinal("GAMESCOPE_SHARPNESS", SHARPNESS[self.sharpness])

    def _load_remembered(self) -> dict:
        return {title: values for title, values in read_json(self.settings_path).items()
                if isinstance(values, dict) and values.get("filter") in FILTERS
                and values.get("sharpness") in SHARPNESS
                and type(values.get("fps_limit")) is int and 0 <= values["fps_limit"] <= 1000}

    def _image_settings(self) -> dict:
        return {name: getattr(self, name) for name in IMAGE_DEFAULTS}

    def _apply_image(self, values: dict) -> None:
        self.sharpness = values["sharpness"]
        self.set_filter(values["filter"])
        if values["fps_limit"] != self.fps_limit:
            self.set_fps_limit(values["fps_limit"])

    def _apply_remembered(self, game: dict | None) -> None:
        """Ogni gioco ha le proprie: quelle scelte in uno, ricordate o no, finiscono con lui."""
        title, before = game["title"] if game else "", self._applied_to
        self._without_game = 0 if game else self._without_game + 1
        if title in (before, "?"):
            return
        # Un gioco puo' cambiare finestra: cio' che non si ricorda non tornerebbe da solo.
        if not game and before not in self.remembered and self._without_game < 5:
            return
        try:
            self._applied_to = title
            if title in self.remembered:
                self._apply_image(self.remembered[title])
                self.remembered[title] = self._image_settings()
                logging.info("Impostazioni immagine ricordate applicate: %s", title)
            elif not game or before in self.remembered:
                self._apply_image(IMAGE_DEFAULTS)
        except OverlayError:
            logging.warning("Impostazioni immagine non applicate: %s", title or "predefinite")

    def is_remembered(self, title: str) -> bool:
        return self.remembered.get(title) == self._image_settings()

    def toggle_remember(self) -> bool:
        """Ricorda filtro, nitidezza e limite FPS del gioco aperto, o li dimentica."""
        game = self.game()
        if not game or game["title"] == "?":
            raise OverlayError("no_game")
        title, updated = game["title"], dict(self.remembered)
        remember = not self.is_remembered(title)
        if remember:
            updated[title] = self._image_settings()
        else:
            updated.pop(title, None)
        write_json(self.settings_path, updated)
        self.remembered = updated
        self._applied_to = title   # alla chiusura tornano i valori predefiniti
        return remember

    def screenshot(self) -> str:
        """Salva l'immagine del solo gioco: Gamescope esclude da sola il pannello."""
        folder = screenshots.folder()
        os.makedirs(folder, exist_ok=True)
        game = None if self.launcher_in_front() else self.game()
        name = re.sub(r"[^\w .-]+", "", game["title"] if game else "FEYORA").strip(" .") or "FEYORA"
        path = os.path.join(folder, f"{name[:80]}_{time.strftime('%Y-%m-%d_%H-%M-%S')}.png")
        self._capture(path)
        return path

    @staticmethod
    def _capture(path: str, seconds: float = 5) -> None:
        _run("gamescopectl", "screenshot", path)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:   # il file viene scritto in background
            time.sleep(0.03)
            try:
                with open(path, "rb") as file:
                    file.seek(-len(PNG_END), os.SEEK_END)
                    if file.read() == PNG_END:
                        return
            except OSError:   # non c'e' ancora, o e' appena cominciato
                continue
        raise OverlayError("failed")

    def blur(self, enabled: bool) -> None:
        """Sfoca in tempo reale cio' che si vede attraverso il pannello."""
        for name, value in BLUR.items():
            self.x11.set_cardinal(name, value)
        self.x11.set_cardinal("GAMESCOPE_BLUR_MODE", int(enabled))

    def take_preview(self) -> None:
        """Miniatura della finestra davanti, per la sezione Finestre."""
        try:
            window = self.windows.owner(self.windows.front())
            with tempfile.TemporaryDirectory(prefix="feyora-overlay-",
                                             dir=host.runtime_directory()) as folder:
                path = os.path.join(folder, "sfondo.png")
                self._capture(path, 1.5)   # intanto i comandi aspettano
                self._previews[window] = load_preview(path)
        except Exception as exc:   # e' solo decorazione: resta l'icona
            logging.info("Miniatura non disponibile: %s", type(exc).__name__)

    # ------------------------------------------------------------ spegnimento
    def power(self, action: str) -> None:
        """Spegne, riavvia o sospende il computer (non serve la password)."""
        action = {"power_off": "poweroff"}.get(action, action)
        if not game_mode.active():
            _run("systemctl", action, timeout=15)
            return
        try:
            game_mode.request(action)
        except game_mode.GameModeError as exc:
            raise OverlayError(str(exc)) from exc

    def reboot_gnome(self) -> None:
        """Riavvia e, solo questa volta, apre GNOME al posto di FEYORA."""
        try:
            game_mode.next_boot("gnome")
        except OSError as exc:
            raise OverlayError("failed") from exc
        try:
            self.power("reboot")
        except OverlayError:
            game_mode.next_boot("")
            raise

    # ------------------------------------------------------------ modalita' gioco
    @staticmethod
    def game_mode() -> str:
        """"active", "available" oppure vuoto se questo computer non puo' averla."""
        return "active" if game_mode.active() else "available" if game_mode.available() else ""

    @staticmethod
    def game_mode_installed() -> bool:
        try:
            return game_mode.installed()
        except game_mode.GameModeError:
            return False

    @staticmethod
    def boots() -> bool:
        """Vero se il computer si accende in FEYORA."""
        return game_mode.boots()

    def enter_game_mode(self) -> None:
        """Dopo, FEYORA si chiude e si riapre nella nuova sessione. Puo' chiedere la password."""
        try:
            self._ask_launcher("gamemode/enter", "POST",
                               game_mode.PASSWORD_SECONDS + game_mode.START_SECONDS)
        except urllib.error.HTTPError as exc:
            try:
                reason = json.load(exc).get("detail")
            except ValueError:
                reason = ""
            raise OverlayError(reason or "gamemode_failed") from exc
        except (OSError, ValueError) as exc:
            raise OverlayError("gamemode_failed") from exc

    def to_desktop(self) -> None:
        """Chiude la modalita' gioco, anche se il launcher non risponde piu'."""
        try:
            self._ask_launcher("gamemode/leave", "POST", 3)
        except (OSError, ValueError):
            try:
                game_mode.request("desktop")
            except game_mode.GameModeError as exc:
                raise OverlayError(str(exc)) from exc

    def eac_state(self) -> str | None:
        """Avvio per Easy Anti-Cheat: "active", "ready" oppure None se non e' configurato.

        Lo prepara eac-setup di CachyOS, che alla fine crea anche il collegamento nel menu.
        Non basta guardare il kernel: aperto da Limine o GRUB non supera i controlli di EAC.
        """
        try:
            return "active" if _run("sh", "-c", EAC_STATE).strip() == EAC_ENTRY else "ready"
        except OverlayError:
            return None

    def reboot_eac(self) -> None:
        """Riavvia una volta sola nella voce EAC, poi FEYORA si riapre. Aspetta la password."""
        reopen.prepare()
        try:
            command = ("pkexec", EAC_SETUP, "boot")
            result = (self.run_as_admin(command, EAC_PASSWORD_SECONDS) if self.run_as_admin else
                      host.run(command, capture_output=True, text=True,
                               timeout=EAC_PASSWORD_SECONDS, check=False))
        except (OSError, subprocess.TimeoutExpired) as exc:
            reopen.cancel()
            raise OverlayError("eac_cancelled") from exc
        if result.returncode:
            reopen.cancel()
            logging.warning("Riavvio EAC non riuscito (%s): %s", result.returncode,
                            result.stderr.strip()[:200])
            # 126 e 127: finestra chiusa, password sbagliata o nessuna finestra disponibile.
            raise OverlayError("eac_cancelled" if result.returncode in (126, 127)
                               else "eac_failed")

    def close(self) -> None:
        self.bluetooth.scan(False)
        self.blur(False)
        self.windows.restore()
