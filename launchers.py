"""Steam, Epic Games e Nexus su Linux: presenza, versione, installazione e aggiornamenti.

Steam ed Epic si installano dal gestore dei programmi del sistema, con la password chiesta dal
sistema; solo su Arch e derivate, dove i pacchetti sono nei repository gia' attivi. Nexus e'
l'AppImage ufficiale, controllata con il suo SHA-512 e messa dove la mette il suo installatore:
cosi' Nexus la riconosce e continua ad aggiornarsi da solo. Altrove si apre la pagina ufficiale.

Un pacchetto del sistema si segnala soltanto: aggiornarlo da solo, su Arch, puo' rompere il resto.
"""
from __future__ import annotations

import contextlib
import fcntl
import glob
import hashlib
import logging
import os
import platform
import re
import stat
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import requests

import download_progress
import host
import scanner


@dataclass(frozen=True)
class Client:
    name: str
    packages: tuple
    page: str


CLIENTS = {
    "steam": Client("Steam", ("steam",), "https://store.steampowered.com/about/"),
    "epic": Client("Epic Games", ("epic-games-launcher-bin", "epic-games-launcher"),
                   "https://store.epicgames.com/download"),
    "nexus": Client("Nexus Launcher", ("nexus-launcher-bin", "nexus-launcher"),
                    "https://github.com/domsvoboda/nexus-launcher"),
}
QUERY_SECONDS = 15
UPDATES_SECONDS = 90
UPDATES_KEPT = 6 * 3600

REPOSITORY = "domsvoboda/nexus-launcher"
ASSET = "Nexus-x86_64.AppImage"
ASSET_LIMIT = 256 * 1024 * 1024
TAG = re.compile(r"native-v(\d+\.\d+\.\d+)")
RECEIPT, RECEIPT_MAGIC = ".installer-receipt-v1", "nexus-appimage-installer-v1"
MENU_ENTRY = "org.xodusgaming.nexus.desktop"
# La stessa icona, fissata, del loro installatore.
ICON = "org.xodusgaming.nexus.png"
ICON_URL = (f"https://raw.githubusercontent.com/{REPOSITORY}/"
            "f2c71e21da47fcbfb5f9076d4669e371bbab9c2b/assets/icon.png")
ICON_SHA256 = "4a704edafef74b5f4fdcf1d27647e54bd8045874e57b01b592b3b3ffc6dfae34"
DOWNLOAD_HOSTS = ("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                  "raw.githubusercontent.com")
USER_AGENT = {"User-Agent": "FEYORA-Launcher"}


class LauncherError(RuntimeError):
    """cancelled, busy, outdated, driver, network, checksum, folder, failed."""


_lock = threading.Lock()
_updates: dict[str, str] = {}
_checked_at = None


def _run(*arguments, timeout=QUERY_SECONDS):
    """Uscita e codice di un comando di sola lettura, in inglese."""
    try:
        done = host.run(list(arguments), capture_output=True, text=True, timeout=timeout,
                        check=False, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return "", -1
    return done.stdout, done.returncode


def program(key):
    return {"steam": scanner._detect_steam_exe, "epic": scanner._detect_epic_exe,
            "nexus": scanner.nexus_launcher}[key]()


# ------------------------------------------------------------------ pacchetti di Arch

def _pacman():
    return bool(host.which("pacman") and host.which("pkexec"))


def _package(key):
    """Il pacchetto che ha installato il client: (nome, versione)."""
    if host.which("pacman"):
        for name in CLIENTS[key].packages:
            text, code = _run("pacman", "-Q", name)
            if code == 0 and len(text.split()) == 2:
                return tuple(text.split())
    return None


def _offered(key):
    """Il nome del pacchetto nei repository attivi del sistema, se c'e'."""
    if key != "nexus" and _pacman():
        for name in CLIENTS[key].packages:
            if _run("pacman", "-Si", name)[1] == 0:
                return name
    return None


def _vendors():
    found = set()
    for path in glob.glob("/sys/class/drm/card*/device/vendor"):
        with contextlib.suppress(OSError):
            found.add(Path(path).read_text(encoding="ascii").strip().lower())
    return found


def _steam_drivers():
    """I driver Vulkan a 32 bit per le schede di questo PC. Senza dirlo, pacman prenderebbe il
    primo dell'elenco, che puo' essere quello di un'altra marca."""
    if _run("pacman", "-T", "lib32-vulkan-driver")[1] == 0:
        return []
    wanted = []
    for vendor in sorted(_vendors()):
        if vendor == "0x10de":
            owner = _run("pacman", "-Qqo", "/usr/lib/libGLX_nvidia.so.0")[0].strip()
            wanted.append(f"lib32-{owner}" if re.fullmatch(r"nvidia[a-z0-9-]*-utils", owner)
                          else "lib32-vulkan-nouveau")
        elif vendor in ("0x1002", "0x8086"):
            wanted.append("lib32-vulkan-radeon" if vendor == "0x1002" else "lib32-vulkan-intel")
    if not wanted or any(_run("pacman", "-Si", name)[1] for name in wanted):
        raise LauncherError("driver")
    return wanted


def _install_packages(names):
    """{client: pacchetto}, tutti insieme: la password si scrive una volta sola."""
    packages = [*names.values(), *(_steam_drivers() if "steam" in names else [])]
    download_progress.report("installing")
    # Nessun limite di tempo: aspetta la password, e pacman non va mai interrotto a meta'.
    try:
        done = host.run(["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", *packages],
                        capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                        env={**os.environ, "LC_ALL": "C"})
    except OSError as exc:
        raise LauncherError("failed") from exc
    if done.returncode == 0:
        return
    text = f"{done.stdout}\n{done.stderr}"
    logging.warning("Pacchetti %s non installati (%s): %s", packages, done.returncode, done.stderr.strip()[-400:])
    if done.returncode in (126, 127):           # finestra della password chiusa o non disponibile
        raise LauncherError("cancelled")
    if "unable to lock database" in text:
        raise LauncherError("busy")
    # L'elenco dei pacchetti e' vecchio: prima si aggiorna tutto il sistema.
    if "failed retrieving file" in text or "could not satisfy dependencies" in text:
        raise LauncherError("outdated")
    raise LauncherError("failed")


# ------------------------------------------------------------------ Nexus

def _applications():
    return scanner._xdg_data_home() / "applications"


def _nexus_folder():
    return Path.home() / ".local" / "opt" / "nexus-launcher"


def _receipt(folder):
    """{impronta: versione} delle AppImage messe dall'installatore, di Nexus o di FEYORA."""
    try:
        lines = (folder / RECEIPT).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return {}
    if not lines or lines[0] != RECEIPT_MAGIC:
        return {}
    rows = (line.split(" ") for line in lines[2:])
    return {row[0]: TAG.fullmatch(row[1])[1] for row in rows if len(row) == 2 and TAG.fullmatch(row[1])}


def _sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _appimage_version():
    """La versione dell'AppImage gestita; None se non c'e' o se non l'ha messa l'installatore."""
    folder = _nexus_folder()
    known = _receipt(folder)
    try:
        return known.get(_sha256(folder / ASSET)) if known else None
    except OSError:
        return None


def _get(url, limit, stream_to=None):
    """Scarica da GitHub entro un limite; con stream_to scrive su file e riferisce la percentuale."""
    try:
        with requests.get(url, stream=True, timeout=(15, 60), headers=USER_AGENT) as response:
            response.raise_for_status()
            parts = requests.utils.urlparse(response.url)
            if parts.scheme != "https" or parts.hostname not in DOWNLOAD_HOSTS:
                raise LauncherError("network")
            total = int(response.headers.get("Content-Length") or 0)
            received, kept = 0, []
            for chunk in response.iter_content(512 * 1024):
                received += len(chunk)
                if received > limit:
                    raise LauncherError("checksum")
                if stream_to is None:
                    kept.append(chunk)
                else:
                    stream_to.write(chunk)
                    download_progress.report("downloading", received, total)
            return b"".join(kept)
    except (requests.RequestException, ValueError) as exc:
        logging.warning("Nexus non scaricato: %s", exc)
        raise LauncherError("network") from exc


def _latest_nexus():
    """(tag, versione) dell'ultima versione pubblicata."""
    try:
        response = requests.head(f"https://github.com/{REPOSITORY}/releases/latest", timeout=(15, 30),
                                 allow_redirects=True, headers=USER_AGENT)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise LauncherError("network") from exc
    tag = response.url.rsplit("/", 1)[-1]
    found = TAG.fullmatch(tag)
    if response.url != f"https://github.com/{REPOSITORY}/releases/tag/{tag}" or not found:
        raise LauncherError("network")
    return tag, found[1]


def _own_folder(path):
    """Crea la cartella e controlla che solo l'utente possa scriverci: conterra' un programma."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = os.lstat(path)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise LauncherError("folder")


def _write(path, data, mode=0o600):
    """Scrive in un colpo solo."""
    descriptor, temporary = tempfile.mkstemp(prefix=".feyora-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def _menu_entry(image, icon):
    return (f'[Desktop Entry]\nType=Application\nName=Nexus Launcher\nExec="{image}"\nIcon={icon}\n'
            "Terminal=false\nCategories=Game;\nStartupWMClass=org.xodusgaming.nexus\n"
            "X-Nexus-AppImage-Installer=true\n")


def _publish_menu_entry(folder):
    applications, image, icon = _applications(), folder / ASSET, folder / ICON
    if re.search(r"""['"`$%\\]""", str(image)):
        raise LauncherError("folder")
    if not icon.exists():
        with contextlib.suppress(LauncherError, OSError):     # senza icona funziona lo stesso
            data = _get(ICON_URL, 64 * 1024)
            if hashlib.sha256(data).hexdigest() == ICON_SHA256:
                _write(icon, data)
    applications.mkdir(parents=True, exist_ok=True)
    entry = applications / MENU_ENTRY
    ours = _menu_entry(image, icon if icon.exists() else "applications-games")
    if entry.is_file() and "X-Nexus-AppImage-Installer=true" not in entry.read_text(encoding="utf-8", errors="replace"):
        return                                                # una voce scritta dall'utente
    _write(entry, ours.encode())


def _install_nexus():
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise LauncherError("failed")
    folder = _nexus_folder()
    if (Path.home() / ".nexus-appimage" / "nexus-launcher").exists():
        raise LauncherError("folder")                         # l'altro posto del loro installatore
    for path in (folder.parent.parent, folder.parent, folder):
        _own_folder(path)
    lock = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)      # lo stesso blocco del loro installatore
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        image, known, current = folder / ASSET, _receipt(folder), None
        if image.exists() or image.is_symlink():
            current = _sha256(image) if stat.S_ISREG(os.lstat(image).st_mode) else None
            if current not in known:
                raise LauncherError("folder")                 # non l'ha messa l'installatore: non si tocca
        tag, version = _latest_nexus()
        if current and _newer(known[current], version):
            return
        base = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{ASSET}"
        sums = _get(f"{base}.sha512sum", 512).decode("ascii", "replace")
        expected = re.fullmatch(rf"([0-9a-f]{{128}}) [ *]{re.escape(ASSET)}\n?", sums)
        if not expected:
            raise LauncherError("checksum")
        with tempfile.TemporaryDirectory(prefix=".nexus-installer.", dir=folder.parent) as temporary:
            staged = Path(temporary) / ASSET
            with open(staged, "wb") as file:
                _get(base, ASSET_LIMIT, file)
                file.flush()
                os.fsync(file.fileno())
            download_progress.report("installing")
            with open(staged, "rb") as file:
                header = file.read(20)
                file.seek(0)
                found = hashlib.file_digest(file, "sha512").hexdigest()
            if found != expected[1] or header[:7] != b"\x7fELF\x02\x01\x01" or header[8:11] != b"AI\x02":
                raise LauncherError("checksum")
            staged.chmod(0o700)
            new = _sha256(staged)
            rows = [f"{current} native-v{known[current]}"] if current and current != new else []
            heading = [RECEIPT_MAGIC, str(_applications())]
            # Prima entrambe le impronte: un'interruzione lascia sempre un'AppImage riconosciuta.
            _write(folder / RECEIPT, "\n".join([*heading, *rows, f"{new} {tag}", ""]).encode())
            os.replace(staged, image)
            _write(folder / RECEIPT, "\n".join([*heading, f"{new} {tag}", ""]).encode())
        _publish_menu_entry(folder)
    finally:
        os.close(lock)


# ------------------------------------------------------------------ quello che usa il server

def _numbers(version):
    return [int(part) for part in re.findall(r"\d+", str(version).split("-")[0].split(":")[-1])]


def _newer(version, other):
    """Se `version` e' uguale o piu' recente di `other`."""
    return _numbers(version) >= _numbers(other)


def state():
    """Una riga per client. way: come si installa o aggiorna qui ("package", "appimage", "page")."""
    rows = []
    for key, client in CLIENTS.items():
        found = program(key)
        package = _package(key) if found else None
        managed = _appimage_version() if found and key == "nexus" and not package else None
        if found:
            way = "appimage" if managed else "system"
        else:
            way = "appimage" if key == "nexus" else "package" if _offered(key) else "page"
        rows.append({"id": key, "name": client.name, "installed": bool(found), "way": way,
                     "version": managed or (package[1].rsplit("-", 1)[0] if package else ""),
                     "update": _updates.get(key, "") if found else ""})
    return rows


def install(key):
    """Installa, o aggiorna l'AppImage di Nexus. Ritorna la pagina da aprire se qui non si puo'."""
    if key not in CLIENTS:
        raise LauncherError("failed")
    if not _lock.acquire(blocking=False):
        raise LauncherError("busy")
    try:
        if key == "nexus":
            if program(key) and not _appimage_version():
                raise LauncherError("system")
            _install_nexus()
        elif not program(key):
            name = _offered(key)
            if not name:
                return CLIENTS[key].page
            _install_packages({key: name})
        host._programs.clear()
        if not program(key):
            raise LauncherError("failed")
        _updates.pop(key, None)
        return None
    except OSError as exc:
        logging.exception("Installazione di %s", key)
        raise LauncherError("failed") from exc
    finally:
        _lock.release()


def install_all(keys):
    """Steam ed Epic insieme, dal gestore dei pacchetti. Quelli gia' presenti si saltano."""
    if not set(keys) <= {"steam", "epic"}:
        raise LauncherError("failed")
    if not _lock.acquire(blocking=False):
        raise LauncherError("busy")
    try:
        names = {key: _offered(key) for key in keys if not program(key)}
        if not all(names.values()):
            raise LauncherError("failed")
        if names:
            _install_packages(names)
            host._programs.clear()
        if not all(map(program, keys)):
            raise LauncherError("failed")
    finally:
        _lock.release()


def check_updates(force=False):
    """{client: versione nuova}. Legge soltanto: checkupdates usa un elenco suo, non quello del sistema."""
    global _checked_at
    if not force and _checked_at is not None and time.monotonic() - _checked_at < UPDATES_KEPT:
        return dict(_updates)
    _checked_at = time.monotonic()
    packages = {found[0]: (key, found[1]) for key in CLIENTS if program(key) and (found := _package(key))}
    found = {}
    if packages:
        tool = ["checkupdates", "--nocolor"] if host.which("checkupdates") else ["pacman", "-Qu"]
        for line in _run(*tool, timeout=UPDATES_SECONDS)[0].splitlines():
            row = re.fullmatch(r"(\S+) \S+ -> (\S+)", line.strip())
            if row and row[1] in packages:
                found[packages[row[1]][0]] = row[2].rsplit("-", 1)[0]
    if program("nexus") and "nexus" not in found:
        installed = _appimage_version() or next((version for key, version in packages.values() if key == "nexus"), "")
        with contextlib.suppress(LauncherError):
            latest = _latest_nexus()[1]
            if installed and not _newer(installed, latest):
                found["nexus"] = latest
    _updates.clear()
    _updates.update(found)
    return dict(found)
