"""Small Win32 FEYORA overlay host. No browser, polling only while resident."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import os
import subprocess
import sys
import time
from queue import SimpleQueue
from hud_runtime import HudWorker


TITLE = "FEYORA_HUD_WINDOW"
HOTKEY_ID = 1
HOTKEY_MOD = 0x0002 | 0x0001 | 0x4000  # Ctrl + Alt, MOD_NOREPEAT
HOTKEYS = {"ctrl_alt_f10": 0x79, "ctrl_alt_f9": 0x78, "ctrl_alt_f8": 0x77}
WM_HOTKEY = 0x0312
WM_TIMER = 0x0113
WM_KEYDOWN = 0x0100
WM_PAINT = 0x000F
WM_ERASEBKGND = 0x0014
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
VK_ESCAPE = 0x1B
VK_RETURN = 0x0D
VK_A = 0x41
VK_B = 0x42
VK_LEFT, VK_RIGHT, VK_UP, VK_DOWN = 0x25, 0x27, 0x26, 0x28
XINPUT_COMBOS = {
    # XInput: START=0x0010 and BACK/SELECT=0x0020.
    "start_select": 0x0010 | 0x0020,
    "lb_rb_view_menu": 0x0200 | 0x0100 | 0x0020 | 0x0010,
    "lb_rb_l3_r3": 0x0200 | 0x0100 | 0x0040 | 0x0080,
}
WM_HUD_GUIDE = 0x8000 + 17
WM_MAGPIE_INSTALL_DONE = 0x8000 + 18
WM_DISCORD_DONE = 0x8000 + 19
WM_HUD_ACTION = 0x8000 + 20
WM_ACTION_DONE = 0x8000 + 21
WM_MAGPIE_STATUS = 0x8000 + 22
WM_PERFORMANCE_DONE = 0x8000 + 23
WM_GAMEBAR_WIDGET_ACTION = 0x8000 + 24


def _publish_visibility(visible):
    """Tell the launcher to pause its own browser gamepad navigation while HUD is open."""
    base_url = os.environ.get("FEYORA_API_BASE_URL", "").rstrip("/")
    token = os.environ.get("FEYORA_API_TOKEN", "")
    if not base_url or not token:
        return
    import json
    import urllib.request
    request = urllib.request.Request(
        base_url + "/api/hud/visibility",
        data=json.dumps({"visible": bool(visible)}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Cookie": f"feyora_session={token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=0.25):
            pass
    except Exception:
        pass


def run():
    if os.name != "nt":
        return 2
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.MsgWaitForMultipleObjectsEx.argtypes = [wintypes.DWORD, ctypes.c_void_p,
                                                  wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
    user32.MsgWaitForMultipleObjectsEx.restype = wintypes.DWORD
    # This host owns a separate process, so opt into physical-pixel rendering before
    # creating either window. It prevents Windows bitmap-stretching the HUD on DPI>96.
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except (AttributeError, OSError):
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
        wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetForegroundWindow.argtypes = []
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    user32.MessageBoxW.restype = ctypes.c_int
    user32.PostMessageW.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    shortcut = HOTKEYS.get(os.environ.get("FEYORA_HUD_SHORTCUT", "ctrl_alt_f10"), HOTKEYS["ctrl_alt_f10"])
    controller_setting = os.environ.get("FEYORA_HUD_CONTROLLER", "start_select")
    if controller_setting == "guide":
        controller_setting = "start_select"  # compatibility with older launchers/settings
    hud_mode = os.environ.get("FEYORA_HUD_MODE", "native")
    # Use an ordinary XInput chord; Guide belongs to Xbox/Game Bar in Xbox mode.
    input_enabled = True
    keyboard_hotkey_enabled = True
    fallback_combo = os.environ.get("FEYORA_HUD_CONTROLLER_FALLBACK", "lb_rb_view_menu")
    combo = XINPUT_COMBOS.get(controller_setting, XINPUT_COMBOS.get(fallback_combo, XINPUT_COMBOS["lb_rb_view_menu"]))
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    user32.keybd_event.restype = None
    user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF,
                                                  wintypes.BYTE, wintypes.DWORD]
    user32.SetTimer.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.LPVOID]
    user32.KillTimer.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
    user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.BeginPaint.restype = wintypes.HDC
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.EndPaint.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
    gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
    gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
    gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.TextOutW.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.LPCWSTR, ctypes.c_int]
    gdi32.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
    gdi32.CreateFontW.restype = wintypes.HFONT
    gdi32.RoundRect.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.COLORREF]
    gdi32.CreatePen.restype = wintypes.HPEN
    gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
    gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    try:
        xinput = ctypes.WinDLL("xinput1_4")
    except OSError:
        try:
            xinput = ctypes.WinDLL("xinput1_3")
        except OSError:
            xinput = None

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class MSG(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT),
                    ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
                    ("time", wintypes.DWORD), ("pt", POINT), ("lPrivate", wintypes.DWORD)]

    user32.PeekMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t

    class WNDCLASS(ctypes.Structure):
        pass

    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)
    WNDCLASS._fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                         ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                         ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                         ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                         ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    class XINPUT_GAMEPAD(ctypes.Structure):
        _fields_ = [("wButtons", wintypes.WORD), ("bLeftTrigger", ctypes.c_ubyte),
                    ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short),
                    ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                    ("sThumbRY", ctypes.c_short)]

    class XINPUT_STATE(ctypes.Structure):
        _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", XINPUT_GAMEPAD)]

    from hud_input import select_controller, request_overlay
    controller_slot = None

    def read_controller(slot):
        state = XINPUT_STATE()
        return state if xinput and xinput.XInputGetState(slot, ctypes.byref(state)) == 0 else None

    if xinput:
        xinput.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
        xinput.XInputGetState.restype = wintypes.DWORD

    WS_POPUP = 0x80000000
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOPMOST = 0x00000008
    SW_HIDE, SW_SHOW = 0, 5
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    LWA_ALPHA = 0x2
    HWND_TOPMOST = ctypes.c_void_p(-1)
    from hud_renderer import HudRenderer
    renderer = HudRenderer()

    dim_hwnd = None
    panel_hwnd = None
    visible = False
    guide_pressed = False
    guide_chord_sent = False
    guide_release_pending = False
    guide_release_time = 0.0
    previous_foreground = None
    x, y, width, height = 0, 0, 900, 390
    animation_step = 0
    animation_started = time.monotonic()
    animation_from = 0.0
    closing = False
    after_close = None
    work = HudWorker("FeyoraHudActions")
    visibility_work = HudWorker("FeyoraHudVisibility", capacity=1)
    action_results = SimpleQueue()
    from performance_monitor import PerformanceMonitor
    performance = PerformanceMonitor()
    performance_status = ""
    performance_install_running = False
    performance_next_redraw = 0.0
    performance_target_next_check = 0.0
    osd_hwnd = None
    osd_visible = False

    def publish_visibility(value):
        visibility_work.submit("visibility", lambda: _publish_visibility(value), replace=True)

    def invoke_gamebar_shortcut():
        # Game Bar keeps its documented keyboard entry point even when its
        # controller-Guide binding is disabled for FEYORA.
        keybd_event = user32.keybd_event
        keybd_event(0x5B, 0, 0, 0)  # left Windows key
        keybd_event(ord("G"), 0, 0, 0)
        keybd_event(ord("G"), 0, 0x0002, 0)
        keybd_event(0x5B, 0, 0x0002, 0)

    def submit_action(callback):
        def execute():
            try:
                callback()
            except Exception as exc:
                logging.exception("HUD action failed")
                action_results.put(str(exc))
                user32.PostMessageW(panel_hwnd, WM_ACTION_DONE, 0, 0)
        work.submit("action", execute)
    guide_input = None
    from magpie_provider import MagpieProvider
    magpie = MagpieProvider()
    magpie_install_status = ""
    magpie_install_result = None
    magpie_install_running = False
    magpie_status = "Verifica Magpie..."
    magpie_next_poll = 0.0

    def refresh_magpie_status():
        nonlocal magpie_status
        result = magpie.status()
        actions_changed = sync_magpie_actions()
        if result != magpie_status or actions_changed:
            magpie_status = result
            user32.PostMessageW(panel_hwnd, WM_MAGPIE_STATUS, 0, 0)
    from gamebar_widget_actions import GAMEBAR_WIDGET_ACTIONS, GAMEBAR_WIDGET_MAGPIE_MODE_BASE
    categories = ["HOME", "SCALING", "PRESTAZIONI", "AUDIO", "DISCORD", "ACQUISIZIONI", "SISTEMA"]
    selected_category = 0
    selected_action = 0
    last_controller_buttons = 0
    actions = [
        [("Riprendi il gioco", "close"), ("Apri Feyora Launcher", "launcher"),
         ("Finestre aperte", "window_switcher")],
        [("Avvia / ferma scaling Magpie", "magpie_toggle")],
        [("Apri Gestione attivita", "taskmgr")],
        [("Volume su", "volume_up"), ("Volume giu", "volume_down"),
         ("Attiva/disattiva muto", "volume_mute"), ("Apri Mixer volume", "sndvol"),
         ("Impostazioni audio", "audio_settings"), ("Spotify: precedente", "spotify_prev"),
         ("Spotify: play / pausa", "spotify_toggle"), ("Spotify: successivo", "spotify_next")],
        [("Collega Discord", "discord_connect"), ("Aggiorna amici", "discord_refresh"),
         ("Apri Discord", "discord_open")],
        [("Cattura schermo", "snip"), ("Apri cartella Screenshot", "screenshots")],
        [("Impostazioni Game Bar", "gamebar_settings"), ("Apri Feyora Launcher", "launcher")],
    ]
    def sync_performance_actions():
        items = [("Mostra OSD" if not osd_visible else "Nascondi OSD", "performance_osd"),
                 ("Apri Gestione attivita", "taskmgr")]
        if not PerformanceMonitor.presentmon_path():
            items.insert(0, ("Installa PresentMon", "presentmon_install"))
        actions[2] = items

    sync_performance_actions()
    media_api_url = os.environ.get("FEYORA_MEDIA_API_URL", "")
    media_token = os.environ.get("FEYORA_MEDIA_TOKEN", "")
    api_base_url = os.environ.get("FEYORA_API_BASE_URL", "")
    api_token = os.environ.get("FEYORA_API_TOKEN", "")
    discord_data = {"available": False, "connected": False, "status": "unavailable",
                    "error": "Avvia Feyora Launcher per usare Discord Social."}
    discord_request_running = False
    discord_next_poll = 0.0
    discord_connect_pending = False
    discord_queued_request = None

    magpie_modes = []
    magpie_current_mode = 0
    open_windows = []
    window_page = 0
    home_actions = list(actions[0])

    def list_open_windows():
        windows = []
        current_pid = os.getpid()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or hwnd in (panel_hwnd, dim_hwnd):
                return True
            owner_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
            if owner_pid.value == current_pid:
                return True
            title = ctypes.create_unicode_buffer(512)
            if user32.GetWindowTextW(hwnd, title, len(title)) <= 0:
                return True
            if title.value.strip() and title.value != TITLE:
                windows.append((hwnd, title.value.strip()))
            return True

        user32.EnumWindows(visit, 0)
        return windows

    def show_window_page(page=0):
        nonlocal open_windows, window_page, selected_action
        open_windows = list_open_windows()
        page_size = 4
        pages = max(1, (len(open_windows) + page_size - 1) // page_size)
        window_page = min(max(0, page), pages - 1)
        start = window_page * page_size
        visible = open_windows[start:start + page_size]
        page_actions = [("← Home", "window_switcher_back")]
        page_actions.extend((title, f"switch_window:{start + index}")
                            for index, (_, title) in enumerate(visible))
        if window_page + 1 < pages:
            page_actions.append((f"Altre finestre ({window_page + 2}/{pages})", "window_page_next"))
        elif not visible:
            page_actions.append(("Nessuna finestra disponibile", "window_noop"))
        actions[0] = page_actions
        selected_action = 0
        redraw()

    def leave_window_page():
        nonlocal selected_action
        if selected_category == 0 and actions[0] and actions[0][0][1] == "window_switcher_back":
            actions[0] = home_actions
            selected_action = 2
            redraw()
            return True
        return False

    def sync_magpie_actions():
        nonlocal selected_action, magpie_modes, magpie_current_mode
        previous = actions[1]
        previous_key = previous[selected_action][1] if selected_action < len(previous) else None
        try:
            magpie_modes, magpie_current_mode = magpie.scaling_modes()
        except Exception:
            magpie_modes, magpie_current_mode = [], 0
        updated = [("Avvia / ferma scaling Magpie", "magpie_toggle")]
        updated.extend((f"{name}  · attivo" if index == magpie_current_mode else name,
                        f"magpie_mode:{index}")
                       for index, name in enumerate(magpie_modes))
        if not magpie.find_executable():
            updated.append(("Installa Magpie", "magpie_install"))
        updated.append(("Progetto Magpie", "magpie_info"))
        changed = previous != updated
        if changed:
            actions[1] = updated
            if previous_key:
                selected_action = next((i for i, item in enumerate(updated)
                                        if item[1] == previous_key),
                                       min(selected_action, len(updated) - 1))
            else:
                selected_action = min(selected_action, len(updated) - 1)
        return changed

    sync_magpie_actions()

    def paint_hud(hwnd):
        ps = ctypes.create_string_buffer(72)
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        try:
            if hwnd == osd_hwnd:
                bounds = wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(bounds))
                renderer.paint_performance_osd(hdc, bounds.right, bounds.bottom,
                                               performance.snapshot())
            elif hwnd == dim_hwnd:
                # This window only dims the game; never paint controls into it.
                bounds = wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(bounds))
                brush = gdi32.CreateSolidBrush(0)
                user32.FillRect(hdc, ctypes.byref(bounds), brush)
                gdi32.DeleteObject(brush)
            else:
                if visible:
                    status = (magpie_install_status or magpie_status) if selected_category == 1 else ""
                    renderer.paint(hdc, width, height, selected_category, selected_action,
                                   actions[selected_category], status,
                                   discord_data if selected_category == 4 else None,
                                   performance.snapshot() if selected_category == 2 else None,
                                   performance_status if selected_category == 2 else "")
        except Exception:
            logging.exception("HUD paint failed")
        finally:
            user32.EndPaint(hwnd, ctypes.byref(ps))
        return 0

    @WNDPROC
    def wndproc(hwnd, msg, wparam, lparam):
        nonlocal selected_category, selected_action
        nonlocal visible, animation_step, previous_foreground, magpie_install_running
        nonlocal discord_connect_pending, closing, after_close, discord_queued_request
        nonlocal performance_install_running, performance_status
        nonlocal guide_pressed, guide_chord_sent, guide_release_pending, guide_release_time
        if msg == WM_PAINT:
            return paint_hud(hwnd)
        if msg == WM_ERASEBKGND and hwnd in (panel_hwnd, osd_hwnd):
            return 1
        if msg == WM_MAGPIE_STATUS:
            if selected_category == 1:
                redraw()
            return 0
        if msg == WM_PERFORMANCE_DONE:
            performance_install_running = False
            sync_performance_actions()
            redraw()
            if performance_status.startswith("Errore:"):
                user32.MessageBoxW(None, performance_status, "FEYORA - PresentMon", 0x30)
            return 0
        if msg == WM_ACTION_DONE:
            while not action_results.empty():
                user32.MessageBoxW(None, action_results.get(), "FEYORA HUD", 0x30)
            return 0
        if msg == WM_HOTKEY:
            request_toggle()
            return 0
        if msg == WM_HUD_GUIDE:
            if wparam:
                guide_release_pending = False
                guide_pressed = True
                guide_chord_sent = False
                if hud_mode != "xbox":
                    guide_chord_sent = True
                    toggle()
            else:
                guide_pressed = False
                if hud_mode == "xbox" and not guide_chord_sent:
                    # Briefly wait for the XInput D-pad sample so a quick
                    # Guide+Up tap is not mistaken for Guide alone.
                    guide_release_pending = True
                    guide_release_time = time.monotonic()
                else:
                    guide_release_pending = False
                    guide_chord_sent = False
            return 0
        if msg == WM_HUD_ACTION:
            widget_action = GAMEBAR_WIDGET_ACTIONS.get(int(wparam))
            if int(wparam) >= GAMEBAR_WIDGET_MAGPIE_MODE_BASE:
                widget_action = f"magpie_mode:{int(wparam) - GAMEBAR_WIDGET_MAGPIE_MODE_BASE}"
            if widget_action:
                activate_widget_action(widget_action)
            return 0
        if msg == WM_MAGPIE_INSTALL_DONE:
            magpie_install_running = False
            sync_magpie_actions()
            redraw()
            if magpie_install_result and "error" in magpie_install_result:
                user32.MessageBoxW(None, magpie_install_result["error"], "FEYORA - Magpie", 0x30)
            return 0
        if msg == WM_DISCORD_DONE:
            redraw()
            if discord_queued_request:
                queued, discord_queued_request = discord_queued_request, None
                request_discord(*queued)
                return 0
            if discord_connect_pending:
                discord_connect_pending = False
                if not discord_data.get("available"):
                    user32.MessageBoxW(None,
                        discord_data.get("error") or "Discord Social non è disponibile in questa build.",
                        "FEYORA - Discord", 0x30)
            return 0
        if msg == WM_KEYDOWN and visible and not closing:
            if wparam in (VK_ESCAPE, VK_B):
                if not leave_window_page():
                    hide()
            elif wparam == VK_LEFT:
                move_action_horizontal(-1)
            elif wparam == VK_RIGHT:
                move_action_horizontal(1)
            elif wparam == VK_UP:
                move_action_vertical(-1)
            elif wparam == VK_DOWN:
                move_action_vertical(1)
            elif wparam in (VK_RETURN, VK_A):
                activate_action()
            return 0
        if msg == WM_TIMER and wparam == 42 and visible:
            elapsed = (time.monotonic() - animation_started) * 50
            animation_step = max(0, animation_from - elapsed) if closing else min(animation_from + elapsed, 10)
            progress = animation_step / 10
            current_y = y + int((height + 16) * (1 - progress) ** 3)
            user32.SetWindowPos(panel_hwnd, HWND_TOPMOST, x, current_y, width, height,
                                SWP_NOACTIVATE | SWP_SHOWWINDOW)
            user32.SetLayeredWindowAttributes(panel_hwnd, 0, round(255 * progress), LWA_ALPHA)
            user32.SetLayeredWindowAttributes(dim_hwnd, 0, round(105 * progress), LWA_ALPHA)
            if closing and animation_step <= 0:
                user32.KillTimer(hwnd, 42)
                visible = False
                closing = False
                user32.ShowWindow(panel_hwnd, SW_HIDE)
                user32.ShowWindow(dim_hwnd, SW_HIDE)
                renderer.release_frame()
                if (previous_foreground and user32.IsWindow(previous_foreground)
                        and user32.GetForegroundWindow() in (panel_hwnd, dim_hwnd, None)):
                    user32.SetForegroundWindow(previous_foreground)
                publish_visibility(False)
                callback, after_close = after_close, None
                if callback:
                    callback()
            elif not closing and animation_step >= 10:
                user32.KillTimer(hwnd, 42)
            return 0
        if msg == WM_CLOSE:
            logging.info("HUD ricevuto WM_CLOSE: arresto richiesto")
            publish_visibility(False)
            performance.stop()
            if osd_hwnd and user32.IsWindow(osd_hwnd):
                user32.ShowWindow(osd_hwnd, SW_HIDE)
            if panel_hwnd and user32.IsWindow(panel_hwnd):
                user32.DestroyWindow(panel_hwnd)
            if dim_hwnd and user32.IsWindow(dim_hwnd):
                user32.DestroyWindow(dim_hwnd)
            user32.PostQuitMessage(0)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def hide(after=None):
        nonlocal closing, animation_started, animation_from, after_close
        if not visible:
            if after:
                after()
            return
        if closing:
            return
        after_close = after
        if selected_category == 2 and not osd_visible:
            performance.stop()
        closing = True
        animation_from = animation_step
        animation_started = time.monotonic()
        user32.SetTimer(panel_hwnd, 42, 16, None)

    def redraw():
        if visible and not closing:
            user32.InvalidateRect(panel_hwnd, None, False)

    def performance_target_pid():
        # While the Control Center is open, sample its previously focused app;
        # while it is closed, follow the current foreground game for the OSD.
        hwnd = previous_foreground if visible else user32.GetForegroundWindow()
        if not hwnd or hwnd in (panel_hwnd, dim_hwnd, osd_hwnd):
            return None
        owner_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
        pid = owner_pid.value
        parent_pid = os.environ.get("FEYORA_PARENT_PID", "")
        ignored_pids = {os.getpid()}
        if parent_pid.isdigit():
            ignored_pids.add(int(parent_pid))
        if not pid or pid in ignored_pids:
            return None
        try:
            import psutil
            name = psutil.Process(pid).name().casefold()
            if name in {"explorer.exe", "gamebar.exe",
                        "gamebarpresencewriter.exe", "dwm.exe", "feyora.exe"}:
                return None
        except Exception:
            pass
        return pid

    def change_category(delta):
        nonlocal selected_category, selected_action, performance_next_redraw
        was_performance = selected_category == 2
        selected_category = (selected_category + delta) % len(categories)
        selected_action = 0
        if selected_category == 2:
            performance.start(performance_target_pid())
            performance_next_redraw = 0.0
        elif was_performance and not osd_visible:
            performance.stop()
        redraw()
        if selected_category == 4:
            request_discord("/api/discord/social/friends")

    def request_discord(path, method="GET"):
        nonlocal discord_request_running, discord_next_poll, discord_queued_request
        if not api_base_url or not api_token:
            return
        if discord_request_running:
            if method == "POST":
                discord_queued_request = (path, method)
            return
        import json
        import threading
        import urllib.request
        discord_request_running = True

        def fetch_discord():
            nonlocal discord_data, discord_request_running, discord_next_poll
            request = urllib.request.Request(
                api_base_url + path,
                data=b"{}" if method == "POST" else None,
                headers={"Cookie": f"feyora_session={api_token}"},
                method=method,
            )
            try:
                with urllib.request.urlopen(request, timeout=2.0) as response:
                    data = json.loads(response.read().decode("utf-8"))
                discord_data = data
                discord_next_poll = time.monotonic() + (1.0 if data.get("status") == "authorizing" else 5.0)
            except Exception as exc:
                discord_data = {"available": False, "connected": False, "status": "error",
                                "error": f"Discord non raggiungibile ({type(exc).__name__})."}
                discord_next_poll = time.monotonic() + 5.0
                logging.info("Discord HUD request failed: %s", type(exc).__name__)
            finally:
                discord_request_running = False
                user32.PostMessageW(panel_hwnd, WM_DISCORD_DONE, 0, 0)

        threading.Thread(target=fetch_discord, name="FeyoraDiscordHUD", daemon=True).start()

    def move_scaling_action(dx, dy):
        nonlocal selected_action
        scaling_actions = actions[1]
        mode_total = len(magpie_modes)

        def position(index):
            if index == 0:
                return (1.5, 0.0)
            if 1 <= index <= mode_total:
                mode_index = index - 1
                return (float(mode_index % 4), float(1 + mode_index // 4))
            support_indices = [i for i, (_, action) in enumerate(scaling_actions)
                               if action in ("magpie_install", "magpie_info")]
            return (4.0, float(1 + support_indices.index(index)))

        current = position(selected_action)
        candidates = []
        for index in range(len(scaling_actions)):
            if index == selected_action:
                continue
            x, y = position(index)
            delta_x, delta_y = x - current[0], y - current[1]
            primary = delta_x * dx + delta_y * dy
            if primary <= 0:
                continue
            secondary = abs(delta_y) if dx else abs(delta_x)
            candidates.append((primary + secondary * 1.6, index))
        if candidates:
            _, selected_action = min(candidates)
            redraw()

    def move_audio_action(dx, dy):
        nonlocal selected_action
        audio_actions = actions[3]

        # Match the visible layout: a two-column mixer grid on the left and
        # Spotify's previous/play/next controls in a horizontal row on the right.
        def position(index):
            if index < 5:
                return (float(index % 2), float(index // 2))
            return (2.2 + float(index - 5), 1.0)

        current_x, current_y = position(selected_action)
        candidates = []
        for index in range(len(audio_actions)):
            if index == selected_action:
                continue
            x, y = position(index)
            delta_x, delta_y = x - current_x, y - current_y
            primary = delta_x * dx + delta_y * dy
            if primary <= 0:
                continue
            secondary = abs(delta_y) if dx else abs(delta_x)
            candidates.append((primary + secondary * 1.6, index))
        if candidates:
            _, selected_action = min(candidates)
            redraw()

    def move_action_vertical(delta):
        nonlocal selected_action
        if selected_category == 1:
            move_scaling_action(0, delta)
            return
        if selected_category == 3:
            move_audio_action(0, delta)
            return
        count = len(actions[selected_category])
        columns = 1 if count == 1 else 2
        rows = (count + columns - 1) // columns
        row, col = divmod(selected_action, columns)
        row = min(rows - 1, max(0, row + delta))
        candidate = min(row * columns + col, count - 1)
        if candidate != selected_action:
            selected_action = candidate
            redraw()

    def move_action_horizontal(delta):
        nonlocal selected_action
        if selected_category == 1:
            move_scaling_action(delta, 0)
            return
        if selected_category == 3:
            move_audio_action(delta, 0)
            return
        count = len(actions[selected_category])
        columns = 1 if count == 1 else 2
        row, col = divmod(selected_action, columns)
        next_col = min(columns - 1, max(0, col + delta))
        candidate = row * columns + next_col
        if candidate < count and candidate != selected_action:
            selected_action = candidate
            redraw()

    def activate_action():
        nonlocal selected_category, selected_action
        nonlocal magpie_install_status, magpie_install_result, magpie_install_running
        nonlocal discord_connect_pending, performance_install_running, performance_status, osd_visible
        action = actions[selected_category][selected_action][1]
        if action == "window_switcher":
            show_window_page()
            return
        if action == "window_switcher_back":
            leave_window_page()
            return
        if action == "window_page_next":
            show_window_page(window_page + 1)
            return
        if action.startswith("switch_window:"):
            index = int(action.split(":", 1)[1])
            if index < len(open_windows):
                target = open_windows[index][0]

                def focus_window():
                    if user32.IsWindow(target):
                        if user32.IsIconic(target):
                            user32.ShowWindow(target, 9)  # SW_RESTORE
                        user32.SetForegroundWindow(target)

                hide(after=focus_window)
            return
        if action == "close":
            hide()
            return
        if action == "presentmon_install":
            if performance_install_running:
                return
            import threading
            performance_install_running = True
            performance_status = "Download PresentMon ufficiale in corso..."
            redraw()
            def install_presentmon():
                nonlocal performance_status
                try:
                    PerformanceMonitor.install_presentmon()
                    performance_status = "PresentMon pronto."
                    performance._restart_presentmon()
                except Exception as exc:
                    performance_status = "Errore: " + str(exc)
                user32.PostMessageW(panel_hwnd, WM_PERFORMANCE_DONE, 0, 0)
            threading.Thread(target=install_presentmon, name="PresentMonInstaller", daemon=True).start()
            return
        if action == "performance_osd":
            if osd_visible:
                osd_visible = False
                user32.ShowWindow(osd_hwnd, SW_HIDE)
                if selected_category != 2:
                    performance.stop()
            else:
                osd_visible = True
                performance.start(performance_target_pid())
                user32.SetWindowPos(osd_hwnd, HWND_TOPMOST, 18, 18, 390, 150,
                                    SWP_NOACTIVATE | SWP_SHOWWINDOW)
                user32.ShowWindow(osd_hwnd, 4)  # SW_SHOWNOACTIVATE
            sync_performance_actions()
            redraw()
            return
        if action.startswith("magpie_mode:"):
            target = previous_foreground
            mode_index = int(action.split(":", 1)[1])
            def apply_magpie_mode():
                nonlocal magpie_status, magpie_install_status
                magpie.set_scaling_mode(mode_index, target)
                magpie_install_status = ""
                magpie_status = magpie.status()
                sync_magpie_actions()
                user32.PostMessageW(panel_hwnd, WM_MAGPIE_STATUS, 0, 0)
            hide(after=lambda: submit_action(apply_magpie_mode))
            return
        if action in ("magpie_previous_mode", "magpie_next_mode"):
            if not magpie_modes:
                user32.MessageBoxW(None, "Magpie non è installato o non espone modelli selezionabili.",
                                  "FEYORA - Magpie", 0x30)
                return
            offset = -1 if action == "magpie_previous_mode" else 1
            target_index = (magpie_current_mode + offset) % len(magpie_modes)
            mode_action = f"magpie_mode:{target_index}"
            for category_index, category_actions in enumerate(actions):
                for action_index, (_, candidate) in enumerate(category_actions):
                    if candidate == mode_action:
                        selected_category, selected_action = category_index, action_index
                        activate_action()
                        return
            return
        if action in ("magpie_toggle", "magpie_open"):
            target = previous_foreground
            def control_magpie():
                if action == "magpie_toggle":
                    magpie.toggle_scaling(target)
                else:
                    magpie.open()
            hide(after=lambda: submit_action(control_magpie))
            return
        if action == "magpie_install":
            if magpie_install_running:
                return
            import threading
            magpie_install_running = True
            magpie_install_status = "Download e installazione Magpie in corso..."
            redraw()
            def install_magpie():
                nonlocal magpie_install_result, magpie_install_status
                last_progress = 0.0
                def report_progress(phase, received=0, total=0):
                    nonlocal magpie_install_status, last_progress
                    now = time.monotonic()
                    if phase == "downloading" and now - last_progress < 0.25:
                        return
                    last_progress = now
                    if phase == "downloading":
                        magpie_install_status = (f"Download Magpie: {min(100, int(received * 100 / total))}%"
                                                 if total else f"Download Magpie: {received / 1048576:.1f} MB")
                    else:
                        magpie_install_status = "Installazione Magpie..." if phase == "installing" else "Preparazione Magpie..."
                    user32.PostMessageW(panel_hwnd, WM_MAGPIE_STATUS, 0, 0)
                try:
                    result = MagpieProvider.install_or_update(progress=report_progress)
                    magpie_install_result = {"result": result}
                    magpie_install_status = f"Magpie {result['version']} pronto in Feyora."
                except Exception as exc:
                    magpie_install_result = {"error": str(exc)}
                    magpie_install_status = "Installazione Magpie non riuscita."
                user32.PostMessageW(panel_hwnd, WM_MAGPIE_INSTALL_DONE, 0, 0)
            threading.Thread(target=install_magpie, name="MagpieInstaller", daemon=True).start()
            return
        if action in ("spotify_prev", "spotify_toggle", "spotify_next"):
            if not media_api_url or not media_token:
                user32.MessageBoxW(None, "Avvia Feyora Launcher per usare i controlli Spotify.",
                                  "FEYORA - Spotify", 0x30)
                return
            import json
            import threading
            import urllib.request
            media_command = {"spotify_prev": "prev", "spotify_toggle": "toggle",
                             "spotify_next": "next"}[action]
            def send_spotify_command():
                request = urllib.request.Request(
                    media_api_url,
                    data=json.dumps({"cmd": media_command}).encode("utf-8"),
                    headers={"Content-Type": "application/json",
                             "Cookie": f"feyora_session={media_token}"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(request, timeout=1.5) as response:
                        result = json.loads(response.read().decode("utf-8"))
                    if not result.get("ok"):
                        logging.info("Spotify non ha accettato il comando %s", media_command)
                except Exception:
                    logging.exception("Comando Spotify non riuscito: %s", media_command)
            work.submit(media_command, send_spotify_command)
            return
        if action in ("discord_connect", "discord_refresh"):
            if not api_base_url or not api_token:
                user32.MessageBoxW(None, "Avvia Feyora Launcher per usare Discord Social.",
                                  "FEYORA - Discord", 0x30)
                return
            endpoint = {
                "discord_connect": "/api/discord/social/connect",
                "discord_refresh": "/api/discord/social/friends",
            }[action]
            if action == "discord_connect":
                discord_connect_pending = True
                hide(after=lambda: request_discord(endpoint, "POST"))
            else:
                request_discord(endpoint, "GET")
            return
        commands = {
            "taskmgr": ["taskmgr.exe"],
            "sndvol": ["sndvol.exe"],
            "snip": ["explorer.exe", "ms-screenclip:"],
            "launcher": ["explorer.exe", os.path.dirname(os.path.abspath(sys.argv[0]))],
            "screenshots": ["explorer.exe", os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")],
            "audio_settings": ["explorer.exe", "ms-settings:sound"],
            "gamebar_settings": ["explorer.exe", "ms-settings:gaming-gamebar"],
            "magpie_info": ["explorer.exe", "https://github.com/Blinue/Magpie"],
            "discord_open": ["explorer.exe", "discord://"],
        }
        command = commands.get(action)
        if action == "launcher":
            if getattr(sys, "frozen", False):
                command = [sys.executable]
            else:
                command = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")]
        if action == "screenshots":
            folder = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")
            os.makedirs(folder, exist_ok=True)
            command = ["explorer.exe", folder]
        if action in ("volume_up", "volume_down", "volume_mute"):
            virtual_key = {"volume_up": 0xAF, "volume_down": 0xAE, "volume_mute": 0xAD}[action]
            user32.keybd_event(virtual_key, 0, 0, 0)
            user32.keybd_event(virtual_key, 0, 0x0002, 0)
            return
        if command:
            hide(after=lambda: submit_action(lambda: subprocess.Popen(
                command, close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))))

    def activate_widget_action(action_name):
        nonlocal selected_category, selected_action
        if action_name in ("scaling_models", "discord_social"):
            selected_category = 1 if action_name == "scaling_models" else 4
            selected_action = 0
            if not visible:
                toggle()
            if selected_category == 1:
                refresh_magpie_status()
            else:
                request_discord("/api/discord/social/friends")
            redraw()
            return
        if action_name == "window_switcher":
            selected_category = 0
            if not visible:
                toggle()
            show_window_page()
            return
        if action_name in ("magpie_previous_mode", "magpie_next_mode"):
            if not magpie_modes:
                user32.MessageBoxW(None, "Magpie non è installato o non espone modelli selezionabili.",
                                  "FEYORA - Magpie", 0x30)
                return
            offset = -1 if action_name == "magpie_previous_mode" else 1
            mode_action = f"magpie_mode:{(magpie_current_mode + offset) % len(magpie_modes)}"
            for action_index, (_, candidate) in enumerate(actions[1]):
                if candidate == mode_action:
                    selected_category, selected_action = 1, action_index
                    activate_action()
                    return
            return
        for category_index, category_actions in enumerate(actions):
            for action_index, (_, candidate) in enumerate(category_actions):
                if candidate == action_name:
                    selected_category, selected_action = category_index, action_index
                    activate_action()
                    return
        if action_name in ("magpie_install", "presentmon_install"):
            # These are conditional entries; keep widget installs idempotent and actionable.
            category_index = 1 if action_name == "magpie_install" else 2
            selected_category = category_index
            selected_action = 0
            if action_name == "magpie_install":
                if not any(item[1] == action_name for item in actions[1]):
                    user32.MessageBoxW(None, "Magpie risulta già installato.", "FEYORA - Magpie", 0x40)
                    return
            elif not any(item[1] == action_name for item in actions[2]):
                user32.MessageBoxW(None, "PresentMon risulta già installato.", "FEYORA - Performance", 0x40)
                return
            activate_action()

    def request_toggle():
        logging.info("HUD shortcut: mode=%s combo=%s slot=%s foreground=%s",
                     hud_mode, controller_setting, controller_slot, user32.GetForegroundWindow())
        def gamebar_toggle():
            if visible:
                hide(after=invoke_gamebar_shortcut)
            else:
                invoke_gamebar_shortcut()
        request_overlay(hud_mode, toggle, gamebar_toggle)

    def toggle():
        nonlocal visible, previous_foreground, animation_step, closing, last_controller_buttons
        nonlocal animation_started, animation_from, performance_next_redraw
        if visible:
            if closing:
                if after_close:
                    return
                closing = False
                animation_from = animation_step
                animation_started = time.monotonic()
                publish_visibility(True)
                user32.SetTimer(panel_hwnd, 42, 16, None)
            else:
                hide()
            return
        previous_foreground = user32.GetForegroundWindow()
        if xinput and input_enabled:
            initial_state = read_controller(controller_slot if controller_slot is not None else 0)
            if initial_state is not None:
                last_controller_buttons = initial_state.Gamepad.wButtons
                run.stick_horizontal_latched = abs(initial_state.Gamepad.sThumbLX) > 12000
                run.stick_vertical_latched = abs(initial_state.Gamepad.sThumbLY) > 12000
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        panel_w = min(1280, sw - 48)
        panel_h = min(round(panel_w * 420 / 1120), sh - 48)
        px, py = (sw - panel_w) // 2, sh - panel_h - 16
        user32.SetWindowPos(dim_hwnd, HWND_TOPMOST, 0, 0, sw, sh, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        user32.SetLayeredWindowAttributes(dim_hwnd, 0, 0, LWA_ALPHA)
        radius = max(16, round(28 * panel_w / 1120))
        region = gdi32.CreateRoundRectRgn(0, 0, panel_w + 1, panel_h + 1, radius, radius)
        if region and not user32.SetWindowRgn(panel_hwnd, region, False):
            gdi32.DeleteObject(region)
        user32.SetLayeredWindowAttributes(panel_hwnd, 0, 0, LWA_ALPHA)
        user32.SetWindowPos(panel_hwnd, HWND_TOPMOST, px, py + panel_h + 16, panel_w, panel_h,
                            SWP_SHOWWINDOW)
        visible = True
        closing = False
        publish_visibility(True)
        user32.SetForegroundWindow(panel_hwnd)
        user32.SetFocus(panel_hwnd)
        if user32.GetForegroundWindow() != panel_hwnd:
            logging.warning("HUD visibile ma non in primo piano: i giochi potrebbero continuare a ricevere input gamepad")
        nonlocal x, y, width, height
        x, y, width, height = px, py, panel_w, panel_h
        animation_step = 0
        animation_from = 0.0
        animation_started = time.monotonic()
        if selected_category == 2:
            performance.start(performance_target_pid())
            performance_next_redraw = 0.0
        user32.InvalidateRect(panel_hwnd, None, False)
        user32.SetTimer(panel_hwnd, 42, 16, None)

    hinst = kernel32.GetModuleHandleW(None)
    cls = WNDCLASS(0, wndproc, 0, 0, hinst, None, None, None, None, TITLE)
    if not user32.RegisterClassW(ctypes.byref(cls)):
        return 1
    dim_hwnd = user32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOPMOST,
                                     TITLE, "", WS_POPUP, 0, 0, 1, 1, None, None, hinst, None)
    osd_hwnd = user32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE |
                                     WS_EX_TOPMOST | 0x00000080,
                                     TITLE, "FEYORA Performance", WS_POPUP, 18, 18, 390, 150,
                                     None, None, hinst, None)
    panel_hwnd = user32.CreateWindowExW(WS_EX_TOPMOST | WS_EX_LAYERED, TITLE, "FEYORA HUD", WS_POPUP,
                                       0, 0, width, height, None, None, hinst, None)
    if not dim_hwnd or not panel_hwnd or not osd_hwnd:
        return 1
    user32.SetLayeredWindowAttributes(dim_hwnd, 0, 105, LWA_ALPHA)
    user32.SetLayeredWindowAttributes(osd_hwnd, 0, 238, LWA_ALPHA)
    osd_region = gdi32.CreateRoundRectRgn(0, 0, 391, 151, 18, 18)
    if osd_region and not user32.SetWindowRgn(osd_hwnd, osd_region, False):
        gdi32.DeleteObject(osd_region)
    if keyboard_hotkey_enabled and not user32.RegisterHotKey(dim_hwnd, HOTKEY_ID, HOTKEY_MOD, shortcut):
        keyboard_hotkey_enabled = False
        logging.warning("Scorciatoia tastiera HUD occupata/non registrabile; controller ancora attivo.")
    logging.info("HUD pronto: mode=%s combo=%s keyboard=%s xinput=%s",
                 hud_mode, controller_setting, keyboard_hotkey_enabled, bool(xinput))

    guide_active = False
    if input_enabled and controller_setting == "guide":
        try:
            from guide_input import GuideInput
            guide_input = GuideInput()
            guide_active = guide_input.start(
                lambda pressed: user32.PostMessageW(dim_hwnd, WM_HUD_GUIDE, int(bool(pressed)), 0))
        except Exception:
            guide_active = False
        logging.info("GameInput Guide subscription %s; fallback=%s",
                     "attiva" if guide_active else "non disponibile", fallback_combo)

    msg = MSG()
    last_controller = False
    parent_pid = os.environ.get("FEYORA_PARENT_PID", "")
    parent_handle = None
    if parent_pid.isdigit():
        parent_handle = kernel32.OpenProcess(0x00100000, False, int(parent_pid))  # SYNCHRONIZE
    request_discord("/api/discord/social/friends") if selected_category == 4 else None
    while True:
        if parent_handle and kernel32.WaitForSingleObject(parent_handle, 0) == 0:
            logging.info("HUD arresto: processo launcher padre %s terminato", parent_pid)
            publish_visibility(False)
            performance.stop()
            visibility_work.close(drain=True)
            work.close(timeout=0)
            kernel32.CloseHandle(parent_handle)
            renderer.close()
            if keyboard_hotkey_enabled:
                user32.UnregisterHotKey(dim_hwnd, HOTKEY_ID)
            if guide_input:
                guide_input.stop()
            return 0
        for _ in range(64):
            if not user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                break
            if msg.message == 0x0012:
                publish_visibility(False)
                performance.stop()
                visibility_work.close(drain=True)
                work.close(timeout=0)
                if parent_handle:
                    kernel32.CloseHandle(parent_handle)
                renderer.close()
                if keyboard_hotkey_enabled:
                    user32.UnregisterHotKey(dim_hwnd, HOTKEY_ID)
                if guide_input:
                    guide_input.stop()
                return 0
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        pressed = False
        if visible and not closing and selected_category == 1 and time.monotonic() >= magpie_next_poll:
            magpie_next_poll = time.monotonic() + 2.0
            work.submit("magpie_status", refresh_magpie_status)
        if visible and not closing and selected_category == 4 and time.monotonic() >= discord_next_poll:
            request_discord("/api/discord/social/friends")
        if (visible and not closing and selected_category == 2) or osd_visible:
            now = time.monotonic()
            if now >= performance_target_next_check:
                performance_target_next_check = now + 1.0
                performance.start(performance_target_pid())
            if now >= performance_next_redraw:
                performance_next_redraw = now + 0.5
                if visible and selected_category == 2:
                    redraw()
                if osd_visible:
                    user32.InvalidateRect(osd_hwnd, None, False)
        if xinput and input_enabled and (visible or not guide_active or hud_mode == "xbox"):
            previous_slot = controller_slot
            controller_slot, state = select_controller(read_controller, combo, controller_slot)
            connected = state is not None
            if previous_slot != controller_slot:
                logging.info("HUD controller slot: %s", controller_slot)
                last_controller_buttons = 0
                last_controller = False
            buttons = state.Gamepad.wButtons if connected else 0
            if (hud_mode == "xbox" and (guide_pressed or guide_release_pending) and not guide_chord_sent and
                    connected and buttons & 0x0001):  # D-pad Up while Guide is held
                guide_chord_sent = True
                guide_release_pending = False
                if visible:
                    hide(after=invoke_gamebar_shortcut)
                else:
                    invoke_gamebar_shortcut()
            pressed = bool(not guide_active and buttons & combo == combo)
            if visible and not closing and connected:
                edge = buttons & ~last_controller_buttons
                if edge & 0x0001:
                    move_action_vertical(-1)
                elif edge & 0x0002:
                    move_action_vertical(1)
                elif edge & 0x0004:
                    move_action_horizontal(-1)
                elif edge & 0x0008:
                    move_action_horizontal(1)
                elif edge & 0x0100:  # LB switches panels
                    change_category(-1)
                elif edge & 0x0200:  # RB switches panels
                    change_category(1)
                elif edge & 0x1000:
                    activate_action()
                elif edge & 0x2000:
                    if not leave_window_page():
                        hide()
                elif (state.Gamepad.sThumbLX < -12000 or state.Gamepad.sThumbLX > 12000):
                    direction = -1 if state.Gamepad.sThumbLX < -12000 else 1
                    if not getattr(run, "stick_horizontal_latched", False):
                        move_action_horizontal(direction)
                        run.stick_horizontal_latched = True
                elif (state.Gamepad.sThumbLY < -12000 or state.Gamepad.sThumbLY > 12000):
                    direction = -1 if state.Gamepad.sThumbLY > 12000 else 1
                    if not getattr(run, "stick_vertical_latched", False):
                        move_action_vertical(direction)
                        run.stick_vertical_latched = True
                else:
                    run.stick_horizontal_latched = False
                    run.stick_vertical_latched = False
            else:
                run.stick_horizontal_latched = False
                run.stick_vertical_latched = False
            last_controller_buttons = buttons
        if (hud_mode == "xbox" and guide_release_pending and not guide_chord_sent and
                time.monotonic() - guide_release_time >= 0.10):
            guide_release_pending = False
            guide_chord_sent = False
            # In Xbox mode the Guide button belongs to Game Bar. FEYORA's
            # native panel remains on its separate Start+Select binding.
        if pressed and not last_controller:
            request_toggle()
        last_controller = bool(pressed)
        # Wake immediately for Windows messages; only poll XInput when needed.
        timeout = 16 if visible else (25 if hud_mode == "xbox" else
                                     50 if input_enabled and not guide_active else 500)
        user32.MsgWaitForMultipleObjectsEx(0, None, timeout, 0x04FF, 0x0004)


if __name__ == "__main__":
    sys.exit(run())
