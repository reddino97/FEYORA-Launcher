"""Native desktop store adapters.

This module is the boundary between FEYORA's common game-library model and
store-specific Windows clients.  Store operations deliberately remain
delegated to the official clients for DRM, installation, and updates; the
adapter API makes it possible to add richer native backends without coupling
the UI or HTTP routes to a particular store.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import scanner


@dataclass(frozen=True)
class StoreCapabilities:
    """Features exposed by a provider, allowing UI/API decisions by capability."""

    installed_library: bool = True
    account_library: bool = False
    install: bool = False
    launch: bool = True
    cloud_saves: bool = False


class NativeStoreAdapter(ABC):
    """Common contract for a locally installed PC game-store client."""

    key: str
    display_name: str
    capabilities: StoreCapabilities

    @abstractmethod
    def client_path(self) -> str | None:
        """Return the detected official client executable, if installed."""

    @abstractmethod
    def installed_games(self) -> list[dict[str, Any]]:
        """Return installed games normalized to FEYORA's existing game model."""

    @abstractmethod
    def launch_uri(self, game: dict[str, Any]) -> str:
        """Build a validated URI that asks the official client to launch a game."""

    @abstractmethod
    def install_uri(self, game_id: str) -> str:
        """Build a validated URI that asks the official client to install a game."""


class SteamAdapter(NativeStoreAdapter):
    key = "steam"
    display_name = "Steam"
    capabilities = StoreCapabilities(account_library=True, install=True)

    def client_path(self) -> str | None:
        return scanner._detect_steam_exe()

    def installed_games(self) -> list[dict[str, Any]]:
        return scanner.scan_steam_games()

    def launch_uri(self, game: dict[str, Any]) -> str:
        appid = str(game.get("appid") or "")
        if not appid.isdigit():
            raise ValueError("AppID Steam non valido.")
        return f"steam://rungameid/{appid}"

    def install_uri(self, game_id: str) -> str:
        if not str(game_id).isdigit():
            raise ValueError("AppID Steam non valido.")
        return f"steam://install/{game_id}"


class EpicAdapter(NativeStoreAdapter):
    key = "epic"
    display_name = "Epic Games"
    capabilities = StoreCapabilities(account_library=True, install=True)

    def client_path(self) -> str | None:
        return scanner._detect_epic_exe()

    def installed_games(self) -> list[dict[str, Any]]:
        return scanner.scan_epic_games()

    def launch_uri(self, game: dict[str, Any]) -> str:
        app_name = str(game.get("app_name") or "")
        if not _valid_epic_app_name(app_name):
            raise ValueError("ID gioco Epic non valido.")
        return f"com.epicgames.launcher://apps/{app_name.replace(':', '%3A')}?action=launch&silent=true"

    def install_uri(self, game_id: str) -> str:
        if not _valid_epic_app_name(game_id):
            raise ValueError("ID gioco Epic non valido.")
        return f"com.epicgames.launcher://apps/{game_id.replace(':', '%3A')}?action=install"


def _valid_epic_app_name(value: str) -> bool:
    import re

    return bool(re.fullmatch(r"[A-Za-z0-9._-]{1,160}(?::[A-Za-z0-9._-]{1,160}){0,2}", str(value or "")))


_PROVIDERS: dict[str, NativeStoreAdapter] = {
    adapter.key: adapter for adapter in (SteamAdapter(), EpicAdapter())
}


def get_provider(key: str) -> NativeStoreAdapter:
    """Return a registered store adapter or raise a clear lookup error."""
    try:
        return _PROVIDERS[str(key).casefold()]
    except KeyError as exc:
        raise ValueError(f"Store non supportato: {key}") from exc


def providers() -> tuple[NativeStoreAdapter, ...]:
    """Return registered providers in stable display order."""
    return tuple(_PROVIDERS.values())


def installed_games() -> list[dict[str, Any]]:
    """Aggregate installed games from each native provider."""
    return [game for provider in providers() for game in provider.installed_games()]
