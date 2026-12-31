"""Schermo acceso mentre un gioco e' aperto: chi usa solo il controller sembra assente.

In modalita' gioco ci pensa gia' linux_session/session.sh.
"""
import logging
import os
import sys
import threading

_lock = threading.Lock()
_bus = None
_cookie = None
_SCREEN = ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
           "org.freedesktop.ScreenSaver")


def _call(method, signature, *values):
    global _bus
    from gi.repository import Gio, GLib
    # Una connessione sola, sempre aperta: la richiesta vale finche' resta aperta.
    _bus = _bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    answer = _bus.call_sync(*_SCREEN, method, GLib.Variant(signature, values), None,
                            Gio.DBusCallFlags.NONE, 3000, None)
    return answer.unpack()


def update(wanted):
    """Chiede, o smette di chiedere, che lo schermo resti acceso."""
    global _cookie
    if not sys.platform.startswith("linux") or os.environ.get("FEYORA_GAMEMODE") == "1":
        return
    with _lock:
        if bool(wanted) == (_cookie is not None):
            return
        try:
            if wanted:
                _cookie = _call("Inhibit", "(ss)", "FEYORA", "Gioco in corso")[0]
            else:
                cookie, _cookie = _cookie, None
                _call("UnInhibit", "(u)", cookie)
        except Exception as exc:    # senza desktop, o con uno che non lo prevede
            logging.info("Schermo acceso durante il gioco non disponibile: %s", type(exc).__name__)
