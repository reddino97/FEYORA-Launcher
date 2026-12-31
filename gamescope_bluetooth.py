"""Bluetooth per la sezione Connessione dell'overlay, tramite BlueZ.

Lettura e comandi passano da busctl; la ricerca da bluetoothctl, perche' BlueZ la ferma
appena si chiude il programma che l'ha chiesta. Tutte le funzioni possono bloccare: vanno
chiamate fuori dal thread GTK.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time

import host
from gamescope_media import OverlayError

SCAN_SECONDS = 60       # la ricerca si spegne da sola anche se l'overlay sparisce
WAIT_SECONDS = 40       # quanto si aspetta un dispositivo
POWER_SECONDS = 3
SERVICE, ADAPTER, DEVICE = "org.bluez", "org.bluez.Adapter1", "org.bluez.Device1"
# Icona dichiarata da BlueZ -> la nostra. Vale la prima che comincia cosi'.
ICONS = (("input-gaming", "sports_esports"), ("audio-head", "headphones"), ("audio", "speaker"),
         ("input-keyboard", "keyboard"), ("input-mouse", "mouse"), ("input-tablet", "mouse"),
         ("phone", "smartphone"), ("computer", "monitor"))


def _busctl(*arguments: str, timeout: float = 6) -> str:
    try:
        result = host.run(("busctl", "--system", f"--timeout={timeout:g}", *arguments),
                          capture_output=True, text=True, check=False, timeout=timeout + 2,
                          env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OverlayError("bt_away" if arguments[0] == "call" else "bt_failed") from exc
    if result.returncode:
        text = result.stderr.strip()
        logging.warning("Bluetooth: %s non riuscito (%s)", arguments[-1], result.returncode)
        if re.search(r"authentication|rejected|key-missing|pin", text, re.I):
            raise OverlayError("bt_refused")
        if re.search(r"time|host is down|unreachable|refused|not available|abort", text, re.I):
            raise OverlayError("bt_away")
        raise OverlayError("bt_failed")
    return result.stdout


def _icon(name: str) -> str:
    return next((icon for prefix, icon in ICONS if name.startswith(prefix)), "bluetooth")


class Bluetooth:
    def __init__(self):
        self._lock = threading.Lock()
        self._scan: subprocess.Popen | None = None
        self._can_scan: bool | None = None

    # ------------------------------------------------------------ lettura
    def status(self) -> dict:
        """{"available", "on", "devices"}: prima gli abbinati, poi quelli che si vedono ora."""
        nothing = {"available": False, "on": False, "devices": []}
        try:
            found = json.loads(_busctl("--json=short", "call", SERVICE, "/",
                                       "org.freedesktop.DBus.ObjectManager",
                                       "GetManagedObjects"))["data"][0]
        except (OverlayError, ValueError, LookupError):
            return nothing      # niente servizio o niente adattatore
        objects = {path: {interface: {name: value["data"] for name, value in values.items()}
                          for interface, values in interfaces.items()}
                   for path, interfaces in found.items()}
        adapters = {path: item[ADAPTER] for path, item in objects.items() if ADAPTER in item}
        if not adapters:
            return nothing
        # Con due adattatori (interno e chiavetta) vale quello acceso.
        adapter = max(sorted(adapters), key=lambda path: bool(adapters[path].get("Powered")))
        devices = [self._device(path, item) for path, item in objects.items()
                   if item.get(DEVICE, {}).get("Adapter") == adapter]
        if self._can_scan is None:
            self._can_scan = bool(host.which("bluetoothctl"))
        return {"available": True, "adapter": adapter, "can_scan": self._can_scan,
                "on": bool(adapters[adapter].get("Powered")),
                "devices": sorted(filter(None, devices), key=lambda item: (
                    not item["paired"], not item["connected"], item["icon"] == "bluetooth",
                    item["name"].casefold(), item["path"]))}

    @staticmethod
    def _device(path: str, item: dict) -> dict | None:
        values = item[DEVICE]
        paired = bool(values.get("Paired"))
        # Senza nome sarebbe solo un indirizzo; senza RSSI non e' piu' nei paraggi.
        if values.get("Blocked") or not paired and not ("Name" in values and "RSSI" in values):
            return None
        return {"path": path, "name": values.get("Alias") or values.get("Name") or "?",
                "icon": _icon(values.get("Icon", "")), "paired": paired,
                "connected": bool(values.get("Connected")),
                "battery": item.get("org.bluez.Battery1", {}).get("Percentage")}

    # ------------------------------------------------------------ ricerca
    def scan(self, wanted: bool) -> None:
        """Cerca dispositivi nuovi finche' serve. Si puo' ripetere: agisce solo se cambia."""
        with self._lock:
            running = self._scan and self._scan.poll() is None
            if wanted and not running and self._can_scan:
                try:
                    self._scan = host.popen(
                        ("bluetoothctl", "--timeout", str(SCAN_SECONDS), "scan", "on"),
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                except OSError:
                    self._can_scan = False
            elif not wanted and running:
                self._scan.terminate()
                try:
                    self._scan.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._scan.kill()
                    self._scan.wait()
                self._scan = None

    # ------------------------------------------------------------ comandi
    @staticmethod
    def _set(path: str, interface: str, name: str, value: bool) -> None:
        _busctl("set-property", SERVICE, path, interface, name, "b", str(value).lower())

    def set_power(self, status: dict, enabled: bool) -> None:
        if not enabled:
            self.scan(False)
            self._set(status["adapter"], ADAPTER, "Powered", False)
            return
        try:    # spento dal desktop o in modalita' aereo: BlueZ da solo non puo' riaccenderlo
            host.run(("rfkill", "unblock", "bluetooth"), capture_output=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        deadline = time.monotonic() + POWER_SECONDS
        while True:     # appena sbloccato l'adattatore puo' essere ancora occupato
            try:
                self._set(status["adapter"], ADAPTER, "Powered", True)
                return
            except OverlayError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.3)

    def connect(self, device: dict) -> None:
        """Abbina il dispositivo se e' nuovo, poi lo collega."""
        self.scan(False)        # mentre cerca, l'adattatore risponde male
        path = device["path"]
        if not device["paired"]:
            _busctl("call", SERVICE, path, DEVICE, "Pair", timeout=WAIT_SECONDS)
            # Cosi' potra' ricollegarsi da solo quando lo si riaccende.
            self._set(path, DEVICE, "Trusted", True)
        _busctl("call", SERVICE, path, DEVICE, "Connect", timeout=WAIT_SECONDS)

    def disconnect(self, device: dict) -> None:
        _busctl("call", SERVICE, device["path"], DEVICE, "Disconnect", timeout=10)

    def forget(self, status: dict, device: dict) -> None:
        _busctl("call", SERVICE, status["adapter"], ADAPTER, "RemoveDevice", "o", device["path"],
                timeout=10)
