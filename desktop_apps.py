"""Le applicazioni del menu di GNOME: nome, icona e comando dei file .desktop.

Segue le regole di Freedesktop (Desktop Entry e Icon Theme) senza GTK, perche' il server
lavora in thread suoi e, nel Flatpak, menu e temi sono quelli del sistema (host.py).
"""
import functools
import glob
import os
import re
import shlex
import threading
import time

import host

OWN_IDS = ("org.feyora.Launcher.desktop", "org.feyora.Legacy.desktop")
# Dopo il tema scelto si guarda qui: hicolor e' quello in cui installano le applicazioni.
_COMMON_THEMES = ("hicolor", "Adwaita", "breeze")
_TERMINALS = (("xdg-terminal-exec",), ("ptyxis", "--"), ("kgx", "--"), ("gnome-terminal", "--"),
              ("konsole", "-e"), ("kitty",), ("alacritty", "-e"), ("foot",), ("xterm", "-e"))


def data_folders():
    """Cartelle "share" in ordine di precedenza, come le vede il desktop."""
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    shared = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    if host.SANDBOXED:
        home = os.path.expanduser("~/.local/share")
        shared = ":".join((os.path.join(home, "flatpak", "exports", "share"),
                           "/var/lib/flatpak/exports/share",
                           host.system_path("/usr/local/share"), host.system_path("/usr/share")))
    return list(dict.fromkeys(item.rstrip("/") for item in (home, *shared.split(":")) if item))


def application_folders():
    return [os.path.join(item, "applications") for item in data_folders()]


def parse(path):
    """Il gruppo principale di un file .desktop; {} se non si legge."""
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            text = file.read(1024 * 1024)
    except OSError:
        return {}
    main = re.search(r"^\[Desktop Entry\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S)
    return dict(re.findall(r"^([\w-]+(?:\[[^\]]+\])?)[ \t]*=[ \t]*(.*?)[ \t\r]*$",
                           main[1], re.M)) if main else {}


def _localized(values, key, language):
    codes = [language.replace("-", "_"), language.replace("-", "_").partition("_")[0]]
    text = next((values[f"{key}[{code}]"] for code in codes if values.get(f"{key}[{code}]")),
                values.get(key, ""))
    return re.sub(r"\\(.)", lambda m: {"s": " ", "n": " ", "t": " ", "r": ""}.get(m[1], m[1]), text)


def _program_exists(program):
    if os.path.isabs(program):
        return any(os.access(item, os.X_OK) for item in (program, host.system_path(program)))
    return any(os.access(host.system_path(f"{folder}/{program}"), os.X_OK)
               for folder in ("/usr/bin", "/usr/local/bin")) or bool(host.which(program))


def _visible(values):
    """Le stesse regole con cui GNOME decide cosa mettere nel menu."""
    if (values.get("Type") != "Application" or not values.get("Name") or not values.get("Exec")
            or "true" in (values.get("NoDisplay"), values.get("Hidden"))):
        return False
    desktops = set((os.environ.get("XDG_CURRENT_DESKTOP") or "GNOME").split(":"))
    only, never = (set(filter(None, values.get(key, "").split(";")))
                   for key in ("OnlyShowIn", "NotShowIn"))
    if only and not only & desktops or never & desktops:
        return False
    try:
        program = shlex.split(_unescape(values["Exec"]))[0]
    except (ValueError, IndexError):
        return False
    return all(_program_exists(item) for item in (program, values.get("TryExec")) if item)


_menu = (0.0, {})


def entries():
    """Tutti i file .desktop, uno per identificatore: {id: (percorso, valori)}."""
    global _menu
    read_at, found = _menu
    if found and time.monotonic() - read_at < 15:
        return found
    found = {}
    for folder in application_folders():
        for path in sorted(glob.glob(f"{folder}/**/*.desktop", recursive=True)):
            identifier = os.path.relpath(path, folder).replace(os.sep, "-")
            if identifier not in found:    # la prima cartella ha la precedenza
                found[identifier] = path, parse(path)
    _menu = time.monotonic(), found
    return found


def applications(language="it"):
    """Le voci del menu in ordine alfabetico."""
    apps = [{"id": identifier, "name": _localized(values, "Name", language),
             "comment": _localized(values, "Comment", language)}
            for identifier, (_path, values) in entries().items()
            if identifier not in OWN_IDS and _visible(values)]
    return sorted(apps, key=lambda item: item["name"].casefold())


def find(identifier):
    """Valori della voce indicata, ancora visibile nel menu; None se non c'e' piu'."""
    _path, values = entries().get(identifier, (None, {}))
    return values if _visible(values) else None


def _unescape(text):
    return re.sub(r"\\([sntr\\])", lambda m: {"s": " ", "n": "\n", "t": "\t", "r": "\r",
                                              "\\": "\\"}[m[1]], text)


def command(identifier):
    """(comando, cartella) della voce, senza i segnaposto per file e indirizzi.

    Si esegue direttamente: gtk-launch la passerebbe al desktop, fuori da Gamescope.
    """
    values = find(identifier)
    if not values:
        raise FileNotFoundError(identifier)
    result = []
    for item in shlex.split(_unescape(values["Exec"])):
        if re.fullmatch(r"%[fFuUdDnNickvm]", item) or item in ("@@", "@@u"):
            continue    # "@@u %U @@" delimita i file nei comandi "flatpak run"
        result.append(re.sub(r"%([a-zA-Z%])", lambda m: "%" if m[1] == "%" else "", item))
    if not result:
        raise FileNotFoundError(identifier)
    if values.get("Terminal") == "true":
        terminal = next((item for item in _TERMINALS if host.which(item[0])), None)
        if not terminal:
            raise FileNotFoundError("terminal")
        result = [*terminal, *result]
    return result, _unescape(values.get("Path", "")) or None


def tracked_program(arguments):
    """Il programma da osservare per le ore d'uso; "" se il comando e' solo un intermediario."""
    if os.path.basename(arguments[0]) in {
            "flatpak", "sh", "bash", "env", "python", "python3", "wine", "pkexec", "sudo", "steam",
            "xdg-open", "gtk-launch", *(item[0] for item in _TERMINALS)}:
        return ""
    return arguments[0] if os.path.isabs(arguments[0]) else host.which(arguments[0]) or ""


# ------------------------------------------------------------------ icone

def _readable(path):
    """Il file, seguendo i collegamenti che nella sandbox puntano a /usr."""
    for _step in range(8):
        if os.path.isfile(path):
            return path
        if not os.path.islink(path):
            return None
        path = os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(path)))
        if path.startswith(("/usr/", "/etc/", "/opt/")):
            path = host.system_path(path)
    return None


def _theme_name():
    try:
        result = host.run(["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"],
                          capture_output=True, text=True, timeout=4, check=False)
        name = result.stdout.strip().strip("'\"")
    except (OSError, ValueError, host.subprocess.TimeoutExpired):
        name = ""
    return name if re.fullmatch(r"[^/\0]{1,200}", name) else "Adwaita"


def _icon_folders():
    return [os.path.expanduser("~/.icons"), *(f"{item}/icons" for item in data_folders())]


def _themes(name):
    """Il tema scelto, quelli da cui eredita, poi quelli comuni."""
    order, waiting = [], [name]
    while waiting and len(order) < 20:
        theme = waiting.pop(0).strip()
        if not theme or "/" in theme or theme in order:
            continue
        order.append(theme)
        for folder in _icon_folders():
            try:
                with open(f"{folder}/{theme}/index.theme", encoding="utf-8", errors="replace") as file:
                    inherits = re.search(r"^Inherits\s*=\s*(.*)$", file.read(), re.M)
            except OSError:
                continue
            waiting += inherits[1].split(",") if inherits else []
            break
    return [item for item in order if item not in _COMMON_THEMES] + list(_COMMON_THEMES)


def _quality(folder, extension):
    """Preferisce i disegni vettoriali fatti per essere grandi, poi il PNG piu' grande."""
    sizes = [int(number) * int(scale or 1)
             for number, scale in re.findall(r"(?<!\d)(\d{2,4})(?:x\d+)?(?:@(\d))?(?!\d)", folder)]
    size = max(sizes, default=0)
    if extension == ".svg":
        return 2000 if "scalable" in folder else 1000 + min(size, 512)
    return min(size, 1000)


@functools.lru_cache(maxsize=32)
def _theme_icons(theme):
    """{nome: percorso migliore} delle icone d'applicazione di un tema."""
    found = {}
    for base in _icon_folders():
        root = f"{base}/{theme}"
        for folder, _folders, files in os.walk(root, followlinks=True):
            relative = folder[len(root):]
            if relative.count("/") > 4:
                _folders.clear()
            if "symbolic" in relative or "apps" not in relative.split("/"):
                continue
            for name in files:
                stem, extension = os.path.splitext(name)
                if extension not in (".svg", ".png"):
                    continue
                value = _quality(relative, extension)
                if value > found.get(stem, (-1, ""))[0]:
                    found[stem] = value, f"{folder}/{name}"
    return {name: path for name, (_value, path) in found.items()}


_icons_lock = threading.Lock()


def icon(identifier):
    """Percorso del file (SVG o PNG) con l'icona della voce; None se non si trova."""
    _path, values = entries().get(identifier, (None, {}))
    name = _unescape(values.get("Icon", ""))
    if not name:
        return None
    if os.path.isabs(name):
        found = _readable(name) or _readable(host.system_path(name))
        return found if found and found.lower().endswith((".svg", ".png")) else None
    name = re.sub(r"\.(png|svg|xpm)$", "", name)
    with _icons_lock:    # il primo che chiede legge il tema, gli altri aspettano
        for theme in _themes(_theme_cached()):
            path = _theme_icons(theme).get(name)
            if path and (path := _readable(path)):
                return path
    for folder in data_folders():
        for extension in (".svg", ".png"):
            if path := _readable(f"{folder}/pixmaps/{name}{extension}"):
                return path
    return None


@functools.lru_cache(maxsize=1)
def _theme_cached():
    return _theme_name()


def refresh():
    """Rilegge menu, temi e icone: chi riapre l'elenco puo' averli appena cambiati."""
    global _menu
    _menu = 0.0, {}
    with _icons_lock:
        _theme_cached.cache_clear()
        _theme_icons.cache_clear()
