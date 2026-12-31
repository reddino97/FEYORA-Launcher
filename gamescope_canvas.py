"""Strumenti di disegno comuni al pannello e al contatore dell'overlay Linux.

Colori, font e icone sono quelli del launcher (vedi build-hud-assets.py).
"""
from __future__ import annotations

import ctypes
import functools
import logging
import math
import os
import re

import paths
import themes
from gamescope_icons import ICONS

XA_CARDINAL = 6
PROP_MODE_REPLACE = 0

TEXT = (0.93, 0.95, 0.97, 1.0)
MUTED = (0.66, 0.72, 0.77, 1.0)
DISABLED = (0.42, 0.47, 0.52, 1.0)
DARK = (0.035, 0.049, 0.066, 1.0)
WARNING = (1.0, 0.56, 0.26, 1.0)


class Spring:
    """Valore che insegue un obiettivo come una molla: si puo' deviare in ogni istante."""

    def __init__(self, value: float = 0.0, stiffness: float = 420, damping: float = 34):
        self.value = self.target = value
        self.velocity = 0.0
        self.stiffness, self.damping = stiffness, damping

    def jump(self, value: float) -> None:
        self.value = self.target = value
        self.velocity = 0.0

    def step(self, seconds: float) -> None:
        while seconds > 0:
            dt = min(seconds, 0.004)   # passi brevi: stabile anche se un fotogramma tarda
            seconds -= dt
            self.velocity += ((self.target - self.value) * self.stiffness
                              - self.velocity * self.damping) * dt
            self.value += self.velocity * dt
        if self.settled():
            self.jump(self.target)

    def settled(self) -> bool:
        return abs(self.target - self.value) < 0.001 and abs(self.velocity) < 0.01


def ease(progress: float) -> float:
    progress = max(0.0, min(1.0, progress))
    return 1 - (1 - progress) ** 3


def mix(first, second, amount):
    amount = max(0.0, min(1.0, amount))
    return tuple(a + (b - a) * amount for a, b in zip(first, second))


def fade(color, alpha):
    return (*color[:3], color[3] * alpha)


@functools.cache
def load_fonts() -> None:
    """Rende visibili a Pango i font di FEYORA, solo in questo processo."""
    folder = os.path.join(paths.STATIC_DIR, "fonts")
    try:
        fontconfig = ctypes.CDLL("libfontconfig.so.1")
        fontconfig.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        for name in ("hud-text.ttf", "hud-display.ttf"):
            if not fontconfig.FcConfigAppFontAddFile(None, os.path.join(folder, name).encode()):
                raise OSError(name)
    except (OSError, AttributeError) as exc:
        logging.warning("Font dell’overlay non caricati, uso quelli di sistema: %s", exc)


def overlay_window(gtk_window, atom: bytes) -> None:
    """Marca la finestra: Gamescope la compone sopra il gioco senza darle il focus."""
    gtk_window.realize()
    # Il contrassegno passa da un'altra connessione: la finestra deve gia' esistere.
    gtk_window.get_display().sync()
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XChangeProperty.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
        ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError("Display X11 di Gamescope non raggiungibile.")
    value = ctypes.c_ulong(1)
    x11.XChangeProperty(display, gtk_window.get_window().get_xid(),
                        x11.XInternAtom(display, atom, 0), XA_CARDINAL, 32,
                        PROP_MODE_REPLACE, ctypes.byref(value), 1)
    x11.XCloseDisplay(display)  # invia anche le richieste in sospeso


def _commands(outline: str):
    for kind, values in re.findall(r"([MLCZ])([^MLCZ]*)", outline):
        yield kind, tuple(map(float, values.split()))


class Canvas:
    """Primitive su un contesto Cairo. I colori sono (r, g, b, a) o sfumature gia' pronte."""

    def __init__(self):
        import cairo
        import gi
        gi.require_version("Pango", "1.0")
        gi.require_version("PangoCairo", "1.0")
        load_fonts()
        from gi.repository import Pango, PangoCairo
        self.cairo, self.Pango, self.PangoCairo = cairo, Pango, PangoCairo
        self.context = None
        self.alpha = 1.0
        self.set_accent("")
        self._layouts: dict = {}
        self._icons: dict = {}

    def set_accent(self, name: str) -> None:
        self.accent, self.accent2 = map(themes.rgba, themes.colors(name)[:2])

    def clear(self) -> None:
        self.context.set_operator(self.cairo.OPERATOR_CLEAR)
        self.context.paint()
        self.context.set_operator(self.cairo.OPERATOR_OVER)

    # ------------------------------------------------------------ colori
    def gradient(self, x0, y0, x1, y1, *colors):
        pattern = self.cairo.LinearGradient(x0, y0, x1, y1)
        return self._stops(pattern, colors)

    def _stops(self, pattern, colors):
        for index, color in enumerate(colors):
            pattern.add_color_stop_rgba(index / (len(colors) - 1), *color[:3],
                                        color[3] * self.alpha)
        return pattern

    def across(self, x, width, alpha=1.0):
        """Dal colore principale al secondario, da sinistra a destra."""
        return self.gradient(x, 0, x + width, 0, fade(self.accent, alpha),
                             fade(self.accent2, alpha))

    def _source(self, color) -> None:
        if isinstance(color, tuple):
            self.context.set_source_rgba(*color[:3], color[3] * self.alpha)
        else:
            self.context.set_source(color)

    # ------------------------------------------------------------ forme
    def path(self, x, y, width, height, radius) -> None:
        context = self.context
        radius = min(radius, width / 2, height / 2)
        context.new_sub_path()
        context.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
        context.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
        context.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
        context.arc(x + radius, y + radius, radius, math.pi, math.pi * 1.5)
        context.close_path()

    def rounded(self, x, y, width, height, radius, color, outline=0) -> None:
        self.path(x, y, width, height, radius)
        self._source(color)
        if outline:
            self.context.set_line_width(outline)
            self.context.stroke()
        else:
            self.context.fill()

    def bar(self, x, y, width, height, fraction) -> None:
        self.rounded(x, y, width, height, height / 2, (1, 1, 1, 0.10))
        filled = width * max(0.0, min(1.0, fraction))
        if filled >= height:
            self.rounded(x, y, filled, height, height / 2, self.across(x, width))

    def ring(self, x, y, radius, thickness, fraction) -> None:
        context = self.context
        context.set_line_width(thickness)
        context.set_line_cap(self.cairo.LINE_CAP_ROUND)
        context.new_path()
        context.arc(x, y, radius, 0, 2 * math.pi)
        self._source((1, 1, 1, 0.10))
        context.stroke()
        fraction = max(0.0, min(1.0, fraction))
        if fraction > 0.005:
            hot = max(0.0, (fraction - 0.85) / 0.1)   # oltre l'85% vira all'arancione
            context.arc(x, y, radius, -math.pi / 2, (2 * fraction - 0.5) * math.pi)
            self._source(self.gradient(x, y - radius, x, y + radius,
                                       mix(self.accent, WARNING, hot),
                                       mix(self.accent2, WARNING, hot)))
            context.stroke()
        context.set_line_cap(self.cairo.LINE_CAP_BUTT)

    def picture(self, surface, x, y, width, height, radius, alpha=1.0) -> None:
        context = self.context
        context.save()
        self.path(x, y, width, height, radius)
        context.clip()
        context.translate(x, y)
        context.scale(width / surface.get_width(), height / surface.get_height())
        context.set_source_surface(surface, 0, 0)
        context.paint_with_alpha(alpha * self.alpha)
        context.restore()

    def cover(self, surface, x, y, width, height, radius, alpha=1.0) -> None:
        """Come picture, ma riempie lo spazio senza deformare: cio' che avanza si taglia."""
        context = self.context
        scale = max(width / surface.get_width(), height / surface.get_height())
        context.save()
        self.path(x, y, width, height, radius)
        context.clip()
        context.translate(x + width / 2, y + height / 2)
        context.scale(scale, scale)
        context.set_source_surface(surface, -surface.get_width() / 2, -surface.get_height() / 2)
        context.paint_with_alpha(alpha * self.alpha)
        context.restore()

    def triangle(self, x, y, size, side, color) -> None:
        """Freccia piena verso destra (side = 1) o sinistra (-1)."""
        context = self.context
        context.move_to(x + side * size, y)
        context.line_to(x - side * size * 0.6, y - size)
        context.line_to(x - side * size * 0.6, y + size)
        context.close_path()
        self._source(color)
        context.fill()

    def button_symbol(self, name, x, y, size, color) -> None:
        """Simbolo PlayStation del tasto che su Xbox si chiama name."""
        context = self.context
        context.save()
        context.set_line_width(1.9)
        context.set_line_join(self.cairo.LINE_JOIN_ROUND)
        context.set_line_cap(self.cairo.LINE_CAP_ROUND)
        context.new_path()
        if name == "A":         # croce
            for side in (-1, 1):
                context.move_to(x - size * 0.8, y - side * size * 0.8)
                context.line_to(x + size * 0.8, y + side * size * 0.8)
        elif name == "B":       # cerchio
            context.arc(x, y, size, 0, 2 * math.pi)
        elif name == "X":       # quadrato
            context.rectangle(x - size * 0.85, y - size * 0.85, size * 1.7, size * 1.7)
        else:                   # triangolo
            context.move_to(x, y - size * 1.1)
            context.line_to(x + size * 1.05, y + size * 0.7)
            context.line_to(x - size * 1.05, y + size * 0.7)
            context.close_path()
        self._source(color)
        context.stroke()
        context.restore()

    def icon(self, name, x, y, size, color) -> None:
        context = self.context
        context.save()
        context.translate(x, y)
        context.scale(size / 24, size / 24)
        context.new_path()
        if name in self._icons:
            context.append_path(self._icons[name])
        else:
            for kind, values in _commands(ICONS[name]):
                {"M": context.move_to, "L": context.line_to, "C": context.curve_to,
                 "Z": context.close_path}[kind](*values)
            self._icons[name] = context.copy_path()
        self._source(color)
        context.fill()
        context.restore()

    # ------------------------------------------------------------ testi
    def _layout(self, text, size, max_width, display):
        """Testo gia' composto: rifarlo a ogni fotogramma era la spesa maggiore."""
        key = (text, size, round(max_width), display)
        if key not in self._layouts:
            if len(self._layouts) > 300:
                self._layouts.clear()
            layout = self.PangoCairo.create_layout(self.context)
            family = "Feyora Display" if display else "Feyora Text"
            layout.set_font_description(
                self.Pango.FontDescription.from_string(f"{family}, sans {size}px"))
            layout.set_text(text, -1)
            if max_width and layout.get_pixel_size()[0] > max_width:
                layout.set_width(int(max_width * self.Pango.SCALE))
                layout.set_ellipsize(self.Pango.EllipsizeMode.END)
            self._layouts[key] = (layout, *layout.get_pixel_size())
        return self._layouts[key]

    def text_width(self, text, size, display=False) -> float:
        return self._layout(text, size, 0, display)[1]

    def text(self, text, x, center_y, size, color, align=0.5, max_width=0, display=False) -> float:
        layout, width, height = self._layout(text, size, max_width, display)
        if color[3] * self.alpha > 0.004:
            self._source(color)
            self.context.move_to(x - width * align, center_y - height / 2)
            self.PangoCairo.show_layout(self.context, layout)
        return width
