"""On-demand native Control Center painting, using Feyora's teal/lime palette."""
import ctypes
from ctypes import wintypes
import time
from collections import OrderedDict


def rgb(r, g, b):
    return r | g << 8 | b << 16


BACKGROUND = rgb(7, 17, 21)
SURFACE = rgb(15, 54, 55)
CARD = rgb(22, 68, 63)
BORDER = rgb(22, 68, 63)  # Tinted legacy backing; panels do not draw strokes.
PRIMARY = rgb(216, 239, 73)
ON_PRIMARY = rgb(16, 24, 9)
TEXT = rgb(242, 247, 250)
MUTED = rgb(174, 189, 200)
SELECTED = rgb(30, 78, 70)
SECONDARY = rgb(36, 185, 210)

CATEGORIES = ("Home", "Scaling", "Prestazioni", "Audio", "Discord", "Acquisizioni", "Sistema")
ICONS = ("\ue80f", "\ue740", "\ue9d9", "\ue767", "\ue8d4", "\ue722", "\ue713")
ACTION_ICONS = {
    "close": "\ue768", "launcher": "\ue80f", "window_switcher": "\ue8a7",
    "window_switcher_back": "\ue72b", "window_page_next": "\ue893",
    "switch_window": "\ue8a7",
    "window_noop": "\ue946", "magpie_toggle": "\ue740",
    "magpie_open": "\ue8a7", "magpie_install": "\ue896", "magpie_info": "\ue774",
    "taskmgr": "\ue9d9", "volume_up": "\ue767", "volume_down": "\ue993",
    "presentmon_install": "\ue896",
    "performance_osd": "\ue9d9",
    "volume_mute": "\ue74f", "sndvol": "\ue9e9", "audio_settings": "\ue713",
    "snip": "\ue722", "screenshots": "\ue8b7", "gamebar_settings": "\ue713",
    "spotify_prev": "\ue892", "spotify_toggle": "\ue768", "spotify_next": "\ue893",
    "magpie_info": "\ue946",
    "discord_connect": "\ue774", "discord_refresh": "\ue72c",
    "discord_open": "\ue8a7",
}
ACTION_HINTS = {
    "close": "Torna alla finestra precedente", "launcher": "Apri la tua libreria",
    "magpie_toggle": "Avvia o ferma lo scaling", "magpie_open": "Profili e algoritmi di scaling",
    "magpie_install": "Scarica il componente in Feyora", "magpie_info": "Sito ufficiale e documentazione",
    "taskmgr": "Monitoraggio risorse di Windows", "volume_up": "Aumenta il volume di sistema",
    "volume_down": "Riduci il volume di sistema", "volume_mute": "Audio di sistema",
    "sndvol": "Regola le singole applicazioni", "audio_settings": "Dispositivi e microfono",
    "snip": "Seleziona l'area da catturare", "screenshots": "Esplora le immagini salvate",
    "gamebar_settings": "Preferenze gaming di Windows",
    "presentmon_install": "Scarica il componente ufficiale per misurare gli FPS",
    "performance_osd": "Mostra i dati in un riquadro clic-through sopra il gioco",
}


class HudRenderer:
    """Native painter with antialiased GDI+ geometry and cached GDI text fonts."""

    def __init__(self):
        self.gdi = ctypes.WinDLL("gdi32")
        self.user = ctypes.WinDLL("user32")
        g, u = self.gdi, self.user
        g.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
        g.CreateFontW.restype = wintypes.HFONT
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.CreateSolidBrush.argtypes = [wintypes.COLORREF]
        g.CreateSolidBrush.restype = wintypes.HBRUSH
        g.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.COLORREF]
        g.CreatePen.restype = wintypes.HPEN
        g.RoundRect.argtypes = [wintypes.HDC] + [ctypes.c_int] * 6
        g.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
        g.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
        u.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
        u.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int,
                               ctypes.POINTER(wintypes.RECT), wintypes.UINT]
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
        g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
        g.DeleteDC.argtypes = [wintypes.HDC]
        g.BitBlt.argtypes = [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.HDC] + [ctypes.c_int] * 2 + [wintypes.DWORD]
        self.fonts = OrderedDict()
        self._buffer_dc = self._bitmap = self._old_bitmap = None
        self._buffer_size = None
        self._frame_key = None
        self.gdiplus = ctypes.WinDLL("gdiplus")

        class StartupInput(ctypes.Structure):
            _fields_ = [("version", wintypes.UINT), ("callback", ctypes.c_void_p),
                        ("suppress_thread", wintypes.BOOL), ("suppress_codecs", wintypes.BOOL)]

        self._startup_input = StartupInput(1, None, False, False)
        self._gdiplus_token = ctypes.c_size_t()
        self.gdiplus.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_size_t),
                                                ctypes.POINTER(StartupInput), ctypes.c_void_p]
        self.gdiplus.GdiplusStartup.restype = ctypes.c_int
        self._gdiplus_started = self.gdiplus.GdiplusStartup(
            ctypes.byref(self._gdiplus_token), ctypes.byref(self._startup_input), None) == 0
        self._configure_gdiplus()

    def _configure_gdiplus(self):
        g = self.gdiplus
        g.GdipCreateFromHDC.argtypes = [wintypes.HDC, ctypes.POINTER(ctypes.c_void_p)]
        g.GdipSetSmoothingMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        g.GdipSetPixelOffsetMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        g.GdipFlush.argtypes = [ctypes.c_void_p, ctypes.c_int]
        g.GdipCreatePath.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
        g.GdipAddPathLineI.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 4
        g.GdipAddPathArcI.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_float] * 2
        g.GdipClosePathFigure.argtypes = [ctypes.c_void_p]
        g.GdipCreateSolidFill.argtypes = [wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
        g.GdipCreatePen1.argtypes = [wintypes.DWORD, ctypes.c_float, ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_void_p)]
        g.GdipFillPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        g.GdipDrawPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        for name in ("GdipDeleteBrush", "GdipDeletePen", "GdipDeletePath", "GdipDeleteGraphics"):
            getattr(g, name).argtypes = [ctypes.c_void_p]
        g.GdiplusShutdown.argtypes = [ctypes.c_size_t]

    @staticmethod
    def _argb(color):
        red, green, blue = color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF
        return 0xFF000000 | red << 16 | green << 8 | blue

    def _round_rect(self, graphics, x, y, width, height, radius, fill, border, pen_width):
        g = self.gdiplus
        radius = max(0, min(radius, width // 2, height // 2))
        if not graphics or not radius:
            return False
        path, brush, pen = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        if g.GdipCreatePath(0, ctypes.byref(path)) != 0:
            return False
        diameter = radius * 2
        try:
            g.GdipAddPathLineI(path, x + radius, y, x + width - radius, y)
            g.GdipAddPathArcI(path, x + width - diameter, y, diameter, diameter, 270.0, 90.0)
            g.GdipAddPathLineI(path, x + width, y + radius, x + width, y + height - radius)
            g.GdipAddPathArcI(path, x + width - diameter, y + height - diameter,
                              diameter, diameter, 0.0, 90.0)
            g.GdipAddPathLineI(path, x + width - radius, y + height, x + radius, y + height)
            g.GdipAddPathArcI(path, x, y + height - diameter, diameter, diameter, 90.0, 90.0)
            g.GdipAddPathLineI(path, x, y + height - radius, x, y + radius)
            g.GdipAddPathArcI(path, x, y, diameter, diameter, 180.0, 90.0)
            g.GdipClosePathFigure(path)
            if g.GdipCreateSolidFill(self._argb(fill), ctypes.byref(brush)) == 0:
                g.GdipFillPath(graphics, brush, path)
            if border is not None and g.GdipCreatePen1(
                    self._argb(border), float(pen_width), 2, ctypes.byref(pen)) == 0:
                g.GdipDrawPath(graphics, pen, path)
            return True
        finally:
            if pen:
                g.GdipDeletePen(pen)
            if brush:
                g.GdipDeleteBrush(brush)
            g.GdipDeletePath(path)

    def close(self):
        self.release_frame()
        for font in self.fonts.values():
            self.gdi.DeleteObject(font)
        self.fonts.clear()
        if self._gdiplus_started:
            self.gdiplus.GdiplusShutdown(self._gdiplus_token)
            self._gdiplus_started = False

    def release_frame(self):
        """Release the large surface when hidden; keep only the bounded font cache."""
        if self._buffer_dc:
            if self._old_bitmap:
                self.gdi.SelectObject(self._buffer_dc, self._old_bitmap)
            if self._bitmap:
                self.gdi.DeleteObject(self._bitmap)
            self.gdi.DeleteDC(self._buffer_dc)
        self._buffer_dc = self._bitmap = self._old_bitmap = None
        self._buffer_size = self._frame_key = None

    def paint(self, hdc, width, height, category, selected_action, actions, status="",
              discord_data=None, performance_data=None, performance_status=""):
        if self._buffer_size != (width, height):
            self.release_frame()
            self._buffer_dc = self.gdi.CreateCompatibleDC(hdc)
            if not self._buffer_dc:
                raise OSError("Impossibile creare il buffer HUD")
            self._bitmap = self.gdi.CreateCompatibleBitmap(hdc, width, height)
            if not self._bitmap:
                self.release_frame()
                raise OSError("Impossibile allocare la superficie HUD")
            self._old_bitmap = self.gdi.SelectObject(self._buffer_dc, self._bitmap)
            self._buffer_size = (width, height)
        state = discord_data or {}
        friends = state.get("friends") or []
        # Only data actually displayed belongs in the frame cache key.
        social_key = (state.get("available"), state.get("connected"), state.get("status"),
                      state.get("error"), len(friends), repr(friends[:2]))
        performance_key = tuple(sorted((performance_data or {}).items()))
        key = (width, height, category, selected_action, tuple(actions), status,
               social_key, performance_key, performance_status, time.strftime("%Y%m%d%H%M"))
        if key != self._frame_key:
            self._frame_key = None  # An interrupted paint must never count as a cached frame.
            graphics = ctypes.c_void_p()
            try:
                if self._gdiplus_started and self.gdiplus.GdipCreateFromHDC(
                        self._buffer_dc, ctypes.byref(graphics)) == 0:
                    self.gdiplus.GdipSetSmoothingMode(graphics, 4)
                    self.gdiplus.GdipSetPixelOffsetMode(graphics, 2)
                self._draw(self._buffer_dc, width, height, category, selected_action,
                           actions, status, discord_data, graphics, performance_data,
                           performance_status)
            finally:
                if graphics:
                    self.gdiplus.GdipFlush(graphics, 1)
                    self.gdiplus.GdipDeleteGraphics(graphics)
            self._frame_key = key
        self.gdi.BitBlt(hdc, 0, 0, width, height, self._buffer_dc, 0, 0, 0x00CC0020)

    def paint_performance_osd(self, hdc, width, height, data):
        """Paint the small click-through performance display without allocating a surface."""
        g, u = self.gdi, self.user
        background = g.CreateSolidBrush(BACKGROUND)
        bounds = wintypes.RECT(0, 0, width, height)
        u.FillRect(hdc, ctypes.byref(bounds), background)
        g.DeleteObject(background)
        g.SetBkMode(hdc, 1)

        def box(x, y, w, h, fill, border):
            brush = g.CreateSolidBrush(fill)
            pen = g.CreatePen(0, 1, fill)
            old_brush = g.SelectObject(hdc, brush)
            old_pen = g.SelectObject(hdc, pen)
            g.RoundRect(hdc, x, y, x + w, y + h, 10, 10)
            g.SelectObject(hdc, old_pen)
            g.SelectObject(hdc, old_brush)
            g.DeleteObject(pen)
            g.DeleteObject(brush)

        def text(value, x, y, w, h, size, color, bold=False):
            key = (-size, bold, "Segoe UI")
            if key not in self.fonts:
                self.fonts[key] = g.CreateFontW(-size, 0, 0, 0, 600 if bold else 400,
                                                0, 0, 0, 1, 0, 0, 5, 5, "Segoe UI")
            old = g.SelectObject(hdc, self.fonts[key])
            g.SetTextColor(hdc, color)
            r = wintypes.RECT(x, y, x + w, y + h)
            u.DrawTextW(hdc, value, -1, ctypes.byref(r), 0x800 | 0x20 | 0x4)
            g.SelectObject(hdc, old)

        def percentage(key):
            value = data.get(key)
            if value is None:
                return "N/D"
            suffix = "" if key in ("fps", "one_percent_low") else "%"
            return f"{value:.0f}{suffix}"

        def memory(used, total, mb=False):
            used, total = data.get(used), data.get(total)
            if used is None:
                return "N/D"
            divisor = 1024 if mb else 1024 ** 3
            return f"{used / divisor:.1f}/{total / divisor:.1f} GB" if total else f"{used / divisor:.1f} GB"

        text("FEYORA  /  PRESTAZIONI", 14, 8, 300, 22, 12, TEXT, True)
        tiles = (("FPS", percentage("fps")), ("1% LOW", percentage("one_percent_low")),
                 ("CPU", percentage("cpu_percent")), ("GPU", percentage("gpu_percent")),
                 ("RAM", memory("ram_used", "ram_total")),
                 ("VRAM", memory("vram_used_mb", "vram_total_mb", True)))
        for index, (label, value) in enumerate(tiles):
            col, row = index % 3, index // 3
            x, y = 12 + col * 122, 34 + row * 50
            box(x, y, 114, 43, CARD, BORDER)
            text(label, x + 8, y + 3, 98, 15, 9, MUTED, True)
            text(value, x + 8, y + 18, 98, 21, 12, PRIMARY, True)
        text((data.get("status") or "")[:58], 14, 134, 360, 12, 8, MUTED)

    def _draw(self, hdc, width, height, category, selected_action, actions, status,
              discord_data, graphics, performance_data, performance_status):
        # Design coordinates preserve proportions on handheld and desktop displays.
        scale = min(width / 1120, height / 420)
        ox, oy = (width - 1120 * scale) / 2, (height - 420 * scale) / 2
        g, u = self.gdi, self.user

        def rect(x, y, w, h):
            return wintypes.RECT(round(ox + x * scale), round(oy + y * scale),
                                 round(ox + (x + w) * scale), round(oy + (y + h) * scale))

        def box(x, y, w, h, fill, border=None, radius=18):
            border = None  # Tonal surfaces, including focus, replace outlines.
            r = rect(x, y, w, h)
            if self._round_rect(graphics, r.left, r.top, r.right - r.left, r.bottom - r.top,
                                round(radius * scale), fill, border, max(1, round(scale))):
                return
            brush = g.CreateSolidBrush(fill)
            pen = g.CreatePen(0, max(1, round(scale)), fill if border is None else border)
            old_brush, old_pen = g.SelectObject(hdc, brush), g.SelectObject(hdc, pen)
            g.RoundRect(hdc, r.left, r.top, r.right, r.bottom,
                        round(radius * scale), round(radius * scale))
            g.SelectObject(hdc, old_pen)
            g.SelectObject(hdc, old_brush)
            g.DeleteObject(pen)
            g.DeleteObject(brush)

        def text(value, x, y, w, h=24, size=14, color=TEXT, bold=False, center=False,
                 wrap=False, icon=False):
            if graphics:
                self.gdiplus.GdipFlush(graphics, 1)  # Keep GDI and GDI+ drawing order deterministic.
            family = "Segoe MDL2 Assets" if icon else "Segoe UI"
            key = (max(10, round(size * scale)), bold, family)
            if key not in self.fonts:
                if len(self.fonts) >= 64:
                    _, expired_font = self.fonts.popitem(last=False)
                    g.DeleteObject(expired_font)
                # CLEARTYPE_QUALITY on screen; DPI-aware process scaling keeps this crisp.
                self.fonts[key] = g.CreateFontW(-key[0], 0, 0, 0, 600 if bold else 400,
                                               0, 0, 0, 1, 0, 0, 5, 5, family)
            self.fonts.move_to_end(key)
            old = g.SelectObject(hdc, self.fonts[key])
            g.SetTextColor(hdc, color)
            bounds = rect(x, y, w, h)
            # NOPREFIX, END_ELLIPSIS; multiline descriptions wrap within their card.
            flags = 0x800 | 0x8000 | (0x10 if wrap else 0x20 | 0x4) | (1 if center else 0)
            u.DrawTextW(hdc, value, -1, ctypes.byref(bounds), flags)
            g.SelectObject(hdc, old)

        brush = g.CreateSolidBrush(BACKGROUND)
        bounds = wintypes.RECT(0, 0, width, height)
        u.FillRect(hdc, ctypes.byref(bounds), brush)
        g.DeleteObject(brush)
        g.SetBkMode(hdc, 1)

        # Compact brand header and capsule navigation from the Stitch composition.
        box(24, 20, 36, 36, PRIMARY, radius=14)
        text("F", 24, 20, 36, 36, 22, ON_PRIMARY, True, True)
        text("FEYORA", 72, 16, 200, 25, 19, TEXT, True)
        text("CONTROL CENTER", 73, 40, 200, 16, 11, MUTED)
        text(time.strftime("%H:%M"), 978, 18, 116, 28, 22, PRIMARY, True, True)
        text(time.strftime("%d / %m"), 978, 45, 116, 15, 11, MUTED, center=True)

        tab_w = 1072 / len(CATEGORIES)
        for i, name in enumerate(CATEGORIES):
            left = 24 + tab_w * i
            active = i == category
            if active:
                box(left, 89, tab_w - 8, 42, PRIMARY, radius=42)
            ink = ON_PRIMARY if active else MUTED
            text(ICONS[i], left + 14, 89, 26, 42, 18, ink, icon=True)
            text(name, left + 47, 89, tab_w - 57, 42, 14, ink, active)

        # Two content panels: functional controls and honest contextual information.
        box(24, 148, 698, 214, SURFACE, BORDER, 24)
        box(738, 148, 358, 214, SURFACE, BORDER, 24)
        titles = ("La tua sessione", "Scaling con Magpie", "Monitoraggio", "Mixer e dispositivi",
                  "Discord Social", "Catture e galleria", "Preferenze rapide")
        text(ICONS[category], 42, 161, 24, 26, 19, PRIMARY, icon=True)
        text(titles[category], 77, 161, 460, 28, 18, TEXT, True)
        if category == 1:
            modes = [(index, title, action) for index, (title, action) in enumerate(actions)
                     if action.startswith("magpie_mode:")]
            text(f"{len(modes)} MODELLI", 588, 164, 112, 23, 10, MUTED, center=True)
            toggle_title, toggle_action = actions[0]
            focused = selected_action == 0
            box(42, 199, 660, 43, SELECTED if focused else CARD,
                PRIMARY if focused else BORDER, 15)
            box(54, 204, 32, 32, PRIMARY if focused else BORDER, radius=12)
            text(ACTION_ICONS.get(toggle_action, "\ue713"), 54, 204, 32, 32, 18,
                 ON_PRIMARY if focused else PRIMARY, center=True, icon=True)
            text(toggle_title, 98, 199, 580, 43, 14, TEXT, focused)
            mode_w = 159
            for mode_index, (index, title, action) in enumerate(modes):
                col, row = mode_index % 4, mode_index // 4
                left, top = 42 + col * 167, 251 + row * 52
                focused = selected_action == index
                active = title.endswith("· attivo")
                name = title.rsplit("·", 1)[0].strip() if active else title
                fill = SELECTED if focused or active else CARD
                edge = PRIMARY if focused else (SECONDARY if active else BORDER)
                box(left, top, mode_w, 44, fill, edge, 14)
                text(name, left + 8, top + 3, mode_w - 16, 38, 12,
                     TEXT if focused or active else MUTED, focused or active, True)
            support = [(index, title, action) for index, (title, action) in enumerate(actions)
                       if action in ("magpie_install", "magpie_info")]
            for support_index, (index, title, action) in enumerate(support):
                focused = selected_action == index
                left, top = 758, 291 + support_index * 36
                box(left, top, 318, 30, SELECTED if focused else CARD,
                    PRIMARY if focused else BORDER, 13)
                text(title, left + 12, top, 294, 30, 12,
                     TEXT if focused else MUTED, focused)
        elif category == 2:
            rows = max(1, (len(actions) + 1) // 2)
            card_h = min(116, (150 - (rows - 1) * 8) / rows)
            for index, (title, action) in enumerate(actions):
                left, top = 42 + (index % 2) * 338, 199 + (index // 2) * (card_h + 8)
                focused = selected_action == index
                box(left, top, 322, card_h, SELECTED if focused else CARD,
                    PRIMARY if focused else BORDER, 18)
                text(ACTION_ICONS.get(action, "\ue713"), left + 10, top, 28, card_h, 18, PRIMARY, icon=True)
                text(title, left + 46, top, 262, card_h, 14, TEXT, focused)
            data = performance_data or {}
            def metric(key, suffix="%", digits=0):
                number = data.get(key)
                return "N/D" if number is None else f"{number:.{digits}f}{suffix}"
            def memory(used, total, mb=False):
                used, total = data.get(used), data.get(total)
                if used is None:
                    return "N/D"
                divisor = 1024 if mb else 1024 ** 3
                return f"{used / divisor:.1f} / {total / divisor:.1f} GB" if total else f"{used / divisor:.1f} GB"
            metrics = (("FPS", metric("fps", "")), ("1% LOW", metric("one_percent_low", "")),
                       ("CPU", metric("cpu_percent")), ("GPU", metric("gpu_percent")),
                       ("RAM", memory("ram_used", "ram_total")),
                       ("VRAM", memory("vram_used_mb", "vram_total_mb", mb=True)))
            for index, (label, value) in enumerate(metrics):
                col, row = index % 2, index // 2
                left, top = 758 + col * 165, 165 + row * 60
                box(left, top, 153, 51, CARD, BORDER, 14)
                text(label, left + 10, top + 5, 135, 16, 10, MUTED, True)
                text(value, left + 10, top + 21, 135, 25, 16, PRIMARY, True)
            source = performance_status or data.get("status", "Avvio raccolta…")
            if not data.get("presentmon_installed"):
                source = "Installa PresentMon per rilevare FPS e 1% low"
            text(source, 758, 350, 318, 24, 10, MUTED, wrap=True)
        else:
            visible_actions = actions[:5] if category == 3 else actions
            text(("5 COMANDI" if category == 3 else f"{len(actions)} COMANDI"),
                 588, 164, 112, 23, 10, MUTED, center=True)
            rows = (len(visible_actions) + 1) // 2
            card_h = min(116, (150 - (rows - 1) * 8) / rows)
            card_w = 322
            for i, (title, action) in enumerate(visible_actions):
                left, top = 42 + (i % 2) * 338, 199 + (i // 2) * (card_h + 8)
                focused = i == selected_action
                box(left, top, card_w, card_h, SELECTED if focused else CARD,
                    PRIMARY if focused else BORDER, 18)
                if card_h >= 65 and scale >= 0.85:
                    box(left + 12, top + 13, 34, 34, PRIMARY if focused else BORDER, radius=12)
                    text(ACTION_ICONS.get(action.split(":", 1)[0], "\ue713"), left + 12, top + 13, 34, 34,
                         19, ON_PRIMARY if focused else PRIMARY, center=True, icon=True)
                    text(title, left + 58, top + 12, card_w - 78, 36, 15, TEXT, True, wrap=True)
                    text(ACTION_HINTS.get(action, ""), left + 14, top + 49, card_w - 28,
                         22, 12, MUTED)
                else:
                    text(ACTION_ICONS.get(action.split(":", 1)[0], "\ue713"), left + 10, top, 28, card_h,
                         18, PRIMARY, icon=True)
                    text(title, left + 46, top, card_w - 60, card_h, 14, TEXT, focused)

        is_window_page = category == 0 and bool(actions) and actions[0][1] == "window_switcher_back"
        headings = (("Finestre aperte" if is_window_page else "La tua sessione"), "BACKEND ESTERNO", "Performance HUD", "Audio di Windows",
                    "Amici e presenza", "Un momento da conservare", "Il tuo spazio di gioco")
        descriptions = (
            ("Scegli una finestra e premi A per portarla in primo piano. LB/RB cambia pagina." if is_window_page
             else "Riprendi il gioco o passa rapidamente a un'altra finestra aperta."),
            "Scegli algoritmi e profili in Magpie. Avvia lo scaling da qui sulla finestra del gioco.",
            "FPS e 1% low da PresentMon; utilizzo hardware e memoria dai sensori disponibili.",
            "I comandi regolano il volume di sistema. Apri il mixer per gestire le singole applicazioni.",
            "Collega il tuo account per vedere gli amici e il loro stato. Chat e canali vocali non sono disponibili qui.",
            "Cattura schermo apre lo strumento di Windows. Le immagini salvate sono accessibili dalla galleria.",
            "Accedi alla libreria Feyora e alle impostazioni Game Bar di Windows.",
        )
        if category == 1:
            text("Modello attivo", 758, 167, 318, 23, 11, MUTED, True)
            current_mode = next((title.rsplit("·", 1)[0].strip()
                                 for title, action in actions
                                 if action.startswith("magpie_mode:") and title.endswith("· attivo")),
                                "Non configurato")
            text(current_mode, 758, 190, 318, 30, 20, TEXT, True)
            text("Scegli un riquadro e premi A. Magpie si riavvia in background per applicare il modello.",
                 758, 226, 318, 40, 12, MUTED, wrap=True)
            text(status or "", 758, 266, 318, 19, 10, PRIMARY)
            if status.startswith("Download Magpie:") and status.endswith("%"):
                try:
                    percent = min(100, max(0, int(status.split(":", 1)[1].strip().rstrip("%"))))
                    box(758, 292, 300, 6, rgb(40, 58, 64), radius=3)
                    if percent:
                        box(758, 292, 3 * percent, 6, PRIMARY, radius=3)
                except ValueError:
                    pass
        elif category == 2:
            pass  # The live metric cards were drawn above.
        elif category == 3:
            # Dedicated mini-player: keep system audio actions in the main panel,
            # and give Spotify's three transport controls a clear visual group.
            spotify_green = rgb(30, 215, 96)
            box(758, 164, 30, 30, spotify_green, radius=15)
            text("♫", 758, 163, 30, 30, 18, rgb(8, 16, 11), True, True)
            text("Spotify", 798, 162, 250, 25, 18, TEXT, True)
            text("RIPRODUZIONE", 798, 184, 250, 18, 10, MUTED, True)
            text("Usa i controlli multimediali", 758, 214, 310, 24, 13, MUTED)
            spotify_controls = (
                (5, "spotify_prev", "Precedente"),
                (6, "spotify_toggle", "Play / pausa"),
                (7, "spotify_next", "Successivo"),
            )
            for index, action, label in spotify_controls:
                left = 758 + (index - 5) * 105
                focused = selected_action == index
                is_play = action == "spotify_toggle"
                button_fill = SELECTED if focused else CARD
                box(left, 245, 91, 62, button_fill,
                    PRIMARY if focused else BORDER, 18)
                if is_play:
                    box(left + 30, 252, 31, 31,
                        spotify_green if focused else rgb(43, 74, 57), radius=16)
                    icon_color = rgb(8, 16, 11) if focused else spotify_green
                else:
                    icon_color = PRIMARY if focused else TEXT
                text(ACTION_ICONS.get(action, "\ue713"), left + (30 if is_play else 31),
                     252, 30, 31, 20, icon_color, True, True, icon=True)
                text(label, left + 3, 283, 85, 19, 10,
                     TEXT if focused else MUTED, focused, True)
            text("I tasti inviano comandi a Spotify", 758, 323, 318, 20, 11, MUTED)
        elif category == 4:
            text(headings[category], 758, 167, 318, 28, 17, TEXT, True)
            state = discord_data or {}
            if not state.get("available"):
                description = state.get("error") or "Integrazione non inclusa in questa build."
            elif state.get("connected"):
                friends = state.get("friends", [])
                description = f"{len(friends)} amici online" if friends else "Nessun amico online al momento."
            elif state.get("status") == "authorizing":
                description = "Completa il collegamento Discord nella finestra aperta."
            else:
                description = "Collega Discord per vedere amici online e presenza."
            text(description, 758, 203, 310, 35, 13, MUTED, wrap=True)
            friends = (state.get("friends") or [])[:2]
            for i, friend in enumerate(friends):
                top = 240 + i * 31
                box(758, top, 318, 27, CARD, radius=12)
                text(friend.get("name", "Amico Discord"), 770, top, 210, 27, 12, TEXT, True)
                presence = str(friend.get("status", "Online")).replace("OnlinePlayingGame", "In gioco")
                if scale < 0.85:
                    presence = "In gioco" if presence == "In gioco" else "Online"
                text(presence, 984, top, 80, 27, 10, PRIMARY, center=True)
        else:
            text(headings[category], 758, 167, 318, 28, 17, TEXT, True)
            text(descriptions[category], 758, 208, 310, 80, 14, MUTED, wrap=True)
        foot_y = 315 if category == 4 else 306
        if category not in (1, 2, 3):
            box(758, foot_y, 318, 36, CARD, radius=14)
        footnote = status if category == 1 and status else (
            "B  ·  Torna al gioco", "Frame Generation non supportata", "Dati aggiornati ogni secondo",
            "Volume generale e per applicazione", "Discord Social SDK", "Acquisizioni di Windows",
            "Impostazioni accessibili dal launcher"
        )[category]
        if category not in (1, 2, 3):
            text(footnote, 771, foot_y + 3, 292, 30, 12, PRIMARY)

        box(24, 378, 1072, 1, BORDER, radius=0)
        for left, key, caption, ink in ((24, "A", "Seleziona", PRIMARY), (172, "B", "Torna al gioco", SECONDARY)):
            box(left, 391, 22, 22, ink, radius=22)
            text(key, left, 391, 22, 22, 12, ON_PRIMARY, True, True)
            text(caption, left + 31, 390, 124, 24, 12, MUTED)
        text("D-Pad  Naviga", 388, 390, 180, 24, 12, MUTED)
        text("LB / RB  Cambia categoria", 824, 390, 272, 24, 12, MUTED)
