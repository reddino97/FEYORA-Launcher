"""Exercise the real Win32 message pump with hidden windows and a fake slow provider."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


@unittest.skipUnless(os.name == "nt", "Windows HUD host")
class HostTests(unittest.TestCase):
    def test_slow_provider_does_not_block_windows_messages(self):
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        user.FindWindowExW.restype = wintypes.HWND
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                           wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
                                           ctypes.POINTER(ctypes.c_size_t)]
        user.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        with tempfile.TemporaryDirectory() as temporary:
            signal = Path(temporary) / "started"
            env = dict(os.environ, FEYORA_HUD_MODE="xbox", FEYORA_PARENT_PID=str(os.getpid()),
                       FEYORA_API_BASE_URL="", FEYORA_API_TOKEN="", HUD_TEST_SIGNAL=str(signal))
            code = """
import os, time
from pathlib import Path
from magpie_provider import MagpieProvider
Path(os.environ['HUD_TEST_SIGNAL'] + '.pid').write_text(str(os.getpid()))
def slow(self, target=None):
    Path(os.environ['HUD_TEST_SIGNAL']).write_text('started')
    time.sleep(2)
MagpieProvider.toggle_scaling = slow
from hud_host import run
raise SystemExit(run())
"""
            process = subprocess.Popen([sys.executable, "-c", code], env=env,
                                       cwd=Path(__file__).resolve().parents[1],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            hwnd = None
            try:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline and process.poll() is None:
                    pid_file = Path(str(signal) + ".pid")
                    actual_pid = int(pid_file.read_text()) if pid_file.exists() and pid_file.stat().st_size else process.pid
                    candidate = None
                    while True:
                        candidate = user.FindWindowExW(None, candidate, "FEYORA_HUD_WINDOW", "FEYORA HUD")
                        if not candidate:
                            break
                        pid = wintypes.DWORD()
                        user.GetWindowThreadProcessId(candidate, ctypes.byref(pid))
                        if pid.value == actual_pid:
                            hwnd = candidate
                            break
                    if hwnd:
                        break
                    time.sleep(0.02)
                if hwnd is None:
                    process.terminate()
                    _, errors = process.communicate(timeout=3)
                    self.fail("Hidden host failed to initialize: " + errors.decode(errors="replace")[-4000:])
                from gamebar_widget_actions import GAMEBAR_WIDGET_ACTION_IDS
                user.PostMessageW(hwnd, 0x8000 + 20, GAMEBAR_WIDGET_ACTION_IDS['magpie_toggle'], 0)
                deadline = time.monotonic() + 2
                while not signal.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(signal.exists(), "Provider task did not start")
                result = ctypes.c_size_t()
                start = time.perf_counter()
                self.assertTrue(user.SendMessageTimeoutW(hwnd, 0, 0, 0, 2, 200, ctypes.byref(result)),
                                "UI message pump blocked by provider work")
                print(f"\nHUD response during slow provider: {(time.perf_counter()-start)*1000:.2f} ms")
                user.PostMessageW(hwnd, 0x0010, 0, 0)
                _, errors = process.communicate(timeout=3)
                self.assertEqual(process.returncode, 0, errors.decode(errors="replace"))
                self.assertNotIn(b"Traceback", errors)
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.communicate(timeout=3)


if __name__ == "__main__":
    unittest.main()
