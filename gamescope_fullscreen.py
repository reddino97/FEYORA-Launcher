"""Apre a schermo intero le finestre dentro il Gamescope di FEYORA.

Una finestra piu' piccola dello schermo Gamescope la ingrandisce come un'immagine, e il testo
si sgrana. Qui, appena se ne apre una, si chiede a Gamescope di darle le misure dello schermo:
la disegna il programma stesso, nitida. Gamescope ha un'opzione che lo fa per tutte
(--force-windows-fullscreen), ma toglierebbe a un gioco la risoluzione scelta per usare FSR.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading

from gamescope_windows import SIZE_BEFORE, X11, _ClientMessage, follow_events

MAP_NOTIFY = 19
OVERLAYS = ("STEAM_OVERLAY", "GAMESCOPE_EXTERNAL_OVERLAY", "STEAM_NOTIFICATION")
KIND, STATE = "_NET_WM_WINDOW_TYPE", "_NET_WM_STATE"


def fits(x11, window: int) -> bool:
    """Vero se la finestra va portata a schermo intero."""
    screen, size = x11.size(), x11.size(window)
    if (not screen or not size or not x11.viewable(window) or x11.unmanaged(window)
            or size[0] >= screen[0] and size[1] >= screen[1]
            or any(x11.cardinals(name, window) for name in OVERLAYS)
            or x11.atom(f"{STATE}_FULLSCREEN") in x11.cardinals(STATE, window)):
        return False
    kind = x11.cardinals(KIND, window)[:1]      # menu, suggerimenti e notifiche restano come sono
    if kind and kind[0] not in (x11.atom(f"{KIND}_NORMAL"), x11.atom(f"{KIND}_DIALOG")):
        return False
    hints = [*x11.cardinals("WM_NORMAL_HINTS", window), *[0] * 9][:9]
    fixed = hints[0] & 48 == 48 and (hints[5] >= hints[7] or hints[6] >= hints[8])
    # A misura fissa: un programma ridispone il contenuto, un gioco lo lascerebbe in un angolo.
    # GTK, Qt e simili dichiarano WM_CLIENT_LEADER; SDL, GLFW e Wine no.
    return not fixed or bool(x11.cardinals("WM_CLIENT_LEADER", window))


class FullscreenWindows:
    """Un thread che segue le finestre aperte, su una connessione propria.

    Sta nel processo di FEYORA, non in quello dell'overlay, che si puo' spegnere.
    """

    def __init__(self, connect=X11):
        self._connect = connect
        self._awake, self._wake = os.pipe()
        self._thread = threading.Thread(target=self._run, name="FeyoraSchermoIntero", daemon=True)
        self._thread.start()

    def close(self) -> None:
        os.write(self._wake, b"q")
        self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            x11 = self._connect()
            x11.lib.XSelectInput.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long)
            x11.lib.XSelectInput(x11.display, x11.root, 1 << 19)    # finestre aperte
            for window in x11.children():
                self.opened(x11, window)
            follow_events(x11, self._awake, lambda event: self._event(x11, event))
        except Exception:
            logging.exception("Le finestre resteranno delle loro misure")

    def _event(self, x11, event) -> None:
        if event[0] & 0xFFFFFFFF == MAP_NOTIFY:
            self.opened(x11, event[5])

    def opened(self, x11, window: int) -> None:
        if not fits(x11, window):
            return
        x11.set_cardinals(SIZE_BEFORE, x11.size(window), window)
        message = _ClientMessage(type=33, window=window, message=x11.atom(STATE), format=32)
        message.data[0], message.data[1] = 1, x11.atom(f"{STATE}_FULLSCREEN")
        message.data[3] = 1
        x11.lib.XSendEvent(x11.display, x11.root, 0, 1 << 20 | 1 << 19, ctypes.byref(message))
        x11.lib.XSync(x11.display, 0)
