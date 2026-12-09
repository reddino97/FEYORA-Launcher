"""Optional Discord Social SDK loader; proprietary SDK files stay outside the checkout."""

from __future__ import annotations

import atexit
import ctypes
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

import paths

APPLICATION_ID = 1577668412103196682
SDK_VERSION = "1.11.24259"
_LOCK = threading.RLock()
_BRIDGE: ctypes.CDLL | None = None
_SDK_DLL_DIRECTORY: Any = None
_LOAD_ERROR = ""
_STARTED = False


def _sdk_root() -> Path:
    configured = os.environ.get("DISCORD_SOCIAL_SDK_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    local_appdata = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    return (local_appdata / "FEYORA" / "dependencies" / "discord-social-sdk" /
            SDK_VERSION / "discord_social_sdk").resolve()


def _bridge_path() -> Path:
    if paths.FROZEN:
        return Path(sys.executable).resolve().parent / "discord_bridge.dll"
    return Path(paths.RES_DIR) / "build" / "discord_bridge.dll"


def _enabled() -> bool:
    setting = os.environ.get("FEYORA_DISCORD_SOCIAL_ENABLED")
    if setting in ("0", "1"):
        return setting == "1"
    if paths.FROZEN:
        return (Path(sys.executable).resolve().parent / "discord_social_enabled.flag").is_file()
    return (Path(paths.RES_DIR) / "build" / "discord_social_enabled.flag").is_file()


def _load() -> ctypes.CDLL | None:
    global _BRIDGE, _SDK_DLL_DIRECTORY, _LOAD_ERROR
    with _LOCK:
        if _BRIDGE is not None:
            return _BRIDGE
        if not _enabled():
            _LOAD_ERROR = "Integrazione Discord Social non abilitata in questa build"
            return None
        root = _sdk_root()
        bridge_path = _bridge_path()
        sdk_runtime = (bridge_path.parent / "discord_partner_sdk.dll" if paths.FROZEN else
                       root / "bin" / "release" / "discord_partner_sdk.dll")
        if not paths.FROZEN and not root.is_dir():
            _LOAD_ERROR = "Discord Social SDK non installato"
            return None
        if not bridge_path.is_file():
            _LOAD_ERROR = "Bridge Discord non incluso in questa build"
            return None
        if not sdk_runtime.is_file():
            _LOAD_ERROR = "Runtime discord_partner_sdk.dll mancante"
            return None
        try:
            if hasattr(os, "add_dll_directory"):
                _SDK_DLL_DIRECTORY = os.add_dll_directory(str(sdk_runtime.parent))
            bridge = ctypes.CDLL(str(bridge_path))
            bridge.FeyoraDiscordStart.argtypes = [ctypes.c_uint64]
            bridge.FeyoraDiscordStart.restype = ctypes.c_int
            bridge.FeyoraDiscordAuthorize.argtypes = [ctypes.c_uint64]
            bridge.FeyoraDiscordAuthorize.restype = ctypes.c_int
            bridge.FeyoraDiscordGetState.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            bridge.FeyoraDiscordGetState.restype = ctypes.c_size_t
            bridge.FeyoraDiscordGetFriends.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            bridge.FeyoraDiscordGetFriends.restype = ctypes.c_size_t
            bridge.FeyoraDiscordStop.argtypes = []
            bridge.FeyoraDiscordStop.restype = None
            _BRIDGE = bridge
            _LOAD_ERROR = ""
            return _BRIDGE
        except (OSError, AttributeError) as exc:
            if _SDK_DLL_DIRECTORY is not None:
                _SDK_DLL_DIRECTORY.close()
                _SDK_DLL_DIRECTORY = None
            _LOAD_ERROR = f"Impossibile caricare l'integrazione Discord: {exc}"
            return None


def available() -> bool:
    return _load() is not None


def _read_json(function: Any) -> Any:
    # State is a few hundred bytes; grow only for a large friend list.
    capacity = 8192
    for _ in range(4):
        buffer = ctypes.create_string_buffer(capacity)
        needed = function(buffer, len(buffer))
        if 0 < needed <= capacity:
            return json.loads(buffer.value.decode("utf-8"))
        if needed <= 0 or needed > 2 * 1024 * 1024:
            raise ValueError("Risposta Discord oltre i limiti previsti")
        capacity = min(2 * 1024 * 1024, max(needed, capacity * 2))
    raise ValueError("La risposta Discord cambia troppo rapidamente; riprova")


def start() -> dict[str, Any]:
    global _STARTED
    with _LOCK:
        bridge = _load()
        if bridge is None:
            return {"available": False, "connected": False, "status": "unavailable",
                    "error": _LOAD_ERROR}
        if not _STARTED:
            if not bridge.FeyoraDiscordStart(APPLICATION_ID):
                state = _read_json(bridge.FeyoraDiscordGetState)
                return {"available": True, **state}
            _STARTED = True
        return {"available": True, **_read_json(bridge.FeyoraDiscordGetState)}


def authorize() -> dict[str, Any]:
    with _LOCK:
        state = start()
        bridge = _BRIDGE
        if bridge is None or not _STARTED or state.get("connected"):
            return state
        if not state.get("connected") and not bridge.FeyoraDiscordAuthorize(APPLICATION_ID):
            return {**state, "error": state.get("error") or "Autenticazione già avviata o non disponibile"}
        return {"available": True, "connected": False, "status": "authorizing", "error": ""}


def status() -> dict[str, Any]:
    with _LOCK:
        bridge = _load()
        if bridge is None:
            return {"available": False, "connected": False, "status": "unavailable",
                    "error": _LOAD_ERROR}
        if not _STARTED:
            return {"available": True, "connected": False, "status": "disconnected", "error": ""}
        return {"available": True, **_read_json(bridge.FeyoraDiscordGetState)}


def friends() -> dict[str, Any]:
    with _LOCK:
        bridge = _load()
        if bridge is None:
            return {"available": False, "connected": False, "friends": [], "error": _LOAD_ERROR}
        if not _STARTED:
            # Reading an unopened widget must not start a permanent SDK callback loop.
            return {"available": True, "connected": False, "status": "disconnected",
                    "friends": [], "error": ""}
        else:
            state = {"available": True, **_read_json(bridge.FeyoraDiscordGetState)}
        values = _read_json(bridge.FeyoraDiscordGetFriends) if state.get("connected") else []
        return {**state, "friends": values}


def stop() -> None:
    global _STARTED
    with _LOCK:
        if _BRIDGE is not None and _STARTED:
            _BRIDGE.FeyoraDiscordStop()
        _STARTED = False


atexit.register(stop)
