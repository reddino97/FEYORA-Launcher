"""Le catture fatte dall'overlay: dove stanno, quali sono, come si cestinano."""
import os
import re
import subprocess

import host

_NAME = re.compile(r"(.+)_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})\.png")


def folder():
    pictures = ""
    if os.name != "nt":
        try:
            pictures = host.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True,
                                timeout=5, check=False).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    # Senza una cartella Immagini, xdg-user-dir risponde con la home.
    if not pictures or os.path.realpath(pictures) == os.path.realpath(os.path.expanduser("~")):
        pictures = os.path.expanduser("~/Pictures")
    return os.path.join(pictures, "FEYORA")


def listing(directory=None):
    """Dalla piu' recente: name, game, taken (secondi) e size."""
    directory = directory or folder()
    found = []
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return []
    for entry in entries:
        try:
            if not entry.name.lower().endswith(".png") or not entry.is_file(follow_symlinks=False):
                continue
            details = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        name = _NAME.fullmatch(entry.name)
        found.append({"name": entry.name, "game": name[1] if name else entry.name[:-4],
                      "taken": details.st_mtime, "size": details.st_size})
    return sorted(found, key=lambda item: item["taken"], reverse=True)


def path(name, directory=None):
    """Il file con quel nome, o None: vale solo se e' fra le catture elencate."""
    directory = directory or folder()
    if any(item["name"] == name for item in listing(directory)):
        return os.path.join(directory, name)
    return None


def trash(name, directory=None):
    """Nel cestino del desktop, da cui si puo' recuperare."""
    target = path(name, directory)
    if not target:
        return False
    try:
        return host.run(["gio", "trash", "--", target], capture_output=True, timeout=15,
                        check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
