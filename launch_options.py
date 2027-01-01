"""Parametri di avvio e versione di Proton di un gioco, su Linux.

Restano dove li tengono Steam, Epic e Nexus, quindi si vedono e si cambiano anche da li':
FEYORA non ne ha una copia. I tre usano la stessa forma, "VARIABILE=1 comando %command% -opzione".
I client riscrivono i propri file mentre sono aperti: si modificano solo quando sono chiusi.
"""
from __future__ import annotations

import glob
import json
import logging
import os
import re
import subprocess
import tempfile
from typing import NamedTuple

import host

COMMAND = "%command%"


class Toggle(NamedTuple):
    env: tuple = ()         # (nome, valore)
    wrapper: str = ""       # programma che avvia il gioco
    argument: str = ""      # opzione passata al gioco


TOGGLES = {
    "not_deck": Toggle(env=("SteamDeck", "0")),
    "gamemode": Toggle(wrapper="gamemoderun"),
    "hdr": Toggle(env=("DXVK_HDR", "1")),
    "controller": Toggle(env=("PROTON_PREFER_SDL", "1")),
    "opengl": Toggle(env=("PROTON_USE_WINED3D", "1")),
    "dx11": Toggle(argument="-dx11"),
    "skip_launcher": Toggle(argument="--launcher-skip"),
    "log": Toggle(env=("PROTON_LOG", "1")),
}
# Per l'HDR non basta DXVK: serve anche lo strato Vulkan di Gamescope.
COMPANIONS = {"hdr": ("ENABLE_GAMESCOPE_WSI", "1")}
CLIENTS = {"steam": ("Steam", "steam"), "epic": ("Epic Games", "EpicGamesLaunch(er)?"),
           "nexus": ("Nexus", "nexus(-launcher)?")}
STEAM_APPS = ("UserLocalConfigStore", "Software", "Valve", "Steam", "apps")
STEAM_TOOLS = ("InstallConfigStore", "Software", "Valve", "Steam", "CompatToolMapping")
SYSTEM_TOOLS = ("/usr/share/steam/compatibilitytools.d",
                "/usr/local/share/steam/compatibilitytools.d")
MAX_FILE = 64 * 1024 * 1024
CLOSE_SECONDS = 45      # Steam puo' avere molto da salvare nel cloud


class OptionsError(Exception):
    """Il motivo, come chiave da tradurre: closed_only, playing, first_run, failed."""


# ---------------------------------------------------------------- la riga dei parametri
def _split(text: str) -> tuple[list[str], list[str], bool]:
    """(prima di %command%, dopo, %command% presente). Senza, sono tutte opzioni del gioco."""
    words = re.findall(r"""(?:[^\s"']|"(?:\\.|[^"\\])*"|'[^']*'|["'])+""", text or "")
    if COMMAND not in words:
        return [], words, False
    index = words.index(COMMAND)
    return words[:index], words[index + 1:], True


def _is_on(toggle: Toggle, before: list[str], after: list[str]) -> bool:
    if toggle.env:
        return "=".join(toggle.env) in before
    if toggle.wrapper:
        return any(os.path.basename(word) == toggle.wrapper for word in before)
    return toggle.argument in after


def read(text: str) -> dict[str, bool]:
    before, after, _found = _split(text)
    return {name: _is_on(toggle, before, after) for name, toggle in TOGGLES.items()}


def others(text: str) -> str:
    """I parametri che non corrispondono a nessun interruttore, da mostrare soltanto."""
    before, after, found = _split(change(text, dict.fromkeys(TOGGLES, False)))
    return " ".join([*before, COMMAND, *after] if found and before else after)


def change(text: str, wanted: dict[str, bool]) -> str:
    """Cambia solo gli interruttori diversi da come sono: il resto lo ha scritto l'utente."""
    before, after, found = _split(text)
    current = read(text)
    changed = {name: on for name, on in wanted.items() if name in TOGGLES and on != current[name]}
    if not changed:
        return text or ""
    for name, on in changed.items():
        toggle = TOGGLES[name]
        for key, value in filter(None, (toggle.env, COMPANIONS.get(name))):
            before = [word for word in before if not word.startswith(f"{key}=")]
            if on:
                before.insert(0, f"{key}={value}")
        if toggle.wrapper:
            before = [word for word in before if os.path.basename(word) != toggle.wrapper]
            if on:
                before.append(toggle.wrapper)
        if toggle.argument:
            after = [word for word in after if word != toggle.argument]
            if on:
                after.append(toggle.argument)
    if not before and not after:
        return ""
    return " ".join([*before, COMMAND, *after] if before or found else after)


# ---------------------------------------------------------------- file di Steam (VDF)
class _Entry(NamedTuple):
    key: str
    start: int
    end: int
    value: str | None       # None se e' un blocco
    body: int               # dove comincia il suo contenuto


_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])', re.S)


def _entries(text: str, position: int):
    """Le voci di un blocco, fino alla graffa che lo chiude."""
    tokens = _TOKEN.finditer(text, position)
    for token in tokens:
        if token[2]:
            return
        following = next(tokens, None)
        if following is None or following[2] == "}":
            raise ValueError("VDF incompleto")
        if not following[2]:
            yield _Entry(_unescape(token[1]), token.start(), following.end(),
                         _unescape(following[1]), 0)
            continue
        depth, body = 1, following.end()
        while depth:
            following = next(tokens, None)
            if following is None:
                raise ValueError("VDF incompleto")
            depth += {"{": 1, "}": -1}.get(following[2], 0)
        yield _Entry(_unescape(token[1]), token.start(), following.end(), None, body)


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", lambda found: {"n": "\n", "t": "\t"}.get(found[1], found[1]), text)


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _render(key: str, value, depth: int) -> str:
    tabs = "\t" * depth
    if isinstance(value, str):
        return f"{tabs}{_quote(key)}\t\t{_quote(value)}"
    inside = "".join(f"{_render(name, item, depth + 1)}\n" for name, item in value.items())
    return f"{tabs}{_quote(key)}\n{tabs}{{\n{inside}{tabs}}}"


def vdf_get(text: str, path: tuple) -> str | None:
    position = 0
    for name in path:
        entry = next((item for item in _entries(text, position)
                      if item.key.lower() == name.lower()), None)
        if entry is None:
            return None
        position = entry.body
    return entry.value


def vdf_set(text: str, path: tuple, value) -> str:
    """Scrive una stringa o un blocco, creando cio' che manca; None toglie la voce."""
    position = 0
    for depth, name in enumerate(path):
        entry = next((item for item in _entries(text, position)
                      if item.key.lower() == name.lower()), None)
        last = depth == len(path) - 1
        if entry is None:
            if value is None:
                return text
            if not depth:
                raise ValueError("file di Steam non riconosciuto")
            for missing in reversed(path[depth + 1:]):
                value = {missing: value}
            return f"{text[:position]}\n{_render(name, value, depth)}{text[position:]}"
        if last:
            line = text.rfind("\n", 0, entry.start) + 1
            if value is None:
                return text[:max(0, line - 1)] + text[entry.end:]
            return text[:line] + _render(entry.key, value, depth) + text[entry.end:]
        if entry.value is not None:
            raise ValueError("file di Steam non riconosciuto")
        position = entry.body
    return text


# ---------------------------------------------------------------- file
def _load(path: str) -> str:
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        text = file.read(MAX_FILE + 1)
    if len(text) > MAX_FILE:
        raise ValueError("file troppo grande")
    return text


def _store(path: str, text: str) -> None:
    """O tutto o niente, e accanto resta la versione di prima (.feyora-backup)."""
    path = os.path.realpath(path)
    mode = os.stat(path).st_mode & 0o777
    for target, content in ((f"{path}.feyora-backup", _load(path)), (path, text)):
        number, temporary = tempfile.mkstemp(prefix=".feyora-", dir=os.path.dirname(path))
        try:
            with os.fdopen(number, "w", encoding="utf-8", errors="surrogateescape",
                           newline="") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.chmod(temporary, mode)
            os.replace(temporary, target)
        except OSError:
            os.unlink(temporary)
            raise


# ---------------------------------------------------------------- versioni di Proton
def _official_name(folder: str) -> str:
    """Il nome interno di un Proton di Valve, dalla sua cartella in steamapps/common."""
    if "experimental" in folder.lower():
        return "proton_experimental"
    if "hotfix" in folder.lower():
        return "proton_hotfix"
    version = re.match(r"Proton (\d+)\.(\d+)", folder)
    if not version:
        return ""
    major, minor = version.groups()
    return f"proton_{major}" if minor == "0" or int(major) >= 7 else f"proton_{major}{minor}"


class Tool(NamedTuple):
    name: str               # nome interno, quello scritto nella configurazione di Steam
    label: str
    path: str


def custom_tools(folder: str) -> list[Tool]:
    found = []
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*", "compatibilitytool.vdf"))):
        try:
            text = re.sub(r"//[^\n]*", "", _load(path))
            root = next(_entries(text, 0))
            tools = next(item for item in _entries(text, root.body) if item.body)
            for tool in _entries(text, tools.body):
                values = {item.key: item.value for item in _entries(text, tool.body)}
                if values.get("from_oslist") == "windows" and values.get("to_oslist") == "linux":
                    found.append(Tool(tool.key, values.get("display_name") or tool.key,
                                      os.path.dirname(path)))
        except (OSError, ValueError, StopIteration):
            continue
    return found


def official_tools(libraries=()) -> dict[str, str]:
    """Le versioni di Valve: nome interno -> nome da mostrare."""
    official = {}
    for library in libraries:
        for path in glob.glob(os.path.join(glob.escape(library), "common", "Proton*")):
            name = _official_name(os.path.basename(path))
            if name:
                official[name] = os.path.basename(path)
    return official


def proton_choices(steam: str, libraries=()) -> list[tuple[str, str]]:
    """(nome interno, nome da mostrare). Experimental c'e' sempre: Steam lo scarica da solo."""
    found = {}
    for folder in (os.path.join(steam, "compatibilitytools.d"), *map(host.system_path, SYSTEM_TOOLS)):
        found.update((tool.name, tool.label) for tool in custom_tools(folder))
    official = official_tools(libraries)
    official.setdefault("proton_experimental", "Proton Experimental")
    return [*found.items(), *sorted(official.items(), key=lambda item: item[1], reverse=True)]


def _steam_config(steam: str) -> str:
    return os.path.join(steam, "config", "config.vdf")


def tool_games(steam: str) -> dict[str, list[str]]:
    """Per ogni versione scelta a mano, gli appid dei giochi ("0" vale per tutti gli altri)."""
    games = {}
    text, position = _load(_steam_config(steam)), 0
    for name in STEAM_TOOLS:
        entry = next((item for item in _entries(text, position)
                      if item.key.lower() == name.lower()), None)
        if entry is None or entry.value is not None:
            return games
        position = entry.body
    for app in _entries(text, position):
        if app.value is None:
            name = next((item.value for item in _entries(text, app.body)
                         if item.key.lower() == "name"), "")
            if name:
                games.setdefault(name, []).append(app.key)
    return games


def move_games(steam: str, old: str, new: str, close: bool = False) -> int:
    """Passa a un'altra versione di Proton i giochi che usano old. close: Steam si puo' chiudere."""
    need_closed("steam", close)
    try:
        apps = tool_games(steam).get(old, [])
        path = _steam_config(steam)
        text = _load(path)
        for app in apps:
            text = vdf_set(text, (*STEAM_TOOLS, app, "name"), new)
        if apps:
            _store(path, text)
        if tool_games(steam).get(old):
            raise ValueError("scrittura non verificata")
    except (OSError, ValueError) as exc:
        raise OptionsError("failed") from exc
    return len(apps)


# ---------------------------------------------------------------- i tre negozi
class _Steam:
    runtime = ""

    def __init__(self, game: dict, folders: dict):
        self.steam = folders["steam"]
        self.app = str(game.get("appid") or "")
        files = glob.glob(os.path.join(glob.escape(self.steam), "userdata", "*", "config",
                                       "localconfig.vdf"))
        if not self.app.isdigit() or not files:
            raise OptionsError("first_run")
        self.user = max(files, key=os.path.getmtime)        # l'ultimo account usato
        self.config = _steam_config(self.steam)

    def text(self) -> str:
        return vdf_get(_load(self.user), (*STEAM_APPS, self.app, "LaunchOptions")) or ""

    def proton(self) -> str:
        return vdf_get(_load(self.config), (*STEAM_TOOLS, self.app, "name")) or ""

    def write(self, text: str, proton: str | None) -> None:
        if text != self.text():
            path = (*STEAM_APPS, self.app, "LaunchOptions")
            updated = vdf_set(_load(self.user), path, text or None)
            if (vdf_get(updated, path) or "") != text:
                raise ValueError("scrittura non verificata")
            _store(self.user, updated)
        if proton is not None and proton != self.proton():
            path = (*STEAM_TOOLS, self.app)
            updated = vdf_set(_load(self.config), path, {
                "name": proton, "config": "", "priority": "250"} if proton else None)
            if (vdf_get(updated, (*path, "name")) or "") != proton:
                raise ValueError("scrittura non verificata")
            _store(self.config, updated)


class _Json:
    """Epic e Nexus: un documento JSON con una voce per gioco."""
    runtime = ""            # il Proton che sceglie il client: si mostra soltanto

    def __init__(self, path: str):
        self.path = path
        try:
            self.source = _load(path)
            self.document = json.loads(self.source)
        except FileNotFoundError as exc:
            raise OptionsError("first_run") from exc

    def proton(self) -> None:
        return None

    def save(self) -> None:
        indent = re.match(r"\{\s*?\n( +)", self.source)
        _store(self.path, json.dumps(
            self.document, ensure_ascii=False, indent=len(indent[1]) if indent else None,
            separators=None if indent else (",", ":")) + ("\n" if self.source.endswith("\n") else ""))


class _Epic(_Json):
    def __init__(self, game: dict, folders: dict):
        super().__init__(os.path.join(folders["epic"], "settings", "game-settings.json"))
        self.key = str(game.get("app_name") or "")
        if not self.key or not isinstance(self.document.get("games"), dict):
            raise OptionsError("first_run")
        runtimes = glob.glob(os.path.join(glob.escape(folders["epic"]), "compat", "runtime", "*",
                                          "proton"))
        if runtimes:
            self.runtime = os.path.basename(os.path.dirname(max(runtimes, key=os.path.getmtime)))

    def text(self) -> str:
        values = self.document["games"].get(self.key) or {}
        return str(values.get("additionalCommands") or "") if values.get(
            "additionalCommandsEnabled") else ""

    def write(self, text: str, _proton) -> None:
        values = self.document["games"].setdefault(
            self.key, {"autoUpdate": True, "priorityDownload": False})
        values.update(additionalCommandsEnabled=bool(text), additionalCommands=text)
        self.save()


class _Nexus(_Json):
    def __init__(self, game: dict, folders: dict):
        super().__init__(os.path.join(folders["nexus"] or "", "launcher-state.json"))
        # Le preferenze le crea Nexus la prima volta che si apre il gioco.
        values = (self.document.get("gamePreferences") or {}).get(game.get("nexus_game_id"))
        if not isinstance(values, dict) or not isinstance(values.get("launchTools"), dict):
            raise OptionsError("first_run")
        self.tools = values["launchTools"]
        self.runtime = str(values.get("runtime") or "")

    def text(self) -> str:
        return str(self.tools.get("launchOptions") or "")

    def write(self, text: str, _proton) -> None:
        self.tools["launchOptions"] = text
        self.save()


STORES = {"steam": _Steam, "epic": _Epic, "nexus": _Nexus}


def _open(game: dict, folders: dict):
    try:
        return STORES[game["category"]](game, folders)
    except (OSError, ValueError, TypeError) as exc:
        raise OptionsError("failed") from exc


def _pgrep(*arguments) -> bool:
    try:
        return host.run(["pgrep", "-u", str(os.getuid()), *arguments], capture_output=True,
                        timeout=5, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OptionsError("failed") from exc


def _steam_script(*arguments, timeout: float) -> int:
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linux_session",
                          "close-steam.sh")
    try:
        return host.run(["sh", script, *arguments], capture_output=True, timeout=timeout,
                        check=False).returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OptionsError("failed") from exc


def client_running(category: str) -> bool:
    if category == "steam":     # un processo rimasto da uno Steam morto male non conta
        return _steam_script("check", timeout=5) == 0
    if category != "nexus":
        return _pgrep("-x", CLIENTS[category][1])
    # Il Core avviato da nexus_core.py ha lo stesso nome, ma non e' la finestra di Nexus.
    try:
        found = host.run(["pgrep", "-u", str(os.getuid()), "-a", "-x", CLIENTS["nexus"][1]],
                         capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OptionsError("failed") from exc
    return any("--rust-core" not in line.split() for line in found.splitlines())


def steam_playing() -> bool:
    # La parentesi quadra evita che la ricerca trovi se stessa.
    return _pgrep("-f", "[S]teamLaunch AppId=")


def _close_steam() -> None:
    if steam_playing():
        raise OptionsError("playing")
    if _steam_script(str(CLOSE_SECONDS), timeout=CLOSE_SECONDS + 15):
        logging.warning("Steam non si e' chiuso in %s secondi", CLOSE_SECONDS)
        raise OptionsError("closed_only")


def need_closed(category: str, close: bool) -> None:
    if category == "steam" and close:
        _close_steam()
    elif client_running(category):
        raise OptionsError("closed_only")


def state(game: dict, folders: dict, libraries=()) -> dict:
    """folders: {"steam", "epic", "nexus"} -> cartella dei dati."""
    category = game["category"]
    store = _open(game, folders)
    try:
        text, proton = store.text(), store.proton()
    except (OSError, ValueError) as exc:
        raise OptionsError("failed") from exc
    toggles = read(text)
    if not toggles["gamemode"] and not host.which("gamemoderun"):
        del toggles["gamemode"]
    choices = None
    if proton is not None:
        choices = proton_choices(folders["steam"], libraries)
        if proton and proton not in dict(choices):
            choices.append((proton, proton))
    return {"client": CLIENTS[category][0], "can_close": category == "steam",
            "running": client_running(category), "toggles": toggles, "others": others(text),
            "proton": proton, "protons": choices, "runtime": store.runtime}


def apply(game: dict, folders: dict, wanted: dict, proton: str | None = None,
          close: bool = False, libraries=()) -> None:
    category = game["category"]
    if proton and proton not in dict(proton_choices(folders["steam"], libraries)):
        if proton != _open(game, folders).proton():
            raise OptionsError("failed")
    need_closed(category, close)
    store = _open(game, folders)        # ora il client ha finito di scrivere
    try:
        store.write(change(store.text(), wanted), proton)
    except (OSError, ValueError) as exc:
        raise OptionsError("failed") from exc
