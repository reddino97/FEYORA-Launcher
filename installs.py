"""Installazione dei giochi dalla libreria di FEYORA, aggiornamenti e avanzamento dei download (Linux).

Steam: si scrive il manifesto del gioco nella libreria del disco scelto e si riavvia il client
nascosto, che all'avvio legge i manifesti e scarica cio' che manca. Epic e Nexus non hanno un modo
pubblico di installare senza la loro finestra: qui se ne segue soltanto l'avanzamento, leggendo i
file che tengono sul disco. Compare quindi anche cio' che e' stato avviato dai client.
"""
from __future__ import annotations

import glob
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time

import epic_local
import host
import launch_options
import nexus_core
import scanner
import steam_appinfo
import steam_local
import xbox_library

FILESYSTEMS = {"ext4", "btrfs", "xfs", "f2fs"}      # quelli su cui Proton funziona bene
SYSTEM_MOUNTS = re.compile(r"/(boot|efi|usr|var|etc|opt|root|srv|tmp|snap|nix|proc|sys|dev)(/|$)")
SMALL_DISK = 16 * 1024 ** 3
STEAM_ART = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/"
MANIFEST_KEYS = {"appid", "Universe", "name", "StateFlags", "installdir"}
NEEDS_UPDATE, INSTALLED, PAUSED, STARTED = 2, 4, 512, 1024      # bit di StateFlags
NO_SPACE = 12                           # UpdateResult
HARMLESS_RESULTS = {0, 2, 3, 4, 16, 20}     # nessuno, in pausa, annullato, sospeso, gioco aperto, occupato
GATHER = 4                  # secondi in cui altre richieste si uniscono: Steam si riavvia una volta sola
SETTLE = 25                 # appena avviato, Steam non si chiude bene
STILL = 45                  # senza progressi per tanto cosi', e' in coda
IGNORED = 180               # Steam e' aperto ma non ha toccato il nostro manifesto


class InstallError(Exception):
    """Il motivo, come chiave da tradurre: playing, space, installed, failed, closed_only."""


# ---------------------------------------------------------------- dischi
def _mounts() -> list[dict]:
    try:
        answer = host.run(["findmnt", "-J", "-b", "--real", "-l", "-o",
                           "TARGET,SOURCE,FSTYPE,OPTIONS,LABEL,SIZE"],
                          capture_output=True, text=True, timeout=5, check=False)
        found = json.loads(answer.stdout)["filesystems"]
    except (OSError, ValueError, LookupError, TypeError, subprocess.TimeoutExpired):
        return []
    # I sottovolumi btrfs sono lo stesso disco: "/dev/nvme0n1p2[/@home]".
    return [{**mount, "device": str(mount.get("source")).partition("[")[0]} for mount in found]


def _device(path: str, mounts: list[dict]) -> str:
    path = os.path.realpath(path)
    inside = [mount for mount in mounts
              if os.path.commonpath((path, mount["target"])) == mount["target"]]
    if inside:
        return max(inside, key=lambda mount: len(mount["target"]))["device"]
    return str(os.stat(path).st_dev)


def places(size: int = 0) -> list[dict]:
    """I dischi su cui Steam puo' installare, dal piu' adatto: uno per disco, non per libreria."""
    steam, libraries = scanner.get_steam_libraries()
    if not steam:
        return []
    mounts, found = _mounts(), {}
    main = os.path.abspath(steam)
    roots = {main: None, **dict.fromkeys(sorted(map(os.path.dirname, libraries)))}
    for root in roots:
        try:
            device = _device(root, mounts)
            if device not in found and os.access(os.path.join(root, "steamapps"), os.W_OK):
                found[device] = (root, root == main, shutil.disk_usage(root))
        except (OSError, ValueError):
            continue
    for mount in mounts:
        target = mount["target"]
        if (mount["device"] in found or mount.get("fstype") not in FILESYSTEMS or target == "/"
                or SYSTEM_MOUNTS.match(target) or int(mount.get("size") or 0) < SMALL_DISK
                or "ro" in str(mount.get("options")).split(",") or not os.access(target, os.W_OK)):
            continue
        try:
            found[mount["device"]] = (os.path.join(target, "SteamLibrary"), False,
                                      shutil.disk_usage(target))
        except OSError:
            continue
    labels = {mount["device"]: mount.get("label") or os.path.basename(mount["target"])
              for mount in reversed(mounts)}
    result = [{"id": root, "main": is_main, "label": "" if is_main else labels.get(device) or root,
               "free": usage.free, "total": usage.total, "enough": usage.free > size}
              for device, (root, is_main, usage) in found.items()]
    return sorted(result, key=lambda place: (not place["enough"], -place["free"]))


# ---------------------------------------------------------------- Steam
def _manifest_path(root: str, appid: str) -> str:
    return os.path.join(root, "steamapps", f"appmanifest_{appid}.acf")


def _find_manifest(appid: str) -> str | None:
    paths = (_manifest_path(os.path.dirname(library), appid)
             for library in scanner.get_steam_libraries()[1])
    return next(filter(os.path.exists, paths), None)


def _folder_name(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f\u2122\xae\xa9]', "", text).strip(" .")


def _write_manifest(root: str, appid: str, name: str, folder: str) -> None:
    text = launch_options._render("AppState", {
        "appid": appid, "Universe": "1", "name": name, "StateFlags": "1026",
        "installdir": _folder_name(folder) or _folder_name(name) or appid}, 0) + "\n"
    path = _manifest_path(root, appid)
    try:
        with open(path, "x", encoding="utf-8") as file:     # uno che c'e' gia' non si tocca
            file.write(text)
    except FileExistsError:
        pass
    except OSError:
        if os.path.exists(path):
            os.unlink(path)
        raise


def _add_library(steam: str, root: str) -> None:
    """Aggiunge il disco a quelli di Steam, che deve essere chiuso."""
    os.makedirs(os.path.join(root, "steamapps"), exist_ok=True)
    changed = False
    for folder in ("config", "steamapps"):
        path = os.path.join(steam, folder, "libraryfolders.vdf")
        if not os.path.isfile(path):
            continue
        text = launch_options._load(path)
        numbers = []
        for entry in launch_options._entries(text, next(launch_options._entries(text, 0)).body):
            if entry.key.isdigit() and entry.value is None:
                numbers.append(int(entry.key))
                if launch_options.vdf_get(text, ("libraryfolders", entry.key, "path")) == root:
                    break
        else:
            number = str(max(numbers, default=-1) + 1)
            launch_options._store(path, launch_options.vdf_set(
                text, ("libraryfolders", number), {"path": root, "label": "", "apps": {}}))
        changed = True
    if not changed:
        raise ValueError("libraryfolders.vdf mancante")


def before_hidden_start() -> None:
    """Il server lo sostituisce: avvisa l'overlay di tenere dietro le finestre del client."""


def start_steam() -> None:
    program = scanner._detect_steam_exe()
    if not program:
        raise InstallError("failed")
    before_hidden_start()
    host.popen([program, "-silent"], close_fds=True, stdin=subprocess.DEVNULL,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_lock = threading.Lock()
_requests: dict[str, dict] = {}     # {appid: richiesta} finche' il manifesto non e' scritto
_worker: threading.Thread | None = None
_steam_started = 0.0


def request(appid: str, name: str, place: str | None = None) -> dict | None:
    """Mette in coda un gioco Steam. Se i dischi sono piu' d'uno e non e' scelto, ritorna la scelta
    da fare: {"size", "places"}."""
    global _worker
    appid = str(appid)
    steam = scanner.get_steam_libraries()[0]
    if not steam:
        raise InstallError("failed")
    if _find_manifest(appid):
        raise InstallError("installed")
    known = steam_appinfo.details(steam, [appid]).get(appid) or {}
    size = known.get("size", 0)
    disks = places(size)
    if place is None:
        if len(disks) > 1:
            return {"size": size, "places": disks}
        chosen = disks[0] if disks else None
    else:
        chosen = next((disk for disk in disks if disk["id"] == place), None)
    if chosen is None:
        raise InstallError("failed")
    if not chosen["enough"]:
        raise InstallError("space")
    if launch_options.steam_playing():
        raise InstallError("playing")
    with _lock:
        _requests[appid] = {"name": name, "folder": known.get("folder", ""), "root": chosen["id"],
                            "size": known.get("download", 0), "at": time.monotonic(), "error": ""}
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="feyora-installs", daemon=True)
            _worker.start()
    return None


def _work() -> None:
    global _worker
    while True:
        with _lock:
            waiting = {appid: item for appid, item in _requests.items() if not item["error"]}
            if not waiting:
                _worker = None
                return
        quiet = time.monotonic() - max(item["at"] for item in waiting.values())
        if quiet < GATHER:
            time.sleep(GATHER - quiet)
            continue
        reason = ""
        try:
            _install(waiting)
        except (launch_options.OptionsError, InstallError) as exc:
            if str(exc) == "playing":       # partito nel frattempo: si aspetta che finisca
                time.sleep(10)
                continue
            reason = str(exc)
            logging.warning("Installazione da Steam non avviata: %s", reason)
        except (OSError, ValueError, StopIteration):
            logging.exception("Installazione da Steam non avviata")
            reason = "failed"
        with _lock:
            for appid, item in waiting.items():
                if reason:
                    item["error"] = reason
                elif _requests.get(appid) is item:
                    del _requests[appid]


def _install(waiting: dict[str, dict]) -> None:
    global _steam_started
    if _steam_started and launch_options.client_running("steam"):
        time.sleep(max(0, _steam_started + SETTLE - time.monotonic()))
    launch_options.need_closed("steam", True)
    try:
        steam, libraries = scanner.get_steam_libraries()
        known = {os.path.realpath(os.path.dirname(library)) for library in libraries}
        for root in {item["root"] for item in waiting.values()}:
            if os.path.realpath(root) not in known:
                _add_library(steam, root)
        for appid, item in waiting.items():
            _write_manifest(item["root"], appid, item["name"], item["folder"])
            logging.info("Installazione affidata a Steam: appid=%s disco=%s", appid, item["root"])
    finally:                # anche se qualcosa e' andato storto, Steam torna com'era
        start_steam()
        _steam_started = time.monotonic()


_checked = False


def check_updates(overlay: bool) -> list[str]:
    """Una volta per accensione apre nascosti i client dei giochi installati: sono loro a cercare
    e scaricare gli aggiornamenti. Epic non promette di restare nascosto, quindi serve l'overlay
    che lo tenga dietro."""
    global _checked, _steam_started
    if _checked:
        return []
    _checked = True
    opened = []
    signed_in = glob.glob(os.path.join(glob.escape(scanner.get_steam_libraries()[0] or "/nessuno"),
                                       "userdata", "*", "config", "localconfig.vdf"))
    if (signed_in and scanner._detect_steam_exe() and scanner.scan_steam_games()
            and not launch_options.client_running("steam")):
        start_steam()
        _steam_started = time.monotonic()
        opened.append("steam")
    program = scanner._detect_epic_exe()
    if (overlay and program and scanner.scan_epic_games()
            and not launch_options.client_running("epic")):
        before_hidden_start()
        host.popen([program, "--autostart"], close_fds=True, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        opened.append("epic")
    if nexus_core.available() and scanner.scan_nexus_games():
        threading.Thread(target=_xbox_updates, name="feyora-xbox-updates", daemon=True).start()
        opened.append("xbox")
    return opened


def _xbox_updates() -> None:
    try:
        nexus_core.find_updates()
    except nexus_core.CoreError as exc:     # senza accesso o con Nexus occupato si riprova domani
        logging.info("Aggiornamenti Xbox non controllati: %s", exc)


def forget(appid: str) -> None:
    """Lascia perdere una richiesta non riuscita e toglie il manifesto che Steam ha ignorato."""
    with _lock:
        _requests.pop(str(appid), None)
    path = _find_manifest(str(appid))
    if path and _ours(_values(path)):
        os.unlink(path)


def _values(path: str) -> dict[str, str]:
    try:
        text = launch_options._load(path)
        root = next(launch_options._entries(text, 0))
        return {entry.key: entry.value for entry in launch_options._entries(text, root.body)
                if entry.value is not None}
    except (OSError, ValueError, StopIteration):
        return {}


def _ours(values: dict[str, str]) -> bool:
    """Il manifesto scritto da FEYORA, che Steam non ha ancora riscritto."""
    return set(values) == MANIFEST_KEYS


# ---------------------------------------------------------------- avanzamento
class _Track:
    def __init__(self):
        self.best = None            # non torna indietro quando Steam sposta i file a posto
        self.moved = None           # quando si e' visto l'ultimo progresso
        self.disk = None
        self.total = None
        self.next_walk = 0.0
        self.ignored_since = None

    def used(self, folder: str) -> int:
        """Spazio occupato davvero da una cartella che cresce; si riconta con parsimonia."""
        now = time.monotonic()
        if now >= self.next_walk:
            disk = _disk_used(folder)
            if self.disk is not None and disk > self.disk:
                self.moved = now
            self.disk = disk
            self.next_walk = now + max(2, 20 * (time.monotonic() - now))
        return self.disk

    def expect(self, total: int) -> None:
        """Steam lavora a fasi, ognuna col suo totale: una nuova riparte da capo."""
        if self.total not in (None, total):
            self.best = None
        self.total = total

    def advance(self, fraction: float) -> float:
        fraction = min(fraction, .99)       # il cento per cento lo dice il client
        if self.best is None or fraction > self.best:
            if self.best is not None:
                self.moved = time.monotonic()
            self.best = fraction
        return self.best

    def still(self) -> bool:
        return self.moved is None or time.monotonic() - self.moved > STILL


_tracks: dict[str, _Track] = {}
_running: dict[str, tuple[float, bool]] = {}


def _disk_used(folder: str) -> int:
    total, folders = 0, [folder]
    while folders:
        try:
            with os.scandir(folders.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        folders.append(entry.path)
                    else:
                        total += entry.stat(follow_symlinks=False).st_blocks * 512
        except OSError:
            continue
    return total


def _client_open(store: str) -> bool:
    when, answer = _running.get(store, (0, False))
    if not when or time.monotonic() - when > 4:
        try:
            answer = launch_options.client_running(store)
        except launch_options.OptionsError:
            answer = True
        _running[store] = time.monotonic(), answer
    return answer


def _number(values: dict, key: str) -> int:
    text = str(values.get(key) or "0")
    return int(text) if text.isdigit() else 0


def _item(store, key, appid, name, cover, background, status, fraction=None, total=0, reason="",
          update=False):
    return {"update": update, "id": f"{store}_{key}", "store": store, "appid": appid, "name": name, "cover": cover,
            "background": background, "status": status, "reason": reason, "size": total,
            "fraction": None if fraction is None else round(fraction, 4)}


def _steam_item(appid, name, *state, **more):
    art = steam_local.details([appid], download=False).get(appid) or {}
    return _item("steam", appid, appid, name,
                 art.get("cover") or f"{STEAM_ART}{appid}/library_600x900.jpg",
                 art.get("background") or f"{STEAM_ART}{appid}/library_hero.jpg", *state, **more)


def _steam_status(values: dict, track: _Track) -> tuple[str, str]:
    result = _number(values, "UpdateResult")
    starting = _steam_started and time.monotonic() - _steam_started < SETTLE
    if not starting and not _client_open("steam"):
        track.ignored_since = None
        return "paused", "closed"
    if _ours(values):
        track.ignored_since = track.ignored_since or time.monotonic()
        ignored = time.monotonic() - track.ignored_since > IGNORED
        return ("error", "ignored") if ignored else ("starting", "")
    if _number(values, "StateFlags") & PAUSED:
        return "paused", ""
    if not track.still():
        return "downloading", ""
    if result not in HARMLESS_RESULTS:
        return "error", "space" if result == NO_SPACE else "store"
    return "queued", ""


def _steam_downloads() -> list[dict]:
    steam, libraries = scanner.get_steam_libraries()
    found, seen = [], set()
    for library in libraries:
        for path in glob.glob(os.path.join(glob.escape(library), "appmanifest_*.acf")):
            values = _values(path)
            appid, name = str(values.get("appid") or ""), str(values.get("name") or "").strip()
            flags = _number(values, "StateFlags")
            if (not appid.isdigit() or not name or appid in seen or not flags
                    or flags & INSTALLED and not flags & (NEEDS_UPDATE | STARTED)
                    or appid in scanner.STEAM_IGNORED or name.startswith(scanner.STEAM_TOOLS)):
                continue
            seen.add(appid)
            if flags & INSTALLED and not flags & STARTED:       # Steam puo' rimandarlo di ore
                found.append(_steam_item(appid, name, "available", update=True))
                continue
            update = bool(flags & INSTALLED or _number(values, "SizeOnDisk"))
            track = _tracks.setdefault(f"steam_{appid}", _Track())
            known = steam_appinfo.details(steam, [appid]).get(appid) or {}
            stage, download = _number(values, "BytesToStage"), _number(values, "BytesToDownload")
            if not update:      # le prime fasi sono piccole: conta il gioco intero
                stage = max(stage, known.get("size", 0))
                download = max(download, known.get("download", 0))
            track.expect(stage)
            staged = max(track.used(os.path.join(library, "downloading", appid)),
                         _number(values, "BytesStaged"))
            fraction = track.advance(max(staged / stage if stage else 0,
                                         _number(values, "BytesDownloaded") / download if download else 0))
            status, reason = _steam_status(values, track)
            found.append(_steam_item(appid, name, status, fraction, download, reason=reason,
                                     update=update))
    with _lock:
        requests = dict(_requests)
    for appid, item in requests.items():
        if appid not in seen:
            found.append(_steam_item(appid, item["name"], "error" if item["error"] else "starting",
                                     0, item["size"], reason=item["error"]))
    return found


_epic_names: dict[str, dict] = {}


def _epic_downloads() -> list[dict]:
    path = scanner._epic_v2_installations_file()
    if not path:
        return []
    latest = {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as file:
            for line in file:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("installationId"):
                    latest[entry["installationId"]] = entry
    except OSError:
        return []
    folder, found, sizes = os.path.dirname(path), [], None
    for entry in latest.values():
        parts = [entry.get(key) for key in ("namespace", "itemId", "artifactId")]
        target = entry.get("dir")
        if (entry.get("complete") is not False or not entry.get("pendingVersion") or not all(parts)
                or not isinstance(target, str) or not os.path.isdir(target)):
            continue
        key = ":".join(parts)
        if key not in _epic_names:
            _epic_names[key] = epic_local.details(folder)(*parts)
        known = _epic_names[key]
        if sizes is None:
            sizes = epic_sizes(folder)
        total = sizes.get(key, {})
        track = _tracks.setdefault(f"epic_{key}", _Track())
        used, size = track.used(target), total.get("size", 0)
        fraction = track.advance(used / size) if size else None
        status = ("paused" if not _client_open("epic") else "queued" if track.still()
                  else "downloading")
        found.append(_item("epic", key, parts[2],
                           known.get("name") or os.path.basename(os.path.normpath(target)),
                           known.get("poster_url") or known.get("banner_url"), known.get("banner_url"),
                           status, fraction, total.get("download", 0),
                           reason="closed" if status == "paused" else "",
                           update=bool(entry.get("version"))))
    return found


def epic_sizes(folder: str) -> dict[str, dict]:
    """{"spazio:oggetto:app": {size, download}} dei giochi di cui il client ha gia' chiesto il peso."""
    path = os.path.join(folder or "", "cache", "prod", "whole-build-size-cache.json")
    entries = epic_local._read(path, {}).get("entries")

    def number(value):
        return int(value) if isinstance(value, (int, float)) and value > 0 else 0
    return {key: {"size": number(entry.get("installSize")), "download": number(entry.get("downloadSize"))}
            for key, entry in (entries.items() if isinstance(entries, dict) else ())
            if isinstance(entry, dict)}


def _nexus_downloads() -> list[dict]:
    rows = nexus_core.downloads()
    return _nexus_window_downloads() if rows is None else [
        item for item in map(_nexus_item, rows) if item]


_PHASES = {"initializing", "metadata"}


def _nexus_item(row: dict) -> dict | None:
    """Un download che FEYORA comanda attraverso il Core di Nexus."""
    product = str(row.get("productId") or "")
    if not re.fullmatch(r"[A-Z0-9]{12}", product):
        return None
    known = xbox_library.known(row.get("baseProductId") or product) or xbox_library.known(product)
    status, reason, progress = row.get("status"), "", row.get("progress")
    if status == "running":
        status = "starting" if row.get("phase") in _PHASES else "downloading"
    elif status == "paused" and row.get("held"):
        reason = "held"
    elif status == "failed":
        status, reason = "error", "xbox"
    # Il gioco installato avra' lo stesso id: la tessera diventa lui senza spostarsi.
    item = _item("xbox", product, row.get("gameId") or product, known.get("name") or str(row.get("title") or product),
                 known.get("cover"), known.get("background"), status,
                 None if progress is None else progress / 100, row.get("totalBytes") or 0, reason=reason,
                 update=row.get("kind") == "update")
    return {**item, "id": f"nexus_{row.get('gameId') or row.get('id')}", "control": True,
            "can_pause": bool(row.get("canPause"))}


def _nexus_window_downloads() -> list[dict]:
    """Cio' che l'utente ha avviato dalla finestra di Nexus: se ne vede solo la presenza."""
    profile = scanner._nexus_profile_dir()
    waiting = scanner._read_nexus_json(profile / ".nexus-waiting-installs-v1.json") if profile else None
    found = []
    jobs = (waiting or {}).get("jobs")
    for job in jobs if isinstance(jobs, list) else ():
        product = job.get("productId") if isinstance(job, dict) else None
        if not isinstance(product, str) or not re.fullmatch(r"[A-Z0-9]{12}", product):
            continue
        known = xbox_library.known(product)
        closed = not _client_open("nexus")
        found.append(_item("xbox", product, product, known.get("name") or str(job.get("title") or product),
                           known.get("cover"), known.get("background"),
                           "paused" if closed else "downloading", reason="closed" if closed else ""))
    return found


def downloads() -> list[dict]:
    """Cio' che i client stanno scaricando adesso, da chiunque sia stato avviato."""
    found = []
    for read in (_steam_downloads, _epic_downloads, _nexus_downloads):
        try:
            found += read()
        except Exception:
            logging.exception("Download in corso non leggibili (%s)", read.__name__)
    for key in _tracks.keys() - {item["id"] for item in found}:
        del _tracks[key]
    return found
