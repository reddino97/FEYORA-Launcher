"""Discord dentro FEYORA: la finestra nel Gamescope e il controller come mouse.

Le chiamate le fa il Discord vero: FEYORA lo apre nel proprio Gamescope, lo porta davanti
al gioco quando serve e poi lo nasconde. La chiamata continua anche da nascosto.
"""
from __future__ import annotations

import ctypes
import subprocess
import threading
import time

import discord_presence
from gamescope_hud import (ABS_HAT0X, ABS_HAT0Y, ABS_X, ABS_Y, BTN_DPAD_DOWN, BTN_DPAD_LEFT,
                           BTN_DPAD_RIGHT, BTN_DPAD_UP, BTN_EAST, BTN_NORTH, BTN_SOUTH, BTN_WEST,
                           EV_ABS, EV_KEY)
from gamescope_media import OverlayError

NAMES = ("discord", "vesktop", "legcord", "equibop")
MAIN_WIDTH = 600            # la finestrella di caricamento e' piu' stretta
FOCUS_SECONDS = 5


class DiscordWindow:
    """La finestra di Discord nel Gamescope di FEYORA. Un solo thread per volta."""

    def __init__(self, x11, windows):
        self.x11, self.windows = x11, windows

    def owns(self, window: int) -> bool:
        return self.x11.window_class(window).startswith(NAMES)

    def _opened(self) -> list[int]:
        return [window for window, _pid in self.windows.known() if self.owns(window)]

    def _main(self) -> int:
        """La principale; 0 se Discord e' chiuso, ridotto a icona o si sta avviando."""
        widths = {window: (self.x11.size(window) or (0, 0))[0] for window in self._opened()}
        widest = max(widths, key=widths.get, default=0)
        return widest if widths.get(widest, 0) >= MAIN_WIDTH else 0

    def in_front(self) -> bool:
        front = self.windows.front()
        return bool(front) and self.owns(front)

    def show(self, launch: bool = True) -> None:
        """Porta Discord davanti. Lo apre se serve e se launch."""
        place = discord_presence.place()
        if place == "desktop":
            raise OverlayError("discord_desktop")
        window = self._main()
        if window:
            self.windows.show(window)
        elif launch:                    # chiuso, o ridotto a icona da Discord stesso
            self._launch(discord_presence.HOME if place else "")

    @staticmethod
    def _launch(address: str) -> None:
        try:
            if not discord_presence.open_here(address):
                raise OverlayError("no_discord")
        except (OSError, subprocess.SubprocessError) as exc:
            raise OverlayError("failed") from exc

    def move_here(self) -> None:
        if not discord_presence.leave_desktop():
            raise OverlayError("failed")
        self.show()

    def wait_front(self, seconds: float = FOCUS_SECONDS) -> bool:
        """Aspetta che Gamescope lo porti davanti; falso se non succede."""
        deadline = time.monotonic() + seconds
        while not self.in_front():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return True


class PadMouse:
    """Il controller come mouse e tastiera, tramite l'estensione XTEST del server X.

    Gli eventi arrivano dal thread dei controller; un thread proprio muove il puntatore.
    """

    STEP = 1 / 120
    DEADZONE = 0.16
    POINTER_SPEED, SCROLL_SPEED = 1500, 16      # pixel (su 1080) e scatti al secondo
    BACKSPACE = 0xFF08
    ENTER, ESCAPE, LEFT, UP, RIGHT, DOWN = 0xFF0D, 0xFF1B, 0xFF51, 0xFF52, 0xFF53, 0xFF54
    CLICKS = {BTN_SOUTH: 1, BTN_WEST: 3}
    KEYS = {BTN_EAST: ESCAPE, BTN_NORTH: ENTER, BTN_DPAD_LEFT: LEFT,
            BTN_DPAD_RIGHT: RIGHT, BTN_DPAD_UP: UP, BTN_DPAD_DOWN: DOWN}
    HATS = {ABS_HAT0X: (LEFT, RIGHT), ABS_HAT0Y: (UP, DOWN)}
    REMOTE_KEYS = {"ENTER": ENTER, "ESC": ESCAPE, "BACKSPACE": BACKSPACE, "TAB": 0xFF09,
                   "SPACE": 0x20, "LEFT": LEFT, "UP": UP, "RIGHT": RIGHT, "DOWN": DOWN}
    ABS_Z, ABS_RX, ABS_RZ = 0x02, 0x03, 0x05

    def __init__(self, x11=None, start: bool = True):
        self.x11 = x11
        self.on_move = lambda _place: None      # riceve cio' che restituisce _place()
        self.on_click = lambda: None            # dopo ogni clic sinistro completato
        self.active = self.paused = False       # in pausa il controller comanda la tastiera
        self._phone = False                     # il telefono, da FEYORA Helper, fa da mouse
        self._lock = threading.RLock()
        self._axes: dict[tuple, float] = {}
        self._held: dict[int, object] = {}      # tasto del mouse -> controller che lo tiene
        self._rest = [0.0, 0.0, 0.0]            # frazioni di pixel e di scatto da recuperare
        self._moving = threading.Event()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name="FeyoraPadMouse", daemon=True)
        if start:
            self._thread.start()

    def set_active(self, active: bool) -> None:
        with self._lock:
            if active == self.active:
                return
            self.active = active
            self._axes.clear()
            self._moving.clear()
            for button in list(self._held):
                self._held.pop(button)
                self.x11.fake_button(button, False)
            if active:
                self._scale = self.x11.center_pointer() / 1080
            self.report()

    def pause(self, paused: bool) -> None:
        with self._lock:
            self.paused = paused
            self._axes.clear()

    def press(self, keysym: int) -> None:
        with self._lock:
            self.x11.fake_key(keysym)

    def write(self, character: str) -> None:
        with self._lock:
            self.x11.fake_text(character)

    def over_text(self) -> bool:
        with self._lock:
            return self.x11.over_text()

    def report(self) -> None:
        """Dice dove disegnare il puntatore: Gamescope mostra solo quello del mouse vero."""
        with self._lock:
            self.on_move(self._place() if self.active or self._phone else None)

    def remote(self, event: dict) -> None:
        """Un gesto del telecomando di FEYORA Helper, gia' controllato dal server."""
        kind = event["type"]
        if kind == "type_text":
            for character in event["text"]:
                self.write(character)
            return
        with self._lock:
            if kind == "start" and not self._phone:
                self._phone = True
                if not self.active:
                    self.x11.center_pointer()
            elif kind == "stop":
                self._phone = False
                for button in [item for item, owner in self._held.items() if owner is self]:
                    del self._held[button]
                    self.x11.fake_button(button, False)
            elif kind == "mouse_move":
                self.x11.move_pointer(event["dx"], event["dy"])
            elif kind == "mouse_button":
                button = 1 if event["button"] == "left" else 3
                if event["down"] and button not in self._held:
                    self._held[button] = self
                    self.x11.fake_button(button, True)
                elif not event["down"] and self._held.get(button) is self:
                    del self._held[button]
                    self.x11.fake_button(button, False)
            elif kind == "wheel":
                button = 4 if event["delta"] > 0 else 5
                self.x11.fake_button(button, True)
                self.x11.fake_button(button, False)
            elif kind == "key":
                self.x11.fake_key(self.REMOTE_KEYS[event["key"]])
            self.report()

    def place(self) -> tuple | None:
        with self._lock:
            return self._place()

    def _place(self) -> tuple | None:
        """(x, y, larghezza e altezza della finestra davanti, tasto premuto)."""
        window = self.x11.front()
        size = self.x11.size(window or None)
        position = self.x11.pointer(window or self.x11.root)
        return (*position, *size, bool(self._held)) if size and position else None

    def event(self, controller, event_type: int, code: int, value: int) -> None:
        with self._lock:
            if not self.active or self.paused and not (event_type == EV_KEY and not value):
                return
            if event_type == EV_KEY:
                self._button(controller, code, value)
            elif event_type == EV_ABS and code in self.HATS:
                if value:
                    self.x11.fake_key(self.HATS[code][value > 0])
            elif event_type == EV_ABS and code in controller.axis_ranges:
                self._axis(controller, code, value)

    def _button(self, controller, code: int, value: int) -> None:
        button = self.CLICKS.get(code)
        if button and value == 1 and button not in self._held:
            self._held[button] = controller
            self.x11.fake_button(button, True)
            self.report()
        elif button and value == 0 and self._held.get(button) is controller:
            del self._held[button]
            self.x11.fake_button(button, False)
            self.report()
            if button == 1:
                self.on_click()
        elif code in self.KEYS and value == 1:
            self.x11.fake_key(self.KEYS[code])

    def _axis(self, controller, code: int, value: int) -> None:
        # Senza ABS_RX la levetta destra sta su Z e RZ, che altrove sono i grilletti.
        vertical = self.ABS_RX + 1 if self.ABS_RX in controller.axis_ranges else self.ABS_RZ
        kind = {ABS_X: 0, ABS_Y: 1, vertical: 2}.get(code)
        if kind is None:
            return
        low, high = controller.axis_ranges[code]
        level = (value - (low + high) / 2) / ((high - low) / 2)
        strength = max(0.0, abs(level) - self.DEADZONE) / (1 - self.DEADZONE)
        # Quadratico: preciso quando la levetta e' poco inclinata.
        self._axes[id(controller), kind] = min(1.0, strength) ** 2 * (1 if level > 0 else -1)
        if any(self._axes.values()):
            self._moving.set()

    def advance(self, seconds: float) -> None:
        with self._lock:
            if not self.active or not any(self._axes.values()):
                self._moving.clear()
                return
            # Steam Input ripete lo stesso pad: vale la levetta piu' inclinata, non la somma.
            x, y, scroll = (max((value for (_pad, item), value in self._axes.items()
                                 if item == kind), key=abs, default=0.0) for kind in range(3))
            speed = self.POINTER_SPEED * self._scale * seconds
            for index, amount in enumerate((x * speed, y * speed,
                                            scroll * self.SCROLL_SPEED * seconds)):
                self._rest[index] += amount
            steps = [int(value) for value in self._rest]
            self._rest = [value - step for value, step in zip(self._rest, steps)]
            if steps[0] or steps[1]:
                self.x11.move_pointer(steps[0], steps[1])
                self.report()
            for _step in range(abs(steps[2])):
                button = 5 if steps[2] > 0 else 4
                self.x11.fake_button(button, True)
                self.x11.fake_button(button, False)

    def _run(self) -> None:
        while not self._stopped:
            self._moving.wait()
            started = time.monotonic()
            time.sleep(self.STEP)
            self.advance(min(0.05, time.monotonic() - started))

    def stop(self) -> None:
        self.set_active(False)
        self._stopped = True
        self._moving.set()
