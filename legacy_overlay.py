"""FEYORA Legacy: l'overlay sopra i giochi del desktop, senza Gamescope.

Se il gioco davanti e' collegato (legacy_frame.py) l'HUD finisce dentro i suoi fotogrammi,
altrimenti in una finestra sopra. HudSurface passa da una all'altra da sola, anche mentre il
pannello e' aperto.

Le finestre sono "override-redirect": GNOME le tiene sopra a tutto, anche a un gioco a schermo
intero, senza dare loro il focus. Si chiudono appena non c'e' nulla da mostrare, perche' anche
una finestra trasparente costringe il desktop a ricomporre lo schermo.
"""
from __future__ import annotations

import functools
import logging
import subprocess
import time

import host
import legacy_frame
from gamescope_osd import OsdWindow
from gamescope_panel import OverlayWindow
from gamescope_system import GameSystem, psutil
from legacy_x11 import DamageFrames, DesktopWindows, DesktopX11

MARK = "FEYORA_LEGACY=1"        # nell'ambiente di cio' che apre FEYORA
NVIDIA = ("nvidia-smi", "--format=csv,noheader,nounits",
          "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total")
NVIDIA_SECONDS = 2      # e' un programma da avviare ogni volta
FOLLOW_MS = 250         # ogni quanto si guarda se il gioco davanti e' cambiato
TICK_MS = 16

GAMES = legacy_frame.FrameServer()      # i giochi che accettano l'HUD nei loro fotogrammi


def connect_games() -> None:
    """Da chiamare una volta, all'avvio dell'overlay. Se non riesce restano le finestre."""
    if not legacy_frame.enabled():
        return
    try:
        if legacy_frame.install():
            GAMES.start(DesktopX11().pid)
        else:
            logging.info("Ganci per i giochi non compilati: l'HUD resta in una finestra")
    except Exception:
        logging.exception("HUD dentro i giochi non disponibile")


def disconnect_games() -> None:
    if legacy_frame.enabled():
        legacy_frame.uninstall()
    GAMES.close()


@functools.cache
def _screen() -> DesktopX11:
    """Il collegamento a X11 del solo thread GTK."""
    return DesktopX11()


def _floating(title: str):
    """Una finestra trasparente sopra a tutto, che lascia passare il mouse."""
    import cairo
    from gi.repository import Gtk
    window = Gtk.Window(type=Gtk.WindowType.POPUP, title=title)
    window.set_app_paintable(True)
    window.set_accept_focus(False)
    window.set_visual(window.get_screen().get_rgba_visual())
    window.realize()
    window.input_shape_combine_region(cairo.Region())
    return window


def _monitor():
    """Lo schermo su cui si sta giocando."""
    from gi.repository import Gdk
    display = Gdk.Display.get_default()
    front = display.get_default_screen().get_active_window()
    monitor = (display.get_monitor_at_window(front) if front else display.get_primary_monitor())
    return (monitor or display.get_monitor(0)).get_geometry()


class HudSurface:
    """Dove si disegna una parte dell'HUD: nei fotogrammi del gioco o in una finestra.

    Si usa come una finestra GTK, e solo dal thread GTK. on_move() deve chiamare place().
    """

    def __init__(self, title: str, plane: int, on_move):
        import cairo
        self._cairo, self._plane, self._on_move = cairo, plane, on_move
        self.window = _floating(title)
        self.x11 = _screen()
        self.game = None                # il GameFrame in uso, o None per la finestra
        self._area = (0, 0, 1, 1)       # nello schermo, o nel fotogramma
        self._shown = self._ready = False
        self._opacity = 1.0
        self._image = None
        self._stale, self._used = cairo.Region(), cairo.Region()
        self._flush_id = self._follow_id = self._tick_id = 0
        self._tick = None

    def connect(self, name: str, handler) -> None:
        self.window.connect(name, handler)
        if name == "draw":
            self._draw = handler

    # ------------------------------------------------------------ posto
    def game_in_front(self):
        front = self.x11.front()
        return GAMES.of(self.x11.pid(front)) if front else None

    def place(self, game, x: int, y: int, width: int, height: int) -> None:
        moved, self._area = self._area[2:] != (width, height), (x, y, width, height)
        if game is not self.game or game and moved:
            self._leave_game()
            self.game = game
            if game:
                self._image = self._cairo.ImageSurface(self._cairo.FORMAT_ARGB32, width, height)
                self.window.hide()
            if self._tick:
                self._run_ticks()
        if not game:
            self.window.move(x, y)
            self.window.resize(width, height)
        if self._shown:
            self._reveal()

    def _leave_game(self) -> None:
        if self.game:
            self.game.set_opacity(self._plane, 0)
        self.game = self._image = None
        self._ready = False
        self._stale, self._used = self._cairo.Region(), self._cairo.Region()

    def _follow(self) -> bool:
        if self.game:
            self.game.check(self._plane)
        if self.game_in_front() is not self.game:
            self._on_move()
        return True

    # ------------------------------------------------------------ come una finestra GTK
    def get_mapped(self) -> bool:
        return self._shown

    def get_size(self) -> tuple[int, int]:
        return self._area[2:]

    def get_allocated_width(self) -> int:
        return self._area[2]

    def get_allocated_height(self) -> int:
        return self._area[3]

    def show(self) -> None:
        from gi.repository import GLib
        if not self._shown:
            self._shown = True
            self._follow_id = GLib.timeout_add(FOLLOW_MS, self._follow)
        self._reveal()

    def _reveal(self) -> None:
        if not self.game:
            self.window.show()
        self.set_opacity(self._opacity)

    def hide(self) -> None:
        from gi.repository import GLib
        if self._shown:
            GLib.source_remove(self._follow_id)
        self._shown = False
        self._leave_game()
        self.window.hide()

    def set_visible(self, visible: bool) -> None:
        self.show() if visible else self.hide()

    def destroy(self) -> None:
        self.hide()
        self._stop_ticks()
        self.window.destroy()

    def set_opacity(self, value: float) -> None:
        self._opacity = value
        if self.game:       # finche' non c'e' un disegno nuovo si vedrebbe quello di prima
            self.game.set_opacity(self._plane, value if self._shown and self._ready else 0)
        else:
            self.window.set_opacity(value)

    # ------------------------------------------------------------ disegno
    def queue_draw(self) -> None:
        self.queue_draw_area(0, 0, *self._area[2:])

    def queue_draw_area(self, x: int, y: int, width: int, height: int) -> None:
        if not self.game:
            self.window.queue_draw_area(x, y, width, height)
            return
        from gi.repository import GLib
        area = self._cairo.Region(self._cairo.RectangleInt(x, y, width, height))
        area.intersect(self._cairo.RectangleInt(0, 0, *self._area[2:]))
        self._stale.union(area)
        if not self._flush_id:
            self._flush_id = GLib.idle_add(self._flush, priority=GLib.PRIORITY_HIGH_IDLE + 20)

    def _flush(self) -> bool:
        """Ridisegna solo cio' che e' cambiato, poi consegna al gioco tutto l'HUD."""
        self._flush_id = 0
        if not self.game or not self._shown or self._stale.is_empty():
            return False
        context = self._cairo.Context(self._image)
        for index in range(self._stale.num_rectangles()):
            area = self._stale.get_rectangle(index)
            context.rectangle(area.x, area.y, area.width, area.height)
        context.clip()
        self._draw(self, context)
        self._used.union(self._stale)
        self._stale = self._cairo.Region()
        self.game.paint(self._plane, self._image, *self._area[:2], self._used.get_extents())
        if not self._ready:
            self._ready = True
            self.set_opacity(self._opacity)
        return False

    # ------------------------------------------------------------ animazione
    def add_tick_callback(self, tick) -> int:
        self._tick = tick
        self._run_ticks()
        return 1

    def get_frame_time(self) -> float:
        return time.monotonic() * 1e6

    def _run_ticks(self) -> None:
        """Una finestra nascosta non ha un orologio: col gioco se ne usa uno normale."""
        from gi.repository import GLib
        self._stop_ticks()
        if self.game:
            self._tick_id = GLib.timeout_add(
                TICK_MS, lambda: self._advance(self), priority=GLib.PRIORITY_DEFAULT)
        else:
            self._tick_id = self.window.add_tick_callback(
                lambda _window, clock: self._advance(clock))
        self._ticks_in_game = bool(self.game)

    def _advance(self, clock) -> bool:
        running = self._tick_id
        more = self._tick(self, clock)
        if self._tick_id != running:
            return False        # intanto l'HUD ha cambiato posto, e orologio
        if not more:
            self._tick, self._tick_id = None, 0
        return more

    def _stop_ticks(self) -> None:
        from gi.repository import GLib
        if self._tick_id and self._ticks_in_game:
            GLib.source_remove(self._tick_id)
        elif self._tick_id:
            self.window.remove_tick_callback(self._tick_id)
        self._tick_id = 0


class DesktopOverlay(OverlayWindow):
    def _open_window(self, _area):
        return HudSurface("FEYORA Overlay", legacy_frame.PANEL, self._settle)

    def _show_window(self) -> None:
        if not self.window.get_mapped():
            self._settle()
            self.window.show()

    def _settle(self) -> None:
        """Sceglie fra gioco e finestra, e prende le misure di quello scelto."""
        game = self.window.game_in_front()
        area = _monitor()
        x, y, width, height = (0, 0, *game.size) if game else (area.x, area.y, area.width,
                                                               area.height)
        scale = min(height / 1080, width / 1920)
        if scale != self.scale:
            self.scale, self._background = scale, ("", None)
        self.window.place(game, x, y, width, height)
        self._redraw()

    def _apply_opacity(self) -> None:
        super()._apply_opacity()
        if not self.visible and not self._shown() and self._still():
            self.window.hide()

    def move_pointer(self, _place: tuple | None) -> None:
        """Il puntatore vero lo mostra gia' il desktop."""


class DesktopOsd(OsdWindow):
    """Grande quanto il solo riquadro: il resto dello schermo resta libero."""

    def __init__(self):
        super().__init__()
        self._place = None

    def _conceal(self, hidden: bool) -> None:
        self.window.set_visible(not hidden)

    def _fit(self, _output: tuple | None) -> bool:
        if not self.window:
            self.window, self._place = HudSurface("FEYORA OSD", legacy_frame.COUNTER,
                                                  self._settle), None
            self.window.connect("draw", self._draw)
        return self._settle()

    def _settle(self) -> bool:
        game = self.window.game_in_front()
        area = _monitor()
        self.size = game.size if game else (area.width, area.height)
        self.scale = min(self.size[1] / 1080, self.size[0] / 1920)
        x, y, *size = super()._card()
        place = (x, y, *size) if game else (area.x + x, area.y + y, *size)
        if (game, place) == self._place:
            return False
        self._place = game, place
        self.window.place(game, *place)
        self.window.queue_draw()
        return True

    def _card(self) -> tuple[int, int, int, int]:
        return 0, 0, *self._place[1][2:]


class GameFrames(DamageFrames):
    """Se il gioco e' collegato la durata dei fotogrammi la dice lui, senza passare da X11."""

    def _arrived(self) -> list[float]:
        times = super()._arrived()
        game = GAMES.of(self._wanted.get(self._front, 0))
        return game.times() if game else times


class DesktopSystem(GameSystem):
    def __init__(self, *arguments, **options):
        # Il gioco va distinto dagli altri programmi aperti sul desktop: {finestra: e' di FEYORA}.
        self._ours: dict[int, bool] = {}
        self._nvidia_at, self._nvidia_data = -NVIDIA_SECONDS, {}
        super().__init__(*arguments, **options)

    _connect, _open_windows, _open_frames = DesktopX11, DesktopWindows, GameFrames

    # ------------------------------------------------------------ finestre
    def _windows(self) -> list[tuple[int, int]]:
        known = super()._windows()
        # Durante un avvio cio' che si apre e' il gioco, anche se lo apre un client gia' acceso.
        self._ours = {window: self._ours[window] if window in self._ours
                      else self._counting or self._opened_here(pid) for window, pid in known}
        return known

    def _opened_here(self, pid: int) -> bool:
        """Vero per cio' che ha aperto FEYORA e per ogni gioco di Steam."""
        try:
            return bool(pid) and (host.has_environment(pid, MARK) is True
                                  or self._steam_reaper(pid) is not None)
        except psutil.Error:
            return False

    def _candidates(self) -> list[tuple[int, int]]:
        return [item for item in self._windows() if self._ours[item[0]]]

    def loading_windows(self, everything: bool = False) -> list:
        """Un gioco rimasto dietro FEYORA vale come nascosto: LaunchWatch lo porta davanti."""
        front = self.windows.front()
        return [item._replace(hidden=item.window != front)
                for item in super().loading_windows(everything)
                if everything or item.client or self._ours.get(item.window)]

    # ------------------------------------------------------------ fotogrammi
    def _watch_frames(self) -> None:
        front = self.windows.front()
        self._frames.watch({window: pid for window, pid in self.windows.known()
                            if pid != self.launcher_pid and (self._counting or window == front)},
                           front)

    def osd_sample(self):
        frames, sample = self._frames, super().osd_sample()
        if self._frames:
            self._watch_frames()
        elif frames:
            frames.close()
        return sample

    def count_frames(self, active: bool):
        drawn = super().count_frames(active)
        if active:
            self._watch_frames()
        return drawn

    def performance(self) -> dict:
        data = super().performance()
        if self._gpu:
            return data
        if time.monotonic() - self._nvidia_at >= NVIDIA_SECONDS:
            self._nvidia_at, self._nvidia_data = time.monotonic(), self._nvidia()
        return {**data, **self._nvidia_data}

    @staticmethod
    def _nvidia() -> dict:
        """Le schede NVIDIA non pubblicano questi dati in /sys: li da' il programma del driver."""
        if not host.which(NVIDIA[0]):
            return {}
        try:
            output = host.run(NVIDIA, capture_output=True, text=True, timeout=2, check=False).stdout
        except (OSError, subprocess.TimeoutExpired):
            return {}

        def number(text):       # "[N/A]" quando la scheda non lo sa
            return float(text) if text.strip().replace(".", "", 1).isdigit() else None
        values = [number(text) for text in (output.splitlines() or [""])[0].split(",")]
        if len(values) != 4:
            return {}
        load, temperature, used, total = values
        return {"gpu": load, "gpu_temp": temperature,
                "vram": (used * 2**20, total * 2**20) if used is not None and total else None}

    # ------------------------------------------------------------ cio' che faceva Gamescope
    def _load_remembered(self) -> dict:
        return {}       # filtri: qui non ci sono

    def set_fps_limit(self, value: int) -> None:
        GAMES.set_fps_limit(value)
        self.fps_limit = value

    def can_limit_fps(self) -> bool:
        """Lo applica il gancio dentro il gioco: senza, non c'e' modo."""
        game = self.game()
        return not game or GAMES.of(game["pid"]) is not None

    def _set_screen(self, name: str, enabled: bool) -> None:
        pass

    def blur(self, enabled: bool) -> None:
        pass

    def _capture(self, path: str, _seconds: float = 0) -> None:
        window = self.windows.front()
        with GAMES.hidden(self.x11.pid(window) if window else 0):
            self.x11.capture(window, path)

    def close(self) -> None:
        super().close()
        if self._frames:
            self._frames.close()
        disconnect_games()
