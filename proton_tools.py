"""Versioni di Proton per Steam: elenco, download, aggiornamento e rimozione.

Si installano dove le cerca Steam (compatibilitytools.d), dalle pagine ufficiali su GitHub e con
l'impronta SHA-256 controllata. FEYORA toglie solo quelle che ha installato lei.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
from typing import NamedTuple

import requests

import download_progress
import host
import launch_options

HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "FEYORA-Launcher"}
MARK = ".feyora.json"               # lascia detto chi ha installato la versione
STAGING = ".feyora-proton-"
MAX_ARCHIVE = 2 * 1024 ** 3
MAX_CONTENT = 8 * 1024 ** 3
GROWTH = 5                          # una versione aperta occupa circa cinque volte l'archivio
LATEST_SECONDS = 3600
# Cio' che serve a un processore x86-64-v3, come lo chiama /proc/cpuinfo.
V3_FLAGS = {"avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe"}


class Source(NamedTuple):
    label: str
    repository: str
    asset: str              # nome dell'archivio; {cpu} e' la variante per questo processore
    tool: str               # nome interno delle versioni di questa famiglia


SOURCES = {
    "ge": Source("GE-Proton", "GloriousEggroll/proton-ge-custom",
                 r"GE-Proton\d+-\d+(-x86_64)?\.tar\.gz", r"GE-Proton\d"),
    "cachyos": Source("Proton-CachyOS", "CachyOS/proton-cachyos",
                      r"proton-cachyos-[\d.]+-\d+-slr-{cpu}\.tar\.xz", r"proton-cachyos"),
}


class ProtonError(Exception):
    """Il motivo, come chiave da tradurre: network, space, download, used, steam, busy, failed."""


_lock = threading.Lock()
_latest: dict = {}


@contextlib.contextmanager
def _alone():
    """Una modifica per volta: uno scaricamento dura minuti, chi arriva dopo non resta appeso."""
    if not _lock.acquire(blocking=False):
        raise ProtonError("busy")
    try:
        yield
    finally:
        _lock.release()


def _cpu() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as file:
            flags = next(line for line in file if line.startswith("flags")).split()
    except (OSError, StopIteration):
        return "x86_64"
    return "x86_64_v3" if V3_FLAGS <= set(flags) else "x86_64"


# ---------------------------------------------------------------- versioni installate
def _tools(steam: str) -> str:
    return os.path.join(steam, "compatibilitytools.d")


def _source_of(name: str) -> str:
    return next((key for key, source in SOURCES.items()
                 if re.match(source.tool, name, re.I)), "")


def _version(path: str) -> str:
    """Il file version contiene "data nome-della-versione"."""
    try:
        with open(os.path.join(path, "version"), encoding="utf-8") as file:
            return file.read(200).split()[-1]
    except (OSError, ValueError, IndexError):
        return ""


def _managed(path: str) -> bool:
    return not os.path.islink(path) and os.path.isfile(os.path.join(path, MARK))


def _order(version: str) -> list[int]:
    return [int(number) for number in re.findall(r"\d+", version)]


def installed(steam: str, libraries=()) -> list[dict]:
    try:
        games = launch_options.tool_games(steam)
    except (OSError, ValueError):
        games = {}
    found = {}
    for folder in (_tools(steam), *map(host.system_path, launch_options.SYSTEM_TOOLS)):
        for tool in launch_options.custom_tools(folder):
            found[tool.name] = {
                "name": tool.name, "label": tool.label, "source": _source_of(tool.name),
                "version": _version(tool.path), "managed": _managed(tool.path)}
    for name, label in launch_options.official_tools(libraries).items():
        found[name] = {"name": name, "label": label, "source": "valve", "version": "",
                       "managed": False}
    # Prima le piu' recenti di ogni famiglia; quelle di Valve in fondo.
    items = sorted(found.values(), key=lambda item: _order(item["version"] or item["label"]),
                   reverse=True)
    items.sort(key=lambda item: item["source"] == "valve")
    for item in items:
        item["used"] = len(games.get(item["name"], []))
        newer = next((other for other in items if other["source"] == item["source"]
                      and _order(other["version"]) > _order(item["version"])), None)
        item["newer"] = newer["name"] if newer and item["source"] in SOURCES else ""
    return items


# ---------------------------------------------------------------- ultime versioni
def _release(key: str) -> dict:
    source = SOURCES[key]
    response = requests.get(f"https://api.github.com/repos/{source.repository}/releases/latest",
                            timeout=(10, 30), headers=HEADERS)
    response.raise_for_status()
    release = response.json()
    pattern = source.asset.replace("{cpu}", _cpu())
    base = f"https://github.com/{source.repository}/releases/download/"
    for asset in release.get("assets", []):
        name, url = str(asset.get("name") or ""), str(asset.get("browser_download_url") or "")
        digest = str(asset.get("digest") or "").removeprefix("sha256:").lower()
        if (re.fullmatch(pattern, name) and url.startswith(base)
                and re.fullmatch(r"[0-9a-f]{64}", digest)):
            return {"source": key, "label": source.label, "version": str(release["tag_name"]),
                    "url": url, "digest": digest, "size": int(asset.get("size") or 0)}
    raise ValueError(f"nessun archivio adatto per {source.label}")


def latest(refresh: bool = False) -> list[dict]:
    """L'ultima versione stabile di ogni famiglia; quelle che non rispondono si saltano."""
    for key in SOURCES:
        when, _release_found = _latest.get(key, (0, None))
        if not refresh and time.monotonic() - when < LATEST_SECONDS and when:
            continue
        try:
            _latest[key] = (time.monotonic(), _release(key))
        except (requests.RequestException, ValueError, KeyError, TypeError):
            continue
    return [_latest[key][1] for key in SOURCES if key in _latest]


# ---------------------------------------------------------------- installazione
def _download(release: dict, output) -> None:
    digest, received = hashlib.sha256(), 0
    with requests.get(release["url"], stream=True, timeout=(15, 60),
                      headers={"User-Agent": HEADERS["User-Agent"]}) as response:
        response.raise_for_status()
        if not response.url.startswith("https://"):
            raise ValueError("indirizzo non sicuro")
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            received += len(chunk)
            if received > MAX_ARCHIVE:
                raise ValueError("archivio troppo grande")
            digest.update(chunk)
            output.write(chunk)
            download_progress.report("downloading", received, release["size"])
    if digest.hexdigest() != release["digest"]:
        raise ValueError("l'impronta non corrisponde")


def _extract(archive, folder: str) -> str:
    """Apre l'archivio e ritorna la sua unica cartella. Il filtro rifiuta i percorsi esterni."""
    total = 0
    with tarfile.open(fileobj=archive, mode="r|*") as content:
        for member in content:
            total += member.size
            if total > MAX_CONTENT:
                raise ValueError("contenuto troppo grande")
            content.extract(member, folder, filter="data")
    names = os.listdir(folder)
    if len(names) != 1 or not re.fullmatch(r"\w[\w.+ -]*", names[0]):
        raise ValueError("archivio non riconosciuto")
    path = os.path.join(folder, names[0])
    if not (os.path.isfile(os.path.join(path, "proton")) and launch_options.custom_tools(folder)):
        raise ValueError("l'archivio non contiene Proton")
    return path


def _clean(tools: str) -> None:
    """Resti di un'installazione interrotta, per esempio dallo spegnimento."""
    for name in os.listdir(tools):
        if name.startswith(STAGING):
            shutil.rmtree(os.path.join(tools, name), ignore_errors=True)


def install(steam: str, key: str) -> str:
    """Scarica l'ultima versione di una famiglia. Ritorna il suo nome interno."""
    if not steam or not os.path.isdir(steam):
        raise ProtonError("steam")
    release = next((item for item in latest() if item["source"] == key), None)
    if release is None:
        raise ProtonError("network")
    tools = _tools(steam)
    with _alone():
        for item in installed(steam):
            if item["version"] == release["version"]:
                return item["name"]
        try:
            os.makedirs(tools, exist_ok=True)
            _clean(tools)
            if shutil.disk_usage(tools).free < release["size"] * (GROWTH + 1):
                raise ProtonError("space")
            # Due livelli sotto compatibilitytools.d: finche' non e' pronta Steam non la vede.
            with tempfile.TemporaryDirectory(prefix=STAGING, dir=tools) as staging:
                with tempfile.TemporaryFile(dir=staging) as archive:
                    _download(release, archive)
                    archive.seek(0)
                    download_progress.report("installing")
                    content = os.path.join(staging, "content")
                    os.mkdir(content)
                    path = _extract(archive, content)
                with open(os.path.join(path, MARK), "w", encoding="utf-8") as file:
                    json.dump({"source": key, "version": release["version"]}, file)
                name = launch_options.custom_tools(content)[0].name
                target = os.path.join(tools, os.path.basename(path))
                if os.path.lexists(target):
                    raise ValueError("esiste gia' una cartella con questo nome")
                os.rename(path, target)
        except requests.RequestException as exc:
            raise ProtonError("download") from exc
        except (OSError, ValueError, EOFError, tarfile.TarError) as exc:
            raise ProtonError("failed") from exc
    return name


def remove(steam: str, name: str) -> None:
    """Toglie una versione installata da FEYORA che nessun gioco usa."""
    with _alone():
        path = next((tool.path for tool in launch_options.custom_tools(_tools(steam))
                     if tool.name == name), "")
        if not path or not _managed(path):
            raise ProtonError("failed")
        try:
            if launch_options.tool_games(steam).get(name):
                raise ProtonError("used")
            # Prima si nasconde a Steam: una cancellazione a meta' non resta fra le versioni.
            with tempfile.TemporaryDirectory(prefix=STAGING, dir=_tools(steam)) as staging:
                os.rename(path, os.path.join(staging, "old"))
        except (OSError, ValueError) as exc:
            raise ProtonError("failed") from exc


def state(steam: str, libraries=()) -> dict:
    return {"steam": bool(steam),
            "steam_open": bool(steam) and launch_options.client_running("steam"),
            "installed": installed(steam, libraries) if steam else []}


def move(steam: str, old: str, close: bool = False) -> dict:
    """I giochi di old passano alla versione piu' recente della stessa famiglia."""
    items = installed(steam)
    item = next((entry for entry in items if entry["name"] == old), None)
    if not item or not item["newer"]:
        raise ProtonError("failed")
    target = next(entry for entry in items if entry["name"] == item["newer"])
    return {"moved": launch_options.move_games(steam, old, target["name"], close),
            "label": target["label"]}
