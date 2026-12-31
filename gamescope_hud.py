"""Linux HUD host for the Gamescope and per-game graphics overlay."""
from __future__ import annotations

import json
import logging
import mmap
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import threading
import time

import host
import session


EV_KEY = 0x01
EV_ABS = 0x03
ABS_X = 0x00
ABS_Y = 0x01
ABS_Z = 0x02
ABS_RZ = 0x05
ABS_GAS = 0x09
ABS_BRAKE = 0x0A
ABS_HAT0X = 0x10
ABS_HAT0Y = 0x11
BTN_SOUTH = 0x130
BTN_EAST = 0x131
BTN_MODE = 0x13C
BTN_DPAD_UP = 0x220
BTN_DPAD_DOWN = 0x221
BTN_DPAD_LEFT = 0x222
BTN_DPAD_RIGHT = 0x223
BTN_NORTH = 0x133
BTN_WEST = 0x134
BTN_TL = 0x136
BTN_TR = 0x137
BTN_SELECT = 0x13A
BTN_START = 0x13B
BTN_THUMBL = 0x13D
BTN_THUMBR = 0x13E
_KEY_MAX = 0x2FF
_EVENT = struct.Struct("@llHHi")
_ABS_INFO = struct.Struct("@iiiiii")
_INPUT_ID = struct.Struct("@HHHH")
# I driver Sony e Nintendo usano BTN_NORTH/BTN_WEST per la posizione fisica.
# Quelli Xbox, Steam e generici seguono invece gli alias del kernel
# BTN_X (= BTN_NORTH) e BTN_Y (= BTN_WEST), cioe' l'etichetta del pulsante.
_POSITIONAL_VENDORS = {0x054C, 0x057E}
_HUD_STATE = struct.Struct("=IIII")
_HUD_MAGIC = 0x46594844
_STICK_DEADZONE = 0.5
_AXIS_REPEAT_DELAY = 0.4
_AXIS_REPEAT_INTERVAL = 0.12
# Entro questo tempo lo stesso comando da un altro pad e' la copia fatta da Steam Input.
_ECHO_SECONDS = 0.15
# Entro questo tempo si riconoscono gli eventi scritti da _Controller.
_WRITTEN_SECONDS = 0.2


def uses_overlay_window() -> bool:
    """Vero se l'overlay e' una finestra invece del renderer nel gioco."""
    return session.has_overlay()


def _ioctl(fd: int, request: int, argument=0, mutate: bool = False):
    import fcntl
    return fcntl.ioctl(fd, request, argument, mutate)


def _ioc(direction: int, kind: int, number: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (kind << 8) | number


def _eviocgname(size: int) -> int:
    return _ioc(2, ord("E"), 0x06, size)


def _eviocgbit(event_type: int, size: int) -> int:
    return _ioc(2, ord("E"), 0x20 + event_type, size)


def _eviocgid() -> int:
    return _ioc(2, ord("E"), 0x02, _INPUT_ID.size)


def _eviocgkey(size: int) -> int:
    return _ioc(2, ord("E"), 0x18, size)


def _eviocgrab() -> int:
    return _ioc(1, ord("E"), 0x90, struct.calcsize("i"))


def _eviocgabs(code: int) -> int:
    return _ioc(2, ord("E"), 0x40 + code, _ABS_INFO.size)


def _uses_label_layout(fd: int) -> bool:
    info = bytearray(_INPUT_ID.size)
    try:
        _ioctl(fd, _eviocgid(), info, True)
    except OSError:
        return True
    _bus, vendor, _product, _version = _INPUT_ID.unpack(info)
    return vendor not in _POSITIONAL_VENDORS


def _read_triggers(fd: int) -> dict[int, tuple[str, float]]:
    """{asse: ("lt" o "rt", valore oltre cui e' premuto)}; stanno su assi diversi da pad a pad."""
    for codes in ((ABS_BRAKE, ABS_GAS), (ABS_Z, ABS_RZ)):
        states = [_read_axis(fd, code) for code in codes]
        if all(state and state[1] >= 0 for state in states):
            return {code: (name, minimum + (maximum - minimum) * 0.4)
                    for name, code, (_value, minimum, maximum) in zip(("lt", "rt"), codes, states)}
    return {}


def _read_axis_ranges(fd: int) -> dict[int, tuple[int, int]]:
    ranges = {}
    for code in range(ABS_X, ABS_RZ + 1):
        state = _read_axis(fd, code)
        if state:
            ranges[code] = state[1:]
    return ranges


def _decode_axis_direction(
        event_type: int, code: int, value: int,
        axis_range: tuple[int, int] | None = None) -> str | None:
    if event_type != EV_ABS:
        return None
    if code == ABS_HAT0X:
        return "left" if value < 0 else "right" if value > 0 else None
    if code == ABS_HAT0Y:
        return "up" if value < 0 else "down" if value > 0 else None
    if code not in (ABS_X, ABS_Y):
        return None

    minimum, maximum = axis_range or (-32768, 32767)
    if maximum <= minimum:
        return None
    normalized = (value - (minimum + maximum) / 2) / ((maximum - minimum) / 2)
    if normalized <= -_STICK_DEADZONE:
        return "left" if code == ABS_X else "up"
    if normalized >= _STICK_DEADZONE:
        return "right" if code == ABS_X else "down"
    return None


def decode_controller_event(
        event_type: int, code: int, value: int,
        axis_range: tuple[int, int] | None = None) -> str | None:
    direction = _decode_axis_direction(event_type, code, value, axis_range)
    if direction:
        return "previous" if direction in ("up", "left") else "next"
    if event_type != EV_KEY or value == 0:
        return None
    if code == BTN_MODE and value == 1:
        return "toggle"
    if code in (BTN_DPAD_UP, BTN_DPAD_LEFT) and value in (1, 2):
        return "previous"
    if code in (BTN_DPAD_DOWN, BTN_DPAD_RIGHT) and value in (1, 2):
        return "next"
    if code == BTN_SOUTH and value == 1:
        return "confirm"
    if code == BTN_EAST and value == 1:
        return "back"
    return None


def decode_gamepad_action(
        event_type: int, code: int, value: int,
        axis_range: tuple[int, int] | None = None) -> str | None:
    direction = _decode_axis_direction(event_type, code, value, axis_range)
    if direction:
        return direction
    if event_type != EV_KEY or value == 0:
        return None
    directions = {
        BTN_DPAD_UP: "up",
        BTN_DPAD_DOWN: "down",
        BTN_DPAD_LEFT: "left",
        BTN_DPAD_RIGHT: "right",
    }
    if code in directions:
        return directions[code] if value in (1, 2) else None
    if value != 1:
        return None
    return {
        BTN_SOUTH: "a",
        BTN_EAST: "b",
        BTN_WEST: "x",
        BTN_NORTH: "y",
        BTN_TL: "lb",
        BTN_TR: "rb",
        BTN_SELECT: "select",
        BTN_START: "start",
        BTN_THUMBL: "l3",
        BTN_MODE: "guide",
    }.get(code)


class _SharedHudState:
    def __init__(self, path: str, create: bool = False):
        flags = os.O_RDWR | os.O_CLOEXEC
        if create:
            flags |= os.O_CREAT | os.O_TRUNC
        self.fd = os.open(path, flags, 0o600)
        if create:
            os.ftruncate(self.fd, _HUD_STATE.size)
        elif os.fstat(self.fd).st_size < _HUD_STATE.size:
            os.close(self.fd)
            raise RuntimeError("File di stato HUD Vulkan non valido.")
        self.mapping = mmap.mmap(self.fd, _HUD_STATE.size)
        if create:
            _HUD_STATE.pack_into(self.mapping, 0, _HUD_MAGIC, 0, 0, 0)
        elif _HUD_STATE.unpack_from(self.mapping)[0] != _HUD_MAGIC:
            self.close()
            raise RuntimeError("File di stato HUD Vulkan non riconosciuto.")

    def read(self) -> tuple[bool, int]:
        magic, visible, selected, _reserved = _HUD_STATE.unpack_from(self.mapping)
        if magic != _HUD_MAGIC:
            raise RuntimeError("File di stato HUD Vulkan corrotto.")
        return bool(visible), selected

    def read_rendered(self) -> bool:
        magic, _visible, _selected, rendered = _HUD_STATE.unpack_from(self.mapping)
        if magic != _HUD_MAGIC:
            raise RuntimeError("File di stato HUD Vulkan corrotto.")
        return bool(rendered)

    def update(self, visible: bool | None = None, selected: int | None = None) -> None:
        _magic, current_visible, current_selected, rendered = _HUD_STATE.unpack_from(
            self.mapping)
        if visible is not None and bool(visible) != bool(current_visible):
            rendered = 0
        _HUD_STATE.pack_into(
            self.mapping,
            0,
            _HUD_MAGIC,
            int(current_visible if visible is None else visible),
            current_selected if selected is None else selected,
            rendered,
        )

    def close(self) -> None:
        self.mapping.close()
        os.close(self.fd)


def _read_axis(fd: int, code: int) -> tuple[int, int, int] | None:
    """Valore attuale, minimo e massimo; None se il pad non ha quell'asse."""
    info = bytearray(_ABS_INFO.size)
    try:
        _ioctl(fd, _eviocgabs(code), info, True)
    except OSError:
        return None
    value, minimum, maximum = _ABS_INFO.unpack(info)[:3]
    return (value, minimum, maximum) if maximum > minimum else None


class _Controller:
    def __init__(self, path: str, name: str, fd: int):
        self.path = path
        self.name = name
        self.fd = fd
        self.grabbed = False
        self.label_layout = _uses_label_layout(fd)
        self.axis_ranges = _read_axis_ranges(fd)
        self.triggers = _read_triggers(fd)
        self.axis_actions: dict[int, str] = {}
        self.axis_repeat_at: dict[int, float] = {}
        self.pushed: set[int] = set()       # levette gia' inclinate quando il pad e' stato preso
        self._guide_held = False
        self._written: dict[tuple, float] = {}

    def grab(self, enabled: bool) -> None:
        """Toglie il pad agli altri programmi, o glielo restituisce.

        Chi lo stava usando non vedrebbe piu' il rilascio di cio' che era premuto: il
        personaggio continuerebbe a correre e Steam crederebbe tenuto il tasto Guida,
        leggendo come combinazioni i comandi successivi.
        """
        if self.grabbed == enabled:
            return
        if enabled:
            self._release_everything()
        _ioctl(self.fd, _eviocgrab(), int(enabled))
        self.grabbed = enabled
        if not enabled and self._guide_held:
            # Solo adesso: una pressione breve farebbe aprire anche l'overlay di Steam. Per il
            # kernel il tasto e' gia' libero e il rilascio passa solo dopo una pressione.
            self._guide_held = False
            self._write([(EV_KEY, BTN_MODE, 1)])
            self._write([(EV_KEY, BTN_MODE, 0)])

    def _release_everything(self) -> None:
        keys = bytearray((_KEY_MAX + 8) // 8)
        axes = {}
        try:
            _ioctl(self.fd, _eviocgkey(len(keys)), keys, True)
            for code in (*self.axis_ranges, ABS_GAS, ABS_BRAKE, ABS_HAT0X, ABS_HAT0Y):
                axes[code] = _read_axis(self.fd, code)
        except OSError:
            return
        held = [code for code in (*range(BTN_SOUTH, 0x140), *range(BTN_DPAD_UP, BTN_DPAD_RIGHT + 1))
                if keys[code // 8] & (1 << (code % 8))]
        self._guide_held = BTN_MODE in held
        events = [(EV_KEY, code, 0) for code in held if code != BTN_MODE]
        self.pushed.clear()
        for code, state in axes.items():
            if not state:
                continue
            value, minimum, maximum = state
            # I grilletti riposano al minimo; Z e RZ lo sono solo dove mancano GAS e BRAKE.
            trigger = code in (ABS_GAS, ABS_BRAKE) or (
                code in (ABS_Z, ABS_RZ) and minimum >= 0 and not axes[ABS_GAS])
            rest = minimum if trigger else (minimum + maximum + 1) // 2
            if abs(value - rest) > (maximum - minimum) * 0.1:
                events.append((EV_ABS, code, rest))
                self.pushed.add(code)
                self.axis_actions.pop(code, None)
                self.axis_repeat_at.pop(code, None)
        self._write(events)

    def _write(self, events: list[tuple[int, int, int]]) -> None:
        """Gli eventi scritti raggiungono chiunque legga il pad, FEYORA compresa."""
        if not events:
            return
        until = time.monotonic() + _WRITTEN_SECONDS
        self._written.update((event, until) for event in events)
        try:
            os.write(self.fd, b"".join(_EVENT.pack(0, 0, *event)
                                       for event in (*events, (0, 0, 0))))
        except OSError as exc:      # aperto in sola lettura
            logging.debug("Pad non riportato a riposo: %s", exc)

    def wrote(self, event_type: int, code: int, value: int) -> bool:
        return time.monotonic() < self._written.pop((event_type, code, value), 0.0)


class _ControllerMonitor:
    def __init__(self, callback, decoder=decode_controller_event,
                 on_connected=None, on_disconnected=None, on_event=None):
        self.callback = callback
        self.on_event = on_event    # riceve ogni evento, prima della decodifica
        self.decoder = decoder
        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="FeyoraGamescopeInput", daemon=True)
        self.controllers: dict[str, _Controller] = {}
        self._latest: dict[str, tuple[_Controller, float]] = {}

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=2)
        for controller in self.controllers.values():
            try:
                controller.grab(False)
            except OSError:
                pass
            try:
                os.close(controller.fd)
            except OSError:
                pass
        self.controllers.clear()

    @staticmethod
    def _is_gamepad(fd: int) -> tuple[bool, str]:
        name_buffer = bytearray(256)
        _ioctl(fd, _eviocgname(len(name_buffer)), name_buffer, True)
        name = bytes(name_buffer).split(b"\0", 1)[0].decode("utf-8", errors="replace")
        key_buffer = bytearray((_KEY_MAX + 8) // 8)
        _ioctl(fd, _eviocgbit(EV_KEY, len(key_buffer)), key_buffer, True)

        def has_key(code: int) -> bool:
            return bool(key_buffer[code // 8] & (1 << (code % 8)))

        has_gamepad_button = any(has_key(code) for code in range(0x130, 0x140))
        return has_gamepad_button and has_key(BTN_MODE), name

    @staticmethod
    def _open(path: str) -> int:
        try:
            return os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        except PermissionError:
            return os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)

    def _discover(self) -> None:
        for entry in Path("/sys/class/input").glob("event*"):
            device_path = f"/dev/input/{entry.name}"
            if device_path in self.controllers:
                continue
            try:
                fd = self._open(device_path)
            except OSError:
                continue
            try:
                is_gamepad, name = self._is_gamepad(fd)
            except OSError:
                os.close(fd)
                continue
            if is_gamepad:
                controller = _Controller(device_path, name, fd)
                self.controllers[device_path] = controller
                logging.info("HUD controller rilevato: %s (%s)", name, device_path)
                if self.on_connected:
                    self.on_connected(controller)
            else:
                os.close(fd)

    def _run(self) -> None:
        next_discovery = 0.0
        while not self.stop_event.is_set():
            if time.monotonic() >= next_discovery:
                self._discover()
                next_discovery = time.monotonic() + 1.0
            controllers = list(self.controllers.values())
            if not controllers:
                self.stop_event.wait(1)
                continue
            try:
                readable, _, _ = select.select([item.fd for item in controllers], [], [], 0.25)
            except (OSError, ValueError):
                continue
            for controller in controllers:
                if controller.fd not in readable:
                    continue
                try:
                    data = os.read(controller.fd, _EVENT.size * 32)
                except BlockingIOError:
                    continue
                except OSError:
                    self._remove(controller)
                    continue
                if not data:
                    self._remove(controller)
                    continue
                for offset in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
                    _, _, event_type, code, value = _EVENT.unpack_from(data, offset)
                    self._dispatch_event(controller, event_type, code, value)
            self._repeat_axis_actions(controllers, time.monotonic())

    def _dispatch_event(self, controller: _Controller, event_type: int,
                        code: int, value: int) -> None:
        if controller.wrote(event_type, code, value):
            return
        if event_type == EV_KEY and controller.label_layout:
            code = {BTN_NORTH: BTN_WEST, BTN_WEST: BTN_NORTH}.get(code, code)
        if self.on_event:
            self.on_event(controller, event_type, code, value)
        axis_range = controller.axis_ranges.get(code)
        control = self.decoder(event_type, code, value, axis_range)
        if event_type == EV_ABS and code in (
                ABS_X, ABS_Y, ABS_HAT0X, ABS_HAT0Y):
            if code in controller.pushed:
                if control is None:
                    controller.pushed.discard(code)
                return      # era inclinata per il gioco, non per scegliere
            if control is None:
                controller.axis_actions.pop(code, None)
                controller.axis_repeat_at.pop(code, None)
            else:
                if controller.axis_actions.get(code) == control:
                    return
                controller.axis_actions[code] = control
                controller.axis_repeat_at[code] = (
                    time.monotonic() + _AXIS_REPEAT_DELAY)
        if control:
            self._send(control, controller)

    def _send(self, control: str, controller: _Controller) -> None:
        """Steam Input duplica il pad fisico con uno virtuale: ogni comando vale una volta."""
        latest, sent_at = self._latest.get(control, (controller, 0.0))
        now = time.monotonic()
        if latest is not controller and now - sent_at < _ECHO_SECONDS:
            return
        self._latest[control] = (controller, now)
        self.callback(control, controller)

    def _repeat_axis_actions(self, controllers: list[_Controller], now: float) -> None:
        for controller in controllers:
            for code, control in tuple(controller.axis_actions.items()):
                if now >= controller.axis_repeat_at.get(code, float("inf")):
                    self._send(control, controller)
                    controller.axis_repeat_at[code] = now + _AXIS_REPEAT_INTERVAL

    def _remove(self, controller: _Controller) -> None:
        self.controllers.pop(controller.path, None)
        controller.axis_actions.clear()
        controller.axis_repeat_at.clear()
        if self.on_disconnected:
            self.on_disconnected(controller)
        try:
            controller.grab(False)
        except OSError:
            pass
        try:
            os.close(controller.fd)
        except OSError:
            pass


class GamescopeGamepadBridge:
    def __init__(self, window):
        self.window = window
        self.monitor = _ControllerMonitor(
            self._on_action,
            decoder=decode_gamepad_action,
            on_connected=self._on_connected,
            on_disconnected=self._on_disconnected,
        )
        self._started = False
        self._logged_action = False
        self._x11 = None
        self._lock = threading.Lock()

    def start(self, *_args) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            self.monitor.start()

    def stop(self) -> None:
        with self._lock:
            if not self._started:
                return
            self._started = False
        self.monitor.stop()

    def _evaluate(self, script: str) -> bool:
        try:
            self.window.evaluate_js(script)
            return True
        except Exception:
            logging.exception("Impossibile inoltrare l’input gamepad a FEYORA")
            return False

    def _on_connected(self, controller: _Controller) -> None:
        self._evaluate(
            "window.GamepadManager && window.GamepadManager.setNativeController("
            f"{json.dumps(controller.name)});"
        )

    def _on_disconnected(self, _controller: _Controller) -> None:
        self._evaluate(
            "window.GamepadManager && window.GamepadManager.setNativeController(null);"
        )

    def _launcher_is_active(self) -> bool:
        """Falso mentre davanti c'e' un gioco: i tasti sono suoi, non di FEYORA."""
        native = getattr(self.window, "native", None)
        if native is None:
            return True
        try:
            if uses_overlay_window():
                # GTK a volte non si accorge del cambio di finestra; X11 lo sa sempre.
                if self._x11 is None:
                    self._x11 = False       # se il collegamento fallisce non si riprova
                    if session.legacy():
                        from legacy_x11 import DesktopX11 as X11
                    else:
                        from gamescope_system import X11
                    self._x11 = X11()
                focused = self._x11 and self._x11.front()
                if focused:
                    return focused == native.get_window().get_xid()
            return bool(native.is_active())
        except Exception:
            return True

    def _on_action(self, action: str, _controller: _Controller) -> None:
        if not self._launcher_is_active():
            return
        if action == "guide" and uses_overlay_window():
            return  # l'overlay compare anche sopra il launcher
        forwarded = self._evaluate(
            "window.GamepadManager && window.GamepadManager.handleAction("
            f"{json.dumps(action)},true);"
        )
        if forwarded and not self._logged_action:
            self._logged_action = True
            logging.info("Input gamepad nativo inoltrato a FEYORA: %s", action)


class GamescopeHudManager:
    def __init__(self, controller_combo: str = "guide"):
        self.controller_combo = controller_combo
        self.language = "it"
        self.server = ""        # indirizzo e cookie con cui l'overlay chiede gli amici
        self.process: subprocess.Popen | None = None
        self.state: _SharedHudState | None = None
        self._lock = threading.RLock()

    def configure(self, changes: dict) -> None:
        combo = changes.get("hud_controller_combo", self.controller_combo)
        if combo != "guide":
            raise ValueError("Su Linux l’HUD Gamescope si attiva con il tasto Guida.")
        with self._lock:
            self.controller_combo = combo
            if self.process and self.process.poll() is None:
                self.stop()
                self.start()

    def set_enabled(self, enabled: bool, mode: str | None = None) -> None:
        if enabled:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        with self._lock:
            if self.process and self.process.poll() is None:
                return
            runtime_dir = host.runtime_directory()
            if not runtime_dir:
                raise RuntimeError("La sessione desktop Linux non espone XDG_RUNTIME_DIR.")

            state_path = os.environ.get("FEYORA_HUD_STATE_PATH") or os.path.join(
                runtime_dir, "feyora-vulkan-hud-state")
            os.environ["FEYORA_HUD_STATE_PATH"] = state_path
            state = _SharedHudState(state_path, create=True)
            self.state = state
            try:
                read_fd, write_fd = os.pipe()
            except Exception:
                self.stop()
                raise
            env = os.environ.copy()
            env["FEYORA_HUD_READY_FD"] = str(write_fd)
            env["FEYORA_HUD_CONTROLLER"] = self.controller_combo
            env["FEYORA_HUD_LANGUAGE"] = self.language
            env["FEYORA_SERVER"] = self.server
            if getattr(sys, "frozen", False):
                command = [sys.executable, "--feyora-gamescope-hud"]
            else:
                main_script = os.path.join(os.path.dirname(__file__), "main.py")
                command = [sys.executable, main_script, "--feyora-gamescope-hud"]
            try:
                self.process = subprocess.Popen(
                    command, env=env, close_fds=True, pass_fds=(write_fd,),
                    stdin=subprocess.PIPE, text=True, encoding="utf-8")
                os.close(write_fd)
                write_fd = -1
                readable, _, _ = select.select([read_fd], [], [], 8)
                ready = bool(readable and os.read(read_fd, 16) == b"ready")
            except Exception:
                self.stop()
                raise
            finally:
                if write_fd >= 0:
                    os.close(write_fd)
                os.close(read_fd)
            if not ready:
                self.stop()
                raise RuntimeError("L’host dell’HUD Gamescope non è riuscito ad avviarsi.")
            logging.info("HUD Linux avviato: pid=%s", self.process.pid)

    def has_overlay(self) -> bool:
        """Vero se c'e' l'overlay: mostra Discord dentro FEYORA e muove il puntatore."""
        with self._lock:    # durante l'avvio aspetta che l'overlay sia pronto
            return uses_overlay_window() and bool(self.process and self.process.poll() is None)

    def show_discord(self) -> None:
        self.process.send_signal(signal.SIGUSR1)

    def open_discord(self) -> None:
        self.process.send_signal(signal.SIGUSR2)

    def remote(self, event: dict) -> None:
        """Passa all'overlay un gesto del telefono: e' lui a disegnare il puntatore."""
        with self._lock:
            if not self.has_overlay():
                raise RuntimeError("L’overlay di FEYORA non è attivo.")
            self.process.stdin.write(json.dumps(event) + "\n")
            self.process.stdin.flush()

    def stop(self) -> None:
        with self._lock:
            if self.state:
                self.state.update(visible=False)
            process = self.process
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            if process and process.stdin:
                process.stdin.close()
            self.process = None
            if self.state:
                self.state.close()
                self.state = None


class _GamescopeHudHost:
    ACTIONS = ("volume down", "mute", "volume up", "resume game")
    RENDER_TIMEOUT_SECONDS = 0.5
    # Steam Input duplica il pad fisico con uno virtuale: lo stesso tasto Guida
    # puo' arrivare due volte e richiuderebbe subito il pannello.
    DUPLICATE_TOGGLE_SECONDS = 0.3

    DECODER = staticmethod(decode_controller_event)

    def __init__(self, state: _SharedHudState):
        self.state = state
        self.active_controller: _Controller | None = None
        self._last_toggle: tuple[_Controller | None, float] = (None, 0.0)
        self.visible, self.selected = state.read()
        self._lock = threading.RLock()
        self.monitor = _ControllerMonitor(self._on_controller_event, decoder=self.DECODER,
                                          on_event=self._on_raw_event,
                                          on_connected=self._on_connected)
        self.monitor.start()

    def _on_connected(self, controller: _Controller) -> None:
        """Il pad virtuale di Steam puo' nascere a pannello gia' aperto."""
        with self._lock:
            if self.visible and self.active_controller:
                self._grab(controller, True)

    def _on_raw_event(self, controller: _Controller, event_type: int, code: int,
                      value: int) -> None:
        """Ogni movimento dei controller, anche a pannello chiuso."""

    def _on_controller_event(self, control: str, controller: _Controller) -> None:
        self._handle_control(control, controller)

    def _handle_control(self, control: str, controller: _Controller) -> None:
        with self._lock:
            if control == "toggle":
                last_controller, last_time = self._last_toggle
                if (last_controller not in (None, controller)
                        and time.monotonic() - last_time < self.DUPLICATE_TOGGLE_SECONDS):
                    return
                if self.visible:
                    self._set_visible(False)
                else:
                    self.active_controller = controller
                    self._set_visible(True)
                    self._grab_controller_after_render(controller)
                self._last_toggle = (controller, time.monotonic())
            elif self.visible and self.state.read_rendered():
                # Da qualunque pad: quello che ha aperto il pannello puo' essere la copia di
                # Steam, che tace appena il pad vero e' riservato, o essersi ricollegato.
                self._handle_panel_control(control)

    def _handle_panel_control(self, control: str) -> None:
        if control == "previous":
            self.selected = (self.selected - 1) % len(self.ACTIONS)
            self.state.update(selected=self.selected)
        elif control == "next":
            self.selected = (self.selected + 1) % len(self.ACTIONS)
            self.state.update(selected=self.selected)
        elif control == "confirm":
            self._activate(self.selected)
        elif control == "back":
            self._set_visible(False)

    def _set_visible(self, visible: bool) -> None:
        self.visible = visible
        self.state.update(visible=visible)
        if not visible:
            if self.active_controller:
                self._grab_all(self.active_controller, False)
            self.active_controller = None

    def _grab_all(self, active: _Controller, enabled: bool) -> None:
        """Include i pad virtuali, altrimenti il gioco riceverebbe comunque i tasti."""
        others = [item for item in list(self.monitor.controllers.values()) if item is not active]
        for controller in (active, *others):
            self._grab(controller, enabled)

    @staticmethod
    def _grab(controller: _Controller, enabled: bool) -> None:
        try:
            controller.grab(enabled)
        except OSError as exc:
            logging.warning("Controllo esclusivo del pad non modificato: %s", exc)

    def _grab_controller_after_render(self, controller: _Controller) -> None:
        deadline = time.monotonic() + self.RENDER_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if not self.state.read()[0] or self.active_controller is not controller:
                return
            if self.state.read_rendered():
                self._grab_all(controller, True)
                return
            time.sleep(0.01)
        # Senza un gioco che lo disegna la richiesta va annullata, altrimenti il
        # pannello comparirebbe da solo all'avvio del gioco successivo.
        self._set_visible(False)
        logging.warning(
            "Nessun gioco ha disegnato l’HUD; controller lasciato all’app attiva.")

    def _activate(self, index: int) -> None:
        if index == 3:
            self._set_visible(False)
            return
        commands = (
            ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
            ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"],
            ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"],
        )
        try:
            result = host.run(commands[index], capture_output=True, text=True, check=False)
        except FileNotFoundError:
            logging.warning("wpctl non installato: controlli audio HUD non disponibili.")
            return
        if result.returncode:
            detail = result.stderr.strip() or "operazione audio non riuscita"
            logging.warning("Comando audio HUD fallito: %s", detail[:160])
        else:
            logging.info("Comando audio HUD eseguito: %s", self.ACTIONS[index])

    def stop(self) -> None:
        with self._lock:
            self._set_visible(False)
        self.monitor.stop()


def _signal_ready() -> None:
    ready_fd = int(os.environ["FEYORA_HUD_READY_FD"])
    os.write(ready_fd, b"ready")
    os.close(ready_fd)


def run_host() -> int:
    if uses_overlay_window():
        import gamescope_overlay
        gamescope_overlay.run(_signal_ready, os.environ.get("FEYORA_HUD_LANGUAGE", "it"))
        return 0
    state_path = os.environ.get("FEYORA_HUD_STATE_PATH")
    if os.name != "posix" or not state_path:
        raise RuntimeError("L’host HUD richiede un percorso di stato condiviso.")
    state = _SharedHudState(state_path)
    host = None
    ready_fd = None
    try:
        host = _GamescopeHudHost(state)
        stop_event = threading.Event()
        signal.signal(signal.SIGTERM, lambda _signum, _frame: stop_event.set())
        signal.signal(signal.SIGINT, lambda _signum, _frame: stop_event.set())
        ready_fd = int(os.environ["FEYORA_HUD_READY_FD"])
        os.write(ready_fd, b"ready")
        os.close(ready_fd)
        ready_fd = None
        stop_event.wait()
    finally:
        try:
            if ready_fd is not None:
                os.close(ready_fd)
        finally:
            try:
                if host is not None:
                    host.stop()
            finally:
                state.close()
    return 0
