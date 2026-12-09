"""Data-only IPC for the independent Game Bar widget; no HUD rendering or input."""
import json
import os
from pathlib import Path
import time

PACKAGE_FAMILY = 'Feyora.GameBarWidget_jxwbefn79z6j2'


def read_shared_text(path):
    """Permit atomic replacement while reading the old heartbeat on Windows."""
    if os.name != 'nt':
        return path.read_text(encoding='utf-8-sig')
    import ctypes
    from ctypes import wintypes
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    handle = kernel.CreateFileW(str(path), 0x80000000, 7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    with os.fdopen(descriptor, 'r', encoding='utf-8-sig') as stream:
        return stream.read()


class GameBarBridge:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else Path(os.environ.get('LOCALAPPDATA', '')) / 'Packages' / PACKAGE_FAMILY / 'LocalState' / 'FeyoraWidget'
        self.active = False
        self.category = 'home'
        self.session = None
        self.last_sequence = -1
        self.next_poll = 0
        self.frame_key = None
        self.close_sequence = 0
        self.alive_at = 0
        self.dismissed = False

    def poll(self):
        if time.monotonic() < self.next_poll:
            return []
        self.next_poll = time.monotonic() + (.05 if self.active else .5)
        self.dismissed = False
        try:
            heartbeat = self.folder / 'heartbeat.json'
            self.active = time.time() - heartbeat.stat().st_mtime < 3
            if not self.active:
                return []
            state = json.loads(read_shared_text(heartbeat))
            if not isinstance(state, dict):
                raise ValueError('Invalid heartbeat')
            self.active = state.get('visible') is True
            session = state.get('session')
            category = state.get('category')
            if category in ('home', 'scaling', 'performance', 'audio', 'discord', 'captures', 'system'):
                self.category = category
            self.dismissed = (session == self.session and state.get('visible') is False
                              and state.get('close') == self.close_sequence and self.close_sequence > 0)
            if not self.active or not isinstance(session, str) or len(session) > 64:
                self.active = False
                return []
            if self.session != session:
                self.session, self.last_sequence, self.frame_key = session, -1, None
                acknowledged = state.get('close', 0)
                self.close_sequence = acknowledged if type(acknowledged) is int and acknowledged >= 0 else 0
            commands = []
            for path in sorted(self.folder.glob('command-*.json'))[:64]:
                try:
                    command = json.loads(path.read_text(encoding='utf-8-sig'))
                    if not isinstance(command, dict):
                        path.unlink()
                        continue
                    sequence = command.get('sequence')
                    if (command.get('session') == session and type(sequence) is int
                            and sequence > self.last_sequence and time.time() - path.stat().st_mtime < 3):
                        self.last_sequence = sequence
                        commands.append(command)
                    path.unlink()
                except (OSError, ValueError):
                    continue
            return commands
        except (OSError, ValueError):
            self.active = False
            self.dismissed = False
            return []

    def publish(self, model):
        if time.monotonic() >= self.alive_at:
            (self.folder / 'host-alive.txt').write_text(self.session, encoding='utf-8')
            self.alive_at = time.monotonic() + 1
        payload = dict(model, session=self.session, close=self.close_sequence, protocol=2)
        content = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        if content == self.frame_key:
            return
        temporary = self.folder / 'state.tmp'
        temporary.write_text(content, encoding='utf-8')
        temporary.replace(self.folder / 'state.json')
        self.frame_key = content
