"""Dove gira FEYORA su Linux, e quindi a cosa si aggancia l'overlay.

Di solito dentro Gamescope. Il pacchetto FEYORA Legacy, per i computer su cui Gamescope non
funziona, imposta FEYORA_LEGACY=1: FEYORA e i giochi stanno sul desktop, e gli agganci sono
quelli di legacy_x11.py e legacy_overlay.py. Tutto il resto e' in comune.
"""
import os


def legacy() -> bool:
    return os.environ.get("FEYORA_LEGACY") == "1"


def gamescope() -> bool:
    return os.environ.get("FEYORA_GAMESCOPE_SESSION") == "1"


def alone() -> bool:
    """Vero nelle sessioni della schermata di accesso, dove GNOME non c'e' nemmeno dietro:
    linux_session/console-session.sh e, per Legacy, legacy-session.sh."""
    return os.environ.get("FEYORA_GAMEMODE") == "1" and (
        legacy() or os.environ.get("FEYORA_GAMEMODE_ALONE") == "1")


def has_overlay() -> bool:
    """Vero se qui l'overlay e' quello del desktop: dentro il gioco, o in una finestra sopra."""
    return legacy() or gamescope() and os.environ.get("FEYORA_GAMESCOPE_HUD_LAYER") != "1"
