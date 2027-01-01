"""Cio' che la configurazione iniziale chiede al sistema, su Linux: ora, tastiera e accessi.

Data, ora e fuso cambiano per tutto il computer, quindi il sistema chiede la password: una volta
sola per tutte le modifiche. La tastiera vale per FEYORA e per cio' che si apre al suo interno:
quella del desktop non si tocca.
"""
from __future__ import annotations

import datetime
import glob
import logging
import os
import subprocess

import epic_local
import host
import paths
import scanner
import xbox_library

PASSWORD_SECONDS = 180
# Disposizione, variante, e il nome come lo scrive chi la usa.
KEYBOARDS = (
    ("it", "", "Italiano"), ("us", "", "English (US)"), ("us", "intl", "English (US, international)"),
    ("gb", "", "English (UK)"), ("es", "", "Español"), ("latam", "", "Español (Latinoamérica)"),
    ("fr", "", "Français"), ("be", "", "Belgique / België"), ("ca", "", "Français (Canada)"),
    ("ch", "fr", "Suisse"), ("ch", "", "Schweiz"), ("de", "", "Deutsch"), ("pt", "", "Português"),
    ("br", "", "Português (Brasil)"), ("ru", "", "Русский"), ("ua", "", "Українська"),
    ("pl", "", "Polski"), ("tr", "", "Türkçe"), ("cz", "", "Čeština"), ("sk", "", "Slovenčina"),
    ("hu", "", "Magyar"), ("ro", "", "Română"), ("hr", "", "Hrvatski"), ("gr", "", "Ελληνικά"),
    ("se", "", "Svenska"), ("no", "", "Norsk"), ("dk", "", "Dansk"), ("fi", "", "Suomi"),
    ("jp", "", "日本語"), ("kr", "", "한국어"), ("cn", "", "中文"))
# Il fuso prima dell'ora: l'ora scritta dall'utente e' quella del fuso scelto.
CHANGE_CLOCK = """
[ -z "$1" ] || timedatectl set-timezone "$1" || exit 3
[ -z "$2" ] || timedatectl set-ntp "$2" || exit 3
[ -z "$3" ] && exit 0
# Spegnere l'ora automatica non e' immediato, e finche' e' accesa l'ora non si cambia.
for _ in 1 2 3 4 5 6; do timedatectl set-time "$3" && exit 0; sleep 0.5; done
exit 3"""


class SetupError(Exception):
    """Il motivo, come chiave da tradurre: cancelled, failed."""


def _run(*arguments, timeout=8) -> subprocess.CompletedProcess:
    try:
        return host.run(list(arguments), capture_output=True, text=True, timeout=timeout,
                        check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SetupError("failed") from exc


# ---------------------------------------------------------------- data e ora
def clock() -> dict:
    """{zone, auto}; auto None se il sistema non sa prendere l'ora da internet."""
    values = dict(line.split("=", 1) for line in _run("timedatectl", "show").stdout.splitlines()
                  if "=" in line)
    return {"zone": values.get("Timezone", ""),
            "auto": values.get("NTP") == "yes" if values.get("CanNTP") == "yes" else None}


def zones() -> list[str]:
    """Una citta' per fuso, senza i nomi doppi (Australia/ACT e Australia/Sydney)."""
    found = _run("timedatectl", "list-timezones").stdout.split()
    try:
        with open(host.system_path("/usr/share/zoneinfo/zone.tab"), encoding="utf-8") as file:
            cities = {line.split("\t")[2].strip() for line in file if line.count("\t") > 1 and line[0] != "#"}
    except OSError:
        cities = set(found)
    return [zone for zone in found if "/" in zone and not zone.startswith("Etc/")
            and (not cities or zone in cities)]


def set_clock(zone: str | None = None, auto: bool | None = None, moment: str | None = None) -> dict:
    """Cambia solo cio' che e' diverso da adesso. `moment`: "2027-01-31 20:45", a ora automatica spenta."""
    now = clock()
    if zone in (None, now["zone"]):
        zone = ""
    elif zone not in zones():      # finisce in un comando da amministratore
        raise SetupError("failed")
    if moment:
        try:
            moment = datetime.datetime.strptime(moment, "%Y-%m-%d %H:%M").strftime("%Y-%m-%d %H:%M:00")
        except ValueError as exc:
            raise SetupError("failed") from exc
        auto = False
    ntp = "" if auto is None or auto == now["auto"] or now["auto"] is None else str(auto).lower()
    if zone or ntp or moment:
        done = _run("pkexec", "sh", "-c", CHANGE_CLOCK, "feyora", zone, ntp, moment or "",
                    timeout=PASSWORD_SECONDS)
        if done.returncode:
            logging.warning("Data e ora non cambiate (%s): %s", done.returncode, done.stderr.strip()[:300])
            raise SetupError("cancelled" if done.returncode in (126, 127) else "failed")
    return clock()


# ---------------------------------------------------------------- tastiera
def _keyboard_file() -> str:
    return os.path.join(paths.DATA_DIR, "keyboard")


def _asked_to_session(*arguments) -> str:
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linux_session", "keyboard.sh")
    return " ".join(_run("env", f"FEYORA_DATA_DIR={paths.DATA_DIR}", "sh", script, *arguments).stdout.split())


def keyboard() -> dict:
    """{layout, layouts: [[id, nome]], used}: l'id e' "disposizione variante".

    Fuori da Gamescope (used False) vale gia' la tastiera del desktop.
    """
    current = _asked_to_session()
    layouts = [[f"{layout} {variant}".strip(), name] for layout, variant, name in KEYBOARDS]
    if current and current not in dict(layouts):
        layouts.insert(0, [current, current])
    return {"layout": current, "layouts": layouts,
            "used": bool(os.environ.get("FEYORA_GAMESCOPE_SESSION"))}


def set_keyboard(layout: str) -> None:
    known = {f"{code} {variant}".strip() for code, variant, _name in KEYBOARDS}
    if layout not in known and layout != _asked_to_session("system"):
        raise SetupError("failed")
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    with open(_keyboard_file(), "w", encoding="utf-8") as file:
        file.write(layout + "\n")


# ---------------------------------------------------------------- accessi
def signed_in() -> dict:
    """Se in ogni client c'e' gia' un account. Si guarda che i suoi file esistano, non li si legge."""
    steam = scanner.get_steam_libraries()[0]
    return {"steam": bool(steam and glob.glob(os.path.join(
                glob.escape(steam), "userdata", "*", "config", "localconfig.vdf"))),
            "epic": bool(epic_local.available(scanner._epic_data_dir())),
            "nexus": bool(xbox_library.available())}


def package_work_started() -> bool:
    """Password accettata: il gestore dei pacchetti sta gia' lavorando."""
    return _run("test", "-e", "/var/lib/pacman/db.lck").returncode == 0


