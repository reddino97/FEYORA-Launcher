"""Finestra del pannello: disegna e anima una View (thread GTK)."""
from __future__ import annotations

import math
import time

from gamescope_canvas import DARK, DISABLED, TEXT, Canvas, Spring, ease, fade, mix
from gamescope_canvas import overlay_window
from gamescope_keyboard import COLUMNS
from gamescope_view import Toast, Typing, View

# A differenza di GAMESCOPE_EXTERNAL_OVERLAY viene adattato alla risoluzione dello schermo.
OVERLAY_ATOM = b"STEAM_OVERLAY"

# Misure riferite a uno schermo alto 1080.
PANEL_WIDTH, PANEL_HEIGHT, PANEL_BOTTOM, MARGIN = 1120, 380, 48, 30
INNER = PANEL_WIDTH - 2 * MARGIN
TABS_Y, INFO_Y, TILES_Y, FOOTER_Y = 42, 126, 254, 349
TILE_HEIGHT, ART = 128, 92
POPUP_WIDTH, POPUP_MAX, POPUP_GAP, ROW, GROUP = 560, 520, 16, 50, 36
POPUP_TOP, POPUP_END = 62, 14       # titolo e margine sotto l'elenco
FIELD = 58                          # casella della password, sopra i tasti
# Nero al 75%, sopra il gioco che Gamescope sfoca in tempo reale. Gamescope mescola in luce
# lineare: per vedere passare un quarto della luminosita' ne serve un ventesimo.
GLASS = (0, 0, 0, 0.95)
MUTED = (0.80, 0.84, 0.89, 1)       # piu' chiaro del solito: si legge anche su un gioco bianco
POINTER = 40                        # altezza del puntatore del mouse gamepad
BUTTONS = {"A": (0.45, 0.80, 0.38, 1), "B": (0.93, 0.40, 0.36, 1),
           "X": (0.36, 0.64, 0.98, 1), "Y": (0.96, 0.76, 0.26, 1)}
# Colori e simboli dei tasti PlayStation nella stessa posizione.
PLAYSTATION = {"A": (0.55, 0.70, 0.98, 1), "B": (0.98, 0.45, 0.45, 1),
               "X": (0.94, 0.60, 0.84, 1), "Y": (0.35, 0.85, 0.70, 1)}
TRIGGERS = {"LB": "L1", "RB": "R1", "LT": "L2", "RT": "R2"}
CONFIRM_SECONDS = 4
BOARD_WIDTH, BOARD_ROW, BOARD_EDGE = 860, 58, 44    # tastiera da sola; distanza dal bordo
TOAST_TOP, TOAST_HEIGHT, TOAST_MAX = 40, 84, 1340


def clock_text(seconds: float) -> str:
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def on_screen(place: tuple, width: int, height: int) -> tuple[float, float]:
    """Dal punto di una finestra a quello dello schermo: Gamescope la ingrandisce e la centra."""
    x, y, window_width, window_height, _pressed = place
    scale = min(width / window_width, height / window_height)
    return ((width - window_width * scale) / 2 + x * scale,
            (height - window_height * scale) / 2 + y * scale)


def _row_height(row) -> int:
    return ROW if row.key else GROUP


def _row_top(popup, index: int) -> int:
    return sum(map(_row_height, popup.rows[:index]))


def _popup_height(popup) -> int:
    if popup.keyboard:
        return POPUP_TOP + FIELD + ROW * (len(popup.keyboard.rows) + 1) + POPUP_END
    return min(POPUP_MAX, POPUP_TOP + _row_top(popup, len(popup.rows)) + POPUP_END)


class OverlayWindow:
    """Disegna e anima il pannello. Va creata e usata solo dal thread GTK.

    Le animazioni avanzano nel frame clock di GTK e si fermano appena tutto e' fermo:
    il pannello immobile o chiuso non ridisegna nulla.
    """

    EVENT_SECONDS = 0.6  # durata massima degli effetti a tempo (pressione, entrata)

    def __init__(self, on_drawn):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is None or "X11" not in type(display).__name__:
            raise RuntimeError("L’overlay richiede un display X11.")
        self.on_drawn = on_drawn
        self.canvas = Canvas()
        self._reset_motion()

        area = display.get_monitor(0).get_geometry()
        self.scale = min(area.height / 1080, area.width / 1920)
        self.window = self._open_window(area)
        self.window.connect("draw", self._draw)
        self.window.connect("delete-event", lambda *_args: True)

    # ------------------------------------------------------------ finestra
    def _open_window(self, area):
        from gi.repository import Gtk
        window = Gtk.Window(title="FEYORA Overlay")
        window.set_app_paintable(True)
        window.set_decorated(False)
        window.set_accept_focus(False)
        window.set_default_size(area.width, area.height)
        window.set_visual(window.get_screen().get_rgba_visual())
        overlay_window(window, OVERLAY_ATOM)
        return window

    def _show_window(self) -> None:
        self.window.show()

    # ------------------------------------------------------------ animazione
    def _reset_motion(self) -> None:
        self.view = View()
        self.accent, self.playstation = "", False
        self.popup = None           # resta anche in chiusura, per farla svanire
        self.reduced = False
        self.visible = False
        self.open = Spring(0, 380, 30)
        self.drop = Spring(0, 300, 30)      # l'avviso che scende dall'alto
        self.toast, self.toast_until = None, 0.0
        self.board = Spring(0, 420, 32)     # la tastiera per gli altri programmi
        self.typing = None
        self.tab, self.select = Spring(0, 420, 36), Spring(0, 520, 34)
        self.pop, self.row, self.scroll = Spring(0, 460, 34), Spring(0, 620, 40), Spring(0, 420, 38)
        self.meters: list[Spring] = []
        self.active: list[Spring] = []
        self.direction = 1
        self.clock = 0.0            # secondi di animazione trascorsi
        self.entered = self.pressed = self.noted = -10.0
        self.values_changed: dict[int, float] = {}
        self._background = ("", None)       # tema e superficie gia' composta
        self.pointer = None                 # come lo descrive PadMouse
        self._last_frame = 0
        self._tick_id = 0

    def update(self, visible: bool, view: View, reduced: bool = False, accent: str = "",
               playstation: bool = False) -> None:
        previous, self.view, self.reduced = self.view, view, reduced
        same_look = (accent, playstation) == (self.accent, self.playstation)
        self.accent, self.playstation = accent, playstation
        if visible and self.visible and view == previous and same_look:
            return   # aggiornamento periodico senza novita'
        opening = visible and not self.visible
        self.visible = visible
        self.open.target = 1 if visible else 0
        if visible:
            self.drop.jump(0)       # il pannello prende il posto dell'avviso
            self.board.jump(0)
            self.board.target = 0
            self._follow(previous, view, opening)
        if reduced:
            for spring in self._springs():
                spring.jump(spring.target)
            self.entered = self.pressed = self.noted = -10.0
            self.values_changed.clear()
        self._apply_opacity()
        if visible:
            self._show_window()
        self._redraw()
        if not self._tick_id and not self._still():
            self._last_frame = 0
            self._tick_id = self.window.add_tick_callback(self._tick)

    def show_toast(self, toast: Toast | None, accent: str = "", playstation: bool = False,
                   reduced: bool = False) -> None:
        """Avviso sopra il gioco. Col pannello aperto non serve: lo dice il pannello."""
        from gi.repository import GLib
        if self.visible:
            toast = None
        if toast:
            self.toast, self.accent, self.playstation = toast, accent, playstation
            self.toast_until = time.monotonic() + toast.seconds
            GLib.timeout_add(int(toast.seconds * 1000) + 50, self._expire_toast)
            self._show_window()
        self.reduced = reduced
        self.drop.target = 1 if toast else 0
        self._animate()

    def _expire_toast(self) -> bool:
        if self.drop.target and time.monotonic() >= self.toast_until:
            self.drop.target = 0
            self._animate()
        return False

    def show_typing(self, typing: Typing | None, accent: str = "", playstation: bool = False,
                    reduced: bool = False) -> None:
        """La tastiera per scrivere nel programma davanti; None la toglie."""
        if typing:
            self.typing, self.accent, self.playstation = typing, accent, playstation
            self.toast_until = self.drop.target = 0
            self._show_window()
        self.reduced = reduced
        self.board.target = 1 if typing and not self.visible else 0
        self._animate()

    def _animate(self) -> None:
        if self.reduced:
            self.drop.jump(self.drop.target)
            self.board.jump(self.board.target)
        self._apply_opacity()
        self._redraw()
        if not self._tick_id and not self._still():
            self._last_frame = 0
            self._tick_id = self.window.add_tick_callback(self._tick)

    def _follow(self, previous: View, view: View, opening: bool) -> None:
        """Trasforma le differenze fra due viste in movimento."""
        changed = opening or view.section != previous.section
        if changed:
            count = max(1, len(view.tabs))
            step = (view.section - previous.section) % count
            self.direction = 0 if opening else 1 if step <= count / 2 else -1
            self.entered = self.clock
            self.meters, self.active = [], []
            self.values_changed.clear()
            self.select.jump(view.selected)
            if opening:
                self.tab.jump(view.section)
                self.pressed = -10.0
        else:
            for index, (old, new) in enumerate(zip(previous.tiles, view.tiles)):
                if old.value != new.value:
                    self.values_changed[index] = self.clock
        self.tab.target, self.select.target = view.section, view.selected
        for springs, targets in ((self.meters, [item.fraction for item in view.meters]),
                                 (self.active, [float(item.active) for item in view.tiles])):
            while len(springs) < len(targets):
                springs.append(Spring(0, 90, 19) if springs is self.meters
                               else Spring(0, 300, 30))
            for spring, target in zip(springs, targets):
                spring.target = target
        if view.presses != previous.presses:
            self.pressed = self.clock
        if view.message != previous.message:
            self.noted = self.clock
        self._follow_popup(view.popup)

    def _follow_popup(self, popup) -> None:
        self.pop.target = 1 if popup else 0
        if not popup:
            return
        self.popup = popup
        if popup.keyboard:
            return
        top, total = _row_top(popup, popup.selected), _row_top(popup, len(popup.rows))
        shown = _popup_height(popup) - POPUP_TOP - POPUP_END
        # Tiene la riga scelta (e il titolo del suo gruppo) dentro la parte visibile.
        low, high = top + ROW - shown, top - GROUP
        self.row.target = top
        self.scroll.target = max(0, min(total - shown, max(low, min(self.scroll.target, high))))
        if self.pop.value < 0.05:
            self.row.jump(self.row.target)
            self.scroll.jump(self.scroll.target)

    def _springs(self):
        return (self.open, self.drop, self.board, self.tab, self.select, self.pop, self.row, self.scroll,
                *self.meters, *self.active)

    def _settled(self) -> bool:
        latest = max(self.entered, self.pressed, self.noted, *self.values_changed.values())
        return (all(item.settled() for item in self._springs())
                and self.clock - latest > self.EVENT_SECONDS)

    def _still(self) -> bool:
        if not self.visible:
            return self.open.settled() and self.drop.settled() and self.board.settled()
        return self._settled() and (
            self.reduced or not (self.view.playing or self.view.confirm_until))

    def _tick(self, _widget, frame_clock) -> bool:
        now = frame_clock.get_frame_time() / 1e6
        self._advance(min(0.05, now - self._last_frame) if self._last_frame else 1 / 60)
        self._last_frame = now
        self._apply_opacity()
        # Musica in corso e tutto il resto fermo: basta la fascia del brano.
        self._redraw(only_headline=self.visible and self.view.playing and self._settled()
                     and not self.view.confirm_until)
        if self._still():
            self._tick_id = 0
            return False
        return True

    def _advance(self, seconds: float) -> None:
        self.clock += seconds
        # La chiusura e' piu' svelta dell'apertura: chi chiude vuole tornare al gioco.
        for spring in self._springs():
            spring.step(seconds * (1.9 if spring is self.open and not self.visible else 1))

    def _apply_opacity(self) -> None:
        # Gamescope continua a mostrare l'ultima immagine di un overlay chiuso con
        # hide(): la finestra resta quindi aperta e si agisce sull'opacita'.
        # Col puntatore in vista resta piena, e a svanire e' il disegno del pannello.
        self.window.set_opacity(1.0 if self.pointer else self._shown())

    def _shown(self) -> float:
        return max(0.0, min(1.0, max(
            self.open.value, self.drop.value, self.board.value) * 1.25))

    # ------------------------------------------------------------ puntatore
    def move_pointer(self, place: tuple | None) -> None:
        """place = quello di PadMouse, o None per toglierlo."""
        if place == self.pointer:
            return
        old, self.pointer = self.pointer, place
        self._apply_opacity()
        if place:
            self._show_window()
        for item in filter(None, (old, place)):
            x, y = on_screen(item, *self.window.get_size())
            margin = int(POINTER * self.scale)
            self.window.queue_draw_area(int(x) - margin, int(y) - margin, margin * 3, margin * 3)

    def _draw_pointer(self, width: int, height: int) -> None:
        canvas, context = self.canvas, self.canvas.context
        context.save()
        context.translate(*on_screen(self.pointer, width, height))
        context.scale(self.scale, self.scale)
        if self.pointer[-1]:        # tasto premuto
            canvas.rounded(-22, -22, 44, 44, 22, fade(canvas.accent, 0.35))
            canvas.rounded(-22, -22, 44, 44, 22, canvas.accent, outline=3)
        context.scale(POINTER / 20, POINTER / 20)
        for index, (x, y) in enumerate(((0, 0), (0, 16.5), (3.9, 12.9), (6.6, 19.2), (9.4, 18),
                                        (6.8, 11.9), (12, 11.6))):
            (context.line_to if index else context.move_to)(x, y)
        context.close_path()
        context.set_line_join(canvas.cairo.LINE_JOIN_ROUND)
        context.set_source_rgba(*DARK[:3], 1)
        context.set_line_width(2.6)
        context.stroke_preserve()
        context.set_source_rgba(1, 1, 1, 1)
        context.fill()
        context.restore()

    def _redraw(self, only_headline: bool = False) -> None:
        # Si ridisegna solo la fascia del pannello, non tutto lo schermo.
        width, height = self.window.get_size()
        if self.toast and not self.visible:
            size = int((TOAST_MAX + 40) * self.scale)
            self.window.queue_draw_area((width - size) // 2, 0, size,
                                        int((TOAST_TOP + TOAST_HEIGHT + 30) * self.scale))
        if self.typing and (self.board.value or self.board.target):
            size, tall = int((BOARD_WIDTH + 80) * self.scale), int(
                (self._board_height() + BOARD_EDGE + 120) * self.scale)
            self.window.queue_draw_area((width - size) // 2, 0 if self.typing.top
                                        else height - tall, size, tall)
        if only_headline:
            top = height - (PANEL_HEIGHT + PANEL_BOTTOM - INFO_Y + ART / 2 + 4) * self.scale
            self.window.queue_draw_area(int((width - PANEL_WIDTH * self.scale) / 2), int(top),
                                        int(PANEL_WIDTH * self.scale), int((ART + 8) * self.scale))
            return
        above = POPUP_MAX + POPUP_GAP + 30 if self.pop.value or self.pop.target else 0
        band = int((PANEL_HEIGHT + PANEL_BOTTOM + 40 + above) * self.scale)
        side = int((PANEL_WIDTH + 80) * self.scale)
        self.window.queue_draw_area((width - side) // 2, height - band, side, band)

    # ------------------------------------------------------------ pannello
    def _draw(self, widget, context) -> bool:
        canvas = self.canvas
        canvas.context, canvas.alpha = context, 1.0
        canvas.set_accent(self.accent)
        canvas.clear()
        if self.drop.value > 0.001:
            context.save()
            context.translate(widget.get_allocated_width() / 2, 0)
            context.scale(self.scale, self.scale)
            self._draw_toast(self.toast)
            context.restore()
        if self.board.value > 0.001 and not self.visible:
            self._draw_board(widget.get_allocated_width(), widget.get_allocated_height())
        if self.pointer and not self.visible:
            self._draw_pointer(widget.get_allocated_width(), widget.get_allocated_height())
        if not self.visible and self.open.value < 0.001:
            return True
        if self.pointer:
            context.push_group()
        self._draw_panel(widget)
        if self.pointer:
            context.pop_group_to_source()
            context.paint_with_alpha(self._shown())
        self.on_drawn()
        return True

    def _draw_panel(self, widget) -> None:
        canvas, context = self.canvas, self.canvas.context
        context.save()
        context.translate((widget.get_allocated_width() - PANEL_WIDTH * self.scale) / 2,
                          widget.get_allocated_height()
                          - (PANEL_HEIGHT + PANEL_BOTTOM) * self.scale)
        context.scale(self.scale, self.scale)
        # Il pannello sale dal bordo inferiore e arriva alla misura piena.
        size = 0.95 + 0.05 * self.open.value
        context.translate(PANEL_WIDTH / 2, PANEL_HEIGHT + (1 - self.open.value) * 90)
        context.scale(size, size)
        context.translate(-PANEL_WIDTH / 2, -PANEL_HEIGHT)
        self._draw_background()
        self._draw_tabs()
        self._draw_information()
        self._draw_tiles()
        if self.pop.value > 0.01:
            canvas.rounded(0, 0, PANEL_WIDTH, PANEL_HEIGHT, 24,
                           fade(DARK, 0.6 * min(1, self.pop.value)))
            self._draw_popup(self.popup, min(1.0, max(0.0, self.pop.value)))
        canvas.alpha = 1.0
        self._draw_footer()
        context.restore()

    def _draw_toast(self, toast: Toast) -> None:
        """Centrato in alto; l'origine e' a meta' del bordo superiore."""
        canvas, playstation = self.canvas, self.playstation
        names = {"VIEW": "Share" if playstation else "View", "GUIDE": "Xbox", "LS": "L"}
        keys = [(name, names.get(name, name), label) for name, label in toast.keys]
        sizes = [(24 if name in BUTTONS else max(38, canvas.text_width(shown, 13) + 20),
                  canvas.text_width(label, 16)) for name, shown, label in keys]
        room = sum(key + label + 36 for key, label in sizes)
        words = min(TOAST_MAX - 100 - room, max(canvas.text_width(toast.title, 19, True),
                                                canvas.text_width(toast.text, 16)) + 4)
        width = 84 + words + (room + 20 if keys else 24)
        left, middle = -width / 2, TOAST_TOP + TOAST_HEIGHT / 2
        canvas.context.translate(0, (self.drop.value - 1) * (TOAST_TOP + TOAST_HEIGHT))
        canvas.rounded(left, TOAST_TOP, width, TOAST_HEIGHT, 24, canvas.gradient(
            0, TOAST_TOP, 0, TOAST_TOP + TOAST_HEIGHT, (0.062, 0.084, 0.112, 0.96),
            (0.030, 0.042, 0.058, 0.96)))
        canvas.rounded(left + 1, TOAST_TOP + 1, width - 2, TOAST_HEIGHT - 2, 23, canvas.gradient(
            left, 0, -left, 0, fade(canvas.accent, 0.75), (1, 1, 1, 0.12),
            fade(canvas.accent2, 0.75)), outline=2)
        canvas.rounded(left + 16, middle - 26, 52, 52, 16, canvas.gradient(
            left + 16, middle - 26, left + 68, middle + 26, canvas.accent, canvas.accent2))
        canvas.icon(toast.icon, left + 42, middle, 30, DARK)
        canvas.text(toast.title, left + 84, middle - (13 if toast.text else 0), 19, TEXT, align=0,
                    max_width=words, display=True)
        if toast.text:
            canvas.text(toast.text, left + 84, middle + 14, 16, MUTED, align=0, max_width=words)
        x = left + 84 + words + 28
        for (name, shown, label), (key, length) in zip(keys, sizes):
            self._key(x, middle, name if name in BUTTONS else shown, width=key)
            canvas.text(label, x + key + 9, middle, 16, TEXT, align=0)
            x += key + length + 36

    def _board_height(self) -> float:
        return 22 + BOARD_ROW * (len(self.typing.keyboard.rows) + 1) + 50

    def _draw_board(self, width: int, height: int) -> None:
        """La tastiera da sola: opaca, perche' qui Gamescope non sfoca lo sfondo."""
        canvas, context, typing = self.canvas, self.canvas.context, self.typing
        shown, tall = min(1.0, max(0.0, self.board.value)), self._board_height()
        context.save()
        hidden = (1 - self.board.value) * 60 * (-1 if typing.top else 1)
        context.translate((width - BOARD_WIDTH * self.scale) / 2,
                          (BOARD_EDGE + hidden) * self.scale if typing.top
                          else height - (tall + BOARD_EDGE - hidden) * self.scale)
        context.scale(self.scale, self.scale)
        canvas.alpha = shown
        canvas.rounded(0, 0, BOARD_WIDTH, tall, 28, canvas.gradient(
            0, 0, 0, tall, (0.062, 0.084, 0.112, 0.96), (0.030, 0.042, 0.058, 0.97)))
        canvas.rounded(1, 1, BOARD_WIDTH - 2, tall - 2, 27, canvas.gradient(
            0, 0, BOARD_WIDTH, tall, fade(canvas.accent, 0.65), (1, 1, 1, 0.12),
            fade(canvas.accent2, 0.65)), outline=2)
        self._draw_keys(typing.keyboard, typing.keys, 18, 20, BOARD_WIDTH - 36, BOARD_ROW)
        sizes = [24 if name in BUTTONS else 38 for name, _label in typing.hints]
        lengths = [canvas.text_width(label, 14.5) for _name, label in typing.hints]
        x = (BOARD_WIDTH - sum(sizes) - sum(lengths) - 30 * len(sizes) + 22) / 2
        for (name, label), size, length in zip(typing.hints, sizes, lengths):
            self._key(x, tall - 30, name)
            canvas.text(label, x + size + 8, tall - 30, 14.5, MUTED, align=0)
            x += size + length + 30
        canvas.alpha = 1.0
        context.restore()

    def _draw_background(self) -> None:
        """Vetro e bordo cambiano solo col tema: si compongono una volta sola."""
        canvas, cairo = self.canvas, self.canvas.cairo
        if self._background[0] != self.accent or not self._background[1]:
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(PANEL_WIDTH * self.scale),
                                         math.ceil(PANEL_HEIGHT * self.scale))
            target, canvas.context = canvas.context, cairo.Context(surface)
            canvas.context.scale(self.scale, self.scale)
            self._glass(PANEL_WIDTH, PANEL_HEIGHT, 24)
            canvas.context = target
            self._background = (self.accent, surface)
        canvas.context.save()
        canvas.context.scale(1 / self.scale, 1 / self.scale)
        canvas.context.set_source_surface(self._background[1], 0, 0)
        canvas.context.paint()
        canvas.context.restore()

    def _glass(self, width, height, radius) -> None:
        canvas = self.canvas
        canvas.rounded(0, 0, width, height, radius, GLASS)
        canvas.rounded(1, 1, width - 2, height - 2, radius - 1, canvas.gradient(
            0, 0, width, height, fade(canvas.accent, 0.65), (1, 1, 1, 0.14), (1, 1, 1, 0.10),
            fade(canvas.accent2, 0.65)), outline=2)

    def _arrival(self, distance: float) -> None:
        """Entrata, tutto insieme: laterale fra due sezioni, dal basso all'apertura."""
        progress = 1.0 if self.entered < 0 else ease((self.clock - self.entered) / 0.32)
        self.canvas.alpha = progress
        offset = (1 - progress) * distance
        self.canvas.context.translate(offset * self.direction,
                                      0 if self.direction else offset * 0.5)

    def _key(self, x, y, name, color=TEXT, width=38) -> float:
        """Tasto del controller; restituisce quanto spazio occupa."""
        canvas = self.canvas
        if name in BUTTONS:
            color = (PLAYSTATION if self.playstation else BUTTONS)[name]
            canvas.rounded(x, y - 12, 24, 24, 12, fade(color, 0.20))
            canvas.rounded(x + 0.75, y - 11.25, 22.5, 22.5, 11.25, fade(color, 0.9), outline=1.5)
            if self.playstation:
                canvas.button_symbol(name, x + 12, y, 5, color)
            else:
                canvas.text(name, x + 12, y, 13, color)
            return 24
        canvas.rounded(x, y - 12, width, 24, 8, (1, 1, 1, 0.10))
        if name == "LEFT_RIGHT":
            for side in (-1, 1):
                canvas.triangle(x + width / 2 + side * 8, y, 4.5, side, color)
            return width
        if name == "MENU":
            canvas.icon("menu", x + width / 2, y, 17, color)
            return width
        canvas.text(TRIGGERS.get(name, name) if self.playstation else name,
                    x + width / 2, y, 13, color)
        return width

    def _draw_tabs(self) -> None:
        canvas, tabs = self.canvas, self.view.tabs
        if not tabs:
            return
        left, right = ("L1", "R1") if self.playstation else ("LB", "RB")
        self._key(MARGIN, TABS_Y, left, MUTED)
        self._key(PANEL_WIDTH - MARGIN - 38, TABS_Y, right, MUTED)
        # Ogni scheda e' larga quanto il suo nome, piu' una parte uguale dello spazio libero.
        widths = [canvas.text_width(name, 16.5) + 26 for _icon, name in tabs]
        spare = (INNER - 104 - sum(widths)) / len(tabs)
        widths = [width + spare for width in widths]
        starts = [MARGIN + 52 + sum(widths[:index]) for index in range(len(tabs))]
        place = max(0, min(len(tabs) - 1, self.tab.value))
        left_tab, part = int(place), place % 1
        right_tab = min(left_tab + 1, len(tabs) - 1)
        # In corsa la pillola si allunga, poi si ricompone.
        stretch = min(50, abs(self.tab.velocity) * 4)
        x = starts[left_tab] + (starts[right_tab] - starts[left_tab]) * part + 5 - stretch / 2
        size = widths[left_tab] + (widths[right_tab] - widths[left_tab]) * part - 10 + stretch
        canvas.rounded(x, TABS_Y - 20, size, 40, 20, canvas.across(x, size, 0.22))
        canvas.rounded(x + 0.75, TABS_Y - 19.25, size - 1.5, 38.5, 19.25,
                       canvas.across(x, size, 0.75), outline=1.5)
        for index, (icon, name) in enumerate(tabs):
            near = 1 - min(1, abs(index - self.tab.value))
            center = starts[index] + widths[index] / 2
            label = canvas.text(name, center + 13, TABS_Y, 16.5, mix(MUTED, TEXT, near),
                                max_width=widths[index] - 26)
            canvas.icon(icon, center - label / 2 - 2, TABS_Y, 21, mix(MUTED, canvas.accent, near))

    # ------------------------------------------------------------ informazioni
    def _draw_information(self) -> None:
        canvas, view = self.canvas, self.view
        canvas.context.save()
        self._arrival(46)
        if view.meters:
            gap = 32
            width = (INNER - gap * (len(view.meters) - 1)) / len(view.meters)
            for index, meter in enumerate(view.meters):
                (self._ring if meter.ring else self._level)(
                    meter, self.meters[index].value, MARGIN + index * (width + gap), width)
        elif view.title:
            self._headline()
        canvas.context.restore()

    def _ring(self, meter, fraction, x, width) -> None:
        canvas = self.canvas
        canvas.ring(x + 44, INFO_Y, 38, 8, fraction)
        canvas.text(meter.value, x + 44, INFO_Y, 18, TEXT, display=True)
        canvas.icon(meter.icon, x + 112, INFO_Y - 13, 21, canvas.accent2)
        canvas.text(meter.name, x + 128, INFO_Y - 13, 18, TEXT, align=0, max_width=width - 128)
        if meter.detail:
            canvas.text(meter.detail, x + 101, INFO_Y + 13, 15, MUTED, align=0,
                        max_width=width - 101)

    def _level(self, meter, fraction, x, width) -> None:
        canvas = self.canvas
        canvas.rounded(x, INFO_Y - 30, 60, 60, 18, (1, 1, 1, 0.07))
        canvas.icon(meter.icon, x + 30, INFO_Y, 30, canvas.accent)
        value = canvas.text(meter.value, x + width, INFO_Y - 13, 21, TEXT, align=1, display=True)
        canvas.text(meter.name, x + 78, INFO_Y - 13, 17, TEXT, align=0,
                    max_width=width - 78 - value - 16)
        canvas.bar(x + 78, INFO_Y + 12, width - 78, 9, fraction)

    def _headline(self) -> None:
        canvas, view = self.canvas, self.view
        art = ART
        if view.picture:
            cover = view.picture
            art = ART * min(1, cover.get_width() / cover.get_height())
            canvas.picture(cover, MARGIN, INFO_Y - ART / 2, art, ART, 12)
            canvas.rounded(MARGIN + 0.5, INFO_Y - ART / 2 + 0.5, art - 1, ART - 1, 11.5,
                           (1, 1, 1, 0.22), outline=1)
        else:
            canvas.rounded(MARGIN, INFO_Y - ART / 2, ART, ART, 20, canvas.gradient(
                MARGIN, INFO_Y - ART / 2, MARGIN + ART, INFO_Y + ART / 2,
                canvas.accent, canvas.accent2))
            if view.art:
                canvas.rounded(MARGIN + 2, INFO_Y - ART / 2 + 2, ART - 4, ART - 4, 18,
                               fade(DARK, 0.9))
                canvas.picture(view.art, MARGIN + 18, INFO_Y - 28, 56, 56, 10)
            else:
                canvas.icon(view.icon, MARGIN + ART / 2, INFO_Y, 50, DARK)
        left, right = MARGIN + art + 22, PANEL_WIDTH - MARGIN
        if view.badge:
            right -= self._badge(view.badge, right, view.playing) + 20
        lift = 25 if view.progress else 14
        canvas.text(view.title, left, INFO_Y - lift, 25, TEXT, align=0, max_width=right - left,
                    display=True)
        if view.detail:
            canvas.text(view.detail, left, INFO_Y - lift + 30, 17, MUTED, align=0,
                        max_width=right - left)
        if view.progress:
            self._progress(view.progress, left, PANEL_WIDTH - MARGIN)

    def _badge(self, name, right, playing) -> float:
        canvas = self.canvas
        label = canvas.text(name, right - 16, INFO_Y - 26, 15, TEXT, align=1, max_width=220)
        width = label + 58
        canvas.rounded(right - width, INFO_Y - 42, width, 32, 16, (1, 1, 1, 0.09))
        x, base = right - width + 15, INFO_Y - 19
        for index, speed in enumerate((7.3, 9.1, 6.1)):
            height = 4 + 11 * abs(math.sin(self.clock * speed / 2 + index * 1.7)) if playing else 4
            canvas.rounded(x + index * 7, base - height, 4, height, 2, canvas.accent)
        return width

    def _progress(self, progress, left, right) -> None:
        canvas = self.canvas
        position = progress.position + (
            time.monotonic() - progress.read_at if self.view.playing else 0)
        position = min(progress.length, max(0, position))
        y = INFO_Y + 36
        canvas.text(clock_text(position), left, y, 14, MUTED, align=0)
        canvas.text(clock_text(progress.length), right, y, 14, MUTED, align=1)
        canvas.bar(left + 58, y - 3, right - left - 116, 6, position / progress.length)

    # ------------------------------------------------------------ tessere
    def _draw_tiles(self) -> None:
        view, gap, context = self.view, 12, self.canvas.context
        count = max(1, len(view.tiles))
        width = (INNER - gap * (count - 1)) / count
        press = (self.clock - self.pressed) / 0.42 if not view.popup else 1
        for index, tile in enumerate(view.tiles):
            near = max(0.0, 1 - abs(index - self.select.value))
            size = 1 + 0.035 * near
            if index == view.selected and 0 <= press < 1:
                size -= 0.075 * math.sin(math.pi * min(1, press * 1.7)) * (1 - press)
            context.save()
            self._arrival(70)
            context.translate(MARGIN + index * (width + gap) + width / 2, TILES_Y)
            context.scale(size, size)
            self._draw_tile(index, tile, width, near, press)
            context.restore()
        self.canvas.alpha = 1.0

    def _draw_tile(self, index, tile, width, near, press) -> None:
        """Tessera centrata nell'origine."""
        canvas, context = self.canvas, self.canvas.context
        left, top, height = -width / 2, -TILE_HEIGHT / 2, TILE_HEIGHT
        color = TEXT if tile.enabled else DISABLED
        active = max(0.0, min(1.0, self.active[index].value))
        canvas.rounded(left, top, width, height, 18, canvas.gradient(
            0, top, 0, -top, (0.135, 0.172, 0.212, 0.88), (0.088, 0.115, 0.146, 0.88)))
        if near > 0.01:
            for grow, alpha in ((5, 0.10), (2.5, 0.16)):    # alone attorno alla scelta
                canvas.rounded(left - grow, top - grow, width + 2 * grow, height + 2 * grow,
                               18 + grow, canvas.across(left, width, alpha * near), outline=4)
            canvas.rounded(left, top, width, height, 18, canvas.gradient(
                left, top, -left, -top, fade(canvas.accent, 0.26 * near),
                fade(canvas.accent2, 0.34 * near)))
        canvas.rounded(left + 1, top + 1, width - 2, height - 2, 17, canvas.gradient(
            left, top, -left, -top, mix((1, 1, 1, 0.10), canvas.accent, near),
            mix((1, 1, 1, 0.05), canvas.accent2, near)), outline=1.2 + 1.3 * near)
        if index == self.view.selected and 0 <= press < 1:
            grow = 14 * ease(press)
            canvas.rounded(left - grow, top - grow * 0.6, width + 2 * grow, height + 1.2 * grow,
                           18 + grow / 2, fade(canvas.accent, 0.8 * (1 - press)), outline=2)
        lit = mix(color, canvas.accent, active)
        size = (27 if tile.value else 37) * (1 + 0.12 * near)
        if tile.preview:
            canvas.cover(tile.preview, left + 2, top + 2, width - 4, height - 4, 16,
                         0.34 + 0.22 * near)
            canvas.rounded(left + 2, top + 2, width - 4, height - 4, 16, canvas.gradient(
                0, top, 0, -top, fade(DARK, 0.25), fade(DARK, 0.88)))
        if tile.art:
            canvas.picture(tile.art, -size * 0.62, -13 - size * 0.62, size * 1.24, size * 1.24, 9)
        else:
            canvas.icon(tile.icon, 0, -34 if tile.value else -13, size, lit)
        if tile.value:
            roll = ease((self.clock - self.values_changed.get(index, -10)) / 0.26)
            canvas.text(tile.value, 0, 2 + (1 - roll) * 14, 19, fade(lit, roll),
                        max_width=width - 16, display=True)
        canvas.text(tile.label, 0, 36, 15.5, mix(color, MUTED, 0.6 if tile.value else 0),
                    max_width=width - 16)
        if active > 0.01:   # luce accesa nell'angolo
            canvas.rounded(-left - 21, top + 13, 8, 8, 4, fade(canvas.accent, active))
        if index == self.view.selected and self.view.confirm_until:
            remaining = max(0.0, self.view.confirm_until - time.monotonic())
            context.save()
            canvas.bar(left + 14, 52, width - 28, 4, remaining / CONFIRM_SECONDS)
            context.restore()

    # ------------------------------------------------------------ finestrella
    def _draw_popup(self, popup, shown: float) -> None:
        canvas, context = self.canvas, self.canvas.context
        height = _popup_height(popup)
        gap, count = 12, max(1, len(self.view.tiles))
        tile = (INNER - gap * (count - 1)) / count
        anchor = MARGIN + popup.anchor * (tile + gap) + tile / 2
        left = max(0, min(PANEL_WIDTH - POPUP_WIDTH, anchor - POPUP_WIDTH / 2))
        context.save()
        context.translate(left, -height - POPUP_GAP + (1 - shown) * 34)
        canvas.alpha = shown
        self._glass(POPUP_WIDTH, height, 22)
        canvas.icon(popup.icon, 36, 36, 24, canvas.accent)
        canvas.text(popup.title, 60, 36, 19, TEXT, align=0, display=True,
                    max_width=POPUP_WIDTH - 84)
        if popup.keyboard:
            self._draw_keyboard(popup)
            context.restore()
            return
        context.rectangle(0, POPUP_TOP, POPUP_WIDTH, height - POPUP_TOP - POPUP_END)
        context.clip()
        context.translate(0, POPUP_TOP - self.scroll.value)
        y, size = self.row.value, POPUP_WIDTH - 28
        if any(row.key for row in popup.rows):
            canvas.rounded(14, y + 2, size, ROW - 4, 14, canvas.gradient(
                14, 0, 14 + size, 0, fade(canvas.accent, 0.24), fade(canvas.accent2, 0.30)))
            canvas.rounded(15, y + 3, size - 2, ROW - 6, 13, canvas.across(14, size, 0.9),
                           outline=2)
        top = 0
        for row in popup.rows:
            self._draw_row(row, top + _row_height(row) / 2)
            top += _row_height(row)
        context.restore()

    def _draw_keyboard(self, popup) -> None:
        canvas, keyboard = self.canvas, popup.keyboard
        left, width = 20, POPUP_WIDTH - 40
        canvas.rounded(left, POPUP_TOP - 2, width, FIELD - 14, 12, (0, 0, 0, 0.35))
        canvas.rounded(left + 0.75, POPUP_TOP - 1.25, width - 1.5, FIELD - 15.5, 11.25,
                       fade(canvas.accent, 0.5), outline=1.5)
        text = keyboard.text if keyboard.shown else "•" * len(keyboard.text)
        # Della password piu' lunga della casella si vede la fine, dove si sta scrivendo.
        while text and canvas.text_width(text, 18) > width - 50:
            text = text[1:]
        middle = POPUP_TOP + (FIELD - 18) / 2
        end = canvas.text(text, left + 16, middle, 18, TEXT, align=0) if text else 0
        canvas.rounded(left + 19 + end, middle - 11, 2, 22, 1, canvas.accent)
        self._draw_keys(keyboard, popup.keys, left, POPUP_TOP + FIELD, width, ROW)

    def _draw_keys(self, keyboard, names, left, top, width, tall) -> None:
        canvas, step = self.canvas, width / COLUMNS
        cells = [(character, character, row, column, 1)
                 for row, characters in enumerate(keyboard.rows)
                 for column, character in enumerate(characters)]
        cells += [(name, names[name], len(keyboard.rows), column, size)
                  for name, column, size in keyboard.wide]
        for name, label, row, column, size in cells:
            chosen = name == keyboard.key and (size > 1 or (row, column) == (
                keyboard.row, keyboard.column))
            x, y = left + column * step + 3, top + row * tall + 3
            canvas.rounded(x, y, size * step - 6, tall - 6, 10, canvas.gradient(
                x, 0, x + size * step, 0, canvas.accent, canvas.accent2) if chosen
                else (1, 1, 1, 0.16 if name == "done" else 0.09))
            canvas.text(label, x + size * step / 2 - 3, y + tall / 2 - 3, 16 if size > 1 else 19,
                        DARK if chosen else TEXT, max_width=size * step - 12)

    def _draw_row(self, row, y) -> None:
        canvas, right = self.canvas, POPUP_WIDTH - 32
        if not row.key:
            canvas.text(row.label.upper(), 28, y + 4, 12.5, MUTED, align=0)
            return
        canvas.icon(row.icon, 42, y, 22, canvas.accent if row.checked else TEXT)
        if row.fraction is not None:
            canvas.text(row.detail, right, y, 15, TEXT, align=1)
            canvas.bar(right - 260, y - 3.5, 200, 7, row.fraction)
            canvas.text(row.label, 66, y, 16.5, TEXT, align=0, max_width=right - 260 - 82)
            return
        if row.checked:
            canvas.icon("check", right - 8, y, 24, canvas.accent)
        room = right - 34 - 66
        label = canvas.text(row.label, 66, y, 16.5, TEXT, align=0, max_width=room)
        if row.detail and room - label > 70:
            canvas.text(row.detail, right - 34, y, 14, MUTED, align=1, max_width=room - label - 24)

    # ------------------------------------------------------------ piede
    def _draw_footer(self) -> None:
        canvas, view = self.canvas, self.view
        right = PANEL_WIDTH - MARGIN
        right -= canvas.text(view.clock, right, FOOTER_Y, 16, TEXT, align=1) + 26
        if view.battery is not None:
            right -= canvas.text(f"{view.battery}%", right, FOOTER_Y, 15, MUTED, align=1) + 14
            canvas.icon("sports_esports", right, FOOTER_Y, 21, MUTED)
            right -= 24
        shown = ease((self.clock - self.noted) / 0.24)
        canvas.alpha, y = shown, FOOTER_Y + (1 - shown) * 12
        if view.message:
            canvas.icon("info", MARGIN + 11, y, 21, canvas.accent)
            canvas.text(view.message, MARGIN + 32, y, 16, canvas.accent, align=0,
                        max_width=right - MARGIN - 40)
        else:
            x = MARGIN
            for button, label in view.hints:
                x += self._key(x, y, button) + 9
                x += canvas.text(label, x, y, 15, MUTED, align=0) + 24
        canvas.alpha = 1.0
