"""Emulatori su Linux: ricerca, installazione, avvio e cartelle dei file di sistema.

FEYORA scarica gli AppImage ufficiali dentro la propria cartella dati. Dolphin per
Linux e' pubblicato ufficialmente solo come Flatpak e viene installato per l'utente,
senza password. Gli emulatori gia' presenti nel sistema vengono usati cosi' come sono.

FEYORA non fornisce BIOS, firmware, chiavi o giochi.
"""
from __future__ import annotations

import functools
import getpass
import html
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from dataclasses import dataclass

import requests

import download_progress
import host
import session

FEYORA, SYSTEM, FLATPAK = "feyora", "system", "flatpak"
USER_AGENT = {"User-Agent": "FEYORA-Launcher"}
GITHUB_HEADERS = {"Accept": "application/vnd.github+json", **USER_AGENT}
FLATHUB_REPOSITORY = "https://dl.flathub.org/repo/flathub.flatpakrepo"
FLATPAK_INSTALL_TIMEOUT = 60 * 60
RETROARCH_CORES_URL = "https://buildbot.libretro.com/nightly/linux/x86_64/latest/"
RETROARCH_INFO_URL = "https://buildbot.libretro.com/assets/frontend/info.zip"
CORE_ARCHIVE_LIMIT = 120 * 1024 * 1024
CORE_LIMIT = 400 * 1024 * 1024


@dataclass(frozen=True)
class Spec:
    folder: str                 # cartella dentro EMULATORS_DIR
    label: str
    programs: tuple             # nomi cercati nel PATH
    flatpak: str
    repository: str = ""        # release GitHub ufficiali
    asset: str = ""             # nome esatto (regex) dell'AppImage


SPECS = {
    "duckstation": Spec("DuckStation", "DuckStation", ("duckstation-qt", "duckstation"),
                        "org.duckstation.DuckStation", "stenzek/duckstation",
                        r"DuckStation-x64\.AppImage"),
    "pcsx2": Spec("PCSX2", "PCSX2", ("pcsx2-qt", "pcsx2"), "net.pcsx2.PCSX2",
                  "PCSX2/pcsx2", r"pcsx2-v[\w.-]+-linux-appimage-x64-Qt\.AppImage"),
    "ppsspp": Spec("PPSSPP", "PPSSPP", ("PPSSPPQt", "PPSSPPSDL", "ppsspp-qt", "ppsspp"),
                   "org.ppsspp.PPSSPP", "hrydgard/ppsspp",
                   r"PPSSPP-v[\w.-]+-x86_64\.AppImage"),
    "dolphin": Spec("Dolphin", "Dolphin", ("dolphin-emu",), "org.DolphinEmu.dolphin-emu"),
    "rpcs3": Spec("RPCS3", "RPCS3", ("rpcs3",), "net.rpcs3.RPCS3",
                  "RPCS3/rpcs3-binaries-linux", r"rpcs3-v[\w.-]+_linux64\.AppImage"),
    "azahar": Spec("Azahar", "Azahar", ("azahar",), "org.azahar_emu.Azahar",
                   "azahar-emu/azahar", r"azahar\.AppImage"),
    "cemu": Spec("Cemu", "Cemu", ("cemu", "Cemu"), "info.cemu.Cemu",
                 "cemu-project/Cemu", r"Cemu-[\w.-]+-x86_64\.AppImage"),
    "eden": Spec("Eden", "Eden", ("eden",), "dev.eden_emu.eden"),
    "retroarch": Spec("RetroArch", "RetroArch", ("retroarch",), "org.libretro.RetroArch"),
}

# Core scaricati insieme a RetroArch, uno per console. Altri si possono aggiungere
# dal menu di RetroArch e compaiono anche in FEYORA.
RETROARCH_CORES = (
    "snes9x", "nestopia", "gambatte", "mgba", "genesis_plus_gx", "mupen64plus_next",
    "melondsds", "mednafen_pce_fast", "mednafen_ngp", "mednafen_wswan", "mednafen_vb",
    "handy", "stella", "prosystem", "flycast", "mednafen_saturn", "fbneo",
)
# Scelta automatica del core: solo estensioni che indicano una console sola.
AUTOMATIC_CORES = {
    **dict.fromkeys((".sfc", ".smc", ".swc", ".fig"), ("snes9x",)),
    **dict.fromkeys((".nes", ".fds", ".unf", ".unif"), ("nestopia", "fceumm")),
    **dict.fromkeys((".gb", ".gbc"), ("gambatte", "mgba")),
    ".gba": ("mgba",),
    **dict.fromkeys((".md", ".smd", ".gen", ".mdx", ".68k", ".sms", ".gg", ".sg"),
                    ("genesis_plus_gx",)),
    **dict.fromkeys((".n64", ".z64", ".v64", ".ndd"), ("mupen64plus_next", "parallel_n64")),
    **dict.fromkeys((".nds", ".dsi"), ("melondsds", "melonds", "desmume")),
    ".pce": ("mednafen_pce_fast", "mednafen_pce"),
    **dict.fromkeys((".ngp", ".ngc", ".ngpc"), ("mednafen_ngp",)),
    **dict.fromkeys((".ws", ".wsc"), ("mednafen_wswan",)),
    **dict.fromkeys((".vb", ".vboy"), ("mednafen_vb",)),
    **dict.fromkeys((".lnx", ".lyx"), ("handy", "mednafen_lynx")),
    ".a26": ("stella",),
    ".a78": ("prosystem",),
    **dict.fromkeys((".gdi", ".cdi"), ("flycast",)),
}
ARCADE_CORES = ("fbneo", "mame2003_plus", "mame")
# .cue, .chd, .iso e .m3u sono usati da molte console: decide il nome della cartella.
DISC_EXTENSIONS = {".cue", ".chd", ".iso", ".m3u"}
DISC_FOLDERS = (
    (re.compile(r"saturn", re.I), ("mednafen_saturn", "kronos")),
    (re.compile(r"dreamcast|naomi|atomiswave|(?:^|\W)dc(?:\W|$)", re.I), ("flycast",)),
    (re.compile(r"(?:sega|mega)[\s_-]*cd|genesis|mega[\s_-]*drive", re.I), ("genesis_plus_gx",)),
    (re.compile(r"pc[\s_-]*engine|turbo[\s_-]*grafx|pce|tg-?16", re.I),
     ("mednafen_pce_fast", "mednafen_pce")),
    (re.compile(r"neo[\s_-]*geo[\s_-]*cd|fbneo|arcade", re.I), ("fbneo",)),
)
# File di sistema arcade che stanno fra le ROM ma non sono giochi.
ARCADE_SYSTEM_FILES = {
    "neogeo.zip", "neocdz.zip", "pgm.zip", "qsound.zip", "qsound_hle.zip", "skns.zip",
    "decocass.zip", "cchip.zip", "midssio.zip", "nmk004.zip", "isgsm.zip", "ym2608.zip",
    "bubsys.zip", "coleco.zip", "awbios.zip", "naomi.zip", "naomi2.zip", "hod2bios.zip",
    "f355bios.zip", "f355dlx.zip", "airlbios.zip",
}


@dataclass(frozen=True)
class Installed:
    """Un emulatore trovato: come si avvia e chi lo aggiorna."""
    emulator: str
    kind: str
    path: str
    command: tuple
    user_flatpak: bool = False

    @property
    def directory(self):
        return os.path.dirname(self.path)

    @property
    def updatable(self):
        return self.kind == FEYORA or self.user_flatpak


def _home():
    return os.path.expanduser("~")


def _config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config")


def _data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.join(_home(), ".local", "share")


def install_directory(emulator, root):
    return os.path.join(root, SPECS[emulator].folder)


def appimage_path(emulator, root):
    spec = SPECS[emulator]
    return os.path.join(root, spec.folder, f"{spec.folder}.AppImage")


# ------------------------------------------------------------------ ricerca

def find(emulator, root):
    """L'emulatore da usare: prima quello di FEYORA, poi quello del sistema."""
    path = appimage_path(emulator, root)
    if os.path.isfile(path) and os.access(path, os.X_OK):
        return Installed(emulator, FEYORA, path, (path,))
    for installed in _system_candidates(emulator):
        # RetroArch senza core non avvia niente: meglio proporre quello completo.
        if emulator != "retroarch" or _has_cores(installed):
            return installed
    return None


def _system_candidates(emulator):
    spec = SPECS[emulator]
    for program in spec.programs:
        path = host.which(program)
        if path:
            yield Installed(emulator, SYSTEM, path, (path,))
            break
    flatpak = host.which("flatpak")
    if not flatpak:
        return
    for exports, user in ((os.path.join(_data_home(), "flatpak"), True),
                          ("/var/lib/flatpak", False)):
        path = os.path.join(exports, "exports", "bin", spec.flatpak)
        if os.path.lexists(path):
            yield Installed(emulator, FLATPAK, path,
                            (flatpak, "run", "--user" if user else "--system", spec.flatpak), user)
            return


def _has_cores(installed):
    return any(name.endswith("_libretro.so")
               for directory in retroarch_directories(installed)[0]
               for name in _listdir(directory))


def _listdir(directory):
    try:
        return os.listdir(directory)
    except OSError:
        return []


# ------------------------------------------------------------------ RetroArch

def _portable_retroarch(path):
    """Cartella dati di RetroArch: l'AppImage usa <nome>.home come cartella utente."""
    return os.path.join(path + ".home", ".config", "retroarch")


def _retroarch_data(installed):
    if installed.kind == FEYORA:
        return _portable_retroarch(installed.path)
    if installed.kind == FLATPAK:
        return os.path.join(_home(), ".var", "app", SPECS["retroarch"].flatpak,
                            "config", "retroarch")
    return os.path.join(_config_home(), "retroarch")


def retroarch_directories(installed):
    """Cartelle dei core e delle loro descrizioni, in ordine di precedenza."""
    data = _retroarch_data(installed)
    cores = [os.path.join(data, "cores")]
    info = [os.path.join(data, "cores"), os.path.join(data, "info")]
    if installed.kind == SYSTEM:
        cores += [host.system_path("/usr/lib/libretro"), host.system_path("/usr/lib64/libretro"),
                  host.system_path("/usr/lib/x86_64-linux-gnu/libretro")]
        info += [host.system_path("/usr/share/libretro/info")]
    return cores, info


def _core_name(core):
    return core["id"].removesuffix(".so").removesuffix("_libretro")


def _is_mega_drive(file):
    """Distingue le ROM .bin e .md da tracce audio e file di testo Markdown."""
    return b"SEGA" in file.read(0x110)[0x100:]


@functools.lru_cache(maxsize=4096)
def _archive_game_type(path, _modified, _size):
    """Estensione dell'unica ROM contenuta in uno zip, oppure stringa vuota."""
    try:
        with zipfile.ZipFile(path) as archive:
            found = []
            for member in archive.infolist():
                extension = os.path.splitext(member.filename)[1].lower()
                if extension in (".bin", ".md"):
                    with archive.open(member) as source:
                        if _is_mega_drive(source):
                            found.append(".md")
                elif extension in AUTOMATIC_CORES:
                    found.append(extension)
            return found[0] if len(set(found)) == 1 else ""
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error):
        return ""


def _wanted_cores(path, games_dir):
    extension = os.path.splitext(path)[1].lower()
    if extension in (".bin", ".md"):
        try:
            with open(path, "rb") as file:
                return AUTOMATIC_CORES[".md"] if _is_mega_drive(file) else ()
        except OSError:
            return ()
    if extension in AUTOMATIC_CORES:
        return AUTOMATIC_CORES[extension]
    if extension in (".zip", ".7z"):
        if os.path.basename(path).lower() in ARCADE_SYSTEM_FILES:
            return ()
        if extension == ".zip":
            try:
                status = os.stat(path)
            except OSError:
                return ()
            inner = _archive_game_type(path, status.st_mtime_ns, status.st_size)
            if inner:
                return AUTOMATIC_CORES[inner]
        return ARCADE_CORES
    if extension in DISC_EXTENSIONS:
        # Comprende il nome della cartella scelta ("Saturn") e le sottocartelle.
        folder = os.path.join(os.path.basename(games_dir),
                              os.path.dirname(os.path.relpath(path, games_dir)))
        return next((cores for pattern, cores in DISC_FOLDERS if pattern.search(folder)), ())
    return ()


def automatic_core(path, games_dir, cores):
    """Il core installato adatto a questo gioco, o None se non e' riconoscibile."""
    available = {_core_name(core): core for core in cores}
    return next((available[name] for name in _wanted_cores(path, games_dir)
                 if name in available), None)


# ------------------------------------------------------------------ avvio

def _needs_x11(hud_enabled):
    return hud_enabled or session.gamescope() or session.legacy()


def _base_command(installed, hud_enabled, games_dir=None):
    if installed.kind != FLATPAK:
        return list(installed.command)
    *flatpak_run, application = installed.command
    options = []
    if games_dir:
        options.append(f"--filesystem={games_dir}:ro")
    if _needs_x11(hud_enabled):
        # Altrimenti la finestra si aprirebbe sul desktop, fuori da Gamescope. Anche l'overlay
        # di FEYORA Legacy vede solo le finestre X11.
        options += ["--nosocket=wayland", "--nosocket=fallback-x11", "--socket=x11"]
    return [*flatpak_run, *options, application]


def open_command(installed, hud_enabled=False):
    """Apre l'emulatore senza gioco, per la configurazione."""
    return _base_command(installed, hud_enabled)


def game_command(installed, game, games_dir, hud_enabled=False, core=None):
    command = _base_command(installed, hud_enabled, games_dir)
    return command + {
        "duckstation": ["-batch", "-fullscreen", "--", game],
        "pcsx2": ["-batch", "-fullscreen", "--", game],
        "ppsspp": ["--fullscreen", game],
        "dolphin": ["--batch", f"--exec={game}", "--config=Dolphin.Display.Fullscreen=True"],
        # RPCS3 accetta --fullscreen solo insieme a --no-gui.
        "rpcs3": ["--no-gui", "--fullscreen", game],
        "azahar": ["-f", game],
        "cemu": ["-f", "-g", game],
        "eden": ["-f", "-g", game],
        "retroarch": ["-L", core["path"] if core else "", "--fullscreen", game],
    }[installed.emulator]


def _fuse_available():
    return os.access("/dev/fuse", os.R_OK | os.W_OK) and bool(
        host.which("fusermount3") or host.which("fusermount"))


def environment(installed):
    """Ambiente pulito: le librerie di FEYORA non devono finire nell'emulatore."""
    env = os.environ.copy()
    bundles = [path for path in (getattr(sys, "_MEIPASS", None), env.get("APPDIR")) if path]
    for name in ("APPDIR", "APPIMAGE", "ARGV0", "OWD"):
        env.pop(name, None)
    if getattr(sys, "frozen", False):
        # PyInstaller conserva qui il valore che c'era prima di FEYORA.
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    for name, value in list(env.items()):
        if not bundles or name.startswith("FEYORA_") or not any(b in value for b in bundles):
            continue
        entries = [entry for entry in value.split(os.pathsep)
                   if not any(entry == b or entry.startswith(b.rstrip("/") + "/")
                              for b in bundles)]
        if entries:
            env[name] = os.pathsep.join(entries)
        else:
            del env[name]
    if installed.kind == FEYORA:
        env["DISABLE_AUTO_UPDATES"] = "1"       # PPSSPP ed Eden: aggiorna FEYORA
        if not _fuse_available():
            env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        if installed.emulator == "retroarch":
            env.pop("XDG_CONFIG_HOME", None)    # altrimenti ignora la cartella portatile
    return env


# ------------------------------------------------------------------ file di sistema

def system_directory(emulator, installed):
    """Dove l'emulatore cerca BIOS o chiavi, oppure None se serve il suo menu."""
    if emulator == "retroarch":
        return os.path.join(_retroarch_data(installed), "system")
    if installed.kind == FLATPAK:
        sandbox = os.path.join(_home(), ".var", "app", SPECS[emulator].flatpak)
        config, data = os.path.join(sandbox, "config"), os.path.join(sandbox, "data")
        duckstation = os.path.join(config, "duckstation")
    else:
        config, data = _config_home(), _data_home()
        # DuckStation usa XDG_CONFIG_HOME solo se e' impostata. Nel Flatpak FEYORA la imposta
        # sempre per se': conta quella del sistema, dove gira l'emulatore.
        chosen = os.environ.get("HOST_XDG_CONFIG_HOME" if host.SANDBOXED else "XDG_CONFIG_HOME")
        duckstation = (os.path.join(config, "duckstation") if chosen
                       else os.path.join(_home(), ".local", "share", "duckstation"))
    return {
        "duckstation": os.path.join(duckstation, "bios"),
        "pcsx2": os.path.join(config, "PCSX2", "bios"),
        "cemu": os.path.join(data, "Cemu"),
    }.get(emulator)


# Dimensioni accettate: DuckStation usa BIOS di PS1, PS2 e PS3, PCSX2 solo di PS2.
BIOS_SIZES = {"duckstation": (512 * 1024, 4 * 1024 * 1024),
              "pcsx2": (4 * 1024 * 1024, 8 * 1024 * 1024)}


def missing_bios(emulator, installed):
    """Cartella in cui manca il BIOS indispensabile, o None se e' tutto a posto.

    Senza BIOS PCSX2 si chiude in silenzio: meglio dirlo prima di avviarlo.
    """
    setting = {"duckstation": ("settings.ini", "BIOS", "SearchDirectory"),
               "pcsx2": (os.path.join("inis", "PCSX2.ini"), "Folders", "Bios")}.get(emulator)
    if not setting:
        return None
    directory = system_directory(emulator, installed)
    data = os.path.dirname(directory)
    filename, section, key = setting
    try:
        with open(os.path.join(data, filename), encoding="utf-8", errors="replace") as file:
            current = ""
            for line in file:
                line = line.strip()
                if line.startswith("["):
                    current = line.strip("[]")
                name, separator, value = line.partition("=")
                if separator and current == section and name.strip() == key and value.strip():
                    directory = os.path.join(data, value.strip())
    except OSError:
        pass    # mai avviato: vale la cartella predefinita
    smallest, largest = BIOS_SIZES[emulator]
    for name in _listdir(directory):
        try:
            if smallest <= os.path.getsize(os.path.join(directory, name)) <= largest:
                return None
        except OSError:
            continue
    return directory


def place_system_files(source_dir, target_dir):
    """Copia i file dell'utente senza toccare quelli piu' recenti gia' presenti."""
    os.makedirs(target_dir, exist_ok=True)
    for name in _listdir(source_dir):
        source, target = os.path.join(source_dir, name), os.path.join(target_dir, name)
        if name.startswith(".") or os.path.islink(source) or not os.path.isfile(source):
            continue
        if not os.path.exists(target) or os.path.getmtime(source) > os.path.getmtime(target):
            shutil.copy2(source, target)


# ------------------------------------------------------------------ installazione

def _get(url, headers=USER_AGENT):
    response = requests.get(url, timeout=(15, 60), headers=headers)
    response.raise_for_status()
    return response


def resolve_package(emulator):
    """Indirizzo e checksum del pacchetto ufficiale piu' recente."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise ValueError("Gli emulatori per Linux sono disponibili solo per PC a 64 bit x86.")
    spec = SPECS[emulator]
    if spec.repository:
        # "latest" e non l'elenco: quello di RPCS3 non e' in ordine di data.
        release = _get(f"https://api.github.com/repos/{spec.repository}/releases/latest",
                       GITHUB_HEADERS).json()
        for asset in release.get("assets", []):
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            if not re.fullmatch(spec.asset, name, re.I) or not url.startswith(
                    f"https://github.com/{spec.repository}/releases/download/"):
                continue
            digest = str(asset.get("digest") or "").removeprefix("sha256:").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"GitHub non ha fornito un checksum SHA-256 per {spec.label}.")
            return {"url": url, "name": name, "digest": digest,
                    "size": int(asset.get("size") or 0)}
        raise ValueError(f"Non trovo il pacchetto Linux ufficiale di {spec.label}.")
    if emulator == "eden":
        page = html.unescape(_get("https://git.eden-emu.dev/eden-emu/eden/releases").text)
        match = re.search(r"https://stable\.eden-emu\.dev/v(\d+\.\d+\.\d+)/"
                          r"Eden-Linux-v\1-amd64-gcc-standard\.AppImage(?![\w.])", page)
        if not match:
            raise ValueError("Non trovo il pacchetto Linux stabile nella pagina ufficiale di Eden.")
        return {"url": match[0], "name": match[0].rsplit("/", 1)[-1], "digest": "", "size": 0}
    if emulator == "retroarch":
        release = _get("https://api.github.com/repos/libretro/RetroArch/releases/latest",
                       GITHUB_HEADERS).json()
        version = str(release.get("tag_name") or "").removeprefix("v")
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError("Versione ufficiale di RetroArch non valida.")
        return {"url": f"https://buildbot.libretro.com/stable/{version}/linux/x86_64/RetroArch.7z",
                "name": f"RetroArch-{version}.7z", "digest": "", "size": 0}
    raise ValueError("Download non configurato per questo emulatore.")


def _check_appimage(path):
    with open(path, "rb") as file:
        header = file.read(11)
    if header[:4] != b"\x7fELF" or header[8:11] != b"AI\x02":
        raise ValueError("Il file scaricato non è un AppImage valido: download annullato.")


def _publish(source, emulator, root):
    """Mette l'AppImage al suo posto in un colpo solo, anche se e' in uso."""
    _check_appimage(source)
    os.chmod(source, 0o755)
    os.makedirs(install_directory(emulator, root), exist_ok=True)
    os.replace(source, appimage_path(emulator, root))


def install(emulator, root, *, download, extract, update=False):
    """Installa o aggiorna. download(package, path) ed extract(path, dir) sono di server.py."""
    installed = find(emulator, root)
    if installed and not update:
        return installed
    if installed and not installed.updatable:
        raise ValueError(f"{SPECS[emulator].label} è gestito dal sistema: "
                         "aggiornalo dal gestore dei programmi.")
    if emulator == "dolphin":
        _install_flatpak(emulator, update=bool(installed))
    elif installed and installed.kind == FLATPAK:
        _install_flatpak(emulator, update=True)
    else:
        os.makedirs(root, exist_ok=True)
        package = resolve_package(emulator)
        with tempfile.TemporaryDirectory(prefix=f".{emulator}-", dir=root) as temporary:
            archive = os.path.join(temporary, package["name"])
            download(package, archive)
            download_progress.report("installing")
            if emulator == "retroarch":
                _install_retroarch(archive, temporary, root, extract)
            else:
                _publish(archive, emulator, root)
    installed = find(emulator, root)
    if not installed:
        raise RuntimeError(f"Installazione di {SPECS[emulator].label} incompleta.")
    return installed


def _install_retroarch(archive, temporary, root, extract):
    extracted = os.path.join(temporary, "extracted")
    os.makedirs(extracted)
    extract(archive, extracted)
    source = os.path.join(extracted, "RetroArch-Linux-x86_64", "RetroArch-Linux-x86_64.AppImage")
    if not os.path.isfile(source):
        raise ValueError("Il pacchetto ufficiale non contiene l'AppImage di RetroArch.")
    os.makedirs(_portable_retroarch(source), exist_ok=True)
    _install_cores(_portable_retroarch(source))
    target = appimage_path("retroarch", root)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    # Prima i dati (configurazione e salvataggi restano), per ultimo il programma.
    shutil.copytree(source + ".home", target + ".home", dirs_exist_ok=True)
    _publish(source, "retroarch", root)


def _install_cores(data):
    # RetroArch cerca le descrizioni accanto ai core.
    cores = os.path.join(data, "cores")
    os.makedirs(cores, exist_ok=True)
    checksums = {}
    for line in _get(RETROARCH_CORES_URL + ".index-extended").text.splitlines():
        fields = line.split()
        if len(fields) == 3 and re.fullmatch(r"[0-9a-f]{8}", fields[1]):
            checksums[fields[2]] = int(fields[1], 16)
    installed = 0
    for core in RETROARCH_CORES:
        try:
            _install_core(f"{core}_libretro.so", checksums, cores)
            installed += 1
        except (requests.RequestException, OSError, ValueError, zipfile.BadZipFile) as exc:
            logging.warning("Core RetroArch %s non installato: %s", core, exc)
    if not installed:
        raise ValueError("Non è stato possibile scaricare i core di RetroArch.")
    with tempfile.TemporaryFile() as file:
        _download_small(RETROARCH_INFO_URL, file)
        with zipfile.ZipFile(file) as archive:
            for member in archive.infolist():
                name = os.path.basename(member.filename)
                if name.endswith("_libretro.info") and member.file_size < 1024 * 1024:
                    with open(os.path.join(cores, name), "wb") as output:
                        output.write(archive.read(member))


def _download_small(url, output):
    with requests.get(url, stream=True, timeout=(15, 60), headers=USER_AGENT) as response:
        response.raise_for_status()
        size = 0
        for chunk in response.iter_content(chunk_size=1024 * 256):
            size += len(chunk)
            if size > CORE_ARCHIVE_LIMIT:
                raise ValueError("Il file supera il limite di download consentito.")
            output.write(chunk)


def _install_core(name, checksums, directory):
    archive_name = name + ".zip"
    if archive_name not in checksums:
        raise ValueError("assente dall'indice ufficiale")
    with tempfile.TemporaryFile(dir=directory) as file:
        _download_small(RETROARCH_CORES_URL + archive_name, file)
        with zipfile.ZipFile(file) as archive:
            member = archive.getinfo(name) if name in archive.namelist() else None
            # L'indice riporta il CRC della libreria; zipfile lo ricontrolla estraendo.
            if not member or member.CRC != checksums[archive_name] or member.file_size > CORE_LIMIT:
                raise ValueError("il checksum non corrisponde")
            target = os.path.join(directory, name)
            try:
                with archive.open(member) as source, open(target, "wb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
            except Exception:
                os.unlink(target)
                raise


def _install_flatpak(emulator, update=False):
    spec = SPECS[emulator]
    flatpak = host.which("flatpak")
    if not flatpak:
        raise ValueError(f"{spec.label} per Linux è distribuito come Flatpak, ma Flatpak non è "
                         "installato. Installa il pacchetto «flatpak» e riprova.")
    download_progress.report("installing")
    if update:
        steps = [["update", "--user", "-y", "--noninteractive", spec.flatpak]]
    else:
        steps = [["remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPOSITORY],
                 ["install", "--user", "-y", "--noninteractive", "flathub", spec.flatpak]]
    for step in steps:
        try:
            result = host.run([flatpak, *step], capture_output=True, text=True,
                                    stdin=subprocess.DEVNULL, timeout=FLATPAK_INSTALL_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Flatpak non ha risposto in tempo: riprova più tardi.") from None
        if result.returncode:
            reason = (result.stderr or result.stdout).strip().splitlines()
            raise RuntimeError(reason[-1] if reason else f"Flatpak: errore {result.returncode}")


# ------------------------------------------------------------------ cartelle dei giochi

def quick_folders():
    """Cartelle proposte per scegliere i giochi: utente, cartelle XDG e altri dischi."""
    home = _home()
    folders = [("Cartella personale", home)]
    try:
        with open(os.path.join(_config_home(), "user-dirs.dirs"), encoding="utf-8") as file:
            for match in re.finditer(
                    r'^XDG_(?:DESKTOP|DOWNLOAD|DOCUMENTS)_DIR="(.+)"\s*$', file.read(), re.M):
                path = match[1].replace("$HOME", home, 1)
                if os.path.realpath(path) != os.path.realpath(home):
                    folders.append((os.path.basename(path), path))
    except OSError:
        folders += [(name, os.path.join(home, name))
                    for name in ("Desktop", "Documents", "Downloads")]
    user = getpass.getuser()
    for parent in (f"/run/media/{user}", f"/media/{user}", "/mnt"):
        folders += [(f"Unità {name}", os.path.join(parent, name))
                    for name in sorted(_listdir(parent))]
    folders.append(("File system", "/"))
    return [(label, os.path.realpath(path)) for label, path in folders
            if os.path.isdir(path) and os.access(path, os.R_OK | os.X_OK)]
