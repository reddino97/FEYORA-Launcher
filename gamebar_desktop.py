"""Desktop capabilities for the standalone Game Bar service (no HUD window)."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys


class _PointL(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


class _DisplayMode(ctypes.Structure):
    _fields_ = [('dmPosition', _PointL), ('dmDisplayOrientation', ctypes.c_ulong),
                ('dmDisplayFixedOutput', ctypes.c_ulong)]


class _DevModeUnion(ctypes.Union):
    _fields_ = [('display', _DisplayMode), ('printer', ctypes.c_short * 8)]


class _DevMode(ctypes.Structure):
    # DEVMODEW layout used by EnumDisplaySettingsW/ChangeDisplaySettingsW.
    _anonymous_ = ('mode',)
    _fields_ = [
        ('dmDeviceName', ctypes.c_wchar * 32), ('dmSpecVersion', ctypes.c_ushort),
        ('dmDriverVersion', ctypes.c_ushort), ('dmSize', ctypes.c_ushort),
        ('dmDriverExtra', ctypes.c_ushort), ('dmFields', ctypes.c_ulong),
        ('mode', _DevModeUnion), ('dmColor', ctypes.c_short), ('dmDuplex', ctypes.c_short),
        ('dmYResolution', ctypes.c_short), ('dmTTOption', ctypes.c_short),
        ('dmCollate', ctypes.c_short), ('dmFormName', ctypes.c_wchar * 32),
        ('dmLogPixels', ctypes.c_ushort), ('dmBitsPerPel', ctypes.c_ulong),
        ('dmPelsWidth', ctypes.c_ulong), ('dmPelsHeight', ctypes.c_ulong),
        ('dmDisplayFlags', ctypes.c_ulong), ('dmDisplayFrequency', ctypes.c_ulong),
        ('dmICMMethod', ctypes.c_ulong), ('dmICMIntent', ctypes.c_ulong),
        ('dmMediaType', ctypes.c_ulong), ('dmDitherType', ctypes.c_ulong),
        ('dmReserved1', ctypes.c_ulong), ('dmReserved2', ctypes.c_ulong),
        ('dmPanningWidth', ctypes.c_ulong), ('dmPanningHeight', ctypes.c_ulong),
    ]


class DesktopActions:
    def __init__(self):
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        u = self.user
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindow.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        self.last_target = None

    def describe(self, hwnd):
        if not hwnd or not self.user.IsWindowVisible(hwnd):
            return None
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return None
        try:
            import psutil
            process = psutil.Process(pid.value)
            name = process.name().lower()
            exe = process.exe()
            if name in ('gamebar.exe', 'gamebarftserver.exe', 'feyora.gamebarwidget.exe',
                        'explorer.exe', 'applicationframehost.exe', 'feyora.exe'):
                return None
        except Exception:
            return None
        title = ctypes.create_unicode_buffer(512)
        self.user.GetWindowTextW(hwnd, title, len(title))
        if not title.value.strip():
            return None
        return dict(id=str(hwnd), title=title.value.strip(), pid=pid.value, exe=exe)

    def track(self):
        candidate = self.describe(self.user.GetForegroundWindow())
        if candidate:
            self.last_target = candidate
        if self.last_target and not self.user.IsWindow(int(self.last_target['id'])):
            self.last_target = None
        return self.last_target

    def windows(self):
        result = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _):
            candidate = self.describe(hwnd)
            if candidate:
                result.append(candidate)
            return True
        self.user.EnumWindows(visit, 0)
        return result

    def focus(self, target):
        if target and self.user.IsWindow(int(target['id'])):
            hwnd = int(target['id'])
            self.user.ShowWindow(hwnd, 9)
            self.user.SetForegroundWindow(hwnd)

    def force_close(self, target):
        """Terminate the exact app window tracked before Game Bar took focus."""
        if not target:
            raise RuntimeError('Nessuna app in primo piano da chiudere.')
        hwnd = int(target.get('id') or 0)
        pid = int(target.get('pid') or 0)
        if not hwnd or not pid or pid <= 4 or pid == os.getpid() or not self.user.IsWindow(hwnd):
            raise RuntimeError('La finestra selezionata non è più disponibile.')
        owner_pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
        if owner_pid.value != pid:
            raise RuntimeError('La finestra è cambiata. Riapri il widget e riprova.')
        import psutil
        try:
            process = psutil.Process(pid)
            name = process.name().lower()
            protected = {
                'system', 'registry', 'smss.exe', 'csrss.exe', 'wininit.exe', 'services.exe',
                'lsass.exe', 'winlogon.exe', 'svchost.exe', 'dwm.exe', 'explorer.exe',
                'gamebar.exe', 'gamebarftserver.exe', 'feyora.gamebarwidget.exe',
                'applicationframehost.exe', 'feyora.exe',
            }
            if name in protected:
                raise RuntimeError('Per sicurezza questa app non può essere chiusa dal widget.')
            process.terminate()
            try:
                process.wait(timeout=1.5)
            except psutil.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        except psutil.NoSuchProcess as exc:
            raise RuntimeError('L’app è già stata chiusa.') from exc
        if self.last_target and int(self.last_target.get('pid') or 0) == pid:
            self.last_target = None
        return name

    def display_output(self):
        """Return supported common output sizes without changing Windows DPI scaling."""
        enum = self.user.EnumDisplaySettingsW
        enum.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DevMode)]
        enum.restype = wintypes.BOOL
        current = _DevMode()
        current.dmSize = ctypes.sizeof(_DevMode)
        if not enum(None, 0xFFFFFFFF, ctypes.byref(current)):
            raise RuntimeError('Impossibile leggere la risoluzione dello schermo.')
        allowed = {(1280, 720): '720p', (1920, 1080): '1080p', (3840, 2160): '4K'}
        available = set()
        for index in range(4096):
            mode = _DevMode()
            mode.dmSize = ctypes.sizeof(_DevMode)
            if not enum(None, index, ctypes.byref(mode)):
                break
            size = (int(mode.dmPelsWidth), int(mode.dmPelsHeight))
            if size in allowed:
                available.add(size)
        current_size = (int(current.dmPelsWidth), int(current.dmPelsHeight))
        # Include the current mode even when it is a non-standard size; it is
        # displayed as status only, never offered as a preset unless supported.
        options = [dict(id=f'{w}x{h}', label=f'{allowed[(w, h)]} ({w}x{h})',
                        current=(w, h) == current_size)
                   for w, h in sorted(available, key=lambda item: item[0])]
        return dict(width=current_size[0], height=current_size[1], options=options)

    def set_display_output(self, width, height):
        """Select an enumerated common mode; never synthesize/stretch a resolution."""
        width, height = int(width), int(height)
        presets = {(1280, 720), (1920, 1080), (3840, 2160)}
        if (width, height) not in presets:
            raise ValueError('Risoluzione non supportata dal selettore FEYORA.')
        enum = self.user.EnumDisplaySettingsW
        enum.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DevMode)]
        enum.restype = wintypes.BOOL
        change = self.user.ChangeDisplaySettingsW
        change.argtypes = [ctypes.POINTER(_DevMode), wintypes.DWORD]
        change.restype = wintypes.LONG
        candidates = []
        for index in range(4096):
            mode = _DevMode()
            mode.dmSize = ctypes.sizeof(_DevMode)
            if not enum(None, index, ctypes.byref(mode)):
                break
            if int(mode.dmPelsWidth) == width and int(mode.dmPelsHeight) == height:
                candidates.append(mode)
        if not candidates:
            raise RuntimeError(f'Il monitor non dichiara una modalità {width} × {height}.')
        current = _DevMode()
        current.dmSize = ctypes.sizeof(_DevMode)
        enum(None, 0xFFFFFFFF, ctypes.byref(current))
        selected = min(candidates, key=lambda mode: abs(int(mode.dmDisplayFrequency) - int(current.dmDisplayFrequency)))
        result = change(ctypes.byref(selected), 0x00000004)  # CDS_FULLSCREEN, no persistent registry change
        if result != 0:
            messages = { -1: 'modalità non supportata', -2: 'errore generico', -3: 'riavvio necessario',
                         -4: 'impostazioni non valide', -5: 'driver non disponibile', -6: 'permessi insufficienti' }
            raise RuntimeError('Windows non ha applicato la risoluzione: ' + messages.get(result, f'errore {result}'))
        return f'{width}x{height}'

    def execute(self, action):
        if action in ('volume_up', 'volume_down', 'volume_mute'):
            code = dict(volume_up=0xAF, volume_down=0xAE, volume_mute=0xAD)[action]
            self.user.keybd_event(code, 0, 0, 0)
            self.user.keybd_event(code, 0, 2, 0)
            return
        screenshots = Path.home() / 'Pictures' / 'Screenshots'
        commands = {
            'taskmgr': ['taskmgr.exe'], 'sndvol': ['sndvol.exe'],
            'snip': ['explorer.exe', 'ms-screenclip:'],
            'screenshots': ['explorer.exe', str(screenshots)],
            'audio_settings': ['explorer.exe', 'ms-settings:sound'],
            'gamebar_settings': ['explorer.exe', 'ms-settings:gaming-gamebar'],
            'magpie_info': ['explorer.exe', 'https://github.com/Blinue/Magpie'],
            'discord_open': ['explorer.exe', 'discord://'],
            'launcher': [sys.executable] if getattr(sys, 'frozen', False)
                        else [sys.executable, str(Path(__file__).with_name('main.py'))],
        }
        if action not in commands:
            raise ValueError('Comando non supportato')
        if action == 'screenshots':
            screenshots.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(commands[action], close_fds=True,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
