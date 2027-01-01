"""Cio' che di solito fa il desktop, quando sullo schermo c'e' solo FEYORA.

Le finestre che chiedono la password di amministratore (polkit), le notifiche dei programmi e i
tasti multimediali della tastiera. Servono in modalita' gioco, dove GNOME resta aperto ma su un
altro schermo, e nella sessione di FEYORA Legacy, dove GNOME non c'e'. Dentro Gamescope sul
desktop servono solo le notifiche, che GNOME non mostra sopra uno schermo intero. Tutto vive nel
processo dell'overlay, thread GTK.
"""
from __future__ import annotations

import contextlib
import ctypes
import html
import json
import logging
import os
import re
import subprocess
import threading

import game_mode
import host
import session
from gamescope_discord import PadMouse
from gamescope_view import Toast
from gamescope_windows import X11, follow_events

ATTEMPTS = 3            # password sbagliate prima di rinunciare


class Notifications:
    """Il servizio org.freedesktop.Notifications: ogni notifica diventa un avviso dell'overlay."""

    NAME, PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"
    XML = f"""<node><interface name="{NAME}">
      <method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/>
        <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
        <arg type="as" direction="in"/><arg type="a{{sv}}" direction="in"/>
        <arg type="i" direction="in"/><arg type="u" direction="out"/></method>
      <method name="CloseNotification"><arg type="u" direction="in"/></method>
      <method name="GetCapabilities"><arg type="as" direction="out"/></method>
      <method name="GetServerInformation"><arg type="s" direction="out"/>
        <arg type="s" direction="out"/><arg type="s" direction="out"/>
        <arg type="s" direction="out"/></method>
      <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
    </interface></node>"""

    def __init__(self, show):
        from gi.repository import Gio
        self._show, self._last = show, 0
        interface = Gio.DBusNodeInfo.new_for_xml(self.XML).interfaces[0]
        self._owner = Gio.bus_own_name(
            Gio.BusType.SESSION, self.NAME, Gio.BusNameOwnerFlags.NONE,
            lambda bus, _name: bus.register_object(self.PATH, interface, self._called, None, None),
            None, lambda _bus, _name: logging.warning("Notifiche dei programmi non disponibili"))

    def close(self) -> None:
        from gi.repository import Gio
        Gio.bus_unown_name(self._owner)

    def _called(self, bus, _sender, _path, _interface, method, arguments, invocation) -> None:
        from gi.repository import GLib
        answer = None
        if method == "Notify":
            program, replaced, _icon, title, text, *_rest = arguments.unpack()
            self._last = replaced or self._last + 1
            answer = GLib.Variant("(u)", (self._last,))
            self._show(notification_toast(program, title, text))
        elif method == "CloseNotification":
            bus.emit_signal(None, self.PATH, self.NAME, "NotificationClosed",
                            GLib.Variant("(uu)", (*arguments.unpack(), 3)))
        elif method == "GetCapabilities":
            answer = GLib.Variant("(as)", (["body"],))
        else:
            answer = GLib.Variant("(ssss)", ("FEYORA", "FEYORA", "1", "1.2"))
        invocation.return_value(answer)


class NotificationListener:
    """Le notifiche che i programmi mandano al desktop, che resta il solo a gestirle.

    Il bus lascia ascoltare solo a un programma del sistema: dalla sandbox non si potrebbe.
    """

    COMMAND = ("busctl", "--user", "--json=short", "monitor", *(
        f"--match=type='method_call',interface='{interface}',member='{member}'"
        for interface, member in (("org.freedesktop.Notifications", "Notify"),
                                  ("org.gtk.Notifications", "AddNotification"))))
    QUIET = ("gsettings", "get", "org.gnome.desktop.notifications", "show-banners")

    def __init__(self, show):
        self._show = show
        self._process = host.popen(self.COMMAND, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
        self._thread = threading.Thread(target=self._read, name="FeyoraNotifiche", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._process.terminate()
        self._thread.join(timeout=2)

    def _read(self) -> None:
        for line in self._process.stdout:
            try:
                toast = heard_toast(json.loads(line))
                if toast and not self._quiet():
                    self._show(toast)
            except Exception:
                logging.exception("Notifica non mostrata")
        self._process.wait()

    def _quiet(self) -> bool:
        """Vero se in GNOME e' acceso "Non disturbare"."""
        try:
            return host.run(self.QUIET, capture_output=True, timeout=3,
                            check=False).stdout.strip() == b"false"
        except (OSError, subprocess.TimeoutExpired):
            return False


def heard_toast(message: dict) -> Toast | None:
    """Da una riga di busctl; None se non c'e' niente da leggere."""
    values = (message.get("payload") or {}).get("data") or []
    if message.get("member") == "Notify" and len(values) >= 7:
        program, _replaced, _icon, title, text, _actions, hints = values[:7]
        if "x-canonical-private-synchronous" in hints:      # la barra del volume di un programma
            return None
    elif message.get("member") == "AddNotification" and len(values) >= 3:
        program, details = "", values[2]
        title, text = (str((details.get(name) or {}).get("data") or "")
                       for name in ("title", "body"))
    else:
        return None
    return notification_toast(program, title, text) if program or title else None


def notification_toast(program: str, title: str, text: str) -> Toast:
    def plain(value):       # il testo puo' contenere <b>, <a> e simili
        return " ".join(html.unescape(re.sub(r"<[^>]*>", "", value)).split())
    return Toast("info", plain(title) or program, plain(text))


class MediaKeys:
    """I tasti multimediali della tastiera, ovunque sia il focus.

    I numeri sono quelli del kernel piu' 8, come sempre in Xwayland: non dipendono dalla lingua.
    """

    KEYS = {121: "mute", 122: "down", 123: "up", 198: "microphone",
            171: "next", 172: "play", 173: "previous"}

    def __init__(self, pressed):
        self._pressed, self._closed = pressed, False
        self._awake, self._wake = os.pipe()
        self._thread = threading.Thread(target=self._run, name="FeyoraKeys", daemon=True)
        self._thread.start()

    def close(self) -> None:
        os.write(self._wake, b"q")
        self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            self._listen()
        except Exception:
            logging.exception("Tasti multimediali non disponibili")

    def _listen(self) -> None:
        x11 = X11()
        library, display, pointer = x11.lib, x11.display, ctypes.c_void_p
        library.XGrabKey.argtypes = (pointer, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong,
                                     ctypes.c_int, ctypes.c_int, ctypes.c_int)
        for code in self.KEYS:
            library.XGrabKey(display, code, 1 << 15, x11.root, 1, 1, 1)     # con ogni modificatore
        library.XSync(display, 0)

        def handle(event):
            # XKeyEvent: tipo; numero, inviato, schermo, tre finestre, ora; x, y, x, y, stato, tasto.
            fields = ctypes.cast(event, ctypes.POINTER(ctypes.c_uint))
            if fields[0] == 2 and fields[21] in self.KEYS:      # 2 = KeyPress
                self._pressed(self.KEYS[fields[21]])
        follow_events(x11, self._awake, handle)


class PasswordWindow:
    """Chiede la password. Si scrive con la tastiera vera o con quella dell'overlay."""

    CSS = """
    window.feyora { background: #05080c; color: #f2f5f8; }
    .feyora .panel { background: #0b1017; border: 2px solid #2b3a4a; padding: 28px; }
    .feyora .title { font-size: 21px; font-weight: 700; }
    .feyora .detail { font-size: 15px; color: #a9b6c4; }
    .feyora .wrong { font-size: 15px; color: #ff8f8f; }
    .feyora entry { font-size: 20px; padding: 10px 14px; background: #17202b; color: #f2f5f8;
                    border: 1px solid #3a4c60; border-radius: 10px; box-shadow: none; }
    .feyora button { font-size: 16px; padding: 9px 20px; background: #1d2835; color: #f2f5f8;
                     border: 1px solid #3a4c60; border-radius: 10px; box-shadow: none;
                     text-shadow: none; }"""

    def __init__(self, labels: dict, message: str, answer):
        """answer(password), oppure answer(None) se si annulla."""
        from gi.repository import Gdk, Gtk
        self._answer = answer
        area = self._area()
        style = Gtk.CssProvider()
        # Le misure sono pensate per uno schermo alto 1080.
        style.load_from_data(re.sub(r"(\d+)px", lambda found: "%dpx" % round(
            int(found[1]) * max(1, area.height / 1080)), self.CSS).encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 800)
        # Gamescope ingrandirebbe una finestra piccola come un'immagine: li' riempie lo schermo.
        full = self._full = session.gamescope()
        window = self.window = Gtk.Window(title=labels["password_title"], decorated=False,
                                          resizable=full, skip_taskbar_hint=not full,
                                          type_hint=Gdk.WindowTypeHint.DIALOG)
        if full:
            window.set_default_size(area.width, area.height)
            window.fullscreen()
        window.get_style_context().add_class("feyora")
        window.set_keep_above(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.get_style_context().add_class("panel")
        if full:        # in alto, come sul desktop
            box.set_properties(halign=Gtk.Align.CENTER, valign=Gtk.Align.START,
                               margin_top=area.height // 9)

        def text(value, name):
            label = Gtk.Label(label=value, xalign=0, wrap=True, max_width_chars=52)
            label.get_style_context().add_class(name)
            box.pack_start(label, False, False, 0)
            return label
        text(labels["password_title"], "title")
        text(message, "detail")
        self.entry = Gtk.Entry(visibility=False, input_purpose=Gtk.InputPurpose.PASSWORD,
                               width_chars=34)
        box.pack_start(self.entry, False, False, 0)
        self._note = text("", "wrong")
        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.END)
        for label, action in ((labels["hint_cancel"], self.cancel),
                              (labels["password_ok"], self.confirm)):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _button, action=action: action())
            buttons.add(button)
        box.pack_start(buttons, False, False, 0)
        window.add(box)
        self.entry.connect("activate", lambda _entry: self.confirm())
        window.connect("delete-event", lambda *_event: self.cancel() or True)
        window.connect("key-press-event", lambda _window, event:
                       event.keyval == Gdk.KEY_Escape and (self.cancel() or True))
        box.show_all()

    @staticmethod
    def _area():
        """Lo schermo della finestra in uso."""
        from gi.repository import Gdk
        display, front = Gdk.Display.get_default(), Gdk.Screen.get_default().get_active_window()
        return (display.get_monitor_at_window(front) if front
                else display.get_monitor(0)).get_geometry()

    def show(self) -> None:
        """In alto: sotto resta il posto per la tastiera dell'overlay."""
        from gi.repository import GdkX11
        if not self._full:
            area, width = self._area(), self.window.get_preferred_size()[1].width
            self.window.move(area.x + (area.width - width) // 2, area.y + area.height // 9)
        self.window.realize()
        # Senza un'ora valida il desktop la lascerebbe dietro al programma in uso.
        self.window.present_with_time(GdkX11.x11_get_server_time(self.window.get_window()))
        self.entry.grab_focus()

    def note(self, text: str) -> None:
        self._note.set_text(text)

    def ready(self, enabled: bool) -> None:
        """Falso mentre polkit controlla la password."""
        self.entry.set_sensitive(enabled)
        if enabled:
            self.entry.set_text("")
            self.entry.grab_focus()

    def confirm(self) -> None:
        if self.entry.get_sensitive():
            self._answer(self.entry.get_text())

    def cancel(self) -> None:
        self._answer(None)

    def close(self) -> None:
        self.entry.set_text("")
        self.window.destroy()

    # -------------------------------------------------- dalla tastiera dell'overlay
    def write(self, character: str) -> None:
        self._later(lambda: self.entry.get_sensitive() and self.entry.emit(
            "insert-at-cursor", character))

    def press(self, keysym: int) -> None:
        action = {PadMouse.ENTER: self.confirm, PadMouse.ESCAPE: self.cancel,
                  PadMouse.BACKSPACE: lambda: self.entry.emit("backspace")}.get(keysym)
        if action:
            self._later(action)

    @staticmethod
    def _later(action) -> None:
        from gi.repository import GLib
        GLib.idle_add(lambda: action() and False)


class PolkitAgent:
    """L'agente di polkit: chi chiede la password quando un programma ne ha bisogno.

    Vale per i programmi della sessione di FEYORA. Quelli aperti dal Flatpak in modalita' gioco
    per polkit sono del desktop, e li' risponde GNOME: per i comandi di FEYORA stessa c'e' run().
    Se GNOME non c'e' (session.alone) la sessione e' una sola e risponde sempre FEYORA.
    """

    NAME, AUTHORITY = "org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority"
    PATH = "/org/feyora/PolkitAgent"
    XML = """<node><interface name="org.freedesktop.PolicyKit1.AuthenticationAgent">
      <method name="BeginAuthentication"><arg type="s" direction="in"/><arg type="s" direction="in"/>
        <arg type="s" direction="in"/><arg type="a{ss}" direction="in"/>
        <arg type="s" direction="in"/><arg type="a(sa{sv})" direction="in"/></method>
      <method name="CancelAuthentication"><arg type="s" direction="in"/></method>
    </interface></node>"""

    def __init__(self, labels: dict, opened):
        """opened(finestra) quando serve la password, opened(None) quando ha finito."""
        from gi.repository import Gio
        self._labels, self._opened = labels, opened
        self._queue: list[dict] = []        # la prima e' quella mostrata
        self._polkit = ""
        self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self._object = self._bus.register_object(
            self.PATH, Gio.DBusNodeInfo.new_for_xml(self.XML).interfaces[0], self._called,
            None, None)
        # Se polkit si riavvia dimentica i suoi agenti: ci si presenta di nuovo.
        self._watch = Gio.bus_watch_name_on_connection(
            self._bus, self.NAME, Gio.BusNameWatcherFlags.AUTO_START, self._register, None)

    def _subject(self):
        from gi.repository import GLib
        return ("unix-session", {"session-id": GLib.Variant(
            "s", os.environ.get("XDG_SESSION_ID", ""))})

    # Dice chi e', e aspetta che l'agente si sia presentato per lui. polkit guarda chi ha
    # avviato pkexec, quindi la shell deve restare; se la si ferma, ferma anche lui.
    WAIT = """echo "$$ $(cut -d ' ' -f 22 "/proc/$$/stat")"; read -r _ || exit 1
        "$@" < /dev/null & trap 'kill $!' TERM; wait $!"""

    def run(self, command, timeout: float) -> subprocess.CompletedProcess:
        """Esegue un comando per cui la password la chiede FEYORA. Non dal thread GTK."""
        from gi.repository import GLib
        process = host.popen(["sh", "-c", self.WAIT, "sh", *command], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        subject = None
        try:
            number, started = process.stdout.readline().split()
            subject = ("unix-process", {"pid": GLib.Variant("u", int(number)),
                                        "start-time": GLib.Variant("t", int(started)),
                                        "uid": GLib.Variant("i", os.getuid())})
            self._authority("RegisterAuthenticationAgent", GLib.Variant(
                "((sa{sv})ss)", (subject, os.environ.get("LANG") or "C", self.PATH)))
            output, errors = process.communicate("\n", timeout)
        except (ValueError, GLib.Error) as exc:
            raise OSError("polkit non raggiungibile") from exc
        finally:
            if process.poll() is None:
                process.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.communicate(timeout=3)
            if subject:
                with contextlib.suppress(GLib.Error):       # di solito se n'e' gia' accorto
                    self._authority("UnregisterAuthenticationAgent", GLib.Variant(
                        "((sa{sv})s)", (subject, self.PATH)))
        return subprocess.CompletedProcess(command, process.returncode, output, errors)

    def _authority(self, method: str, arguments) -> None:
        self._bus.call_sync(self.NAME, self.AUTHORITY, f"{self.NAME}.Authority", method, arguments,
                            None, 0, 5000, None)

    def _register(self, bus, _name, owner: str) -> None:
        from gi.repository import GLib
        self._polkit = owner
        if host.SANDBOXED and not session.alone():
            return      # la sandbox e' della sessione del desktop: polkit rifiuterebbe

        def done(_bus, result):
            try:
                bus.call_finish(result)
                logging.info("Richieste di password: le mostra FEYORA")
            except GLib.Error as exc:
                logging.warning("Richieste di password non disponibili: %s", exc.message)
        bus.call(self.NAME, self.AUTHORITY, f"{self.NAME}.Authority", "RegisterAuthenticationAgent",
                 GLib.Variant("((sa{sv})ss)", (self._subject(), os.environ.get("LANG") or "C",
                                               self.PATH)), None, 0, -1, None, done)

    def close(self) -> None:
        from gi.repository import Gio, GLib
        while self._queue:
            self._finish(self._queue[-1], "Failed")
        Gio.bus_unwatch_name(self._watch)
        self._bus.unregister_object(self._object)
        try:
            self._authority("UnregisterAuthenticationAgent",
                            GLib.Variant("((sa{sv})s)", (self._subject(), self.PATH)))
        except GLib.Error:      # non era riuscito a presentarsi
            pass

    # ------------------------------------------------------------ richieste
    def _called(self, _bus, sender, _path, _interface, method, arguments, invocation) -> None:
        if sender != self._polkit:
            invocation.return_dbus_error(f"{self.NAME}.Error.NotAuthorized", "")
        elif method == "CancelAuthentication":
            cookie, = arguments.unpack()
            invocation.return_value(None)
            for request in [item for item in self._queue if item["cookie"] == cookie]:
                self._finish(request, "Cancelled")
        else:
            _action, message, _icon, _details, cookie, identities = arguments.unpack()
            users = [values["uid"] for kind, values in identities if kind == "unix-user"]
            request = {"cookie": cookie, "message": message, "invocation": invocation,
                       "uid": os.getuid() if os.getuid() in users else users[0] if users else None,
                       "attempts": 0, "window": None, "relay": None}
            self._queue.append(request)
            if request["uid"] is None:
                self._finish(request, "Failed")
            elif len(self._queue) == 1:
                self._begin(request)

    def _begin(self, request: dict) -> None:
        """Una prova: polkit fa le sue domande e alla fine dice se la password andava bene."""
        request["attempts"] += 1
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "polkit_relay.py")
        try:
            relay = request["relay"] = host.popen(
                ["python3", "-I", script, str(request["uid"])],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self._send(relay, request["cookie"])
        except OSError:
            logging.exception("Password non verificabile")
            self._finish(request, "Failed")
            return
        threading.Thread(target=self._read, args=(request, relay), name="FeyoraPolkit",
                         daemon=True).start()

    @staticmethod
    def _send(relay, text: str) -> None:
        relay.stdin.write(text.encode() + b"\n")
        relay.stdin.flush()

    def _read(self, request: dict, relay) -> None:
        from gi.repository import GLib
        last = ""
        for line in relay.stdout:
            last = line.decode(errors="replace").strip("\n")
            GLib.idle_add(self._said, request, relay, last)
        relay.wait()
        if last not in ("SUCCESS", "FAILURE"):
            GLib.idle_add(self._said, request, relay, "FAILURE")

    def _said(self, request: dict, relay, line: str) -> bool:
        if request not in self._queue or request["relay"] is not relay:
            return False        # annullata nel frattempo
        kind, _space, text = line.partition(" ")
        if kind.startswith("PAM_PROMPT_ECHO"):
            self._ask(request)
        elif kind in ("PAM_ERROR_MSG", "PAM_TEXT_INFO") and request["window"]:
            request["window"].note(unescape(text))
        elif kind == "SUCCESS":
            self._finish(request)
        elif kind == "FAILURE":
            if request["attempts"] < ATTEMPTS and request["window"]:
                request["window"].note(self._labels["password_wrong"])
                self._begin(request)
            else:
                self._finish(request, "Failed")
        return False

    def _ask(self, request: dict) -> None:
        if request["window"]:
            request["window"].ready(True)
            return
        window = request["window"] = PasswordWindow(
            self._labels, request["message"], lambda text: self._answer(request, text))
        window.show()
        self._opened(window)

    def _answer(self, request: dict, password: str | None) -> None:
        if password is None:
            self._finish(request, "Cancelled")
            return
        request["window"].ready(False)
        try:
            self._send(request["relay"], password)
        except OSError:         # polkit ha rinunciato: arriva FAILURE da _read
            pass

    def _finish(self, request: dict, error: str = "") -> None:
        if request not in self._queue:
            return
        self._queue.remove(request)
        if request["relay"]:
            with contextlib.suppress(OSError):
                request["relay"].stdin.close()      # se era ancora in corso, si annulla
        if request["window"]:
            request["window"].close()
            self._opened(None)
        if error:
            request["invocation"].return_dbus_error(f"{self.NAME}.Error.{error}", "")
        else:
            request["invocation"].return_value(None)
        if self._queue and not self._queue[0]["relay"]:
            self._begin(self._queue[0])


def unescape(text: str) -> str:
    """polkit scrive le lettere accentate come \\303\\250."""
    data = re.sub(rb"\\([0-7]{3}|.)", lambda found: (
        bytes([int(found[1], 8) & 255]) if len(found[1]) == 3 else
        {b"n": b" ", b"t": b" "}.get(found[1], found[1])), text.encode())
    return data.decode(errors="replace").strip()


def start(overlay) -> list:
    """I servizi che servono qui; se uno non parte gli altri restano. Vanno chiusi alla fine."""
    def agent():
        found = PolkitAgent(overlay.labels, overlay.write_into)
        overlay.system.run_as_admin = found.run
        return found
    wanted = [lambda: MediaKeys(overlay.media_key), agent] if game_mode.active() else []
    if session.alone():
        wanted.append(lambda: Notifications(overlay.overlay_state.toast))
    elif session.gamescope():
        wanted.append(lambda: NotificationListener(overlay.overlay_state.toast))
    services = []
    for create in wanted:
        try:
            services.append(create())
        except Exception:
            logging.exception("Servizio della sessione FEYORA non avviato")
    return services
