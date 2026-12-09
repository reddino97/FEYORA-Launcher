"""Bounded, lazy background work for the native HUD; no UI-thread I/O."""
from collections import OrderedDict
import logging
import threading


class HudWorker:
    def __init__(self, name, capacity=8):
        self.name = name
        self.capacity = capacity
        self._condition = threading.Condition()
        self._pending = OrderedDict()
        self._running = None
        self._closed = False
        self._thread = None

    def submit(self, key, callback, replace=False):
        with self._condition:
            if self._closed:
                return False
            if not replace and (key == self._running or key in self._pending):
                return False
            if key not in self._pending and len(self._pending) >= self.capacity:
                return False
            self._pending[key] = callback
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
                self._thread.start()
            self._condition.notify()
            return True

    def _run(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._pending or self._closed)
                if not self._pending:
                    return
                key, callback = self._pending.popitem(last=False)
                self._running = key
            try:
                callback()
            except Exception:
                logging.exception("HUD background task failed: %s", key)
            finally:
                with self._condition:
                    self._running = None

    def close(self, drain=False, timeout=0.5):
        with self._condition:
            self._closed = True
            if not drain:
                self._pending.clear()
            self._condition.notify_all()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout)
