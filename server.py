import asyncio
import os
import re
import sys
import time
import json
import socket
import secrets
import shutil
import hashlib
import glob
import webbrowser
import subprocess
import urllib.parse
import tempfile
import threading
import zipfile
import io
import logging
from html.parser import HTMLParser
from typing import Optional, List, Dict, Any
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Body, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
import uvicorn
import requests
import psutil
import segno
import ipaddress

import artwork
import image_search
import installs
import desktop_apps
import game_mode
import helper_devices
import helper_firewall
import helper_page
import host
import paths
import download_progress
import emulator_setup
import emulators_linux
import scanner
import native_stores
import discord_presence
import keep_awake
import launch_options
import launch_state
import nexus_core
if sys.platform.startswith("linux"):
    import launchers
    import system_setup
else:
    launchers = system_setup = None
import playtime_tracker
import prism_local
import proton_tools
import rom_library
import screenshots
import session
import settings_backup
import epic_account
import epic_local
import sgdb
import steam_appinfo
import steam_local
import store
import themes
import translations
import xbox_library
import discord_social
from cache_manager import cache_manager, memory_manager

HOST = "127.0.0.1"
PORT = 8765

# Percorsi: risorse (sola lettura) e dati utente (scrivibili) sono separati, vedi paths.py
DATA_DIR = paths.DATA_DIR
COVERS_DIR = paths.COVERS_DIR
DATA_FILE = paths.DATA_FILE
STATIC_DIR = paths.STATIC_DIR
paths.ensure_dirs()

# Impostati da main.py all'avvio (porta scelta a runtime, token di sessione, file dialog nativo)
SESSION_TOKEN: Optional[str] = None
SESSION_COOKIE = "feyora_session"
file_dialog_hook = None
hud_controller = None
hud_overlay_visible = False
DATA_LOCK = threading.RLock()

DEFAULT_DATA = {
    "favorites": [],
    "hidden_games": [],
    "playtime": {},
    "last_played": {},
    "custom_covers": {},
    "cover_positions": {},
    "custom_backgrounds": {},
    "settings": {
        "sfx": True,
        "rumble": True,
        "hide_launcher": False,
        "platforms": {"steam": True, "epic": True, "nexus": True},
        "nick": "Giocatore 1",
        "avatar": 0,
        "theme": themes.DEFAULT_THEME,
        "accent": themes.DEFAULT_ACCENT,
        "lang": "it",
        "sort": "recent",
        "show_emu": True,
        "emulation": {
            "ps1": {"emulator": "duckstation", "games_dir": ""},
            "ps2": {"emulator": "pcsx2", "games_dir": ""},
            "psp": {"emulator": "ppsspp", "games_dir": ""},
            "gamecube": {"emulator": "dolphin", "games_dir": ""},
            "wii": {"emulator": "dolphin", "games_dir": ""},
            "ps3": {"emulator": "rpcs3", "games_dir": ""},
            "3ds": {"emulator": "azahar", "games_dir": ""},
            "wiiu": {"emulator": "cemu", "games_dir": ""},
            "switch": {"emulator": "eden", "games_dir": ""},
            "retroarch": {"emulator": "retroarch", "games_dir": "", "core": ""},
        },
        "ui_scale": 100,
        "tile_layout": "portrait",
        "reduce_motion": False,
        "show_backdrop": True,
        "backdrop_strength": 100,
        "widgets": {"spotify": True, "links": True, "telemetry": True},
        "glyphs": "xbox",
        "sfx_volume": 70,
        "sfx_style": "feyora",
        "hud_sfx": True,
        "rumble_strength": 100,
        "virtual_keyboard": True,
        "keep_awake": True,
        "update_check": True,
        "start_fullscreen": True,
        "hud_enabled": False,
        "hud_mode": "native",
        "hud_keyboard_shortcut": "ctrl_alt_f10",
        "hud_controller_combo": "start_select",
        "magpie_games": [],
        "discord_presence": False,
        "discord_autostart": False,
        "onboarding_version": "",
        "setup_step": "",
        "store_country": "IT",
        "store_enabled": {"steam": True, "epic": True, "xbox": True, "instant": True},
        "store_favorites": [],
        "sgdb_key": "",
        "itad_key": "",
        "steam_web_api_key": "",
        "steam_id": ""
    },

    "custom_games": [],
    "emu_dlc_games": [],
    "sgdb_cache": {},
}

def load_data() -> Dict[str, Any]:
    with DATA_LOCK:
        if not os.path.exists(DATA_FILE):
            save_data(DEFAULT_DATA)
            return json.loads(json.dumps(DEFAULT_DATA))
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k, v in DEFAULT_DATA.items():
                if k not in data:
                    data[k] = json.loads(json.dumps(v))
            moved = isinstance(data["settings"], dict) and themes.migrate(data["settings"])
            legacy_sgdb = data.get("sgdb_cache")
            if isinstance(legacy_sgdb, dict) and legacy_sgdb:
                for game_id, artwork in legacy_sgdb.items():
                    if not isinstance(artwork, dict) or not artwork.get("cover") or not artwork.get("background"):
                        continue
                    try:
                        ttl = max(0, 7 * 86400 - (time.time() - float(artwork.get("ts", 0))))
                    except (TypeError, ValueError):
                        ttl = 0
                    if ttl:
                        cache_manager.put("Metadata", f"sgdb-art:{game_id}", artwork, ttl=ttl)
            # Older versions kept this reconstructible metadata beside settings.
            data["sgdb_cache"] = {}
            if moved or isinstance(legacy_sgdb, dict) and legacy_sgdb:
                save_data(data)
            return data
        except Exception as e:
            print("Error loading launcher_data.json:", e)
            return json.loads(json.dumps(DEFAULT_DATA))

def save_data(data: Dict[str, Any]):
    with DATA_LOCK:
        tmp_path = None
        try:
            os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(DATA_FILE),
                                             prefix="launcher_data_", suffix=".tmp", delete=False) as f:
                tmp_path = f.name
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, DATA_FILE)
        except Exception as e:
            print("Error saving launcher_data.json:", e)
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

def _open_uri(uri, foreground=True):
    """Open a URI, optionally keeping the current foreground window active."""
    if sys.platform == "win32" and hasattr(os, "startfile"):
        import ctypes
        from ctypes import wintypes

        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                          wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        user32 = ctypes.windll.user32
        if foreground:
            user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
            user32.AllowSetForegroundWindow.restype = wintypes.BOOL
            user32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
        result = shell32.ShellExecuteW(None, "open", str(uri), None, None,
                                       5 if foreground else 4)  # SW_SHOW / SW_SHOWNOACTIVATE
        if int(result or 0) <= 32:
            raise OSError(f"ShellExecuteW non ha aperto l'URI (codice {int(result or 0)})")
    elif sys.platform.startswith("linux"):
        host.popen(["xdg-open", str(uri)], close_fds=True)
    else:
        if not webbrowser.open(uri, new=2, autoraise=foreground):
            raise OSError("Nessun browser ha accettato l'URI")

def _start_file(path):
    """Avvia un .exe/.lnk/.bat scelto dall'utente (ShellExecute: gestisce anche l'elevazione)."""
    cwd = os.path.dirname(path) or None
    if not hasattr(os, "startfile"):
        host.popen([path], cwd=cwd, shell=False)
        return
    try:
        os.startfile(path, cwd=cwd)
    except TypeError:
        os.startfile(path)


def _start_nexus_game(game):
    host.popen(_nexus_game_command(game), close_fds=True)


def _nexus_game_command(game):
    game_id = game.get("nexus_game_id")
    profile = scanner._nexus_profile_dir()
    if (
        game.get("source") != "Nexus"
        or not scanner._nexus_game_id(game_id)
        or game.get("id") != f"nexus_{game_id}"
        or game.get("nexus_profile") != str(profile)
    ):
        raise OSError("Installazione Nexus non valida o non più disponibile.")
    command = scanner.nexus_launch_command(profile, game_id)
    if not command:
        raise OSError("Nexus Launcher non trovato: reinstallalo o aprilo una volta.")
    return command


def _gamescope_layer_directory():
    candidates = [
        os.environ.get("FEYORA_GAMESCOPE_LAYER_DIR"),
        os.path.join(os.path.dirname(sys.executable), "gamescope-vulkan"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "build", "gamescope-vulkan"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(
                candidate, "libfeyora_gamescope_hud.so")) and os.path.isfile(
                    os.path.join(candidate, "libfeyora_gamescope_glx.so")) and os.path.isfile(
                        os.path.join(candidate, "VK_LAYER_FEYORA_gamescope_hud.json")):
            return candidate
    raise RuntimeError(
        "Renderer Gamescope FEYORA non trovato. Ricompila il layer o verifica "
        "FEYORA_GAMESCOPE_LAYER_DIR.")


def _gamescope_resolution_arguments():
    """Risoluzione del monitor principale (non dell'intero desktop) per Gamescope."""
    try:
        result = host.run(["xrandr", "--current"], capture_output=True,
                          text=True, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    monitors = re.findall(
        r"^\S+ connected (primary )?([1-9]\d*)x([1-9]\d*)\+", result.stdout, re.M)
    if not monitors:
        logging.warning("Risoluzione del monitor non rilevata: Gamescope usa il suo default.")
        return []
    _primary, width, height = next((item for item in monitors if item[0]), monitors[0])
    return ["-w", width, "-h", height]


def _gamescope_game_command(command, base_environment=None):
    # Dentro una sessione Gamescope l'overlay c'e' gia': niente Gamescope annidati.
    if session.gamescope():
        return command, None

    gamescope_executable = host.which("gamescope")
    if not gamescope_executable:
        raise RuntimeError("Gamescope non è installato o non è nel PATH.")
    layer_directory = _gamescope_layer_directory()

    layer_name = "VK_LAYER_FEYORA_gamescope_hud"

    def append_env_value(value, existing):
        entries = existing.split(os.pathsep)
        if value not in entries:
            entries.insert(0, value)
        return os.pathsep.join(entry for entry in entries if entry)

    add_layer_path = append_env_value(
        layer_directory, os.environ.get("VK_ADD_LAYER_PATH", ""))
    layers = os.environ.get("VK_INSTANCE_LAYERS", "").split(os.pathsep)
    if layer_name not in layers:
        layers.append(layer_name)
    instance_layers = os.pathsep.join(layer for layer in layers if layer)
    preload = append_env_value(
        os.path.join(layer_directory, "libfeyora_gamescope_glx.so"),
        os.environ.get("LD_PRELOAD", ""),
    )
    launch_env = dict(os.environ if base_environment is None else base_environment)
    launch_env["FEYORA_GAMESCOPE_SESSION"] = "1"
    state_path = os.environ.get("FEYORA_HUD_STATE_PATH")
    if not state_path:
        runtime_directory = host.runtime_directory()
        if not runtime_directory:
            raise RuntimeError("La sessione desktop Linux non espone XDG_RUNTIME_DIR.")
        state_path = os.path.join(runtime_directory, "feyora-vulkan-hud-state")
    launch_env["FEYORA_HUD_STATE_PATH"] = state_path
    launch_env["FEYORA_GAMESCOPE_HUD_LAYER"] = "1"

    child_env_command = [
        "env",
        # Gamescope rimuove WAYLAND_DISPLAY, ma i toolkit ripiegano su wayland-0
        # (il desktop) e la finestra uscirebbe da Gamescope. Vuota lo impedisce.
        "WAYLAND_DISPLAY=",
        f"VK_ADD_LAYER_PATH={add_layer_path}",
        f"VK_INSTANCE_LAYERS={instance_layers}",
        f"LD_PRELOAD={preload}",
    ]
    child_env_command.extend(command)
    backend = os.environ.get("FEYORA_GAMESCOPE_BACKEND", "wayland")
    return [
        gamescope_executable, "--backend", backend, "-f",
        *_gamescope_resolution_arguments(), "--",
        *child_env_command,
    ], launch_env


def _steam_is_running_outside_gamescope():
    if host.SANDBOXED:
        return any(item.name().lower() in ("steam", "steam.sh")
                   and host.has_environment(item.pid, "FEYORA_GAMESCOPE_SESSION=1") is False
                   for item in host.psutil.process_iter())
    proc_directory = "/proc"
    try:
        process_ids = os.listdir(proc_directory)
    except OSError:
        return False
    for process_id in process_ids:
        if not process_id.isdigit():
            continue
        process_directory = os.path.join(proc_directory, process_id)
        try:
            with open(os.path.join(process_directory, "comm"), encoding="utf-8") as file:
                process_name = file.read().strip().lower()
            if process_name not in ("steam", "steam.sh"):
                continue
            with open(os.path.join(process_directory, "environ"), "rb") as file:
                environment = file.read().split(b"\0")
        except OSError:
            continue
        if b"FEYORA_GAMESCOPE_SESSION=1" not in environment:
            return True
    return False


def _start_game_process(command, *, hud_enabled=False, cwd=None,
                        steam_launch=False, uri_launch=False, environment=None):
    hud_warning = None
    if sys.platform.startswith("linux") and hud_enabled and not session.legacy():
        command, session_environment = _gamescope_game_command(command, environment)
        environment = session_environment or environment
        if steam_launch and _steam_is_running_outside_gamescope():
            hud_warning = (
                "Steam è già aperto fuori da Gamescope: il gioco parte comunque, "
                "ma l’overlay FEYORA potrebbe non essere visibile."
            )
        elif uri_launch:
            hud_warning = (
                "Il launcher potrebbe inoltrare la richiesta a un processo già "
                "aperto fuori da Gamescope; l’overlay FEYORA non è garantito."
            )
        logging.info("Avvio gioco tramite Gamescope per il renderer HUD FEYORA.")
    if (sys.platform.startswith("linux") and hud_enabled and session.legacy()
            and not (steam_launch or uri_launch)):
        import legacy_frame     # solo Linux: su Windows non si puo' nemmeno caricare
        environment = legacy_frame.preload(environment)     # l'HUD nei giochi OpenGL
    process_options = {"close_fds": True}
    if cwd is not None:
        process_options["cwd"] = cwd
    if environment is not None:
        process_options["env"] = environment
    host.popen(command, **process_options)
    return hud_warning


def _add_playtime(game_id, seconds):
    with DATA_LOCK:
        data = load_data()
        playtime = data.setdefault("playtime", {})
        playtime[game_id] = round(float(playtime.get(game_id) or 0) + seconds / 3600, 4)
        save_data(data)


def _pretty_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"\s*-\s*(Collegamento|Shortcut)$", "", stem, flags=re.I)
    if " " not in stem:
        stem = stem.replace("_", " ").replace("-", " ")
    return stem.strip() or "App"

# In-memory cache of scanned games
cached_games: List[Dict[str, Any]] = []

_library_lock = threading.Lock()
_library_stamp = None       # file dei client all'ultima lettura
_library_revision = 0       # cresce quando un gioco si aggiunge o sparisce


def _library_contents():
    return {(game["id"], game["name"], *sorted(
        (item["id"], item["name"], item["version"], item["loader"])
        for item in game.get("instances", ()))) for game in cached_games}


def _library_changes():
    """Rilegge i giochi solo se i client hanno toccato i loro file; ritorna la revisione."""
    global _library_revision
    with _library_lock:
        if cached_games and scanner.install_stamp() != _library_stamp:
            before = _library_contents()
            refresh_games_cache()
            if before != _library_contents():
                _library_revision += 1
        return _library_revision


def refresh_games_cache():
    global cached_games, _library_stamp
    _library_stamp = scanner.install_stamp()    # prima: cio' che cambia intanto si rilegge dopo
    scanned = scanner.scan_all_games()
    _apply_nexus_art(scanned)
    _apply_steam_art(scanned, download=False)
    cached_games = scanned
    return cached_games


def _steam_folder():
    return scanner.get_steam_libraries()[0]


def _apply_steam_art(games, download):
    """I giochi Steam recenti hanno copertine a un indirizzo che va chiesto al catalogo."""
    games = [game for game in games if game.get("category") == "steam" and game.get("appid")]
    found = steam_local.details([game["appid"] for game in games], download) if games else {}
    for game in games:
        art = found.get(str(game["appid"])) or {}
        game["poster_url"] = art.get("cover") or game["poster_url"]
        game["banner_url"] = art.get("background") or game["banner_url"]


def _apply_nexus_art(games):
    """Mette le immagini gia' in cache e ritorna gli ID prodotto ancora da cercare."""
    missing = set()
    for game in games:
        products = game.get("nexus_products") or []
        found = [cache_manager.get("Metadata", f"nexus-art:{product}") for product in products]
        missing.update(product for product, art in zip(products, found) if art is None)
        game_art = [art for art in found if art]
        for field, name in (("poster_url", "cover"), ("banner_url", "background")):
            if not game.get(field):
                game[field] = next((art[name] for art in game_art if art.get(name)), None)
    return sorted(missing)

discord_activity = discord_presence.Presence(playtime_tracker.playing)


def _follow_play():
    """Un gioco e' partito o finito."""
    discord_activity.wake()
    keep_awake.update(playtime_tracker.playing() is not None
                      and _settings_with_defaults(load_data()).get("keep_awake") is not False)


playtime_tracker.on_change = _follow_play


def _discord_inside():
    """Dentro Gamescope Discord si apre in FEYORA, dove l'overlay lo mostra e lo comanda."""
    return sys.platform.startswith("linux") and bool(
        hud_controller) and hud_controller.has_overlay()


def _wait_for_overlay(seconds=20):
    deadline = time.monotonic() + seconds      # l'overlay parte poco dopo il server
    while not _discord_inside() and time.monotonic() < deadline:
        time.sleep(0.5)


def _start_discord():
    settings = _settings_with_defaults(load_data())
    discord_activity.configure(settings.get("discord_presence"))
    if settings.get("discord_autostart"):
        try:
            if session.has_overlay() and settings.get("hud_enabled"):
                _wait_for_overlay()
            if not discord_presence.running():
                (discord_presence.open_here if _discord_inside()
                 else discord_presence.open_client)(minimized=True)
        except (OSError, subprocess.SubprocessError):
            logging.exception("Discord non avviato insieme a FEYORA")


@asynccontextmanager
async def lifespan(app: FastAPI):
    refresh_games_cache()
    memory_manager.start()
    threading.Thread(target=_start_discord, name="FeyoraDiscordStart", daemon=True).start()
    nexus_core.start()
    threading.Thread(target=_helper_resume, name="FeyoraHelper", daemon=True).start()
    print(f"Startup complete: {len(cached_games)} games detected.")
    try:
        yield
    finally:
        discord_activity.stop()
        memory_manager.stop()

app = FastAPI(title="FEYORA Launcher", version="2.5.0", lifespan=lifespan)


@app.middleware("http")
async def track_download(request: Request, call_next):
    tracked = {"/api/emu/install", "/api/emu/update", "/api/system/update-components",
               "/api/system/update-start", "/api/proton/install", "/api/launcher/install",
               "/api/setup/install"}
    key = request.headers.get("X-Feyora-Download", "")
    if request.method != "POST" or request.url.path not in tracked or not re.fullmatch(r"[a-zA-Z0-9-]{16,64}", key):
        return await call_next(request)
    if not download_progress.begin(key):
        return JSONResponse({"detail": "Operazione già presente o troppi download recenti."}, status_code=409)
    token = download_progress.current.set(key)
    try:
        response = await call_next(request)
        download_progress.report("complete" if response.status_code < 400 else "error")
        return response
    except BaseException:
        download_progress.report("error")
        raise
    finally:
        download_progress.current.reset(token)


@app.get("/api/downloads/{key}")
async def download_status(key: str):
    state = download_progress.snapshot(key)
    if state is None:
        raise HTTPException(status_code=404, detail="Operazione non ancora disponibile")
    return state


_IMAGE_PRESETS = {
    "cover": ("Covers", (600, 800)),
    "background": ("Backgrounds", (2880, 1620)),
    "thumbnail": ("Thumbnails", (420, 280)),
    "store": ("Store", (520, 340)),
    "screenshot": ("Thumbnails", (640, 640)),
}
_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp"}
_IMAGE_PROCESSING = threading.BoundedSemaphore(2)
_IMAGE_VERSION = 3    # cambia quando cambia il modo di prepararle: quelle vecchie non si riusano


def _image_box(width: int, height: int) -> tuple[int, int] | None:
    """Misura da riempire, a passi di 16 pixel per non tenere troppe copie quasi uguali."""
    if width <= 0 or height <= 0:
        return None
    return tuple(min(3840, max(64, -(-value // 16) * 16)) for value in (width, height))


def _image_sources(url: str) -> list[str]:
    """La stessa immagine in alta definizione, se il sito la offre, poi quella indicata.

    Il file di Steam chiamato "600x900" in realta' e' 300x450: quello vero ha "_2x" nel nome.
    """
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    better = parsed.path
    if host.endswith((".steamstatic.com", ".akamaihd.net")):
        better = re.sub(r"/(library_600x900|library_hero)\.jpg$", r"/\1_2x.jpg", better)
    elif host == "images.igdb.com":
        better = re.sub(r"/t_(?:thumb|cover_small|cover_big)(?:_2x)?/", "/t_1080p/", better)
    return [url] if better == parsed.path else [parsed._replace(path=better).geturl(), url]


def _validate_public_image_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URL immagine non valida")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)}
        if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise ValueError("Host immagine non pubblico")
    except socket.gaierror as exc:
        raise ValueError("Host immagine non raggiungibile") from exc
    return url


def _resize_image(source: bytes | str, bounds: tuple[int, int],
                  box: tuple[int, int] | None = None) -> tuple[bytes, str]:
    """Riduce entro `bounds`; con `box` alla misura che lo riempie, cosi' il browser non ricampiona."""
    import warnings
    from PIL import Image, ImageOps

    source_stream = open(source, "rb") if isinstance(source, str) else io.BytesIO(source)
    try:
        with _IMAGE_PROCESSING, warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            Image.MAX_IMAGE_PIXELS = 36_000_000       # uno sfondo 8K
            with Image.open(source_stream) as image:
                image.seek(0)
                image = ImageOps.exif_transpose(image)
                alpha = "A" in image.getbands() or "transparency" in image.info
                image = image.convert("RGBA" if alpha else "RGB")
                if box:
                    scale = max(box[0] / image.width, box[1] / image.height)
                    bounds = tuple(max(1, round(side * min(1, scale))) for side in image.size)
                image.thumbnail(bounds, Image.Resampling.LANCZOS)
                output = io.BytesIO()
                image.save(output, format="WEBP", quality=96, method=4)
                return output.getvalue(), "webp"
    finally:
        source_stream.close()


def _fetch_cached_image(url: str, bounds: tuple[int, int],
                        box: tuple[int, int] | None = None) -> tuple[bytes, str]:
    *better, url = _image_sources(url)
    for candidate in better:
        try:
            return _fetch_image(candidate, bounds, box)
        except requests.HTTPError:    # quella grande non c'e': va bene la solita
            pass
    return _fetch_image(url, bounds, box)


def _image_size(url: str) -> list[int] | None:
    """[larghezza, altezza] della versione migliore, leggendone solo l'inizio."""
    from PIL import Image, ImageFile

    if url.startswith("/covers/"):
        try:
            with Image.open(os.path.join(COVERS_DIR, os.path.basename(url))) as image:
                return list(image.size)
        except (OSError, ValueError):
            return None
    size = cache_manager.get("Metadata", f"image-size:{url}")
    for candidate in () if size else _image_sources(url):
        parser = ImageFile.Parser()

        def known(block):
            parser.feed(block)
            return parser.image is not None

        try:
            _download_image(candidate, known)
        except (requests.RequestException, ValueError, OSError):
            continue
        if parser.image:
            size = list(parser.image.size)
            cache_manager.put("Metadata", f"image-size:{url}", size, ttl=30 * 86400)
            break
    return size


def _fetch_image(url: str, bounds: tuple[int, int],
                 box: tuple[int, int] | None = None) -> tuple[bytes, str]:
    source = _download_image(url)
    try:
        return _resize_image(source, bounds, box)
    except Exception as exc:
        raise ValueError("Immagine corrotta o non decodificabile") from exc


def _download_image(url: str, enough=None) -> bytes:
    """Il file, solo da indirizzi pubblici. enough(blocco): True quando il resto non serve."""
    current = url
    source = bytearray()
    for _ in range(6):
        _validate_public_image_url(current)
        with requests.get(current, headers={"User-Agent": "FEYORA-Launcher/1.0", "Accept": "image/avif,image/webp,image/*"},
                          timeout=(4, 10), allow_redirects=False, stream=True) as response:
            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")
                if not location:
                    raise ValueError("Reindirizzamento immagine non valido")
                current = urllib.parse.urljoin(current, location)
                continue
            response.raise_for_status()
            mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if mime not in _IMAGE_MIMES:
                raise ValueError("La sorgente non restituisce un'immagine supportata")
            declared_size = int(response.headers.get("Content-Length") or 0)
            if declared_size > 20 * 1024 * 1024:
                raise ValueError("Immagine troppo grande")
            for block in response.iter_content(64 * 1024):
                source.extend(block)
                if len(source) > 20 * 1024 * 1024:
                    raise ValueError("Immagine troppo grande")
                if enough and enough(block):
                    break
            return bytes(source)
    raise ValueError("Troppi reindirizzamenti immagine")


@app.get("/api/cache/image")
def cached_image(url: str = Query(..., max_length=4096), preset: str = Query("cover"),
                 w: int = Query(0), h: int = Query(0)):
    preset = preset if preset in _IMAGE_PRESETS else "cover"
    category, bounds = _IMAGE_PRESETS[preset]
    box = _image_box(w, h)
    try:
        path, extension = cache_manager.get_file_or_load(
            category, (_IMAGE_VERSION, preset, box, url), None,
            lambda: _fetch_cached_image(url, bounds, box))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Impossibile caricare questa immagine") from exc
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/cache/user-image")
def cached_user_image(filename: str = Query(..., max_length=255), preset: str = Query("cover"),
                      w: int = Query(0), h: int = Query(0)):
    preset = preset if preset in _IMAGE_PRESETS else "cover"
    if not filename or os.path.basename(filename) != filename:
        raise HTTPException(status_code=400, detail="Nome immagine non valido")
    source = os.path.realpath(os.path.join(COVERS_DIR, filename))
    if os.path.commonpath((os.path.realpath(COVERS_DIR), source)) != os.path.realpath(COVERS_DIR) or not os.path.isfile(source):
        raise HTTPException(status_code=404, detail="Immagine non trovata")
    category, bounds = _IMAGE_PRESETS[preset]
    box = _image_box(w, h)
    stat = os.stat(source)
    try:
        path, _ = cache_manager.get_file_or_load(
            category, ("user-file", _IMAGE_VERSION, filename, stat.st_mtime_ns, stat.st_size, preset, box), None,
            lambda: _resize_image(source, bounds, box))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Impossibile elaborare questa immagine") from exc
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})

@app.middleware("http")
async def local_guard(request: Request, call_next):
    """Accetta solo richieste dalla finestra dell'app.

    - Host consentiti: solo loopback (blocca il DNS rebinding)
    - Origin, se presente, deve essere questo stesso server (niente CORS aperto)
    - /api/* richiede il cookie di sessione, impostato solo quando la pagina viene
      aperta con il token segreto generato da main.py
    """
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    if host not in ("127.0.0.1", "localhost"):
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)

    origin = request.headers.get("origin")
    if origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
        return JSONResponse({"detail": "Forbidden origin"}, status_code=403)

    if SESSION_TOKEN and request.url.path.startswith("/api/"):
        cookie = request.cookies.get(SESSION_COOKIE, "")
        if not secrets.compare_digest(cookie.encode("utf-8"), SESSION_TOKEN.encode("utf-8")):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)

    return await call_next(request)


def _say(message):
    """Un messaggio per chi gioca, nella lingua scelta in FEYORA. Nel codice sta in italiano."""
    return translations.error(message, translations.language(
        _settings_with_defaults(load_data()).get("lang") or "it"))


@app.exception_handler(HTTPException)
def translated_error(_request: Request, exc: HTTPException):
    return JSONResponse({"detail": _say(exc.detail)}, status_code=exc.status_code, headers=exc.headers)


@app.get("/api/games")
def get_games():
    global cached_games
    if not cached_games:
        refresh_games_cache()
    data = load_data()
    favs = set(data.get("favorites", []))
    playtimes = data.get("playtime", {})
    last_played = data.get("last_played", {})
    custom = data.get("custom_games", [])
    hidden = set(data.get("hidden_games", []))
    custom_covers = data.get("custom_covers", {})
    cover_positions = data.get("cover_positions", {})
    custom_backgrounds = data.get("custom_backgrounds", {})
    
    all_games = []
    # Merge scanned games
    for g in cached_games:
        item = dict(g)
        item["is_fav"] = item["id"] in favs
        # Lo store conta anche le partite avviate senza FEYORA: vale il numero piu' alto.
        item["hours"] = max(playtimes.get(item["id"], 0), item.pop("store_hours", 0))
        if item["id"] in last_played:
            # "ultimo aperto": vale il piu' recente tra avvii da FEYORA e dati di Steam
            item["last_played"] = max(float(item.get("last_played") or 0), float(last_played[item["id"]] or 0))
        # Override with custom cover if set
        if item["id"] in custom_covers and custom_covers[item["id"]]:
            item["poster_url"] = custom_covers[item["id"]]
            item["is_custom_cover"] = True
        else:
            item["is_custom_cover"] = False
        item["cover_position"] = cover_positions.get(item["id"], {"x": 50, "y": 50})
        if item["id"] in custom_backgrounds and custom_backgrounds[item["id"]]:
            item["banner_url"] = custom_backgrounds[item["id"]]
            item["is_custom_background"] = True
        else:
            item["is_custom_background"] = False
        all_games.append(item)
        
    # Merge custom games
    for cg in custom:
        item = dict(cg)
        item["is_fav"] = item["id"] in favs
        item["hours"] = playtimes.get(item["id"], 0)
        item["last_played"] = last_played.get(item["id"], 0)
        if item["id"] in custom_covers and custom_covers[item["id"]]:
            item["poster_url"] = custom_covers[item["id"]]
            item["is_custom_cover"] = True
        else:
            item["is_custom_cover"] = False
        item["cover_position"] = cover_positions.get(item["id"], {"x": 50, "y": 50})
        if item["id"] in custom_backgrounds and custom_backgrounds[item["id"]]:
            item["banner_url"] = custom_backgrounds[item["id"]]
            item["is_custom_background"] = True
        else:
            item["is_custom_background"] = False
        all_games.append(item)
        
    sgdb_cache = data.get("sgdb_cache", {})
    for item in all_games:
        item["is_hidden"] = item["id"] in hidden
        if not item.get("added_at"):
            try:
                item["added_at"] = int(os.path.getmtime(item["install_path"])) if item.get("install_path") else 0
            except OSError:
                item["added_at"] = 0
        c = sgdb_cache.get(item["id"])
        if c is not None:
            # Le versioni precedenti salvavano poster/hero. Non segnare quei
            # record come completati: devono essere richiesti nel nuovo formato.
            item["sgdb_done"] = bool(c.get("cover") or c.get("background"))
            if c.get("background"):
                if not item.get("is_custom_background"):
                    item["banner_url"] = c["background"]
            if c.get("cover") and not item.get("is_custom_cover"):
                item["poster_url"] = c["cover"]

    return {
        "games": all_games,
        "total": len(all_games),
        "sgdb_enabled": bool((data.get("settings") or {}).get("sgdb_key"))
    }

@app.get("/api/games/revision")
def games_revision():
    return {"revision": _library_changes()}


@app.post("/api/rescan")
def rescan_games():
    refresh_games_cache()
    return get_games()

def _settings_with_defaults(data):
    st = json.loads(json.dumps(DEFAULT_DATA["settings"]))
    stored = data.get("settings") or {}
    for k, v in stored.items():
        if isinstance(v, dict) and isinstance(st.get(k), dict):
            st[k].update(v)
        else:
            st[k] = v
    return st


@app.get("/api/settings")
def get_settings():
    data = load_data()
    st = _settings_with_defaults(data)
    if sys.platform.startswith("linux"):
        st["hud_controller_combo"] = "guide"
    st["sgdb_enabled"] = bool(st.pop("sgdb_key", ""))
    st["itad_enabled"] = bool(st.pop("itad_key", ""))
    st.update(_store_libraries(st))
    return st

@app.get("/api/hud/visibility")
def get_hud_visibility():
    return {"visible": bool(hud_overlay_visible)}

@app.post("/api/hud/visibility")
def set_hud_visibility(payload: Dict[str, Any] = Body(...)):
    global hud_overlay_visible
    hud_overlay_visible = bool(payload.get("visible", False))
    return {"visible": hud_overlay_visible}

def _wpctl(*arguments):
    try:
        result = host.run(["wpctl", *arguments], capture_output=True, text=True,
                          timeout=3, check=False, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(status_code=503, detail="Controlli audio non disponibili: serve wpctl.") from exc
    if result.returncode:
        raise HTTPException(status_code=503, detail="Comando audio non riuscito.")
    return result.stdout


@app.get("/api/audio/volume")
def get_system_volume():
    output = _wpctl("get-volume", "@DEFAULT_AUDIO_SINK@")
    match = re.search(r"Volume:\s*(\d+(?:\.\d+)?)", output)
    if not match:
        raise HTTPException(status_code=503, detail="Volume di sistema non leggibile.")
    return {"volume": round(float(match.group(1)) * 100), "muted": "[MUTED]" in output}


@app.post("/api/audio/volume")
def change_system_volume(payload: Dict[str, Any] = Body(...)):
    commands = {
        "down": ("set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"),
        "up": ("set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"),
        "mute": ("set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"),
    }
    command = commands.get(str(payload.get("action")))
    if not command:
        raise HTTPException(status_code=400, detail="Azione audio non valida.")
    _wpctl(*command)
    return get_system_volume()


@app.post("/api/settings")
def update_settings(payload: Dict[str, Any] = Body(...)):
    data = load_data()
    cur_settings = data.setdefault("settings", {})
    if "hud_mode" in payload and payload["hud_mode"] not in ("native", "xbox"):
        raise HTTPException(status_code=400, detail="Modalità HUD non valida")
    if "hud_enabled" in payload or "hud_mode" in payload:
        enabled = bool(payload.get("hud_enabled", cur_settings.get("hud_enabled", False)))
        mode = payload.get("hud_mode", cur_settings.get("hud_mode", "native"))
        if hud_controller is None:
            if enabled:
                raise HTTPException(status_code=503, detail="HUD non disponibile in questa sessione")
        else:
            try:
                hud_controller.set_enabled(enabled or game_mode.active(), mode)
            except Exception as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
    elif any(key in payload for key in ("hud_keyboard_shortcut", "hud_controller_combo")) and hud_controller:
        try:
            hud_controller.configure({key: payload[key] for key in
                                      ("hud_keyboard_shortcut", "hud_controller_combo") if key in payload})
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
    # la chiave SteamGridDB si cambia solo da /api/sgdb/key
    for k, v in payload.items():
        if k in ("sgdb_key", "sgdb_enabled", "itad_key", "itad_enabled", "steam_web_api_key", "steam_library_enabled", "epic_library_enabled", "xbox_library_enabled", "nexus_available"):
            continue            # le chiavi si cambiano solo dagli endpoint dedicati
        if isinstance(v, dict) and isinstance(cur_settings.get(k), dict):
            cur_settings[k].update(v)
        else:
            cur_settings[k] = v
    save_data(data)
    if "lang" in payload and hud_controller:
        hud_controller.language = translations.language(payload["lang"])    # per il prossimo avvio
        _tell_overlay(f"language {hud_controller.language}")
    if "discord_presence" in payload:
        discord_activity.configure(cur_settings["discord_presence"])
    if "keep_awake" in payload:
        _follow_play()
    out = _settings_with_defaults(data)
    if sys.platform.startswith("linux"):
        out["hud_controller_combo"] = "guide"
    out["sgdb_enabled"] = bool(out.pop("sgdb_key", ""))
    out["itad_enabled"] = bool(out.pop("itad_key", ""))
    out.update(_store_libraries(out))
    return {"status": "ok", "settings": out}


# ==================== EMULATORI ====================
DUCKSTATION_RELEASE_API = "https://api.github.com/repos/stenzek/duckstation/releases/latest"
DUCKSTATION_MAX_ARCHIVE = 300 * 1024 * 1024
DUCKSTATION_MAX_EXPANDED = 1500 * 1024 * 1024
EMU_MAX_ARCHIVE = 1500 * 1024 * 1024
EMU_MAX_EXPANDED = 5 * 1024 * 1024 * 1024
_emu_install_lock = threading.Lock()
# Pacchetti, percorsi e opzioni di avvio per Linux stanno in emulators_linux.py.
LINUX_EMULATORS = sys.platform.startswith("linux")
EMU_GITHUB_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "FEYORA-Launcher"}

# Asset names are matched only against each project's official release feed.
EMU_GITHUB_PACKAGES = {
    "pcsx2": ("PCSX2/pcsx2", re.compile(r"pcsx2-v.*windows-x64-Qt\.7z$", re.I)),
    "ppsspp": ("hrydgard/ppsspp", re.compile(r"PPSSPP-v.*Windows-x64\.zip$", re.I)),
    "rpcs3": ("RPCS3/rpcs3-binaries-win", re.compile(r"rpcs3.*(?:win64|windows).*\.(?:7z|zip)$", re.I)),
    "azahar": ("azahar-emu/azahar", re.compile(r"azahar.*windows-msvc.*\.zip$", re.I)),
    "cemu": ("cemu-project/Cemu", re.compile(r"cemu-.*windows-x64\.zip$", re.I)),
}
EMU_PACKAGE_HOSTS = {
    "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
    "dl.dolphin-emu.org", "buildbot.libretro.com", "git.eden-emu.dev", "stable.eden-emu.dev",
}

EMU_PLATFORMS = {
    "ps1": {"name": "PlayStation 1", "emulator": "duckstation", "label": "PS1",
            "extensions": {".cue", ".chd", ".iso", ".pbp", ".m3u"}},
    "ps2": {"name": "PlayStation 2", "emulator": "pcsx2", "label": "PS2",
            "extensions": {".iso", ".cso", ".chd", ".zso", ".bin", ".mdf"}},
    "psp": {"name": "PlayStation Portable", "emulator": "ppsspp", "label": "PSP",
            "extensions": {".iso", ".cso", ".pbp"}},
    "gamecube": {"name": "Nintendo GameCube", "emulator": "dolphin", "label": "GameCube",
                  "extensions": {".iso", ".gcm", ".gcz", ".rvz", ".wia", ".wbfs"}},
    "wii": {"name": "Nintendo Wii", "emulator": "dolphin", "label": "Wii",
            "extensions": {".iso", ".gcm", ".gcz", ".rvz", ".wia", ".wbfs"}},
    "ps3": {"name": "PlayStation 3", "emulator": "rpcs3", "label": "PS3",
            "extensions": {".iso", ".pkg", ".elf", ".self"}},
    "3ds": {"name": "Nintendo 3DS", "emulator": "azahar", "label": "3DS",
            "extensions": {".3ds", ".cci", ".cxi", ".3dsx"}},
    "wiiu": {"name": "Nintendo Wii U", "emulator": "cemu", "label": "Wii U",
             "extensions": {".wud", ".wux", ".wua", ".rpx", ".wuhb"}},
    "switch": {"name": "Nintendo Switch", "emulator": "eden", "label": "Switch",
                "extensions": {".nsp", ".xci", ".nro", ".nso"}},
    "retroarch": {"name": "Altre console · RetroArch", "emulator": "retroarch", "label": "RetroArch",
                  "extensions": set()},
}
EMU_EXECUTABLES = {
    "pcsx2": ("PCSX2", "pcsx2-qt.exe"),
    "ppsspp": ("PPSSPP", "PPSSPPWindows64.exe"),
    "dolphin": ("Dolphin", "Dolphin.exe"),
    "rpcs3": ("RPCS3", "rpcs3.exe"),
    "azahar": ("Azahar", "azahar.exe"),
    "cemu": ("Cemu", "Cemu.exe"),
    "eden": ("Eden", "eden.exe"),
    "retroarch": ("RetroArch", "retroarch.exe"),
}

EMU_MANUAL_SETUP = {
    "ps1": "BIOS richiesto e prima configurazione nell’emulatore",
    "ps2": "BIOS richiesto e procedura iniziale",
    "ps3": "Firmware da installare in RPCS3",
    "3ds": "File di sistema richiesti solo da alcuni contenuti",
    "wiiu": "Chiavi richieste solo per alcuni formati",
    "switch": "Prima configurazione nell’emulatore; FEYORA non fornisce file di sistema o giochi",
    "retroarch": "Configurazione dipendente dal core scelto",
}

EMU_HELPER_FILES = {
    "duckstation_bios": {"label": "BIOS PlayStation 1 · DuckStation", "folder": "DuckStation/bios", "ext": {".bin"}, "limit": 16 * 1024 * 1024, "filename": None},
    "pcsx2_bios": {"label": "BIOS PlayStation 2 · PCSX2", "folder": "PCSX2/bios", "ext": {".bin"}, "limit": 32 * 1024 * 1024, "filename": None},
    "rpcs3_firmware": {"label": "Firmware PlayStation 3 · RPCS3", "folder": "RPCS3/firmware", "ext": {".pup"}, "limit": 512 * 1024 * 1024, "filename": "PS3UPDAT.PUP"},
    "cemu_keys": {"label": "keys.txt · Cemu", "folder": "Cemu", "ext": {".txt"}, "limit": 2 * 1024 * 1024, "filename": "keys.txt"},
    "retroarch_bios": {"label": "BIOS RetroArch", "folder": "RetroArch/system", "ext": {".bin", ".rom", ".dat", ".zip"}, "limit": 128 * 1024 * 1024, "filename": None},
    "dolphin_nand": {"label": "NAND Wii · Dolphin", "folder": "Dolphin/nand", "ext": {".bin"}, "limit": 640 * 1024 * 1024, "filename": "nand.bin"},
}


def _emulator_system_dir(emulator: str, target: str):
    """Folder where an installed emulator looks for user-supplied system files."""
    if LINUX_EMULATORS:
        installed = emulators_linux.find(emulator, paths.EMULATORS_DIR)
        return emulators_linux.system_directory(emulator, installed) if installed else None
    _install_dir, executable = _find_installed_executable(emulator)
    return os.path.join(os.path.dirname(executable), target) if executable else None


def _helper_tr(language):
    """tr(italiano, inglese) per il telefono. language: il suo Accept-Language."""
    return translations.translator(translations.language(language))


def _helper_system_file_statuses(language="it"):
    """Report whether uploaded user files are staged, placed, or need a manual step."""
    integrations = {
        "duckstation_bios": ("duckstation", "bios", {".bin"}),
        "pcsx2_bios": ("pcsx2", "bios", {".bin"}),
        "rpcs3_firmware": ("rpcs3", None, {".pup"}),
        "cemu_keys": ("cemu", "", {".txt"}),
        "retroarch_bios": ("retroarch", "system", {".bin", ".rom", ".dat", ".zip"}),
        "dolphin_nand": ("dolphin", None, {".bin"}),
    }
    instructions = {
        "duckstation_bios": ("DuckStation rileva i BIOS compatibili dalla cartella BIOS.", "DuckStation detects compatible BIOS files in its BIOS folder."),
        "pcsx2_bios": (("PCSX2 usa da solo il BIOS che trova nella sua cartella.", "PCSX2 uses the BIOS it finds in its folder.")
                       if LINUX_EMULATORS else
                       ("Al primo avvio seleziona il BIOS rilevato nella procedura guidata di PCSX2.", "On first launch, select the detected BIOS in the PCSX2 setup wizard.")),
        "rpcs3_firmware": ("In RPCS3 scegli File → Install Firmware e seleziona il file ricevuto.", "In RPCS3, choose File → Install Firmware and select the received file."),
        "cemu_keys": ("Le chiavi servono solo per alcuni formati Wii U, come WUD/WUX.", "Keys are only needed for some Wii U formats, such as WUD/WUX."),
        "retroarch_bios": ("Copiato nella cartella system standard; alcuni core richiedono sottocartelle o un percorso diverso.", "Copied to the standard system folder; some cores require subfolders or a different path."),
        "dolphin_nand": ("In Dolphin scegli Strumenti → Importa backup NAND BootMii. La NAND è opzionale per la maggior parte dei giochi.", "In Dolphin choose Tools → Import BootMii NAND Backup. NAND is optional for most games."),
    }
    tr, statuses = _helper_tr(language), {}
    for kind, (emulator, target, extensions) in integrations.items():
        spec = EMU_HELPER_FILES[kind]
        staged_dir = os.path.join(paths.EMULATORS_DIR, "system-files", spec["folder"])
        has_staged = bool(os.path.isdir(staged_dir) and any(
            os.path.isfile(os.path.join(staged_dir, name))
            and os.path.splitext(name)[1].lower() in extensions
            for name in os.listdir(staged_dir)))
        has_placed = False
        if target is not None:
            target_dir = _emulator_system_dir(emulator, target)
            if target_dir:
                has_placed = bool(os.path.isdir(target_dir) and any(
                    os.path.isfile(os.path.join(target_dir, name))
                    and os.path.splitext(name)[1].lower() in extensions
                    for name in os.listdir(target_dir)))
        if has_placed:
            state = "ready"
            note = ("File collocato. FEYORA non ne verifica la validità.", "File placed. FEYORA does not validate its contents.")
        elif has_staged and target is None:
            state = "manual"
            note = ("File ricevuto da FEYORA.", "File received by FEYORA.")
        elif has_staged:
            state = "received"
            note = ("File ricevuto; verrà copiato quando l’emulatore sarà installato.", "File received; it will be copied when the emulator is installed.")
        else:
            state = "missing"
            note = ("Non ancora inviato.", "Not sent yet.")
        statuses[kind] = {"state": state, "detail": f"{tr(*note)} {tr(*instructions[kind])}"}
    return statuses


def _emulator_paths(platform: str):
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    emulator = spec["emulator"]
    return _find_installed_executable(emulator)


def _integrate_staged_emulator_files(emulator: str, install_dir: str):
    """Place staged user-supplied files in documented portable locations where safe."""
    integrations = {
        "duckstation": ("DuckStation/bios", "bios", True),
        "pcsx2": ("PCSX2/bios", "bios", True),
        "cemu": ("Cemu", "", False),
        "retroarch": ("RetroArch/system", "system", False),
    }
    integration = integrations.get(emulator)
    if not integration or not os.path.isdir(install_dir):
        return
    source_rel, target_rel, portable = integration
    source_dir = os.path.join(paths.EMULATORS_DIR, "system-files", source_rel)
    if not os.path.isdir(source_dir):
        return
    if LINUX_EMULATORS:
        target_dir = _emulator_system_dir(emulator, target_rel)
        if target_dir:
            emulators_linux.place_system_files(source_dir, target_dir)
        return
    target_dir = os.path.join(install_dir, target_rel) if target_rel else install_dir
    os.makedirs(target_dir, exist_ok=True)
    for filename in os.listdir(source_dir):
        source = os.path.join(source_dir, filename)
        if os.path.isfile(source) and not os.path.islink(source):
            shutil.copy2(source, os.path.join(target_dir, filename))
    if portable:
        marker = os.path.join(install_dir, "portable.txt")
        if not os.path.exists(marker):
            with open(marker, "w", encoding="ascii"):
                pass


def _retroarch_cores():
    if LINUX_EMULATORS:
        installed = emulators_linux.find("retroarch", paths.EMULATORS_DIR)
        if not installed:
            return []
        suffix = ".so"
        core_dirs, info_dirs = emulators_linux.retroarch_directories(installed)
    else:
        _install_dir, executable = _emulator_paths("retroarch")
        if not executable:
            return []
        suffix = ".dll"
        core_dirs = [os.path.join(os.path.dirname(executable), "cores")]
        info_dirs = [os.path.join(os.path.dirname(executable), "info")]
    found = {}
    for core_dir in core_dirs:
        if os.path.isdir(core_dir):
            for filename in os.listdir(core_dir):
                if filename.lower().endswith("_libretro" + suffix):
                    found.setdefault(filename, os.path.join(core_dir, filename))
    cores = []
    for filename, core_path in found.items():
        core_path = os.path.realpath(core_path)
        if os.path.islink(core_path) or not os.path.isfile(core_path):
            continue
        stem = filename[:-len(suffix)]
        info_path = next((path for path in (os.path.join(directory, stem + ".info")
                                            for directory in info_dirs) if os.path.isfile(path)), "")
        core_name = stem.removesuffix("_libretro")
        extensions = set()
        try:
            with open(info_path, "r", encoding="utf-8", errors="replace") as info_file:
                for line in info_file:
                    key, separator, value = line.partition("=")
                    if not separator:
                        continue
                    value = value.strip().strip('"')
                    if key.strip() == "corename":
                        core_name = value or core_name
                    elif key.strip() == "supported_extensions":
                        extensions = {f".{ext.strip().lower().lstrip('.') }" for ext in value.split("|") if ext.strip()}
        except OSError:
            pass
        cores.append({"id": filename, "name": core_name, "path": core_path,
                      "extensions": sorted(extensions)})
    return sorted(cores, key=lambda core: core["name"].casefold())


def _retroarch_selected_core(data: Dict[str, Any], cores=None):
    selected = str((((_settings_with_defaults(data).get("emulation") or {}).get("retroarch") or {}).get("core")) or "")
    if not selected:
        return None
    return next((core for core in (_retroarch_cores() if cores is None else cores)
                 if core["id"] == selected), None)


def _retroarch_core_for(data: Dict[str, Any], games_dir: str):
    """Return the function choosing a core for a game: the user's one or, on Linux, automatic."""
    cores = _retroarch_cores()
    selected = _retroarch_selected_core(data, cores)
    if selected:
        extensions = set(selected["extensions"])
        return lambda path: selected if os.path.splitext(path)[1].lower() in extensions else None
    if LINUX_EMULATORS and cores:
        return lambda path: emulators_linux.automatic_core(path, games_dir, cores)
    return lambda path: None


def _duckstation_paths():
    install_dir = os.path.join(paths.EMULATORS_DIR, "DuckStation")
    executable = None
    if os.path.isdir(install_dir):
        for root, _dirs, files in os.walk(install_dir):
            for filename in files:
                lower = filename.lower()
                if lower.startswith("duckstation-qt-") and lower.endswith(".exe"):
                    executable = os.path.join(root, filename)
                    break
            if executable:
                break
    return install_dir, executable


def _emulator_game_by_id(data: Dict[str, Any], game_id: str):
    settings = _settings_with_defaults(data)
    game_path = os.path.realpath(str(game_id or ""))
    for platform, spec in EMU_PLATFORMS.items():
        cfg = (settings.get("emulation") or {}).get(platform) or {}
        configured_games_dir = str(cfg.get("games_dir") or "").strip()
        if not configured_games_dir:
            continue
        games_dir = os.path.realpath(configured_games_dir)
        try:
            inside_games_folder = os.path.commonpath((games_dir, game_path)) == games_dir
        except ValueError:
            inside_games_folder = False
        if not inside_games_folder or not os.path.isfile(game_path):
            continue
        if platform == "retroarch":
            if not _retroarch_core_for(data, games_dir)(game_path):
                continue
        elif os.path.splitext(game_path)[1].lower() not in spec["extensions"]:
            continue
        cache = data.get("sgdb_cache", {}).get(game_id) or {}
        return {
            "id": os.path.normcase(game_path),
            "name": os.path.splitext(os.path.basename(game_path))[0],
            "source": "Emulator",
            "category": "emu",
            "platform": platform,
            "install_path": games_dir,
            "poster_url": data.get("custom_covers", {}).get(game_id) or cache.get("cover"),
            "banner_url": data.get("custom_backgrounds", {}).get(game_id) or cache.get("background"),
            "is_custom_cover": bool(data.get("custom_covers", {}).get(game_id)),
            "is_custom_background": bool(data.get("custom_backgrounds", {}).get(game_id)),
            "sgdb_done": bool(cache),
            "art_style": "waves",
            "palette": ["#252044", "#44335f", "#dc9a57", "#f4d49b"],
            "cover_position": data.get("cover_positions", {}).get(game_id, {"x": 50, "y": 50}),
        }
    return None


def _safe_extract_emulator(archive_path: str, destination: str):
    root = os.path.realpath(destination)
    total_size = 0
    with zipfile.ZipFile(archive_path) as archive:
        members = archive.infolist()
        if len(members) > 10000:
            raise ValueError("Archivio DuckStation non valido (troppi file).")
        for member in members:
            name = member.filename.replace("\\", "/")
            parts = [part for part in name.split("/") if part not in ("", ".")]
            if not parts or name.startswith("/") or any(part == ".." for part in parts) or any(":" in part for part in parts):
                raise ValueError("Archivio DuckStation non valido (percorso non sicuro).")
            mode = (member.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError("Archivio DuckStation non valido (collegamento simbolico).")
            total_size += member.file_size
            if total_size > DUCKSTATION_MAX_EXPANDED:
                raise ValueError("Archivio DuckStation troppo grande.")
            target = os.path.realpath(os.path.join(root, *parts))
            if os.path.commonpath((root, target)) != root:
                raise ValueError("Archivio DuckStation non valido (percorso non sicuro).")
            if member.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(member) as source, open(target, "wb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
    if not any(
        filename.lower().startswith("duckstation-qt-") and filename.lower().endswith(".exe")
        for root, _dirs, files in os.walk(destination)
        for filename in files
    ):
        raise ValueError("L'archivio ufficiale non contiene l'eseguibile Windows di DuckStation.")


def _install_duckstation(force_update=False):
    with _emu_install_lock:
        install_dir, executable = _duckstation_paths()
        if executable and not force_update:
            return install_dir, executable

        os.makedirs(paths.EMULATORS_DIR, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".duckstation-", dir=paths.EMULATORS_DIR) as temporary:
            archive_path = os.path.join(temporary, "duckstation.zip")
            extract_path = os.path.join(temporary, "extracted")
            release_response = requests.get(
                DUCKSTATION_RELEASE_API,
                timeout=(15, 30),
                headers={"Accept": "application/vnd.github+json", "User-Agent": "FEYORA-Launcher"},
            )
            release_response.raise_for_status()
            release = release_response.json()
            asset = next((item for item in release.get("assets", [])
                          if item.get("name") == "duckstation-windows-x64-release.zip"), None)
            if not asset:
                raise ValueError("Il pacchetto Windows x64 non è presente nell'ultima release ufficiale.")
            download_url = str(asset.get("browser_download_url") or "")
            expected_digest = str(asset.get("digest") or "")
            if not download_url.startswith("https://github.com/stenzek/duckstation/releases/download/"):
                raise ValueError("L'indirizzo del pacchetto DuckStation non è attendibile.")
            expected_digest = expected_digest.removeprefix("sha256:").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
                raise ValueError("GitHub non ha fornito un checksum SHA-256 verificabile per DuckStation.")
            if int(asset.get("size") or 0) > DUCKSTATION_MAX_ARCHIVE:
                raise ValueError("Il pacchetto DuckStation supera il limite di sicurezza.")
            response = requests.get(
                download_url,
                stream=True,
                timeout=(15, 60),
                headers={"User-Agent": "FEYORA-Launcher"},
            )
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > DUCKSTATION_MAX_ARCHIVE:
                raise ValueError("Il pacchetto DuckStation supera il limite di sicurezza.")
            downloaded = 0
            digest = hashlib.sha256()
            with response, open(archive_path, "wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 256):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > DUCKSTATION_MAX_ARCHIVE:
                        raise ValueError("Il pacchetto DuckStation supera il limite di sicurezza.")
                    digest.update(chunk)
                    output.write(chunk)
                    download_progress.report("downloading", downloaded, content_length or 0)
            if digest.hexdigest() != expected_digest:
                raise ValueError("Il checksum del pacchetto DuckStation non corrisponde: download scartato.")
            os.makedirs(extract_path, exist_ok=True)
            download_progress.report("installing")
            _safe_extract_emulator(archive_path, extract_path)
            if os.path.isdir(install_dir) and executable:
                shutil.copytree(extract_path, install_dir, dirs_exist_ok=True)
            elif os.path.exists(install_dir):
                raise RuntimeError("La cartella DuckStation esiste già ma l'eseguibile non è stato trovato.")
            else:
                os.replace(extract_path, install_dir)

        install_dir, executable = _duckstation_paths()
        if not executable:
            raise RuntimeError("Installazione DuckStation incompleta.")
        _integrate_staged_emulator_files("duckstation", os.path.dirname(executable))
        return install_dir, executable


def _find_installed_executable(emulator: str):
    if LINUX_EMULATORS:
        installed = emulators_linux.find(emulator, paths.EMULATORS_DIR)
        if installed:
            return installed.directory, installed.path
        return emulators_linux.install_directory(emulator, paths.EMULATORS_DIR), None
    if emulator == "duckstation":
        return _duckstation_paths()
    folder_name, executable_name = EMU_EXECUTABLES[emulator]
    install_dir = os.path.join(paths.EMULATORS_DIR, folder_name)
    executable = None
    if os.path.isdir(install_dir):
        for root, dirs, files in os.walk(install_dir, followlinks=False):
            dirs[:] = [name for name in dirs if not os.path.islink(os.path.join(root, name))]
            match = next((name for name in files if name.casefold() == executable_name.casefold()), None)
            if match:
                executable = os.path.join(root, match)
                break
    return install_dir, executable


def _validate_archive_member(name: str, root: str):
    normalized = name.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if (not parts or normalized.startswith("/") or
            any(part == ".." or ":" in part or any(char in part for char in '<>"|?*') for part in parts)):
        raise ValueError("Archivio emulatore non valido (percorso non sicuro).")
    if any(part.rstrip(" .").split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))} for part in parts):
        raise ValueError("Archivio emulatore non valido (nome file riservato).")
    target = os.path.realpath(os.path.join(root, *parts))
    if os.path.commonpath((root, target)) != root:
        raise ValueError("Archivio emulatore non valido (percorso non sicuro).")
    return parts


def _safe_extract_package(archive_path: str, destination: str, archive_format: str):
    root = os.path.realpath(destination)
    total_size = 0
    if archive_format == "zip":
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            if len(members) > 30000:
                raise ValueError("Archivio emulatore non valido (troppi file).")
            for member in members:
                _validate_archive_member(member.filename, root)
                mode = (member.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ValueError("Archivio emulatore non valido (collegamento simbolico).")
                total_size += member.file_size
                if total_size > EMU_MAX_EXPANDED:
                    raise ValueError("Archivio emulatore troppo grande una volta estratto.")
            archive.extractall(destination)
    elif archive_format == "7z":
        import py7zr
        with py7zr.SevenZipFile(archive_path, mode="r", max_extract_size=EMU_MAX_EXPANDED) as archive:
            members = archive.list()
            if len(members) > 30000:
                raise ValueError("Archivio emulatore non valido (troppi file).")
            for member in members:
                _validate_archive_member(member.filename, root)
                if member.is_symlink or not (member.is_file or member.is_directory):
                    raise ValueError("Archivio emulatore non valido (collegamento o file speciale).")
                total_size += member.uncompressed
                if total_size > EMU_MAX_EXPANDED:
                    raise ValueError("Archivio emulatore troppo grande una volta estratto.")
            archive.extractall(path=destination)
    else:
        raise ValueError("Formato archivio emulatore non supportato.")


class _DownloadLinkParser(HTMLParser):
    def __init__(self, base_url="https://dolphin-emu.org/download/"):
        super().__init__()
        self.base_url = base_url
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(urllib.parse.urljoin(self.base_url, href))


def _resolve_emulator_package(emulator: str):
    if emulator in EMU_GITHUB_PACKAGES:
        repo, asset_pattern = EMU_GITHUB_PACKAGES[emulator]
        # RPCS3 publishes one release per build and GitHub does not list them by date.
        latest_only = emulator == "rpcs3"
        response = requests.get(
            f"https://api.github.com/repos/{repo}/releases" + ("/latest" if latest_only else "?per_page=20"),
            timeout=(15, 30), headers=EMU_GITHUB_HEADERS,
        )
        response.raise_for_status()
        for release in ([response.json()] if latest_only else response.json()):
            asset = next((item for item in release.get("assets", [])
                          if asset_pattern.fullmatch(str(item.get("name") or ""))), None)
            if asset:
                url = str(asset.get("browser_download_url") or "")
                if not url.startswith(f"https://github.com/{repo}/releases/download/"):
                    continue
                digest = str(asset.get("digest") or "").removeprefix("sha256:").lower()
                if not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise ValueError(f"GitHub non ha fornito un checksum SHA-256 per {EMU_EXECUTABLES[emulator][0]}.")
                return {"url": url, "name": asset["name"], "digest": digest,
                        "size": int(asset.get("size") or 0), "format": "7z" if str(asset["name"]).lower().endswith(".7z") else "zip"}
        raise ValueError(f"Non trovo un pacchetto Windows x64 verificabile per {EMU_EXECUTABLES[emulator][0]}.")

    if emulator == "dolphin":
        response = requests.get("https://dolphin-emu.org/download/", timeout=(15, 30),
                                headers={"User-Agent": "FEYORA-Launcher"})
        response.raise_for_status()
        parser = _DownloadLinkParser()
        parser.feed(response.text)
        url = next((link for link in parser.links
                    if re.fullmatch(r"https://dl\.dolphin-emu\.org/releases/[^/]+/dolphin-[^/]+-x64\.7z", link)), None)
        if not url:
            raise ValueError("Non trovo il pacchetto Windows x64 ufficiale di Dolphin.")
        return {"url": url, "name": url.rsplit("/", 1)[-1], "digest": "", "size": 0, "format": "7z"}

    if emulator == "eden":
        releases_url = "https://git.eden-emu.dev/eden-emu/eden/releases"
        response = requests.get(releases_url, timeout=(15, 30), headers={"User-Agent": "FEYORA-Launcher"})
        response.raise_for_status()
        parser = _DownloadLinkParser(releases_url)
        parser.feed(response.text)
        url = next((link for link in parser.links
                    if re.fullmatch(r"https://stable\.eden-emu\.dev/v\d+\.\d+\.\d+/Eden-Windows-v\d+\.\d+\.\d+-amd64-msvc-standard\.zip", link)), None)
        if not url:
            raise ValueError("Non trovo il pacchetto Windows x64 stabile nella pagina ufficiale di Eden.")
        return {"url": url, "name": url.rsplit("/", 1)[-1], "digest": "", "size": 0, "format": "zip"}

    if emulator == "retroarch":
        response = requests.get("https://api.github.com/repos/libretro/RetroArch/releases/latest",
                                timeout=(15, 30), headers=EMU_GITHUB_HEADERS)
        response.raise_for_status()
        version = str(response.json().get("tag_name") or "").removeprefix("v")
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError("Versione ufficiale di RetroArch non valida.")
        return {"url": f"https://buildbot.libretro.com/stable/{version}/windows/x86_64/RetroArch.7z",
                "name": f"RetroArch-{version}.7z", "digest": "", "size": 0, "format": "7z"}

    raise ValueError("Download non configurato per questo emulatore.")


def _download_emulator_package(package: Dict[str, Any], archive_path: str):
    """Download from an allowed official host, within limits, and verify the checksum."""
    parsed_url = urllib.parse.urlparse(package["url"])
    if parsed_url.scheme != "https" or parsed_url.hostname not in EMU_PACKAGE_HOSTS:
        raise ValueError("La fonte del download non è tra quelle ufficiali consentite.")
    if package["size"] > EMU_MAX_ARCHIVE:
        raise ValueError("Il pacchetto emulatore supera il limite di download consentito.")
    response = requests.get(package["url"], stream=True, timeout=(15, 60),
                            headers={"User-Agent": "FEYORA-Launcher"})
    response.raise_for_status()
    final_host = urllib.parse.urlparse(response.url).hostname
    if final_host not in EMU_PACKAGE_HOSTS:
        raise ValueError("Il download è stato reindirizzato a una fonte non consentita.")
    content_length = response.headers.get("Content-Length")
    if content_length and int(content_length) > EMU_MAX_ARCHIVE:
        raise ValueError("Il pacchetto emulatore supera il limite di download consentito.")
    downloaded = 0
    digest = hashlib.sha256()
    with response, open(archive_path, "wb") as output:
        for chunk in response.iter_content(chunk_size=1024 * 512):
            if not chunk:
                continue
            downloaded += len(chunk)
            if downloaded > EMU_MAX_ARCHIVE:
                raise ValueError("Il pacchetto emulatore supera il limite di download consentito.")
            digest.update(chunk)
            output.write(chunk)
            download_progress.report("downloading", downloaded, content_length or 0)
    if package["digest"] and digest.hexdigest() != package["digest"]:
        raise ValueError("Il checksum del pacchetto emulatore non corrisponde: download annullato.")


def _configure_emulator(platform, settings=None, new_folder=False):
    """Controller, risoluzione e cartelle, dove FEYORA sa impostarli da sola."""
    emulator = EMU_PLATFORMS[platform]["emulator"]
    if not LINUX_EMULATORS or emulator not in emulator_setup.PAD_TYPE:
        return
    settings = settings or _settings_with_defaults(load_data())
    folder = str(((settings.get("emulation") or {}).get(platform) or {}).get("games_dir") or "")
    emulator_setup.configure(emulator, emulators_linux.find(emulator, paths.EMULATORS_DIR),
                             folder, new_folder)


def _missing_bios_folder(emulator):
    """La cartella in cui manca il BIOS, abbreviata con ~, o una stringa vuota."""
    installed = emulators_linux.find(emulator, paths.EMULATORS_DIR) if LINUX_EMULATORS else None
    return _short_path(emulators_linux.missing_bios(emulator, installed) if installed else None)


def _short_path(path):
    return re.sub(rf"^{re.escape(os.path.expanduser('~'))}(?=/)", "~", path or "")


def _install_emulator(platform: str, force_update=False):
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise ValueError("Piattaforma emulata non supportata.")
    emulator = spec["emulator"]
    if LINUX_EMULATORS:
        with _emu_install_lock:
            installed = emulators_linux.install(
                emulator, paths.EMULATORS_DIR, update=force_update,
                download=_download_emulator_package,
                extract=lambda archive, folder: _safe_extract_package(archive, folder, "7z"))
            _integrate_staged_emulator_files(emulator, installed.directory)
            _configure_emulator(platform)
            return installed.directory, installed.path
    if emulator == "duckstation":
        return _install_duckstation(force_update=force_update)

    with _emu_install_lock:
        install_dir, executable = _find_installed_executable(emulator)
        if executable and not force_update:
            return install_dir, executable
        package = _resolve_emulator_package(emulator)
        os.makedirs(paths.EMULATORS_DIR, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{emulator}-", dir=paths.EMULATORS_DIR) as temporary:
            archive_path = os.path.join(temporary, package["name"])
            extract_path = os.path.join(temporary, "extracted")
            _download_emulator_package(package, archive_path)
            os.makedirs(extract_path, exist_ok=True)
            download_progress.report("installing")
            _safe_extract_package(archive_path, extract_path, package["format"])
            executable_name = EMU_EXECUTABLES[emulator][1]
            if not any(filename.casefold() == executable_name.casefold()
                       for _root, _dirs, files in os.walk(extract_path) for filename in files):
                raise ValueError(f"Il pacchetto ufficiale non contiene {executable_name}.")
            if os.path.isdir(install_dir) and executable:
                shutil.copytree(extract_path, install_dir, dirs_exist_ok=True)
            elif os.path.exists(install_dir):
                raise RuntimeError(f"La cartella {EMU_EXECUTABLES[emulator][0]} esiste già ma l'eseguibile non è stato trovato.")
            else:
                os.replace(extract_path, install_dir)

        install_dir, executable = _find_installed_executable(emulator)
        if not executable:
            raise RuntimeError(f"Installazione {EMU_EXECUTABLES[emulator][0]} incompleta.")
        _integrate_staged_emulator_files(emulator, os.path.dirname(executable))
        return install_dir, executable


@app.get("/api/emu/status")
def emulator_status(platform: str = "ps1"):
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    data = load_data()
    settings = _settings_with_defaults(data)
    config = (settings.get("emulation") or {}).get(platform) or {}
    install_dir, executable = _emulator_paths(platform)
    installed = (emulators_linux.find(spec["emulator"], paths.EMULATORS_DIR)
                 if LINUX_EMULATORS and executable else None)
    bios_dir = _missing_bios_folder(spec["emulator"])
    games_dir = str(config.get("games_dir") or "")
    automatic = LINUX_EMULATORS and spec["emulator"] in emulator_setup.PAD_TYPE
    return {
        "platform": platform,
        "platform_name": spec["name"],
        "emulator": config.get("emulator", spec["emulator"]),
        "installed": bool(executable),
        "install_dir": install_dir,
        "manual_setup": "" if automatic else EMU_MANUAL_SETUP.get(platform, ""),
        "automatic_setup": automatic,
        # Cosa manca per giocare, una cosa alla volta.
        "missing": ("emulator" if not executable else "bios" if bios_dir
                    else "folder" if not os.path.isdir(games_dir) else ""),
        "bios_dir": bios_dir,
        "games_dir": games_dir,
        "games_dir_label": _short_path(games_dir),
        "core": config.get("core", ""),
        "cores": _retroarch_cores() if platform == "retroarch" else [],
        "automatic_core": LINUX_EMULATORS and platform == "retroarch",
        "updatable": installed.updatable if installed else bool(executable),
        "system_managed": bool(installed and installed.kind != emulators_linux.FEYORA
                               and not installed.updatable),
    }


@app.get("/api/emu/games")
def emulator_games(platform: str = "ps1"):
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    data = load_data()
    settings = _settings_with_defaults(data)
    config = (settings.get("emulation") or {}).get(platform) or {}
    configured_games_dir = str(config.get("games_dir") or "").strip()
    games_dir = os.path.realpath(configured_games_dir) if configured_games_dir else ""
    selected_core = _retroarch_selected_core(data) if platform == "retroarch" else None
    if platform == "retroarch":
        is_supported = _retroarch_core_for(data, games_dir)
    else:
        def is_supported(path):
            return os.path.splitext(path)[1].lower() in spec["extensions"]
    games = []
    custom_covers = data.get("custom_covers", {})
    custom_backgrounds = data.get("custom_backgrounds", {})
    sgdb_cache = data.get("sgdb_cache", {})
    last_played = data.get("last_played", {})
    if games_dir and os.path.isdir(games_dir):
        try:
            for root, dirs, filenames in os.walk(games_dir, followlinks=False):
                dirs[:] = [name for name in dirs if not os.path.islink(os.path.join(root, name))]
                for filename in filenames:
                    path = os.path.join(root, filename)
                    if (os.path.islink(path) or not is_supported(path)
                            or _is_emu_addon_file(path, games_dir)):
                        continue
                    game_id = os.path.normcase(os.path.realpath(path))
                    cache = sgdb_cache.get(game_id) or {}
                    games.append({
                        "id": game_id,
                        "name": os.path.splitext(filename)[0],
                        "source": "Emulator",
                        "category": "emu",
                        "platform": platform,
                        "platform_label": spec["label"],
                        "install_path": games_dir,
                        "poster_url": custom_covers.get(game_id) or cache.get("cover"),
                        "banner_url": custom_backgrounds.get(game_id) or cache.get("background"),
                        "is_custom_cover": bool(custom_covers.get(game_id)),
                        "is_custom_background": bool(custom_backgrounds.get(game_id)),
                        "sgdb_done": bool(cache),
                        "last_played": last_played.get(game_id, 0),
                        "art_style": "waves",
                        "palette": ["#252044", "#44335f", "#dc9a57", "#f4d49b"],
                        "cover_position": data.get("cover_positions", {}).get(game_id, {"x": 50, "y": 50}),
                    })
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Impossibile leggere la cartella giochi: {exc}")
    games.sort(key=lambda game: game["name"].casefold())
    return {"games": games, "games_dir": games_dir, "platform": platform,
            "core": selected_core["id"] if selected_core else ""}


def _is_emu_addon_file(path: str, games_dir: str) -> bool:
    """Hide separately dumped DLC/add-on files from the playable game grid."""
    relative = os.path.relpath(path, games_dir)
    parts = [part.casefold() for part in relative.replace("\\", "/").split("/")]
    if any(part in {"dlc", "add-ons", "addons", "expansions"} for part in parts[:-1]):
        return True
    stem = os.path.splitext(parts[-1])[0]
    return bool(re.search(r"(?<![a-z0-9])(?:dlc|add[\s_-]?on|expansion)(?![a-z0-9])", stem))


@app.get("/api/emu/all-games")
def emulator_all_games():
    """Return every configured emulator game in one shared library."""
    data = load_data()
    dlc_games = set(data.get("emu_dlc_games", []))
    games = []
    for platform in EMU_PLATFORMS:
        result = emulator_games(platform)
        games.extend(game for game in result["games"] if game.get("id") not in dlc_games)
    games.sort(key=lambda game: (game["name"].casefold(), game["platform_label"].casefold()))
    return {"games": games, "platforms": list(EMU_PLATFORMS)}


@app.post("/api/emu/dlc")
def emulator_set_dlc(payload: Dict[str, Any] = Body(...)):
    """Hide a scanned emulator title identified by the user as DLC."""
    game_id = str(payload.get("id") or "")
    is_dlc = payload.get("dlc")
    if not game_id or len(game_id) > 4096 or not isinstance(is_dlc, bool):
        raise HTTPException(status_code=400, detail="Titolo o stato DLC non valido.")

    game = None
    for platform in EMU_PLATFORMS:
        game = next((item for item in emulator_games(platform)["games"] if item["id"] == game_id), None)
        if game:
            break
    if not game:
        raise HTTPException(status_code=404, detail="Il titolo non è presente nelle cartelle degli emulatori.")

    data = load_data()
    dlc_games = set(data.get("emu_dlc_games", []))
    if is_dlc:
        dlc_games.add(game_id)
    else:
        dlc_games.discard(game_id)
    data["emu_dlc_games"] = sorted(dlc_games)
    save_data(data)
    return {"status": "ok", "id": game_id, "dlc": is_dlc, "name": game["name"]}


def _start_linux_emulator(emulator, settings, game=None, games_dir=None, core=None):
    """Start a Linux emulator like any other game, so that the FEYORA HUD covers it."""
    installed = emulators_linux.find(emulator, paths.EMULATORS_DIR)
    if not installed:
        raise RuntimeError("emulatore non trovato")
    hud_enabled = bool(settings.get("hud_enabled"))
    if game:
        command = emulators_linux.game_command(installed, game, games_dir, hud_enabled, core)
    else:
        command = emulators_linux.open_command(installed, hud_enabled)
    return _start_game_process(command, hud_enabled=hud_enabled, cwd=os.path.expanduser("~"),
                               environment=emulators_linux.environment(installed))


@app.post("/api/emu/launch")
def emulator_launch(payload: Dict[str, Any] = Body(...)):
    platform = str(payload.get("platform") or "ps1")
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    game_path = os.path.realpath(str(payload.get("path") or ""))
    data = load_data()
    settings = _settings_with_defaults(data)
    config = (settings.get("emulation") or {}).get(platform) or {}
    configured_games_dir = str(config.get("games_dir") or "").strip()
    games_dir = os.path.realpath(configured_games_dir) if configured_games_dir else ""
    install_dir, executable = _emulator_paths(platform)
    if not games_dir or not os.path.isdir(games_dir):
        raise HTTPException(status_code=400, detail=f"Seleziona prima la cartella dei giochi {spec['label']}.")
    if not executable and platform == "retroarch":
        raise HTTPException(status_code=400, detail=f"RetroArch non trovato in {install_dir}.")
    if not executable:
        raise HTTPException(status_code=400, detail=f"Installa prima l’emulatore per {spec['label']}.")
    try:
        inside_games_folder = os.path.commonpath((games_dir, game_path)) == games_dir
    except ValueError:
        inside_games_folder = False
    if not inside_games_folder or not os.path.isfile(game_path):
        raise HTTPException(status_code=400, detail=f"Il gioco selezionato non appartiene alla cartella {spec['label']} configurata.")
    launch_core = (_retroarch_core_for(data, games_dir)(game_path)
                   if spec["emulator"] == "retroarch" else None)
    if spec["emulator"] == "retroarch" and not launch_core:
        raise HTTPException(status_code=400, detail="Scegli un core RetroArch installato e compatibile.")
    supported_extensions = set(launch_core["extensions"]) if launch_core else spec["extensions"]
    if not launch_core and os.path.splitext(game_path)[1].lower() not in supported_extensions:
        raise HTTPException(status_code=400, detail=f"Formato {spec['label']} non supportato.")
    bios_dir = _missing_bios_folder(spec["emulator"])
    if bios_dir:
        raise HTTPException(status_code=400, detail=(
            f"Manca il BIOS {spec['label']}, che FEYORA non può fornire: invialo con "
            f"FEYORA Helper o copialo in {bios_dir}."))
    try:
        emulator = spec["emulator"]
        hud_warning = None
        if LINUX_EMULATORS:
            _configure_emulator(platform, settings)
            hud_warning = _start_linux_emulator(
                emulator, settings, game=game_path, games_dir=games_dir, core=launch_core)
            args = None
        elif emulator == "retroarch":
            args = [executable, "-L", launch_core["path"], "--fullscreen", game_path]
        elif emulator == "duckstation":
            args = [executable, "-fullscreen", "--", game_path]
        elif emulator == "pcsx2":
            args = [executable, "-fullscreen", "-batch", "--", game_path]
        elif emulator == "ppsspp":
            args = [executable, "--fullscreen", game_path]
        elif emulator == "dolphin":
            args = [executable, f"--exec={game_path}", "--config=Dolphin.Display.Fullscreen=True"]
        elif emulator == "rpcs3":
            # RPCS3 refuses --fullscreen without --no-gui.
            args = [executable, "--no-gui", "--fullscreen", game_path]
        elif emulator == "cemu":
            args = [executable, "-f", "-g", game_path]
        elif emulator == "eden":
            args = [executable, "-f", "-g", game_path]
        else:
            args = [executable, "--fullscreen", game_path]
        if args:
            subprocess.Popen(args, cwd=install_dir, shell=False)
        cache_manager.set_game_mode(True)
        last_played = time.time()
        data.setdefault("last_played", {})[os.path.normcase(game_path)] = last_played
        save_data(data)
        # Fra i processi si riconosce dal file del gioco, che ogni emulatore riceve all'avvio.
        playtime_tracker.track(
            {"id": os.path.normcase(game_path),
             "name": str(payload.get("name") or "").strip()
             or os.path.splitext(os.path.basename(game_path))[0]},
            cover=((data.get("custom_covers") or {}).get(os.path.normcase(game_path))
                   or (data.get("sgdb_cache", {}).get(os.path.normcase(game_path)) or {}).get("cover")),
            matcher=lambda _exe, command: any(game_path in item for item in command))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Avvio del gioco non riuscito: {exc}")
    result = {"status": "launched", "name": os.path.splitext(os.path.basename(game_path))[0],
              "last_played": last_played}
    if hud_warning:
        result["hud_warning"] = hud_warning
    return result


@app.post("/api/emu/open")
def emulator_open(payload: Optional[Dict[str, Any]] = None):
    """Open an installed emulator without a game, for its own configuration."""
    platform = str((payload or {}).get("platform") or "ps1")
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    install_dir, executable = _emulator_paths(platform)
    if not executable:
        raise HTTPException(status_code=400, detail="Questo emulatore non risulta installato.")
    try:
        if LINUX_EMULATORS:
            settings = _settings_with_defaults(load_data())
            _configure_emulator(platform, settings)
            _start_linux_emulator(spec["emulator"], settings)
        else:
            subprocess.Popen([executable], cwd=install_dir, shell=False)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Apertura dell’emulatore non riuscita: {exc}")
    return {"status": "opened", "platform": platform}


@app.post("/api/emu/select")
def emulator_select(payload: Dict[str, Any] = Body(...)):
    platform = str(payload.get("platform") or "ps1")
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    emulator = str(payload.get("emulator") or spec["emulator"])
    if emulator != spec["emulator"]:
        raise HTTPException(status_code=400, detail="Emulatore non disponibile per questa piattaforma.")
    data = load_data()
    platform_config = data.setdefault("settings", {}).setdefault("emulation", {}).setdefault(platform, {})
    platform_config["emulator"] = emulator
    if platform == "retroarch" and "core" in payload:
        core_id = str(payload.get("core") or "")
        if core_id and not any(core["id"] == core_id for core in _retroarch_cores()):
            raise HTTPException(status_code=400, detail="Core RetroArch non disponibile.")
        platform_config["core"] = core_id
    save_data(data)
    return {"ok": True, "platform": platform, "emulator": emulator,
            "core": platform_config.get("core", "")}


@app.post("/api/emu/games-folder")
def emulator_games_folder(payload: Optional[Dict[str, Any]] = None):
    payload = payload or {}
    platform = str(payload.get("platform") or "ps1")
    if platform not in EMU_PLATFORMS:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    folder = str(payload.get("folder") or "").strip()
    if not folder:
        raise HTTPException(status_code=400, detail="Seleziona una cartella giochi.")
    folder = os.path.realpath(folder)
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail="La cartella selezionata non è valida.")
    data = load_data()
    platform_config = data.setdefault("settings", {}).setdefault("emulation", {}).setdefault(platform, {})
    platform_config["games_dir"] = folder
    save_data(data)
    _configure_emulator(platform, new_folder=True)
    return {"status": "ok", "platform": platform, "games_dir": folder}


@app.get("/api/emu/directories")
def emulator_directories(path: Optional[str] = Query(default=None)):
    """List directories only for FEYORA's local, gamepad-driven folder picker."""
    entries = []
    if not path:
        candidates = emulators_linux.quick_folders() if LINUX_EMULATORS else []
        home = os.path.expanduser("~")
        for label, candidate in (("Desktop", os.path.join(home, "Desktop")),
                                 ("Documenti", os.path.join(home, "Documents")),
                                 ("Download", os.path.join(home, "Downloads"))):
            if not LINUX_EMULATORS and os.path.isdir(candidate):
                candidates.append((label, os.path.realpath(candidate)))
        if os.name == "nt":
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                candidate = f"{letter}:\\"
                if os.path.isdir(candidate):
                    candidates.append((f"Unità {letter}:", candidate))
        elif not LINUX_EMULATORS:
            candidates.append(("File system", os.path.abspath(os.sep)))
        seen = set()
        for label, candidate in candidates:
            key = os.path.normcase(candidate)
            if key not in seen:
                seen.add(key)
                entries.append({"name": label, "path": candidate})
        return {"current": "", "parent": "", "entries": entries}

    current = os.path.realpath(os.path.abspath(os.path.expanduser(path.strip())))
    if not os.path.isdir(current):
        raise HTTPException(status_code=400, detail="La cartella non esiste o non è accessibile.")
    parent = os.path.dirname(current)
    if os.path.normcase(parent) == os.path.normcase(current):
        parent = ""
    try:
        with os.scandir(current) as children:
            for child in children:
                try:
                    if LINUX_EMULATORS and child.name.startswith("."):
                        continue
                    if child.is_dir(follow_symlinks=False):
                        entries.append({"name": child.name, "path": child.path})
                except OSError:
                    continue
    except OSError as exc:
        raise HTTPException(status_code=403, detail=f"Impossibile leggere la cartella: {exc}")
    entries.sort(key=lambda item: item["name"].casefold())
    return {"current": current, "parent": parent, "entries": entries}


@app.post("/api/emu/install")
def emulator_install(payload: Optional[Dict[str, Any]] = None):
    payload = payload or {}
    platform = str(payload.get("platform") or "ps1")
    if platform not in EMU_PLATFORMS:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    try:
        install_dir, executable = _install_emulator(platform)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Download {EMU_PLATFORMS[platform]['emulator']} non riuscito: {exc}")
    except (ValueError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Installazione {EMU_PLATFORMS[platform]['emulator']} non riuscita: {exc}")
    return {"ok": True, "platform": platform, "emulator": EMU_PLATFORMS[platform]["emulator"],
            "installed": True, "install_dir": install_dir, "executable": executable}


@app.post("/api/emu/update")
def emulator_update(payload: Optional[Dict[str, Any]] = None):
    payload = payload or {}
    platform = str(payload.get("platform") or "ps1")
    if platform not in EMU_PLATFORMS:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    _install_dir, executable = _emulator_paths(platform)
    if not executable:
        raise HTTPException(status_code=400, detail="Questo emulatore non risulta installato.")
    try:
        install_dir, executable = _install_emulator(platform, force_update=True)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Download {EMU_PLATFORMS[platform]['emulator']} non riuscito: {exc}")
    except (ValueError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Aggiornamento {EMU_PLATFORMS[platform]['emulator']} non riuscito: {exc}")
    return {"ok": True, "platform": platform, "emulator": EMU_PLATFORMS[platform]["emulator"],
            "updated": True, "install_dir": install_dir, "executable": executable}


_steam_setup_lock = threading.RLock()
_steam_setup = None
_helper_running = None      # il server per il telefono; la sessione e' _steam_setup
_helper_closing = None      # il suo thread, mentre finisce
HELPER_IDLE_SECONDS, HELPER_MAX_SECONDS = 600, 4 * 3600
HELPER_PHOTOS = 60      # le piu' recenti: il telefono le mostra tutte in una pagina


def _request_steam_owned_games(key, steam_id):
    response = requests.get("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/", params={
        "key": key, "steamid": steam_id, "include_appinfo": 1, "include_played_free_games": 1
    }, timeout=15)
    response.raise_for_status()
    games = response.json().get("response", {}).get("games")
    if games is None:
        raise ValueError("Steam game details are not visible")
    return games

def _steam_owned_games(force=False):
    data = load_data()
    st = _settings_with_defaults(data)
    key, steam_id = st.get("steam_web_api_key", ""), str(st.get("steam_id", "")).strip()
    if not key or not steam_id:
        return _steam_local_games()
    cache_id = f"steam-owned-games:{steam_id}"
    if not force:
        hit = cache_manager.get("Metadata", cache_id)
        if hit is not None:
            return hit
    try:
        games = _request_steam_owned_games(key, steam_id)
        cache_manager.put("Metadata", cache_id, games, ttl=300, priority=1)
        return games
    except Exception:
        if not force and steam_local.available(_steam_folder()):
            return _steam_local_games()
        raise HTTPException(status_code=502, detail="Steam non ha restituito la libreria. Verifica la chiave, lo SteamID e la privacy del profilo.")


def _steam_local_games():
    """Senza chiave Web API la libreria si legge dal client installato."""
    folder = _steam_folder()
    if not steam_local.available(folder):
        raise HTTPException(status_code=400, detail="Installa Steam e fai l'accesso, oppure collega l'account con FEYORA Helper.")
    try:
        return steam_local.owned_games(folder)
    except (requests.RequestException, ValueError):
        raise HTTPException(status_code=502, detail="Il catalogo di Steam non risponde. Riprova tra poco.")


def _steam_lan_address():
    candidates = []
    for iface, addresses in psutil.net_if_addrs().items():
        stats = psutil.net_if_stats().get(iface)
        if stats and not stats.isup:
            continue
        for addr in addresses:
            if addr.family != socket.AF_INET or not addr.address or not addr.netmask:
                continue
            ip = ipaddress.ip_address(addr.address)
            if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                try:
                    network = ipaddress.ip_network(f"{addr.address}/{addr.netmask}", strict=False)
                except ValueError:
                    continue
                candidates.append((addr.address, network))
    # Prima quello che porta fuori di casa: gli altri sono spesso di macchine virtuali o VPN.
    outgoing = ""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))     # UDP: sceglie la strada, non invia nulla
            outgoing = probe.getsockname()[0]
        except OSError:
            pass
    candidates.sort(key=lambda item: (item[0] != outgoing,
                                      0 if item[0].startswith(("192.168.", "10.")) else 1, item[0]))
    return candidates[0] if candidates else (None, None)


def _steam_pair_is_current(token):
    with _steam_setup_lock:
        pair = _steam_setup
        return pair if pair and secrets.compare_digest(str(pair.get("token", "")), str(token)) and time.time() < pair["expires"] else None


def _steam_pair_origin_allowed(origin, pair, *, method="", path=""):
    if not origin:
        return True
    try:
        received = urllib.parse.urlsplit(origin)
        expected = [urllib.parse.urlsplit(url) for url in (pair["base_url"], *pair.get("other_urls", ()))]
        matches = (any(received.scheme == base.scheme and received.hostname == base.hostname
                       and received.port == base.port for base in expected)
                   and received.username is None and received.password is None
                   and received.path in ("", "/")
                   and not received.query and not received.fragment)
    except (KeyError, ValueError):
        matches = False
    if matches:
        return True
    # The Helper uses a one-time QR token and the middleware also restricts Host
    # and client IP to the local network. Mobile browsers can send opaque Origins
    # for same-page form submissions, so allow only these exact POST actions.
    if method.upper() != "POST":
        return False
    if path.startswith("/save-key/"):
        return True
    return path in {
        f"/epic/start/{pair.get('token', '')}",
        f"/epic/submit/{pair.get('token', '')}",
        f"/emu/upload/{pair.get('token', '')}",
        f"/rom/check/{pair.get('token', '')}",
        f"/rom/upload/{pair.get('token', '')}",
        f"/remote/enable/{pair.get('token', '')}",
        f"/remote/disable/{pair.get('token', '')}",
        f"/remote/input/{pair.get('token', '')}",
        f"/session/end/{pair.get('token', '')}",
        f"/backup/restore/{pair.get('token', '')}",
    }


_REMOTE_KEY_CODES = {
    "ENTER": 0x0D, "BACKSPACE": 0x08, "TAB": 0x09, "ESC": 0x1B,
    "SPACE": 0x20, "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27,
    "DOWN": 0x28,
}


def _steam_remote_validate_event(payload):
    if not isinstance(payload, dict):
        raise ValueError("Input remoto non valido.")
    event_type = payload.get("type")
    if event_type == "mouse_move":
        dx, dy = payload.get("dx"), payload.get("dy")
        if type(dx) is not int or type(dy) is not int or abs(dx) > 120 or abs(dy) > 120:
            raise ValueError("Movimento del mouse non valido.")
        return {"type": event_type, "dx": dx, "dy": dy}
    if event_type == "mouse_button":
        button, down = payload.get("button"), payload.get("down")
        if button not in ("left", "right") or type(down) is not bool:
            raise ValueError("Pulsante del mouse non valido.")
        return {"type": event_type, "button": button, "down": down}
    if event_type == "wheel":
        delta = payload.get("delta")
        if type(delta) is not int or delta not in (-120, 120):
            raise ValueError("Scorrimento non valido.")
        return {"type": event_type, "delta": delta}
    if event_type == "type_text":
        value = payload.get("text")
        if (not isinstance(value, str) or len(value) > 256
                or any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
            raise ValueError("Testo remoto non valido o troppo lungo.")
        return {"type": event_type, "text": value}
    if event_type == "key":
        key = payload.get("key")
        if key not in _REMOTE_KEY_CODES:
            raise ValueError("Tasto remoto non consentito.")
        return {"type": event_type, "key": key}
    raise ValueError("Tipo di input remoto non consentito.")


def _remote_available():
    """Su Linux i gesti passano dall'overlay, che disegna anche il puntatore."""
    return sys.platform == "win32" or bool(
        sys.platform.startswith("linux") and hud_controller and hud_controller.has_overlay())


def _remote_input(event):
    if sys.platform == "win32":
        if event["type"] == "stop":
            event = {"type": "mouse_button", "button": "left", "down": False}
        if event["type"] != "start":
            _windows_remote_input(event)
    elif _remote_available():
        hud_controller.remote(event)
    else:
        raise RuntimeError("Accendi l’overlay di FEYORA per usare il telecomando.")


def _remote_stop():
    """Lascia i tasti rimasti premuti e toglie il puntatore dallo schermo."""
    try:
        if _remote_available():
            _remote_input({"type": "stop"})
    except Exception:
        logging.exception("Telecomando non chiuso correttamente")


def _windows_remote_input(event):
    import ctypes

    user32 = ctypes.windll.user32
    event_type = event["type"]
    if event_type == "mouse_move":
        user32.mouse_event(0x0001, event["dx"], event["dy"], 0, 0)  # MOUSEEVENTF_MOVE, coordinate relative
    elif event_type == "mouse_button":
        flags = {("left", True): 0x0002, ("left", False): 0x0004,
                 ("right", True): 0x0008, ("right", False): 0x0010}
        user32.mouse_event(flags[(event["button"], event["down"])], 0, 0, 0, 0)
    elif event_type == "wheel":
        user32.mouse_event(0x0800, 0, 0, event["delta"] & 0xFFFFFFFF, 0)  # MOUSEEVENTF_WHEEL
    elif event_type == "key":
        code = _REMOTE_KEY_CODES[event["key"]]
        user32.keybd_event(code, 0, 0, 0)
        user32.keybd_event(code, 0, 0x0002, 0)  # KEYEVENTF_KEYUP
    elif event_type == "type_text":
        for char in event["text"]:
            codepoint = ord(char)
            units = ([codepoint] if codepoint <= 0xFFFF else [
                0xD800 + ((codepoint - 0x10000) >> 10),
                0xDC00 + ((codepoint - 0x10000) & 0x3FF),
            ])
            for unit in units:
                user32.keybd_event(0xE7, unit, 0x0004, 0)  # VK_PACKET, KEYEVENTF_UNICODE
                user32.keybd_event(0xE7, unit, 0x0006, 0)  # Unicode key-up


def _steam_pair_stop(token=None, close=True):
    global _steam_setup
    with _steam_setup_lock:
        pair = _steam_setup
        if not pair or (token and not secrets.compare_digest(pair.get("token", ""), str(token))):
            return
        _steam_setup = None
        was_remote, pair["remote_enabled"] = pair.get("remote_enabled"), False
    if was_remote:
        _remote_stop()
    if close and not helper_devices.count():      # i telefoni gia' collegati devono poter rientrare
        _helper_close()


def _helper_touch(pair):
    """Finche' il telefono la usa, la pagina resta aperta; mai oltre la durata massima."""
    with _steam_setup_lock:
        pair["seen"] = True
        pair["expires"] = max(pair["expires"],
                              min(time.time() + HELPER_IDLE_SECONDS,
                                  pair.get("started", 0) + HELPER_MAX_SECONDS))


def _helper_expire(token):
    """Chiude la sessione scaduta; se nel frattempo e' stata usata, ricontrolla piu' tardi."""
    pair = _steam_pair_is_current(token)
    if not pair:
        _steam_pair_stop(token)
        return
    timer = threading.Timer(max(1, pair["expires"] - time.time() + 0.5), _helper_expire, args=(token,))
    timer.daemon = True
    timer.start()


HELPER_OPEN_PATHS = {"/", "/icon.png", "/ping", "/app/nonce", "/app/enter", "/app/forget"}
steam_pair_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@steam_pair_app.exception_handler(HTTPException)
async def steam_pair_error(request: Request, exc: HTTPException):
    code = translations.language(request.headers.get("accept-language", "it"))
    return JSONResponse({"detail": translations.error(exc.detail, code)}, status_code=exc.status_code)


@steam_pair_app.middleware("http")
async def steam_pair_guard(request: Request, call_next):
    place = _helper_place()
    if not place:
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)
    if f"http://{request.headers.get('host', '').lower()}" not in place["urls"]:
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)
    client_ip = request.client.host if request.client else ""
    try:
        if ipaddress.ip_address(client_ip) not in place["network"]:
            return JSONResponse({"detail": "Accesso consentito solo dalla rete locale."}, status_code=403)
    except ValueError:
        return JSONResponse({"detail": "Forbidden client"}, status_code=403)
    origin, path, language = (request.headers.get("origin"), request.url.path,
                              request.headers.get("accept-language", "it"))
    if path in HELPER_OPEN_PATHS:       # senza dati: qui il telefono dimostra chi e'
        response = await call_next(request)
        if path == "/ping" and origin in place["urls"]:
            response.headers["Access-Control-Allow-Origin"] = origin
    else:
        pair = _steam_pair_is_current(path.rsplit("/", 1)[-1])
        if pair:
            if not _steam_pair_origin_allowed(origin, {**pair, "base_url": place["urls"][0], "other_urls": place["urls"][1:]},
                                              method=request.method, path=path):
                return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
            _helper_touch(pair)
            response = await call_next(request)
        elif request.method == "GET" and path.startswith("/connect/"):
            response = HTMLResponse(_helper_door(language), status_code=404)
        else:
            response = JSONResponse({"detail": translations.error(
                "Sessione QR scaduta o non valida.", translations.language(language))}, status_code=404)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; font-src data:; form-action 'self'; connect-src " + " ".join(("'self'", *place["urls"])) + "; base-uri 'none'; frame-ancestors 'none'"
    return response


def _helper_door(language):
    return helper_page.door(language, _settings_with_defaults(load_data()).get("accent"))


@steam_pair_app.get("/")
def helper_home(request: Request):
    """L'indirizzo che resta sul telefono: da qui rientra da solo."""
    return HTMLResponse(_helper_door(request.headers.get("accept-language", "it")))


@steam_pair_app.get("/icon.png")
def helper_icon():
    return FileResponse(os.path.join(paths.STATIC_DIR, "logo-192.png"), media_type="image/png")


@steam_pair_app.get("/ping")
def helper_ping():
    return {"id": helper_devices.install_id()}


@steam_pair_app.post("/app/nonce")
def helper_nonce():
    return {"nonce": helper_devices.challenge()}


def _helper_known(payload):
    device, nonce, answer = (str(payload.get(name) or "")[:128] for name in ("id", "nonce", "proof"))
    if not helper_devices.enter(device, nonce, answer):
        raise HTTPException(status_code=403, detail="Sessione Helper scaduta.")
    return device


@steam_pair_app.post("/app/enter")
def helper_enter(payload: Dict[str, Any] = Body(...)):
    """Un telefono conosciuto riceve la sessione aperta, o una nuova."""
    _helper_known(payload)
    return {"token": _helper_session()["token"]}


@steam_pair_app.post("/app/forget")
def helper_forget(payload: Dict[str, Any] = Body(...)):
    helper_devices.forget(_helper_known(payload))
    return {"ok": True}


@steam_pair_app.get("/session/check/{token}")
def helper_session_check(token: str):
    return {"ok": True}


@steam_pair_app.post("/remote/enable/{token}")
def helper_remote_enable(token: str):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    try:
        _remote_input({"type": "start"})
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    with _steam_setup_lock:
        pair["remote_enabled"] = True
        pair["remote_window_started"] = time.monotonic()
        pair["remote_request_count"] = 0
    return {"ok": True, "enabled": True}


@steam_pair_app.post("/remote/disable/{token}")
def helper_remote_disable(token: str):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    with _steam_setup_lock:
        pair["remote_enabled"] = False
    _remote_stop()
    return {"ok": True, "enabled": False}


@steam_pair_app.post("/session/end/{token}")
def helper_session_end(token: str):
    if not _steam_pair_is_current(token):
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    # Dopo la risposta: chiudere subito il server la lascerebbe a meta'.
    timer = threading.Timer(0.5, _steam_pair_stop, args=(token,))
    timer.daemon = True
    timer.start()
    return {"ok": True}


@steam_pair_app.post("/remote/input/{token}")
def helper_remote_input(token: str, payload: Dict[str, Any] = Body(...)):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    try:
        event = _steam_remote_validate_event(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with _steam_setup_lock:
        if _steam_setup is not pair or not pair.get("remote_enabled"):
            raise HTTPException(status_code=403, detail="Attiva prima il telecomando nella pagina FEYORA Helper.")
        now = time.monotonic()
        if now - pair.get("remote_window_started", now) >= 1:
            pair["remote_window_started"] = now
            pair["remote_request_count"] = 0
        if pair.get("remote_request_count", 0) >= 60:
            raise HTTPException(status_code=429, detail="Telecomando temporaneamente limitato. Riprova tra poco.")
        pair["remote_request_count"] = pair.get("remote_request_count", 0) + 1
        try:
            _remote_input(event)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Impossibile inviare l’input al PC.") from exc
    return {"ok": True}


def _helper_accounts(pair):
    """Da dove arriva ogni libreria: account collegato, client su questo PC, o niente."""
    linked = pair.get("status") == "complete" or (pair.get("existing_accounts") or {}).get("steam")
    steam = ("linked" if linked else "key" if pair.get("steam_id")
             else "local" if steam_local.available(_steam_folder()) else "none")
    epic = ("linked" if epic_account.is_connected()
            else "local" if epic_local.available(scanner._epic_data_dir()) else "none")
    if sys.platform == "win32":
        xbox = "app"
    else:
        xbox = ("nexus" if xbox_library.available()
                else "signin" if scanner.nexus_launcher() else "missing")
    return {"steam": steam, "epic": epic, "xbox": xbox}


def _feyora_helper_page(token, language="it", message="", epic_login_url="", failed=False):
    accent = _settings_with_defaults(load_data()).get("accent")
    pair = _steam_pair_is_current(token)
    if not pair:
        return helper_page.expired(language, accent)
    return helper_page.render(
        token, language, accent=accent, accounts=_helper_accounts(pair), files=EMU_HELPER_FILES,
        statuses=_helper_system_file_statuses(language), remote=pair.get("remote_enabled"),
        remote_available=_remote_available(), section=pair.get("section", ""),
        message=translations.error(message, translations.language(language)),
        failed=failed, epic_login_url=epic_login_url,
        photos=screenshots.listing()[:HELPER_PHOTOS], install=helper_devices.install_id(),
        local=next(iter((_helper_place() or {"urls": ()})["urls"][1:]), ""))


@steam_pair_app.get("/photo/{name}/{token}")
def helper_photo(name: str, token: str, small: bool = False, download: bool = False):
    if not _steam_pair_is_current(token):
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    response = _screenshot_response(name, small)
    if download:
        response.headers["Content-Disposition"] = (
            "attachment; filename*=UTF-8''" + urllib.parse.quote(name, safe=""))
    return response


@steam_pair_app.get("/backup/{token}")
def helper_backup(token: str):
    if not _steam_pair_is_current(token):
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    content = settings_backup.export(load_data(), DEFAULT_DATA["settings"])
    return Response(content, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{settings_backup.filename()}"'})


def _restore_backup(content):
    with DATA_LOCK:
        data = load_data()
        settings_backup.merge(data, content)
        save_data(data)
    for game in content["custom_games"]:
        try:    # le app che su questo computer non ci sono restano fuori
            custom_add({"desktop_id": game["desktop_id"]} if game.get("desktop_id")
                       else {"path": game.get("launch_exe") or os.devnull, "name": game.get("name")})
        except HTTPException:
            pass
    current, wanted = _settings_with_defaults(load_data()), content["settings"]
    # Quelle dell'HUD lo riavviano: solo se cambiano, e senza far fallire il resto.
    hud = {name: value for name in list(wanted) if name.startswith("hud_")
           and (value := wanted.pop(name)) != current.get(name)}
    with DATA_LOCK:     # le chiavi non passano da update_settings
        data = load_data()
        data.setdefault("settings", {}).update(
            {name: wanted.pop(name) for name in settings_backup.KEYS if name in wanted})
        save_data(data)
    update_settings(wanted)
    if hud:
        try:
            update_settings(hud)
        except HTTPException:
            logging.warning("Impostazioni HUD del backup non applicabili in questa sessione")


@steam_pair_app.post("/backup/restore/{token}")
async def helper_restore(token: str, request: Request):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    tr = _helper_tr(request.headers.get("accept-language", "it"))
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > settings_backup.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Il file è troppo grande.")
    try:
        content = settings_backup.read(raw, DEFAULT_DATA["settings"])
    except ValueError as exc:
        messages = {"newer": "Questo backup viene da un FEYORA più recente: aggiornalo e riprova.",
                    "not_backup": "Questo file non è un backup di FEYORA."}
        raise HTTPException(status_code=400, detail=messages[str(exc)]) from exc
    await asyncio.to_thread(_restore_backup, content)
    with _steam_setup_lock:
        pair["restored"] = pair.get("restored", 0) + 1
    return {"ok": True, "message": tr("Backup ripristinato: FEYORA lo sta già usando.",
                                     "Backup restored: FEYORA is already using it.")}


@steam_pair_app.post("/emu/upload/{token}")
async def helper_upload_system_file(token: str, request: Request):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta. Genera un nuovo QR da FEYORA.")
    kind = request.query_params.get("kind", "")
    spec = EMU_HELPER_FILES.get(kind)
    if not spec:
        raise HTTPException(status_code=400, detail="Tipo di file non supportato.")
    filename = request.query_params.get("filename", "")
    safe_name = os.path.basename(filename.replace("\\", "/"))
    extension = os.path.splitext(safe_name)[1].lower()
    if (not safe_name or safe_name in (".", "..") or len(safe_name) > 100
            or not re.fullmatch(r"[A-Za-z0-9._ -]+", safe_name)
            or extension not in spec["ext"]):
        raise HTTPException(status_code=400, detail="Nome o formato del file non valido.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > spec["limit"]:
                raise HTTPException(status_code=413, detail="Il file supera il limite consentito.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Dimensione del file non valida.")

    target_name = spec["filename"] or safe_name
    target_dir = os.path.realpath(os.path.join(paths.EMULATORS_DIR, "system-files", spec["folder"]))
    root = os.path.realpath(os.path.join(paths.EMULATORS_DIR, "system-files"))
    if os.path.commonpath((root, target_dir)) != root:
        raise HTTPException(status_code=400, detail="Percorso di destinazione non valido.")
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, target_name)
    temporary_fd, temporary_path = tempfile.mkstemp(prefix=".helper-upload-", dir=target_dir)
    total = 0
    try:
        with os.fdopen(temporary_fd, "wb") as output:
            async for chunk in request.stream():
                total += len(chunk)
                if total > spec["limit"]:
                    raise HTTPException(status_code=413, detail="Il file supera il limite consentito.")
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if total == 0:
            raise HTTPException(status_code=400, detail="Il file selezionato è vuoto.")
        os.replace(temporary_path, target_path)
    except Exception:
        try:
            os.remove(temporary_path)
        except OSError:
            pass
        raise
    emulator_for_kind = {
        "duckstation_bios": "duckstation", "pcsx2_bios": "pcsx2", "cemu_keys": "cemu",
        "retroarch_bios": "retroarch",
    }.get(kind)
    integrated = False
    if emulator_for_kind:
        _install_dir, executable = _find_installed_executable(emulator_for_kind)
        if executable:
            executable_dir = os.path.dirname(executable)
            _integrate_staged_emulator_files(emulator_for_kind, executable_dir)
            target_path = os.path.join(_emulator_system_dir(emulator_for_kind, {
                "duckstation": "bios", "pcsx2": "bios", "cemu": "", "retroarch": "system",
            }[emulator_for_kind]), target_name)
            integrated = True
    language = request.headers.get("accept-language", "it")
    tr = _helper_tr(language)
    if kind == "rpcs3_firmware":
        message = tr("Firmware ricevuto. RPCS3 richiede ancora l’installazione manuale dal suo menu File.",
                     "Firmware received. RPCS3 still requires manual installation from its File menu.")
    else:
        message = (tr("File copiato nella cartella dell’emulatore.", "File copied to the emulator folder.")
                   if integrated else
                   tr("File ricevuto da FEYORA; verrà copiato nella cartella dell’emulatore quando lo installerai.",
                      "File received by FEYORA; it will be copied when you install the emulator."))
    if kind == "pcsx2_bios":
        message += " " + (tr("PCSX2 lo usa da solo.", "PCSX2 uses it by itself.") if LINUX_EMULATORS else
                          tr("Al primo avvio seleziona il BIOS rilevato nella procedura guidata di PCSX2.",
                             "On first launch, select the detected BIOS in the PCSX2 setup wizard."))
    with _steam_setup_lock:
        pair["system_files"] = pair.get("system_files", 0) + 1
    return {"ok": True, "message": message, "path": target_path, "size": total,
            "integrated": integrated, "statuses": _helper_system_file_statuses(language)}


ROM_FREE_SPACE = 512 * 1024 * 1024      # da lasciare libero sul disco


def _rom_folder(place, create=False):
    """La cartella dei giochi di quella console; se manca, ~/ROM/<console>, che entra in libreria."""
    platform, _separator, folder = place.partition("/")
    with DATA_LOCK:
        data = load_data()
        config = (_settings_with_defaults(data).get("emulation") or {}).get(platform) or {}
        chosen = str(config.get("games_dir") or "").strip()
        root = chosen or os.path.join(os.path.expanduser("~"), "ROM", EMU_PLATFORMS[platform]["label"])
        if chosen and not os.path.isdir(chosen):    # per esempio un disco scollegato
            raise HTTPException(status_code=409, detail=f"La cartella dei giochi non è disponibile: {chosen}")
        target = os.path.join(root, folder) if folder else root
        if create:
            os.makedirs(target, exist_ok=True)
            if not chosen:
                data.setdefault("settings", {}).setdefault("emulation", {}).setdefault(
                    platform, {})["games_dir"] = os.path.realpath(root)
                save_data(data)
                _configure_emulator(platform, _settings_with_defaults(data), new_folder=True)
    return target


def _rom_target(place, name, size, create=False):
    """Dove andra' il file, dopo aver controllato nome, spazio e doppioni. (percorso, c'e' gia')"""
    if place not in rom_library.places(name, EMU_PLATFORMS):
        raise HTTPException(status_code=400, detail="Questo file non è adatto a quella console.")
    folder = _rom_folder(place, create)
    target = os.path.join(folder, name)
    if os.path.lexists(target):
        if os.path.isfile(target) and os.path.getsize(target) == size:
            return target, True
        raise HTTPException(status_code=409, detail=f"C’è già un altro file di nome “{name}”.")
    existing = folder
    while not os.path.isdir(existing):
        existing = os.path.dirname(existing)
    if shutil.disk_usage(existing).free < size + ROM_FREE_SPACE:
        raise HTTPException(status_code=507, detail="Sul PC non c’è abbastanza spazio libero.")
    return target, False


def _rom_request(token, request):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    tr = _helper_tr(request.headers.get("accept-language", "it"))
    name = rom_library.safe_name(request.query_params.get("filename", ""))
    size = request.query_params.get("size", "")
    if not name:
        raise HTTPException(status_code=400, detail="Rinomina il file: contiene caratteri non ammessi.")
    if not re.fullmatch(r"[1-9]\d{0,14}", size, re.A):
        raise HTTPException(status_code=400, detail="Il file è vuoto.")
    return pair, name, int(size), request.query_params.get("place", "")


@steam_pair_app.post("/rom/check/{token}")
async def helper_check_rom(token: str, request: Request):
    """Prima dell'invio: di quale console e' il gioco e se puo' arrivare. Nel corpo, il suo inizio."""
    _pair, name, size, place = _rom_request(token, request)
    if place:
        _target, exists = _rom_target(place, name, size)
        return {"place": place, "exists": exists}
    head = b""
    async for chunk in request.stream():
        head += chunk
        if len(head) > rom_library.HEAD_BYTES:
            raise HTTPException(status_code=413, detail="Richiesta troppo grande.")
    try:
        place = await asyncio.to_thread(rom_library.recognise, name, head, size, EMU_PLATFORMS)
    except ValueError as exc:
        detail = {"archive": "Estrai prima lo ZIP: questo emulatore non lo legge.",
                  "unsupported": "Non è un gioco per gli emulatori di FEYORA."}[str(exc)]
        raise HTTPException(status_code=400, detail=detail) from exc
    return {"place": place, "choices": [
        {"id": item, "label": rom_library.label(item, EMU_PLATFORMS)}
        for item in rom_library.places(name, EMU_PLATFORMS)]}


@steam_pair_app.post("/rom/upload/{token}")
async def helper_upload_rom(token: str, request: Request):
    pair, name, size, place = _rom_request(token, request)
    broken = HTTPException(status_code=507, detail="Il PC non è riuscito a salvare il file. Controlla il disco e riprova.")
    temporary = ""
    try:
        target, exists = _rom_target(place, name, size, create=True)
        if exists:
            raise HTTPException(status_code=409, detail="C’è già.")
        # Accanto alla destinazione, cosi' alla fine basta rinominarlo; la libreria non lo vede.
        folder = os.path.dirname(target)
        for old in glob.glob(os.path.join(glob.escape(folder), ".feyora-*.part")):
            if time.time() - os.path.getmtime(old) > 24 * 3600:     # PC spento durante un invio
                os.remove(old)
        temporary = os.path.join(folder, f".feyora-{secrets.token_hex(8)}.part")
        received, touched = 0, time.monotonic()
        with open(temporary, "xb") as output:
            async for chunk in request.stream():
                received += len(chunk)
                if received > size:
                    break
                output.write(chunk)
                if time.monotonic() - touched > 30:     # un invio lungo tiene aperta la sessione
                    touched = time.monotonic()
                    _helper_touch(pair)
            output.flush()
            await asyncio.to_thread(os.fsync, output.fileno())
        if received != size:
            raise HTTPException(status_code=400, detail="Il file non è arrivato intero. Riprova.")
        if os.path.lexists(target):
            raise HTTPException(status_code=409, detail="C’è già.")
        os.rename(temporary, target)
        temporary = ""
    except OSError as exc:
        logging.warning("Gioco dal telefono non salvato: %s", exc)
        raise broken from exc
    finally:
        if temporary:
            try:
                os.remove(temporary)
            except OSError:
                pass
    with _steam_setup_lock:
        pair["roms"] = pair.get("roms", 0) + 1
    platform = place.partition("/")[0]
    _folder, executable = await asyncio.to_thread(_emulator_paths, platform)
    emulator = EMU_EXECUTABLES.get(EMU_PLATFORMS[platform]["emulator"], ("DuckStation",))[0]
    label = rom_library.label(place, EMU_PLATFORMS)
    tr = _helper_tr(request.headers.get("accept-language", "it"))
    message = tr("Aggiunto a {label}.", "Added to {label}.").format(label=label)
    missing = rom_library.missing_files(target)
    if place != "retroarch" and rom_library.is_orphan(target, EMU_PLATFORMS[platform]["extensions"]):
        missing = [".cue"]
    if missing:
        message += " " + tr("Servono ancora: {files}.", "Still needed: {files}.").format(
            files=", ".join(missing[:4]))
    elif not executable:
        message += " " + tr("Per giocare installa {emulator} in Gestione emulatori.",
                            "To play, install {emulator} in Manage emulators.").format(emulator=emulator)
    return {"ok": True, "message": message, "complete": not missing}


@steam_pair_app.get("/connect/{token}")
async def steam_pair_home(token: str, request: Request):
    return HTMLResponse(_feyora_helper_page(token, request.headers.get("accept-language", "it")))


@steam_pair_app.post("/epic/start/{token}")
async def epic_helper_start(token: str, request: Request):
    if not _steam_pair_is_current(token):
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta. Genera un nuovo QR da FEYORA.")
    language = request.headers.get("accept-language", "it")
    if epic_account.is_connected():
        message = _helper_tr(language)("Epic è già collegato a FEYORA.", "Epic is already connected to FEYORA.")
        return HTMLResponse(_feyora_helper_page(token, language, message))
    login_url = epic_account.begin_login()
    return HTMLResponse(_feyora_helper_page(token, language, epic_login_url=login_url))


@steam_pair_app.post("/epic/submit/{token}")
async def epic_helper_submit(token: str, request: Request):
    if not _steam_pair_is_current(token):
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta. Genera un nuovo QR da FEYORA.")
    body = await request.body()
    if not body or len(body) > 8192:
        raise HTTPException(status_code=400, detail="Codice di ritorno Epic mancante o troppo lungo.")
    form = urllib.parse.parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
    value = (form.get("callback", [""])[0] or "").strip()
    if not value or len(value) > 4096:
        raise HTTPException(status_code=400, detail="Codice di ritorno Epic non valido.")
    language, failed = request.headers.get("accept-language", "it"), False
    try:
        epic_account.finish_login(value)
        message = _helper_tr(language)("Grande! Epic è collegato a FEYORA.", "Great! Epic is connected to FEYORA.")
    except ValueError as exc:
        message, failed = str(exc), True
    return HTMLResponse(_feyora_helper_page(token, language, message, failed=failed))


@steam_pair_app.get("/login/{token}")
async def steam_pair_login(token: str):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione scaduta")
    callback = f"{pair['base_url']}/callback/{token}"
    params = {
        "openid.ns": "http://specs.openid.net/auth/2.0", "openid.mode": "checkid_setup",
        "openid.return_to": callback, "openid.realm": pair["base_url"],
        "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
        "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
    }
    return RedirectResponse("https://steamcommunity.com/openid/login?" + urllib.parse.urlencode(params), status_code=303)


@steam_pair_app.get("/callback/{token}")
async def steam_pair_callback(token: str, request: Request):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione scaduta")
    params = dict(request.query_params)
    claimed_id = params.get("openid.claimed_id", "")
    identity = params.get("openid.identity", "")
    callback = f"{pair['base_url']}/callback/{token}"
    match = re.fullmatch(r"https?://steamcommunity\.com/openid/id/(\d{17})", claimed_id)
    # Steam's documented OP endpoint is /openid/, but its OpenID response has
    # also used /openid/login. Accept only those two HTTPS endpoints on the
    # official host; all the other OpenID fields remain strictly checked.
    op_endpoint = params.get("openid.op_endpoint", "")
    valid_endpoint = op_endpoint in {
        "https://steamcommunity.com/openid/",
        "https://steamcommunity.com/openid/login",
    }
    if (params.get("openid.mode") != "id_res"
            or not valid_endpoint
            or not match or identity != claimed_id
            or params.get("openid.return_to") != callback):
        return HTMLResponse(_feyora_helper_page(token, request.headers.get("accept-language", "it"),
                                                "Risposta di accesso Steam non valida. Riprova.", failed=True), status_code=400)
    nonce = params.get("openid.response_nonce", "")
    with _steam_setup_lock:
        if not nonce or len(nonce) > 128 or nonce in pair["nonces"]:
            return HTMLResponse(_feyora_helper_page(token, request.headers.get("accept-language", "it"),
                                                    "Questa risposta di accesso è già stata usata.", failed=True), status_code=400)
        pair["nonces"].add(nonce)
    verify = dict(params)
    verify["openid.mode"] = "check_authentication"
    try:
        response = requests.post("https://steamcommunity.com/openid/login", data=verify, timeout=15)
        response.raise_for_status()
        valid = re.search(r"(?:^|\n)is_valid:true(?:\r?$|\n)", response.text, re.M) is not None
    except Exception:
        valid = False
    if not valid:
        return HTMLResponse(_feyora_helper_page(token, request.headers.get("accept-language", "it"),
                                                "Steam non ha confermato l’accesso. Riprova.", failed=True), status_code=400)
    with _steam_setup_lock:
        pair["steam_id"] = match.group(1)
        pair["status"] = "steam_connected"
    return RedirectResponse(f"/connect/{token}", status_code=303)


@steam_pair_app.post("/save-key/{token}")
async def steam_pair_save_key(token: str, request: Request):
    pair = _steam_pair_is_current(token)
    if not pair or pair.get("status") != "steam_connected":
        raise HTTPException(status_code=400, detail="Completa prima l'accesso Steam dal QR.")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(status_code=415, detail="Formato del modulo non valido.")
    body = await request.body()
    if len(body) > 2048:
        raise HTTPException(status_code=413, detail="Modulo troppo grande.")
    form = urllib.parse.parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
    key = (form.get("key") or [""])[0].strip()
    try:
        _steam_setup_apply_key(pair, key)
    except HTTPException as exc:
        return HTMLResponse(_feyora_helper_page(token, request.headers.get("accept-language", "it"), exc.detail,
                                                failed=True),
                            status_code=exc.status_code)
    return RedirectResponse(f"/connect/{token}", status_code=303)


def _helper_socket(fixed=False):
    """Sempre la stessa porta, cosi' basta aprirla una volta nel firewall; se occupata, un'altra."""
    for port in (helper_firewall.PORT,) if fixed else (helper_firewall.PORT, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":     # su Windows permetterebbe a un altro programma di prendersela
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", port))
            sock.listen(8)
            return sock
        except OSError:
            sock.close()
            if fixed or not port:
                raise


def _helper_place():
    """Dove risponde il server: rete di casa e indirizzi, il nome .local per ultimo. None se e' chiuso.

    L'indirizzo del PC puo' cambiare mentre FEYORA e' aperto: si rilegge ogni pochi secondi.
    """
    with _steam_setup_lock:
        running = _helper_running
        if not running:
            return None
        if time.monotonic() - running["checked"] > 5:
            running["ip"], running["network"] = _steam_lan_address()
            running["checked"] = time.monotonic()
        if not running["ip"]:
            return None
        name = socket.gethostname().split(".")[0].lower()
        names = [running["ip"]] + ([f"{name}.local"] if re.fullmatch(r"[a-z0-9-]{1,63}", name)
                                   and name != "localhost" else [])
        return {**running, "urls": [f"http://{item}:{running['port']}" for item in names]}


def _helper_listen(fixed=False):
    """Accende il server per il telefono, se e' spento."""
    global _helper_running
    if _helper_closing:
        _helper_closing.join(timeout=3)     # libera la porta, che va riusata
    with _steam_setup_lock:
        if _helper_running and _helper_running["thread"].is_alive():
            return
        sock = _helper_socket(fixed)
        port = sock.getsockname()[1]
        web = uvicorn.Server(uvicorn.Config(
            steam_pair_app, host="0.0.0.0", port=port, log_config=None, log_level="warning",
            access_log=False, http="h11", ws="none", lifespan="off"))
        thread = threading.Thread(target=web.run, kwargs={"sockets": [sock]}, daemon=True)
        running = {"server": web, "thread": thread, "socket": sock, "port": port,
                   "ip": "", "network": None, "checked": float("-inf")}
        thread.start()
        _helper_running = running
    deadline = time.time() + 5
    while not web.started and thread.is_alive() and time.time() < deadline:
        time.sleep(0.025)
    if not web.started:
        _helper_close()
        raise OSError("server non partito")


def _helper_close():
    global _helper_running, _helper_closing
    with _steam_setup_lock:
        running, _helper_running = _helper_running, None
        if not running:
            return
        _helper_closing = running["thread"]
    # Il socket lo chiude il server mentre finisce: chiuderlo da qui lo farebbe fallire.
    running["server"].should_exit = True
    if not running["thread"].is_alive():
        running["socket"].close()


def _helper_resume():
    """All'accensione: se un telefono e' gia' collegato, deve poter rientrare senza il QR."""
    for _ in range(6):
        if not helper_devices.count():
            return
        try:
            _helper_listen(fixed=True)      # il telefono conosce solo questa porta
            return
        except OSError:                     # il FEYORA di prima si sta ancora chiudendo
            time.sleep(5)
    logging.warning("FEYORA Helper: la porta %s e' occupata, i telefoni non possono rientrare",
                    helper_firewall.PORT)


def _helper_answer(pair):
    url = f"{pair['base_url']}/connect/{pair['token']}#{helper_devices.offer()}"
    qr = segno.make(url)
    return {"ok": True, "url": url,
            "qr_data_uri": qr.png_data_uri(scale=10, border=4, dark="#111827", light="#ffffff"),
            "expires_in": max(0, int(pair["expires"] - time.time())),
            "firewall": bool(helper_firewall.blocker(pair["port"], pair["network"]))}


def _helper_session(section=None):
    """La sessione aperta, o una nuova. section: la scheda chiesta dal PC."""
    global _steam_setup
    with _steam_setup_lock:
        active = _steam_setup
        place = _helper_place()
        if (active and place and active["ip"] == place["ip"] and active["status"] != "complete"
                and active["expires"] - time.time() > 120):
            if section is not None:
                active["section"] = section
            return active
    if active:
        _steam_pair_stop(active["token"], close=False)
    _helper_listen()
    place = _helper_place()
    if not place:
        raise OSError("rete non disponibile")
    saved_settings = _settings_with_defaults(load_data())
    now = time.time()
    pair = {"token": secrets.token_urlsafe(32), "ip": place["ip"], "network": place["network"],
            "port": place["port"], "base_url": place["urls"][0],
            "started": now, "expires": now + HELPER_IDLE_SECONDS, "status": "waiting",
            "steam_id": "", "nonces": set(), "seen": False, "section": section or "",
            "remote_enabled": False,
            "remote_window_started": time.monotonic(), "remote_request_count": 0,
            "existing_accounts": {"steam": bool(saved_settings.get("steam_id")
                                                and saved_settings.get("steam_web_api_key"))},
            "key_attempts": 0, "completed_at": 0}
    with _steam_setup_lock:
        _steam_setup = pair
    _helper_expire(pair["token"])
    return pair


@app.post("/api/steam/setup/start")
def steam_setup_start(payload: Dict[str, Any] = Body(default={})):
    """Apre FEYORA Helper, o ritrova la sessione aperta: il QR gia' scansionato resta valido."""
    if not _steam_lan_address()[0]:
        raise HTTPException(status_code=503, detail="Nessun indirizzo IPv4 locale disponibile. Collega il PC alla stessa rete del telefono.")
    try:
        return _helper_answer(_helper_session(str(payload.get("section") or "")))
    except OSError as exc:
        logging.warning("FEYORA Helper non avviato: %s", exc)
        raise HTTPException(status_code=503, detail="FEYORA Helper non è partito. Controlla le autorizzazioni di rete e riprova.") from exc


@app.get("/api/steam/setup/status")
def steam_setup_status():
    with _steam_setup_lock:
        pair = _steam_setup
        if not pair:
            return {"status": "stopped", "paired": helper_devices.count()}
        return {"status": pair["status"], "paired": helper_devices.count(), "session": pair["started"], "seen": pair["seen"], "restored": pair.get("restored", 0),
                "roms": pair.get("roms", 0), "system_files": pair.get("system_files", 0),
                "expires_in": max(0, int(pair["expires"] - time.time()))}


@app.post("/api/helper/firewall")
def helper_open_firewall():
    """Apre la porta di FEYORA Helper alla sola rete locale: lo chiede l'utente con un tasto."""
    with _steam_setup_lock:
        pair = _steam_setup
    if not pair:
        raise HTTPException(status_code=400, detail="La sessione QR è scaduta. Riprova da FEYORA.")
    port, network = pair["port"], pair["network"]
    name = helper_firewall.blocker(port, network)
    if name and not helper_firewall.allow(port, network):
        return JSONResponse(status_code=409, content={
            "ok": False, "command": helper_firewall.manual_command(name, port, network)})
    return {"ok": True}


@app.post("/api/steam/setup/complete")
def steam_setup_complete(payload: Dict[str, Any] = Body(...)):
    with _steam_setup_lock:
        pair = _steam_setup
    if not pair:
        raise HTTPException(status_code=400, detail="Completa prima l'accesso Steam dal QR.")
    _steam_setup_apply_key(pair, str(payload.get("key") or "").strip())
    return {"ok": True}


def _steam_setup_apply_key(pair, key):
    with _steam_setup_lock:
        if (_steam_setup is not pair or pair["status"] != "steam_connected"
                or time.time() >= pair["expires"]):
            raise HTTPException(status_code=400, detail="Completa prima l'accesso Steam dal QR.")
        pair["key_attempts"] += 1
        attempts = pair["key_attempts"]
        steam_id = pair["steam_id"]
    if attempts > 5:
        _steam_pair_stop(pair["token"])
        raise HTTPException(status_code=429, detail="Troppi tentativi. Avvia una nuova configurazione Steam.")
    if not re.fullmatch(r"[a-fA-F0-9]{32}", key):
        raise HTTPException(status_code=400, detail="La chiave deve contenere 32 caratteri esadecimali.")
    try:
        games = _request_steam_owned_games(key, steam_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Verifica non riuscita. Controlla chiave e privacy dei giochi Steam.")
    data = load_data()
    settings = data.setdefault("settings", {})
    settings["steam_id"] = steam_id
    settings["steam_web_api_key"] = key
    with _steam_setup_lock:
        if (_steam_setup is not pair or pair["status"] != "steam_connected"
                or time.time() >= pair["expires"]):
            raise HTTPException(status_code=400, detail="La sessione QR è scaduta. Riprova da FEYORA.")
        save_data(data)
        cache_manager.put("Metadata", f"steam-owned-games:{steam_id}", games, ttl=300, priority=1)
        pair["status"] = "complete"
        pair["completed_at"] = time.time()


@app.post("/api/steam/setup/stop")
def steam_setup_stop():
    """Chiusa la finestra del QR: se un telefono e' collegato, continua a usare la pagina."""
    helper_devices.withdraw()
    with _steam_setup_lock:
        kept = bool(_steam_setup and _steam_setup["seen"] and _steam_setup["status"] != "complete")
    if not kept:
        _steam_pair_stop()
    return {"ok": True, "kept": kept}


@app.post("/api/helper/forget")
def helper_forget_all():
    """Scollega ogni telefono: per rientrare servira' di nuovo il QR."""
    helper_devices.forget()
    helper_devices.withdraw()
    _steam_pair_stop()
    _helper_close()
    return {"ok": True}


@app.get("/api/steam/library")
def steam_library():
    games = _steam_owned_games()
    installed = {str(g.get("appid")) for g in native_stores.get_provider("steam").installed_games()}
    result = [{"appid": str(g.get("appid", "")), "name": g.get("name") or f"Steam app {g.get('appid')}",
               "playtime_forever": int(g.get("playtime_forever", 0) or 0), "cover_url": g.get("cover_url"),
               "background_url": None}
              for g in games if str(g.get("appid", "")).isdigit() and str(g.get("appid")) not in installed]
    try:
        art = steam_local.details([g["appid"] for g in result])
    except (requests.RequestException, ValueError):
        art = {}
    sizes = steam_appinfo.details(_steam_folder(), [g["appid"] for g in result])
    for game in result:
        found = art.get(game["appid"]) or {}
        game["cover_url"] = game["cover_url"] or found.get("cover")
        game["background_url"] = found.get("background")
        game["size_bytes"] = (sizes.get(game["appid"]) or {}).get("size", 0)
    result.sort(key=lambda g: g["name"].casefold())
    return {"games": result, "total": len(result), "owned_total": len(games)}

@app.post("/api/steam/library/key")
def steam_library_set_key(payload: Dict[str, Any] = Body(...)):
    key = str(payload.get("key") or "").strip()
    data = load_data()
    st = data.setdefault("settings", {})
    steam_id = str(payload.get("steam_id") or st.get("steam_id") or "").strip()
    if steam_id and not re.fullmatch(r"\d{17}", steam_id):
        return {"ok": False, "error": _say("SteamID non valido: inserisci l'ID numerico a 64 bit.")}
    if steam_id:
        st["steam_id"] = steam_id
        save_data(data)
    if not key:
        st["steam_web_api_key"] = ""
        cache_manager.delete("Metadata", f"steam-owned-games:{steam_id}")
        save_data(data)
        return {"ok": True, "enabled": False}
    if not re.fullmatch(r"[a-fA-F0-9]{32}", key):
        return {"ok": False, "error": _say("La chiave Web API Steam deve contenere 32 caratteri esadecimali.")}
    if not steam_id:
        return {"ok": False, "error": _say("Inserisci prima il tuo SteamID a 64 bit e salva il campo.")}
    previous = st.get("steam_web_api_key", "")
    st["steam_web_api_key"] = key
    save_data(data)
    try:
        _steam_owned_games(force=True)
    except HTTPException as exc:
        st["steam_web_api_key"] = previous
        save_data(data)
        return {"ok": False, "error": _say(str(exc.detail))}
    return {"ok": True, "enabled": True}

@app.post("/api/steam/install")
def steam_library_install(payload: Dict[str, Any] = Body(...)):
    """Su Linux Steam scarica da nascosto. Con piu' dischi e senza `place` risponde con la scelta.
    `window` apre invece la finestra ufficiale."""
    appid = str(payload.get("appid", ""))
    if not appid.isdigit():
        raise HTTPException(status_code=400, detail="AppID Steam non valido.")
    owned = _steam_owned_games()
    game = next((g for g in owned if str(g.get("appid")) == appid), None)
    if not game:
        raise HTTPException(status_code=403, detail="Il gioco non risulta posseduto da questo account Steam.")
    steam = native_stores.get_provider("steam")
    if not steam.client_path():
        raise HTTPException(status_code=400, detail="Steam non risulta installato su questo PC.")
    if sys.platform.startswith("linux"):
        try:
            if not payload.get("window"):
                place = payload.get("place")
                choice = installs.request(appid, game.get("name") or f"Steam app {appid}",
                                          None if place is None else str(place))
                return {"ok": choice is None, "background": True, **(choice or {})}
            installs.forget(appid)
        except (installs.InstallError, launch_options.OptionsError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    try:
        _tell_overlay("client")
        _open_uri(steam.install_uri(appid))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Impossibile aprire l'installazione Steam: {exc}")
    return {"ok": True}


@app.get("/api/installs")
def list_installs():
    """I download in corso nei client. Le partite non si disturbano: li' FEYORA non lo chiede."""
    return {"downloads": installs.downloads() if sys.platform.startswith("linux") else []}


@app.post("/api/updates/check")
def check_game_updates():
    """La Home lo chiede quando e' pronta; vale una volta sola per ogni avvio di FEYORA."""
    if (not sys.platform.startswith("linux")
            or _settings_with_defaults(load_data()).get("update_check") is False):
        return {"opened": []}
    try:
        return {"opened": installs.check_updates(bool(hud_controller and hud_controller.has_overlay()))}
    except (installs.InstallError, launch_options.OptionsError, OSError):
        logging.exception("Controllo degli aggiornamenti non avviato")
        return {"opened": []}


@app.post("/api/installs/{action}")
def manage_install(action: str, payload: Dict[str, Any] = Body(...)):
    """open: mostra i download nel client; resume: riavvia il client nascosto, se e' chiuso;
    forget: toglie una richiesta non riuscita. Quelli dell'Xbox FEYORA li comanda da se': anche
    pause, cancel e update."""
    store = payload.get("store")
    if not sys.platform.startswith("linux") or store not in ("steam", "epic", "xbox"):
        raise HTTPException(status_code=404, detail="unsupported")
    if store == "xbox" and payload.get("control"):
        commands = {"pause": nexus_core.pause, "resume": nexus_core.resume, "cancel": nexus_core.cancel,
                    "forget": nexus_core.forget, "update": nexus_core.update}
        if action not in commands:
            raise HTTPException(status_code=404, detail="unsupported")
        try:
            commands[action](str(payload.get("appid") or ""))
        except nexus_core.CoreError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True}
    try:
        if store == "steam" and action == "resume":
            installs.start_steam()
        elif store == "steam" and action == "forget":
            installs.forget(str(payload.get("appid") or ""))
        elif action in ("open", "resume"):
            _tell_overlay("client")
            if store == "steam":
                _open_uri("steam://open/downloads")
            else:
                launcher = scanner.nexus_launcher() if store == "xbox" else scanner._detect_epic_exe()
                if not launcher:
                    raise installs.InstallError("failed")
                if store == "xbox":
                    nexus_core.release()
                host.popen([launcher], close_fds=True)
        else:
            raise HTTPException(status_code=404, detail="unsupported")
    except (installs.InstallError, OSError) as exc:
        raise HTTPException(status_code=409, detail="failed") from exc
    return {"ok": True}


@app.get("/api/epic/library/status")
def epic_library_status():
    state = epic_account.login_status()
    state["connected"] = epic_local.available(scanner._epic_data_dir()) or epic_account.is_connected()
    return state


def _epic_owned_games():
    """L'account collegato a FEYORA, altrimenti la libreria del client installato."""
    local = scanner.epic_owned_games()
    if local is not None and not epic_account.is_connected():
        return local
    try:
        return epic_account.get_owned_games()
    except (ValueError, requests.RequestException):
        if local is None:
            raise
        return local


def _store_libraries(settings):
    """Quali librerie si possono mostrare, con l'account collegato o dal client su questo PC."""
    return {
        "steam_library_enabled": bool(settings.pop("steam_web_api_key", "") and settings.get("steam_id"))
        or steam_local.available(_steam_folder()),
        "epic_library_enabled": epic_local.available(scanner._epic_data_dir()) or epic_account.is_connected(),
        "xbox_library_enabled": xbox_library.available(),
        "nexus_available": bool(scanner.nexus_launcher()),
    }


@app.post("/api/nexus/open")
def nexus_open():
    """Apre Nexus, da cui si installano i giochi Xbox e Game Pass su Linux."""
    launcher = scanner.nexus_launcher()
    if not launcher:
        raise HTTPException(status_code=404, detail="Nexus Launcher non trovato.")
    nexus_core.release()
    _tell_overlay("client")
    host.popen([launcher], close_fds=True)
    return {"ok": True}


@app.get("/api/xbox/library")
def xbox_games():
    try:
        games = xbox_library.owned_games(_store_opts())
    except xbox_library.XboxError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Il catalogo Microsoft non risponde. Riprova tra poco.")
    installed = {product for game in scanner.scan_nexus_games() for product in game["nexus_products"]}
    uninstalled = [game for game in games if game["appid"] not in installed]
    return {"games": uninstalled, "total": len(uninstalled), "owned_total": len(games)}


@app.post("/api/xbox/install")
def xbox_install(payload: Dict[str, Any] = Body(...)):
    """Nexus installa da nascosto, comandato da FEYORA. Se non si puo' (accesso da rinnovare, Nexus
    aperto o cambiato), o con `window`, si apre sulla scheda del gioco."""
    product = str(payload.get("appid") or "")
    command = xbox_library.install_command(product)
    if not command:
        raise HTTPException(status_code=400, detail="Nexus Launcher non trovato o gioco non valido.")
    if not payload.get("window") and nexus_core.available():
        place = payload.get("place")
        try:
            choice = nexus_core.install(product, None if place is None else str(place))
            return {"ok": choice is None, "background": True, **(choice or {})}
        except nexus_core.CoreError as exc:
            if not exc.window:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
    nexus_core.release()
    _tell_overlay("client")
    host.popen(command, close_fds=True)
    return {"ok": True}


@app.get("/api/epic/library")
def epic_library():
    try:
        games = _epic_owned_games()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Epic non ha restituito la libreria. Riprova tra poco.")
    installed = {str(game.get("app_name") or str(game.get("id", "")).removeprefix("epic_")).split(":")[-1]
                 for game in native_stores.get_provider("epic").installed_games()}
    sizes = installs.epic_sizes(scanner._epic_data_dir())
    uninstalled = [{**game, "size_bytes": sizes.get(
        f"{game.get('namespace')}:{game.get('catalog_item_id')}:{game.get('appid')}", {}).get("size", 0)}
        for game in games if str(game.get("appid")) not in installed]
    return {"games": uninstalled, "total": len(uninstalled), "owned_total": len(games)}


@app.post("/api/epic/install")
def epic_library_install(payload: Dict[str, Any] = Body(...)):
    app_name = str(payload.get("appid") or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,160}", app_name):
        raise HTTPException(status_code=400, detail="ID gioco Epic non valido.")
    try:
        games = _epic_owned_games()
    except Exception:
        raise HTTPException(status_code=502, detail="Non riesco a verificare la libreria Epic. Riprova.")
    game = next((item for item in games if item.get("appid") == app_name), None)
    if not game:
        raise HTTPException(status_code=403, detail="Il gioco non risulta nella libreria Epic collegata.")
    epic = native_stores.get_provider("epic")
    if not epic.client_path():
        raise HTTPException(status_code=400, detail="Epic Games Launcher non risulta installato su questo PC.")
    try:
        namespace = str(game.get("namespace") or "")
        item_id = str(game.get("catalog_item_id") or "")
        launch_id = f"{namespace}:{item_id}:{app_name}" if namespace and item_id else app_name
        _tell_overlay("client")
        _open_uri(epic.install_uri(launch_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Impossibile aprire Epic Games Launcher: {exc}")
    return {"ok": True}


@app.post("/api/epic/library/disconnect")
def epic_library_disconnect():
    epic_account.disconnect()
    return {"ok": True}

@app.post("/api/favorite")
def toggle_favorite(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    if not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")
    
    data = load_data()
    favs = set(data.get("favorites", []))
    
    is_fav = payload.get("favorite")
    if is_fav is None:
        if game_id in favs:
            favs.remove(game_id)
            is_fav = False
        else:
            favs.add(game_id)
            is_fav = True
    else:
        if is_fav:
            favs.add(game_id)
        else:
            favs.discard(game_id)
            
    data["favorites"] = list(favs)
    save_data(data)
    return {"status": "ok", "id": game_id, "is_fav": is_fav}

@app.post("/api/game/hide")
def hide_game(payload: Dict[str, Any] = Body(...)):
    """Toglie un gioco dalle schede, o lo rimette. Non disinstalla nulla."""
    game_id = payload.get("id")
    if not isinstance(game_id, str) or not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")
    data = load_data()
    hidden = [item for item in data.get("hidden_games", []) if item != game_id]
    if payload.get("hidden"):
        hidden.append(game_id)
    data["hidden_games"] = hidden
    save_data(data)
    return {"status": "ok", "id": game_id, "is_hidden": bool(payload.get("hidden"))}


# ==================== PARAMETRI DI AVVIO (Linux) ====================
def _options_game(game_id):
    game = next((item for item in cached_games if item["id"] == game_id), None)
    if (not game or not sys.platform.startswith("linux")
            or game.get("category") not in launch_options.STORES):
        raise HTTPException(status_code=404, detail="unsupported")
    steam, libraries = scanner.get_steam_libraries()
    return game, {"steam": steam or "", "epic": scanner._epic_data_dir(),
                  "nexus": str(scanner._nexus_profile_dir() or "")}, libraries


@app.get("/api/game/options")
def game_options(id: str = Query(..., max_length=300)):
    game, folders, libraries = _options_game(id)
    try:
        return launch_options.state(game, folders, libraries)
    except launch_options.OptionsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/game/options")
def set_game_options(payload: Dict[str, Any] = Body(...)):
    """close: l'utente ha visto che Steam verra' chiuso."""
    game, folders, libraries = _options_game(payload.get("id"))
    wanted, proton = payload.get("toggles") or {}, payload.get("proton")
    if (not isinstance(wanted, dict) or not all(isinstance(on, bool) for on in wanted.values())
            or not (proton is None or isinstance(proton, str))):
        raise HTTPException(status_code=400, detail="failed")
    try:
        launch_options.apply(game, folders, wanted, proton, bool(payload.get("close")), libraries)
        logging.info("Parametri di avvio cambiati: %s", game["id"])
        return launch_options.state(game, folders, libraries)
    except launch_options.OptionsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# ==================== VERSIONI DI PROTON (Linux) ====================
def _steam_for_proton():
    if not sys.platform.startswith("linux"):
        raise HTTPException(status_code=404, detail="unsupported")
    return scanner.get_steam_libraries()


@app.get("/api/proton")
def proton_state():
    try:
        return proton_tools.state(*_steam_for_proton())
    except launch_options.OptionsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/proton/latest")
def proton_latest(refresh: bool = False):
    _steam_for_proton()
    return {"latest": [{key: item[key] for key in ("source", "label", "version", "size")}
                       for item in proton_tools.latest(refresh)]}


@app.post("/api/proton/{action}")
def proton_action(action: str, payload: Dict[str, Any] = Body(...)):
    """install {source}, remove {name}, move {name, close}: close e' il consenso a chiudere Steam."""
    steam, _libraries = _steam_for_proton()
    name = str(payload.get("source" if action == "install" else "name") or "")
    try:
        if action == "install" and name in proton_tools.SOURCES:
            result = {"name": proton_tools.install(steam, name)}
        elif action == "remove":
            proton_tools.remove(steam, name)
            result = {}
        elif action == "move":
            result = proton_tools.move(steam, name, bool(payload.get("close")))
        else:
            raise HTTPException(status_code=404, detail="unsupported")
    except (proton_tools.ProtonError, launch_options.OptionsError) as exc:
        logging.warning("Proton, %s %s: %s", action, name, exc.__cause__ or exc)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    logging.info("Proton, %s: %s", action, name)
    return {"ok": True, **result}


# ==================== CATTURE ====================
def _screenshot_response(name, small):
    source = screenshots.path(name)
    if not source:
        raise HTTPException(status_code=404, detail="Immagine non trovata")
    if not small:
        return FileResponse(source, media_type="image/png")
    category, bounds = _IMAGE_PRESETS["screenshot"]
    stat = os.stat(source)
    try:
        path, _ = cache_manager.get_file_or_load(
            category, ("screenshot", name, stat.st_mtime_ns, stat.st_size), None,
            lambda: _resize_image(source, bounds))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Impossibile elaborare questa immagine") from exc
    return FileResponse(path, media_type="image/webp")


@app.get("/api/screenshots")
def list_screenshots():
    return {"items": screenshots.listing(), "folder": screenshots.folder()}


@app.get("/api/screenshots/image")
def screenshot_image(name: str = Query(..., max_length=255), small: bool = False):
    return _screenshot_response(name, small)


@app.post("/api/screenshots/trash")
def trash_screenshot(payload: Dict[str, Any] = Body(...)):
    if not screenshots.trash(str(payload.get("name") or "")):
        raise HTTPException(status_code=500, detail="Cattura non spostata nel cestino")
    return {"ok": True}


def _prism_launch(game, wanted):
    """(gioco, comando, ambiente) dell'istanza scelta, o dell'ultima giocata."""
    instance = next((item for item in game["instances"] if item["id"] == wanted), None)
    if wanted and not instance:
        raise HTTPException(status_code=404, detail="prism_gone")
    instance = instance or game["instances"][0]
    environment = None
    if session.gamescope() or session.legacy():
        if session.gamescope() and prism_local.open_elsewhere():
            raise HTTPException(status_code=409, detail="prism_open")
        # Prism e Minecraft altrimenti cercano prima Wayland, che qui non c'e'.
        environment = {**os.environ, "XDG_SESSION_TYPE": "x11"}
    # Il tempo si misura sui processi di questa istanza.
    return ({**game, "install_path": instance["folder"]}, prism_local.command(instance),
            environment)


def _tell_overlay(event):
    """Falso se non c'e'. "quiet": un client si apre nascosto e deve restarlo; "launch": parte un gioco, e l'overlay, che vede le finestre e i
    fotogrammi, tiene dietro i client; "app": parte un programma; "client": se ne apre uno per
    installare; "player": si apre il lettore musicale, dietro."""
    if sys.platform.startswith("linux") and hud_controller and hud_controller.has_overlay():
        try:
            hud_controller.remote({"type": event})
            return True
        except (OSError, RuntimeError, ValueError):
            logging.warning("L'overlay non ha ricevuto l'avviso %s", event, exc_info=True)
    return False


installs.before_hidden_start = lambda: _tell_overlay("quiet")


@app.get("/api/launch/state")
def get_launch_state():
    """watched: qualcuno guarda le finestre. Senza, la pagina puo' solo aspettare."""
    return {**launch_state.read(), "watched": bool(
        sys.platform.startswith("linux") and hud_controller and hud_controller.has_overlay())}


@app.post("/api/launch/started")
def set_launch_started(sure: bool = False):
    return {"accepted": launch_state.started(sure)}


@app.post("/api/launch")
def launch_game(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    if not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")

    game = None
    data = load_data()
    for g in cached_games + data.get("custom_games", []):
        if g["id"] == game_id:
            game = g
            break

    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    launch_cmd = game.get("launch_cmd")
    launch_exe = game.get("launch_exe")
    hud_enabled = (
        sys.platform.startswith("linux")
        and bool(_settings_with_defaults(data).get("hud_enabled"))
    )
    hud_warning = None

    # For store games, derive launch commands from the provider contract rather
    # than trusting a URI copied from library metadata.
    if game.get("category") in ("steam", "epic"):
        try:
            launch_cmd = native_stores.get_provider(game["category"]).launch_uri(game)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    
    if game.get("category") == "prism":
        game, prism_command, prism_environment = _prism_launch(game, payload.get("instance"))

    try:
        if game.get("category") == "prism":
            hud_warning = _start_game_process(prism_command, hud_enabled=hud_enabled,
                                              environment=prism_environment)
            launch_cmd = " ".join(prism_command)
        elif game.get("category") == "nexus":
            nexus_core.release()        # il profilo di Nexus serve al gioco; il download riprende dopo
            if hud_enabled:
                hud_warning = _start_game_process(
                    _nexus_game_command(game), hud_enabled=True)
            else:
                _start_nexus_game(game)
            launch_cmd = f"Nexus --launch-game {game['nexus_game_id']}"
        elif launch_cmd:
            if game.get("category") == "steam" and sys.platform.startswith("linux"):
                steam_exe = scanner._detect_steam_exe()
                if steam_exe:
                    command = [steam_exe, "-silent", "-applaunch", str(game["appid"])]
                    logging.info(
                        "Steam launch: id=%s appid=%s name=%r gamescope=%s "
                        "vulkan_hud=%s method=direct command=%r",
                        game_id,
                        game.get("appid"),
                        game.get("name"),
                        (os.environ.get("FEYORA_GAMESCOPE_SESSION") == "1"
                         or hud_enabled),
                        hud_enabled,
                        command,
                    )
                    try:
                        hud_warning = _start_game_process(
                            command, hud_enabled=hud_enabled, steam_launch=True)
                        logging.info(
                            "Steam launch process started: id=%s",
                            game_id,
                        )
                    except Exception:
                        logging.exception(
                            "Steam direct launch failed: id=%s appid=%s",
                            game_id,
                            game.get("appid"),
                        )
                        raise
                else:
                    logging.info(
                        "Steam launch: id=%s appid=%s name=%r gamescope=%s "
                        "vulkan_hud=%s method=xdg-open uri=%s",
                        game_id,
                        game.get("appid"),
                        game.get("name"),
                        (os.environ.get("FEYORA_GAMESCOPE_SESSION") == "1"
                         or hud_enabled),
                        hud_enabled,
                        launch_cmd,
                    )
                    if hud_enabled:
                        hud_warning = _start_game_process(
                            ["xdg-open", launch_cmd], hud_enabled=True,
                            steam_launch=True, uri_launch=True)
                    else:
                        _open_uri(launch_cmd)
            else:
                if hud_enabled:
                    hud_warning = _start_game_process(
                        ["xdg-open", launch_cmd], hud_enabled=True,
                        uri_launch=True)
                else:
                    _open_uri(launch_cmd)
        elif game.get("desktop_id"):
            command, folder = desktop_apps.command(game["desktop_id"])
            hud_warning = _start_game_process(command, hud_enabled=hud_enabled, cwd=folder)
            game = {**game, "launch_exe": desktop_apps.tracked_program(command)}
            launch_cmd = game["name"]
        elif launch_exe and os.path.exists(launch_exe):
            if game.get("source") == "Custom":
                if sys.platform.startswith("linux"):
                    hud_warning = _start_game_process(
                        [launch_exe], hud_enabled=hud_enabled,
                        cwd=os.path.dirname(launch_exe) or None)
                else:
                    _start_file(launch_exe)
            else:
                hud_warning = _start_game_process(
                    [launch_exe], hud_enabled=hud_enabled,
                    cwd=os.path.dirname(launch_exe) or None)
        else:
            raise Exception("No valid executable or launch URI found")

        cache_manager.set_game_mode(True)
        launch_state.begin(game)
        _tell_overlay("app" if game.get("category") == "apps" or game.get("desktop_id")
                      else "launch")

        # Record play statistics only after the launcher accepted the request.
        now_ts = time.time()
        data.setdefault("last_played", {})[game_id] = now_ts
        save_data(data)
        if game.get("category") != "apps":
            playtime_tracker.track(
                game, lambda seconds: _add_playtime(game_id, seconds),
                cover=((data.get("custom_covers") or {}).get(game_id) or game.get("poster_url")
                       or (data.get("sgdb_cache", {}).get(game_id) or {}).get("cover")))
            
        result = {
            "status": "launched",
            "name": game.get("name"),
            "source": game.get("source"),
            "cmd": launch_cmd or launch_exe,
            "last_played": now_ts
        }
        if hud_warning:
            result["hud_warning"] = hud_warning
        return result
    except Exception as e:
        print("Launch failed:", e)
        raise HTTPException(status_code=500, detail=f"Failed to launch game: {str(e)}")

# ==================== COVER CUSTOMIZATION APIS ====================

@app.get("/api/game/covers")
def get_game_cover_options(id: str = Query(...), q: str = Query("", max_length=120)):
    data = load_data()
    custom_covers = data.get("custom_covers", {})
    
    target_game = None
    for g in cached_games + data.get("custom_games", []):
        if g["id"] == id:
            target_game = g
            break
    if not target_game:
        target_game = _emulator_game_by_id(data, id)
            
    if not target_game:
        raise HTTPException(status_code=404, detail="Game not found")
        
    game_name = target_game["name"]
    appid = target_game.get("appid")
    
    settings = _settings_with_defaults(data)
    wide = settings.get("tile_layout") == "landscape"
    if q.strip():       # titolo scritto dall'utente
        suggestions, background_suggestions = artwork.search(
            q.strip(), settings.get("sgdb_key"), wide, _image_size)
    else:
        suggestions, background_suggestions = artwork.suggestions(
            {**target_game, "name": re.sub(r" \(\d+\)$", "", game_name)}, settings.get("sgdb_key"),
            (data.get("sgdb_cache", {}).get(id) or {}).get("gid"), wide, _image_size)

    current_cover = custom_covers.get(id) or target_game.get("poster_url")
    current_background = data.get("custom_backgrounds", {}).get(id) or target_game.get("banner_url")
    is_custom = bool(custom_covers.get(id))
    # Look up original poster from cached_games
    default_cover = target_game.get("poster_url")
    for cg in cached_games:
        if cg["id"] == id:
            default_cover = cg.get("poster_url")
            break
    if not default_cover and appid:
        default_cover = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg"

    return {
        "id": id,
        "name": game_name,
        "current_cover": current_cover,
        "cover_position": data.get("cover_positions", {}).get(id, {"x": 50, "y": 50}),
        "is_custom": is_custom,
        "default_cover": default_cover,
        "current_background": current_background,
        "default_background": target_game.get("banner_url"),
        "art_style": target_game.get("art_style"),
        "palette": target_game.get("palette"),
        "suggestions": suggestions,
        "background_suggestions": background_suggestions
    }

@app.post("/api/game/covers/google")
def open_google_images(payload: Dict[str, Any] = Body(...)):
    """Google Immagini nel browser, dove non si puo' aprire dentro FEYORA (Windows)."""
    query, kind = str(payload.get("query") or "").strip()[:120], payload.get("kind")
    if not query or kind not in image_search.KINDS:
        raise HTTPException(status_code=400, detail="Ricerca non valida")
    try:
        _open_uri(image_search.search_url(query, kind, str(payload.get("lang") or "it")[:2]))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Browser non disponibile") from exc
    return {"ok": True}

@app.post("/api/game/cover")
def set_game_cover(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    cover_url = payload.get("cover_url")
    if not game_id or not cover_url:
        raise HTTPException(status_code=400, detail="Missing game id or cover_url")
        
    data = load_data()
    data.setdefault("custom_covers", {})[game_id] = cover_url.strip()
    save_data(data)
    return {"status": "ok", "id": game_id, "cover_url": cover_url}


@app.post("/api/game/cover/position")
def set_game_cover_position(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    if not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")
    try:
        x = max(0, min(100, float(payload.get("x", 50))))
        y = max(0, min(100, float(payload.get("y", 25))))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid cover position")
    data = load_data()
    data.setdefault("cover_positions", {})[game_id] = {"x": x, "y": y}
    save_data(data)
    return {"status": "ok", "id": game_id, "cover_position": {"x": x, "y": y}}


@app.post("/api/game/background")
def set_game_background(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    background_url = payload.get("background_url")
    if not game_id or not background_url:
        raise HTTPException(status_code=400, detail="Missing game id or background_url")
    data = load_data()
    data.setdefault("custom_backgrounds", {})[game_id] = background_url.strip()
    save_data(data)
    return {"status": "ok", "id": game_id, "background_url": background_url}

@app.post("/api/game/cover/reset")
def reset_game_cover(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    if not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")
        
    data = load_data()
    if "custom_covers" in data and game_id in data["custom_covers"]:
        del data["custom_covers"][game_id]
    data.setdefault("cover_positions", {}).pop(game_id, None)
    save_data(data)

    default_cover = None
    for g in cached_games + data.get("custom_games", []):
        if g["id"] == game_id:
            default_cover = g.get("poster_url")
            break
    if default_cover is None:
        emu_game = _emulator_game_by_id(data, game_id)
        if emu_game:
            default_cover = (data.get("sgdb_cache", {}).get(game_id) or {}).get("cover")

    return {"status": "ok", "id": game_id, "default_cover": default_cover}


@app.post("/api/game/background/reset")
def reset_game_background(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    if not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")
    data = load_data()
    data.setdefault("custom_backgrounds", {}).pop(game_id, None)
    save_data(data)
    default_background = None
    for g in cached_games + data.get("custom_games", []):
        if g["id"] == game_id:
            default_background = g.get("banner_url")
            break
    if default_background is None:
        emu_game = _emulator_game_by_id(data, game_id)
        if emu_game:
            default_background = (data.get("sgdb_cache", {}).get(game_id) or {}).get("background")
    return {"status": "ok", "id": game_id, "default_background": default_background}

@app.post("/api/game/cover/browse")
def browse_game_cover(payload: Dict[str, Any] = Body(...)):
    game_id = payload.get("id")
    kind = payload.get("kind", "cover")
    if not game_id:
        raise HTTPException(status_code=400, detail="Missing game id")
        
    file_path = None
    try:
        if file_dialog_hook is not None:
            # Finestra di dialogo nativa di pywebview (impostata da main.py)
            file_path = file_dialog_hook("image")
        else:
            # Fallback per l'esecuzione diretta di server.py senza finestra
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            root.update()
            try:
                file_path = filedialog.askopenfilename(
                    title="Seleziona un'immagine per il gioco",
                    filetypes=[
                        ("File Immagine", "*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.gif"),
                        ("Tutti i file", "*.*")
                    ]
                )
            finally:
                try:
                    root.destroy()
                except Exception:
                    pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"File dialog error: {e}")
        
    if not file_path or not os.path.exists(file_path):
        return {"status": "cancelled"}
        
    ext = os.path.splitext(file_path)[1].lower() or ".jpg"
    filename = f"{game_id}_{int(time.time())}{ext}"
    dest = os.path.join(COVERS_DIR, filename)
    shutil.copy2(file_path, dest)
    
    local_url = f"/covers/{filename}"
    data = load_data()
    if kind == "background":
        data.setdefault("custom_backgrounds", {})[game_id] = local_url
    else:
        data.setdefault("custom_covers", {})[game_id] = local_url
    save_data(data)
    return {
        "status": "ok",
        "id": game_id,
        "background_url" if kind == "background" else "cover_url": local_url,
    }

# ==================================================================

@app.get("/api/stats")
def get_stats():
    data = load_data()
    games = cached_games + data.get("custom_games", [])
    favs = set(data.get("favorites", []))
    playtimes = data.get("playtime", {})
    last_played = data.get("last_played", {})
    custom_covers = data.get("custom_covers", {})
    
    total_hours = sum(playtimes.values())
    source_hours = {"Steam": 0, "Epic Games": 0, "Custom": 0}
    for g in games:
        src = g.get("source", "Custom")
        h = playtimes.get(g["id"], 0)
        if src in source_hours:
            source_hours[src] += h
        else:
            source_hours[src] = h
            
    recent = []
    for g in games:
        lp = last_played.get(g["id"], g.get("last_played", 0))
        if lp > 0:
            cover = custom_covers.get(g["id"]) or g.get("poster_url")
            recent.append({
                "id": g["id"],
                "name": g["name"],
                "source": g.get("source"),
                "last_played": lp,
                "poster_url": cover,
                "art_style": g.get("art_style"),
                "palette": g.get("palette")
            })
    recent.sort(key=lambda x: x["last_played"], reverse=True)
    
    return {
        "total_games": len(games),
        "total_favorites": len(favs),
        "total_hours": round(total_hours, 1),
        "source_hours": source_hours,
        "recent_games": recent[:5]
    }

@app.get("/api/telemetry")
def get_telemetry():
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory()
        return {
            "cpu_percent": round(cpu, 1),
            "ram_percent": round(ram.percent, 1),
            "ram_used_gb": round(ram.used / (1024**3), 1),
            "ram_total_gb": round(ram.total / (1024**3), 1)
        }
    except Exception:
        return {
            "cpu_percent": 15.0,
            "ram_percent": 40.0,
            "ram_used_gb": 6.5,
            "ram_total_gb": 16.0
        }

# ---------------------------------------------------------------------------
# Media (Spotify & co.) tramite Windows "Global System Media Transport Controls"
# Richiede:  pip install winrt-runtime winrt-Windows.Media.Control
#            winrt-Windows.Storage.Streams winrt-Windows.Foundation
#            winrt-Windows.Foundation.Collections
# Se i pacchetti mancano (o non sei su Windows) il widget mostra "non disponibile".
# ---------------------------------------------------------------------------
_thumb_cache: Dict[str, Any] = {"key": None, "path": None, "mime": "image/jpeg"}

async def _media_session():
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    )
    mgr = await MediaManager.request_async()
    for s in mgr.get_sessions():
        if "spotify" in (s.source_app_user_model_id or "").lower():
            return s
    # This widget is specifically for Spotify. Do not fall back to the
    # current Windows media session: FEYORA's ambient audio is also exposed
    # by WebView2 and must not appear as a track in the bottom player.
    return None

_linux_players = None


def _linux_media():
    """Il lettore musicale aperto (MPRIS); browser e musica di FEYORA restano fuori."""
    global _linux_players
    import gamescope_media
    if _linux_players is None:
        _linux_players = gamescope_media.MediaPlayers({}, lambda: None)
    # Vale la scelta fatta nell'overlay.
    chosen = gamescope_media.read_json(os.path.join(paths.DATA_DIR, "overlay_preferences.json"))
    _linux_players.preferences = chosen
    player = _linux_players.current(
        [item for item in _linux_players.open_players() if item["dedicated"]])
    return _linux_players, player


def _linux_media_state():
    try:
        _players, player = _linux_media()
    except Exception as exc:
        return {"available": False, "reason": type(exc).__name__}
    if player is None or not player["title"]:
        _thumb_cache.update(key=None, path=None, mime="image/jpeg")
        return {"available": True, "active": False}
    key = f"{player['artist']}|{player['title']}|{player['art']}"
    if _thumb_cache["key"] != key:
        _thumb_cache.update(key=key, path=_linux_cover(player["art"], key), mime="image/webp")
    return {"available": True, "active": True, "app": player["name"], "title": player["title"],
            "artist": player["artist"], "album": "", "playing": player["playing"],
            "position": player["position"], "duration": player["length"],
            "has_thumb": bool(_thumb_cache["path"]), "key": key}


def _linux_cover(source, key):
    if not source:
        return None
    import gamescope_media
    cached = cache_manager.get_file("Widgets", f"media-thumb:{key}")
    if cached:
        return cached[0]
    try:
        image, extension = _resize_image(gamescope_media._read(source), (300, 300))
        return cache_manager.put_file("Widgets", f"media-thumb:{key}", image, extension)
    except Exception as exc:
        logging.info("Copertina del brano non leggibile: %s", exc)
        return None


@app.get("/api/media")
async def get_media():
    if sys.platform.startswith("linux"):
        return await asyncio.to_thread(_linux_media_state)
    try:
        sess = await _media_session()
    except Exception as e:
        return {"available": False, "reason": f"{type(e).__name__}"}
    if sess is None:
        _thumb_cache.update(key=None, path=None, mime="image/jpeg")
        return {"available": True, "active": False}
    try:
        props = await sess.try_get_media_properties_async()
        pb = sess.get_playback_info()
        tl = sess.get_timeline_properties()
        key = f"{props.artist}|{props.album_title}|{props.title}"
        if _thumb_cache["key"] != key:
            _thumb_cache.update(key=key, path=None, mime="image/jpeg")
            cached_thumb = cache_manager.get_file("Widgets", f"spotify-thumb:{key}")
            if cached_thumb:
                suffix = cached_thumb[1].lower()
                mime = "image/webp" if suffix == "webp" else "image/png" if suffix == "png" else "image/jpeg"
                _thumb_cache.update(path=cached_thumb[0], mime=mime)
        if props.thumbnail is not None and not _thumb_cache.get("path"):
            try:
                from winrt.windows.storage.streams import Buffer, InputStreamOptions
                stream = await props.thumbnail.open_read_async()
                buf = Buffer(stream.size)
                await stream.read_async(buf, stream.size, InputStreamOptions.READ_AHEAD)
                raw = bytes(memoryview(buf))
                content_type = stream.content_type or "image/jpeg"
                suffix = "png" if "png" in content_type else "webp" if "webp" in content_type else "jpg"
                path = cache_manager.put_file("Widgets", f"spotify-thumb:{key}", raw, suffix)
                _thumb_cache.update(path=path, mime=content_type)
            except Exception:
                _thumb_cache.update(path=None)
        is_playing = False
        try:
            if pb and hasattr(pb, 'playback_status'):
                is_playing = int(pb.playback_status) == 4
        except Exception:
            pass

        pos_sec = 0.0
        dur_sec = 0.0
        try:
            if tl and hasattr(tl, 'position') and tl.position:
                pos_sec = tl.position.total_seconds()
            if tl and hasattr(tl, 'end_time') and tl.end_time:
                dur_sec = tl.end_time.total_seconds()
        except Exception:
            pass

        return {
            "available": True,
            "active": True,
            "app": (sess.source_app_user_model_id or "").replace(".exe", ""),
            "title": props.title or "",
            "artist": props.artist or "",
            "album": props.album_title or "",
            "playing": is_playing,
            "position": pos_sec,
            "duration": dur_sec,
            "has_thumb": bool(_thumb_cache.get("path")) and _thumb_cache["key"] == key,
            "key": key,
        }
    except Exception as e:
        return {"available": True, "active": False, "reason": f"{type(e).__name__}"}

@app.get("/api/media/thumb")
def get_media_thumb():
    from fastapi.responses import Response
    cached = _thumb_cache.get("path")
    if not cached or not os.path.isfile(cached):
        return Response(status_code=404)
    return FileResponse(cached, media_type=_thumb_cache["mime"], headers={"Cache-Control": "private, max-age=3600"})


@app.post("/api/media/idle")
def release_media_thumbnail():
    _thumb_cache.update(key=None, path=None, mime="image/jpeg")
    return {"ok": True}

@app.post("/api/media/control")
async def media_control(payload: Dict[str, Any] = Body(...)):
    cmd = payload.get("cmd")
    if sys.platform.startswith("linux"):
        method = {"toggle": "PlayPause", "next": "Next", "prev": "Previous"}.get(cmd)
        try:
            players, player = await asyncio.to_thread(_linux_media)
            if not method or player is None:
                return {"ok": False}
            await asyncio.to_thread(players.control, method, player)
            return {"ok": True}
        except Exception:
            return {"ok": False}
    try:
        sess = await _media_session()
        if sess is None:
            return {"ok": False}
        if cmd == "toggle":
            await sess.try_toggle_play_pause_async()
        elif cmd == "next":
            await sess.try_skip_next_async()
        elif cmd == "prev":
            await sess.try_skip_previous_async()
        else:
            return {"ok": False}
        return {"ok": True}
    except Exception:
        return {"ok": False}

OPEN_HOSTS = {
    "store.steampowered.com", "steamcommunity.com",
    "store.epicgames.com", "epicgames.com", "www.epicgames.com",
    "xbox.com", "www.xbox.com", "www.instant-gaming.com",
    "microsoft.com", "www.microsoft.com", "apps.microsoft.com",
    "discord.com",
}

@app.post("/api/launcher/install")
def install_launcher(payload: Dict[str, Any] = Body(...)):
    """Installa un launcher mancante, o aggiorna Nexus; dove non si puo' apre la pagina ufficiale."""
    key = str(payload.get("launcher") or "").lower()
    if launchers:
        if key == "nexus":
            nexus_core.release()
        try:
            page = launchers.install(key)
            if page:
                _open_uri(page)
        except (launchers.LauncherError, OSError) as exc:
            code = str(exc) if isinstance(exc, launchers.LauncherError) else "failed"
            raise HTTPException(status_code=409, detail=code) from exc
        return {"ok": True, "launcher": key, "page": bool(page)}
    url = scanner.LAUNCHER_INSTALLERS.get(key)
    if not url:
        raise HTTPException(status_code=400, detail="Launcher non supportato")
    detected = next((item for item in scanner.scan_default_launchers() if item.get("launcher_key") == key), None)
    if detected and not detected.get("launcher_missing"):
        raise HTTPException(status_code=409, detail="Launcher già installato")
    try:
        _open_uri(url)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Impossibile aprire il download: {e}")
    return {"ok": True, "launcher": key, "page": True}


@app.get("/api/launchers")
def launchers_state(check: bool = False, force: bool = False):
    """Steam, Epic e Nexus: presenza, versione e aggiornamenti. Vuoto su Windows, dove si aggiornano da soli."""
    if not launchers:
        return {"launchers": []}
    if check:
        launchers.check_updates(force)
    return {"launchers": launchers.state()}


# ---------------------------------------------------------------- configurazione iniziale (Linux)
def _setup(action, *arguments):
    if not system_setup:
        raise HTTPException(status_code=404, detail="unsupported")
    try:
        return action(*arguments)
    except (system_setup.SetupError, OSError) as exc:
        detail = str(exc) if isinstance(exc, system_setup.SetupError) else "failed"
        raise HTTPException(status_code=409, detail=detail) from exc


@app.get("/api/setup/clock")
def setup_clock():
    return _setup(lambda: {**system_setup.clock(), "zones": system_setup.zones()})


@app.post("/api/setup/clock")
def set_setup_clock(payload: Dict[str, Any] = Body(...)):
    """zone, auto, moment ("2027-01-31 20:45"): il sistema chiede la password una volta sola."""
    return _setup(lambda: system_setup.set_clock(payload.get("zone"), payload.get("auto"), payload.get("moment")))


@app.get("/api/setup/keyboard")
def setup_keyboard():
    return _setup(lambda: system_setup.keyboard())


@app.post("/api/setup/keyboard")
def set_setup_keyboard(payload: Dict[str, Any] = Body(...)):
    """Vale dalla prossima apertura: Gamescope legge la tastiera soltanto quando parte."""
    _setup(lambda: system_setup.set_keyboard(str(payload.get("layout") or "")))
    return {"ok": True}


@app.get("/api/setup/stores")
def setup_stores():
    signed = _setup(lambda: system_setup.signed_in())
    return {"stores": [{**row, "signed": row["installed"] and signed[row["id"]]} for row in launchers.state()]}


@app.get("/api/setup/install")
def setup_install_state():
    return {"started": _setup(lambda: system_setup.package_work_started())}


@app.post("/api/setup/install")
def setup_install(payload: Dict[str, Any] = Body(...)):
    """Steam ed Epic insieme, con una sola password."""
    if not launchers:
        raise HTTPException(status_code=404, detail="unsupported")
    try:
        launchers.install_all([str(key) for key in payload.get("stores") or []])
    except (launchers.LauncherError, OSError) as exc:
        detail = str(exc) if isinstance(exc, launchers.LauncherError) else "failed"
        raise HTTPException(status_code=409, detail=detail) from exc
    return {"ok": True}


@app.post("/api/setup/signin")
def setup_signin(payload: Dict[str, Any] = Body(...)):
    """Apre il client: l'accesso si fa nella sua finestra, FEYORA non lo vede."""
    store_key = str(payload.get("store") or "")
    program = launchers.program(store_key) if launchers and store_key in launchers.CLIENTS else None
    if not program:
        raise HTTPException(status_code=409, detail="failed")
    if store_key == "nexus":
        nexus_core.release()
    _tell_overlay("client")
    try:
        host.popen([program], close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise HTTPException(status_code=502, detail="failed") from exc
    return {"ok": True}


@app.get("/api/discord")
def discord_status():
    """Che cosa mostra la finestra Discord.

    "inside": Discord si apre dentro FEYORA; "place": dov'e' adesso; "social": c'e' l'elenco
    amici, che richiede il Discord Social SDK.
    """
    found = discord_presence.client()
    inside = _discord_inside()
    place = None if discord_presence.WINDOWS else discord_presence.place()
    user = discord_activity.user
    game = playtime_tracker.playing()
    return {"client": found[0] if found else None,
            "running": bool(user or place) or discord_presence.WINDOWS and discord_presence.running(),
            "inside": inside, "place": place,
            "user": user, "error": discord_activity.error, "game": game,
            "elapsed": int(time.time() - game["started"]) if game else 0,
            "social": discord_social.available()}

def _show_discord(request):
    """Con "friend" si apre il profilo di quell'amico."""
    friend = str(request.get("friend") or "")
    address = f"discord://-/users/{friend}" if re.fullmatch(r"[0-9]{5,20}", friend) else ""
    if not _discord_inside():
        return discord_presence.open_client(bool(request.get("minimized")), address)
    if not address:
        hud_controller.open_discord()   # sa anche se si trova sul desktop
        return bool(discord_presence.client())
    if discord_presence.place() == "desktop":
        return discord_presence.open_client(address=address)
    opened = discord_presence.open_here(address)
    if opened:
        hud_controller.show_discord()   # se l'overlay lo teneva nascosto, lo riporta davanti
    return opened

@app.post("/api/discord/open")
def discord_open(payload: Optional[Dict[str, Any]] = Body(None)):
    try:
        if discord_presence.WINDOWS:
            _open_uri("discord://")
            return {"ok": True}
        return {"ok": _show_discord(payload or {})}
    except (OSError, subprocess.SubprocessError):
        logging.exception("Discord non aperto")
        return {"ok": False}

@app.get("/api/discord/social/status")
def discord_social_status():
    return discord_social.status()

@app.post("/api/discord/social/connect")
def discord_social_connect():
    return discord_social.authorize()

@app.get("/api/discord/social/friends")
def discord_social_friends():
    return discord_social.friends()

@app.post("/api/discord/social/disconnect")
def discord_social_disconnect():
    discord_social.sign_out()
    return {"ok": True}

def _spotify_is_open():
    if not sys.platform.startswith("linux"):
        return False
    try:
        return any("spotify" in item["bus"].lower() for item in _linux_media()[0].open_players())
    except Exception:       # senza D-Bus non si sa: lo si apre
        return False


@app.post("/api/open")
def open_external(payload: Dict[str, Any] = Body(...)):
    """Apre Spotify, il browser o la pagina di uno store (solo target/host in whitelist)."""
    uris = {"spotify": "spotify:", "browser": "https://www.google.com"}
    url = payload.get("url")
    if url:
        p = urllib.parse.urlparse(str(url))
        hostname = (p.hostname or "").lower().rstrip(".")
        allowed = hostname in OPEN_HOSTS or any(hostname.endswith("." + host) for host in OPEN_HOSTS)
        if p.scheme.lower() not in {"http", "https"} or not allowed:
            return {"ok": False}
        uri = str(url)
    else:
        uri = uris.get(payload.get("target"))
    if not uri:
        return {"ok": False}
    try:
        if payload.get("target") == "spotify" and _tell_overlay("player"):
            return {"ok": True}     # si apre dietro a FEYORA, e l'overlay lo dice
        if payload.get("target") == "spotify" and _spotify_is_open():
            return {"ok": True}     # riaprirlo lo porterebbe davanti
        _open_uri(uri, foreground=payload.get("target") != "spotify")
        return {"ok": True}
    except Exception:
        return {"ok": False}

def _buy_uri(shop, url):
    """Dove si compra: il client di Steam se c'e', altrimenti la pagina ufficiale nel browser."""
    parts = urllib.parse.urlsplit(str(url or ""))
    hosts = {"steam": ("store.steampowered.com",), "epic": ("store.epicgames.com",),
             "xbox": ("www.xbox.com", "www.microsoft.com", "apps.microsoft.com"),
             "instant": ("www.instant-gaming.com",)}
    if parts.scheme != "https" or (parts.hostname or "").lower() not in hosts.get(shop, ()):
        return None
    found = re.match(r"/app/(\d+)", parts.path) if shop == "steam" else None
    if found and scanner._detect_steam_exe():
        return f"steam://store/{found[1]}"
    return str(url)


@app.post("/api/store/buy")
def store_buy(payload: Dict[str, Any] = Body(...)):
    """Apre il negozio ufficiale sul gioco. L'acquisto avviene li': FEYORA non vede conti ne' carte."""
    uri = _buy_uri(str(payload.get("store") or ""), payload.get("url"))
    if not uri:
        raise HTTPException(status_code=400, detail="unsupported")
    try:
        if uri.startswith("steam:"):
            _tell_overlay("client")
        _open_uri(uri)
    except OSError as exc:
        raise HTTPException(status_code=502, detail="failed") from exc
    return {"ok": True, "client": uri.startswith("steam:")}


@app.get("/api/store/owned")
def store_owned(shop: str, title: str, url: str = ""):
    """Se il gioco e' gia' nella libreria di quel negozio; None se non si puo' sapere."""
    try:
        if shop == "steam":
            found = re.search(r"/app/(\d+)", url)
            return {"owned": bool(found) and any(str(game.get("appid")) == found[1] for game in _steam_owned_games(force=True))}
        games = {"epic": _epic_owned_games, "xbox": lambda: xbox_library.owned_games(_store_opts())}[shop]()
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="unsupported") from exc
    except (HTTPException, ValueError, OSError, xbox_library.XboxError, requests.RequestException):
        return {"owned": None}
    wanted = store.norm(title)
    return {"owned": bool(wanted) and any(store.norm(game.get("name") or game.get("title")) == wanted for game in games)}


# ==================== STEAMGRIDDB ====================

@app.post("/api/sgdb/key")
def sgdb_set_key(payload: Dict[str, Any] = Body(...)):
    key = (payload.get("key") or "").strip()
    data = load_data()
    st = data.setdefault("settings", {})
    if not key:
        st["sgdb_key"] = ""
        save_data(data)
        return {"ok": True, "enabled": False}
    try:
        sgdb.validate(key)
    except sgdb.SgdbError as e:
        return {"ok": False, "error": _say(str(e))}
    except Exception:
        return {"ok": False, "error": _say("Impossibile contattare SteamGridDB (sei online?)")}
    st["sgdb_key"] = key
    save_data(data)
    return {"ok": True, "enabled": True}

@app.get("/api/games/art")
def games_art():
    """Immagini dai cataloghi pubblici di Steam e Microsoft; in cache per un mese."""
    games = [game for game in cached_games if game.get("category") in ("nexus", "xbox", "steam", "prism")]
    try:
        _apply_steam_art(games, download=True)
    except (requests.RequestException, ValueError) as exc:
        logging.info("Copertine Steam non scaricate: %s", exc)
    missing = _apply_nexus_art(games)
    if missing:
        try:
            found = store.ms_artwork(missing, _store_opts())
        except Exception as exc:   # senza rete si riprova al prossimo avvio
            logging.info("Copertine Nexus non scaricate: %s", exc)
        else:
            for product in missing:
                cache_manager.put("Metadata", f"nexus-art:{product}",
                                  found.get(product) or {"cover": None, "background": None},
                                  ttl=30 * 86400)
            _apply_nexus_art(games)
    return {"games": {game["id"]: {"cover": game["poster_url"], "background": game["banner_url"]}
                      for game in games}}


ART_CHOICE = 2      # cambia quando cambia il modo di scegliere: le scelte vecchie si rifanno


@app.get("/api/sgdb/art")
def sgdb_art(id: str = Query(...), force: bool = False):
    """Cover e sfondo di un gioco da SteamGridDB, con cache su disco."""
    data = load_data()
    key = (data.get("settings") or {}).get("sgdb_key")
    if not key:
        return {"enabled": False}
    hit = None if force else cache_manager.get("Metadata", f"sgdb-art:{id}")
    # Riusa solo una cache completa. Una risposta parziale (o vuota) deve
    # poter essere ritentata, altrimenti un errore temporaneo di SGDB resta
    # invisibile fino alla scadenza della cache.
    cache_complete = bool(hit and hit.get("cover") and hit.get("background")
                          and hit.get("choice") == ART_CHOICE)
    if cache_complete:
        return {"enabled": True, **hit}
    game = next((g for g in cached_games + data.get("custom_games", []) if g["id"] == id), None)
    if not game:
        game = _emulator_game_by_id(data, id)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    try:
        art = sgdb.art_for(key, re.sub(r" \(\d+\)$", "", game["name"]), game.get("appid"))
    except sgdb.SgdbError as e:
        return {"enabled": True, "error": str(e)}
    except Exception:
        return {"enabled": True, "error": "offline"}   # niente cache: si riprova al prossimo avvio
    # Un'immagine piu' piccola di quella ufficiale si vedrebbe sgranata: resta l'ufficiale.
    found = art.pop("found", None) or {}
    for name, official in (("cover", "poster_url"), ("background", "banner_url")):
        if found.get(name):
            art[name] = artwork.choose(name, game.get(official), _image_size, found[name])
    art.update(ts=int(time.time()), choice=ART_CHOICE)
    if art.get("cover") and art.get("background"):
        cache_manager.put("Metadata", f"sgdb-art:{id}", art, ttl=7 * 86400)
    return {"enabled": True, **art}

# ==================== APP / GIOCHI PERSONALIZZATI ====================

def _custom_id(text):
    return "custom_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


@app.get("/api/apps")
def installed_apps():
    """Le applicazioni del menu del desktop, da aggiungere a FEYORA. Solo Linux."""
    if not sys.platform.startswith("linux"):
        return {"supported": False, "apps": []}
    data = load_data()
    added = {game.get("id") for game in data.get("custom_games", [])}
    desktop_apps.refresh()
    apps = desktop_apps.applications(str(_settings_with_defaults(data).get("lang") or "it"))
    for item in apps:
        item["game_id"] = _custom_id("desktop:" + item["id"])
        item["added"] = item["game_id"] in added
    return {"supported": True, "apps": apps}


@app.get("/api/apps/icon")
def installed_app_icon(id: str = Query(..., max_length=300)):
    path = desktop_apps.icon(id) if sys.platform.startswith("linux") else None
    if not path:
        raise HTTPException(status_code=404, detail="Icona non trovata")
    kind = "image/svg+xml" if path.lower().endswith(".svg") else "image/png"
    return FileResponse(path, media_type=kind, headers={
        "Cache-Control": "private, max-age=3600",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"})


def _add_desktop_app(identifier):
    data = load_data()
    language = str(_settings_with_defaults(data).get("lang") or "it")
    item = next((item for item in desktop_apps.applications(language) if item["id"] == identifier), None)
    if not item:
        raise HTTPException(status_code=404, detail="Applicazione non trovata")
    gid = _custom_id("desktop:" + identifier)
    customs = data.setdefault("custom_games", [])
    if any(game.get("id") == gid for game in customs):
        return {"status": "exists", "id": gid, "name": item["name"]}
    art_style, palette = scanner.get_procedural_meta(item["name"])
    customs.append({
        "id": gid, "name": item["name"], "source": "Custom", "desktop_id": identifier,
        "icon_url": "/api/apps/icon?id=" + urllib.parse.quote(identifier, safe=""),
        "launch_exe": "", "install_path": "", "size_bytes": 0,
        "art_style": art_style, "palette": palette,
        "poster_url": None, "banner_url": None, "appid": None,
        "added_at": int(time.time()),
    })
    save_data(data)
    return {"status": "ok", "id": gid, "name": item["name"]}


@app.post("/api/custom/add")
def custom_add(payload: Dict[str, Any] = Body(...)):
    if payload.get("desktop_id"):
        return _add_desktop_app(str(payload["desktop_id"]))
    path = (payload.get("path") or "").strip()
    if not path:
        if file_dialog_hook is None:
            raise HTTPException(status_code=400, detail="Selettore file non disponibile")
        try:
            path = file_dialog_hook("exe") or ""
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"File dialog error: {e}")
    if not path:
        return {"status": "cancelled"}
    if not os.path.isfile(path):
        raise HTTPException(status_code=400, detail="File non trovato")
    name = (payload.get("name") or "").strip() or _pretty_name(path)
    gid = _custom_id(os.path.normcase(path))
    data = load_data()
    customs = data.setdefault("custom_games", [])
    if any(g.get("id") == gid for g in customs):
        return {"status": "exists", "id": gid, "name": name}
    art_style, palette = scanner.get_procedural_meta(name)
    customs.append({
        "id": gid, "name": name, "source": "Custom", "launch_exe": path,
        "install_path": os.path.dirname(path), "size_bytes": 0,
        "art_style": art_style, "palette": palette,
        "poster_url": None, "banner_url": None, "appid": None,
        "added_at": int(time.time()),
    })
    save_data(data)
    return {"status": "ok", "id": gid, "name": name}

@app.post("/api/custom/remove")
def custom_remove(payload: Dict[str, Any] = Body(...)):
    gid = payload.get("id")
    data = load_data()
    before = len(data.get("custom_games", []))
    data["custom_games"] = [g for g in data.get("custom_games", []) if g.get("id") != gid]
    if len(data["custom_games"]) == before:
        raise HTTPException(status_code=404, detail="Custom game not found")
    for k in ("favorites", "hidden_games"):
        data[k] = [f for f in data.get(k, []) if f != gid]
    for k in ("custom_covers", "cover_positions", "custom_backgrounds", "playtime", "last_played", "sgdb_cache"):
        data.get(k, {}).pop(gid, None)
    save_data(data)
    return {"status": "ok", "id": gid}

# ==================== STORE / COMPARATORE PREZZI ====================

def _store_opts():
    settings = _settings_with_defaults(load_data())
    settings["store_favorites"] = settings.get("store_favorites") or []
    return store.make_opts(settings)


@app.get("/api/store/home")
def store_home(refresh: bool = False):
    if refresh:
        store.clear_cache()
    return store.home(_store_opts())

@app.get("/api/store/search")
def store_search(q: str = Query("")):
    return store.search(q, _store_opts())

@app.get("/api/store/diagnose")
def store_diagnose():
    store.clear_cache()
    return store.diagnose(_store_opts())

@app.post("/api/itad/key")
def itad_set_key(payload: Dict[str, Any] = Body(...)):
    key = (payload.get("key") or "").strip()
    data = load_data()
    st = data.setdefault("settings", {})
    if not key:
        st["itad_key"] = ""
        save_data(data)
        store.clear_cache()
        return {"ok": True, "enabled": False}
    opts = store.make_opts(dict(_settings_with_defaults(data), itad_key=key))
    try:
        store.itad_search("portal", opts, 1)
    except store.StoreError as e:
        return {"ok": False, "error": _say("Chiave non valida o servizio non raggiungibile: " + str(e))}
    except Exception as e:
        return {"ok": False, "error": _say(f"Chiave non valida o servizio non raggiungibile: {e}")}
    st["itad_key"] = key
    save_data(data)
    store.clear_cache()
    return {"ok": True, "enabled": True}

# ==================== SISTEMA ====================

try:
    import winreg as _winreg
except ImportError:  # non Windows
    _winreg = None
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VERSION = "3.0.49"
APP_BUILD_DATE = "15122026"
FEYORA_RELEASES_API = "https://api.github.com/repos/reddino97/FEYORA-Launcher/releases/tags/lastest"
FEYORA_RELEASE_DOWNLOAD_PREFIX = "https://github.com/reddino97/FEYORA-Launcher/releases/download/"
FEYORA_MAX_INSTALLER_SIZE = 300 * 1024 * 1024


def _autostart_cmd():
    if paths.FROZEN:
        return f'"{sys.executable}"'
    exe = sys.executable
    pyw = exe[:-10] + "pythonw.exe" if exe.lower().endswith("python.exe") else exe
    return f'"{pyw}" "{os.path.join(paths.RES_DIR, "main.py")}"'


@app.get("/api/system/info")
def system_info():
    return {"version": APP_VERSION, "frozen": paths.FROZEN, "data_dir": paths.DATA_DIR, "log_file": paths.LOG_FILE,
            "platform": sys.platform, "python": sys.version.split()[0], "games": len(cached_games),
            "autostart_supported": bool(_winreg and sys.platform == "win32"),
            "legacy": session.legacy(),
            "gamemode": "active" if game_mode.active()
                        else "available" if game_mode.available() else "",
            **_boot_state()}


def _boot_state():
    """boot: "on", "off", oppure vuoto se questo computer non si puo' accendere in FEYORA."""
    if not sys.platform.startswith("linux"):
        return {"boot": "", "next_boot": ""}
    try:
        state = "on" if game_mode.boots() else "off" if game_mode.boot_available() else ""
    except game_mode.GameModeError:
        state = ""
    return {"boot": state, "next_boot": game_mode.next_boot() if state == "on" else ""}


@app.post("/api/gamemode/boot")
def set_game_mode_boot(payload: Dict[str, Any] = Body(...)):
    """enabled: accendere il computer in FEYORA; next: "gnome" per la sola prossima volta."""
    try:
        if "enabled" in payload:
            game_mode.set_boot(bool(payload["enabled"]))
        elif payload.get("next") in ("", "gnome") and game_mode.boots():
            game_mode.next_boot(payload["next"])
        else:
            raise game_mode.GameModeError("gamemode_failed")
    except game_mode.GameModeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail="gamemode_failed") from exc
    return _boot_state()


@app.post("/api/gamemode/enter")
def enter_game_mode():
    """Apre la modalita' gioco e chiude questa copia di FEYORA, che sta sul desktop.

    In FEYORA Legacy prepara soltanto la sessione, che si sceglie nella schermata di accesso.
    """
    try:
        game_mode.enter(host.pid())
    except game_mode.GameModeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if session.legacy():
        return {"status": "session_ready"}
    return quit_app()


@app.post("/api/gamemode/leave")
def leave_game_mode():
    if not game_mode.active():
        raise HTTPException(status_code=409, detail="gamemode_failed")

    def _leave():
        try:
            game_mode.close_steam()
        except game_mode.GameModeError:
            logging.warning("Steam non si e' chiuso prima della modalita' gioco")
        quit_app()
    threading.Thread(target=_leave, daemon=True).start()
    return {"status": "leaving"}


@app.get("/api/system/network")
def system_network():
    # WebView2 often omits navigator.connection.type; use active interfaces as fallback.
    interfaces = psutil.net_if_addrs()
    statuses = psutil.net_if_stats()
    active = [name for name, addrs in interfaces.items()
              if statuses.get(name) and statuses[name].isup
              and any(addr.family in (socket.AF_INET, socket.AF_INET6)
                      and not addr.address.startswith("127.") and addr.address != "::1"
                      for addr in addrs)]
    names = " ".join(active).casefold()
    kind = "wifi" if re.search(r"wi[ -]?fi|wlan|wireless|802\.11", names) else (
        "ethernet" if active else "unknown")
    return {"online": bool(active), "type": kind}


def _latest_feyora_release():
    if not paths.FROZEN or sys.platform != "win32":
        return None
    request = urllib.request.Request(
        FEYORA_RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "FEYORA-Launcher-Updater"},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        release = json.loads(response.read(2 * 1024 * 1024).decode("utf-8"))
    if release.get("draft"):
        return None
    tag = str(release.get("tag_name", ""))
    if tag != "lastest":
        return None

    current_name = None
    current_date = None
    try:
        current_date = time.strptime(APP_BUILD_DATE, "%d%m%Y")
    except ValueError:
        return None

    for candidate in release.get("assets", []):
        candidate_name = str(candidate.get("name", ""))
        candidate_match = re.fullmatch(
            r"FEYORA\.Launcher\.v(?P<date>\d{8})\.-ALPHA\.exe", candidate_name)
        if not candidate_match:
            continue
        try:
            candidate_date = time.strptime(candidate_match.group("date"), "%d%m%Y")
        except ValueError:
            continue
        if candidate_date > current_date and (current_name is None or candidate_date > newest_date):
            current_name, newest_date, date_match = candidate_name, candidate_date, candidate_match
            asset = candidate
    if current_name is None:
        return None

    expected_name = current_name
    version = f"v{date_match.group('date')}.-ALPHA"
    digest = str(asset.get("digest", ""))
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        return None
    download_url = str(asset.get("browser_download_url", ""))
    expected_url = f"{FEYORA_RELEASE_DOWNLOAD_PREFIX}lastest/{urllib.parse.quote(expected_name)}"
    if download_url != expected_url:
        return None
    size = int(asset.get("size") or 0)
    if size <= 0 or size > FEYORA_MAX_INSTALLER_SIZE:
        return None
    return {"version": version, "build_date": date_match.group("date"), "tag": tag, "name": expected_name,
            "digest": digest.split(":", 1)[1].lower(), "size": size,
            "url": download_url, "notes": str(release.get("body") or "")[:1200]}


@app.get("/api/system/update-check")
def check_feyora_update():
    try:
        release = _latest_feyora_release()
        if not release:
            return {"available": False}
        return {"available": True, "version": release["version"], "notes": release["notes"]}
    except Exception as exc:
        logging.info("Controllo aggiornamenti FEYORA non riuscito: %s", exc)
        return {"available": False}


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


@app.post("/api/system/update-start")
def start_feyora_update():
    if not paths.FROZEN or sys.platform != "win32":
        raise HTTPException(status_code=400, detail="Aggiornamento disponibile solo nell'app installata su Windows")
    try:
        release = _latest_feyora_release()
        if not release:
            raise HTTPException(status_code=404, detail="Non è disponibile una nuova release FEYORA completa.")
        request = urllib.request.Request(
            release["url"], headers={"User-Agent": "FEYORA-Launcher-Updater"}
        )
        fd, installer_path = tempfile.mkstemp(prefix="FEYORA-Setup-", suffix=".exe")
        digest = hashlib.sha256()
        total = 0
        try:
            with os.fdopen(fd, "wb") as target, urllib.request.urlopen(request, timeout=30) as response:
                final_host = urllib.parse.urlparse(response.geturl()).hostname or ""
                if final_host not in ("github.com", "release-assets.githubusercontent.com"):
                    raise ValueError("Il download non proviene dai server ufficiali di GitHub.")
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > release["size"] or total > FEYORA_MAX_INSTALLER_SIZE:
                        raise ValueError("La dimensione dell'installer non corrisponde alla release.")
                    digest.update(chunk)
                    target.write(chunk)
                    download_progress.report("downloading", total, release["size"])
            if total != release["size"] or digest.hexdigest() != release["digest"]:
                raise ValueError("Verifica dell'installer non riuscita: il file non corrisponde alla release.")
        except Exception:
            try:
                os.unlink(installer_path)
            except OSError:
                pass
            raise

        download_progress.report("installing")
        app_exe = os.path.abspath(sys.executable)
        app_dir = os.path.dirname(app_exe)
        helper_path = os.path.join(tempfile.gettempdir(), f"feyora-update-{os.getpid()}.ps1")
        helper = "\n".join((
            "$ErrorActionPreference = 'Stop'",
            f"$setup = {_ps_quote(installer_path)}",
            f"$app = {_ps_quote(app_exe)}",
            f"$appDir = {_ps_quote(app_dir)}",
            f"$targetPid = {os.getpid()}",
            "try { [Diagnostics.Process]::GetProcessById($targetPid).WaitForExit() } catch { }",
            "$installerArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/CLOSEAPPLICATIONS', ('/DIR=\"' + $appDir + '\"'))",
            "$requiresElevation = $appDir.StartsWith($env:ProgramFiles, [StringComparison]::OrdinalIgnoreCase) -or ($env:ProgramFilesX86 -and $appDir.StartsWith($env:ProgramFilesX86, [StringComparison]::OrdinalIgnoreCase))",
            "try {",
            "  if ($requiresElevation) { $result = Start-Process -FilePath $setup -ArgumentList $installerArgs -Verb RunAs -Wait -PassThru }",
            "  else { $result = Start-Process -FilePath $setup -ArgumentList $installerArgs -Wait -PassThru }",
            "} catch { }",
            "Start-Process -FilePath $app -WorkingDirectory $appDir",
            "Remove-Item -LiteralPath $setup -Force -ErrorAction SilentlyContinue",
            "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue",
        ))
        with open(helper_path, "w", encoding="utf-8") as helper_file:
            helper_file.write(helper)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        try:
            subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", helper_path],
                             close_fds=True, creationflags=flags)
        except Exception:
            os.unlink(helper_path)
            os.unlink(installer_path)
            raise
        return {"ok": True, "version": release["version"]}
    except HTTPException:
        raise
    except Exception as exc:
        logging.exception("Aggiornamento FEYORA non riuscito")
        raise HTTPException(status_code=502, detail=f"Download o verifica dell'aggiornamento non riusciti: {exc}") from exc


@app.get("/api/system/diagnostics")
def system_diagnostics():
    stats = cache_manager.diagnostics()
    if not stats.get("diagnostics_enabled"):
        return {"enabled": False}
    processes = []
    total_rss = 0
    total_private = 0
    total_committed = 0
    try:
        root = psutil.Process(os.getpid())
        process_list = [root, *root.children(recursive=True)]
    except Exception:
        process_list = []
    for process in process_list:
        try:
            info = process.memory_info()
            full = process.memory_full_info()
            rss = int(info.rss)
            private = int(getattr(full, "uss", getattr(info, "private", 0)))
            committed = int(info.vms)
            total_rss += rss
            total_private += private
            total_committed += committed
            processes.append({"pid": process.pid, "name": process.name(), "working_set_bytes": rss,
                              "private_bytes": private, "committed_bytes": committed,
                              "cpu_percent": process.cpu_percent(interval=None)})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    try:
        cpu = psutil.cpu_percent(interval=None)
        system_ram = psutil.virtual_memory()
    except Exception:
        cpu, system_ram = 0.0, None
    return {"enabled": True, "sampled_at": int(time.time()), "process_count": len(processes),
            "working_set_bytes": total_rss, "private_bytes": total_private,
            "committed_bytes": total_committed, "cpu_percent": cpu,
            "system_memory_percent": system_ram.percent if system_ram else None,
            "cache": stats, "processes": processes}


@app.post("/api/system/memory-mode")
def set_memory_mode(payload: Dict[str, Any] = Body(...)):
    memory_manager.cache.set_game_mode(bool(payload.get("active")))
    return {"ok": True}


@app.get("/api/system/autostart")
def autostart_get():
    if not (_winreg and sys.platform == "win32"):
        return {"supported": False, "enabled": False}
    try:
        with _winreg.OpenKey(_winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            _winreg.QueryValueEx(k, "FEYORA")
        return {"supported": True, "enabled": True}
    except OSError:
        return {"supported": True, "enabled": False}


@app.post("/api/system/autostart")
def autostart_set(payload: Dict[str, Any] = Body(...)):
    if not (_winreg and sys.platform == "win32"):
        raise HTTPException(status_code=400, detail="Disponibile solo su Windows")
    enable = bool(payload.get("enabled"))
    try:
        with _winreg.OpenKey(_winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, _winreg.KEY_SET_VALUE) as k:
            if enable:
                _winreg.SetValueEx(k, "FEYORA", 0, _winreg.REG_SZ, _autostart_cmd())
            else:
                try:
                    _winreg.DeleteValue(k, "FEYORA")
                except FileNotFoundError:
                    pass
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"supported": True, "enabled": enable}


@app.post("/api/system/open-data-folder")
def open_data_folder():
    try:
        _open_uri(paths.DATA_DIR)
        return {"ok": True}
    except Exception:
        return {"ok": False}


@app.post("/api/system/update-components")
def update_components():
    """Checks and installs the latest stable portable Magpie release."""
    try:
        from magpie_provider import MagpieProvider
        return MagpieProvider.install_or_update()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/system/install-gamebar-widget")
def install_gamebar_widget():
    """Launch the packaged Game Bar widget installer in a visible console."""
    if sys.platform != "win32":
        raise HTTPException(status_code=400, detail="L'estensione Game Bar è disponibile solo su Windows.")
    if paths.FROZEN:
        widget_dir = os.path.join(os.path.dirname(sys.executable), "components", "GameBarWidget")
    else:
        widget_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist", "FEYORA",
                                  "components", "GameBarWidget")
    installer = os.path.join(widget_dir, "Install.ps1")
    package = next(iter(glob.glob(os.path.join(widget_dir, "Feyora.GameBarWidget_*_x64.msix"))), None)
    certificate = next(iter(glob.glob(os.path.join(widget_dir, "Feyora.GameBarWidget_*_x64.cer"))), None)
    required = (("Install.ps1", installer), ("pacchetto MSIX", package),
                ("certificato di firma", certificate))
    missing = [label for label, path in required if not path or not os.path.isfile(path)]
    if missing:
        raise HTTPException(status_code=404,
                            detail="Pacchetto Game Bar non presente nella distribuzione: " + ", ".join(missing))
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", installer],
            cwd=widget_dir, close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Impossibile avviare l'installazione: {exc}") from exc
    return {"ok": True, "status": "installer_started"}


@app.get("/api/system/gamebar-status")
def gamebar_install_status():
    """Reports installed/bundled Game Bar widget versions for auto-updates."""
    if sys.platform != "win32":
        return {"widget_installed": False, "supported": False}
    widget_dir = (os.path.join(os.path.dirname(sys.executable), "components", "GameBarWidget")
                  if paths.FROZEN else os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                    "dist", "FEYORA", "components", "GameBarWidget"))
    package = next(iter(glob.glob(os.path.join(widget_dir, "Feyora.GameBarWidget_*_x64.msix"))), None)
    bundled = re.search(r"Feyora\.GameBarWidget_(\d+(?:\.\d+){3})_x64\.msix$", package or "")
    command = (
        "$widget = Get-AppxPackage -Name 'Feyora.GameBarWidget' -ErrorAction SilentlyContinue | "
        "Sort-Object Version -Descending | Select-Object -First 1; "
        "[ordered]@{widget_installed=($null -ne $widget); installed_version=$(if($widget){[string]$widget.Version}else{''})} "
        "| ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "Stato AppX non disponibile")
        status = json.loads(result.stdout.strip())
        installed = str(status.get("installed_version") or "")
        bundled_version = bundled.group(1) if bundled else ""
        return {"widget_installed": bool(status.get("widget_installed")), "supported": True,
                "installed_version": installed, "bundled_version": bundled_version,
                "update_available": bool(installed and bundled_version and
                                          tuple(map(int, installed.split("."))) <
                                          tuple(map(int, bundled_version.split("."))))}
    except Exception as exc:
        logging.info("Controllo stato pacchetti Game Bar non disponibile: %s", exc)
        return {"widget_installed": False, "supported": True, "status_available": False}


@app.post("/api/system/clear-cache")
def clear_cache():
    data = load_data()
    n = len(data.get("sgdb_cache", {}))
    data["sgdb_cache"] = {}
    save_data(data)
    store.clear_cache()
    n += cache_manager.clear("Metadata")
    n += cache_manager.clear("Thumbnails")
    n += cache_manager.clear("Backgrounds")
    n += cache_manager.clear("Covers")
    n += cache_manager.clear("Widgets")
    n += cache_manager.clear("Temporary")
    n += cache_manager.clear("Emulators")
    return {"ok": True, "cleared": n}


@app.post("/api/system/reset-settings")
def reset_settings():
    data = load_data()
    old = data.get("settings") or {}
    fresh = json.loads(json.dumps(DEFAULT_DATA["settings"]))
    if old.get("hud_enabled") and hud_controller and not game_mode.active():
        try:
            hud_controller.set_enabled(False)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
    for k in ("sgdb_key", "itad_key", "steam_web_api_key", "steam_id", "nick", "onboarding_version", "setup_step"):      # chiavi, nome profilo e onboarding si conservano
        if old.get(k):
            fresh[k] = old[k]
    data["settings"] = fresh
    save_data(data)
    discord_activity.configure(fresh["discord_presence"])
    out = _settings_with_defaults(data)
    out["sgdb_enabled"] = bool(out.pop("sgdb_key", ""))
    out["itad_enabled"] = bool(out.pop("itad_key", ""))
    out.update(_store_libraries(out))
    return {"ok": True, "settings": out}

@app.post("/api/quit")
def quit_app():
    def _shutdown():
        if hud_controller:
            try:
                hud_controller.set_enabled(False)
            except Exception:
                logging.exception("Impossibile arrestare FEYORA HUD prima della chiusura")
        if game_mode.active():      # un gioco bloccato non deve impedire il ritorno al desktop
            try:
                game_mode.request("desktop")
            except game_mode.GameModeError:
                logging.warning("Sessione della modalita' gioco non raggiungibile")
        time.sleep(0.1)
        os._exit(0)
    import threading
    threading.Thread(target=_shutdown).start()
    return {"status": "shutting_down"}

# Serve static files and covers
app.mount("/covers", StaticFiles(directory=COVERS_DIR), name="covers")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
def serve_root(t: Optional[str] = Query(None)):
    index_file = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_file):
        resp = FileResponse(index_file)
        if SESSION_TOKEN and t and secrets.compare_digest(t.encode("utf-8"), SESSION_TOKEN.encode("utf-8")):
            resp.set_cookie(SESSION_COOKIE, SESSION_TOKEN, httponly=True, samesite="strict", path="/")
        return resp
    return {"message": "FEYORA Launcher is running."}

if __name__ == "__main__":
    uvicorn.run("server:app", host=HOST, port=PORT, log_level="info")
