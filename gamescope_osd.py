"""Contatore delle prestazioni sempre visibile, disegnato nello stile di FEYORA.

Gamescope invia il tempo di ogni fotogramma del gioco sulla coda di messaggi pensata
per mangoapp: leggerla basta per calcolare gli FPS, senza inserire nulla nel gioco.
"""
from __future__ import annotations

import collections
import ctypes
import struct
import time
from typing import NamedTuple

from gamescope_canvas import MUTED, TEXT, WARNING, Canvas, fade, mix, overlay_window

LEVELS = ("off", "essential", "full")
POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right")
SIZES = {"essential": (228, 60), "full": (284, 238)}   # su uno schermo alto 1080
MARGIN = 24
HISTORY = 120
PAUSE_MS = 1000         # un fotogramma piu' lungo e' una pausa o un caricamento
STALE_SECONDS = 1.5     # senza fotogrammi nuovi per questo tempo gli FPS non si conoscono


class Sample(NamedTuple):
    level: str
    position: str
    fps: float | None = None
    frametime: float | None = None      # millisecondi
    history: tuple = ()
    rows: tuple = ()                    # (icona, nome, valore, frazione)
    output: tuple | None = None         # misure dello schermo, se Gamescope le ha inviate


def name_like_mangoapp() -> None:
    """Da chiamare nel thread principale, prima di aprire la finestra del contatore.

    Quando sta dentro un altro desktop, Gamescope invia i tempi dei fotogrammi solo se la
    finestra appartiene a un processo con questo nome (has_legacy_mangoapp_reader).
    """
    ctypes.CDLL(None).prctl(15, b"mangoapp", 0, 0, 0)     # PR_SET_NAME


class FrameTimes:
    """Legge la coda "mangoapp" di Gamescope. Un solo lettore per volta."""

    # versione, pid, durata del fotogramma in ns, (dati ignorati), larghezza, altezza schermo
    HEADER = struct.Struct("<IIQ18xII")
    CREATE, NOWAIT = 0o1000, 0o4000

    def __init__(self):
        libc = self._libc = ctypes.CDLL(None, use_errno=True)
        libc.msgrcv.restype = ctypes.c_ssize_t
        libc.msgrcv.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t,
                                ctypes.c_long, ctypes.c_int]
        # Stessa chiave calcolata da Gamescope, di solito -1 perche' il file non esiste.
        self._queue = libc.msgget(libc.ftok(b"mangoapp", 65), self.CREATE | 0o666)
        self._buffer = ctypes.create_string_buffer(1024)
        self.history: collections.deque = collections.deque(maxlen=HISTORY)
        self.output: tuple | None = None
        self.drawn: collections.Counter = collections.Counter()   # fotogrammi per processo
        self._latest: tuple = (None, None)
        self._latest_at = 0.0
        self.read()
        self.history.clear()
        self.drawn.clear()      # i messaggi gia' in attesa erano vecchi
        self._latest = (None, None)

    def _messages(self) -> list[bytes]:
        found = []
        while self._queue >= 0 and len(found) < 2000:
            size = self._libc.msgrcv(self._queue, self._buffer, 1000, 0, self.NOWAIT)
            if size < 0:
                break
            found.append(self._buffer.raw[8:8 + size])   # i primi 8 byte sono il tipo
        return found

    def _arrived(self) -> list[float]:
        """Durata, in millisecondi, dei fotogrammi arrivati dall'ultima lettura."""
        times = []
        for message in self._messages():
            if len(message) >= self.HEADER.size:
                version, pid, duration, width, height = self.HEADER.unpack_from(message)
                if version != 1:
                    continue
                self.drawn[pid] += 1
                if width and height:
                    self.output = (width, height)
                if 0 < duration < PAUSE_MS * 1e6:
                    times.append(duration / 1e6)
        return times

    def read(self) -> tuple[float | None, float | None]:
        """FPS e durata media dei fotogrammi arrivati dall'ultima lettura.

        Fra due letture ravvicinate puo' non arrivarne nessuno: vale ancora la precedente.
        """
        times, now = self._arrived(), time.monotonic()
        if times:
            self.history.extend(times)
            average = sum(times) / len(times)
            self._latest, self._latest_at = (1000 / average, average), now
        elif now - self._latest_at > STALE_SECONDS:
            self._latest = (None, None)
        return self._latest


class OsdWindow:
    """Una sola finestra trasparente grande come lo schermo, dentro cui si sposta il riquadro.

    Resta aperta finche' il contatore e' attivo, anche mentre non si vede: chiuderla e
    riaprirla a ogni cambio di posizione o di misura farebbe lampeggiare l'immagine.
    """

    ATOM = b"GAMESCOPE_EXTERNAL_OVERLAY"

    def __init__(self):
        self.window = None
        self.sample: Sample | None = None
        self.size = (0, 0)
        self.scale = 1.0
        self.canvas = Canvas()

    def update(self, sample: Sample | None, accent: str, hidden: bool = False) -> None:
        """Senza dati la finestra si chiude; con hidden diventa solo trasparente."""
        self.canvas.set_accent(accent)
        same_place = bool(sample and self.sample) and (
            sample.level, sample.position) == (self.sample.level, self.sample.position)
        self.sample = sample
        if not sample:
            if self.window:
                self.window.destroy()
                self.window = None
            return
        resized = self._fit(sample.output)
        self._conceal(hidden)
        if same_place and not resized:
            self.window.queue_draw_area(*self._card())      # il resto e' gia' vuoto
        else:
            self.window.queue_draw()

    def _conceal(self, hidden: bool) -> None:
        self.window.set_opacity(0 if hidden else 1)

    def _fit(self, output: tuple | None) -> bool:
        """Apre la finestra o la adatta allo schermo. Vero se e' cambiata."""
        from gi.repository import Gdk, Gtk
        if not output:
            area = Gdk.Display.get_default().get_monitor(0).get_geometry()
            output = area.width, area.height
        # Gamescope non la ridimensiona: contano i pixel dello schermo vero.
        if self.window and output == self.size:
            return False
        self.size = output
        self.scale = min(output[1] / 1080, output[0] / 1920)
        if self.window:
            self.window.resize(*output)
            return True
        name_like_mangoapp()
        self.window = Gtk.Window(type=Gtk.WindowType.POPUP, title="FEYORA OSD")
        self.window.set_app_paintable(True)
        self.window.set_accept_focus(False)
        self.window.set_default_size(*output)
        self.window.set_visual(self.window.get_screen().get_rgba_visual())
        self.window.connect("draw", self._draw)
        overlay_window(self.window, self.ATOM)
        self.window.show()
        return True

    def _card(self) -> tuple[int, int, int, int]:
        """Riquadro dentro la finestra, in pixel: x, y, larghezza, altezza."""
        margin = round(MARGIN * self.scale)
        width, height = (round(side * self.scale) for side in SIZES[self.sample.level])
        return (self.size[0] - width - margin if self.sample.position.endswith("right")
                else margin,
                self.size[1] - height - margin if self.sample.position.startswith("bottom")
                else margin, width, height)

    def _draw(self, _widget, context) -> bool:
        canvas, sample = self.canvas, self.sample
        canvas.context = context
        canvas.clear()
        if not sample:
            return True
        context.translate(*self._card()[:2])
        context.scale(self.scale, self.scale)
        draw_osd(canvas, sample)
        return True


def draw_osd(canvas: Canvas, sample: Sample) -> None:
    width, height = SIZES[sample.level]
    canvas.rounded(0, 0, width, height, 16,
                   canvas.gradient(0, 0, 0, height, (0.06, 0.08, 0.11, 0.84),
                                   (0.025, 0.035, 0.05, 0.84)))
    canvas.rounded(0.75, 0.75, width - 1.5, height - 1.5, 15.5, canvas.gradient(
        0, 0, width, height, fade(canvas.accent, 0.60), (1, 1, 1, 0.08),
        fade(canvas.accent2, 0.50)), outline=1.5)
    number = canvas.text("--" if sample.fps is None else f"{sample.fps:.0f}", 16, 30, 32,
                         canvas.accent, align=0, display=True)
    canvas.text("FPS", 16 + number + 7, 24, 12, TEXT, align=0)
    canvas.text("-- ms" if sample.frametime is None else f"{sample.frametime:.1f} ms",
                16 + number + 7, 39, 12, MUTED, align=0)
    _draw_graph(canvas, sample.history, 142, 16, width - 158, 28)
    for index, (icon, name, value, fraction) in enumerate(sample.rows):
        y = 84 + index * 40
        canvas.icon(icon, 27, y, 20, canvas.accent2)
        canvas.text(name, 46, y - 6, 14, TEXT, align=0)
        canvas.text(value, width - 16, y - 6, 14, TEXT, align=1)
        canvas.bar(46, y + 7, width - 62, 5, fraction)


def _draw_graph(canvas: Canvas, history: tuple, x, y, width, height) -> None:
    """Durata dei fotogrammi: linea piatta = gioco fluido, picchi = scatti."""
    if len(history) < 2:
        return
    average = sum(history) / len(history)
    context = canvas.context
    step = width / (HISTORY - 1)
    start = x + width - step * (len(history) - 1)
    context.new_path()
    for index, value in enumerate(history):
        # La media sta a un terzo dell'altezza, il triplo della media tocca il bordo.
        level = max(0.0, min(1.0, value / (average * 3)))
        context.line_to(start + index * step, y + height * (1 - level))
    line = context.copy_path()
    context.line_to(x + width, y + height)
    context.line_to(start, y + height)
    context.close_path()
    context.set_source(canvas.gradient(0, y, 0, y + height, fade(canvas.accent2, 0.45),
                                       fade(canvas.accent2, 0.02)))
    context.fill()
    context.append_path(line)
    context.set_line_width(1.8)
    context.set_line_join(canvas.cairo.LINE_JOIN_ROUND)
    spike = max(0.0, min(1.0, (max(history) / average - 1.8) / 1.2))
    context.set_source(canvas.gradient(x, 0, x + width, 0,
                                       mix(canvas.accent2, WARNING, spike), canvas.accent))
    context.stroke()


def rows(metrics: dict) -> tuple:
    """Righe del livello completo, saltando i sensori assenti."""
    def degrees(value):
        return f"  {value:.0f}°" if value is not None else ""

    found = []
    for key, icon in (("gpu", "monitor"), ("cpu", "memory")):
        if metrics.get(key) is not None:
            found.append((icon, key.upper(),
                          f"{metrics[key]:.0f}%{degrees(metrics.get(key + '_temp'))}",
                          metrics[key] / 100))
    for key, icon in (("vram", "developer_board"), ("ram", "memory_alt")):
        if metrics.get(key):
            used, total = metrics[key]
            found.append((icon, key.upper(), f"{used / 2**30:.1f} GB", used / total))
    return tuple(found)


