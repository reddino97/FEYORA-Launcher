"""OptiScaler e NoExcuse-FG per i giochi Steam da giocare da soli.

Entrambi inseriscono una libreria nel gioco: un anti-cheat la scambierebbe per un trucco.
Si possono quindi accendere solo se Steam presenta il gioco come esclusivamente per
giocatore singolo e nella sua cartella non c'e' nessun anti-cheat; nel dubbio restano spenti.

OptiScaler lo scarica e lo inserisce Proton: qui si imposta soltanto la variabile che lo
chiede, con una correzione locale di protonfixes valida per quel gioco. NoExcuse sostituisce
la libreria di AMD nella cartella del gioco: FEYORA non lo contiene, lo scarica dal suo autore.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import threading
import time
import urllib.request
import zipfile
from typing import NamedTuple

import host
from gamescope_media import OverlayError

NAMES = ("optiscaler", "noexcuse")
MENU_KEYS = {"optiscaler": 0xFF63, "noexcuse": 0xFF50}      # Ins e Home

STORE = "https://store.steampowered.com/api/appdetails?appids={}&filters=categories"
SINGLE_PLAYER = 2
# Multigiocatore, cooperativa, schermo condiviso, PvP, MMO, Valve Anti-Cheat e simili.
SHARED = {1, 8, 9, 20, 24, 27, 36, 37, 38, 39, 47, 48, 49}
ANTI_CHEAT = re.compile(
    r"anti[-_ ]?cheat|battleye|^be(client|service)|^vg[ck]\.|gameguard|npgamemon|nprotect|"
    r"xigncode|xhunter|punkbuster|^pb(svc|cl|sv)\b|equ8|mhyprot|faceit|ricochet|"
    r"start_protected_game|^ace-(base|core)|^eaac", re.I)
RETRY_SECONDS = 60      # senza risposta da Steam si riprova, ma non di continuo

GENERATOR = "amd_fidelityfx_framegeneration_dx12.dll"       # FSR 3.1 o successivo
CORE, OPTIONS = "fsr402_core.dll", "rdna3_mlfg.ini"
NOEXCUSE_VERSION = "1.7.2"
NOEXCUSE_URL = ("https://github.com/versodv/NoExcuse-FG/releases/download/"
                f"v{NOEXCUSE_VERSION}/noexcuse-fg-v{NOEXCUSE_VERSION}-release.zip")
NOEXCUSE_SHA256 = "0cbe0d2c2ba5c057faec8256708d4bb972aa721d8de278c35a941b5e86dbc6e9"
NOEXCUSE_SIZE = 9908179
NOEXCUSE_DLL_SHA256 = "27bcbbceed19492171aa35009cced36dbecf21c9f3bfb9fc8eac01d2610ba420"
CORE_URL = ("https://raw.githubusercontent.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/v2.4.0/"
            f"Kits/FidelityFX/signedbin/{GENERATOR}")
CORE_SHA256 = "e6843252f58b0341a0d80f6a20bc0d840643ee95bc48c22cac08745344577bb6"
MAX_BYTES = 64 * 1024 * 1024
RDNA3, RDNA4 = 11, 12       # versione del motore grafico scritta dal driver amdgpu

MARK = "# FEYORA:"
FIX = '''# Creato da FEYORA. Si toglie dalla sezione Scaling del suo overlay.
{mark} {names}
import importlib
import os

ENVIRONMENT = {environment!r}

try:    # questo file prende il posto della correzione inclusa in Proton, che va eseguita da qui
    included = importlib.import_module("protonfixes.gamefixes-steam.{app}")
except ImportError:
    included = None


def _included(stage, game_id):
    if hasattr(included, stage + "_with_id"):
        getattr(included, stage + "_with_id")(game_id)
    elif hasattr(included, stage):
        getattr(included, stage)()


def early(game_id="{app}"):
    for name, value in ENVIRONMENT.items():
        os.environ.setdefault(name, value)
    _included("early", game_id)


def main(game_id="{app}"):
    _included("main", game_id)


early_with_id, main_with_id = early, main
'''


class Launch(NamedTuple):
    app: str = ""       # numero Steam
    proton: str = ""    # il suo script
    folder: str = ""    # cartella del gioco


def read_launch(command) -> Launch:
    """Dal comando con cui Steam ha avviato il gioco."""
    app = next((found[1] for item in command if (found := re.fullmatch(r"AppId=(\d+)", item))), "")
    index = next((number for number, item in enumerate(command)
                  if os.path.basename(item) == "proton"), None)
    if index is None:
        return Launch(app)
    folder = next((found[0] for item in command[index + 1:]
                   if (found := re.match(r"/.*?/steamapps/common/[^/]+(?=/)", item, re.I))), "")
    return Launch(app, command[index], folder)


def _download(address: str) -> bytes:
    request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("file troppo grande")
    return data


def _verified(address: str, expected: str) -> bytes:
    try:
        data = _download(address)
    except (OSError, ValueError) as exc:
        raise OverlayError("mods_download") from exc
    if hashlib.sha256(data).hexdigest() != expected:
        logging.warning("Impronta diversa da quella attesa: %s", address)
        raise OverlayError("mods_changed")
    return data


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _write(path: str, data: bytes) -> None:
    """O tutto o niente: un file scritto a meta' impedirebbe al gioco di partire."""
    temporary = f"{path}.feyora"
    try:
        with open(temporary, "wb") as file:
            file.write(data)
        os.replace(temporary, path)
    finally:
        _remove(temporary)


def _copy(source: str, target: str) -> None:
    with open(source, "rb") as file:
        _write(target, file.read())


def _is_noexcuse(path: str) -> bool:
    try:
        if os.path.getsize(path) != NOEXCUSE_SIZE:
            return False
        with open(path, "rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == NOEXCUSE_DLL_SHA256
    except OSError:
        return False


class GameMods:
    def __init__(self, folder: str, generation: int = 0, home: str = "~"):
        """folder = dove tenere i file scaricati; generation = RDNA3, RDNA4 o altro."""
        self.on_ready = lambda: None
        self._folder, self._generation = folder, generation
        self._fixes = os.path.join(os.path.expanduser(home), ".config", "protonfixes", "localfixes")
        self._states: dict[Launch, dict | None] = {}
        self._retry_at: dict[Launch, float] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ lettura
    def state(self, command) -> dict | None:
        """Per ogni mod se e' accesa ("on") e perche' non si puo' accendere ("reason").

        None finche' il controllo, che va fatto a parte perche' lento, non e' finito.
        """
        launch = read_launch(command)
        if not launch.app:
            return self._blocked(launch, "mods_steam")
        again = self._retry_at.get(launch)
        if launch not in self._states or again is not None and time.monotonic() >= again:
            self._retry_at.pop(launch, None)
            self._states.setdefault(launch, None)
            threading.Thread(target=self._look, args=(launch,), daemon=True,
                             name="FeyoraMod").start()
        return self._states[launch]

    def _look(self, launch: Launch) -> None:
        with self._lock:
            state = self._read(launch)
            if state["reason"] == "mods_unknown":
                self._retry_at[launch] = time.monotonic() + RETRY_SECONDS
            self._states[launch] = state
        self.on_ready()

    def _read(self, launch: Launch) -> dict:
        reason, generators = self._examine(launch)
        return self._blocked(launch, reason, generators)

    def _blocked(self, launch: Launch, reason: str, generators=()) -> dict:
        names = self._fix_names(launch.app)
        foreign = "mods_own_fix" if names is None else ""
        noexcuse = reason or ("mods_gpu" if self._generation not in (RDNA3, RDNA4) else
                              "mods_no_fsr" if not generators else
                              foreign if self._generation == RDNA3 else "")
        return {"launch": launch, "reason": reason, "generators": tuple(generators),
                "optiscaler": {"on": "optiscaler" in (names or ()), "reason": reason or foreign},
                "noexcuse": {"on": any(map(_is_noexcuse, generators)), "reason": noexcuse}}

    def _examine(self, launch: Launch) -> tuple[str, list[str]]:
        """(motivo del blocco o vuoto, librerie di AMD trovate nel gioco)."""
        if not launch.proton:
            return "mods_native", []
        if not launch.folder:
            return "mods_steam", []
        try:
            cheat, generators = self._scan(launch.folder)
        except OSError:
            return "mods_unknown", []
        reason = "mods_anticheat" if cheat else self._online(launch.app)
        return reason or ("" if self._capable(launch.proton) else "mods_proton"), generators

    @staticmethod
    def _scan(folder: str) -> tuple[bool, list[str]]:
        def stop(error):
            raise error     # una cartella illeggibile potrebbe nascondere l'anti-cheat
        cheat, generators = False, []
        for root, folders, files in os.walk(folder, onerror=stop):
            cheat = cheat or any(map(ANTI_CHEAT.search, (*folders, *files)))
            generators += [os.path.join(root, name) for name in files if name.lower() == GENERATOR]
        return cheat, sorted(generators)

    @staticmethod
    def _online(app: str) -> str:
        """Vuoto se Steam presenta il gioco come solo per giocatore singolo."""
        try:
            answer = json.loads(_download(STORE.format(app)))[app]
            kinds = {int(item["id"]) for item in answer["data"]["categories"]}
        except (OSError, ValueError, KeyError, TypeError):
            return "mods_unknown"
        if kinds & SHARED:
            return "mods_online"
        return "" if SINGLE_PLAYER in kinds else "mods_unknown"

    @staticmethod
    def _capable(proton: str) -> bool:
        """Vero per i Proton che sanno inserire OptiScaler, come Proton-CachyOS e GE-Proton."""
        path = host.system_path(proton) if proton.startswith("/usr/") else proton
        try:
            with open(path, encoding="utf-8", errors="replace") as file:
                return ("PROTON_USE_OPTISCALER" in file.read()
                        and os.path.isdir(os.path.join(os.path.dirname(path), "protonfixes")))
        except OSError:
            return False

    # ------------------------------------------------------------ correzione di protonfixes
    def _fix_path(self, app: str) -> str:
        return os.path.join(self._fixes, f"{app}.py")

    def _fix_names(self, app: str) -> list[str] | None:
        """Le mod nel file di FEYORA; None se il file e' di qualcun altro."""
        try:
            with open(self._fix_path(app), encoding="utf-8", errors="replace") as file:
                found = re.search(rf"^{MARK}(.*)$", file.read(), re.M)
        except OSError:
            return []
        return found[1].split() if found else None

    def _write_fix(self, app: str, name: str) -> None:
        """name = la mod accesa, vuoto per togliere il file."""
        if self._fix_names(app) is None:
            return      # e' dell'utente
        environment = {"optiscaler": {"PROTON_USE_OPTISCALER": "1"},
                       "noexcuse": {"DXIL_SPIRV_CONFIG": "wmma_rdna3_workaround"}
                       if self._generation == RDNA3 else {}}.get(name)
        if not environment:
            _remove(self._fix_path(app))
            return
        os.makedirs(self._fixes, exist_ok=True)
        _write(self._fix_path(app), FIX.format(
            mark=MARK, names=name, app=app, environment=environment).encode())

    # ------------------------------------------------------------ accensione
    def switch(self, state: dict, name: str) -> bool:
        """Accende o spegne una mod; vale dal prossimo avvio del gioco. Vero se ora e' accesa."""
        launch = state["launch"]
        with self._lock:
            state = self._read(launch)      # puo' essere cambiato nel frattempo
            enable = not state[name]["on"]
            if enable and state[name]["reason"]:
                raise OverlayError(state[name]["reason"])
            try:
                if enable and name == "noexcuse":
                    self._install(state["generators"], self._noexcuse_files())
                elif state["noexcuse"]["on"]:       # insieme non sono mai stati provati
                    self._uninstall(state["generators"])
                self._write_fix(launch.app, name if enable else "")
            except OSError as exc:
                logging.warning("%s non modificato: %s", name, type(exc).__name__)
                raise OverlayError("mods_files") from exc
            finally:
                self._states.pop(launch, None)
        logging.info("%s %s per il gioco %s", name, "acceso" if enable else "spento", launch.app)
        return enable

    def _noexcuse_files(self) -> str:
        """La cartella con i file, scaricati la prima volta e poi sempre ricontrollati."""
        folder = os.path.join(self._folder, f"noexcuse-{NOEXCUSE_VERSION}")
        core = os.path.join(folder, CORE)
        os.makedirs(folder, exist_ok=True)
        if not (_is_noexcuse(os.path.join(folder, GENERATOR))
                and os.path.exists(os.path.join(folder, OPTIONS))):
            with zipfile.ZipFile(io.BytesIO(_verified(NOEXCUSE_URL, NOEXCUSE_SHA256))) as archive:
                for name in ("LICENSE", "README.md", OPTIONS, GENERATOR):
                    _write(os.path.join(folder, name), archive.read(name))
        try:
            with open(core, "rb") as file:
                ready = hashlib.file_digest(file, "sha256").hexdigest() == CORE_SHA256
        except OSError:
            ready = False
        if not ready:
            _write(core, _verified(CORE_URL, CORE_SHA256))
        return folder

    def _install(self, generators, source: str) -> None:
        touched = []
        try:
            for path in generators:
                touched.append(path)
                for name in (CORE, OPTIONS):
                    _copy(os.path.join(source, name), os.path.join(os.path.dirname(path), name))
                if not _is_noexcuse(path):
                    _copy(path, f"{path}.old")
                    _copy(os.path.join(source, GENERATOR), path)
        except OSError:
            self._uninstall(touched)
            raise

    @staticmethod
    def _uninstall(generators) -> None:
        for path in generators:
            original = f"{path}.old"
            if not _is_noexcuse(path):
                _remove(original)       # Steam ha gia' rimesso la libreria, magari piu' nuova
            elif os.path.exists(original):
                os.replace(original, path)
            else:
                raise OverlayError("mods_verify")
            for name in (CORE, OPTIONS):
                _remove(os.path.join(os.path.dirname(path), name))
