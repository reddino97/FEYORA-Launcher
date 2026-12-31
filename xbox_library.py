"""Libreria Xbox su Linux, chiesta a Xodus: il motore di Nexus Launcher.

Nexus tiene l'accesso Microsoft nel proprio profilo. Il suo programma `xodus-cli` offre un
comando di sola lettura, `library --json --read-only`, che risponde con i prodotti posseduti
o inclusi in Game Pass: FEYORA usa quello e non vede mai password, token o nome dell'account.
https://github.com/domsvoboda/nexus-backend/blob/main/docs/BACKEND.md
"""
import json
import locale
import os
import re
import subprocess
import threading
from datetime import datetime, timezone

import host
import scanner
import store
from cache_manager import cache_manager

# Abbonamenti Game Pass: un gioco che dipende da questi non e' un acquisto.
_PLANS = {"CFQ7TTC0KGQ8", "CFQ7TTC0KHS0", "CFQ7TTC0P85B", "CFQ7TTC0K5DJ", "CFQ7TTC0K6L8", "CFQ7TTC10QFD"}
_PRODUCT = re.compile(r"[A-Z0-9]{12}")
_NAMES = "xbox-products:1"
_OWNED = "xbox-library:1"
_lock = threading.Lock()


class XboxError(Exception):
    """Nexus non puo' rispondere; il testo e' per l'utente."""


def _backend(profile):
    """Percorso di xodus-cli nella versione che Nexus sta usando."""
    current = scanner._read_nexus_json(profile / "nexus-backends" / "current.json") or {}
    if not re.fullmatch(r"[0-9a-f]{64}", str(current.get("active") or "")):
        return None
    path = profile / "nexus-backends" / current["active"] / "xodus-cli"
    return path if scanner._nexus_trusted_executable(path) else None


def available():
    profile = scanner._nexus_profile_dir()
    return bool(profile and scanner.nexus_launcher() and _backend(profile))


def _market(profile):
    """Il paese scelto in Nexus, altrimenti quello del sistema, come fa lui."""
    try:
        saved = (profile / ".nexus-store-market-v1").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        saved = ""
    if re.fullmatch(r"[A-Z]{2}", saved):
        return saved
    region = re.match(r"[a-z]{2,3}[_-]([A-Z]{2})\b", locale.getlocale()[0] or os.environ.get("LANG", ""))
    return region[1] if region else "US"


def _command(profile, backend):
    sdk = profile / "portable-sdk" / "sdk"
    environment = {
        "RUST_LOG": "off", "XODUS_LOG": "off",
        "NEXUS_CREDENTIAL_STORE": "portable", "NEXUS_CREDENTIAL_PROFILE": "native-test-profile",
        "HOME": sdk / "home", "XDG_STATE_HOME": sdk / "state", "XDG_DATA_HOME": sdk / "data",
        "XDG_CONFIG_HOME": sdk / "config", "XDG_CACHE_HOME": sdk / "cache", "TMPDIR": sdk / "tmp"}
    return ["/usr/bin/env", "-i", *(f"{key}={value}" for key, value in environment.items()),
            str(backend), "--credential-store", "portable", "--profile", "native-test-profile",
            "library", "--json", "--market", _market(profile), "--read-only", "--include-pc-game-pass"]


def _access(rows, now):
    """{prodotto: True se arriva da Game Pass} delle sole licenze valide adesso."""
    valid = {}
    for row in rows:
        try:
            until = datetime.fromisoformat(row["endDate"].replace("Z", "+00:00"))
            conditional = row.get("isPositron") is True
            if (_PRODUCT.fullmatch(row["productId"]) and row["status"] == "Active" and until > now
                    and row["sharingSource"] == "None" and row["isTrial"] is False
                    and (row["special"] is False or conditional)):
                valid[row["productId"]] = row.get("satisfiedByProductId"), conditional
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    found = {}
    for product in valid.keys() - _PLANS:
        current, plan, conditional, seen = product, False, False, set()
        while current in valid and current not in seen:
            seen.add(current)
            plan = plan or current in _PLANS
            current, special = valid[current]
            conditional = conditional or special
        plan = plan or current in _PLANS
        # Una licenza che dipende da un'altra vale solo se la catena si chiude.
        if current is None or current not in seen and (plan or conditional):
            found[product] = plan and not conditional
    return found


def _ask():
    profile = scanner._nexus_profile_dir()
    backend = profile and _backend(profile)
    if not backend:
        raise XboxError("Apri Nexus una volta e fai l'accesso con l'account Microsoft.")
    try:
        result = host.run(_command(profile, backend), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=55, check=False)
        answer = json.loads(result.stdout) if result.returncode == 0 else None
    except subprocess.TimeoutExpired:
        raise XboxError("La libreria Xbox non risponde. Riprova tra poco.") from None
    except (OSError, ValueError):
        answer = None
    if not isinstance(answer, dict) or not isinstance(answer.get("entitlements"), list):
        # Accesso mancante o da rinnovare: lo rinnova solo Nexus, che possiede il profilo.
        raise XboxError("Nexus deve rinnovare l'accesso Microsoft: aprilo un momento, poi riprova.")
    return _access(answer["entitlements"], datetime.now(timezone.utc))


def _details(products, options):
    """Titolo e immagini dei prodotti che sono giochi per PC, in cache per un mese."""
    known = cache_manager.get("Metadata", _NAMES) or {}
    missing = sorted(product for product in products if product not in known)
    if missing:
        found = store.ms_games(missing, options)
        known = {**known, **{product: found.get(product) or {} for product in missing}}
        cache_manager.put("Metadata", _NAMES, known, ttl=30 * 86400, priority=1)
    return {product: known[product] for product in products if known.get(product)}


def known(product):
    """Titolo e immagini gia' in cache, senza rete."""
    return (cache_manager.get("Metadata", _NAMES) or {}).get(product) or {}


def owned_games(options):
    """Giochi per PC posseduti o inclusi in Game Pass, come quelli degli altri store."""
    with _lock:
        access = cache_manager.get("Metadata", _OWNED)
        if access is None:
            access = _ask()
            cache_manager.put("Metadata", _OWNED, access, ttl=1800, priority=1)
        details = _details(access, options)
    games = [{"appid": product, "name": item["name"], "cover_url": item["cover"],
              "background_url": item.get("background"), "game_pass": access[product]} for product, item in details.items()]
    return sorted(games, key=lambda game: game["name"].casefold())


def install_command(product):
    """Nexus aperto sulla scheda del gioco, da cui si installa."""
    launcher = scanner.nexus_launcher()
    if not launcher or not _PRODUCT.fullmatch(str(product)):
        return None
    return [launcher, "--open-product", product]
