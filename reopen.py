"""Riapre FEYORA dopo un riavvio chiesto da FEYORA, una volta sola.

"Riavvia con EAC" serve per giocare subito dopo, ma eac-setup si limita a riavviare: dopo
l'accesso resterebbe il desktop. Qui si lascia un avvio automatico, che si cancella da se' prima
di aprire FEYORA: se qualcosa va storto non si ripete a ogni accesso.
"""
from __future__ import annotations

import logging
import os
import shlex
import sys

import game_mode
import host
import session

NAME = "feyora-reopen.desktop"


def _path() -> str:
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(folder, "autostart", NAME)


def _command() -> list[str]:
    """Come si riapre questa copia di FEYORA dal desktop, com'era: finestra o modalita' gioco."""
    folder = os.path.dirname(os.path.abspath(__file__))
    playing = game_mode.active()
    if host.SANDBOXED:
        return ["flatpak", "run", os.environ["FLATPAK_ID"], *(["--gamemode"] if playing else [])]
    if os.environ.get("APPIMAGE"):
        return ([os.environ["APPIMAGE"], "--gamemode"] if playing
                else ["env", "FEYORA_RUN_GAMESCOPE=1", os.environ["APPIMAGE"]])
    if playing:
        return [sys.executable, f"{folder}/main.py", "--gamemode"]
    script = "run-legacy.sh" if session.legacy() else "run-gamescope.sh"
    return ["env", f"PYTHON={sys.executable}", "bash", f"{folder}/{script}"]


def _quoted(text: str) -> str:
    """Un argomento di Exec. Niente $ e `: il generatore di systemd, che avvia questi file, ci
    aggiunge davanti una barra che poi resta nel comando."""
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'


def prepare() -> None:
    """Da chiamare subito prima del riavvio. Un errore non deve impedirlo."""
    if session.alone():     # la schermata di accesso riapre gia' la sessione FEYORA
        return
    path = _path()
    script = f"rm -f -- {shlex.quote(path)}; exec {shlex.join(_command())}"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write("[Desktop Entry]\nType=Application\nName=FEYORA\n"
                       "Comment=Riapre FEYORA dopo il riavvio, una volta sola\n"
                       f"Exec=/bin/sh -c {_quoted(script)}\nTerminal=false\n")
    except OSError:
        logging.exception("FEYORA non si riaprirà dopo il riavvio")


def cancel() -> None:
    """Il riavvio non c'e' stato."""
    try:
        os.unlink(_path())
    except FileNotFoundError:
        pass
    except OSError:
        logging.exception("Avvio automatico di FEYORA non tolto")
