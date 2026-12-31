"""Epic Games account/library client adapted from the public Playnite flow.

Epic's launcher account/library endpoints are not a documented public library API
and may change without notice. Tokens stay on this PC: protected with DPAPI on
Windows, in a file only the user can read elsewhere. No account password or browser cookie is read or stored here.
"""
import base64
import ctypes
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import threading
import time
import urllib.parse
from ctypes import wintypes

import requests

import paths
from cache_manager import cache_manager


# This client pair is present in Playnite's open-source Epic integration. It is
# required by Epic's current authorization-code exchange used by that flow.
# Flow reference: PlayniteExtensions/EpicLibrary/Services/EpicAccountClient.cs
_CLIENT_ID = "34a02cf8f4414e29b15921876da36f9a"
_CLIENT_BASIC = "MzRhMDJjZjhmNDQxNGUyOWIxNTkyMTg3NmRhMzZmOWE6ZGFhZmJjY2M3Mzc3NDUwMzlkZmZlNTNkOTRmYzc2Y2Y="
_AUTH_URL = "https://www.epicgames.com/id/api/redirect?clientId={client_id}&responseType=code"
_TOKEN_URL = "https://account-public-service-prod03.ol.epicgames.com/account/api/oauth/token"
_LIBRARY_URL = "https://library-service.live.use1a.on.epicgames.com/library/api/public/items"
_CATALOG_URL = "https://catalog-public-service-prod06.ol.epicgames.com/catalog/api/shared/namespace/"
_TOKEN_FILE = os.path.join(paths.DATA_DIR, "epic_tokens.bin")

_lock = threading.RLock()
_auth = {"status": "idle", "started_at": 0.0, "error": ""}


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data, protect):
    if os.name != "nt":
        return bytes(data)      # fuori da Windows lo protegge il permesso 0600 del file
    raw = bytes(data)
    buf = ctypes.create_string_buffer(raw, len(raw))
    source = _DataBlob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    target = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_DataBlob), wintypes.LPCWSTR,
                                         ctypes.POINTER(_DataBlob), wintypes.LPVOID,
                                         wintypes.LPVOID, wintypes.DWORD,
                                         ctypes.POINTER(_DataBlob)]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_DataBlob),
                                           ctypes.POINTER(wintypes.LPWSTR),
                                           ctypes.POINTER(_DataBlob), wintypes.LPVOID,
                                           wintypes.LPVOID, wintypes.DWORD,
                                           ctypes.POINTER(_DataBlob)]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(source), "FEYORA Epic tokens", None, None, None, 0, ctypes.byref(target))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(target))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)


def _load_tokens():
    try:
        with open(_TOKEN_FILE, "rb") as token_file:
            return json.loads(_dpapi(token_file.read(), False).decode("utf-8"))
    except (OSError, ValueError, UnicodeError, RuntimeError):
        return None


def _save_tokens(tokens):
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    protected = _dpapi(json.dumps(tokens, separators=(",", ":")).encode("utf-8"), True)
    tmp_path = _TOKEN_FILE + ".tmp"
    with open(tmp_path, "wb", opener=lambda path, flags: os.open(path, flags, 0o600)) as token_file:
        token_file.write(protected)
        token_file.flush()
        os.fsync(token_file.fileno())
    os.replace(tmp_path, _TOKEN_FILE)


def _delete_tokens():
    try:
        os.unlink(_TOKEN_FILE)
    except FileNotFoundError:
        pass
    cache_manager.delete("Metadata", "epic-owned-games")


def begin_login():
    with _lock:
        _auth.update(status="waiting", started_at=time.time(), error="")
    return _AUTH_URL.format(client_id=urllib.parse.quote(_CLIENT_ID, safe=""))


def login_status():
    with _lock:
        state = dict(_auth)
    return {"status": state["status"], "error": state["error"]}


def finish_login(callback_url):
    pasted = str(callback_url or "").strip()
    code = ""
    try:
        payload = json.loads(pasted)
    except (TypeError, ValueError):
        payload = None
    if isinstance(payload, dict):
        code = str(payload.get("authorizationCode") or payload.get("code") or "").strip()
    if not code:
        parsed = urllib.parse.urlsplit(pasted)
        code = urllib.parse.parse_qs(parsed.query).get("code", [""])[0]
    if not code and "=" not in pasted and not pasted.startswith(("http://", "https://")):
        code = pasted
    if not re.fullmatch(r"[A-Za-z0-9._~-]{8,2048}", code):
        raise ValueError("Epic non ha restituito un codice di accesso valido.")
    with _lock:
        if _auth["status"] != "waiting" or time.time() - _auth["started_at"] > 600:
            raise ValueError("La richiesta di accesso Epic è scaduta. Riprova da FEYORA.")
        _auth["status"] = "working"
    try:
        response = requests.post(
            _TOKEN_URL,
            headers={"Authorization": "basic " + _CLIENT_BASIC,
                     "Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": "EpicGamesLauncher"},
            data={"grant_type": "authorization_code", "code": code, "token_type": "eg1"},
            timeout=20,
        )
        response.raise_for_status()
        tokens = response.json()
        if not tokens.get("access_token") or not tokens.get("account_id"):
            raise ValueError("Epic ha restituito una risposta incompleta.")
        tokens["expires_at"] = time.time() + int(tokens.get("expires_in", 3600))
        _save_tokens(tokens)
        with _lock:
            _auth.update(status="complete", error="")
        return True
    except Exception as exc:
        with _lock:
            _auth.update(status="error", error="Accesso Epic non riuscito. Riprova dal launcher.")
        raise ValueError("Accesso Epic non riuscito. Controlla la connessione e riprova.") from exc


def disconnect():
    _delete_tokens()
    with _lock:
        _auth.update(status="idle", started_at=0.0, error="")


def _get_access_token():
    tokens = _load_tokens()
    if not tokens:
        return None
    if float(tokens.get("expires_at", 0)) <= time.time() + 60:
        refresh_token = tokens.get("refresh_token")
        if not refresh_token:
            _delete_tokens()
            return None
        response = requests.post(
            _TOKEN_URL,
            headers={"Authorization": "basic " + _CLIENT_BASIC,
                     "Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": "EpicGamesLauncher"},
            data={"grant_type": "refresh_token", "refresh_token": refresh_token, "token_type": "eg1"},
            timeout=20,
        )
        response.raise_for_status()
        renewed = response.json()
        renewed["expires_at"] = time.time() + int(renewed.get("expires_in", 3600))
        _save_tokens(renewed)
        tokens = renewed
    return tokens.get("access_token")


def is_connected():
    try:
        return bool(_get_access_token())
    except Exception:
        return False


def _epic_get(url, access_token, params=None):
    response = requests.get(
        url, params=params,
        headers={"Authorization": "Bearer " + access_token,
                 "User-Agent": "EpicGamesLauncher"},
        timeout=25,
    )
    response.raise_for_status()
    return response.json()


def _catalog_item(asset, access_token):
    namespace = str(asset.get("namespace") or "")
    item_id = str(asset.get("catalogItemId") or "")
    if not namespace or not item_id:
        return {}
    url = f"{_CATALOG_URL}{urllib.parse.quote(namespace, safe='')}/bulk/items"
    result = _epic_get(url, access_token, {
        "id": item_id, "country": "US", "locale": "en-US", "includeMainGameDetails": "true"
    })
    return result.get(item_id) or {}


def _catalog_game(asset, access_token):
    """Resolve one owned Epic item; called by a small bounded worker pool."""
    app_name = str(asset.get("appName") or "")
    namespace = str(asset.get("namespace") or "")
    try:
        item = _catalog_item(asset, access_token)
    except requests.RequestException:
        return None
    categories = [category.get("path") for category in item.get("categories", [])
                  if isinstance(category, dict)]
    if ("applications" not in categories
            or any(category in categories for category in ("digitalextras", "plugins", "plugins/engine"))
            or (item.get("mainGameItem") and "addons/launchable" not in categories)):
        return None
    images = item.get("keyImages") or []
    image = next((entry.get("url") for preferred in ("DieselGameBox", "OfferImageTall", "Thumbnail")
                  for entry in images if isinstance(entry, dict)
                  and entry.get("type") == preferred and entry.get("url")), None)
    return {
        "appid": app_name, "name": item.get("title") or asset.get("appName") or app_name,
        "namespace": namespace, "catalog_item_id": asset.get("catalogItemId") or "",
        "cover_url": image,
    }


def get_owned_games(force=False):
    with _lock:
        if not force:
            hit = cache_manager.get("Metadata", "epic-owned-games")
            if hit is not None:
                return hit
    access_token = _get_access_token()
    if not access_token:
        raise ValueError("Collega prima il tuo account Epic da FEYORA.")
    records = []
    cursor = None
    while True:
        params = {"includeMetadata": "true", "platform": "Windows"}
        if cursor:
            params["cursor"] = cursor
        page = _epic_get(_LIBRARY_URL, access_token, params)
        records.extend(page.get("records") or [])
        cursor = (page.get("responseMetadata") or {}).get("nextCursor")
        if not cursor:
            break

    eligible, seen = [], set()
    for asset in records:
        app_name = str(asset.get("appName") or "")
        namespace = str(asset.get("namespace") or "")
        if not app_name or not namespace or namespace == "ue" or asset.get("sandboxType") == "PRIVATE" or app_name in seen:
            continue
        seen.add(app_name)
        eligible.append(asset)
    # Epic needs one catalog lookup per library entry. A small worker pool avoids
    # serial network latency while keeping the request rate modest.
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="epic-catalog") as pool:
        games = [game for game in pool.map(lambda asset: _catalog_game(asset, access_token), eligible)
                 if game is not None]
    games.sort(key=lambda game: game["name"].casefold())
    with _lock:
        cache_manager.put("Metadata", "epic-owned-games", games, ttl=300, priority=1)
    return list(games)
