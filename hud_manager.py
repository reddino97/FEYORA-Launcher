"""Starts and stops the lightweight native HUD companion process."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import threading
import logging
from functools import wraps


def _serialized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self._lifecycle_lock:
            return method(self, *args, **kwargs)
    return call


class HudManager:
    def __init__(self, gamebar, keyboard_shortcut="ctrl_alt_f10", controller_combo="start_select",
                 media_api_url=None, session_token=None, api_base_url=None, mode="native"):
        self.gamebar = gamebar
        self.process = None
        self.keyboard_shortcut = keyboard_shortcut
        # Migrate the old Guide binding: Xbox/FSE reserves that system button.
        self.controller_combo = "start_select" if controller_combo == "guide" else controller_combo
        self.media_api_url = media_api_url
        self.session_token = session_token
        self.api_base_url = api_base_url
        self.mode = mode if mode in ("native", "xbox") else "native"
        self._lifecycle_lock = threading.RLock()
        self._desired_enabled = False
        self._watchdog_stop = threading.Event()
        self._watchdog_thread = None
        self._restart_delay = 2.0
        self._next_restart = 0.0

    @_serialized
    def configure(self, changes):
        old = (self.keyboard_shortcut, self.controller_combo)
        self.keyboard_shortcut = changes.get("hud_keyboard_shortcut", self.keyboard_shortcut)
        controller_combo = changes.get("hud_controller_combo", self.controller_combo)
        self.controller_combo = "start_select" if controller_combo == "guide" else controller_combo
        self.mode = changes.get("hud_mode", self.mode)
        if (self.process and self.process.poll() is None) or self._find_window():
            self.stop()
            try:
                self.start()
            except Exception:
                self.keyboard_shortcut, self.controller_combo = old
                self.start()
                raise

    @_serialized
    def set_enabled(self, enabled: bool, mode=None):
        requested_mode = mode if mode in ("native", "xbox") else self.mode
        mode_changed = requested_mode != self.mode
        if enabled and mode_changed and ((self.process and self.process.poll() is None) or self._find_window()):
            self.stop()
        if mode in ("native", "xbox"):
            self.mode = mode
        if enabled:
            if self.mode == "native":
                self.gamebar.disable()
            else:
                # Keep Guide assigned to Game Bar; FEYORA is invoked with
                # Start+Select, which does not compete with the shell.
                self.gamebar.restore()
            try:
                self.start()
                self._desired_enabled = True
                self._start_watchdog()
            except Exception:
                self._desired_enabled = False
                self._watchdog_stop.set()
                self.gamebar.restore()
                raise
        else:
            self._desired_enabled = False
            self._watchdog_stop.set()
            self._set_overlay_visible(False)
            self.gamebar.restore()
            try:
                self.stop()
            except Exception:
                if self.mode == "native":
                    self.gamebar.disable()
                else:
                    self.gamebar.restore()
                self.start()
                self._desired_enabled = True
                self._start_watchdog()
                raise

    def _start_watchdog(self):
        if self._watchdog_thread and self._watchdog_thread.is_alive() and not self._watchdog_stop.is_set():
            return
        stop = threading.Event()
        self._watchdog_stop = stop
        self._restart_delay = 2.0
        self._next_restart = 0.0

        def watch():
            while not stop.wait(2.0):
                with self._lifecycle_lock:
                    if stop.is_set() or not self._desired_enabled:
                        return
                    self._check_host()

        self._watchdog_thread = threading.Thread(target=watch, name="FeyoraHudWatchdog", daemon=True)
        self._watchdog_thread.start()

    @_serialized
    def _check_host(self):
        # Do not terminate an alive/suspended process or spawn duplicate hosts.
        if not self._desired_enabled:
            return
        if self.process is None and os.name == "nt" and self._find_window():
            return  # An existing host was adopted; do not create a duplicate.
        code = self.process.poll() if self.process is not None else "missing"
        if code is None:
            return
        now = time.monotonic()
        if now < self._next_restart:
            return
        logging.warning("HUD terminato (exit=%s, mode=%s): tentativo di riavvio", code, self.mode)
        self._next_restart = now + self._restart_delay
        self._restart_delay = min(60.0, self._restart_delay * 2)
        try:
            self.start()
        except Exception:
            logging.exception("Riavvio HUD fallito; prossimo tentativo con attesa progressiva")

    @_serialized
    def start(self):
        if os.name != "nt":
            raise RuntimeError("FEYORA HUD è disponibile solo su Windows.")
        if self.process and self.process.poll() is None:
            return
        if self._find_window():
            return
        self._set_overlay_visible(False)
        env = os.environ.copy()
        env["FEYORA_HUD_SHORTCUT"] = self.keyboard_shortcut
        env["FEYORA_HUD_CONTROLLER"] = self.controller_combo
        env["FEYORA_HUD_CONTROLLER_FALLBACK"] = "lb_rb_view_menu"
        env["FEYORA_HUD_MODE"] = self.mode
        env["FEYORA_PARENT_PID"] = str(os.getpid())
        if self.media_api_url and self.session_token:
            env["FEYORA_MEDIA_API_URL"] = self.media_api_url
            env["FEYORA_MEDIA_TOKEN"] = self.session_token
        if self.api_base_url and self.session_token:
            env["FEYORA_API_BASE_URL"] = self.api_base_url
            env["FEYORA_API_TOKEN"] = self.session_token
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command.append(os.path.abspath(__file__).replace("hud_manager.py", "main.py"))
        command.append("--feyora-hud-host")
        self.process = subprocess.Popen(command, env=env, close_fds=True,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        logging.info("HUD processo avviato: pid=%s parent=%s mode=%s combo=%s",
                     self.process.pid, os.getpid(), self.mode, self.controller_combo)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"Non è stato possibile avviare il processo HUD (codice {self.process.returncode}).")
            if self._find_window():
                return
            time.sleep(0.05)
        self.process.terminate()
        self.process.wait(timeout=2)
        self.process = None
        raise RuntimeError("Il processo HUD non ha creato la finestra nativa.")

    @_serialized
    def stop(self):
        logging.info("HUD arresto richiesto dal launcher (enabled=%s)", self._desired_enabled)
        self._set_overlay_visible(False)
        hwnd = self._find_window() if os.name == "nt" else None
        user32 = self._user32() if hwnd else None
        if hwnd:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        if self.process and self.process.poll() is None:
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=2)
        elif hwnd:
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and self._find_window():
                time.sleep(0.05)
            if self._find_window():
                raise RuntimeError("Il processo HUD non si è chiuso correttamente.")
        self.process = None

    def _set_overlay_visible(self, visible):
        """Publish HUD visibility so the launcher can suspend its own gamepad reader."""
        if not self.api_base_url or not self.session_token:
            return
        import json
        import urllib.request
        request = urllib.request.Request(
            self.api_base_url.rstrip("/") + "/api/hud/visibility",
            data=json.dumps({"visible": bool(visible)}).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Cookie": f"feyora_session={self.session_token}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=0.25):
                pass
        except Exception:
            pass

    @staticmethod
    def _user32():
        import ctypes
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        return user32

    @classmethod
    def _find_window(cls):
        return cls._user32().FindWindowW("FEYORA_HUD_WINDOW", None)
