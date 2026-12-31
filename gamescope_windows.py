"""Le finestre dentro il Gamescope di FEYORA: quali ci sono e quale sta davanti.

Gamescope mostra la finestra aperta per ultima e non offre un modo per sceglierne un'altra.
Pero' ignora quelle del tutto trasparenti: per portarne avanti una si rendono trasparenti
quelle che la coprono. Nessuna viene chiusa o ridotta a icona, quindi un gioco non se ne
accorge e riappare all'istante.
"""
from __future__ import annotations

import ctypes
import select
import time


class _Attributes(ctypes.Structure):
    """XWindowAttributes."""
    _fields_ = [("geometry", ctypes.c_int * 6), ("visual", ctypes.c_void_p),
                ("root", ctypes.c_ulong), ("kind", ctypes.c_int * 4),
                ("planes", ctypes.c_ulong * 2), ("save_under", ctypes.c_int),
                ("colormap", ctypes.c_ulong), ("map_installed", ctypes.c_int),
                ("map_state", ctypes.c_int), ("masks", ctypes.c_long * 3),
                ("override_redirect", ctypes.c_int), ("screen", ctypes.c_void_p)]


class _ClientMessage(ctypes.Structure):
    """XClientMessageEvent, con lo spazio che Xlib riserva a ogni XEvent."""
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("sent", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong),
                ("message", ctypes.c_ulong), ("format", ctypes.c_int),
                ("data", ctypes.c_long * 5), ("padding", ctypes.c_long * 24)]


class _Cursor(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                ("width", ctypes.c_ushort), ("height", ctypes.c_ushort),
                ("hot_x", ctypes.c_ushort), ("hot_y", ctypes.c_ushort),
                ("serial", ctypes.c_ulong), ("pixels", ctypes.POINTER(ctypes.c_ulong)),
                ("atom", ctypes.c_ulong), ("name", ctypes.c_char_p)]


SIZE_BEFORE = "_FEYORA_SIZE"     # su una finestra messa a schermo intero: le misure che aveva
HOLD_SECONDS = 0.05     # i giochi guardano la tastiera a ogni fotogramma: un tocco istantaneo sfugge
TEXT_CURSORS = {"text", "xterm", "ibeam", "vertical-text"}


def is_text_cursor(name: str, rows: list[int]) -> bool:
    """La "I" dei campi di testo. `rows` = pixel visibili di ogni riga del disegno.

    Alcuni programmi non danno un nome al puntatore: allora decide la forma, un'asta alta e
    sottile. Le frecce hanno la punta larga e coprono piu' righe.
    """
    if name:
        return name.lower() in TEXT_CURSORS
    rows = [count for count in rows if count]
    if len(rows) < 10:
        return False
    thin = sorted(rows)[len(rows) // 2]
    middle = rows[len(rows) // 4:-(len(rows) // 4)]
    return thin <= len(rows) / 4 and max(middle) <= thin + 2 and max(rows) <= len(rows) * 0.75


class X11:
    """Accesso minimo alle proprieta' di Gamescope, su una connessione propria.

    I metodi fake_* e *_pointer imitano mouse e tastiera con l'estensione XTEST.
    """

    _handler = None
    FRONT = "GAMESCOPE_FOCUSED_WINDOW"      # la proprieta' che dice quale finestra e' davanti

    def __init__(self):
        x11 = self.lib = ctypes.CDLL("libX11.so.6")
        pointer, xid, integer = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
        for name, result, arguments in (
                ("XOpenDisplay", pointer, (ctypes.c_char_p,)),
                ("XDefaultRootWindow", xid, (pointer,)),
                ("XInternAtom", xid, (pointer, ctypes.c_char_p, integer)),
                ("XChangeProperty", integer,
                 (pointer, xid, xid, xid, integer, integer, pointer, integer)),
                ("XGetWindowProperty", integer,
                 (pointer, xid, xid, ctypes.c_long, ctypes.c_long, integer, xid,
                  ctypes.POINTER(xid), ctypes.POINTER(integer), ctypes.POINTER(xid),
                  ctypes.POINTER(xid), ctypes.POINTER(pointer))),
                ("XGetGeometry", integer,
                 (pointer, xid, ctypes.POINTER(xid), *[ctypes.POINTER(integer)] * 2,
                  *[ctypes.POINTER(ctypes.c_uint)] * 4)),
                ("XGetWindowAttributes", integer, (pointer, xid, ctypes.POINTER(_Attributes))),
                ("XQueryPointer", integer, (pointer, xid, *[ctypes.POINTER(xid)] * 2,
                                            *[ctypes.POINTER(integer)] * 4,
                                            ctypes.POINTER(ctypes.c_uint))),
                ("XQueryTree", integer, (pointer, xid, *[ctypes.POINTER(xid)] * 2,
                                         ctypes.POINTER(ctypes.POINTER(xid)),
                                         ctypes.POINTER(ctypes.c_uint))),
                ("XDeleteProperty", integer, (pointer, xid, xid)),
                ("XSendEvent", integer, (pointer, xid, integer, ctypes.c_long,
                                         ctypes.POINTER(_ClientMessage))),
                ("XKillClient", integer, (pointer, xid)),
                ("XSync", integer, (pointer, integer)),
                ("XFree", integer, (pointer,)),
                ("XSetErrorHandler", pointer, (pointer,))):
            function = getattr(x11, name)
            function.restype, function.argtypes = result, arguments
        if X11._handler is None:
            # Una finestra puo' sparire tra una richiesta e l'altra: il gestore
            # predefinito di Xlib terminerebbe l'intero overlay.
            X11._handler = ctypes.CFUNCTYPE(integer, pointer, pointer)(lambda _d, _e: 0)
            x11.XSetErrorHandler(ctypes.cast(X11._handler, pointer))
        self.display = x11.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Display X11 non raggiungibile.")
        self.root = x11.XDefaultRootWindow(self.display)
        self._test = self._fixes = None
        self._spare = 0         # l'ultimo tasto libero usato per un carattere fuori tastiera

    def atom(self, name: str) -> int:
        return self.lib.XInternAtom(self.display, name.encode(), 0)

    def _property(self, window: int, name: str, length: int = 1024):
        kind, size, count, rest = (ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(),
                                   ctypes.c_ulong())
        data = ctypes.c_void_p()
        status = self.lib.XGetWindowProperty(
            self.display, window, self.atom(name), 0, length, 0, 0, ctypes.byref(kind),
            ctypes.byref(size), ctypes.byref(count), ctypes.byref(rest), ctypes.byref(data))
        if status or not data:
            return None
        try:
            if size.value == 32:
                return list(ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[:count.value])
            return ctypes.string_at(data, count.value * size.value // 8)
        finally:
            self.lib.XFree(data)

    def cardinals(self, name: str, window: int | None = None, length: int = 1024) -> list[int]:
        value = self._property(window or self.root, name, length)
        return value if isinstance(value, list) else []

    def front(self) -> int:
        """La finestra davanti; 0 se non si conosce."""
        return next(iter(self.cardinals(self.FRONT)), 0)

    def delete(self, name: str, window: int) -> None:
        self.lib.XDeleteProperty(self.display, window, self.atom(name))

    def children(self) -> list[int]:
        """Tutte le finestre principali, anche quelle che Gamescope non elenca."""
        root, parent, count = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()
        found = ctypes.POINTER(ctypes.c_ulong)()
        if not self.lib.XQueryTree(self.display, self.root, *map(ctypes.byref, (
                root, parent, found, count))) or not found:
            return []
        try:
            return found[:count.value]
        finally:
            self.lib.XFree(found)

    def viewable(self, window: int) -> bool:
        attributes = _Attributes()
        return bool(self.lib.XGetWindowAttributes(
            self.display, window, ctypes.byref(attributes))) and attributes.map_state == 2

    def unmanaged(self, window: int) -> bool:
        """Vero per menu e suggerimenti, che il programma dispone da se'."""
        attributes = _Attributes()
        return bool(self.lib.XGetWindowAttributes(
            self.display, window, ctypes.byref(attributes))) and bool(attributes.override_redirect)

    def ask_to_close(self, window: int) -> bool:
        """Come premere la X della finestra; falso se il programma non lo prevede."""
        if self.atom("WM_DELETE_WINDOW") not in self.cardinals("WM_PROTOCOLS", window):
            return False
        event = _ClientMessage(type=33, window=window, message=self.atom("WM_PROTOCOLS"),
                               format=32)
        event.data[0] = self.atom("WM_DELETE_WINDOW")
        self.lib.XSendEvent(self.display, window, 0, 0, ctypes.byref(event))
        self.lib.XSync(self.display, 0)
        return True

    def disconnect(self, window: int) -> None:
        """Toglie al programma il collegamento allo schermo: quasi sempre lo fa terminare."""
        self.lib.XKillClient(self.display, window)
        self.lib.XSync(self.display, 0)

    def title(self, window: int) -> str:
        for name in ("_NET_WM_NAME", "WM_NAME"):
            value = self._property(window, name)
            if isinstance(value, bytes) and value.strip(b"\0 "):
                return value.split(b"\0", 1)[0].decode("utf-8", errors="replace").strip()
        return ""

    def window_class(self, window: int) -> str:
        value = self._property(window, "WM_CLASS")
        return value.decode("utf-8", errors="replace").lower() if isinstance(value, bytes) else ""

    def role(self, window: int) -> str:
        value = self._property(window, "WM_WINDOW_ROLE")
        return value.decode("utf-8", errors="replace").strip("\0") if isinstance(value, bytes) else ""

    def size(self, window: int | None = None) -> tuple[int, int] | None:
        root, x, y = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_int()
        width, height, border, depth = (ctypes.c_uint() for _ in range(4))
        found = self.lib.XGetGeometry(
            self.display, window or self.root, *map(ctypes.byref, (
                root, x, y, width, height, border, depth)))
        return (width.value, height.value) if found else None

    def set_cardinal(self, name: str, value: int, window: int | None = None) -> None:
        self.set_cardinals(name, (value,), window)

    def set_cardinals(self, name: str, values, window: int | None = None) -> None:
        data = (ctypes.c_ulong * len(values))(*values)
        self.lib.XChangeProperty(self.display, window or self.root, self.atom(name),
                                 6, 32, 0, ctypes.byref(data), len(values))
        self.lib.XSync(self.display, 0)

    # ------------------------------------------------------------ mouse e tastiera
    @property
    def _xtest(self):
        if self._test is None:
            test, pointer, integer = ctypes.CDLL("libXtst.so.6"), ctypes.c_void_p, ctypes.c_int
            self.lib.XKeysymToKeycode.argtypes = (pointer, ctypes.c_ulong)
            self.lib.XKeysymToKeycode.restype = ctypes.c_ubyte
            self.lib.XDisplayKeycodes.argtypes = (pointer, *[ctypes.POINTER(integer)] * 2)
            self.lib.XGetKeyboardMapping.argtypes = (pointer, ctypes.c_ubyte, integer,
                                                     ctypes.POINTER(integer))
            self.lib.XGetKeyboardMapping.restype = ctypes.POINTER(ctypes.c_ulong)
            self.lib.XChangeKeyboardMapping.argtypes = (
                pointer, integer, integer, ctypes.POINTER(ctypes.c_ulong), integer)
            test.XTestFakeMotionEvent.argtypes = (pointer, integer, integer, integer,
                                                  ctypes.c_ulong)
            test.XTestFakeRelativeMotionEvent.argtypes = (pointer, integer, integer, ctypes.c_ulong)
            for name in ("XTestFakeButtonEvent", "XTestFakeKeyEvent"):
                getattr(test, name).argtypes = (pointer, ctypes.c_uint, integer, ctypes.c_ulong)
            self._test = test
        return self._test

    def center_pointer(self) -> int:
        """Restituisce l'altezza dello schermo, per proporzionare i movimenti."""
        width, height = self.size() or (1920, 1080)
        self._xtest.XTestFakeMotionEvent(self.display, -1, width // 2, height // 2, 0)
        self.lib.XSync(self.display, 0)
        return height

    def pointer(self, window: int) -> tuple[int, int] | None:
        """Dove si trova il puntatore rispetto alla finestra."""
        root, child, mask = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()
        far_x, far_y, x, y = (ctypes.c_int() for _ in range(4))
        found = self.lib.XQueryPointer(self.display, window, *map(ctypes.byref, (
            root, child, far_x, far_y, x, y, mask)))
        return (x.value, y.value) if found else None

    def move_pointer(self, x: int, y: int) -> None:
        self._xtest.XTestFakeRelativeMotionEvent(self.display, x, y, 0)
        self.lib.XSync(self.display, 0)

    def fake_button(self, button: int, pressed: bool) -> None:
        self._xtest.XTestFakeButtonEvent(self.display, button, int(pressed), 0)
        self.lib.XSync(self.display, 0)

    def fake_key(self, keysym: int) -> None:
        self._tap(self._xtest, self.lib.XKeysymToKeycode(self.display, keysym))

    def _tap(self, test, code: int) -> None:
        test.XTestFakeKeyEvent(self.display, code, 1, 0)
        self.lib.XSync(self.display, 0)
        time.sleep(HOLD_SECONDS)
        test.XTestFakeKeyEvent(self.display, code, 0, 0)
        self.lib.XSync(self.display, 0)

    def fake_text(self, character: str) -> None:
        """Scrive un carattere qualsiasi, anche se la tastiera impostata non ce l'ha."""
        code = self._key_for(self.keysym(character))
        if code:
            self._tap(self._xtest, code)

    @staticmethod
    def keysym(character: str) -> int:
        """Il codice con cui X11 chiama un carattere."""
        value = ord(character)
        if character == "€":        # ne ha uno suo: Wine non riconosce quello generico
            return 0x20AC
        return value if 0x20 <= value <= 0x7E or 0xA0 <= value <= 0xFF else 0x1000000 | value

    def _key_for(self, keysym: int) -> int:
        """Il tasto che da solo scrive il simbolo; se manca, uno libero a cui si assegna.

        Un finto Maiusc non serve: in Xwayland i modificatori li decide solo Gamescope.
        """
        first, last, width = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        self.lib.XDisplayKeycodes(self.display, ctypes.byref(first), ctypes.byref(last))
        count = last.value - first.value + 1
        table = self.lib.XGetKeyboardMapping(self.display, first.value, count, ctypes.byref(width))
        if not table:
            return 0
        try:
            rows = [table[index * width.value:(index + 1) * width.value] for index in range(count)]
        finally:
            self.lib.XFree(table)
        for index, row in enumerate(rows):
            if row[0] == keysym:
                return first.value + index
        free = [first.value + index for index, row in enumerate(rows) if not any(row)]
        # A rotazione: un programma lento potrebbe non aver ancora letto l'ultimo cambio.
        self._spare = next((code for code in free if code > self._spare), free[0] if free else
                           self._spare or last.value)
        self.lib.XChangeKeyboardMapping(self.display, self._spare, 2,
                                        (ctypes.c_ulong * 2)(keysym, keysym), 1)
        self.lib.XSync(self.display, 0)
        time.sleep(0.03)
        return self._spare

    def over_text(self) -> bool:
        """Vero se il puntatore ha preso la forma di un campo di testo."""
        if self._fixes is None:
            fixes, integer = ctypes.CDLL("libXfixes.so.3"), ctypes.POINTER(ctypes.c_int)
            fixes.XFixesQueryExtension.argtypes = (ctypes.c_void_p, integer, integer)
            fixes.XFixesGetCursorImage.argtypes = (ctypes.c_void_p,)
            fixes.XFixesGetCursorImage.restype = ctypes.POINTER(_Cursor)
            fixes.XFixesQueryExtension(self.display, ctypes.c_int(), ctypes.c_int())
            self._fixes = fixes
        image = self._fixes.XFixesGetCursorImage(self.display)
        if not image:
            return False
        try:
            cursor = image.contents
            rows = [sum(cursor.pixels[row * cursor.width + column] >> 24 & 0xFF > 90
                        for column in range(cursor.width)) for row in range(cursor.height)]
            return is_text_cursor((cursor.name or b"").decode("utf-8", "replace"), rows)
        finally:
            self.lib.XFree(ctypes.cast(image, ctypes.c_void_p))


def follow_events(x11: X11, stop: int, handle) -> None:
    """Passa ogni evento X11 a handle(evento), finche' da `stop` non arriva qualcosa."""
    for name in ("XPending", "XConnectionNumber"):
        getattr(x11.lib, name).argtypes = (ctypes.c_void_p,)
    x11.lib.XNextEvent.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    event = (ctypes.c_long * 24)()
    while True:
        while x11.lib.XPending(x11.display):
            x11.lib.XNextEvent(x11.display, event)
            handle(event)
        if stop in select.select([x11.lib.XConnectionNumber(x11.display), stop], [], [])[0]:
            return


class Windows:
    """Un solo thread per volta: quello di lavoro dell'overlay."""

    OPACITY = "_NET_WM_WINDOW_OPACITY"
    HIDDEN = "_FEYORA_HIDDEN"       # sulla finestra: l'opacita' che aveva prima
    OPAQUE = 0xFFFFFFFF
    FRONT_SECONDS = 1.0

    def __init__(self, x11):
        self.x11 = x11
        self.base = 0                       # FEYORA: resta quando non c'e' altro
        self.recent: list[int] = []         # dalla piu' recente
        self._pids: dict[int, int] = {}     # Gamescope non elenca quelle trasparenti
        self._hidden: set[int] = set()
        for window in x11.children():       # lasciate da un overlay interrotto
            if x11.cardinals(self.HIDDEN, window):
                self._reveal(window)
        self._refresh()

    # ------------------------------------------------------------ lettura
    def _listed(self) -> list[tuple[int, int]]:
        """Quelle visibili, nell'ordine in cui Gamescope le preferisce."""
        values = self.x11.cardinals("GAMESCOPE_FOCUSABLE_WINDOWS")   # finestra, app, pid
        return [(values[index], values[index + 2]) for index in range(0, len(values) - 2, 3)]

    def known(self) -> list[tuple[int, int]]:
        """(finestra, pid) di tutte, anche trasparenti, dalla usata piu' di recente."""
        for window in list(self._hidden):
            if not self.x11.cardinals(self.HIDDEN, window):
                self._hidden.discard(window)        # chiusa
            elif not self.x11.viewable(window):     # il programma la riaprira' da se'
                self._reveal(window)
        listed = [item for item in self._listed() if item[0] not in self._hidden]
        self._pids = {**{window: self._pids.get(window, 0) for window in self._hidden},
                      **dict(listed)}
        order = {window: index for index, window in enumerate(self.recent)}
        return sorted(self._pids.items(), key=lambda item: order.get(item[0], len(order)))

    def is_hidden(self, window: int) -> bool:
        return window in self._hidden

    def front(self) -> int:
        return self.x11.front()

    def owner(self, window: int) -> int:
        """Risale da una finestra di dialogo a quella che l'ha aperta."""
        for _step in range(8):
            parent = next(iter(self.x11.cardinals("WM_TRANSIENT_FOR", window)), 0)
            if parent in (0, window) or parent not in self._pids:
                break
            window = parent
        return window

    # ------------------------------------------------------------ comandi
    def show(self, window: int) -> bool:
        """La porta davanti con le sue finestre di dialogo; falso se non c'e' piu'."""
        known = [item for item, _pid in self.known()]
        if window not in known:
            return False
        for item in known:
            if item in self._hidden and self.owner(item) == self.owner(window):
                self._reveal(item)
        self._refresh()
        deadline = time.monotonic() + self.FRONT_SECONDS
        while window not in (listed := [item for item, _pid in self._listed()]):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.005)
        for item in listed[:listed.index(window)]:
            if self.owner(item) != self.owner(window):
                self._hide(item)
        self._refresh()
        self._remember(window)
        while self.owner(self.front()) != self.owner(window):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.005)
        return True

    def follow(self) -> None:
        """Da chiamare di continuo: quando la finestra davanti si chiude torna la precedente."""
        latest = next(iter(self.recent), 0)
        known = {window for window, _pid in self.known()}
        front = self.owner(self.front())
        returning = latest and latest not in known and (front in self.recent or not front)
        self.recent = [window for window in self.recent if window in known]
        if returning or not front:
            following = next(iter(self.recent), self.base)
            if following and following != front:
                self.show(following)
        elif front in known:
            self._remember(front)

    def restore(self) -> None:
        """Senza overlay nessuno potrebbe piu' far riapparire le finestre trasparenti."""
        for window in list(self._hidden):
            self._reveal(window)
        self._refresh()

    def _remember(self, window: int) -> None:
        self.recent = [window, *(item for item in self.recent if item != window)]

    def _hide(self, window: int) -> None:
        if window in self._hidden:
            return
        before = next(iter(self.x11.cardinals(self.OPACITY, window)), self.OPAQUE)
        self.x11.set_cardinal(self.HIDDEN, before, window)
        self.x11.set_cardinal(self.OPACITY, 0, window)
        self._hidden.add(window)

    def _reveal(self, window: int) -> None:
        before = next(iter(self.x11.cardinals(self.HIDDEN, window)), self.OPAQUE)
        if before == self.OPAQUE:
            self.x11.delete(self.OPACITY, window)
        else:
            self.x11.set_cardinal(self.OPACITY, before, window)
        self.x11.delete(self.HIDDEN, window)
        self._hidden.discard(window)

    def _refresh(self) -> None:
        # Un cambio di trasparenza da solo non basta: Gamescope rifa' la scelta quando
        # cambia questa proprieta', che a 0 non impone nessuna finestra.
        self.x11.set_cardinal("GAMESCOPECTRL_BASELAYER_WINDOW", 0)
