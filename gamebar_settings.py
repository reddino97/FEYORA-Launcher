"""Reversible, per-user Xbox Game Bar compatibility settings."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import paths


GAMEBAR_VALUES = (
    # This is the Windows Settings toggle specifically named "Allow your
    # controller to open Game Bar". GameDVR capture values alone don't block it.
    (r"Software\Microsoft\GameBar", "UseNexusForGameBarEnabled"),
    (r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled"),
    (r"System\GameConfigStore", "GameDVR_Enabled"),
)
POLICY_KEY = r"Software\Policies\Microsoft\Windows\GameDVR"


class GameBarSettingsError(RuntimeError):
    """The Windows setting could not be changed or restored safely."""


class GameBarSettings:
    def __init__(self, registry: Any = None, state_path: str | os.PathLike[str] | None = None):
        if registry is None and os.name == "nt":
            import winreg as registry
        self.registry = registry
        self.state_path = Path(state_path or (Path(paths.USER_DIR) / "hud-gamebar-state.json"))

    @property
    def supported(self) -> bool:
        return self.registry is not None

    def disable(self) -> dict[str, Any]:
        if not self.supported:
            raise GameBarSettingsError("La disattivazione di Xbox Game Bar è disponibile solo su Windows.")
        if self.state_path.exists():
            # Keep the first snapshot so a second enable never overwrites the
            # values that FEYORA must eventually restore.
            snapshot = self._read_snapshot()
            # Migrate backups created before the controller-launch setting was
            # managed, preserving its current value for a later restore.
            saved = {(item.get("subkey"), item.get("name")) for item in snapshot.get("values", [])}
            missing = [entry for entry in GAMEBAR_VALUES if entry not in saved]
            if missing:
                current = self._capture_values(missing)
                snapshot["values"].extend(current["values"])
                self._write_snapshot(snapshot)
        else:
            self._check_policy()
            snapshot = self._capture()
            self._write_snapshot(snapshot)

        changed: list[tuple[str, str]] = []
        try:
            for subkey, name in GAMEBAR_VALUES:
                self._set_dword(subkey, name, 0)
                changed.append((subkey, name))
        except OSError as exc:
            try:
                self._restore_snapshot(snapshot)
                self.state_path.unlink(missing_ok=True)
            except Exception:
                # Preserve the snapshot so the user can retry restoration.
                pass
            raise GameBarSettingsError(f"Impossibile aggiornare le preferenze Game Bar: {exc}") from exc
        return {"enabled": True, "restart_required": True, "restored": False}

    def disable_controller_shortcut(self) -> dict[str, Any]:
        """Reserve Guide for FEYORA while keeping Game Bar launchable with Win+G."""
        if not self.supported:
            raise GameBarSettingsError("L'impostazione del tasto Guida è disponibile solo su Windows.")
        if not self.state_path.exists():
            self._check_policy()
            self._write_snapshot(self._capture())
        snapshot = self._read_snapshot()
        saved = {(item.get("subkey"), item.get("name")): item
                 for item in snapshot.get("values", [])}
        missing = [entry for entry in GAMEBAR_VALUES if entry not in saved]
        if missing:
            extra = self._capture_values(missing)
            snapshot["values"].extend(extra["values"])
            self._write_snapshot(snapshot)
            saved.update({(item.get("subkey"), item.get("name")): item
                          for item in extra["values"]})

        try:
            # If FEYORA was previously in native mode, restore capture/GameDVR
            # to their original values while preserving the original snapshot.
            for subkey, name in GAMEBAR_VALUES:
                if name == "UseNexusForGameBarEnabled":
                    self._set_dword(subkey, name, 0)
                else:
                    self._restore_entry(saved[(subkey, name)])
        except OSError as exc:
            raise GameBarSettingsError(f"Impossibile riservare il tasto Guida a FEYORA: {exc}") from exc
        return {"enabled": True, "restart_required": True, "restored": False,
                "controller_shortcut_disabled": True}

    def restore(self) -> dict[str, Any]:
        if not self.supported:
            return {"enabled": False, "restart_required": False, "restored": False}
        if not self.state_path.exists():
            return {"enabled": False, "restart_required": False, "restored": False}
        snapshot = self._read_snapshot()
        try:
            self._restore_snapshot(snapshot)
        except OSError as exc:
            raise GameBarSettingsError(f"Impossibile ripristinare le preferenze Game Bar: {exc}") from exc
        self.state_path.unlink(missing_ok=True)
        return {"enabled": False, "restart_required": True, "restored": True}

    def _check_policy(self) -> None:
        reg = self.registry
        try:
            with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, POLICY_KEY) as key:
                reg.QueryValueEx(key, "AllowGameDVR")
        except FileNotFoundError:
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) in (2, 3):
                return
            raise GameBarSettingsError(f"Impossibile verificare i criteri Windows: {exc}") from exc
        raise GameBarSettingsError("Le impostazioni Game Bar sono gestite da criteri Windows e non verranno modificate.")

    def _capture(self) -> dict[str, Any]:
        return self._capture_values(GAMEBAR_VALUES)

    def _capture_values(self, entries) -> dict[str, Any]:
        reg = self.registry
        values = []
        for subkey, name in entries:
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, subkey) as key:
                    value, value_type = reg.QueryValueEx(key, name)
                values.append({"subkey": subkey, "name": name, "exists": True,
                               "value": value, "type": value_type})
            except FileNotFoundError:
                values.append({"subkey": subkey, "name": name, "exists": False})
            except OSError as exc:
                if getattr(exc, "winerror", None) == 2:
                    values.append({"subkey": subkey, "name": name, "exists": False})
                else:
                    raise
        return {"version": 1, "values": values}

    def _set_dword(self, subkey: str, name: str, value: int) -> None:
        reg = self.registry
        with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, subkey, 0, reg.KEY_SET_VALUE) as key:
            reg.SetValueEx(key, name, 0, reg.REG_DWORD, value)

    def _restore_snapshot(self, snapshot: dict[str, Any]) -> None:
        reg = self.registry
        for item in snapshot.get("values", []):
            self._restore_entry(item)

    def _restore_entry(self, item: dict[str, Any]) -> None:
        reg = self.registry
        subkey, name = item["subkey"], item["name"]
        if item.get("exists"):
            with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, subkey, 0, reg.KEY_SET_VALUE) as key:
                reg.SetValueEx(key, name, 0, item["type"], item["value"])
        else:
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, subkey, 0, reg.KEY_SET_VALUE) as key:
                    reg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
            except OSError as exc:
                if getattr(exc, "winerror", None) != 2:
                    raise

    def _write_snapshot(self, snapshot: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.state_path.parent,
                                             prefix="hud-gamebar-", suffix=".tmp", delete=False) as handle:
                temp_path = handle.name
                json.dump(snapshot, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.state_path)
        except OSError:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
            raise

    def _read_snapshot(self) -> dict[str, Any]:
        try:
            with self.state_path.open("r", encoding="utf-8") as handle:
                snapshot = json.load(handle)
            if snapshot.get("version") != 1 or not isinstance(snapshot.get("values"), list):
                raise ValueError("Formato del backup non valido")
            return snapshot
        except (OSError, ValueError, TypeError) as exc:
            raise GameBarSettingsError(f"Backup Game Bar non leggibile: {exc}") from exc
