"""Independent, click-through performance surface; no native Control Center."""
import ctypes
from ctypes import wintypes
import threading


class PerformanceOsd:
    def __init__(self, monitor):
        self.monitor = monitor
        self.thread = None
        self.hwnd = None
        self.enabled = False
        self.closed = False
        self.ready = threading.Event()
        self.error = None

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
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        class WindowClass(ctypes.Structure):
            _fields_ = [('style', wintypes.UINT), ('proc', callback_type), ('extra', ctypes.c_int),
                        ('window_extra', ctypes.c_int), ('instance', wintypes.HINSTANCE),
                        ('icon', wintypes.HICON), ('cursor', wintypes.HANDLE), ('background', wintypes.HBRUSH),
                        ('menu', wintypes.LPCWSTR), ('name', wintypes.LPCWSTR)]
        class Paint(ctypes.Structure):
            _fields_ = [('dc', wintypes.HDC), ('erase', wintypes.BOOL), ('rect', wintypes.RECT),
                        ('restore', wintypes.BOOL), ('update', wintypes.BOOL), ('reserved', ctypes.c_byte * 32)]
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
        u.CreateWindowExW.restype = wintypes.HWND
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(Paint)]
        u.BeginPaint.restype = wintypes.HDC
        u.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(Paint)]
        u.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT), wintypes.UINT]
        u.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
        u.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
        u.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.DestroyWindow.argtypes = [wintypes.HWND]
        u.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
        u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
        g.CreateSolidBrush.argtypes = [wintypes.COLORREF]
        g.CreateSolidBrush.restype = wintypes.HBRUSH
        g.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
        g.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
        g.GetStockObject.argtypes = [ctypes.c_int]
        g.GetStockObject.restype = wintypes.HGDIOBJ
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        k.GetModuleHandleW.restype = wintypes.HMODULE
        brush = g.CreateSolidBrush(0x1B1816)
        @callback_type
        def callback(hwnd, message, wp, lp):
            if message == 0x8001:
                u.ShowWindow(hwnd, 4 if wp else 0)
                if wp: u.SetTimer(hwnd, 1, 500, None)
                else: u.KillTimer(hwnd, 1)
                return 0
            if message == 0x113:
                u.InvalidateRect(hwnd, None, False)
                return 0
            if message == 0xF:
                paint = Paint()
                dc = u.BeginPaint(hwnd, ctypes.byref(paint))
                try:
                    rect = wintypes.RECT(0, 0, 310, 150)
                    u.FillRect(dc, ctypes.byref(rect), brush)
                    g.SetBkMode(dc, 1)
                    g.SetTextColor(dc, 0xFFF5C3)
                    old = g.SelectObject(dc, g.GetStockObject(17))
                    data = self.monitor.snapshot()
                    def number(key, suffix=''):
                        value = data.get(key)
                        return 'N/D' if value is None else f'{value:.0f}{suffix}'
                    def memory(key, divisor):
                        value = data.get(key)
                        return 'N/D' if value is None else f'{value / divisor:.1f} GB'
                    text = ('FEYORA  ·  PRESTAZIONI\n\n'
                            f"FPS {number('fps')}     1% LOW {number('one_percent_low')}\n"
                            f"CPU {number('cpu_percent', '%')}     GPU {number('gpu_percent', '%')}\n"
                            f"RAM {memory('ram_used', 1024**3)}     VRAM {memory('vram_used_mb', 1024)}")
                    rect = wintypes.RECT(16, 12, 300, 142)
                    u.DrawTextW(dc, text, -1, ctypes.byref(rect), 0x10 | 0x800)
                    g.SelectObject(dc, old)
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
                name, '', 0x80000000, 18, 18, 310, 150, None, None, instance, None)
            if not self.hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            u.SetLayeredWindowAttributes(self.hwnd, 0, 238, 2)
            self.ready.set()
            message = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                u.TranslateMessage(ctypes.byref(message))
                u.DispatchMessageW(ctypes.byref(message))
        finally:
            self.hwnd = None
            g.DeleteObject(brush)
            u.UnregisterClassW(name, instance)
