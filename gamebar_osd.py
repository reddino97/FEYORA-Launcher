"""FEYORA-styled, click-through performance overlay."""
import ctypes
from ctypes import wintypes
import threading


class PerformanceOsd:
    WIDTH, HEIGHT = 410, 192
    MARGIN = 18
    CORNERS = ('alto sinistra', 'alto destra', 'basso destra', 'basso sinistra')

    def __init__(self, monitor):
        self.monitor = monitor
        self.thread = None
        self.hwnd = None
        self.enabled = False
        self.closed = False
        self.position = 0
        self.ready = threading.Event()
        self.error = None

    @property
    def position_name(self):
        return self.CORNERS[self.position]

    def set_enabled(self, enabled):
        if self.closed:
            return
        self.enabled = enabled
        if enabled and not self.thread:
            self.thread = threading.Thread(target=self._run, name='GameBarPerformanceOSD', daemon=True)
            self.thread.start()
            if not self.ready.wait(3) or self.error:
                self.enabled = False
                raise RuntimeError(self.error or 'OSD non disponibile')
        if self.hwnd:
            self.user.PostMessageW(self.hwnd, 0x8001, int(enabled), 0)

    def cycle_position(self):
        self.position = (self.position + 1) % len(self.CORNERS)
        if self.hwnd:
            self.user.PostMessageW(self.hwnd, 0x8002, self.position, 0)
        return self.position_name

    def close(self):
        self.closed = True
        self.enabled = False
        if self.hwnd:
            self.user.PostMessageW(self.hwnd, 0x10, 0, 0)
        if self.thread:
            self.thread.join(timeout=2)

    def _run(self):
        try:
            self._window_loop()
        except Exception as exc:
            self.error = str(exc)
            self.ready.set()

    def _window_loop(self):
        u = self.user = ctypes.WinDLL('user32', use_last_error=True)
        g = ctypes.WinDLL('gdi32')
        k = ctypes.WinDLL('kernel32')

        callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                           wintypes.WPARAM, wintypes.LPARAM)

        class WindowClass(ctypes.Structure):
            _fields_ = [('style', wintypes.UINT), ('proc', callback_type), ('extra', ctypes.c_int),
                        ('window_extra', ctypes.c_int), ('instance', wintypes.HINSTANCE),
                        ('icon', wintypes.HICON), ('cursor', wintypes.HANDLE), ('background', wintypes.HBRUSH),
                        ('menu', wintypes.LPCWSTR), ('name', wintypes.LPCWSTR)]

        class Paint(ctypes.Structure):
            _fields_ = [('dc', wintypes.HDC), ('erase', wintypes.BOOL), ('rect', wintypes.RECT),
                        ('restore', wintypes.BOOL), ('update', wintypes.BOOL), ('reserved', ctypes.c_byte * 32)]

        class MonitorInfo(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('monitor', wintypes.RECT),
                        ('work', wintypes.RECT), ('flags', wintypes.DWORD)]

        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
            wintypes.HINSTANCE, ctypes.c_void_p]
        u.CreateWindowExW.restype = wintypes.HWND
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(Paint)]
        u.BeginPaint.restype = wintypes.HDC
        u.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(Paint)]
        u.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int,
                                ctypes.POINTER(wintypes.RECT), wintypes.UINT]
        u.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
        u.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.DestroyWindow.argtypes = [wintypes.HWND]
        u.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
        u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
        u.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.MonitorFromWindow.restype = wintypes.HANDLE
        u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        g.CreateSolidBrush.argtypes = [wintypes.COLORREF]
        g.CreateSolidBrush.restype = wintypes.HBRUSH
        g.CreateRoundRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                         ctypes.c_int, ctypes.c_int, ctypes.c_int]
        g.CreateRoundRectRgn.restype = wintypes.HANDLE
        g.FillRgn.argtypes = [wintypes.HDC, wintypes.HANDLE, wintypes.HBRUSH]
        g.RoundRect.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int]
        g.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
        g.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
        g.GetStockObject.argtypes = [ctypes.c_int]
        g.GetStockObject.restype = wintypes.HGDIOBJ
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.CreateFontW.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR]
        g.CreateFontW.restype = wintypes.HFONT
        k.GetModuleHandleW.restype = wintypes.HMODULE

        def color(red, green, blue):
            return red | (green << 8) | (blue << 16)

        background = g.CreateSolidBrush(color(17, 47, 45))
        tile_brush = g.CreateSolidBrush(color(27, 67, 61))
        title_font = g.CreateFontW(-12, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 5, 0, 'Segoe UI')
        value_font = g.CreateFontW(-23, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 5, 0, 'Segoe UI')
        normal_font = g.CreateFontW(-12, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, 'Segoe UI')

        def draw_text(dc, text, x, y, width, height, rgb, font, flags=0x10 | 0x800):
            g.SetTextColor(dc, color(*rgb))
            old_font = g.SelectObject(dc, font)
            rect = wintypes.RECT(x, y, x + width, y + height)
            u.DrawTextW(dc, text, -1, ctypes.byref(rect), flags)
            g.SelectObject(dc, old_font)

        def place(hwnd, position):
            info = MonitorInfo()
            info.size = ctypes.sizeof(info)
            monitor = u.MonitorFromWindow(hwnd, 2)
            if not monitor or not u.GetMonitorInfoW(monitor, ctypes.byref(info)):
                return
            left, top, right, bottom = info.work.left, info.work.top, info.work.right, info.work.bottom
            x = right - self.WIDTH - self.MARGIN if position in (1, 2) else left + self.MARGIN
            y = bottom - self.HEIGHT - self.MARGIN if position in (2, 3) else top + self.MARGIN
            u.SetWindowPos(hwnd, wintypes.HWND(-1), x, y, self.WIDTH, self.HEIGHT, 0x0010 | 0x0040)

        @callback_type
        def callback(hwnd, message, wp, lp):
            if message == 0x8001:
                u.ShowWindow(hwnd, 4 if wp else 0)
                if wp:
                    u.SetTimer(hwnd, 1, 500, None)
                else:
                    u.KillTimer(hwnd, 1)
                return 0
            if message == 0x8002:
                place(hwnd, int(wp) % len(self.CORNERS))
                return 0
            if message == 0x113:
                u.InvalidateRect(hwnd, None, False)
                return 0
            if message == 0xF:
                paint = Paint()
                dc = u.BeginPaint(hwnd, ctypes.byref(paint))
                try:
                    g.SetBkMode(dc, 1)
                    outer = g.CreateRoundRectRgn(0, 0, self.WIDTH + 1, self.HEIGHT + 1, 28, 28)
                    g.FillRgn(dc, outer, background)
                    g.DeleteObject(outer)
                    draw_text(dc, 'FEYORA  ·  PRESTAZIONI', 20, 15, 320, 22, (216, 239, 73), title_font)
                    draw_text(dc, self.position_name.upper(), 290, 15, 100, 22, (74, 205, 194), normal_font, 0x2 | 0x800)

                    data = self.monitor.snapshot()
                    def number(key, suffix=''):
                        value = data.get(key)
                        return 'N/D' if value is None else f'{value:.0f}{suffix}'
                    def memory(key, divisor):
                        value = data.get(key)
                        return 'N/D' if value is None else f'{value / divisor:.1f} GB'

                    metrics = [
                        ('FPS', number('fps')), ('1% LOW', number('one_percent_low')),
                        ('CPU', number('cpu_percent', '%')), ('GPU', number('gpu_percent', '%')),
                        ('RAM', memory('ram_used', 1024**3)), ('VRAM', memory('vram_used_mb', 1024)),
                    ]
                    for index, (label, value) in enumerate(metrics):
                        column, row = index % 3, index // 3
                        x, y = 18 + column * 126, 48 + row * 69
                        card = g.CreateRoundRectRgn(x, y, x + 116, y + 61, 14, 14)
                        g.FillRgn(dc, card, tile_brush)
                        g.DeleteObject(card)
                        draw_text(dc, label, x + 10, y + 7, 96, 17, (151, 199, 186), title_font)
                        draw_text(dc, value, x + 10, y + 25, 96, 31, (245, 249, 235), value_font)
                finally:
                    u.EndPaint(hwnd, ctypes.byref(paint))
                return 0
            if message == 0x10:
                u.DestroyWindow(hwnd)
                return 0
            if message == 2:
                u.PostQuitMessage(0)
                return 0
            return u.DefWindowProcW(hwnd, message, wp, lp)

        instance = k.GetModuleHandleW(None)
        name = 'FEYORA_GAMEBAR_PERFORMANCE'
        wc = WindowClass(0, callback, 0, 0, instance, None, None, None, None, name)
        u.RegisterClassW.argtypes = [ctypes.POINTER(WindowClass)]
        u.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        try:
            if not u.RegisterClassW(ctypes.byref(wc)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.hwnd = u.CreateWindowExW(0x80000 | 0x20 | 0x08000000 | 0x8 | 0x80,
                name, '', 0x80000000, 18, 18, self.WIDTH, self.HEIGHT,
                None, None, instance, None)
            if not self.hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            region = g.CreateRoundRectRgn(0, 0, self.WIDTH + 1, self.HEIGHT + 1, 28, 28)
            u.SetWindowRgn(self.hwnd, region, True)
            u.SetLayeredWindowAttributes(self.hwnd, 0, 248, 2)
            place(self.hwnd, self.position)
            self.ready.set()
            message = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                u.TranslateMessage(ctypes.byref(message))
                u.DispatchMessageW(ctypes.byref(message))
        finally:
            self.hwnd = None
            for obj in (background, tile_brush, title_font, value_font, normal_font):
                g.DeleteObject(obj)
            u.UnregisterClassW(name, instance)
