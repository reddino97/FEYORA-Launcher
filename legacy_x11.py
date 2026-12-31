"""FEYORA Legacy: finestre, fotogrammi, mouse e catture sul desktop, senza Gamescope.

Prende il posto di cio' che gamescope_windows.py e gamescope_osd.py chiedono a Gamescope. Su
GNOME i giochi sono finestre X11 anche con Wayland (Xwayland), e il desktop ne pubblica
l'elenco e quella davanti; le finestre solo Wayland invece non si vedono da qui.
"""
from __future__ import annotations

import collections
import ctypes
import fcntl
import functools
import logging
import os
import select
import struct
import threading
import time

import gamescope_osd as osd
from gamescope_media import OverlayError
from gamescope_windows import HOLD_SECONDS, X11, Windows, _ClientMessage


class VirtualMouse:
    """Mouse e tastiera creati col modulo uinput del kernel.

    Su GNOME con Wayland i movimenti finti di X11 (XTEST) aspettano un permesso a ogni
    sessione. Le regole di Steam per i controller danno gia' accesso a /dev/uinput.
    """

    EVENT, SETUP = struct.Struct("@llHHi"), struct.Struct("@HHHH80sI")
    SET_EVENT, SET_KEY, SET_AXIS = 0x40045564, 0x40045565, 0x40045566
    DEV_SETUP, DEV_CREATE = 0x405C5503, 0x5501
    KEY, REL, REL_X, REL_Y, REL_WHEEL = 1, 2, 0, 1, 8
    BUTTONS = {1: 0x110, 3: 0x111}
    WHEEL = {4: 1, 5: -1}
    SHIFT, ALT_GR = 42, 100

    def __init__(self, path: str = "/dev/uinput"):
        self._lock = threading.Lock()
        self._fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            for request, values in ((self.SET_EVENT, (self.KEY, self.REL)),
                                    (self.SET_KEY, (*range(1, 249), *self.BUTTONS.values())),
                                    (self.SET_AXIS, (self.REL_X, self.REL_Y, self.REL_WHEEL))):
                for value in values:
                    fcntl.ioctl(self._fd, request, value)
            fcntl.ioctl(self._fd, self.DEV_SETUP, self.SETUP.pack(
                0x06, 0, 0, 1, b"FEYORA Mouse gamepad", 0))      # 0x06 = BUS_VIRTUAL
            fcntl.ioctl(self._fd, self.DEV_CREATE)
        except OSError:
            os.close(self._fd)
            raise

    def _send(self, *events: tuple[int, int, int]) -> None:
        with self._lock:
            os.write(self._fd, b"".join(self.EVENT.pack(0, 0, *event)
                                        for event in (*events, (0, 0, 0))))

    def move(self, x: int, y: int) -> None:
        self._send((self.REL, self.REL_X, x), (self.REL, self.REL_Y, y))

    def button(self, number: int, pressed: bool) -> None:
        """I numeri sono quelli di X11: 4 e 5 sono gli scatti della rotella."""
        if number in self.BUTTONS:
            self._send((self.KEY, self.BUTTONS[number], int(pressed)))
        elif pressed:
            self._send((self.REL, self.REL_WHEEL, self.WHEEL[number]))

    def tap(self, code: int, *modifiers: int) -> None:
        for key in modifiers:
            self._send((self.KEY, key, 1))
        self._send((self.KEY, code, 1))
        time.sleep(HOLD_SECONDS)
        for key in (code, *reversed(modifiers)):
            self._send((self.KEY, key, 0))


@functools.cache
def virtual_mouse() -> VirtualMouse | None:
    """Uno solo per tutto l'overlay; None se il computer non lo permette."""
    try:
        return VirtualMouse()
    except OSError as exc:
        logging.warning("Mouse virtuale non disponibile, uso XTEST: %s", exc)
        return None


class _Image(ctypes.Structure):
    """La prima parte di XImage."""
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("offset", ctypes.c_int),
                ("format", ctypes.c_int), ("data", ctypes.c_void_p), ("order", ctypes.c_int * 4),
                ("depth", ctypes.c_int), ("stride", ctypes.c_int), ("bits", ctypes.c_int)]


class _Cookie(ctypes.Structure):
    _fields_ = [("sequence", ctypes.c_uint)]


class DesktopX11(X11):
    """Lo schermo X11 del desktop."""

    FRONT = "_NET_ACTIVE_WINDOW"
    # Il desktop accelera i movimenti rapidi: si parte da piu' piano.
    POINTER_SHARE = 2 / 3

    def __init__(self):
        super().__init__()
        self.lib.XGetImage.restype = ctypes.POINTER(_Image)
        self.lib.XGetImage.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int)
        self._resources = self._connect_resources()

    # ------------------------------------------------------------ finestre
    @staticmethod
    def _connect_resources():
        """Per chiedere a X11 di chi e' una finestra: (libreria, collegamento) o None."""
        try:
            xcb, library = ctypes.CDLL("libxcb.so.1"), ctypes.CDLL("libxcb-res.so.0")
        except OSError as exc:
            logging.warning("Processi delle finestre letti da _NET_WM_PID: %s", exc)
            return None
        xcb.xcb_connect.restype = ctypes.c_void_p
        library.xcb_res_query_client_ids.argtypes = (ctypes.c_void_p, ctypes.c_uint32,
                                                     ctypes.c_void_p)
        library.xcb_res_query_client_ids.restype = _Cookie
        library.xcb_res_query_client_ids_reply.argtypes = (ctypes.c_void_p, _Cookie,
                                                           ctypes.c_void_p)
        library.xcb_res_query_client_ids_reply.restype = ctypes.c_void_p
        connection = xcb.xcb_connect(None, None)
        return (library, connection) if not xcb.xcb_connection_has_error(
            ctypes.c_void_p(connection)) else None

    def pid(self, window: int) -> int:
        """Il processo della finestra, 0 se non si conosce.

        _NET_WM_PID lo scrive il programma, e in un Flatpak e' il numero dentro la sandbox.
        """
        if self._resources:
            library, connection = self._resources
            reply = library.xcb_res_query_client_ids_reply(
                connection, library.xcb_res_query_client_ids(
                    connection, 1, (ctypes.c_uint32 * 2)(window, 2)), None)   # 2 = PID
            if reply:
                try:
                    # Intestazione di 32 byte, con quante risposte; poi finestra, tipo, byte, PID.
                    if ctypes.c_uint32.from_address(reply + 8).value:
                        return ctypes.c_uint32.from_address(reply + 44).value
                finally:
                    self.lib.XFree(ctypes.c_void_p(reply))
        return next(iter(self.cardinals("_NET_WM_PID", window)), 0)

    def opened(self) -> list[int]:
        """Le finestre dei programmi, da quella piu' in alto; non la scrivania e i pannelli."""
        hidden = {self.atom(f"_NET_WM_WINDOW_TYPE_{name}") for name in ("DESKTOP", "DOCK")}
        return [window for window in reversed(self.cardinals("_NET_CLIENT_LIST_STACKING"))
                if hidden.isdisjoint(self.cardinals("_NET_WM_WINDOW_TYPE", window))]

    def activate(self, window: int) -> None:
        """La porta davanti, anche se era ridotta a icona."""
        event = _ClientMessage(type=33, window=window, message=self.atom(self.FRONT), format=32)
        event.data[0] = 2       # come da una barra delle applicazioni: lo ha chiesto l'utente
        self.lib.XSendEvent(self.display, self.root, 0, 1 << 20 | 1 << 19, ctypes.byref(event))
        self.lib.XSync(self.display, 0)

    def capture(self, window: int, path: str) -> None:
        """Salva in PNG il contenuto della finestra, senza cio' che le sta sopra."""
        import cairo
        size = self.size(window) if window else None
        image = size and self.lib.XGetImage(self.display, window, 0, 0, *size, 0xFFFFFFFF, 2)
        if not image:
            raise OverlayError("failed")
        try:
            data = image.contents
            if data.bits != 32 or data.depth not in (24, 32):
                raise OverlayError("failed")
            pixels = bytearray(ctypes.string_at(data.data, data.stride * data.height))
            cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_RGB24, data.width, data.height,
                                               data.stride).write_to_png(path)
        finally:
            self.lib.XFree(image.contents.data)
            self.lib.XFree(image)

    # ------------------------------------------------------------ mouse e tastiera
    def center_pointer(self) -> int:
        if not virtual_mouse():
            return super().center_pointer()
        return round((self.size() or (1920, 1080))[1] * self.POINTER_SHARE)

    def move_pointer(self, x: int, y: int) -> None:
        mouse = virtual_mouse()
        mouse.move(x, y) if mouse else super().move_pointer(x, y)

    def fake_button(self, button: int, pressed: bool) -> None:
        mouse = virtual_mouse()
        mouse.button(button, pressed) if mouse else super().fake_button(button, pressed)

    def _tap(self, test, code: int) -> None:
        mouse = virtual_mouse()
        if mouse and code > 8:
            mouse.tap(code - 8)     # X11 numera i tasti da 8 in poi
        elif not mouse:
            super()._tap(test, code)

    def fake_text(self, character: str) -> None:
        mouse = virtual_mouse()
        if not mouse:
            super().fake_text(character)
            return
        found = self._shortcut(self.keysym(character))
        if found:
            mouse.tap(*found)
        else:
            logging.info("Carattere assente dalla tastiera impostata nel desktop")

    def _shortcut(self, keysym: int) -> tuple[int, ...] | None:
        """(tasto, modificatori) che scrivono il simbolo con la tastiera scelta nel desktop."""
        # Collegamento nuovo ogni volta: Xlib ricorda la tastiera che c'era all'inizio.
        display = ctypes.c_void_p(self.lib.XOpenDisplay(None))
        if not display:
            return None
        lookup = self.lib.XkbKeycodeToKeysym
        lookup.argtypes, lookup.restype = (ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_int,
                                           ctypes.c_int), ctypes.c_ulong
        try:
            state = (ctypes.c_ubyte * 64)()         # XkbStateRec: il primo byte e' il gruppo
            self.lib.XkbGetState(display, 0x100, state)
            for level, modifiers in enumerate(((), (VirtualMouse.SHIFT,), (VirtualMouse.ALT_GR,),
                                               (VirtualMouse.SHIFT, VirtualMouse.ALT_GR))):
                for code in range(9, 256):
                    if lookup(display, code, state[0], level) == keysym:
                        return code - 8, *modifiers
            return None
        finally:
            self.lib.XCloseDisplay(display)


class DesktopWindows(Windows):
    """Qui l'ordine delle finestre lo decide il desktop: basta chiedergli di cambiarlo."""

    def __init__(self, x11):
        self.x11 = x11
        self.base, self.recent = 0, []
        self._pids: dict[int, int] = {}
        self._hidden: set[int] = set()      # resta vuoto: nessuna va resa trasparente

    def _listed(self) -> list[tuple[int, int]]:
        return [(window, self._pids.get(window) or self.x11.pid(window))
                for window in self.x11.opened()]

    def show(self, window: int) -> bool:
        if window not in dict(self.known()):
            return False
        self.x11.activate(window)
        self._remember(window)
        deadline = time.monotonic() + self.FRONT_SECONDS
        while self.owner(self.front()) != self.owner(window):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.005)
        return True

    def follow(self) -> None:
        """Ricorda soltanto: quando una finestra si chiude, la prossima la sceglie il desktop."""
        known = {window for window, _pid in self.known()}
        self.recent = [window for window in self.recent if window in known]
        front = self.owner(self.front())
        if front in known:
            self._remember(front)

    def restore(self) -> None:
        pass


class _DamageEvent(ctypes.Structure):
    """XDamageNotifyEvent, con lo spazio che Xlib riserva a ogni XEvent."""
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("sent", ctypes.c_int),
                ("display", ctypes.c_void_p), ("drawable", ctypes.c_ulong),
                ("damage", ctypes.c_ulong), ("padding", ctypes.c_long * 24)]


class DamageFrames(osd.FrameTimes):
    """I fotogrammi del gioco, da quando X11 dice che la sua finestra e' cambiata (XDamage).

    E' lo stesso avviso con cui il desktop sa di doverla ridisegnare: non serve nulla nel gioco.
    """

    def __init__(self):
        self.history = collections.deque(maxlen=osd.HISTORY)
        self.output, self.drawn = None, collections.Counter()
        self._latest, self._latest_at = (None, None), 0.0
        self._lock = threading.Lock()
        self._wanted: dict[int, int] = {}       # finestra -> processo
        self._front, self._times, self._closed = 0, [], False
        self._awake, self._wake = os.pipe()
        self._thread = threading.Thread(target=self._run, name="FeyoraFrames", daemon=True)
        self._thread.start()

    def watch(self, windows: dict[int, int], front: int) -> None:
        """Quali finestre contare; della sola `front` anche la durata dei fotogrammi."""
        with self._lock:
            if front != self._front:
                self._front, self._times = front, []
            if windows == self._wanted:
                return
            self._wanted = dict(windows)
        os.write(self._wake, b"w")

    def _arrived(self) -> list[float]:
        with self._lock:
            times, self._times = self._times, []
        return times

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            os.write(self._wake, b"q")
            self._thread.join(timeout=2)
            os.close(self._wake)
            os.close(self._awake)

    def _run(self) -> None:
        try:
            self._listen()
        except Exception:
            logging.exception("Contatore dei fotogrammi non disponibile")

    def _listen(self) -> None:
        x11, damage = X11(), ctypes.CDLL("libXdamage.so.1")
        pointer, xid, integer = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
        for function, arguments in (
                (damage.XDamageQueryExtension, (pointer, pointer, pointer)),
                (damage.XDamageCreate, (pointer, xid, integer)),
                (damage.XDamageSubtract, (pointer, xid, xid, xid)),
                (damage.XDamageDestroy, (pointer, xid)), (x11.lib.XPending, (pointer,)),
                (x11.lib.XNextEvent, (pointer, pointer)),
                (x11.lib.XConnectionNumber, (pointer,)), (x11.lib.XCloseDisplay, (pointer,))):
            function.argtypes = arguments
        damage.XDamageCreate.restype = xid
        display, first, event = x11.display, ctypes.c_int(), _DamageEvent()
        if not damage.XDamageQueryExtension(display, ctypes.byref(first),
                                            ctypes.byref(ctypes.c_int())):
            raise OSError("XDamage manca")
        watched: dict[int, int] = {}            # finestra -> XDamage
        before: dict[int, float] = {}           # finestra -> ultimo fotogramma
        try:
            while not self._closed:
                while x11.lib.XPending(display):
                    x11.lib.XNextEvent(display, ctypes.byref(event))
                    if event.type == first.value:
                        # Azzerato subito, cosi' il prossimo fotogramma avvisa di nuovo.
                        damage.XDamageSubtract(display, event.damage, 0, 0)
                        self._count(event.drawable, before)
                ready, _, _ = select.select(
                    [x11.lib.XConnectionNumber(display), self._awake], [], [])
                if self._awake in ready:
                    os.read(self._awake, 64)
                    with self._lock:
                        wanted = set(self._wanted)
                    for window in watched.keys() - wanted:
                        damage.XDamageDestroy(display, watched.pop(window))
                        before.pop(window, None)
                    for window in wanted - watched.keys():
                        watched[window] = damage.XDamageCreate(display, window, 3)  # NonEmpty
        finally:
            x11.lib.XCloseDisplay(display)

    def _count(self, window: int, before: dict) -> None:
        now = time.monotonic()
        lasted, before[window] = (now - before.get(window, now)) * 1000, now
        with self._lock:
            if window in self._wanted:
                self.drawn[self._wanted[window]] += 1
                if window == self._front and 0 < lasted < osd.PAUSE_MS:
                    self._times.append(lasted)
