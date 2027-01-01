"""I telefoni che restano collegati a FEYORA Helper senza scansionare di nuovo il QR.

Il QR consegna a ogni telefono una chiave sua, dopo il # dell'indirizzo: il browser quella parte
non la invia mai. Per rientrare il telefono dimostra di averla rispondendo a un numero usato una
volta sola (HMAC-SHA256), cosi' chi ascolta la rete non puo' ricavarla ne' riusare la risposta.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time

import paths

MAX_DEVICES = 8
NONCE_SECONDS, MAX_NONCES = 60, 64
_lock = threading.RLock()
_offer = None               # il telefono che sta scansionando: (id, chiave)
_nonces: dict[str, float] = {}


def _file() -> str:
    return os.path.join(paths.DATA_DIR, "helper_devices.json")


def _load() -> dict:
    try:
        with open(_file(), encoding="utf-8") as file:
            data = json.load(file)
        if isinstance(data, dict) and isinstance(data.get("devices"), dict) and data.get("id"):
            return data
    except (OSError, ValueError):
        pass
    return {"id": "", "devices": {}}


def _save(data: dict) -> None:
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    temporary = f"{_file()}.{os.getpid()}.part"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        json.dump(data, file)
    os.replace(temporary, _file())


def count() -> int:
    with _lock:
        return len(_load()["devices"])


def install_id() -> str:
    """Distingue questo FEYORA da un altro PC che in rete avesse lo stesso nome."""
    with _lock:
        data = _load()
        if not data["id"]:
            data["id"] = secrets.token_urlsafe(9)
            _save(data)
        return data["id"]


def offer() -> str:
    """Cio' che il QR aggiunge all'indirizzo. Vale finche' la finestra del QR e' aperta."""
    global _offer
    with _lock:
        _offer = _offer or (secrets.token_urlsafe(9), secrets.token_urlsafe(32))
        return ".".join(_offer)


def withdraw() -> None:
    global _offer
    with _lock:
        _offer = None


def challenge() -> str:
    with _lock:
        now = time.monotonic()
        for old in [nonce for nonce, until in _nonces.items() if until < now]:
            del _nonces[old]
        while len(_nonces) >= MAX_NONCES:
            del _nonces[next(iter(_nonces))]
        nonce = secrets.token_urlsafe(18)
        _nonces[nonce] = now + NONCE_SECONDS
        return nonce


def proof(key: str, nonce: str) -> str:
    return hmac.new(key.encode(), nonce.encode(), hashlib.sha256).hexdigest()


def enter(device: str, nonce: str, answer: str) -> bool:
    """Vero se il telefono e' conosciuto; quello del QR aperto lo diventa."""
    global _offer
    with _lock:
        fresh = _nonces.pop(nonce, 0) >= time.monotonic()
        data = _load()
        devices = data["devices"]
        known = devices.get(device)
        key = known["key"] if known else _offer[1] if _offer and _offer[0] == device else ""
        if not fresh or not key or not hmac.compare_digest(proof(key, nonce).encode(), answer.encode()):
            return False
        now = int(time.time())
        if not known or now - known["seen"] > 3600:     # non si riscrive il file a ogni rientro
            devices[device] = {"key": key, "seen": now}
            while len(devices) > MAX_DEVICES:
                del devices[min(devices, key=lambda item: devices[item]["seen"])]
            data["id"] = data["id"] or secrets.token_urlsafe(9)
            _save(data)
        if not known:
            _offer = None                               # il prossimo QR e' per un altro telefono
            logging.info("FEYORA Helper: collegato un telefono")
        return True


def forget(device: str | None = None) -> None:
    """Un telefono, o tutti."""
    with _lock:
        data = _load()
        if device is None:
            data["devices"] = {}
        elif data["devices"].pop(device, None) is None:
            return
        _save(data)
