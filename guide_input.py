"""Optional wrapper for the small native GameInput system-button bridge."""
from __future__ import annotations

import ctypes
import os
import sys

import paths


class GuideInput:
    def __init__(self):
        self._dll = None
        self._callback_type = ctypes.WINFUNCTYPE(None, ctypes.c_int)
        self._callback = None
        if os.name != "nt":
            return
        candidates = [
            os.path.join(paths.RES_DIR, "guide_input_bridge.dll"),
            os.path.join(os.path.dirname(sys.executable), "guide_input_bridge.dll"),
            os.path.join(os.path.dirname(__file__), "build", "guide_input_bridge.dll"),
        ]
        for path in dict.fromkeys(candidates):
            if not os.path.isfile(path):
                continue
            try:
                dll = ctypes.CDLL(path)
                dll.feyora_guide_start.argtypes = [self._callback_type]
                dll.feyora_guide_start.restype = ctypes.c_int
                dll.feyora_guide_stop.argtypes = []
                dll.feyora_guide_stop.restype = None
                self._dll = dll
                break
            except (OSError, AttributeError):
                self._dll = None

    @property
    def available(self) -> bool:
        return self._dll is not None

    def start(self, callback) -> bool:
        if not self._dll:
            return False
        self._callback = self._callback_type(callback)
        if self._dll.feyora_guide_start(self._callback):
            return True
        self._callback = None
        return False

    def stop(self):
        if self._dll and self._callback is not None:
            self._dll.feyora_guide_stop()
        self._callback = None
