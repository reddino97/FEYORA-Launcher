import os
import glob
import json
import re
import hashlib
import shlex
import stat
import sys
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree
import shutil

import epic_local
import host
import prism_local
import steam_local

try:
    import winreg
except ImportError:  # Registry discovery is unavailable outside Windows.
    winreg = None

# Procedural art styles and palettes inspired by FEYORA
ART_STYLES = ['waves', 'city', 'rings', 'sun', 'forest', 'mountains', 'bubbles', 'stripes']
PALETTES = [
    ['#0d2b45', '#1b6f8a', '#7fe0d0', '#f2c46d'],
    ['#2b1220', '#7a2e3a', '#e5894f', '#f6d9a8'],
    ['#150f33', '#4b3aa8', '#a98bff', '#ffd1f0'],
    ['#1d2a14', '#5c9a3a', '#d8e86a', '#ff8c5a'],
    ['#0e1f1c', '#1f5a4a', '#6fbf8e', '#ffd36b'],
    ['#2a1a0f', '#8a4a22', '#e0a458', '#fbe7c0'],
    ['#10223a', '#2a5fa8', '#6cc3ff', '#ff9fb2'],
    ['#111118', '#3a3a58', '#9b9bd6', '#ff4d6d'],
    ['#1c102a', '#54267e', '#b854d4', '#4deeea'],
    ['#1e140d', '#61381c', '#d67c38', '#ffe066']
]

# Known posters & palettes for Epic Games titles
KNOWN_EPIC_ART = {
    'Fortnite': {
        'poster_url': 'https://images.igdb.com/igdb/image/upload/t_1080p/co2k1e.jpg',
        'banner_url': 'https://cdn2.unrealengine.com/16br-delayed-social-share-image-1920x1080-1920x1080-877717646.jpg',
        'palette': ['#091736', '#143f85', '#33b5e5', '#ffeb3b']
    },
    'Rocket League': {
        'poster_url': 'https://images.igdb.com/igdb/image/upload/t_1080p/co1x4e.jpg',
        'banner_url': 'https://images.igdb.com/igdb/image/upload/t_1080p/co1x4e.jpg',
        'palette': ['#0c1b33', '#1e4b8a', '#00b4d8', '#ffb703']
    },
    'Caravan SandWitch': {
        'poster_url': 'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1582650/library_600x900.jpg',
        'banner_url': 'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1582650/library_hero.jpg',
        'palette': ['#2d1b10', '#8a4f2b', '#e28743', '#fbe8a6']
    }
}

def get_procedural_meta(name: str):
    """Generates consistent procedural artwork type & color palette from game name hash."""
    h = int(hashlib.md5(name.encode('utf-8', errors='ignore')).hexdigest(), 16)
    art_style = ART_STYLES[h % len(ART_STYLES)]
    palette = PALETTES[(h // len(ART_STYLES)) % len(PALETTES)]
    return art_style, palette


def _xdg_data_home():
    configured = os.environ.get("XDG_DATA_HOME")
    if configured:
        path = Path(configured).expanduser()
        if path.is_absolute():
            return path
    return Path.home() / ".local" / "share"


def get_steam_libraries():
    """Detects Steam install path and all configured steam library folders."""
    steam_path = None
    if winreg is None:
        data_home = _xdg_data_home()
        candidates = (
            data_home / "Steam",
            Path.home() / ".steam" / "steam",
            Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
        )
        steam_path = next((str(path) for path in candidates if (path / "steamapps").is_dir()), None)
    else:
    # 1. Registry HKCU
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                val, _ = winreg.QueryValueEx(key, "SteamPath")
                if val and os.path.exists(val):
                    steam_path = os.path.abspath(val.replace("/", "\\"))
        except Exception:
            pass
    
    # 2. Registry HKLM
    if winreg and not steam_path:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam") as key:
                val, _ = winreg.QueryValueEx(key, "InstallPath")
                if val and os.path.exists(val):
                    steam_path = os.path.abspath(val.replace("/", "\\"))
        except Exception:
            pass

    # 3. Default folder
    if winreg and not steam_path:
        default_p = r"C:\Program Files (x86)\Steam"
        if os.path.exists(default_p):
            steam_path = os.path.abspath(default_p)

    if not steam_path:
        return None, []

    libraries_set = {os.path.normcase(os.path.abspath(os.path.join(steam_path, "steamapps")))}
    vdf_path = os.path.join(steam_path, "steamapps", "libraryfolders.vdf")
    
    if os.path.exists(vdf_path):
        try:
            with open(vdf_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            for m in re.finditer(r'"path"\s+"([^"]+)"', content):
                p = m.group(1).replace("\\\\", "\\")
                sa = os.path.normcase(os.path.abspath(os.path.join(p, "steamapps")))
                if os.path.exists(sa):
                    libraries_set.add(sa)
        except Exception as e:
            print("Error parsing libraryfolders.vdf:", e)

    return steam_path, list(libraries_set)

# Componenti comuni, ambienti di esecuzione e strumenti VR: non sono giochi.
STEAM_IGNORED = {"228980", "250820", "1391110", "1070560", "1628350", "3658110"}
STEAM_TOOLS = ("Steam Linux Runtime", "Proton ", "SteamVR", "Steamworks Common")


def scan_steam_games():
    """Scans all installed Steam games from all steam library folders."""
    steam_path, libs = get_steam_libraries()
    if not libs:
        return []

    played = steam_local.activity(steam_path)
    games = []
    seen_appids = set()

    for lib in libs:
        for acf_file in glob.glob(os.path.join(lib, "appmanifest_*.acf")):
            try:
                with open(acf_file, "r", encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                appid_m = re.search(r'"appid"\s+"(\d+)"', txt)
                name_m = re.search(r'"name"\s+"([^"]+)"', txt)
                installdir_m = re.search(r'"installdir"\s+"([^"]+)"', txt)
                last_played_m = re.search(r'"LastPlayed"\s+"(\d+)"', txt)
                size_m = re.search(r'"SizeOnDisk"\s+"(\d+)"', txt)
                
                # Il file nasce appena comincia lo scaricamento: 4 = installato per intero.
                state_m = re.search(r'"StateFlags"\s+"(\d+)"', txt)
                if state_m and not int(state_m.group(1)) & 4:
                    continue

                if appid_m and name_m:
                    appid = appid_m.group(1)
                    if appid in seen_appids or appid in STEAM_IGNORED:
                        continue
                    
                    name = name_m.group(1).strip()
                    # Skip common runtime / compatibility tools
                    if name.startswith(STEAM_TOOLS):
                        continue

                    seen_appids.add(appid)
                    installdir = installdir_m.group(1) if installdir_m else ""
                    last_played = int(last_played_m.group(1)) if last_played_m else 0
                    size = int(size_m.group(1)) if size_m else 0
                    
                    # Check local cover image in Steam appcache
                    local_art = None
                    if steam_path:
                        art_candidates = [
                            os.path.join(steam_path, "appcache", "librarycache", f"{appid}_library_600x900.jpg"),
                            os.path.join(steam_path, "appcache", "librarycache", f"{appid}_library_hero.jpg"),
                            os.path.join(steam_path, "appcache", "librarycache", f"{appid}_header.jpg")
                        ]
                        for c in art_candidates:
                            if os.path.exists(c):
                                local_art = c
                                break

                    art_style, palette = get_procedural_meta(name)

                    games.append({
                        "id": f"steam_{appid}",
                        "name": name,
                        "source": "Steam",
                        "category": "steam",
                        "appid": appid,
                        "install_path": os.path.join(lib, "common", installdir) if installdir else "",
                        "last_played": last_played,
                        "store_hours": round(played.get(appid, (0, 0))[0] / 60, 4),
                        "size_bytes": size,
                        "local_art": local_art,
                        "poster_url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
                        "banner_url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_hero.jpg",
                        "launch_cmd": f"steam://rungameid/{appid}",
                        "art_style": art_style,
                        "palette": palette
                    })
            except Exception as e:
                print(f"Error reading Steam acf file {acf_file}: {e}")
                
    # Sort recently played first
    games.sort(key=lambda g: g.get("last_played", 0), reverse=True)
    return games

def clean_game_name(name: str) -> str:
    """Removes weird encoding artifacts like trade symbols or replacement chars."""
    if not name:
        return ""
    cleaned = re.sub(r'[\ufffd\xae\u2122\x99]', '', name)
    cleaned = re.sub(r'\s{2,}', ' ', cleaned)
    return cleaned.strip()

def _epic_data_dir():
    """Cartella dati dell'Epic Games Launcher attuale, che puo' non esistere."""
    app_data = (_registry_value(
        winreg.HKEY_CURRENT_USER,
        r"Software\Epic Games\EpicGamesLauncher",
        "AppDataPath",
    ) if winreg else None)
    if not app_data:
        if sys.platform.startswith("linux"):
            app_data = str(_xdg_data_home() / "com.epicgames.eglv2")
        else:
            app_data = os.path.join(os.environ.get("LOCALAPPDATA", ""), "com.epicgames.eglv2")
    return app_data


def epic_owned_games():
    """Libreria del client Epic installato; None se non c'e' o nessuno vi ha fatto l'accesso."""
    folder = _epic_data_dir()
    return epic_local.owned_games(folder) if epic_local.available(folder) else None


def _epic_v2_installations_file():
    path = os.path.join(_epic_data_dir(), "installations.jsonl")
    return path if os.path.isfile(path) else None

def scan_epic_games():
    """Scans all installed Epic Games from Epic manifests."""
    games = []
    seen_app_names = set()
    manifests_dir = os.path.join(
        os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
        "Epic", "EpicGamesLauncher", "Data", "Manifests",
    )

    for item_file in glob.glob(os.path.join(manifests_dir, "*.item")):
        try:
            with open(item_file, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            
            # Filter DLCs or secondary packages
            main_app = data.get("MainGameAppName")
            if main_app:
                continue
            
            is_app = data.get("bIsApplication", True)
            if not is_app:
                continue
                
            app_name = data.get("AppName")
            if not app_name or app_name in seen_app_names:
                continue
            
            seen_app_names.add(app_name)
            raw_title = data.get("DisplayName", app_name)
            name = clean_game_name(raw_title)

            # Skip DLCs that slipped through
            if name.lower().startswith("contenuti di ") or "dlc" in name.lower():
                continue

            install_loc = data.get("InstallLocation", "")
            launch_exe = data.get("LaunchExecutable", "")
            full_exe = os.path.join(install_loc, launch_exe) if install_loc and launch_exe else ""
            
            art_style, palette = get_procedural_meta(name)
            poster_url = None
            banner_url = None
            if name in KNOWN_EPIC_ART:
                meta = KNOWN_EPIC_ART[name]
                if 'palette' in meta:
                    palette = meta['palette']
                if 'poster_url' in meta:
                    poster_url = meta['poster_url']
                if 'banner_url' in meta:
                    banner_url = meta['banner_url']

            games.append({
                "id": f"epic_{app_name}",
                "name": name,
                "source": "Epic Games",
                "category": "epic",
                "app_name": app_name,
                "install_path": install_loc,
                "launch_exe": full_exe,
                "launch_cmd": f"com.epicgames.launcher://apps/{app_name}?action=launch&silent=true",
                "poster_url": poster_url,
                "banner_url": banner_url,
                "art_style": art_style,
                "palette": palette,
                "last_played": 0,
                "size_bytes": 0
            })
        except Exception as e:
            print(f"Error parsing Epic manifest {item_file}: {e}")

    # The rebuilt per-user launcher stores append-only JSONL installation records.
    installations_file = _epic_v2_installations_file()
    if installations_file:
        latest = {}
        try:
            with open(installations_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    install_id = entry.get("installationId") if isinstance(entry, dict) else None
                    if install_id:
                        latest[install_id] = entry
        except OSError as e:
            print(f"Error reading Epic installations {installations_file}: {e}")

        details = epic_local.details(_epic_data_dir())
        for entry in latest.values():
            if not entry.get("complete"):
                continue
            install_loc = entry.get("dir", "")
            namespace = entry.get("namespace", "")
            item_id = entry.get("itemId", "")
            artifact_id = entry.get("artifactId", "")
            if not all((install_loc, namespace, item_id, artifact_id)):
                continue
            app_name = f"{namespace}:{item_id}:{artifact_id}"
            if app_name in seen_app_names:
                continue
            seen_app_names.add(app_name)

            known = details(namespace, item_id, artifact_id)
            raw_title = known["name"] or next((
                entry.get(key) for key in ("displayName", "title", "name")
                if isinstance(entry.get(key), str) and entry.get(key).strip()
            ), None) or os.path.basename(os.path.normpath(install_loc)) or artifact_id
            name = clean_game_name(raw_title)
            launch_exe = entry.get("launchExecutable", "")
            full_exe = os.path.join(install_loc, launch_exe) if launch_exe else ""
            art_style, palette = get_procedural_meta(name)
            games.append({
                "id": f"epic_{app_name}",
                "name": name,
                "source": "Epic Games",
                "category": "epic",
                "app_name": app_name,
                "install_path": install_loc,
                "launch_exe": full_exe,
                "launch_cmd": f"com.epicgames.launcher://apps/{namespace}%3A{item_id}%3A{artifact_id}?action=launch&silent=true",
                "art_style": art_style,
                "palette": palette,
                **{key: value for key, value in known.items() if key != "name"},
            })
            
    return games


_NEXUS_INSTALL_PREFIX = "rust-install-"


def _nexus_profile_dir():
    if not sys.platform.startswith("linux"):
        return None
    profile = _xdg_data_home() / "nexus" / "profile"
    try:
        return profile.resolve(strict=True) if profile.is_dir() else None
    except OSError:
        return None


def _nexus_game_id(value):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 64
        and not value.startswith("-")
        and all(char.isascii() and (char.isalnum() or char == "-") for char in value)
    )


def _nexus_trusted_executable(path):
    """True for a regular executable that only this user or root can modify."""
    if not path.is_absolute():
        return False
    # Inside the Flatpak the host's /usr is elsewhere and root maps to nobody.
    outside = host.SANDBOXED and path.parts[1] in ("usr", "opt")
    try:
        info = os.lstat(host.system_path(str(path)) if outside else path)
    except OSError:
        return False
    return (
        stat.S_ISREG(info.st_mode)
        and (outside or info.st_uid in (os.getuid(), 0))
        and not info.st_mode & 0o022
        and bool(info.st_mode & 0o111)
    )


def nexus_launcher():
    """Finds the installed Nexus: its package, or the AppImage of its own menu entry."""
    packaged = host.which("nexus-launcher")
    if packaged:
        return packaged
    try:
        text = (_xdg_data_home() / "applications" / "org.xodusgaming.nexus.desktop").read_text(encoding="utf-8")
        command = shlex.split(re.search(r"^Exec=(.+)$", text, re.M)[1])
    except (OSError, UnicodeError, ValueError, TypeError):
        return None
    return command[0] if command and _nexus_trusted_executable(Path(command[0])) else None


def nexus_launch_command(profile, game_id):
    """Command that starts an installed game, or None when Nexus is not available.

    The script written by Nexus keeps the launcher path of the day it was created: after
    moving from the AppImage to a package it points to a missing file, so it is only used
    while valid.
    """
    script = _nexus_launch_script(profile)
    if script:
        return [str(script), game_id]
    launcher = nexus_launcher()
    return [launcher, "--profile", str(profile), "--launch-game", game_id] if launcher else None


def _nexus_launch_script(profile):
    script = profile / "shortcuts" / "launch-game"
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(script, flags)
    except OSError:
        return None

    try:
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_nlink != 1
                or info.st_mode & 0o022
                or not info.st_mode & 0o111
                or info.st_size > 32 * 1024
            ):
                return None
            lines = stream.read(32 * 1024 + 1).splitlines()
    except (OSError, UnicodeError):
        return None

    profile_id = hashlib.sha256(os.fsencode(str(profile))).hexdigest()[:12]
    if len(lines) < 4 or lines[0] != "#!/bin/sh" or lines[1] != f"# X-Nexus-Profile={profile_id}":
        return None

    exec_lines = [line for line in lines[2:] if line.startswith("exec ")]
    if len(exec_lines) != 1 or lines[-1] != exec_lines[0]:
        return None
    try:
        command = shlex.split(exec_lines[0])
    except ValueError:
        return None
    if (
        len(command) != 6
        or command[0] != "exec"
        or command[2] != "--profile"
        or command[3] != str(profile)
        or command[4] != "--launch-game"
        or command[5] != "$@"
    ):
        return None

    launcher = Path(command[1])
    if not _nexus_trusted_executable(launcher):
        return None

    seen_exports = set()
    for line in lines[2:-1]:
        if line.startswith("unset ") and all(
            re.fullmatch(r"[A-Z][A-Z0-9_]*", name)
            for name in line.split()[1:]
        ):
            continue
        try:
            parts = shlex.split(line)
        except ValueError:
            return None
        if len(parts) != 2 or parts[0] != "export" or "=" not in parts[1]:
            return None
        key, value = parts[1].split("=", 1)
        if key not in {"NEXUS_LAUNCHER_BINARY", "XDG_DATA_HOME"} or key in seen_exports:
            return None
        seen_exports.add(key)
        if key == "XDG_DATA_HOME":
            try:
                exported_profile = (Path(value).expanduser() / "nexus" / "profile").resolve(strict=True)
            except OSError:
                return None
            if exported_profile != profile:
                return None
        elif value != str(launcher):
            return None
    return script


def _read_nexus_json(path, limit=16 * 1024):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_nlink != 1
                or info.st_mode & 0o022
                or not 0 < info.st_size <= limit
            ):
                return None
            value = json.loads(stream.read(limit + 1))
            return value if isinstance(value, dict) else None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def _nexus_last_played(profile):
    """Last launch of each game, in seconds, as recorded by Nexus."""
    state = _read_nexus_json(profile / "launcher-state.json", 1024 * 1024) or {}
    preferences = state.get("gamePreferences")
    result = {}
    for game_id, values in (preferences.items() if isinstance(preferences, dict) else ()):
        try:
            result[game_id] = datetime.fromisoformat(values["lastPlayed"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
    return result


def scan_nexus_games():
    """Scans completed Nexus Launcher installs."""
    profile = _nexus_profile_dir()
    if profile is None:
        return []
    if nexus_launch_command(profile, "check") is None:
        return []

    last_played = _nexus_last_played(profile)
    games = []
    for receipt_path in profile.glob(f"{_NEXUS_INSTALL_PREFIX}*.json"):
        game_id = receipt_path.name[len(_NEXUS_INSTALL_PREFIX):-len(".json")]
        if not _nexus_game_id(game_id):
            continue
        record = _read_nexus_json(receipt_path)
        if not record or record.get("state") != "complete":
            continue
        title = record.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 512:
            continue

        schema = record.get("schema")
        directory_name = record.get("directoryName", game_id) if schema == 5 else game_id
        if (
            not isinstance(directory_name, str)
            or not directory_name
            or directory_name in (".", "..")
            or "/" in directory_name
            or "\\" in directory_name
            or any(ord(char) < 32 for char in directory_name)
        ):
            continue
        if schema in (3, 4, 5):
            library = record.get("library")
            library_path = library.get("path") if isinstance(library, dict) else None
            if not isinstance(library_path, str) or not os.path.isabs(library_path):
                continue
            install_path = Path(library_path) / directory_name
        else:
            install_path = profile / "Games" / directory_name
        if not install_path.is_dir():
            continue

        name = clean_game_name(title)
        art_style, palette = get_procedural_meta(name)
        size = record.get("bytes")
        games.append({
            "id": f"nexus_{game_id}",
            "name": name,
            "source": "Nexus",
            "category": "nexus",
            "install_path": str(install_path),
            "launch_exe": None,
            "launch_cmd": None,
            "nexus_game_id": game_id,
            "nexus_profile": str(profile),
            # The base product has the game's own artwork; the offer may be a bundle.
            "nexus_products": [value for value in (record.get("base"), record.get("offer"))
                               if isinstance(value, str) and re.fullmatch(r"[A-Z0-9]{12}", value)],
            "poster_url": None,
            "banner_url": None,
            "art_style": art_style,
            "palette": palette,
            "last_played": last_played.get(game_id, 0),
            "size_bytes": size if isinstance(size, int) and size > 0 else 0,
        })

    # Nexus can install the same game more than once: number the copies like it does.
    games.sort(key=lambda game: (game["name"], len(game["install_path"]), game["install_path"]))
    copies = {}
    for game in games:
        name = game["name"]
        copies[name] = copies.get(name, 0) + 1
        if copies[name] > 1:
            game["name"] = f"{name} ({copies[name]})"
    return games


def _xbox_family_name(name, publisher):
    """Il nome con cui Windows installa un pacchetto: "Nome_" e l'impronta dell'editore."""
    digest = hashlib.sha256(publisher.encode("utf-16-le")).digest()[:8]
    bits = int.from_bytes(digest, "big") << 1
    alphabet = "0123456789abcdefghjkmnpqrstvwxyz"
    return name + "_" + "".join(alphabet[bits >> shift & 31] for shift in range(60, -1, -5))


def _xbox_folders():
    """Cartelle dei giochi scelte nell'app Xbox: ogni disco lo dice nel file .GamingRoot."""
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        try:
            with open(f"{letter}:\\.GamingRoot", "rb") as file:
                data = file.read(4096)
        except OSError:
            continue
        if data[:4] == b"RGBX":
            yield f"{letter}:\\" + data[8:].decode("utf-16-le", "ignore").partition("\0")[0].strip("\\")


def scan_xbox_games():
    """Giochi dell'app Xbox su Windows, Game Pass compreso."""
    games = []
    for folder in _xbox_folders() if sys.platform == "win32" else ():
        for config in glob.glob(os.path.join(glob.escape(folder), "*", "Content", "MicrosoftGame.config")):
            try:
                root = ElementTree.parse(config).getroot()
                identity = root.find("Identity").attrib
                program = root.find("ExecutableList/Executable").get("Id") or "Game"
                package = _xbox_family_name(identity["Name"], identity["Publisher"])
            except (OSError, ElementTree.ParseError, AttributeError, KeyError):
                continue
            visuals = root.find("ShellVisuals")
            title = visuals.get("DefaultDisplayName", "") if visuals is not None else ""
            content = os.path.dirname(config)
            if not title or title.startswith("ms-resource:"):
                title = os.path.basename(os.path.dirname(content))
            name, product = clean_game_name(title), (root.findtext("StoreId") or "").strip().upper()
            art_style, palette = get_procedural_meta(name)
            games.append({
                "id": f"xbox_{identity['Name']}", "name": name, "source": "Xbox", "category": "xbox",
                "install_path": content, "launch_exe": "",
                "launch_cmd": f"shell:appsFolder\\{package}!{program}",
                "nexus_products": [product] if re.fullmatch(r"[A-Z0-9]{12}", product) else [],
                "poster_url": None, "banner_url": None, "art_style": art_style, "palette": palette,
                "last_played": 0, "size_bytes": 0,
            })
    return games


def scan_prism_games():
    """Minecraft, se Prism Launcher ha almeno un'istanza. Una voce sola, comunque siano."""
    if not sys.platform.startswith("linux"):
        return []
    instances = prism_local.instances(_xdg_data_home())
    if not instances:
        return []
    art_style, palette = get_procedural_meta("Minecraft")
    return [{
        "id": "prism_minecraft", "name": "Minecraft", "source": "Prism Launcher",
        "category": "prism", "install_path": os.path.dirname(instances[0]["folder"]),
        "launch_exe": None, "launch_cmd": None, "instances": instances,
        "nexus_products": ["9NXP44L49SHJ"],     # le immagini di Minecraft: Java Edition
        "poster_url": None, "banner_url": None, "art_style": art_style, "palette": palette,
        "last_played": instances[0]["last_played"],
        "store_hours": round(sum(item["hours"] for item in instances), 4), "size_bytes": 0,
    }]


def install_stamp():
    """Cambia quando un client installa, aggiorna o toglie un gioco. Non apre i file dei giochi:
    guarda solo nome, data e dimensione."""
    epic_manifests = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Epic",
                                  "EpicGamesLauncher", "Data", "Manifests")
    paths = [path for library in get_steam_libraries()[1]
             for path in glob.glob(os.path.join(glob.escape(library), "appmanifest_*.acf"))]
    paths += glob.glob(os.path.join(glob.escape(epic_manifests), "*.item"))
    paths += filter(None, [_epic_v2_installations_file()])
    profile = _nexus_profile_dir()
    if profile:
        paths += map(str, profile.glob(f"{_NEXUS_INSTALL_PREFIX}*.json"))
    if sys.platform.startswith("linux"):
        paths += prism_local.files(_xdg_data_home())
    if sys.platform == "win32":
        for folder in _xbox_folders():
            paths += glob.glob(os.path.join(glob.escape(folder), "*", "Content", "MicrosoftGame.config"))
    stamp = set()
    for path in paths:
        try:
            info = os.stat(path)
        except OSError:
            continue
        stamp.add((path, info.st_mtime_ns, info.st_size))
    return frozenset(stamp)


def scan_all_games():
    """Scans launcher cards and games exposed by native store providers."""
    import native_stores

    launchers = scan_default_launchers()
    return (launchers + native_stores.installed_games() + scan_nexus_games() + scan_xbox_games()
            + scan_prism_games())


LAUNCHER_INSTALLERS = {
    # Steam provides a stable bootstrapper URL; Epic's official download page
    # keeps the installer current and handles its own architecture selection.
    "steam": "https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe",
    "epic": "https://store.epicgames.com/download",
}


def _first_existing(paths):
    for path in paths:
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    return None


def _registry_value(root, key_path, value_name, view=None):
    if winreg is None:
        return None
    try:
        flags = winreg.KEY_READ | (view or 0)
        with winreg.OpenKey(root, key_path, 0, flags) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return value if isinstance(value, str) else None
    except (FileNotFoundError, OSError):
        return None


def _detect_steam_exe():
    if winreg is None:
        return host.which("steam")
    candidates = ([
        _registry_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe"),
        _registry_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        _registry_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ] if winreg else []) + [
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam", "steam.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Steam", "steam.exe"),
    ]
    normalized = []
    for candidate in candidates:
        if candidate:
            normalized.append(candidate if os.path.splitext(candidate)[1] else os.path.join(candidate, "steam.exe"))
    return _first_existing(normalized)


def _detect_epic_exe():
    if sys.platform.startswith("linux"):
        return host.which("epic-games-launcher")
    candidates = ([
        _registry_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Epic Games\EpicGamesLauncher", "AppDataPath"),
        _registry_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Epic Games\EpicGamesLauncher", "AppDataPath"),
    ] if winreg else []) + [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Epic Games", "Launcher", "EpicGamesLauncher.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Epic Games", "Launcher", "Portal", "Binaries", "Win64", "EpicGamesLauncher.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Epic Games", "Launcher", "Portal", "Binaries", "Win64", "EpicGamesLauncher.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Epic Games", "Launcher", "Portal", "Binaries", "Win64", "EpicGamesLauncher.exe"),
    ]
    normalized = []
    for candidate in candidates:
        if candidate:
            normalized.append(candidate if candidate.lower().endswith(".exe") else os.path.join(candidate, "Launcher", "Portal", "Binaries", "Win64", "EpicGamesLauncher.exe"))
    return _first_existing(normalized)


def scan_default_launchers():
    """Returns Steam/Epic as library apps, including install actions when absent."""
    detected = {
        "steam": ("Steam", _detect_steam_exe(), "steam:", "desktop_windows"),
        "epic": ("Epic Games", _detect_epic_exe(), "com.epicgames.launcher://", "storefront"),
    }
    result = []
    for key, (name, exe, launch_uri, icon) in detected.items():
        result.append({
            "id": f"launcher_{key}",
            "name": name,
            "source": "Launcher",
            "category": "apps",
            "launcher_key": key,
            "launcher_icon": icon,
            "launcher_missing": not bool(exe),
            "launch_exe": exe,
            "launch_cmd": launch_uri if exe else None,
            "install_url": LAUNCHER_INSTALLERS[key] if not exe else None,
            "install_path": os.path.dirname(exe) if exe else "",
            "last_played": 0,
            "size_bytes": 0,
            "poster_url": None,
            "banner_url": None,
            "art_style": "rings",
            "palette": ["#14213d", "#274c77", "#7fc8f8", "#fca311"],
        })
    return result
