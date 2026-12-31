"""Le istanze di Prism Launcher, il client per piu' versioni di Minecraft.

Nella libreria c'e' una voce sola, "Minecraft": con piu' istanze FEYORA chiede quale aprire. Si
leggono soltanto i file che descrivono le istanze, mai accounts.json.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import host

FLATPAK = "org.prismlauncher.PrismLauncher"
PROCESSES = ("prismlauncher", "prismlauncher-bin")
LOADERS = {"net.fabricmc.fabric-loader": "Fabric", "org.quiltmc.quilt-loader": "Quilt",
           "net.neoforged": "NeoForge", "net.minecraftforge": "Forge",
           "com.mumfrey.liteloader": "LiteLoader"}


def _read_ini(path) -> dict[str, str]:
    """La sezione [General], nel formato di Qt: virgolette e caratteri scritti come \\x263a."""
    values, section = {}, "General"
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    for line in lines:
        if line.startswith("["):
            section = line.strip()[1:-1]
        elif section == "General" and "=" in line:
            name, _equals, value = line.partition("=")
            if len(value) > 1 and value[0] == value[-1] == '"':
                value = value[1:-1]
            values[name.strip()] = re.sub(r"\\(x[0-9a-fA-F]{1,4}|.)", lambda found: (
                chr(int(found[1][1:], 16)) if len(found[1]) > 1 else
                {"n": "\n", "t": "\t", "r": ""}.get(found[1], found[1])), value)
    return values


def _number(text) -> int:
    try:
        return max(0, int(text))
    except (TypeError, ValueError):
        return 0


def _homes(data_home) -> list[tuple[Path, bool]]:
    """(cartella dei dati, vero se e' del Flatpak)."""
    return [(Path(data_home) / "PrismLauncher", False),
            (Path.home() / ".var/app" / FLATPAK / "data/PrismLauncher", True)]


def _folders(home: Path) -> list[Path]:
    """Le cartelle delle istanze."""
    chosen = _read_ini(home / "prismlauncher.cfg").get("InstanceDir") or "instances"
    return [home / os.path.expanduser(chosen)]      # un percorso assoluto sostituisce `home`


def _configurations(data_home) -> list[tuple[Path, bool]]:
    return [(path, flatpak) for home, flatpak in _homes(data_home) for folder in _folders(home)
            for path in sorted(folder.glob("*/instance.cfg"))
            if not path.parent.name.startswith((".", "_"))]     # copie a meta' e cestino


def files(data_home) -> list[str]:
    """I file che cambiano quando un'istanza si aggiunge, si toglie o si modifica."""
    return [str(file) for path, _flatpak in _configurations(data_home)
            for file in (path, path.with_name("mmc-pack.json"))]


def _components(folder: Path) -> tuple[str, str]:
    """(versione di Minecraft, Fabric o altro)."""
    try:
        found = {item["uid"]: item for item in json.loads(
            (folder / "mmc-pack.json").read_text(encoding="utf-8"))["components"]}
        version = found.get("net.minecraft") or {}
        return (str(version.get("version") or version.get("cachedVersion") or ""),
                next((name for uid, name in LOADERS.items() if uid in found), ""))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "", ""


def instances(data_home) -> list[dict]:
    """Dalla giocata piu' di recente. Solo quelle di un Prism Launcher che si puo' avviare."""
    installed, found = {}, []
    for path, flatpak in _configurations(data_home):
        if flatpak not in installed:
            installed[flatpak] = bool(host.which("flatpak" if flatpak else "prismlauncher"))
        if not installed[flatpak]:
            continue
        values, folder = _read_ini(path), path.parent
        version, loader = _components(folder)
        found.append({
            "id": f"flatpak:{folder.name}" if flatpak else folder.name, "folder": str(folder),
            "name": " ".join(values.get("name", "").split()) or folder.name,
            "version": version, "loader": loader,
            "last_played": _number(values.get("lastLaunchTime")) // 1000,
            "hours": round(_number(values.get("totalTimePlayed")) / 3600, 4)})
    return sorted(found, key=lambda item: (-item["last_played"], item["name"].lower()))


def command(instance: dict) -> list[str]:
    name = os.path.basename(instance["folder"])
    program = (["flatpak", "run", FLATPAK] if instance["id"].startswith("flatpak:")
               else ["prismlauncher"])
    return [*program, "--launch", name]


def open_elsewhere() -> bool:
    """Vero se Prism e' gia' aperto sul desktop: il gioco si aprirebbe li', fuori da FEYORA."""
    return any(item.name().lower() in PROCESSES
               and host.has_environment(item.pid, "FEYORA_GAMESCOPE_SESSION=1") is False
               for item in host.psutil.process_iter())
