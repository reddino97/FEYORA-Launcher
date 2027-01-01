"""Overlay FEYORA come finestra di Gamescope, senza inserire codice nel gioco.

Gamescope compone sopra il gioco le finestre marcate STEAM_OVERLAY e lascia il
focus al gioco: e' lo stesso principio dei menu di Steam Deck.
Funziona solo per i giochi aperti nello stesso Gamescope di FEYORA. In FEYORA Legacy, senza
Gamescope, le stesse classi lavorano sul desktop (legacy_overlay.py).

Tre thread: quello dei controller sceglie (_OverlayHost), quello di lavoro esegue
comandi e letture (_Worker), quello GTK disegna soltanto (OverlayWindow, OsdWindow).
"""
from __future__ import annotations

import functools
import json
import logging
import os
import queue
import signal
import threading
import time

import paths
import session
import session_services
import translations
from game_mods import NAMES as MODS
from gamescope_discord import PadMouse
from gamescope_hud import (BTN_MODE, EV_ABS, EV_KEY, _GamescopeHudHost,
                           decode_gamepad_action)
from gamescope_launch import TICK_SECONDS, LaunchWatch, QuietStart
from gamescope_media import OverlayError, read_json
from gamescope_keyboard import Keyboard
from gamescope_network import NetworkWatch
from gamescope_osd import OsdWindow
from gamescope_panel import CONFIRM_SECONDS, OverlayWindow
from gamescope_sound import SoundPlayer
from gamescope_system import EAC_PASSWORD_SECONDS, X11, GameSystem
from gamescope_view import (LABELS, SECTIONS, Toast, Typing, View, build_view, collect,
                            typing_view)

MESSAGE_SECONDS = 3
HELP_SECONDS = 9         # quanto restano i tasti quando si accende il mouse
BATTERY_SECONDS = 60     # ogni quanto si controlla la carica dei controller
BATTERY_WARNINGS = (10, 20)     # sotto queste percentuali si avvisa, una volta ciascuna
CALLED_SECONDS = 45     # dopo un avviso il pannello si apre sulla sezione che nomina
COMBO_SECONDS = 5       # quanto si puo' tenere premuto Guida prima di X
MOVE_SECONDS = 10       # entro cui ripremere Discord per spostare qui la chiamata
STARTED_SECONDS = 15    # un lettore appena avviato non si avvia di nuovo
SHARP_SECONDS = 3       # senza sfocatura, che spegne i filtri, per vedere quello appena scelto
WPA_LENGTH = 8          # la password Wi-Fi piu' corta ammessa
OSD_SECONDS = 0.5       # ogni quanto si aggiornano i numeri del contatore
# Verso sinistra o in alto il suono scende, restando nella stessa scala (semitoni).
LOWER = {"move": -2, "tab": -3, "step": -3}
# Azioni che richiedono una seconda pressione.
CONFIRMED = ("close_game", "power_off", "reboot", "reboot_eac", "reboot_gnome")
# Queste la richiedono solo se chiudono qualcosa: un gioco o una chiamata.
CONFIRMED_IN_GAME = ("gamemode", "to_desktop")
# Messaggi che restano finche' il computer o la sessione non si chiudono.
LAST_WORDS = ("restarting", "entering")
# Azioni con un suono proprio, che si sente quando l'effetto c'e' gia' stato.
SOUND_AFTER = ("volume_down", "volume_up", "screenshot", "remember", "to_launcher", "to_game")


class _OverlayState:
    """Stessa interfaccia del file condiviso col renderer, ma collegata alla finestra."""

    def __init__(self, schedule):
        self._schedule = schedule
        self._drawn = threading.Event()
        self._pointer, self._pointer_lock = self, threading.Lock()
        self.window = self.osd = None
        self.visible, self.selected, self.view = False, 0, View()
        self.reduced, self.accent, self.playstation = False, "", False

    def read(self) -> tuple[bool, int]:
        return self.visible, self.selected

    def read_rendered(self) -> bool:
        return self.visible and self._drawn.is_set()

    def mark_drawn(self) -> None:
        if self.visible:
            self._drawn.set()

    def update(self, visible: bool | None = None, selected: int | None = None,
               view: View | None = None) -> None:
        if visible is not None and visible != self.visible:
            self._drawn.clear()
            self.visible = visible
        if selected is not None:
            self.selected = selected
        if view is not None:
            self.view = view
        self._schedule(self.window.update, self.visible, self.view, self.reduced, self.accent,
                       self.playstation)

    def toast(self, toast: Toast | None) -> None:
        self._schedule(self.window.show_toast, toast, self.accent, self.playstation, self.reduced)

    def typing(self, typing: Typing | None) -> None:
        self._schedule(self.window.show_typing, typing, self.accent, self.playstation, self.reduced)

    def move_pointer(self, place: tuple | None) -> None:
        """Dal thread dei controller, anche 120 volte al secondo: si disegna solo l'ultimo."""
        with self._pointer_lock:
            waiting, self._pointer = self._pointer is not self, place
        if not waiting:
            self._schedule(self._show_pointer)

    def _show_pointer(self) -> None:
        with self._pointer_lock:
            place, self._pointer = self._pointer, self      # self = niente da disegnare
        self.window.move_pointer(place)

    def update_osd(self, sample, hidden: bool = False) -> None:
        self._schedule(self.osd.update, sample, self.accent, hidden)


class _Worker:
    """Esegue in ordine le funzioni ricevute e, quando non ce ne sono, chiama tick().

    pause() dice fra quanti secondi.
    """

    def __init__(self, tick, pause):
        self._tick, self._pause = tick, pause
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self.thread = threading.Thread(target=self._run, name="FeyoraOverlayWorker", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def submit(self, function, *arguments) -> None:
        self._queue.put((function, arguments))

    def stop(self) -> None:
        self._queue.put(None)
        self.thread.join(timeout=1)

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=self._pause())
            except queue.Empty:
                item = (self._tick, ())
            if item is None:
                return
            try:
                item[0](*item[1])
            except Exception:
                logging.exception("Operazione dell’overlay non riuscita")


class _OverlayHost(_GamescopeHudHost):
    DECODER = staticmethod(decode_gamepad_action)
    CONTROLS = {"guide": "toggle", "a": "confirm", "b": "back", "x": "close_window",
                "y": "force_close", "left": "previous",
                "right": "next", "lb": "previous_section", "rb": "next_section",
                "start": "finish"}
    RENDER_TIMEOUT_SECONDS = 2      # un gioco pesante puo' rallentare anche il pannello
    # Tessere che aprono un elenco invece di agire subito.
    POPUPS = ("output", "mixer", "players", "wifi_networks", "dns", "bt_devices")

    def __init__(self, state: _OverlayState, system, language: str = "it", sound=None,
                 mouse=None):
        self.system = system
        self.mouse = mouse or PadMouse(X11())
        self.mouse.on_move = state.move_pointer
        self.mouse.on_click = lambda: self.worker.submit(self._clicked)
        self._typing: Keyboard | None = None    # quella per scrivere negli altri programmi
        self._typing_top = False
        self._typing_allowed = True
        self._field = None      # la finestra della password, quando si scrive li'
        self._pulled: set[tuple] = set()        # grilletti gia' premuti
        self._desk = False      # il controller sta facendo da mouse
        self._mouse_for: set[int] = set()       # processi in cui serve
        self._greeted: set[int] = set()     # processi in cui si e' gia' acceso da solo
        self._guide_at = -COMBO_SECONDS     # da quando e' premuto Guida
        self._forcing = ""      # finestra che aspetta la seconda pressione di Y
        self._asked = ("", 0.0)     # domanda sul Bluetooth in attesa della seconda pressione
        self._called_at, self._called = -CALLED_SECONDS, "internet"
        self._move_until = 0.0  # entro cui una seconda pressione sposta la chiamata
        self._online = True
        self._keyboard: Keyboard | None = None
        self._network: dict = {}        # la rete di cui si sta scrivendo la password
        self._blurred: bool | None = None
        self._sharp_until = 0.0
        self.sound = sound or SoundPlayer()
        self.overlay_state = state
        self.speak(language)
        self.section = 0
        self.data: dict = {}
        self._message = ("", 0.0)
        self._confirm_until = 0.0
        self._presses = 0
        self._popup = self._popup_key = ""
        self._osd_open = False
        self._waiting: threading.Thread | None = None
        self.launch = LaunchWatch(system, self._game_started, self._client_waiting)
        self.quiet = QuietStart(system)
        self.music = QuietStart(system, music=True)
        self._started = ("", 0.0)       # ultimo lettore avviato, e quando
        self._osd_at = self._watched_at = 0.0
        self._battery_at = -BATTERY_SECONDS
        self._warned: dict[str, int] = {}       # controller -> ultima soglia gia' detta
        self._read_preferences()
        self.worker = _Worker(self._tick, self._pause)
        system.pictures.on_ready = system.mods.on_ready = (
            lambda: self.worker.submit(self._refresh, False))
        super().__init__(state)
        self.worker.start()

    def speak(self, language: str) -> None:
        self.labels = translations.labels(LABELS, translations.language(language))

    def _play(self, cue: str, forward: bool = True) -> None:
        self.sound.play(cue, 0 if forward else LOWER.get(cue, 0))

    # ------------------------------------------------------------ comandi del controller
    def _handle_control(self, control: str, controller) -> None:
        if control == "select" and self._desk and not self.visible:
            self.worker.submit(self._leave_mouse)
            return
        if control == "x" and time.monotonic() - self._guide_at < COMBO_SECONDS:
            with self._lock:
                self._type_here()
            return
        if (self._desk or self._typing) and not self.visible and control != "guide":
            with self._lock:
                if self._typing:
                    self._handle_typing(control)
                elif control == "start" and self._typing_allowed:
                    self._open_typing()
            return
        super()._handle_control(self.CONTROLS.get(control, control), controller)

    def _handle_panel_control(self, control: str) -> None:
        if self._popup and self._handle_popup_control(control):
            return
        if control in ("previous_section", "next_section"):
            self._forcing = ""
            self.section = (self.section + (1 if control == "next_section" else -1)) % len(SECTIONS)
            self.selected, self._confirm_until, self._message = 0, 0.0, ("", 0.0)
            self._play("tab", control == "next_section")
            self._show()
            self.worker.submit(self._refresh, True)
        elif control in ("previous", "next"):
            count = len(self._view().tiles)
            self.selected = (self.selected + (1 if control == "next" else -1)) % count
            self._play("move", control == "next")
            if self._confirm_until:   # l'avviso di chiusura non vale piu'
                self._confirm_until, self._message = 0.0, ("", 0.0)
            self._show()
        elif control == "confirm":
            self._activate(self._view().selected)
        elif control in ("close_window", "force_close"):
            self._end_window(control == "force_close")
        elif control == "back":
            self._set_visible(False)

    def _end_window(self, force: bool) -> None:
        """X chiude con le buone la finestra scelta, Y due volte la termina."""
        view = self._view()
        action = view.tiles[view.selected].action
        kind, _colon, window = action.partition(":")
        if kind != "window":
            return
        item = next(item for item in self.data["windows"] if str(item["window"]) == window)
        if item["launcher"]:
            self._play("edge")
            self._notify(self.labels["own_window"])
        elif force and (self._forcing != action or time.monotonic() >= self._confirm_until):
            self._forcing, self._confirm_until = action, time.monotonic() + CONFIRM_SECONDS
            self._play("error")
            self._notify(self.labels["force_warning"], CONFIRM_SECONDS)
        else:
            self._forcing, self._confirm_until = "", 0.0
            self._play("select")
            self._notify(self.labels["closing_window"].format(item["title"]), 10)
            self.worker.submit(self._perform, f"{'force' if force else 'close'}:{window}",
                               item["title"])

    # ------------------------------------------------------------ scrivere altrove
    def _clicked(self) -> None:
        """Dopo un clic col mouse gamepad: se e' caduto su un testo, serve la tastiera."""
        self._read_preferences()
        if self._typing_allowed and self.mouse.over_text():
            with self._lock:
                if self._desk and not self.visible and not self._typing:
                    self._open_typing()

    def _open_typing(self, top: bool | None = None) -> None:
        place = None if top is not None else self.mouse.place()
        self._typing, self._typing_top = Keyboard(typing=True), bool(
            top or place and place[1] > place[3] * 0.55)
        self.mouse.pause(True)
        self._play("open")
        self._show_typing()

    def _type_here(self) -> None:
        """La tastiera sopra il programma davanti, anche senza il mouse: per la chat di un gioco."""
        if self._typing:
            return
        self._typing = Keyboard(typing=True)    # chiudendo il pannello i pad restano presi
        if self.visible:
            self._set_visible(False)
        self._grab_all_pads(True)
        self._open_typing(top=False)

    def write_into(self, field) -> None:
        """La tastiera per la finestra della password; None quando si chiude."""
        self.worker.submit(self._write_into, field)

    def _write_into(self, field) -> None:
        with self._lock:
            if self._field and self._typing:
                self._stop_typing()
            self._field = field
            if field and self.monitor.controllers:      # altrimenti c'e' la tastiera vera
                self._close_typing()
                self._type_here()

    def _close_typing(self) -> None:
        if self._typing:
            self._typing = None
            self.mouse.pause(False)
            self.overlay_state.typing(None)

    def _stop_typing(self) -> None:
        """Finito di scrivere, il controller torna al gioco."""
        self._close_typing()
        self._grab_all_pads(False)

    def _show_typing(self) -> None:
        self.overlay_state.typing(typing_view(self.labels, self._typing, self._typing_top))

    def _handle_typing(self, control: str) -> None:
        keyboard, mouse, cue = self._typing, self._field or self.mouse, "step"
        done = control == "start" or control == "a" and keyboard.key == "done"
        if control in ("b", "select") or done:
            if done or self._field:
                mouse.press(PadMouse.ENTER if done else PadMouse.ESCAPE)
            if not (done and self._field):      # con la password sbagliata si riscrive
                self._stop_typing()
            self._play("select" if done else "back")
            return
        if control in ("up", "down", "left", "right"):
            self._typing, cue = keyboard.move(control), "move"
        elif control in ("lt", "rt"):
            self._typing, cue = keyboard.turn("shift" if control == "lt" else "symbols"), "move"
        elif control == "a":
            if keyboard.character:
                mouse.write(keyboard.character)
            self._typing = keyboard.press()
        elif control == "y":
            mouse.write(" ")
        elif control in ("x", "lb", "rb"):
            mouse.press({"x": PadMouse.BACKSPACE, "lb": PadMouse.LEFT,
                         "rb": PadMouse.RIGHT}[control])
        else:
            return
        self._play(cue, control not in ("up", "left", "x", "lb"))
        self._show_typing()

    def _trigger(self, controller, event_type: int, code: int, value: int) -> str:
        """"lt" o "rt" quando un grilletto viene premuto a fondo corsa."""
        triggers = getattr(controller, "triggers", {})
        if event_type != EV_ABS or code not in triggers:
            return ""
        name, limit = triggers[code]
        was, pulled = (code, controller) in self._pulled, value > limit
        (self._pulled.add if pulled else self._pulled.discard)((code, controller))
        return name if pulled and not was else ""

    def _handle_keyboard(self, control: str) -> bool:
        keyboard, moves = self._keyboard, {"previous": "left", "next": "right"}
        done = control == "finish" or control == "confirm" and keyboard.key == "done"
        if control in ("previous_section", "next_section"):
            self._popup, self._keyboard = "", None
            return False
        if done and len(keyboard.text) < WPA_LENGTH:
            self._play("edge")
            self._notify(self.labels["wifi_short"])
        elif done:
            self._popup, self._keyboard = "", None
            self._play("select")
            self.worker.submit(self._connect, self._network, keyboard.text)
        elif control == "back":     # si torna all'elenco delle reti
            self._keyboard = None
            self._play("back")
        elif control in ("up", "down", *moves):
            self._keyboard = keyboard.move(moves.get(control, control))
            self._play("move", control in ("down", "next"))
        elif control in ("lt", "rt"):
            self._keyboard = keyboard.turn("shift" if control == "lt" else "symbols")
            self._play("move")
        elif control in ("confirm", "close_window", "force_close"):
            self._keyboard = (keyboard.press() if control == "confirm" else keyboard.erase()
                              if control == "close_window" else keyboard.write(" "))
            self._play("edge" if self._keyboard == keyboard else "step", control != "close_window")
        self._show()
        return True

    def _choose_network(self, ssid: str) -> None:
        network = next(item for item in self.data["networks"] if item["ssid"] == ssid)
        security = network["security"]
        if network["active"]:
            self._play("edge")
        elif network["saved"] or not network["locked"]:
            self._popup = ""
            self._play("select")
            self.worker.submit(self._connect, network)
        elif "802.1X" in security or "WPA" not in security:
            self._play("edge")
            self._notify(self.labels["wifi_unsupported"])
        else:
            self._play("open")
            self._ask_password(network)

    def _ask_password(self, network: dict) -> None:
        self._popup, self._popup_key = "wifi_networks", f"wifi:{network['ssid']}"
        self._network, self._keyboard = network, Keyboard(network["ssid"])

    def _connect(self, network: dict, password: str = "") -> None:
        def refused(error):
            with self._lock:
                if (error == "wifi_password" and self.visible and not self._popup
                        and SECTIONS[self.section] == "internet" and network["locked"]):
                    self._ask_password(network)
        self._wait_for(functools.partial(self.system.network.connect, network, password),
                       self.labels["connecting"].format(network["ssid"]), "wifi_done", refused)

    def _handle_popup_control(self, control: str) -> bool:
        """Vero se il comando riguarda la finestrella; LB e RB cambiano comunque sezione."""
        if self._keyboard:
            return self._handle_keyboard(control)
        popup = self._view().popup
        choices = [row.key for row in popup.rows if row.key]
        if control in ("previous_section", "next_section"):
            self._popup = ""
            return False
        if not choices and control != "back":
            return True     # si sta ancora cercando
        key = popup.rows[popup.selected].key
        if control in ("up", "down"):
            step = 1 if control == "down" else -1
            self._popup_key = choices[(choices.index(key) + step) % len(choices)]
            self._play("move", step > 0)
        elif control == "back":
            self._popup = ""
            self._play("back")
        elif control == "confirm" or self._popup == "mixer" and control in ("previous", "next"):
            # La riga scelta resta quella anche se l'elenco cambia nel frattempo.
            self._popup_key = key
            if key.startswith("wifi:"):
                self._choose_network(key.removeprefix("wifi:"))
                self._show()
                return True
            if key.startswith("bt:"):
                self._choose_device(key.removeprefix("bt:"))
                self._show()
                return True
            if self._popup in ("players", "dns"):
                self._popup = ""
            if control == "confirm":
                self._play("select")
            else:
                self._play("step", control == "next")
            self.worker.submit(self._perform, key, {
                "confirm": "mute", "previous": "down", "next": "up"}[control])
        elif control == "close_window" and self._popup == "bt_devices":
            self._popup_key = key
            self._forget_device(key.removeprefix("bt:"))
        self._show()
        return True

    # ------------------------------------------------------------ Bluetooth
    @staticmethod
    def _is_pad(device: dict) -> bool:
        return device["connected"] and device["icon"] == "sports_esports"

    def _sure(self, question: str, text: str) -> bool:
        """Falso la prima volta, e lo chiede; vero se si ripreme entro pochi secondi."""
        asked, until = self._asked
        if asked == question and time.monotonic() < until:
            self._asked = self._message = ("", 0.0)
            return True
        self._asked = (question, time.monotonic() + CONFIRM_SECONDS)
        self._play("error")
        self._notify(text, CONFIRM_SECONDS)
        return False

    def _device(self, path: str) -> dict:
        return next(item for item in self.data["bluetooth"]["devices"] if item["path"] == path)

    def _choose_device(self, path: str) -> None:
        device, bluetooth = self._device(path), self.system.bluetooth
        if not device["connected"]:
            self._play("select")
            self._wait_for(functools.partial(bluetooth.connect, device),
                           self.labels["bt_connecting"].format(device["name"]), "bt_done")
        # Scollegare il controller lascerebbe senza comandi: si chiede conferma.
        elif not self._is_pad(device) or self._sure(f"off:{path}", self.labels["bt_pad"]):
            self._play("select")
            self._wait_for(functools.partial(bluetooth.disconnect, device), "", "bt_gone")

    def _forget_device(self, path: str) -> None:
        device = self._device(path)
        if not device["paired"]:
            self._play("edge")
        elif self._sure(f"forget:{path}", self.labels["bt_forget"].format(
                device["name"], "□" if self.overlay_state.playstation else "X")):
            self._play("select")
            self._wait_for(functools.partial(self.system.bluetooth.forget,
                                             self.data["bluetooth"], device), "", "bt_forgotten")

    def _follow_scan(self) -> None:
        """Si cercano dispositivi solo con l'elenco aperto, e non durante un abbinamento."""
        busy = bool(self._waiting and self._waiting.is_alive())
        if not busy:
            self.system.bluetooth.scan(self.visible and self._popup == "bt_devices")

    def _set_visible(self, visible: bool) -> None:
        opening = visible and not self.visible
        self._popup, self._keyboard = "", None
        if visible:
            self._close_typing()
        if opening:
            self._read_preferences()   # suoni e tema possono essere appena cambiati
            called = time.monotonic() - self._called_at < CALLED_SECONDS
            self.section, self.selected = SECTIONS.index(self._called) if called else 0, 0
            self.mouse.set_active(False)
            self._message, self._confirm_until = ("", 0.0), 0.0
            self.state.view = self._view()
        if visible != self.visible:
            self._play("open" if visible else "close")
        super()._set_visible(visible)
        self.worker.submit(self._follow_blur)
        self.worker.submit(self._follow_scan)
        self.mouse.set_active(self._desk and not visible)
        if not visible and self._field and not self._typing:
            self.worker.submit(self._write_into, self._field)   # la password serve ancora
        if opening:
            self.worker.submit(self._refresh, True)
            self.worker.submit(self.system.take_preview)

    def _activate(self, index: int) -> None:
        tile = self._view().tiles[index]
        self._presses += 1
        self._show()
        if not tile.enabled:
            self._play("edge")
            if tile.disabled_reason:
                self._notify(self.labels[tile.disabled_reason])
        elif tile.action in self.POPUPS:
            self._popup, self._popup_key = tile.action, ""
            self._play("open")
            self._show()
            self.worker.submit(self._follow_scan)
        elif tile.action == "bt_power" and tile.active and any(
                map(self._is_pad, self.data["bluetooth"]["devices"])) and not self._sure(
                    "bt_power", self.labels["bt_pads"]):
            pass
        elif tile.action == "resume":
            self._set_visible(False)
        elif tile.action == "keyboard":
            self._type_here()
        elif (time.monotonic() >= self._confirm_until
              and (tile.action in CONFIRMED
                   or tile.action in CONFIRMED_IN_GAME and self.data.get("game")
                   or tile.action in MODS and not tile.active)):
            self._confirm_until = time.monotonic() + CONFIRM_SECONDS
            self._play("error")
            self._notify(self.labels["mods_warning" if tile.action in MODS else
                                     "close_warning" if self.data.get("game")
                                     else "confirm_hint"], CONFIRM_SECONDS)
        else:
            self._confirm_until = 0.0
            if tile.action not in SOUND_AFTER:
                self._play("select")
            self.worker.submit(self._perform, tile.action)

    # ------------------------------------------------------------ disegno
    def _view(self) -> View:
        now = time.monotonic()
        return build_view(self.labels, self.section, self.selected, self.data,
                          self._message[0] if now < self._message[1] else "",
                          self._confirm_until if now < self._confirm_until else 0.0,
                          self._presses, self._popup, self._popup_key, self._keyboard)

    def _show(self) -> None:
        with self._lock:
            if self.visible:
                self.state.update(view=self._view())

    def _notify(self, text: str, seconds: float = MESSAGE_SECONDS) -> None:
        self._message = (text, time.monotonic() + seconds)
        self._show()

    def _read_preferences(self) -> None:
        """Riprende tema, tasti e "Riduci movimento" dalle impostazioni del launcher."""
        settings = read_json(paths.DATA_FILE).get("settings")
        if isinstance(settings, dict):   # altrimenti il file e' in scrittura o assente
            state = self.overlay_state
            state.reduced = bool(settings.get("reduce_motion"))
            state.accent = str(settings.get("accent") or "")
            state.playstation = settings.get("glyphs") == "ps"
            self.sound.configure(settings)
            self._typing_allowed = settings.get("virtual_keyboard") is not False

    # ------------------------------------------------------------ controller come mouse
    def _on_raw_event(self, controller, event_type: int, code: int, value: int) -> None:
        if event_type == EV_KEY and code == BTN_MODE:
            self._guide_at = time.monotonic() if value else -COMBO_SECONDS
        self.mouse.event(controller, event_type, code, value)
        name = self._trigger(controller, event_type, code, value)
        if name and (self._keyboard or self._typing):
            with self._lock:
                if self._keyboard and self.visible:
                    self._handle_keyboard(name)
                elif self._typing:
                    self._handle_typing(name)

    def _grab_controller_after_render(self, controller) -> None:
        # Qui a disegnare e' FEYORA, non il gioco: il pad si prende subito, senza aspettare.
        self._grab_all(controller, True)
        super()._grab_controller_after_render(controller)

    def _grab_all(self, active, enabled: bool) -> None:
        # Mentre il controller fa da mouse i tasti non devono comunque arrivare al gioco.
        super()._grab_all(active, enabled or self._desk or bool(self._typing))

    def _grab_all_pads(self, enabled: bool) -> None:
        controllers = list(self.monitor.controllers.values())
        if controllers:
            self._grab_all(controllers[0], enabled)

    def _mouse_owner(self) -> int:
        """Il processo della finestra davanti, o la finestra stessa se non si conosce."""
        window, pid = self.system.front_window()
        # Quella per scegliere un file puo' essere di FEYORA, che altrove non vuole il mouse.
        return window if self.system.choosing_file() else pid or window

    def _follow_front(self) -> None:
        """Consegna i controller al puntatore nei programmi in cui serve."""
        owner = self._mouse_owner()
        if owner not in self._greeted and (self.system.discord_window.in_front()
                                           or self.system.player_in_front()
                                           or self.system.choosing_file()):
            # Discord, i lettori musicali e la scelta di un file non conoscono i controller: il
            # mouse parte acceso, poi decide l'utente.
            self._greeted.add(owner)
            self._mouse_for.add(owner)
        active = owner in self._mouse_for
        with self._lock:
            changed, self._desk = active != self._desk, active
            if changed and not self._field:
                self._close_typing()
            if (active or changed or self._typing) and not self.visible:
                self._grab_all_pads(active)     # anche quelli appena collegati
            self.mouse.set_active(active and not self.visible)
        self.mouse.report()     # la finestra davanti puo' essere cambiata
        if changed:
            self.overlay_state.toast(self._mouse_toast() if active else None)

    def _mouse_toast(self) -> Toast:
        labels = self.labels
        return Toast("mouse", labels["mouse_on"], keys=(
            ("LS", labels["key_pointer"]), ("A", labels["key_click"]),
            ("X", labels["key_right_click"]), ("Y", labels["key_enter"]),
            ("B", labels["key_esc"]),
            *([("MENU", labels["key_keyboard"])] if self._typing_allowed else ()),
            ("VIEW", labels["mouse_off"])), seconds=HELP_SECONDS)

    def _toggle_mouse(self) -> None:
        self._mouse_for ^= {self._mouse_owner()}
        self._close_from_worker()
        self._follow_front()

    def _leave_mouse(self) -> None:
        self._play("back")
        self._mouse_for.discard(self._mouse_owner())
        self._follow_front()

    def _end_window_now(self, window: int, force: bool, title: str) -> None:
        if force:
            self.system.force_close(window)
        elif not self.system.close_window(window):
            self._notify(self.labels["still_open"], 6)
            return
        self._notify(self.labels["window_closed"].format(title))

    def _enter_discord(self, launch: bool = True) -> None:
        """Porta Discord davanti; se e' sul desktop lo chiude li' e lo riapre qui."""
        window = self.system.discord_window
        self._greeted.clear()   # chi lo riapre lo vuole usare: il mouse si riaccende
        if launch and self.system.discord_place() == "desktop":
            self._close_from_worker()
            self.overlay_state.toast(Toast("headset_mic", "Discord", self.labels["moving"]))
            window.move_here()
        else:
            window.show(launch)
            self._close_from_worker()
        if window.wait_front(1):
            self._follow_front()
        else:
            self.overlay_state.toast(Toast("headset_mic", "Discord", self.labels["opening"]))

    def show_discord(self) -> None:
        """Richiesta arrivata da FEYORA, che ha gia' chiesto a Discord di mostrarsi."""
        self.worker.submit(self._from_launcher, False)

    def open_discord(self) -> None:
        """Pulsante Discord di FEYORA: qui si sa se spostarlo chiuderebbe una chiamata."""
        self.worker.submit(self._from_launcher, True)

    def open_player(self) -> None:
        """Pulsante della musica di FEYORA."""
        self.worker.submit(self._player_from_launcher)

    def _player_from_launcher(self) -> None:
        players = self.system.players
        player = players.current([item for item in players.open_players()
                                  if item["dedicated"]]) or players.favourite()
        try:
            if not player:
                raise OverlayError("no_player_app")
            text = self._start_player(player)
            self.overlay_state.toast(Toast("music_note", player["name"], text))
        except OverlayError as exc:
            logging.warning("Lettore non aperto: %s", exc)
            self.overlay_state.toast(Toast("music_note", self.labels["music"], self.labels.get(
                str(exc), self.labels["failed"])))

    def _start_player(self, player: dict) -> str:
        """Apre il lettore dietro a cio' che si sta usando; restituisce che cosa dire."""
        key, now = player.get("key") or player["id"], time.monotonic()
        if self._started[0] == key and now - self._started[1] < STARTED_SECONDS:
            return self.labels["player_behind"]     # premuto ancora: sta gia' arrivando
        place = self.system.start_player(key)
        if not place:
            self._started = (key, now)
            self.music.begin()
        return self.labels[f"player_{place or 'behind'}"]

    def _from_launcher(self, launch: bool) -> None:
        try:
            now = time.monotonic()
            if (launch and now >= self._move_until and self.system.discord_place() == "desktop"
                    and self.system.audio_devices()["in_call"]):
                self._move_until = now + MOVE_SECONDS
                self.overlay_state.toast(Toast("headset_mic", "Discord",
                                               self.labels["call_elsewhere"],
                                               seconds=MOVE_SECONDS))
            else:
                self._move_until = 0.0
                self._enter_discord(launch)
        except OverlayError as exc:
            logging.warning("Discord non mostrato: %s", exc)
            self.overlay_state.toast(Toast("headset_mic", "Discord", self.labels.get(
                str(exc), self.labels["failed"])))

    # ------------------------------------------------------------ tasti della tastiera
    def media_key(self, key: str) -> None:
        self.worker.submit(self._media_key, key)

    def _media_key(self, key: str) -> None:
        system, labels = self.system, self.labels
        if key in ("play", "next", "previous"):
            if system.players.current(system.players.open_players()):
                system.players.control({"previous": "Previous", "play": "PlayPause",
                                        "next": "Next"}[key])
            return
        microphone = key == "microphone"
        system.toggle_microphone() if microphone else system.change_volume(key)
        percent, muted = (system.microphone() if microphone else system.volume()) or (0, False)
        icon, silent = ("mic", "mic_off") if microphone else ("volume_up", "volume_off")
        self.overlay_state.toast(Toast(
            silent if muted else icon, labels["microphone" if microphone else "audio"],
            labels["muted"] if muted else f"{percent}%", seconds=1.5))
        self._refresh(False)

    # ------------------------------------------------------------ rete
    def on_network_change(self) -> None:
        self.worker.submit(self._check_network)

    def _check_network(self) -> None:
        online = self.system.network.online()
        if online == self._online:
            return
        self._online = online
        self._called_at = -CALLED_SECONDS if online else time.monotonic()
        self._called = "internet"
        icon, title = (("language", "online_again") if online else ("wifi_off", "offline"))
        if self.visible:
            self._notify(self.labels[title], 6)
            return
        self.overlay_state.toast(Toast(icon, self.labels[title], keys=() if online else (
            ("PS" if self.overlay_state.playstation else "GUIDE", self.labels["internet"]),)))

    # ------------------------------------------------------------ thread di lavoro
    def follow_launch(self, app: bool = False) -> None:
        """FEYORA ha appena avviato un gioco, oppure un'app."""
        self.worker.submit(self.launch.begin, app)
        if app:         # forse e' proprio quel client, stavolta da usare
            self.worker.submit(self.quiet.stop)
            self.worker.submit(self.music.stop)

    def forget_launch(self) -> None:
        """FEYORA apre un client perche' lo si usi: non va tenuto dietro."""
        self.worker.submit(self.launch.stop)
        self.worker.submit(self.quiet.stop)

    def keep_quiet(self) -> None:
        """FEYORA apre un client nascosto: le sue finestre non devono venire davanti."""
        self.worker.submit(self.quiet.begin)

    def _game_started(self, sure: bool) -> bool:
        accepted = self.system.game_started(sure)
        if accepted and self._called == "windows":      # il client non serve piu'
            self._called_at = -CALLED_SECONDS
        return accepted

    def _client_waiting(self, window: int) -> None:
        """Un client e' fermo dietro la schermata di avvio: si dice come raggiungerlo."""
        self._called_at, self._called = time.monotonic(), "windows"
        self.overlay_state.toast(Toast(
            "web_asset", self.system.x11.title(window) or self.labels["windows"],
            self.labels["client_waiting"], seconds=10,
            keys=(("PS" if self.overlay_state.playstation else "GUIDE", self.labels["windows"]),)))

    def _pause(self) -> float:
        if self.launch.active or self.quiet.active or self.music.active:
            return TICK_SECONDS
        return OSD_SECONDS if self.system.osd_level != "off" else 1

    def _follow_blur(self) -> None:
        """Il gioco si sfoca solo mentre il pannello e' aperto: costa un po' di GPU."""
        wanted = self.visible and time.monotonic() >= self._sharp_until
        if wanted != self._blurred:
            self._blurred = wanted
            self.system.blur(wanted)

    def _tick(self) -> None:
        if self.launch.active or self.quiet.active or self.music.active:
            self.music.tick()
            (self.launch if self.launch.active else self.quiet).tick()
            if time.monotonic() - self._osd_at < OSD_SECONDS:
                return
            self._osd_at = time.monotonic()
        self._update_osd()
        self._follow_blur()
        self._follow_scan()
        if time.monotonic() - self._watched_at < 0.9:
            return
        self._watched_at = time.monotonic()
        self._follow_front()
        self.system.watch()
        self._check_batteries()
        if self.visible:
            self._refresh(False)

    def _check_batteries(self) -> None:
        if self.visible or time.monotonic() - self._battery_at < BATTERY_SECONDS:
            return      # col pannello aperto la percentuale si vede gia'
        self._battery_at = time.monotonic()
        levels = self.system.controller_batteries()
        # Chi si ricarica, o cambia le pile, va avvisato di nuovo la prossima volta.
        self._warned = {name: limit for name, limit in self._warned.items()
                        if levels.get(name, 100) <= limit + 5}
        for name, percent in levels.items():
            limit = next((limit for limit in BATTERY_WARNINGS if percent <= limit), None)
            if limit is not None and limit < self._warned.get(name, 100):
                self._warned[name] = limit
                self._play("error")
                self.overlay_state.toast(Toast("battery_alert", self.labels["pad_low"],
                                               self.labels["pad_low_hint"].format(percent)))

    def _update_osd(self) -> None:
        # Sopra FEYORA il contatore coprirebbe l'intestazione: si vede solo mentre il
        # pannello e' aperto, per scegliere come mostrarlo.
        sample = self.system.osd_sample()
        if sample:
            self.overlay_state.update_osd(
                sample, not self.visible and self.system.launcher_in_front())
        elif self._osd_open:
            self.overlay_state.update_osd(None)
        self._osd_open = bool(sample)

    def _refresh(self, entering: bool) -> None:
        if not self.visible:
            return
        if entering:
            self._read_preferences()
        fresh = collect(self.system, SECTIONS[self.section], self.data, entering)
        fresh["mouse"] = self._mouse_owner() in self._mouse_for
        with self._lock:
            self.data = {**self.data, **fresh}
            if self._popup and not self._keyboard and not self._view().popup.rows:
                self._popup = ""   # l'ultima app ha smesso di suonare
        self._show()

    def _perform(self, action: str, detail: str = "") -> None:
        system, labels = self.system, self.labels
        kind, _colon, target = action.partition(":")
        try:
            if action in ("to_launcher", "to_game"):
                (system.show_launcher if action == "to_launcher" else system.show_game)()
                self.launch.chosen()
                self.quiet.stop()
                self._close_from_worker()
                self._follow_front()
            elif action == "close_game":
                self._notify(labels["closing"], 10)
                system.close_game()
                self._close_from_worker()
            elif action == "suspend":
                self._close_from_worker()   # al risveglio il gioco riprende subito
                system.power(action)
            elif action in ("power_off", "reboot"):
                self._notify(labels["going_down" if action == "power_off" else "restarting"], 30)
                system.power(action)
            elif action == "reboot_gnome":
                self._notify(labels["restarting"], 30)
                system.reboot_gnome()
            elif action == "reboot_eac":
                self._wait_for(system.reboot_eac, labels["eac_password"], "restarting")
            elif action == "gamemode":
                self._wait_for(system.enter_game_mode, labels[
                    "entering" if system.game_mode_installed() else "gamemode_password"],
                    "session_ready" if session.legacy() else "entering")
            elif action == "to_desktop":
                self._notify(labels["leaving"], 40)
                if system.game():
                    system.close_game()     # con calma, prima che sparisca lo schermo
                system.to_desktop()
            elif action == "screenshot":
                path = system.screenshot()
                self._play("shutter")
                self._notify(labels["saved"].format(path.replace(os.path.expanduser("~"), "~", 1)))
            elif action.startswith("volume_"):
                system.change_volume(action.removeprefix("volume_"))
                self._play("step", action == "volume_up")   # gia' al nuovo volume
            elif kind == "window":
                self.music.stop()       # forse si vuole proprio il lettore
                system.show_window(int(target))
                self.launch.chosen()
                self.quiet.stop()
                self._close_from_worker()
                self._follow_front()
            elif kind in ("close", "force"):
                self._end_window_now(int(target), kind == "force", detail)
            elif action == "mouse":
                self._toggle_mouse()
            elif action == "wifi_power":
                system.network.set_wifi(not self.data["network"]["wifi"])
                time.sleep(0.5)     # NetworkManager si aggiorna subito dopo
            elif action == "bt_power":
                status = self.data["bluetooth"]
                system.bluetooth.set_power(status, not status["on"])
            elif kind == "dns":
                if target != "custom":
                    system.network.set_dns(self.data["network"], target)
                    self._notify(labels["dns_changed"])
            elif action in MODS:
                self._switch_mod(self.data["mods"], action)
            elif action == "mod_menu":
                self._open_mod_menu()
            elif action == "microphone":
                system.toggle_microphone()
            elif kind == "device":
                system.set_default_device(target)
            elif kind == "app":
                self._change_app_volume(target, detail)
            elif action == "open_player":
                self._notify(self._start_player(self.data["favourite"]), 6)
            elif kind == "player":
                known = [*(self.data.get("players") or ()), *(
                    {**item, "key": item["id"]} for item in self.data.get("player_apps") or ())]
                chosen = next(item for item in known if item["key"] == target)
                system.players.choose(target)
                if not system.players.find(target):
                    self._notify(self._start_player(chosen), 6)
            elif action in ("previous", "play", "next"):
                system.players.control({"previous": "Previous", "play": "PlayPause",
                                      "next": "Next"}[action])
                time.sleep(0.15)   # il lettore aggiorna il titolo subito dopo
            elif action in ("osd_level", "osd_position"):
                system.next_osd(action.removeprefix("osd_"))
                self._update_osd()
            elif action == "fps_limit":
                system.next_fps_limit()
            elif action == "power":
                system.next_power_profile()
            elif action in ("vrr", "hdr"):
                if system.toggle_screen(action) and action == "hdr":
                    self._notify(labels["hdr_on_hint"], 6)
            elif action == "sharpness":
                system.next_sharpness()
                self._show_filter()
            elif action == "remember":
                remembered = system.toggle_remember()
                self._play("on" if remembered else "off")
                self._notify(labels["remembered" if remembered else "forgotten"])
            else:
                system.set_filter(action)
                self._show_filter()
            logging.info("Comando overlay eseguito: %s", action)
        except OverlayError as exc:
            logging.warning("Comando overlay non riuscito: %s (%s)", action, exc)
            self._play("error")
            self._notify(labels.get(str(exc), labels["failed"]))
        self._refresh(True)

    def _show_filter(self) -> None:
        """Finche' sfoca, Gamescope non applica i filtri: si sospende per far vedere la scelta."""
        self._sharp_until = time.monotonic() + SHARP_SECONDS
        self._follow_blur()

    def _switch_mod(self, state: dict, name: str) -> None:
        enable = not state[name]["on"]
        self._wait_for(functools.partial(self.system.mods.switch, state, name),
                       self.labels[f"{name}_wait"] if enable else "",
                       f"{name}_on" if enable else "mod_removed")

    def _open_mod_menu(self) -> None:
        """Il menu della mod si usa col mouse: lo accende insieme."""
        name = next(name for name in MODS if self.data["mods"][name]["on"])
        self.system.open_mod_menu(name)
        self._mouse_for.add(self._mouse_owner())
        self._close_from_worker()
        self._follow_front()

    def _wait_for(self, function, waiting: str, done: str, refused=lambda _error: None) -> None:
        """Password, reti e scaricamenti si fanno attendere: fuori dal thread di lavoro."""
        if self._waiting and self._waiting.is_alive():
            return

        def work():
            try:
                function()
                self._notify(self.labels[done], 30 if done in LAST_WORDS else 8)
            except OverlayError as exc:
                self._play("error")
                refused(str(exc))
                self._notify(self.labels.get(str(exc), self.labels["failed"]), 6)
            except Exception:
                logging.exception("Operazione dell’overlay non riuscita")
                self._notify(self.labels["failed"])
            self.worker.submit(self._refresh, True)
        self._notify(waiting, EAC_PASSWORD_SECONDS)
        self._waiting = threading.Thread(target=work, name="FeyoraAttesa", daemon=True)
        self._waiting.start()

    def _change_app_volume(self, name: str, change: str) -> None:
        nodes = next((item["ids"] for item in (self.data.get("devices") or {}).get("apps", ())
                      if item["name"] == name), ())
        if nodes:
            self.system.change_volume(change, *nodes)

    def _close_from_worker(self) -> None:
        with self._lock:
            self._set_visible(False)

    def stop(self) -> None:
        super().stop()
        self.worker.stop()
        self.mouse.stop()
        self.sound.stop()
        self.system.close()


def _lines(descriptor: int):
    """Le righe in arrivo. Con sys.stdin Python si bloccherebbe all'uscita dal programma."""
    rest = b""
    while chunk := os.read(descriptor, 4096):
        *lines, rest = (rest + chunk).split(b"\n")
        yield from lines


def _follow_remote(lines, mouse, requests=None) -> None:
    """I gesti del telefono, uno per riga: li manda il launcher, che ne ha gia' controllato
    la forma. `requests` sono invece le funzioni per gli avvisi del launcher stesso, per
    esempio quando avvia un gioco. Finisce insieme al launcher."""
    for line in lines:
        try:
            event = json.loads(line)
            if event["type"] in (requests or {}):
                requests[event["type"]]()
            else:
                mouse.remote(event)
        except Exception:
            logging.exception("Gesto del telecomando non eseguito")


def run(on_ready, language: str = "it") -> None:
    """Esegue l'overlay fino a SIGTERM. Solleva un'eccezione se non e' disponibile."""
    if session.legacy():
        os.environ["GDK_SCALE"] = "1"   # le misure sono in pixel, come quelle dei giochi
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    def schedule(function, *arguments):
        def once():
            function(*arguments)
            return False
        GLib.idle_add(once)

    connection, window, counter, game_system = X11, OverlayWindow, OsdWindow, GameSystem
    if session.legacy():
        from legacy_overlay import DesktopOsd, DesktopOverlay, DesktopSystem, connect_games
        from legacy_x11 import DesktopX11
        connection, window, counter, game_system = (DesktopX11, DesktopOverlay, DesktopOsd,
                                                    DesktopSystem)
        connect_games()
    state = _OverlayState(schedule)
    state.window, state.osd = window(state.mark_drawn), counter()
    os.environ.pop("GDK_SCALE", None)   # era per queste finestre, non per i programmi aperti da qui
    system = game_system(
        settings_path=os.path.join(paths.DATA_DIR, "overlay_games.json"),
        preferences_path=os.path.join(paths.DATA_DIR, "overlay_preferences.json"))
    host = _OverlayHost(state, system, language, mouse=PadMouse(connection()))
    services = session_services.start(host)
    network = NetworkWatch(host.on_network_change)
    threading.Thread(target=_follow_remote, args=(_lines(0), host.mouse, {
        "launch": host.follow_launch, "app": lambda: host.follow_launch(True),
        "client": host.forget_launch, "quiet": host.keep_quiet, "player": host.open_player,
        **{f"language {code}": functools.partial(host.speak, code)
           for code in translations.LANGUAGES}}),
                     name="FeyoraPhone", daemon=True).start()
    signal.signal(signal.SIGUSR1, lambda _signum, _frame: host.show_discord())
    signal.signal(signal.SIGUSR2, lambda _signum, _frame: host.open_discord())
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda _signum, _frame: Gtk.main_quit())
    # Python gestisce i segnali solo quando riprende il controllo dal ciclo GTK.
    GLib.timeout_add(250, lambda: True)
    logging.info("Overlay FEYORA attivo: %s", "sul desktop" if session.legacy() else "in Gamescope")
    try:
        on_ready()
        network.start()
        Gtk.main()
    finally:
        for service in services:
            service.close()
        network.stop()
        host.stop()
