"""Rete per la sezione Internet dell'overlay, tramite nmcli (NetworkManager).

Tutte le funzioni possono bloccare: vanno chiamate fuori dal thread GTK.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import threading

import host
from gamescope_media import OverlayError

WAIT_SECONDS = 30       # quanto si aspetta che una rete accetti il collegamento
SETTLE_SECONDS = 4      # una rete che cambia cade e torna: l'avviso aspetta che si calmi
# (chiave, nome, IPv4, IPv6). Il nome dopo # serve a chi usa il DNS cifrato.
DNS = (
    ("cloudflare", "Cloudflare", ("1.1.1.1", "1.0.0.1"),
     ("2606:4700:4700::1111", "2606:4700:4700::1001"), "cloudflare-dns.com"),
    ("google", "Google", ("8.8.8.8", "8.8.4.4"),
     ("2001:4860:4860::8888", "2001:4860:4860::8844"), "dns.google"),
    ("quad9", "Quad9", ("9.9.9.9", "149.112.112.112"),
     ("2620:fe::fe", "2620:fe::9"), "dns.quad9.net"),
    ("adguard", "AdGuard", ("94.140.14.14", "94.140.15.15"),
     ("2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"), "dns.adguard-dns.com"))
IGNORED = ("loopback", "wifi-p2p", "tun", "wireguard", "bridge", "dummy", "veth")


def _nmcli(*arguments: str, secret: str = "", timeout: float = 6) -> str:
    """La password passa da secret (standard input): gli argomenti li leggerebbe chiunque."""
    try:
        result = host.run(("nmcli", *arguments), capture_output=True, text=True, check=False,
                          timeout=timeout, input=secret, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OverlayError("network_missing") from exc
    if result.returncode:
        text = result.stderr.strip()
        logging.warning("nmcli %s non riuscito (%s)", arguments[0], result.returncode)
        if result.returncode == 8 or "command not found" in text:
            raise OverlayError("network_missing")
        if re.search(r"secrets|password|supplicant|psk", text, re.I):
            raise OverlayError("wifi_password")
        if re.search(r"No network with SSID|could not be found", text):
            raise OverlayError("wifi_gone")
        raise OverlayError("network_failed")
    return result.stdout


def _fields(line: str) -> list[str]:
    """Una riga di nmcli -t: i due punti dentro un valore sono preceduti da una barra."""
    fields = [""]
    for escaped, separator, text in re.findall(r"\\(.)|(:)|([^:\\]+)", line):
        if separator:
            fields.append("")
        else:
            fields[-1] += escaped or text
    return fields


def _table(*arguments: str) -> list[list[str]]:
    return [_fields(line) for line in _nmcli("-t", *arguments).splitlines() if line]


class Network:
    def __init__(self, root: str = "/sys/class/net"):
        self._root = root
        self._ssids: dict[str, str] = {}        # uuid della rete salvata -> nome

    # ------------------------------------------------------------ lettura
    def online(self) -> bool:
        """Falso se manca il collegamento; senza NetworkManager non si puo' dire."""
        try:
            state, connectivity = _table("-f", "STATE,CONNECTIVITY", "general")[0][:2]
        except (OverlayError, IndexError, ValueError):
            return True
        return state.startswith("connected") and connectivity != "none"

    def status(self) -> dict:
        """kind e' "ethernet", "wifi", "other" oppure "" se non si e' collegati."""
        try:
            _state, connectivity, radio = _table("-f", "STATE,CONNECTIVITY,WIFI", "general")[0][:3]
            devices = [(name, kind, state.partition(" ")[0], uuid) for name, kind, state, uuid, *_
                       in _table("-f", "DEVICE,TYPE,STATE,CON-UUID", "device", "status")
                       if kind not in IGNORED]
        except (OverlayError, IndexError, ValueError):
            return {"available": False}
        found = {"available": True, "kind": "", "internet": connectivity,
                 "wifi": radio == "enabled" if any(kind == "wifi" for _name, kind, *_ in devices)
                 else None}
        order = {"ethernet": 0, "wifi": 1}
        active = min((item for item in devices if item[2] == "connected"),
                     key=lambda item: order.get(item[1], 2), default=None)
        if active:
            name, kind, _state, uuid = active
            found.update(kind=kind if kind in order else "other", device=name, uuid=uuid,
                         speed=self._speed(name) if kind == "ethernet" else 0, **self._dns(uuid))
        return found

    def _speed(self, device: str) -> int:
        try:
            with open(f"{self._root}/{device}/speed", encoding="ascii") as file:
                return max(0, int(file.read()))     # Mb/s; -1 se la scheda non lo dice
        except (OSError, ValueError):
            return 0

    def _dns(self, uuid: str) -> dict:
        """Il servizio scelto per questa connessione: una chiave di DNS, "auto" o "custom"."""
        try:
            values = dict(item[:2] for item in _table(
                "-f", "ipv4.dns", "connection", "show", "uuid", uuid))
        except OverlayError:
            return {"dns": "auto", "servers": ()}
        servers = tuple(re.split(r"[\s,]+", re.sub(r"#[^\s,]+", "", values.get("ipv4.dns", ""))))
        servers = tuple(filter(None, servers))
        return {"servers": servers, "dns": "auto" if not servers else next(
            (key for key, _name, v4, *_ in DNS if set(servers) <= set(v4)), "custom")}

    def networks(self, scan: bool = False) -> list[dict]:
        """Reti Wi-Fi visibili, una riga per nome: prima quella in uso, poi le piu' forti."""
        if scan:
            try:
                _nmcli("device", "wifi", "rescan")
            except OverlayError:
                pass        # appena fatto: NetworkManager non lo ripete subito
        try:
            rows = _table("-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                          "--rescan", "no")
            saved = set(self._saved().values())
        except OverlayError:
            return []
        found: dict[str, dict] = {}
        for used, ssid, signal, security in rows:
            if not ssid:
                continue        # rete nascosta
            level, before = int(signal or 0), found.get(ssid)
            if before and (before["active"] or used != "*" and before["signal"] >= level):
                continue
            found[ssid] = {"ssid": ssid, "signal": level, "security": security,
                           "active": used == "*", "saved": ssid in saved,
                           "locked": security not in ("", "OWE")}
        return sorted(found.values(), key=lambda item: (
            not item["active"], not item["saved"], -item["signal"]))

    def _saved(self) -> dict[str, str]:
        uuids = [uuid for uuid, kind in _table("-f", "UUID,TYPE", "connection", "show")
                 if kind == "802-11-wireless"]
        self._ssids = {uuid: self._ssids[uuid] if uuid in self._ssids else self._ssid(uuid)
                       for uuid in uuids}
        return self._ssids

    @staticmethod
    def _ssid(uuid: str) -> str:
        return "".join(value for _name, value, *_ in _table(
            "-f", "802-11-wireless.ssid", "connection", "show", "uuid", uuid))

    # ------------------------------------------------------------ comandi
    def connect(self, network: dict, password: str = "") -> None:
        """Con una password nuova la rete salvata si sostituisce solo se la nuova funziona."""
        ssid, wait = network["ssid"], ("-w", str(WAIT_SECONDS))
        saved = [uuid for uuid, name in self._saved().items() if name == ssid]
        if saved and not password:
            _nmcli(*wait, "connection", "up", "uuid", saved[0], timeout=WAIT_SECONDS + 5)
            return
        if not network["locked"]:
            _nmcli(*wait, "device", "wifi", "connect", ssid, timeout=WAIT_SECONDS + 5)
            return
        security = network["security"].split()
        if "802.1X" in security or not any(item.startswith("WPA") for item in security):
            raise OverlayError("wifi_unsupported")
        if not password:
            raise OverlayError("wifi_password")
        key = "sae" if security == ["WPA3"] else "wpa-psk"
        added = _nmcli("connection", "add", "type", "wifi", "con-name", ssid, "ssid", ssid,
                       "wifi-sec.key-mgmt", key)
        uuid = re.search(r"\(([0-9a-f-]{36})\)", added)
        if not uuid:
            raise OverlayError("network_failed")
        try:
            _nmcli(*wait, "connection", "up", "uuid", uuid[1], "passwd-file", "/dev/stdin",
                   secret=f"802-11-wireless-security.psk:{password}\n", timeout=WAIT_SECONDS + 5)
        except OverlayError:
            self._forget(uuid[1])
            raise
        for old in saved:
            self._forget(old)

    @staticmethod
    def _forget(uuid: str) -> None:
        try:
            _nmcli("connection", "delete", "uuid", uuid)
        except OverlayError:
            logging.warning("Rete non rimossa da NetworkManager")

    def set_wifi(self, enabled: bool) -> None:
        _nmcli("radio", "wifi", "on" if enabled else "off")

    def set_dns(self, status: dict, name: str) -> None:
        """name e' una chiave di DNS oppure "auto". Vale per la connessione in uso."""
        uuid = status.get("uuid")
        if not uuid:
            raise OverlayError("offline")
        _key, _name, v4, v6, server = next((item for item in DNS if item[0] == name),
                                           ("auto", "", (), (), ""))
        method = dict(item[:2] for item in _table(
            "-f", "ipv6.method", "connection", "show", "uuid", uuid)).get("ipv6.method", "auto")

        def change(suffix):
            values = []
            for family, addresses in (("ipv4", v4), ("ipv6", v6)):
                if family == "ipv6" and method in ("disabled", "ignore"):
                    continue
                values += [f"{family}.dns", " ".join(item + suffix for item in addresses),
                           f"{family}.ignore-auto-dns", "yes" if addresses else "no"]
            _nmcli("connection", "modify", "uuid", uuid, *values)
        try:
            change(f"#{server}" if server else "")
        except OverlayError:        # NetworkManager piu' vecchi non accettano il nome
            change("")
        _nmcli("device", "reapply", status["device"])   # senza far cadere la connessione


class NetworkWatch:
    """Avvisa quando la rete cambia, senza interrogarla di continuo."""

    def __init__(self, on_change, seconds: float = SETTLE_SECONDS):
        self._on_change, self._seconds = on_change, seconds
        self._process = self._timer = None

    def start(self) -> None:
        try:
            self._process = host.popen(("nmcli", "monitor"), stdout=subprocess.PIPE, text=True,
                                       stderr=subprocess.DEVNULL, errors="replace")
        except OSError:
            logging.info("Avvisi sulla rete non disponibili: nmcli manca")
            return
        threading.Thread(target=self._read, name="FeyoraRete", daemon=True).start()
        self._later()

    def _later(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(self._seconds, self._on_change)
        self._timer.daemon = True
        self._timer.start()

    def _read(self) -> None:
        with self._process.stdout as lines:
            for _line in lines:
                self._later()
        self._process.wait()

    def stop(self) -> None:
        if self._timer:
            self._timer.cancel()
        if self._process and self._process.poll() is None:
            self._process.terminate()
