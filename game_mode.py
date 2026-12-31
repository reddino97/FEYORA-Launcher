"""Modalita' gioco su Linux: FEYORA da sola sullo schermo, come in SteamOS.

Il desktop resta aperto su un altro schermo virtuale. Il servizio di sistema installato da
linux_session/setup.sh apre una seconda sessione dell'utente, dove Gamescope comanda
direttamente il monitor; quando FEYORA si chiude si torna al desktop com'era.

FEYORA Legacy non ha Gamescope: linux_session/legacy-setup.sh aggiunge una sessione con Mutter e
FEYORA, che si sceglie nella schermata di accesso al posto di GNOME. Le richieste sono le stesse.
"""
from __future__ import annotations

import getpass
import logging
import os
import subprocess
import sys

import host
import paths
import session

UNIT = "/etc/systemd/system/feyora-gamemode@.service"
VERSION = "# FEYORA modalità gioco, versione 2"     # prima riga di UNIT, in setup.sh
ENTRY = "/usr/share/wayland-sessions/feyora.desktop"
ENTRY_VERSION = "# FEYORA sessione, versione 1"     # prima riga di ENTRY, in legacy-setup.sh
PASSWORD_SECONDS = 120
START_SECONDS = 40      # comprende la chiusura dello Steam aperto sul desktop


class GameModeError(RuntimeError):
    """Il messaggio e' una chiave: "gamemode_cancelled", "gamemode_failed"."""


def active() -> bool:
    return os.environ.get("FEYORA_GAMEMODE") == "1"


def available() -> bool:
    needed = (("mutter", "gnome-session", "pkexec") if session.legacy()
              else ("gamescope", "systemctl", "chvt"))
    return bool(sys.platform.startswith("linux") and _scripts()
                and all(host.which(name) for name in needed))


def _scripts() -> str | None:
    for folder in (os.path.dirname(os.path.abspath(__file__)),
                   os.path.join(os.environ.get("APPDIR") or "/", "usr/share/feyora")):
        path = os.path.join(folder, "linux_session")
        if os.path.isfile(os.path.join(path, "start.sh")):
            return path
    return None


def _command() -> list[str]:
    """Come riaprire questa copia di FEYORA dentro Gamescope, o nella sessione di Legacy."""
    folder = os.path.dirname(os.path.abspath(__file__))
    if session.legacy():
        return (["flatpak", os.environ["FLATPAK_ID"]] if host.SANDBOXED
                else ["env", f"PYTHON={sys.executable}", f"{folder}/run-legacy.sh"])
    if host.SANDBOXED:
        # Non "flatpak run": Gamescope deve nascere dentro la nuova sessione, non dal servizio
        # che esegue i comandi della sandbox, altrimenti non ottiene il monitor.
        return [f"{folder}/flatpak-gamescope.sh", os.environ["FLATPAK_ID"]]
    if os.environ.get("APPIMAGE"):
        return ["env", "FEYORA_RUN_GAMESCOPE=1", os.environ["APPIMAGE"]]
    return ["env", f"PYTHON={sys.executable}", f"{folder}/run-gamescope.sh"]


def _run(arguments, timeout) -> subprocess.CompletedProcess:
    try:
        return host.run(arguments, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GameModeError("gamemode_failed") from exc


def installed() -> bool:
    path, version = (ENTRY, ENTRY_VERSION) if session.legacy() else (UNIT, VERSION)
    return _run(["head", "-n1", path], 5).stdout.strip() == version


def _install() -> None:
    setup = "legacy-setup.sh" if session.legacy() else "setup.sh"
    result = _run(["pkexec", "sh", f"{_scripts()}/{setup}"], PASSWORD_SECONDS)
    if result.returncode:
        logging.warning("Modalita' gioco non installata (%s): %s", result.returncode,
                        result.stderr.strip()[:300])
        # 126 e 127: finestra della password chiusa o non disponibile.
        raise GameModeError("gamemode_cancelled" if result.returncode in (126, 127)
                            else "gamemode_failed")


def enter(launcher_pid: int = 0) -> None:
    """Passa alla modalita' gioco; dopo, il FEYORA del desktop va chiuso.

    La prima volta chiede la password di amministratore per installare il servizio. In Legacy
    finisce qui: la sessione si apre dalla schermata di accesso.
    """
    if active() or not available():
        raise GameModeError("gamemode_failed")
    if not installed():
        _install()
    if session.legacy():
        folder = os.path.join(paths.USER_DIR, "session")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "command"), "w", encoding="utf-8") as file:
            file.write("".join(f"{item}\0" for item in _command()))
        return
    result = _run(["sh", f"{_scripts()}/start.sh", str(launcher_pid), *_command()], START_SECONDS)
    if result.returncode:
        logging.warning("Modalita' gioco non avviata (%s): %s", result.returncode,
                        result.stderr.strip()[:300])
        raise GameModeError("gamemode_failed")
    logging.info("Modalita' gioco avviata per %s", getpass.getuser())


def close_steam() -> None:
    """Prima di chiudere la sessione: spento di colpo, Steam non salva nel cloud."""
    _run(["sh", f"{_scripts()}/close-steam.sh"], 20)


def request(name: str) -> None:
    """Chiede alla sessione "desktop", "suspend", "poweroff" o "reboot"; "ready" in Legacy."""
    result = _run(["timeout", "3", "sh", "-c",
                   'echo "$1" > "$XDG_RUNTIME_DIR/feyora-gamemode/request"', "sh", name], 5)
    if result.returncode:
        raise GameModeError("failed")
