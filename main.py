import os
import sys
import socket
import secrets
import threading
import time
import logging
import subprocess
from logging.handlers import RotatingFileHandler

import paths
import session

WINDOW_TITLE = "FEYORA Launcher"
MUTEX_NAME = "Local\\FEYORA.Launcher.SingleInstance"


# ---------------------------------------------------------------- log
class _LogWriter:
    """Sostituto di stdout/stderr quando non c'e' una console (exe --windowed, pythonw)."""
    def __init__(self, level):
        self.level = level

    def write(self, msg):
        msg = (msg or "").strip()
        if msg:
            logging.log(self.level, msg)

    def flush(self):
        pass

    def isatty(self):
        return False


def setup_logging():
    os.makedirs(paths.USER_DIR, exist_ok=True)
    handler = RotatingFileHandler(paths.LOG_FILE, maxBytes=512_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler],
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if sys.stdout is None:
        sys.stdout = _LogWriter(logging.INFO)
    if sys.stderr is None:
        sys.stderr = _LogWriter(logging.ERROR)


def fatal(msg):
    logging.error(msg)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, WINDOW_TITLE, 0x10)
        except Exception:
            pass


# ---------------------------------------------------------------- istanza singola
_mutex_handle = None


def already_running():
    global _mutex_handle
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _mutex_handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def focus_existing_window():
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
    except Exception:
        logging.exception("Impossibile portare in primo piano la finestra esistente")


def _hud_action_argument():
    """Returns a supported action requested by the optional Game Bar widget."""
    import urllib.parse
    from gamebar_widget_actions import GAMEBAR_WIDGET_ACTION_IDS, GAMEBAR_WIDGET_MAGPIE_MODE_BASE
    for arg in sys.argv[1:]:
        parsed = urllib.parse.urlparse(arg)
        # Older FEYORA Home packages used this shorter URI. Keep it working
        # while current Home and the Game Bar widget share the action route.
        if parsed.scheme == "feyora-hud" and parsed.netloc == "launch":
            return GAMEBAR_WIDGET_ACTION_IDS.get("launcher")
        if parsed.scheme == "feyora-hud" and parsed.netloc == "action":
            action = urllib.parse.unquote(parsed.path.lstrip("/"))
            if action in GAMEBAR_WIDGET_ACTION_IDS:
                return GAMEBAR_WIDGET_ACTION_IDS[action]
            if action.startswith("magpie_mode_"):
                try:
                    index = int(action[len("magpie_mode_"):])
                    return GAMEBAR_WIDGET_MAGPIE_MODE_BASE + index if index >= 0 else None
                except ValueError:
                    return None
    return None


def _dispatch_hud_action(action):
    if not action:
        return False
    import ctypes
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    hwnd = user32.FindWindowW("FEYORA_HUD_WINDOW", None)
    if not hwnd:
        return False
    return bool(user32.PostMessageW(hwnd, 0x8000 + 20, action, 0))


# ---------------------------------------------------------------- server interno
def start_server():
    """Avvia FastAPI su una porta libera. Ritorna (uvicorn_server, port, token) o None."""
    import uvicorn
    import server

    token = secrets.token_urlsafe(32)

    # Il socket viene aperto qui e passato a uvicorn: nessuna porta fissa, nessuna race.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((server.HOST, 0))
    port = sock.getsockname()[1]

    server.PORT = port
    server.SESSION_TOKEN = token

    config = uvicorn.Config(
        server.app,
        log_config=None,
        log_level="warning",
        access_log=False,
        # Usa il parser HTTP Python standard: evita moduli opzionali stale
        # rimasti da installazioni precedenti dell'EXE.
        http="h11",
        # FEYORA usa solo HTTP locale; evita il caricamento del supporto
        # WebSocket opzionale, non necessario e non incluso nell'EXE.
        ws="none",
    )
    srv = uvicorn.Server(config)

    def _run():
        try:
            srv.run(sockets=[sock])
        except Exception:
            logging.exception("Il server interno si e' fermato")

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()

    deadline = time.time() + 60   # la prima scansione delle librerie puo' essere lenta
    while not srv.started:
        if not thread.is_alive() or time.time() > deadline:
            return None
        time.sleep(0.05)

    logging.info("Server pronto su 127.0.0.1:%s", port)
    return srv, port, token


# ---------------------------------------------------------------- finestra nativa
class NativeApi:
    def __init__(self):
        self._window = None
        self._images = None
        self._shop = None

    def google_images(self, name, *options):
        """Google Immagini sopra la pagina; False dove non si puo' e serve il browser."""
        if not sys.platform.startswith("linux") or not self._window:
            return False
        if not self._images:
            from image_search import ImageSearch
            self._images = ImageSearch(self._window)
        return self._images.command(name, *options)

    def shop_page(self, name, *options):
        """La pagina di un negozio sopra FEYORA; False dove non si puo' e serve il browser."""
        if not sys.platform.startswith("linux") or not self._window:
            return False
        if not self._shop:
            from shop_page import Shop
            self._shop = Shop(self._window)
        return self._shop.command(name, *options)

    def toggle_fullscreen(self):
        if self._window:
            self._window.toggle_fullscreen()
            return self._window.fullscreen
        return False

    def close(self):
        if self._window:
            self._window.destroy()

    def minimize(self):
        if self._window:
            self._window.minimize()


def make_file_dialog(window):
    types = {
        "image": ("File Immagine (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.gif)", "Tutti i file (*.*)"),
        "exe": (("App e giochi (*.AppImage;*.sh;*.x86_64)" if sys.platform.startswith("linux")
                 else "App e giochi (*.exe;*.lnk;*.bat;*.url)"), "Tutti i file (*.*)"),
    }

    def pick(kind="image"):
        import webview
        if kind == "folder":
            folder_dialog = getattr(webview, "FileDialog", None)
            dialog_type = folder_dialog.FOLDER if folder_dialog else webview.FOLDER_DIALOG
            result = window.create_file_dialog(dialog_type, allow_multiple=False)
            return result[0] if result else None
        dialog_type = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        result = window.create_file_dialog(
            dialog_type,
            allow_multiple=False,
            file_types=types.get(kind, types["image"]),
        )
        return result[0] if result else None
    return pick


def allow_sound_at_startup(base_url):
    """WebKitGTK blocca l'audio fino al primo clic, che con il controller non arriva mai.

    Il permesso vale solo per la pagina locale di FEYORA."""
    from webview.platforms import gtk
    original = gtk.BrowserView.on_navigation

    def on_navigation(view, webview_, decision, decision_type):
        if type(decision) is gtk.webkit.NavigationPolicyDecision:
            action = decision.get_navigation_action()
            if action.get_frame_name() != "_blank" and action.get_request().get_uri().startswith(base_url):
                decision.use_with_policies(gtk.webkit.WebsitePolicies(
                    autoplay=gtk.webkit.AutoplayPolicy.ALLOW))
                return True
        return original(view, webview_, decision, decision_type)

    gtk.BrowserView.on_navigation = on_navigation


def report_ready():
    """Dice alla sessione senza GNOME che FEYORA e' comparsa: altrimenti aprirebbe GNOME."""
    import game_mode
    try:
        game_mode.request("ready")
    except game_mode.GameModeError:
        logging.warning("Sessione FEYORA non raggiungibile")


def main():
    if "--feyora-hud-host" in sys.argv:
        setup_logging()
        logging.info("Avvio processo nativo FEYORA HUD")
        from hud_host import run as run_hud_host
        return run_hud_host()
    if "--feyora-gamescope-hud" in sys.argv:
        setup_logging()
        logging.info("Avvio overlay FEYORA per Gamescope")
        from gamescope_hud import run_host
        return run_host()
    setup_logging()
    if "--gamemode" in sys.argv:    # voce "Modalita' gioco" dell'icona
        import game_mode
        import host
        try:
            game_mode.enter()
        except game_mode.GameModeError as exc:
            message = ("Modalità gioco non installata: serve la password"
                       if str(exc) == "gamemode_cancelled" else "La modalità gioco non si è avviata")
            host.run(["notify-send", "-a", "FEYORA", "FEYORA", message], check=False)
            return 1
        return 0
    logging.info("Avvio FEYORA (frozen=%s, dati in %s)", paths.FROZEN, paths.DATA_DIR)
    widget_action = _hud_action_argument()

    if already_running():
        logging.info("Istanza gia' in esecuzione: porto in primo piano quella esistente")
        if not _dispatch_hud_action(widget_action):
            focus_existing_window()
        return 0

    started = start_server()
    if not started:
        fatal("Impossibile avviare il server interno di FEYORA.\n\nDettagli nel file:\n" + paths.LOG_FILE)
        return 1
    srv, port, token = started

    if sys.platform == "win32":
        browser_args = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
        autoplay_arg = "--autoplay-policy=no-user-gesture-required"
        if autoplay_arg not in browser_args:
            os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"{browser_args} {autoplay_arg}".strip()

    if session.legacy() and os.path.exists("/proc/driver/nvidia/version"):
        # Col driver NVIDIA, WebKitGTK puo' lasciare la finestra vuota se le passa le immagini
        # dalla memoria della scheda: cosi' le copia. Non WEBKIT_DISABLE_DMABUF_RENDERER, che fa
        # disegnare tutto al processore: 3 fotogrammi al secondo invece di 60.
        os.environ.setdefault("WEBKIT_DMABUF_RENDERER_FORCE_SHM", "1")

    import webview
    import server

    settings = server._settings_with_defaults(server.load_data())
    manager = None
    widget_service = None
    gamepad_bridge = None
    fullscreen_windows = None
    server.hud_controller = None
    if sys.platform == "win32":
        from gamebar_settings import GameBarSettings
        from hud_manager import HudManager
        manager = HudManager(GameBarSettings(), settings.get("hud_keyboard_shortcut", "ctrl_alt_f10"),
                             settings.get("hud_controller_combo", "start_select"),
                             f"http://{server.HOST}:{port}/api/media/control", token,
                             f"http://{server.HOST}:{port}", settings.get("hud_mode", "native"))
        server.hud_controller = manager
        # Game Bar is a separate client: it must work even when native HUD is off.
        from gamebar_service import GameBarService
        try:
            widget_service = GameBarService(f"http://{server.HOST}:{port}", token)
            widget_service.start()
        except Exception:
            logging.exception("Impossibile inizializzare i servizi dell'estensione Game Bar")
        try:
            hud_enabled = bool(server._settings_with_defaults(server.load_data()).get("hud_enabled"))
            # Also repairs a stale Game Bar state after an interrupted launcher exit.
            manager.set_enabled(hud_enabled, settings.get("hud_mode", "native"))
            if widget_action:
                _dispatch_hud_action(widget_action)
        except Exception:
            logging.exception("Impossibile inizializzare FEYORA HUD")
    elif sys.platform.startswith("linux"):
        import game_mode
        from gamescope_hud import GamescopeHudManager
        if session.gamescope():
            from gamescope_fullscreen import FullscreenWindows
            fullscreen_windows = FullscreenWindows()
        manager = GamescopeHudManager("guide")
        manager.language = str(settings.get("lang") or "it")
        manager.server = f"http://{server.HOST}:{port} {server.SESSION_COOKIE}={token}"
        server.hud_controller = manager
        try:
            hud_enabled = bool(server._settings_with_defaults(server.load_data()).get("hud_enabled"))
            # Senza desktop fa anche cio' che di solito fa GNOME: non si puo' spegnere.
            manager.set_enabled(hud_enabled or game_mode.active())
            if game_mode.boots() and not game_mode.active():    # il monitor puo' cambiare
                threading.Thread(target=game_mode.remember_desktop, daemon=True).start()
        except Exception:
            logging.exception("Impossibile inizializzare FEYORA HUD Gamescope")

    try:
        start_fs = bool(server._settings_with_defaults(server.load_data()).get("start_fullscreen", True))
    except Exception:
        start_fs = True
    api = NativeApi()
    window_url = f"http://{server.HOST}:{port}/?t={token}"
    # Qui i controller li legge FEYORA: la pagina non sa se davanti c'e' un gioco.
    native_gamepad = sys.platform.startswith("linux") and (session.gamescope() or session.legacy())
    if native_gamepad:
        window_url += "&native_gamepad=1"
    window = webview.create_window(
        title=WINDOW_TITLE,
        url=window_url,
        js_api=api,
        width=1280,
        height=720,
        fullscreen=start_fs or session.alone(),
        background_color="#060812",
        text_select=False,
        confirm_close=False,
    )
    api._window = window
    server.file_dialog_hook = make_file_dialog(window)
    if native_gamepad:
        from gamescope_hud import GamescopeGamepadBridge
        gamepad_bridge = GamescopeGamepadBridge(window)
        window.events.loaded += gamepad_bridge.start
    if session.alone():
        window.events.loaded += report_ready

    if sys.platform.startswith("linux"):
        try:
            from gi.repository import GLib
            GLib.set_prgname(os.environ.get("FLATPAK_ID") or "org.feyora.Launcher")    # cosi' GNOME trova l'icona per il dock
        except Exception:
            logging.exception("Nome dell'applicazione non impostato")
        try:
            allow_sound_at_startup(f"http://{server.HOST}:{port}/")
        except Exception:
            logging.exception("Audio all'avvio non autorizzato: partira' al primo comando")

    try:
        webview.start(gui="edgechromium" if sys.platform == "win32" else "gtk", debug=False)
    finally:
        if gamepad_bridge:
            gamepad_bridge.stop()
        if widget_service:
            widget_service.close()
        if fullscreen_windows:
            fullscreen_windows.close()
    if manager:
        try:
            manager.set_enabled(False)
        except Exception:
            logging.exception("Impossibile arrestare FEYORA HUD alla chiusura del launcher")
    srv.should_exit = True
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        logging.exception("Errore fatale")
        if "--feyora-hud-host" not in sys.argv:
            fatal("FEYORA si e' chiuso a causa di un errore.\n\nDettagli nel file:\n" + paths.LOG_FILE)
        code = 1
    sys.exit(code)
