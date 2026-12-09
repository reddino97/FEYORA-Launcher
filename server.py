import os
import re
import sys
import time
import json
import html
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
from html.parser import HTMLParser
from typing import Optional, List, Dict, Any
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Body, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
import uvicorn
import requests
import psutil
import segno
import ipaddress

import paths
import download_progress
import scanner
import epic_account
import sgdb
import store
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
    "playtime": {},
    "last_played": {},
    "custom_covers": {},
    "cover_positions": {},
    "custom_backgrounds": {},
    "settings": {
        "sfx": True,
        "rumble": True,
        "hide_launcher": False,
        "platforms": {"steam": True, "epic": True},
        "nick": "Giocatore 1",
        "avatar": 0,
        "theme": "nexus",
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
        "tile_layout": "landscape",
        "reduce_motion": False,
        "show_backdrop": True,
        "backdrop_strength": 100,
        "widgets": {"spotify": True, "links": True, "telemetry": True},
        "glyphs": "xbox",
        "sfx_volume": 70,
        "rumble_strength": 100,
        "start_fullscreen": True,
        "hud_enabled": False,
        "hud_mode": "native",
        "hud_keyboard_shortcut": "ctrl_alt_f10",
        "hud_controller_combo": "start_select",
        "magpie_games": [],
        "store_country": "IT",
        "store_enabled": {"steam": True, "epic": True, "xbox": True},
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
            if isinstance(legacy_sgdb, dict) and legacy_sgdb:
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

def _open_uri(uri):
    """Apre un URI/URL chiedendo a Windows di mostrare l'app in primo piano."""
    if hasattr(os, "startfile"):
        import ctypes
        from ctypes import wintypes

        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                          wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        # Consente al processo avviato dal gesto del gamepad di prendere il foreground.
        user32 = ctypes.windll.user32
        user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        user32.AllowSetForegroundWindow.restype = wintypes.BOOL
        user32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
        result = shell32.ShellExecuteW(None, "open", str(uri), None, None, 5)  # SW_SHOW
        if int(result or 0) <= 32:
            raise OSError(f"ShellExecuteW non ha aperto l'URI (codice {int(result or 0)})")
    else:
        if not webbrowser.open(uri, new=2, autoraise=True):
            raise OSError("Nessun browser ha accettato l'URI")

def _start_file(path):
    """Avvia un .exe/.lnk/.bat scelto dall'utente (ShellExecute: gestisce anche l'elevazione)."""
    cwd = os.path.dirname(path) or None
    try:
        os.startfile(path, cwd=cwd)
    except TypeError:
        os.startfile(path)

def _pretty_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"\s*-\s*(Collegamento|Shortcut)$", "", stem, flags=re.I)
    if " " not in stem:
        stem = stem.replace("_", " ").replace("-", " ")
    return stem.strip() or "App"

# In-memory cache of scanned games
cached_games: List[Dict[str, Any]] = []

def refresh_games_cache():
    global cached_games
    scanned = scanner.scan_all_games()
    cached_games = scanned
    return cached_games

@asynccontextmanager
async def lifespan(app: FastAPI):
    refresh_games_cache()
    memory_manager.start()
    print(f"Startup complete: {len(cached_games)} games detected.")
    try:
        yield
    finally:
        memory_manager.stop()

app = FastAPI(title="FEYORA Launcher", version="2.5.0", lifespan=lifespan)


@app.middleware("http")
async def track_download(request: Request, call_next):
    tracked = {"/api/emu/install", "/api/emu/update", "/api/system/update-components",
               "/api/system/update-start"}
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
    "background": ("Backgrounds", (1920, 1080)),
    "thumbnail": ("Thumbnails", (420, 280)),
    "store": ("Store", (520, 340)),
}
_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp"}
_IMAGE_PROCESSING = threading.BoundedSemaphore(2)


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


def _resize_image(source: bytes | str, bounds: tuple[int, int]) -> tuple[bytes, str]:
    import warnings
    from PIL import Image, ImageOps

    source_stream = open(source, "rb") if isinstance(source, str) else io.BytesIO(source)
    try:
        with _IMAGE_PROCESSING, warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            Image.MAX_IMAGE_PIXELS = 16_000_000
            with Image.open(source_stream) as image:
                image.seek(0)
                image = ImageOps.exif_transpose(image)
                image.thumbnail(bounds, Image.Resampling.LANCZOS)
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                output = io.BytesIO()
                image.save(output, format="WEBP", quality=82, method=4)
                return output.getvalue(), "webp"
    finally:
        source_stream.close()


def _fetch_cached_image(url: str, bounds: tuple[int, int]) -> tuple[bytes, str]:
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
            break
    else:
        raise ValueError("Troppi reindirizzamenti immagine")
    try:
        return _resize_image(bytes(source), bounds)
    except Exception as exc:
        raise ValueError("Immagine corrotta o non decodificabile") from exc


@app.get("/api/cache/image")
def cached_image(url: str = Query(..., max_length=4096), preset: str = Query("cover")):
    preset = preset if preset in _IMAGE_PRESETS else "cover"
    category, bounds = _IMAGE_PRESETS[preset]
    try:
        path, extension = cache_manager.get_file_or_load(
            category, (preset, url), None, lambda: _fetch_cached_image(url, bounds))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Impossibile caricare questa immagine") from exc
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/cache/user-image")
def cached_user_image(filename: str = Query(..., max_length=255), preset: str = Query("cover")):
    preset = preset if preset in _IMAGE_PRESETS else "cover"
    if not filename or os.path.basename(filename) != filename:
        raise HTTPException(status_code=400, detail="Nome immagine non valido")
    source = os.path.realpath(os.path.join(COVERS_DIR, filename))
    if os.path.commonpath((os.path.realpath(COVERS_DIR), source)) != os.path.realpath(COVERS_DIR) or not os.path.isfile(source):
        raise HTTPException(status_code=404, detail="Immagine non trovata")
    category, bounds = _IMAGE_PRESETS[preset]
    stat = os.stat(source)
    try:
        path, _ = cache_manager.get_file_or_load(
            category, ("user-file", filename, stat.st_mtime_ns, stat.st_size, preset), None,
            lambda: _resize_image(source, bounds))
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
    custom_covers = data.get("custom_covers", {})
    cover_positions = data.get("cover_positions", {})
    custom_backgrounds = data.get("custom_backgrounds", {})
    
    all_games = []
    # Merge scanned games
    for g in cached_games:
        item = dict(g)
        item["is_fav"] = item["id"] in favs
        item["hours"] = playtimes.get(item["id"], 0)
        if item["id"] in last_played:
            # "ultimo aperto": vale il piu' recente tra avvii da FEYORA e dati di Steam
            item["last_played"] = max(int(item.get("last_played") or 0), int(last_played[item["id"]] or 0))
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
    st["sgdb_enabled"] = bool(st.pop("sgdb_key", ""))
    st["itad_enabled"] = bool(st.pop("itad_key", ""))
    st["steam_library_enabled"] = bool(st.pop("steam_web_api_key", "") and st.get("steam_id"))
    st["epic_library_enabled"] = epic_account.is_connected()
    return st

@app.get("/api/hud/visibility")
def get_hud_visibility():
    return {"visible": bool(hud_overlay_visible)}

@app.post("/api/hud/visibility")
def set_hud_visibility(payload: Dict[str, Any] = Body(...)):
    global hud_overlay_visible
    hud_overlay_visible = bool(payload.get("visible", False))
    return {"visible": hud_overlay_visible}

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
                hud_controller.set_enabled(enabled, mode)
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
        if k in ("sgdb_key", "sgdb_enabled", "itad_key", "itad_enabled", "steam_web_api_key", "steam_library_enabled", "epic_library_enabled"):
            continue            # le chiavi si cambiano solo dagli endpoint dedicati
        if isinstance(v, dict) and isinstance(cur_settings.get(k), dict):
            cur_settings[k].update(v)
        else:
            cur_settings[k] = v
    save_data(data)
    out = _settings_with_defaults(data)
    out["sgdb_enabled"] = bool(out.pop("sgdb_key", ""))
    out["itad_enabled"] = bool(out.pop("itad_key", ""))
    out["steam_library_enabled"] = bool(out.pop("steam_web_api_key", "") and out.get("steam_id"))
    out["epic_library_enabled"] = epic_account.is_connected()
    return {"status": "ok", "settings": out}


# ==================== EMULATORI ====================
DUCKSTATION_RELEASE_API = "https://api.github.com/repos/stenzek/duckstation/releases/latest"
DUCKSTATION_MAX_ARCHIVE = 300 * 1024 * 1024
DUCKSTATION_MAX_EXPANDED = 1500 * 1024 * 1024
EMU_MAX_ARCHIVE = 1500 * 1024 * 1024
EMU_MAX_EXPANDED = 5 * 1024 * 1024 * 1024
_emu_install_lock = threading.Lock()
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
    "cemu_keys": {"label": "File keys.txt · Cemu", "folder": "Cemu", "ext": {".txt"}, "limit": 2 * 1024 * 1024, "filename": "keys.txt"},
    "retroarch_bios": {"label": "BIOS core RetroArch", "folder": "RetroArch/system", "ext": {".bin", ".rom", ".dat", ".zip"}, "limit": 128 * 1024 * 1024, "filename": None},
    "dolphin_nand": {"label": "Backup NAND Wii · Dolphin (opzionale)", "folder": "Dolphin/nand", "ext": {".bin"}, "limit": 640 * 1024 * 1024, "filename": "nand.bin"},
}


def _helper_system_file_statuses():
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
        "pcsx2_bios": ("Al primo avvio seleziona il BIOS rilevato nella procedura guidata di PCSX2.", "On first launch, select the detected BIOS in the PCSX2 setup wizard."),
        "rpcs3_firmware": ("In RPCS3 scegli File → Install Firmware e seleziona il file ricevuto.", "In RPCS3, choose File → Install Firmware and select the received file."),
        "cemu_keys": ("Le chiavi servono solo per alcuni formati Wii U, come WUD/WUX.", "Keys are only needed for some Wii U formats, such as WUD/WUX."),
        "retroarch_bios": ("Copiato nella cartella system standard; alcuni core richiedono sottocartelle o un percorso diverso.", "Copied to the standard system folder; some cores require subfolders or a different path."),
        "dolphin_nand": ("In Dolphin scegli Strumenti → Importa backup NAND BootMii. La NAND è opzionale per la maggior parte dei giochi.", "In Dolphin choose Tools → Import BootMii NAND Backup. NAND is optional for most games."),
    }
    statuses = {}
    for kind, (emulator, target, extensions) in integrations.items():
        spec = EMU_HELPER_FILES[kind]
        staged_dir = os.path.join(paths.EMULATORS_DIR, "system-files", spec["folder"])
        has_staged = bool(os.path.isdir(staged_dir) and any(
            os.path.isfile(os.path.join(staged_dir, name))
            and os.path.splitext(name)[1].lower() in extensions
            for name in os.listdir(staged_dir)))
        has_placed = False
        if target is not None:
            _install_dir, executable = _find_installed_executable(emulator)
            if executable:
                target_dir = os.path.join(os.path.dirname(executable), target)
                has_placed = bool(os.path.isdir(target_dir) and any(
                    os.path.isfile(os.path.join(target_dir, name))
                    and os.path.splitext(name)[1].lower() in extensions
                    for name in os.listdir(target_dir)))
        if has_placed:
            state = "ready"
            detail = "File collocato. FEYORA non ne verifica la validità. " + instructions[kind][0]
            detail_en = "File placed. FEYORA does not validate its contents. " + instructions[kind][1]
        elif has_staged and target is None:
            state = "manual"
            detail = "File ricevuto da FEYORA. " + instructions[kind][0]
            detail_en = "File received by FEYORA. " + instructions[kind][1]
        elif has_staged:
            state = "received"
            detail = "File ricevuto; verrà copiato quando l’emulatore sarà installato. " + instructions[kind][0]
            detail_en = "File received; it will be copied when the emulator is installed. " + instructions[kind][1]
        else:
            state = "missing"
            detail = "Non ancora inviato. " + instructions[kind][0]
            detail_en = "Not sent yet. " + instructions[kind][1]
        statuses[kind] = {"state": state, "detail": detail, "detail_en": detail_en}
    return statuses


def _helper_system_files_panel_base(token, language="it"):
    english = not str(language).lower().startswith("it")
    tr = (lambda it, en: en) if english else (lambda it, en: it)
    options = "".join(
        f'<option value="{kind}" data-accept="{",".join(sorted(spec["ext"]))}">{html.escape(spec["label"])}</option>'
        for kind, spec in EMU_HELPER_FILES.items()
    )
    return f'''<section class="key-panel system-files"><h2>{tr("File di sistema per gli emulatori", "Emulator system files")}</h2>
<p>{tr("Invia solo file che hai già sul tuo PC. FEYORA non li scarica: li conserva nella cartella dati dell’emulatore e ti mostra il percorso. Alcuni emulatori richiedono ancora una conferma manuale.", "Send files already on your PC. FEYORA does not download them: it stores them in its emulator data folder and shows you the path. Some emulators still need manual confirmation.")}</p>
<label for="emu-file-kind">{tr("Tipo di file", "File type")}</label><select id="emu-file-kind">{options}</select>
<label for="emu-system-file">{tr("Seleziona file sul dispositivo", "Choose a file on this device")}</label><input id="emu-system-file" type="file" accept=".bin,.pup,.txt,.keys">
<button id="emu-system-upload" class="primary" type="button">{tr("Invia a FEYORA", "Send to FEYORA")}</button><p id="emu-system-upload-status" role="status" class="notice" aria-live="polite">{tr("Trasferimento solo sulla rete locale. Usa una rete fidata.", "Transfer stays on your local network. Use a trusted network.")}</p>
<script>const emuFileKinds=document.getElementById('emu-file-kind'),emuFileInput=document.getElementById('emu-system-file'),emuUploadButton=document.getElementById('emu-system-upload'),emuUploadStatus=document.getElementById('emu-system-upload-status');
emuFileKinds.addEventListener('change',()=>{{emuFileInput.value='';emuFileInput.accept=emuFileKinds.selectedOptions[0].dataset.accept;}});
emuFileInput.accept=emuFileKinds.selectedOptions[0].dataset.accept;
emuUploadButton.addEventListener('click',async()=>{{const file=emuFileInput.files[0];if(!file){{emuUploadStatus.textContent={json.dumps(tr("Seleziona prima un file.", "Choose a file first."), ensure_ascii=False)};return;}}emuUploadButton.disabled=true;emuUploadStatus.textContent={json.dumps(tr("Trasferimento in corso…", "Transferring…"), ensure_ascii=False)};try{{const query=new URLSearchParams({{kind:emuFileKinds.value,filename:file.name}});const response=await fetch('/emu/upload/{token}?'+query,{{method:'POST',headers:{{'Content-Type':'application/octet-stream'}},body:file}});const result=await response.json();if(!response.ok)throw new Error(result.detail||'Upload failed');emuUploadStatus.textContent=result.message+' '+result.path;emuFileInput.value='';}}catch(error){{emuUploadStatus.textContent=error.message||{json.dumps(tr("Invio non riuscito.", "Transfer failed."), ensure_ascii=False)};}}finally{{emuUploadButton.disabled=false;}}}});</script></section>'''


def _helper_system_files_panel(token, language="it"):
    english = not str(language).lower().startswith("it")
    tr = (lambda it, en: en) if english else (lambda it, en: it)
    state_labels = {"ready": tr("File collocato", "File placed"),
                    "received": tr("Ricevuto · attende installazione", "Received · waiting for install"),
                    "manual": tr("Ricevuto · serve un passaggio", "Received · one step remains"),
                    "missing": tr("Da inviare", "Not sent yet")}
    statuses = _helper_system_file_statuses()
    cards = "".join(
        f'<article class="system-file-status"><div><strong>{html.escape(EMU_HELPER_FILES[kind]["label"])}</strong>'
        f'<span class="state-pill {"connected" if status["state"] == "ready" else "pending" if status["state"] in ("received", "manual") else ""}" data-system-file-state="{kind}">{html.escape(state_labels[status["state"]])}</span></div>'
        f'<p data-system-file-detail="{kind}">{html.escape(status["detail_en"] if english else status["detail"])}</p></article>'
        for kind, status in statuses.items()
    )
    panel = _helper_system_files_panel_base(token, language)
    panel = panel.replace("sul tuo PC", "sul dispositivo", 1).replace(
        "on your PC", "on this device", 1)
    panel = panel.replace('<label for="emu-file-kind">',
                          '<div class="system-file-status-list" aria-live="polite">' + cards + '</div><label for="emu-file-kind">', 1)
    labels_json = json.dumps(state_labels, ensure_ascii=False)
    initializer = (
        "const helperEnglish=" + ("true" if english else "false") + ";"
        "const emuSystemFileLabels=" + labels_json + ";"
        "function updateEmuSystemFileStatuses(statuses){for(const [kind,status] of Object.entries(statuses||{})){"
        "const pill=document.querySelector('[data-system-file-state=\\\"'+kind+'\\\"]');"
        "const detail=document.querySelector('[data-system-file-detail=\\\"'+kind+'\\\"]');"
        "if(pill){pill.textContent=emuSystemFileLabels[status.state]||status.state;"
        "pill.classList.toggle('connected',status.state==='ready');"
        "pill.classList.toggle('pending',status.state==='received'||status.state==='manual');}"
        "if(detail)detail.textContent=(helperEnglish?status.detail_en:status.detail)||'';}}"
    )
    panel = panel.replace("const emuFileKinds=", initializer + "const emuFileKinds=", 1)
    panel = panel.replace("emuUploadStatus.textContent=result.message+' '+result.path;",
                          "emuUploadStatus.textContent=result.message;updateEmuSystemFileStatuses(result.statuses);", 1)
    style = '<style>.system-file-status-list{display:grid;gap:10px;margin:16px 0}.system-file-status{padding:13px;border:1px solid #343943;border-radius:12px;background:#171a22}.system-file-status>div{display:flex;align-items:center;justify-content:space-between;gap:10px}.system-file-status strong{font-size:13px}.system-file-status p{margin:8px 0 0;font-size:12px}.system-file-status .state-pill{flex:none}</style>'
    return panel.replace('<section class="key-panel system-files">',
                         '<section class="key-panel system-files">' + style, 1)


def _helper_remote_control_panel(token, language="it"):
    english = not str(language).lower().startswith("it")
    tr = (lambda it, en: en) if english else (lambda it, en: it)
    pair = _steam_pair_is_current(token)
    active = bool(pair and pair.get("remote_enabled"))
    text = {
        "title": tr("Telecomando PC", "PC remote control"),
        "description": tr("Il touchpad muove il puntatore del PC; puoi scrivere nell’applicazione attiva. Usalo solo su una rete fidata.", "The touchpad moves the PC pointer; typing goes to the active app. Use only on a trusted network."),
        "enable": tr("Attiva telecomando", "Enable remote control"),
        "disable": tr("Disconnetti", "Disconnect"),
        "hold": tr("Tieni premuto clic sinistro", "Hold left button"),
        "release": tr("Rilascia clic sinistro", "Release left button"),
        "ready": tr("Controllo attivo · tocca per muovere e premi per trascinare.", "Control active · touch to move and hold to drag."),
        "off": tr("Controllo disattivato", "Control is off"),
        "starting": tr("Attivazione…", "Enabling…"),
        "error": tr("Connessione non riuscita. Riprova.", "Connection failed. Try again."),
        "pad": tr("Touchpad", "Touchpad"),
        "right": tr("Clic destro", "Right click"),
        "up": tr("Scorri su", "Scroll up"),
        "down": tr("Scorri giù", "Scroll down"),
        "keyboard": tr("Tastiera", "Keyboard"),
        "placeholder": tr("Scrivi qui…", "Type here…"),
        "send": tr("Invia", "Send"),
        "enter": tr("Invio", "Enter"),
        "tab": "Tab",
        "backspace": tr("Cancella", "Backspace"),
        "escape": "Esc",
    }
    labels = json.dumps(text, ensure_ascii=False)
    token_json = json.dumps(token)
    initial = "true" if active else "false"
    return '''<section class="remote-panel" aria-labelledby="remote-title">
<style>
.remote-panel{margin-top:18px;padding:20px;border:1px solid #454957;border-radius:16px;background:#11141b}
.remote-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.remote-head h2{margin:0}.remote-state{color:#a5a5b2;font-size:12px}.remote-state.on{color:#9de2b3}
.remote-panel button{width:auto;min-width:88px;margin:0;padding:10px 14px}
.remote-pad{height:190px;margin:14px 0 10px;border:1px solid #555b6b;border-radius:15px;background:linear-gradient(145deg,#222631,#171a22);display:grid;place-items:center;color:#c8bfff;touch-action:none;user-select:none;-webkit-user-select:none}
.remote-buttons{display:flex;gap:8px;flex-wrap:wrap}.remote-keys{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
.remote-keyform{display:flex;gap:8px;align-items:stretch;margin-top:14px}.remote-keyform input{min-width:0;flex:1;margin:0}
.remote-note{font-size:12px;margin:10px 0 0}.remote-panel [hidden]{display:none!important}
</style>
<div class="remote-head"><div><h2 id="remote-title">__TITLE__</h2><p class="remote-note">__DESCRIPTION__</p></div><div><span id="remote-state" class="remote-state">__STATE__</span><button id="remote-toggle" type="button" class="secondary">__TOGGLE__</button></div></div>
<div id="remote-controls" hidden>
<div id="remote-pad" class="remote-pad" role="application" aria-label="__PAD__"><span>▦ &nbsp; __PAD__</span></div>
<div class="remote-buttons"><button type="button" data-remote-click="right">__RIGHT__</button><button type="button" id="remote-left-hold">__HOLD__</button><button type="button" data-remote-wheel="120">__UP__</button><button type="button" data-remote-wheel="-120">__DOWN__</button></div>
<form id="remote-keyform" class="remote-keyform"><input id="remote-text" type="text" inputmode="text" autocomplete="off" autocapitalize="off" placeholder="__PLACEHOLDER__" maxlength="256"><button type="submit">__SEND__</button></form>
<div class="remote-keys"><button type="button" data-remote-key="ENTER">__ENTER__</button><button type="button" data-remote-key="TAB">__TAB__</button><button type="button" data-remote-key="BACKSPACE">__BACKSPACE__</button><button type="button" data-remote-key="ESC">__ESCAPE__</button></div>
</div>
<script>
(()=>{
const token=__TOKEN__, labels=__LABELS__, toggle=document.getElementById('remote-toggle'), state=document.getElementById('remote-state'), controls=document.getElementById('remote-controls'), pad=document.getElementById('remote-pad');
let enabled=__ACTIVE__, pointer=null, lastX=0, lastY=0, pointerMoved=false, leftHeld=false, queue=Promise.resolve(), pending={dx:0,dy:0}, moveTimer=0;
function render(){controls.hidden=!enabled;toggle.textContent=enabled?labels.disable:labels.enable;state.textContent=enabled?labels.ready:labels.off;state.classList.toggle('on',enabled);document.getElementById('remote-left-hold').textContent=leftHeld?labels.release:labels.hold}
function send(action,data={}){queue=queue.then(async()=>{const response=await fetch('/remote/'+action+'/'+token,{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify(data)});if(!response.ok)throw new Error('remote');return response.json()}).catch(()=>{state.textContent=labels.error;state.classList.remove('on');return {ok:false}});return queue}
function setEnabled(value){enabled=value;render()}
toggle.addEventListener('click',async()=>{toggle.disabled=true;state.textContent=labels.starting;try{if(enabled&&pointer!==null)cancelPointer();const result=await send(enabled?'disable':'enable');if(!result.ok)throw new Error('remote');leftHeld=false;setEnabled(!enabled)}catch(_){state.textContent=labels.error}finally{toggle.disabled=false}});
function flushMove(){moveTimer=0;if(!pending.dx&&!pending.dy)return;const data={type:'mouse_move',dx:pending.dx,dy:pending.dy};pending={dx:0,dy:0};send('input',data)}
function move(dx,dy){pending.dx=Math.max(-120,Math.min(120,pending.dx+dx));pending.dy=Math.max(-120,Math.min(120,pending.dy+dy));if(!moveTimer)moveTimer=setTimeout(flushMove,28)}
pad.addEventListener('pointerdown',event=>{if(!enabled)return;event.preventDefault();pointer=event.pointerId;pointerMoved=false;lastX=event.clientX;lastY=event.clientY;try{pad.setPointerCapture(pointer)}catch(_){}});
pad.addEventListener('pointermove',event=>{if(!enabled||pointer!==event.pointerId)return;event.preventDefault();const dx=event.clientX-lastX,dy=event.clientY-lastY;lastX=event.clientX;lastY=event.clientY;if(Math.abs(dx)+Math.abs(dy)>2)pointerMoved=true;if(pointerMoved)move(Math.round(dx*1.6),Math.round(dy*1.6))});
function cancelPointer(){if(pointer!==null){if(moveTimer)flushMove();pointer=null}}
function releasePointer(event){if(pointer!==null&&(!event||event.pointerId===pointer)){const shouldClick=!pointerMoved&&!leftHeld;cancelPointer();if(shouldClick)send('input',{type:'mouse_button',button:'left',down:true}).then(result=>result.ok&&send('input',{type:'mouse_button',button:'left',down:false}))}}
pad.addEventListener('pointerup',releasePointer);pad.addEventListener('pointercancel',cancelPointer);window.addEventListener('blur',cancelPointer);
document.getElementById('remote-left-hold').addEventListener('click',async()=>{if(!enabled)return;const next=!leftHeld;const result=await send('input',{type:'mouse_button',button:'left',down:next});if(result.ok){leftHeld=next;render()}});
document.querySelector('[data-remote-click="right"]').addEventListener('click',()=>{if(enabled)send('input',{type:'mouse_button',button:'right',down:true}).then(()=>send('input',{type:'mouse_button',button:'right',down:false}))});
document.querySelectorAll('[data-remote-wheel]').forEach(button=>button.addEventListener('click',()=>{if(enabled)send('input',{type:'wheel',delta:Number(button.dataset.remoteWheel)})}));
document.querySelectorAll('[data-remote-key]').forEach(button=>button.addEventListener('click',()=>{if(enabled)send('input',{type:'key',key:button.dataset.remoteKey})}));
document.getElementById('remote-keyform').addEventListener('submit',event=>{event.preventDefault();const input=document.getElementById('remote-text'),value=input.value;if(enabled&&value){send('input',{type:'type_text',text:value});input.value='';input.blur()}});
render();
})();
</script>
</section>'''.replace("__TITLE__", html.escape(text["title"])).replace("__DESCRIPTION__", html.escape(text["description"])).replace("__STATE__", html.escape(text["ready"] if active else text["off"])).replace("__TOGGLE__", html.escape(text["disable"] if active else text["enable"])).replace("__HOLD__", html.escape(text["hold"])).replace("__PAD__", html.escape(text["pad"])).replace("__RIGHT__", html.escape(text["right"])).replace("__UP__", html.escape(text["up"])).replace("__DOWN__", html.escape(text["down"])).replace("__PLACEHOLDER__", html.escape(text["placeholder"], quote=True)).replace("__SEND__", html.escape(text["send"])).replace("__ENTER__", html.escape(text["enter"])).replace("__TAB__", html.escape(text["tab"])).replace("__BACKSPACE__", html.escape(text["backspace"])).replace("__ESCAPE__", html.escape(text["escape"])).replace("__TOKEN__", token_json).replace("__LABELS__", labels).replace("__ACTIVE__", initial)


def _emulator_paths(platform: str):
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise HTTPException(status_code=400, detail="Piattaforma emulata non supportata.")
    emulator = spec["emulator"]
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
    install_dir, executable = _emulator_paths("retroarch")
    if not executable:
        return []
    core_dir = os.path.join(os.path.dirname(executable), "cores")
    info_dir = os.path.join(os.path.dirname(executable), "info")
    if not os.path.isdir(core_dir):
        return []
    cores = []
    for filename in os.listdir(core_dir):
        if not filename.lower().endswith("_libretro.dll"):
            continue
        core_path = os.path.realpath(os.path.join(core_dir, filename))
        if os.path.islink(core_path) or not os.path.isfile(core_path):
            continue
        info_path = os.path.join(info_dir, filename[:-4] + ".info")
        core_name = filename[:-4].removesuffix("_libretro")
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


def _retroarch_selected_core(data: Dict[str, Any]):
    selected = str((((_settings_with_defaults(data).get("emulation") or {}).get("retroarch") or {}).get("core")) or "")
    return next((core for core in _retroarch_cores() if core["id"] == selected), None)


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
        extensions = spec["extensions"]
        if platform == "retroarch":
            core = _retroarch_selected_core(data)
            extensions = set(core["extensions"]) if core else set()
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
        if os.path.splitext(game_path)[1].lower() not in extensions:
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
        response = requests.get(
            f"https://api.github.com/repos/{repo}/releases?per_page=20",
            timeout=(15, 30), headers=EMU_GITHUB_HEADERS,
        )
        response.raise_for_status()
        for release in response.json():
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


def _install_emulator(platform: str, force_update=False):
    spec = EMU_PLATFORMS.get(platform)
    if not spec:
        raise ValueError("Piattaforma emulata non supportata.")
    emulator = spec["emulator"]
    if emulator == "duckstation":
        return _install_duckstation(force_update=force_update)

    with _emu_install_lock:
        install_dir, executable = _find_installed_executable(emulator)
        if executable and not force_update:
            return install_dir, executable
        package = _resolve_emulator_package(emulator)
        parsed_url = urllib.parse.urlparse(package["url"])
        if parsed_url.scheme != "https" or parsed_url.hostname not in EMU_PACKAGE_HOSTS:
            raise ValueError("La fonte del download non è tra quelle ufficiali consentite.")
        if package["size"] > EMU_MAX_ARCHIVE:
            raise ValueError("Il pacchetto emulatore supera il limite di download consentito.")

        os.makedirs(paths.EMULATORS_DIR, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{emulator}-", dir=paths.EMULATORS_DIR) as temporary:
            archive_path = os.path.join(temporary, package["name"])
            extract_path = os.path.join(temporary, "extracted")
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
    return {
        "platform": platform,
        "platform_name": spec["name"],
        "emulator": config.get("emulator", spec["emulator"]),
        "installed": bool(executable),
        "install_dir": install_dir,
        "manual_setup": EMU_MANUAL_SETUP.get(platform, ""),
        "games_dir": config.get("games_dir", ""),
        "core": config.get("core", ""),
        "cores": _retroarch_cores() if platform == "retroarch" else [],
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
    supported = set(selected_core["extensions"]) if selected_core else spec["extensions"]
    games = []
    custom_covers = data.get("custom_covers", {})
    custom_backgrounds = data.get("custom_backgrounds", {})
    sgdb_cache = data.get("sgdb_cache", {})
    if games_dir and os.path.isdir(games_dir):
        try:
            for root, dirs, filenames in os.walk(games_dir, followlinks=False):
                dirs[:] = [name for name in dirs if not os.path.islink(os.path.join(root, name))]
                for filename in filenames:
                    path = os.path.join(root, filename)
                    if (os.path.islink(path) or os.path.splitext(filename)[1].lower() not in supported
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
        raise HTTPException(status_code=400, detail="Seleziona prima la cartella dei giochi PS1.")
    if not executable and platform == "retroarch":
        raise HTTPException(status_code=400, detail=f"RetroArch non trovato in {install_dir}.")
    if not executable:
        raise HTTPException(status_code=400, detail="DuckStation non è installato.")
    try:
        inside_games_folder = os.path.commonpath((games_dir, game_path)) == games_dir
    except ValueError:
        inside_games_folder = False
    if not inside_games_folder or not os.path.isfile(game_path):
        raise HTTPException(status_code=400, detail="Il gioco selezionato non appartiene alla cartella PS1 configurata.")
    launch_core = _retroarch_selected_core(data) if spec["emulator"] == "retroarch" else None
    if spec["emulator"] == "retroarch" and not launch_core:
        raise HTTPException(status_code=400, detail="Scegli un core RetroArch installato e compatibile.")
    supported_extensions = set(launch_core["extensions"]) if launch_core else spec["extensions"]
    if os.path.splitext(game_path)[1].lower() not in supported_extensions:
        raise HTTPException(status_code=400, detail=f"Formato {spec['label']} non supportato.")
    try:
        emulator = spec["emulator"]
        if emulator == "retroarch":
            core = launch_core
            if not core:
                raise HTTPException(status_code=400, detail="Scegli un core RetroArch installato e compatibile.")
            args = [executable, "-L", core["path"], "--fullscreen", game_path]
        elif emulator == "duckstation":
            args = [executable, "-fullscreen", "--", game_path]
        elif emulator == "pcsx2":
            args = [executable, "-fullscreen", "-batch", "--", game_path]
        elif emulator == "ppsspp":
            args = [executable, "--fullscreen", game_path]
        elif emulator == "dolphin":
            args = [executable, f"--exec={game_path}", "--config=Dolphin.Display.Fullscreen=True"]
        elif emulator == "cemu":
            args = [executable, "-f", "-g", game_path]
        elif emulator == "eden":
            args = [executable, "-f", "-g", game_path]
        else:
            args = [executable, "--fullscreen", game_path]
        subprocess.Popen(args, cwd=install_dir, shell=False)
        cache_manager.set_game_mode(True)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Avvio del gioco non riuscito: {exc}")
    return {"status": "launched", "name": os.path.splitext(os.path.basename(game_path))[0]}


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
    return {"status": "ok", "platform": platform, "games_dir": folder}


@app.get("/api/emu/directories")
def emulator_directories(path: Optional[str] = Query(default=None)):
    """List directories only for FEYORA's local, gamepad-driven folder picker."""
    entries = []
    if not path:
        candidates = []
        home = os.path.expanduser("~")
        for label, candidate in (("Desktop", os.path.join(home, "Desktop")),
                                 ("Documenti", os.path.join(home, "Documents")),
                                 ("Download", os.path.join(home, "Downloads"))):
            if os.path.isdir(candidate):
                candidates.append((label, os.path.realpath(candidate)))
        if os.name == "nt":
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                candidate = f"{letter}:\\"
                if os.path.isdir(candidate):
                    candidates.append((f"Unità {letter}:", candidate))
        else:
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
        raise HTTPException(status_code=400, detail="Configura Steam ID e chiave Web API nelle impostazioni Libreria.")
    cache_id = f"steam-owned-games:{steam_id}"
    if not force:
        hit = cache_manager.get("Metadata", cache_id)
        if hit is not None:
            return hit
    try:
        games = _request_steam_owned_games(key, steam_id)
        cache_manager.put("Metadata", cache_id, games, ttl=300, priority=1)
        return games
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail="Steam non ha restituito la libreria. Verifica la chiave, lo SteamID e la privacy del profilo.")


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
    # Prefer a typical home LAN address over VPN/virtual adapter ranges.
    candidates.sort(key=lambda item: (0 if item[0].startswith(("192.168.", "10.")) else 1, item[0]))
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
        expected = urllib.parse.urlsplit(pair["base_url"])
        matches = (received.scheme == expected.scheme
                   and received.hostname == expected.hostname
                   and received.port == expected.port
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
        f"/remote/enable/{pair.get('token', '')}",
        f"/remote/disable/{pair.get('token', '')}",
        f"/remote/input/{pair.get('token', '')}",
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


def _windows_remote_input(event):
    if sys.platform != "win32":
        raise RuntimeError("Il controllo remoto del PC è disponibile solo su Windows.")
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


def _steam_pair_stop(token=None):
    global _steam_setup
    with _steam_setup_lock:
        pair = _steam_setup
        if not pair or (token and not secrets.compare_digest(pair.get("token", ""), str(token))):
            return
        _steam_setup = None
        release_mouse = bool(pair.get("remote_mouse_down"))
        pair["remote_mouse_down"] = False
        pair["remote_enabled"] = False
    if release_mouse and sys.platform == "win32":
        try:
            _windows_remote_input({"type": "mouse_button", "button": "left", "down": False})
        except Exception:
            pass
    pair["server"].should_exit = True
    try:
        pair["socket"].close()
    except OSError:
        pass


steam_pair_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

@steam_pair_app.middleware("http")
async def steam_pair_guard(request: Request, call_next):
    token = request.url.path.rsplit("/", 1)[-1]
    pair = _steam_pair_is_current(token)
    if not pair:
        return JSONResponse({"detail": "Sessione QR scaduta o non valida."}, status_code=404)
    host = request.headers.get("host", "").lower()
    if host != f"{pair['ip']}:{pair['port']}".lower():
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)
    client_ip = request.client.host if request.client else ""
    try:
        if ipaddress.ip_address(client_ip) not in pair["network"]:
            return JSONResponse({"detail": "Accesso consentito solo dalla rete locale."}, status_code=403)
    except ValueError:
        return JSONResponse({"detail": "Forbidden client"}, status_code=403)
    origin = request.headers.get("origin")
    if not _steam_pair_origin_allowed(
            origin, pair, method=request.method, path=request.url.path):
        return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    return response


@steam_pair_app.post("/remote/enable/{token}")
def helper_remote_enable(token: str):
    pair = _steam_pair_is_current(token)
    if not pair:
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta.")
    if sys.platform != "win32":
        raise HTTPException(status_code=501, detail="Il controllo remoto del PC è disponibile solo su Windows.")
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
        release_mouse = bool(pair.get("remote_mouse_down"))
        pair["remote_mouse_down"] = False
    if release_mouse and sys.platform == "win32":
        _windows_remote_input({"type": "mouse_button", "button": "left", "down": False})
    return {"ok": True, "enabled": False}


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
            _windows_remote_input(event)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Impossibile inviare l’input al PC.") from exc
        if event["type"] == "mouse_button" and event["button"] == "left":
            pair["remote_mouse_down"] = event["down"]
    return {"ok": True}


def _feyora_helper_page(token, language="it", message="", epic_login_url=""):
    english = not str(language).lower().startswith("it")
    tr = (lambda it, en: en) if english else (lambda it, en: it)
    pair = _steam_pair_is_current(token)
    if not pair:
        return "<!doctype html><html><meta charset=utf-8><title>FEYORA Helper</title><p>Sessione scaduta. Torna a FEYORA e genera un nuovo QR.</p></html>"

    steam_verified = bool(pair.get("steam_id"))
    steam_connected = pair.get("status") == "complete" or bool((pair.get("existing_accounts") or {}).get("steam"))
    steam_state = tr("Connesso a FEYORA", "Connected to FEYORA") if steam_connected else (tr("Accesso verificato", "Sign-in verified") if steam_verified else tr("Non connesso", "Not connected"))
    if steam_connected:
        steam_action = f'<span class="state-pill connected">✓ {tr("Connesso", "Connected")}</span>'
    elif steam_verified:
        steam_action = f'<span class="state-pill pending">{tr("Completa configurazione", "Finish setup")}</span>'
    else:
        steam_action = f'<a class="primary" href="/login/{token}">{tr("Connetti a Steam", "Connect to Steam")}</a>'

    key_form = ""
    if steam_verified and pair.get("status") != "complete":
        key_form = f'''<section class="key-panel"><h2>{tr("Completa il collegamento Steam", "Finish connecting Steam")}</h2><p>{tr("Crea o recupera la tua chiave Web API Steam.", "Create or retrieve your Steam Web API key.")}</p>
<form method="post" action="/save-key/{token}" autocomplete="off"><label for="steam-api-key">{tr("Chiave Web API Steam", "Steam Web API key")}</label>
<input id="steam-api-key" name="key" type="password" inputmode="text" autocomplete="off" autocapitalize="off" spellcheck="false" required minlength="32" maxlength="32" pattern="[a-fA-F0-9]{{32}}" placeholder="32 caratteri">
<button class="primary" type="submit">{tr("Verifica e collega", "Verify and connect")}</button></form>
<a class="secondary" href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noopener noreferrer">{tr("Apri la pagina API di Steam", "Open Steam API page")}</a>
<small>{tr("Attenzione: la chiave viene inviata tramite HTTP sulla rete Wi-Fi locale. Usalo solo su una rete fidata; puoi revocarla dalla pagina Steam. La chiave viene salvata solo sul PC.", "Warning: the key is sent over HTTP on your local Wi-Fi. Use only on a trusted network; you can revoke it on Steam. The key is saved only on the PC.")}</small></section>'''

    notice = html.escape(message) if message else (
        tr("Grande! Steam è connesso a FEYORA.", "Great! Steam is connected to FEYORA.") if pair.get("status") == "complete" else
        (tr("Accesso Steam verificato. Completa il passaggio della chiave API qui sotto.", "Steam sign-in verified. Finish the API key step below.") if steam_verified else
         tr("Qui puoi vedere gli account collegati e avviare la configurazione disponibile.", "See connected accounts and start an available setup here.")))
    epic_connected = epic_account.is_connected()
    notice_class = "ok" if epic_connected else "error" if message else ("ok" if pair.get("status") == "complete" else "")
    epic_status = tr("Account Epic collegato a FEYORA.", "Epic account connected to FEYORA.") if epic_connected else tr("Accedi a Epic dal browser, poi incolla qui il codice di ritorno.", "Sign in to Epic in your browser, then paste the return code here.")
    epic_state = tr("Connesso a FEYORA", "Connected to FEYORA") if epic_connected else tr("Non connesso", "Not connected")
    if epic_connected:
        epic_action = f'<span class="state-pill connected">{tr("Già collegato", "Already connected")}</span>'
    elif epic_login_url:
        login_href = html.escape(epic_login_url, quote=True)
        epic_action = f'''<a class="primary" href="{login_href}" target="_blank" rel="noopener noreferrer">{tr("Apri Epic e accedi", "Open Epic and sign in")}</a>
<form class="epic-code-form" method="post" action="/epic/submit/{token}"><label for="epic-callback">{tr("Codice o URL di ritorno Epic", "Epic return code or URL")}</label>
<input id="epic-callback" name="callback" type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" required maxlength="4096" placeholder="authorizationCode Epic">
<button class="primary" type="submit">{tr("Completa il collegamento", "Finish connecting")}</button>
<small>{tr("Dopo l'accesso, copia l'URL mostrato dal browser (o il solo codice) e incollalo qui. Il codice è monouso; i token restano sul PC.", "After signing in, copy the URL shown by the browser (or just its code) and paste it here. The code is single-use; tokens stay on this PC.")}</small></form>'''
    else:
        epic_action = f'<form method="post" action="/epic/start/{token}"><button class="primary" type="submit">{tr("Collega Epic Games", "Connect Epic Games")}</button></form>'
    xbox_status = tr("Integrazione non ancora disponibile", "Integration not available yet")
    return f"""<!doctype html><html lang="{'en' if english else 'it'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="dark"><title>FEYORA Helper</title>
<style>*{{box-sizing:border-box}}body{{margin:0;padding:22px;background:#0b0e14;color:#f1f0f7;font:16px/1.5 Manrope,system-ui,sans-serif;min-height:100vh;display:grid;place-items:center}}main{{width:min(100%,780px);padding:clamp(22px,5vw,40px);border:1px solid #343943;border-radius:24px;background:#171a22;box-shadow:0 24px 70px #0009}}.brand{{display:flex;align-items:center;gap:11px;color:#c8bfff;font:800 14px Sora,system-ui,sans-serif;letter-spacing:.1em;text-transform:uppercase}}.brand-icon{{width:40px;height:40px;display:grid;place-items:center;border-radius:12px;background:#28243b;color:#c8bfff;font-size:21px}}h1{{margin:24px 0 8px;font:800 clamp(1.45rem,5vw,2rem)/1.2 Sora,system-ui,sans-serif}}h2{{font:750 1.1rem/1.3 Sora,system-ui,sans-serif}}p{{color:#b8b8c5;line-height:1.55}}.notice{{margin:18px 0;padding:12px 15px;border:1px solid #343943;border-radius:13px;background:#11141b;color:#dedce8}}.ok{{color:#9de2b3;border-color:#385845}}.error{{color:#ffb4ab;border-color:#70413e}}.stores{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr));gap:12px;margin-top:18px}}.store{{min-width:0;padding:17px;border:1px solid #343943;border-radius:16px;background:#11141b}}.store-head{{display:flex;align-items:center;justify-content:space-between;gap:8px}}.store h2{{margin:0}}.store p{{min-height:44px;margin:9px 0 12px;font-size:13px}}.state-pill{{display:inline-flex;align-items:center;justify-content:center;min-height:28px;padding:5px 9px;border-radius:999px;background:#292c35;color:#c1c0cb;font-size:11px;font-weight:800;white-space:nowrap}}.state-pill.connected{{background:#203a2d;color:#a6e7b7}}.state-pill.pending{{background:#3c3523;color:#f1d995}}a,button{{display:flex;align-items:center;justify-content:center;gap:9px;width:100%;margin:10px 0 0;padding:13px 16px;border:1px solid transparent;border-radius:12px;background:#c8bfff;color:#211d31;font:750 14px Sora,system-ui,sans-serif;text-decoration:none;cursor:pointer}}a:focus-visible,button:focus-visible,input:focus-visible{{outline:3px solid #9f91ff;outline-offset:3px}}button:disabled{{background:#292c35;color:#777986;cursor:not-allowed}}.key-panel{{margin-top:18px;padding:20px;border:1px solid #454957;border-radius:16px;background:#11141b}}.key-panel h2{{margin:0}}label{{display:block;margin:12px 0 7px;color:#f1f0f7;font-weight:700}}input{{width:100%;padding:14px;border:1px solid #454957;border-radius:12px;background:#0b0e14;color:#f1f0f7;font-size:1rem}}.secondary{{border-color:#454957;background:#20232d;color:#e5e1f3}}small,.footnote{{display:block;margin-top:12px;color:#a5a5b2;line-height:1.5;font-size:12px}}@media(max-width:520px){{body{{padding:12px}}main{{padding:21px 17px;border-radius:19px}}}}</style></head><body><main>
<div class="brand"><span class="brand-icon" aria-hidden="true">✦</span><span>FEYORA HELPER</span></div>
<style>
@keyframes helper-enter {{ from {{ opacity: 0; transform: translateY(10px) scale(.99); }} to {{ opacity: 1; transform: translateY(0) scale(1); }} }}
@keyframes helper-card-enter {{ from {{ opacity: 0; transform: translateY(8px); }} to {{ opacity: 1; transform: translateY(0); }} }}
main {{ animation: helper-enter .28s cubic-bezier(.2,.8,.2,1) both; }}
.store {{ animation: helper-card-enter .3s cubic-bezier(.2,.8,.2,1) both; transition: transform .18s ease, border-color .18s ease, background .18s ease; }}
.store:nth-child(2) {{ animation-delay: 50ms; }} .store:nth-child(3) {{ animation-delay: 100ms; }}
.store:hover {{ transform: translateY(-2px); border-color: #625d78; }}
a,button {{ transition: transform .16s ease, filter .16s ease, box-shadow .16s ease; }}
a:hover,button:not(:disabled):hover {{ transform: translateY(-1px); filter: brightness(1.07); box-shadow: 0 7px 20px #0004; }}
a:active,button:not(:disabled):active {{ transform: scale(.985); }}
.notice {{ animation: helper-card-enter .24s ease-out both; }}
@media (prefers-reduced-motion: reduce) {{ *,*::before,*::after {{ animation-duration: .01ms !important; animation-delay: 0ms !important; transition-duration: .01ms !important; }} }}
</style>
<h1>{tr("Accedi ai tuoi store con FEYORA Helper", "Sign in to your stores with FEYORA Helper")}</h1>
<p>{tr("Scegli uno store e controlla qui quali account sono già collegati. Per Steam, l’accesso avviene direttamente sul sito ufficiale: FEYORA non riceve la password né i codici Steam Guard.", "Choose a store and check which accounts are connected. Steam sign-in happens on its official website: FEYORA never receives your password or Steam Guard codes.")}</p>
<p class="notice {notice_class}" role="status">{notice}</p>
<section class="stores" aria-label="{tr('Account store', 'Store accounts')}">
<article class="store"><div class="store-head"><h2>Steam</h2><span class="state-pill {'connected' if steam_connected else 'pending' if steam_verified else ''}">{steam_state}</span></div><p>{tr("Collega il tuo account Steam e abilita la libreria.", "Connect your Steam account and enable its library.")}</p>{steam_action}</article>
<article class="store"><div class="store-head"><h2>Epic Games</h2><span class="state-pill {'connected' if epic_connected else ''}">{epic_state}</span></div><p>{epic_status}</p>{epic_action}</article>
<article class="store"><div class="store-head"><h2>Xbox</h2><span class="state-pill">{tr("Non connesso", "Not connected")}</span></div><p>{xbox_status}</p><button type="button" disabled>{tr("Connetti a Xbox", "Connect to Xbox")}</button></article>
</section>{_helper_remote_control_panel(token, language)}{key_form}{_helper_system_files_panel(token, language)}<p class="footnote">{tr("Puoi chiudere questa pagina dopo aver completato la configurazione.", "You can close this page after completing setup.")}</p></main></body></html>"""


@steam_pair_app.post("/emu/upload/{token}")
async def helper_upload_system_file(token: str, request: Request):
    if not _steam_pair_is_current(token):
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
            if emulator_for_kind == "duckstation":
                target_path = os.path.join(executable_dir, "bios", target_name)
            elif emulator_for_kind == "pcsx2":
                target_path = os.path.join(executable_dir, "bios", target_name)
            else:
                target_path = os.path.join(executable_dir, "keys.txt")
            integrated = True
    language = request.headers.get("accept-language", "it")
    if str(language).lower().startswith("it"):
        message = "File copiato nella cartella dell’emulatore." if integrated else "File ricevuto da FEYORA; verrà copiato nella cartella dell’emulatore quando lo installerai."
        if kind == "rpcs3_firmware":
            message = "Firmware ricevuto. RPCS3 richiede ancora l’installazione manuale dal suo menu File."
        elif kind == "pcsx2_bios":
            message += " Al primo avvio seleziona il BIOS rilevato nella procedura guidata."
    else:
        message = "File copied to the emulator folder." if integrated else "File received by FEYORA; it will be copied when you install the emulator."
        if kind == "rpcs3_firmware":
            message = "Firmware received. RPCS3 still requires manual installation from its File menu."
        elif kind == "pcsx2_bios":
            message += " Select the detected BIOS in the first-run wizard."
    return {"ok": True, "message": message, "path": target_path, "size": total,
            "integrated": integrated, "statuses": _helper_system_file_statuses()}


def _steam_connect_page(token, language="it", message=""):
    return _feyora_helper_page(token, language, message)


def _steam_connect_page_legacy(token, language="it", message=""):
    english = not str(language).lower().startswith("it")
    tr = (lambda it, en: en) if english else (lambda it, en: it)
    pair = _steam_pair_is_current(token)
    if not pair:
        return "<!doctype html><meta charset=utf-8><title>FEYORA</title><p>Sessione scaduta. Torna a FEYORA e genera un nuovo QR.</p>"
    connected = bool(pair.get("steam_id"))
    success = pair.get("status") == "complete"
    key_form = ""
    if connected and not success:
        key_form = f'''<section><p>{tr('Crea o recupera la tua chiave Web API Steam.', 'Create or retrieve your Steam Web API key.')}</p>
<form method="post" action="/save-key/{token}" autocomplete="off"><label for="steam-api-key">{tr('Chiave Web API Steam', 'Steam Web API key')}</label>
<input id="steam-api-key" name="key" type="password" inputmode="text" autocomplete="off" autocapitalize="off" spellcheck="false" required minlength="32" maxlength="32" pattern="[a-fA-F0-9]{{32}}" placeholder="32 caratteri">
<button type="submit">{tr('Verifica e collega', 'Verify and connect')}</button></form>
<small>{tr('Attenzione: la chiave viene inviata tramite HTTP sulla rete Wi-Fi locale. Usalo solo su una rete fidata; puoi revocarla dalla pagina Steam.', 'Warning: the key is sent over HTTP on your local Wi-Fi. Use only on a trusted network; you can revoke it on Steam.')}</small></section>'''
    body = f"""<!doctype html><html lang="{'en' if english else 'it'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FEYORA · Steam</title>
<style>*{{box-sizing:border-box}}body{{margin:0;padding:22px;background:#0b0e14;color:#f1f0f7;font:16px/1.5 Manrope,system-ui,sans-serif;min-height:100vh;display:grid;place-items:center}}main{{width:min(92vw,520px);padding:clamp(24px,6vw,40px);border:1px solid #343943;border-radius:24px;background:#171a22;box-shadow:0 24px 70px #0009}}.brand{{display:flex;align-items:center;gap:10px;color:#c8bfff;font:700 14px Sora,system-ui,sans-serif;letter-spacing:.08em;text-transform:uppercase}}.brand-icon{{width:38px;height:38px;display:grid;place-items:center;border-radius:12px;background:#28243b;color:#c8bfff;font-size:20px}}h1{{margin:24px 0 12px;font:700 clamp(1.45rem,5vw,1.8rem)/1.2 Sora,system-ui,sans-serif}}p{{color:#b8b8c5;line-height:1.55}}a,button{{display:flex;align-items:center;justify-content:center;gap:9px;width:100%;margin:12px 0;padding:14px 18px;border:1px solid transparent;border-radius:14px;background:#c8bfff;color:#211d31;font:700 15px Sora,system-ui,sans-serif;text-decoration:none;cursor:pointer}}a:focus-visible,button:focus-visible,input:focus-visible{{outline:3px solid #9f91ff;outline-offset:3px}}section{{margin-top:18px;padding:18px;border:1px solid #343943;border-radius:16px;background:#11141b}}label{{display:block;margin:12px 0 7px;color:#f1f0f7;font-weight:700}}input{{width:100%;padding:14px;border:1px solid #454957;border-radius:12px;background:#0b0e14;color:#f1f0f7;font-size:1rem}}small{{display:block;margin-top:12px;color:#a5a5b2;line-height:1.5}}.ok{{color:#9de2b3}}.error{{color:#ffb4ab}}[hidden]{{display:none!important}}</style><main>
<div class="brand"><span class="brand-icon">✦</span><span>FEYORA <span aria-hidden="true">·</span> STEAM</span></div>
<h1>{tr('Collega Steam a FEYORA', 'Connect Steam to FEYORA')}</h1>
<p>{tr('L’accesso avviene direttamente su Steam. FEYORA non riceve né vede la tua password o i codici Steam Guard.', 'Sign-in happens directly on Steam. FEYORA never receives your password or Steam Guard codes.')}</p>
<p id="message" class="{'ok' if success else 'error' if message else ''}">{html.escape(message) if message else (tr('Grande! il tuo Steam è connesso!', 'Great! Your Steam is connected!') if success else (tr('Account Steam verificato. Ora crea o recupera la chiave Web API.', 'Steam account verified. Now create or retrieve your Web API key.') if connected else tr('Primo passaggio: accedi con Steam.', 'Step one: sign in with Steam.')))}</p>
<a href="/login/{token}" {'hidden' if connected or success else ''}>{tr('Accedi con Steam', 'Sign in with Steam')}</a>
<section {'hidden' if not connected or success else ''}><p>{tr('Apri la pagina ufficiale Steam. Dopo aver creato la chiave, inseriscila nel dialogo FEYORA sul PC: non viene inviata attraverso la rete Wi-Fi.', 'Open Steam’s official page. After creating the key, enter it in FEYORA on the PC; it is not sent over Wi-Fi.')}</p>
<a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noopener noreferrer">{tr('Apri la pagina API di Steam', 'Open Steam API page')}</a>
<small>{tr('I dettagli dei giochi del profilo devono essere pubblici. La chiave resta sul PC.', 'Your profile game details must be public. The key stays on this PC.')}</small></section>
{key_form}
<p><small>{tr('Puoi chiudere questa pagina dopo il messaggio di conferma.', 'You can close this page after the confirmation.')}</small></p></main></html>"""
    if connected and not success:
        # Hide the legacy explanatory block; the following block contains the phone form.
        body = body.replace("<section ", "<section hidden ", 1)
    return body


@steam_pair_app.get("/connect/{token}")
async def steam_pair_home(token: str, request: Request):
    return HTMLResponse(_steam_connect_page(token, request.headers.get("accept-language", "it")))


@steam_pair_app.post("/epic/start/{token}")
async def epic_helper_start(token: str, request: Request):
    if not _steam_pair_is_current(token):
        raise HTTPException(status_code=404, detail="Sessione Helper scaduta. Genera un nuovo QR da FEYORA.")
    language = request.headers.get("accept-language", "it")
    if epic_account.is_connected():
        message = "Epic è già collegato a FEYORA." if str(language).lower().startswith("it") else "Epic is already connected to FEYORA."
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
    language = request.headers.get("accept-language", "it")
    try:
        epic_account.finish_login(value)
        message = "Grande! Epic è collegato a FEYORA." if str(language).lower().startswith("it") else "Great! Epic is connected to FEYORA."
    except ValueError as exc:
        message = str(exc)
    return HTMLResponse(_feyora_helper_page(token, language, message))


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
        return HTMLResponse(_steam_connect_page(token, request.headers.get("accept-language", "it"),
                                                "Risposta di accesso Steam non valida. Riprova."), status_code=400)
    nonce = params.get("openid.response_nonce", "")
    with _steam_setup_lock:
        if not nonce or len(nonce) > 128 or nonce in pair["nonces"]:
            return HTMLResponse(_steam_connect_page(token, request.headers.get("accept-language", "it"),
                                                    "Questa risposta di accesso è già stata usata."), status_code=400)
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
        return HTMLResponse(_steam_connect_page(token, request.headers.get("accept-language", "it"),
                                                "Steam non ha confermato l’accesso. Riprova."), status_code=400)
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
        return HTMLResponse(_steam_connect_page(token, request.headers.get("accept-language", "it"), exc.detail),
                            status_code=exc.status_code)
    return RedirectResponse(f"/connect/{token}", status_code=303)


@app.post("/api/steam/setup/start")
def steam_setup_start():
    global _steam_setup
    with _steam_setup_lock:
        active = _steam_setup
    if active:
        _steam_pair_stop(active["token"])
    ip, network = _steam_lan_address()
    if not ip:
        raise HTTPException(status_code=503, detail="Nessun indirizzo IPv4 locale disponibile. Collega il PC alla stessa rete del telefono.")
    token = secrets.token_urlsafe(32)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("0.0.0.0", 0))
        sock.listen(8)
    except OSError as exc:
        sock.close()
        raise HTTPException(status_code=503, detail=f"Non posso aprire una porta temporanea sulla rete locale: {exc}")
    port = sock.getsockname()[1]
    base_url = f"http://{ip}:{port}"
    config = uvicorn.Config(steam_pair_app, host="0.0.0.0", port=port, log_config=None,
                            log_level="warning", access_log=False, http="h11", ws="none", lifespan="off")
    pair_server = uvicorn.Server(config)
    saved_settings = _settings_with_defaults(load_data())
    existing_accounts = {
        "steam": bool(saved_settings.get("steam_id") and saved_settings.get("steam_web_api_key")),
        "epic": False,
        "xbox": False,
    }
    pair = {"token": token, "ip": ip, "network": network, "port": port, "base_url": base_url,
            "expires": time.time() + 600, "status": "waiting", "steam_id": "", "nonces": set(),
            "remote_enabled": False, "remote_mouse_down": False,
            "remote_window_started": time.monotonic(), "remote_request_count": 0,
            "existing_accounts": existing_accounts, "key_attempts": 0, "completed_at": 0,
            "server": pair_server, "socket": sock}
    with _steam_setup_lock:
        _steam_setup = pair
    thread = threading.Thread(target=pair_server.run, kwargs={"sockets": [sock]}, daemon=True)
    pair["thread"] = thread
    thread.start()
    deadline = time.time() + 5
    while not pair_server.started and thread.is_alive() and time.time() < deadline:
        time.sleep(0.025)
    if not pair_server.started:
        _steam_pair_stop(token)
        raise HTTPException(status_code=503, detail="Il server QR non è partito. Verifica le autorizzazioni della rete privata di Windows.")
    qr = segno.make(f"{base_url}/connect/{token}")
    timer = threading.Timer(600, _steam_pair_stop, args=(token,))
    timer.daemon = True
    timer.start()
    return {"ok": True, "url": f"{base_url}/connect/{token}",
            "qr_data_uri": qr.png_data_uri(scale=10, border=4, dark="#111827", light="#ffffff"),
            "expires_in": 600}


@app.get("/api/steam/setup/status")
def steam_setup_status():
    with _steam_setup_lock:
        pair = _steam_setup
        if not pair:
            return {"status": "stopped"}
        return {"status": pair["status"], "expires_in": max(0, int(pair["expires"] - time.time()))}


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
    _steam_pair_stop()
    return {"ok": True}

@app.get("/api/steam/library")
def steam_library():
    games = _steam_owned_games()
    installed = {str(g.get("appid")) for g in scanner.scan_steam_games()}
    result = [{"appid": str(g.get("appid", "")), "name": g.get("name") or f"Steam app {g.get('appid')}",
               "playtime_forever": int(g.get("playtime_forever", 0) or 0)}
              for g in games if str(g.get("appid", "")).isdigit() and str(g.get("appid")) not in installed]
    result.sort(key=lambda g: g["name"].casefold())
    return {"games": result, "total": len(result), "owned_total": len(games)}

@app.post("/api/steam/library/key")
def steam_library_set_key(payload: Dict[str, Any] = Body(...)):
    key = str(payload.get("key") or "").strip()
    data = load_data()
    st = data.setdefault("settings", {})
    steam_id = str(payload.get("steam_id") or st.get("steam_id") or "").strip()
    if steam_id and not re.fullmatch(r"\d{17}", steam_id):
        return {"ok": False, "error": "SteamID non valido: inserisci l'ID numerico a 64 bit."}
    if steam_id:
        st["steam_id"] = steam_id
        save_data(data)
    if not key:
        st["steam_web_api_key"] = ""
        cache_manager.delete("Metadata", f"steam-owned-games:{steam_id}")
        save_data(data)
        return {"ok": True, "enabled": False}
    if not re.fullmatch(r"[a-fA-F0-9]{32}", key):
        return {"ok": False, "error": "La chiave Web API Steam deve contenere 32 caratteri esadecimali."}
    if not steam_id:
        return {"ok": False, "error": "Inserisci prima il tuo SteamID a 64 bit e salva il campo."}
    previous = st.get("steam_web_api_key", "")
    st["steam_web_api_key"] = key
    save_data(data)
    try:
        _steam_owned_games(force=True)
    except HTTPException as exc:
        st["steam_web_api_key"] = previous
        save_data(data)
        return {"ok": False, "error": str(exc.detail)}
    return {"ok": True, "enabled": True}

@app.post("/api/steam/install")
def steam_library_install(payload: Dict[str, Any] = Body(...)):
    appid = str(payload.get("appid", ""))
    if not appid.isdigit():
        raise HTTPException(status_code=400, detail="AppID Steam non valido.")
    owned = _steam_owned_games()
    if not any(str(g.get("appid")) == appid for g in owned):
        raise HTTPException(status_code=403, detail="Il gioco non risulta posseduto da questo account Steam.")
    if not scanner._detect_steam_exe():
        raise HTTPException(status_code=400, detail="Steam non risulta installato su questo PC.")
    try:
        _open_uri(f"steam://install/{appid}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Impossibile aprire l'installazione Steam: {exc}")
    return {"ok": True}


@app.get("/api/epic/library/status")
def epic_library_status():
    state = epic_account.login_status()
    state["connected"] = epic_account.is_connected()
    return state


@app.get("/api/epic/library")
def epic_library():
    try:
        games = epic_account.get_owned_games()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Epic non ha restituito la libreria. Riprova tra poco.")
    installed = {str(game.get("id", "")).removeprefix("epic_") for game in scanner.scan_epic_games()}
    uninstalled = [game for game in games if str(game.get("appid")) not in installed]
    return {"games": uninstalled, "total": len(uninstalled), "owned_total": len(games)}


@app.post("/api/epic/install")
def epic_library_install(payload: Dict[str, Any] = Body(...)):
    app_name = str(payload.get("appid") or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,160}", app_name):
        raise HTTPException(status_code=400, detail="ID gioco Epic non valido.")
    try:
        games = epic_account.get_owned_games()
    except Exception:
        raise HTTPException(status_code=502, detail="Non riesco a verificare la libreria Epic. Riprova.")
    game = next((item for item in games if item.get("appid") == app_name), None)
    if not game:
        raise HTTPException(status_code=403, detail="Il gioco non risulta nella libreria Epic collegata.")
    if not scanner._detect_epic_exe():
        raise HTTPException(status_code=400, detail="Epic Games Launcher non risulta installato su questo PC.")
    # Playnite uses the app/artifact ID and action=install for installation.
    # The namespace:catalogItemId:appName tuple is for launching an installed game.
    try:
        _open_uri(f"com.epicgames.launcher://apps/{app_name}?action=install")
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
    
    try:
        if launch_cmd:
            os.startfile(launch_cmd)
        elif launch_exe and os.path.exists(launch_exe):
            if game.get("source") == "Custom":
                _start_file(launch_exe)
            else:
                subprocess.Popen([launch_exe], cwd=os.path.dirname(launch_exe) or None, shell=False)
        else:
            raise Exception("No valid executable or launch URI found")

        cache_manager.set_game_mode(True)

        # Record play statistics only after the launcher accepted the request.
        now_ts = int(time.time())
        data.setdefault("last_played", {})[game_id] = now_ts
        cur_h = data.setdefault("playtime", {}).get(game_id, 0)
        data["playtime"][game_id] = round(cur_h + 1, 1) if cur_h > 0 else 1.0
        save_data(data)
            
        return {
            "status": "launched",
            "name": game.get("name"),
            "source": game.get("source"),
            "cmd": launch_cmd or launch_exe
        }
    except Exception as e:
        print("Launch failed:", e)
        raise HTTPException(status_code=500, detail=f"Failed to launch game: {str(e)}")

# ==================== COVER CUSTOMIZATION APIS ====================

@app.get("/api/game/covers")
def get_game_cover_options(id: str = Query(...)):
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
    
    # 1. Build list of potential alternative online covers
    suggestions = []
    background_suggestions = []
    
    if appid:
        # Steam official assets
        suggestions.append({
            "title": "Steam Verticale Ufficiale (600x900)",
            "url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg"
        })
        suggestions.append({
            "title": "Steam Header Orizzontale",
            "url": f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"
        })
        background_suggestions.append({
            "title": "Steam Hero (sfondo widescreen)",
            "url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_hero.jpg"
        })
        suggestions.append({
            "title": "Steam Hero Banner",
            "url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_hero.jpg"
        })
    else:
        # For Epic Games or other titles, search Steam Store API for potential 600x900 poster
        if game_name in scanner.KNOWN_EPIC_ART and "poster_url" in scanner.KNOWN_EPIC_ART[game_name]:
            suggestions.append({
                "title": f"Poster Ufficiale {game_name}",
                "url": scanner.KNOWN_EPIC_ART[game_name]["poster_url"]
            })
        try:
            clean_q = urllib.parse.quote(game_name)
            res = requests.get(f"https://store.steampowered.com/api/storesearch/?term={clean_q}&l=italian&cc=IT", timeout=2.5)
            if res.ok:
                items = res.json().get("items", [])
                for it in items[:3]:
                    aid = it.get("id")
                    suggestions.append({
                        "title": f"Steam Art: {it.get('name')}",
                        "url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/library_600x900.jpg"
                    })
        except Exception:
            pass
            
    sg_key = (data.get("settings") or {}).get("sgdb_key")
    if sg_key:
        try:
            gid = (data.get("sgdb_cache", {}).get(id) or {}).get("gid") or sgdb.find_game_id(sg_key, game_name, appid)
            if gid:
                grid = [{"title": "SteamGridDB · copertina", "url": p["url"]} for p in sgdb.covers(sg_key, gid, 12)]
                suggestions = grid + suggestions
                backgrounds = [{"title": "SteamGridDB · sfondo", "url": p["url"]} for p in sgdb.backgrounds(sg_key, gid, 12)]
                background_suggestions = backgrounds + background_suggestions
        except Exception as e:
            print("SteamGridDB suggestions failed:", e)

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

@app.get("/api/media")
async def get_media():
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
    "xbox.com", "www.xbox.com",
    "microsoft.com", "www.microsoft.com", "apps.microsoft.com",
}

@app.post("/api/launcher/install")
def install_launcher(payload: Dict[str, Any] = Body(...)):
    """Opens the official installer/download page for a missing launcher."""
    key = str(payload.get("launcher") or "").lower()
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
    return {"ok": True, "launcher": key, "url": url}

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
    discord_social.stop()
    return {"ok": True}

@app.post("/api/open")
def open_external(payload: Dict[str, Any] = Body(...)):
    """Apre Spotify, Discord, il browser o la pagina di uno store (solo target/host in whitelist)."""
    uris = {"spotify": "spotify:", "discord": "discord://", "browser": "https://www.google.com"}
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
        _open_uri(uri)
        return {"ok": True}
    except Exception:
        return {"ok": False}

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
        return {"ok": False, "error": str(e)}
    except Exception:
        return {"ok": False, "error": "Impossibile contattare SteamGridDB (sei online?)"}
    st["sgdb_key"] = key
    save_data(data)
    return {"ok": True, "enabled": True}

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
    cache_complete = bool(hit and hit.get("cover") and hit.get("background"))
    if cache_complete:
        return {"enabled": True, **hit}
    game = next((g for g in cached_games + data.get("custom_games", []) if g["id"] == id), None)
    if not game:
        game = _emulator_game_by_id(data, id)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    try:
        art = sgdb.art_for(key, game["name"], game.get("appid"))
    except sgdb.SgdbError as e:
        return {"enabled": True, "error": str(e)}
    except Exception:
        return {"enabled": True, "error": "offline"}   # niente cache: si riprova al prossimo avvio
    art["ts"] = int(time.time())
    if art.get("cover") and art.get("background"):
        cache_manager.put("Metadata", f"sgdb-art:{id}", art, ttl=7 * 86400)
    return {"enabled": True, **art}

# ==================== APP / GIOCHI PERSONALIZZATI ====================

@app.post("/api/custom/add")
def custom_add(payload: Dict[str, Any] = Body(...)):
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
    gid = "custom_" + hashlib.sha1(os.path.normcase(path).encode("utf-8")).hexdigest()[:10]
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
    data["favorites"] = [f for f in data.get("favorites", []) if f != gid]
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
    n += cache_manager.clear("Store")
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
        return {"ok": False, "error": str(e) if "HTTP" in str(e) or "timeout" in str(e) else "Chiave non valida o servizio non raggiungibile: " + str(e)}
    except Exception as e:
        return {"ok": False, "error": f"Errore: {e}"}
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
APP_VERSION = "3.0.4"
FEYORA_RELEASES_API = "https://api.github.com/repos/reddino97/FEYORA-Launcher/releases/latest"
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
            "autostart_supported": bool(_winreg and sys.platform == "win32")}


def _latest_feyora_release():
    if not paths.FROZEN or sys.platform != "win32":
        return None
    request = urllib.request.Request(
        FEYORA_RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "FEYORA-Launcher-Updater"},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        release = json.loads(response.read(2 * 1024 * 1024).decode("utf-8"))
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = str(release.get("tag_name", ""))
    match = re.fullmatch(r"v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", tag)
    if not match:
        return None
    version = ".".join(match.groups())
    current = tuple(int(part) for part in APP_VERSION.split("."))
    candidate = tuple(int(part) for part in match.groups())
    if candidate <= current:
        return None
    expected_name = f"FEYORA-Setup-{version}.exe"
    asset = next((item for item in release.get("assets", []) if item.get("name") == expected_name), None)
    if not asset:
        return None
    digest = str(asset.get("digest", ""))
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        return None
    download_url = str(asset.get("browser_download_url", ""))
    if not download_url.startswith(FEYORA_RELEASE_DOWNLOAD_PREFIX):
        return None
    size = int(asset.get("size") or 0)
    if size <= 0 or size > FEYORA_MAX_INSTALLER_SIZE:
        return None
    return {"version": version, "tag": tag, "name": expected_name,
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
    """Reports whether this user's FEYORA Game Bar widget is installed."""
    if sys.platform != "win32":
        return {"widget_installed": False, "supported": False}
    command = (
        "$widget = @(Get-AppxPackage -Name 'Feyora.GameBarWidget' -ErrorAction SilentlyContinue).Count -gt 0; "
        "[ordered]@{widget_installed=$widget} | ConvertTo-Json -Compress"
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
        return {"widget_installed": bool(status.get("widget_installed")), "supported": True}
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
    if old.get("hud_enabled") and hud_controller:
        try:
            hud_controller.set_enabled(False)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
    for k in ("sgdb_key", "itad_key", "steam_web_api_key", "steam_id", "nick"):      # chiavi e nome profilo si conservano
        if old.get(k):
            fresh[k] = old[k]
    data["settings"] = fresh
    save_data(data)
    out = _settings_with_defaults(data)
    out["sgdb_enabled"] = bool(out.pop("sgdb_key", ""))
    out["itad_enabled"] = bool(out.pop("itad_key", ""))
    out["steam_library_enabled"] = bool(out.pop("steam_web_api_key", "") and out.get("steam_id"))
    out["epic_library_enabled"] = epic_account.is_connected()
    return {"ok": True, "settings": out}

@app.post("/api/quit")
def quit_app():
    def _shutdown():
        if hud_controller:
            try:
                hud_controller.set_enabled(False)
            except Exception:
                logging.exception("Impossibile arrestare FEYORA HUD prima della chiusura")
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
