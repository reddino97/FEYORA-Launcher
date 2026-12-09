"""Bounded, process-local progress snapshots for launcher downloads."""
from contextvars import ContextVar
from threading import Lock
from time import monotonic

current = ContextVar("feyora_download", default=None)
_lock = Lock()
_jobs = {}


def begin(key):
    with _lock:
        now = monotonic()
        for stale in list(_jobs):
            if now - _jobs[stale]["updated"] > 3600:
                del _jobs[stale]
        if key in _jobs or len(_jobs) >= 128:
            return False
        _jobs[key] = dict(phase="preparing", received=0, total=0, updated=now)
    return True


def report(phase, received=0, total=0):
    key = current.get()
    if key is None:
        return
    with _lock:
        if key in _jobs:
            _jobs[key].update(phase=phase, received=max(0, int(received)),
                              total=max(0, int(total or 0)), updated=monotonic())


def snapshot(key):
    with _lock:
        item = _jobs.get(key)
        return {k: v for k, v in item.items() if k != "updated"} if item else None
