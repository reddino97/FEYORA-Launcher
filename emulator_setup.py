"""Prima configurazione automatica di DuckStation e PCSX2 su Linux.

Controller, risoluzione adatta allo schermo, cartelle dei giochi e procedura guidata
saltata. Si toccano solo impostazioni ancora predefinite: quello che l'utente ha gia'
scelto nell'emulatore resta com'e', e prima della prima modifica si conserva una copia
del file. I BIOS restano a carico dell'utente.
"""
from __future__ import annotations

import glob
import logging
import math
import os
import shutil
import tempfile

import emulators_linux
import host

BACKUP_SUFFIX = ".prima-di-feyora"
MARKER = ("FEYORA", "Configured")       # l'emulatore conserva le sezioni che non conosce

# I nomi SDL valgono per quasi tutti i controller, anche collegati piu' tardi:
# SDL-0 e' il primo. DuckStation e PCSX2 chiamano in modo diverso solo i quattro tasti.
_PAD = {
    "Up": "DPadUp", "Right": "DPadRight", "Down": "DPadDown", "Left": "DPadLeft",
    "Select": "Back", "Start": "Start", "L1": "LeftShoulder", "R1": "RightShoulder",
    "L2": "+LeftTrigger", "R2": "+RightTrigger", "L3": "LeftStick", "R3": "RightStick",
    "LUp": "-LeftY", "LRight": "+LeftX", "LDown": "+LeftY", "LLeft": "-LeftX",
    "RUp": "-RightY", "RRight": "+RightX", "RDown": "+RightY", "RLeft": "-RightX",
    "LargeMotor": "LargeMotor", "SmallMotor": "SmallMotor",
}
_FACE = {
    "duckstation": {"Cross": "A", "Circle": "B", "Square": "X", "Triangle": "Y"},
    "pcsx2": {"Cross": "FaceSouth", "Circle": "FaceEast",
              "Square": "FaceWest", "Triangle": "FaceNorth"},
}
PAD_TYPE = {"duckstation": "AnalogController", "pcsx2": "DualShock2"}
# L3 + R3 insieme: non e' una combinazione dell'overlay di FEYORA.
PAUSE_MENU = "SDL-0/LeftStick & SDL-0/RightStick"

# Quello che l'emulatore scriverebbe da solo creando il file: senza, la tastiera non risponde.
_KEYBOARD = {
    "Triangle": "I", "Circle": "L", "Cross": "K", "Square": "J", "Select": "Backspace",
    "L1": "Q", "R1": "E", "L2": "1", "R2": "3", "L3": "2", "R3": "4",
    "LUp": "W", "LRight": "D", "LDown": "S", "LLeft": "A",
    "RUp": "T", "RRight": "H", "RDown": "G", "RLeft": "F",
}
_KEYBOARD_OWN = {
    "duckstation": {"Up": "UpArrow", "Right": "RightArrow", "Down": "DownArrow",
                    "Left": "LeftArrow", "Start": "Enter"},
    "pcsx2": {"Up": "Up", "Right": "Right", "Down": "Down", "Left": "Left", "Start": "Return"},
}
_HOTKEYS = {
    "duckstation": {
        "FastForward": "Keyboard/Tab", "TogglePause": "Keyboard/Space",
        "ToggleFullscreen": "Keyboard/F11", "Screenshot": "Keyboard/F10",
        "OpenPauseMenu": "Keyboard/Escape", "LoadSelectedSaveState": "Keyboard/F1",
        "SaveSelectedSaveState": "Keyboard/F2", "SelectPreviousSaveStateSlot": "Keyboard/F3",
        "SelectNextSaveStateSlot": "Keyboard/F4",
    },
    "pcsx2": {
        "ToggleFullscreen": "Keyboard/Alt & Keyboard/Return", "CycleAspectRatio": "Keyboard/F6",
        "CycleInterlaceMode": "Keyboard/F5", "ToggleMipmapMode": "Keyboard/Insert",
        "Screenshot": "Keyboard/F8", "ToggleSoftwareRendering": "Keyboard/F9",
        "ZoomIn": "Keyboard/Control & Keyboard/Plus",
        "ZoomOut": "Keyboard/Control & Keyboard/Minus",
        "InputRecToggleMode": "Keyboard/Shift & Keyboard/R",
        "LoadStateFromSlot": "Keyboard/F3", "SaveStateToSlot": "Keyboard/F1",
        "NextSaveStateSlot": "Keyboard/F2",
        "PreviousSaveStateSlot": "Keyboard/Shift & Keyboard/F2",
        "OpenPauseMenu": "Keyboard/Escape", "ToggleFrameLimit": "Keyboard/F4",
        "TogglePause": "Keyboard/Space", "ToggleSlowMotion": "Keyboard/Shift & Keyboard/Backtab",
        "ToggleTurbo": "Keyboard/Tab", "HoldTurbo": "Keyboard/Period",
    },
}


class Ini:
    """Un file .ini modificato riga per riga: il resto, ripetizioni comprese, non cambia."""

    def __init__(self, text=""):
        self.lines = text.splitlines()

    def __str__(self):
        return "\n".join(self.lines) + "\n" if self.lines else ""

    def _entries(self, section):
        """(indice, chiave, valore) di una sezione; la chiave e' "" sulle altre righe."""
        inside = False
        for index, line in enumerate(self.lines):
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                inside = line[1:-1].strip().casefold() == section.casefold()
                if inside:
                    yield index, "", ""
            elif inside and line and line[0] not in ";#":
                key, separator, value = line.partition("=")
                yield index, key.strip() if separator else "", value.strip()

    def all(self, section, key):
        return [value for _index, name, value in self._entries(section)
                if name.casefold() == key.casefold()]

    def get(self, section, key, default=""):
        return next(iter(self.all(section, key)), default)

    def has(self, section, key=None):
        return bool(self.all(section, key) if key else list(self._entries(section)))

    def add(self, section, key, value):
        """Aggiunge un valore, accanto a quelli che la chiave ha gia'."""
        entries = list(self._entries(section))
        if not entries:
            if self.lines and self.lines[-1].strip():
                self.lines.append("")
            self.lines += [f"[{section}]", f"{key} = {value}"]
            return
        same = [index for index, name, _value in entries if name.casefold() == key.casefold()]
        self.lines.insert((same or [entries[-1][0]])[-1] + 1, f"{key} = {value}")

    def set(self, section, key, value):
        same = [index for index, name, _value in self._entries(section)
                if name.casefold() == key.casefold()]
        if not same:
            self.add(section, key, value)
            return
        self.lines[same[0]] = f"{key} = {value}"
        for index in reversed(same[1:]):
            del self.lines[index]


# ------------------------------------------------------------------ schermo

def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def screen_height(root="/sys/class/drm"):
    """Altezza nativa dello schermo acceso piu' grande; 1080 se non si riesce a leggere."""
    heights = []
    for connector in glob.glob(os.path.join(root, "card*-*")):
        if _read(os.path.join(connector, "enabled")).strip() != "enabled":
            continue
        # La prima modalita' e' quella nativa. Si usa il lato corto: alcuni palmari
        # hanno lo schermo montato in verticale.
        size = _read(os.path.join(connector, "modes")).partition("\n")[0].rstrip("i").split("x")
        if len(size) == 2 and all(part.isdigit() for part in size):
            heights.append(min(map(int, size)))
    return max(heights, default=1080)


def strong_graphics(root="/sys/class/drm"):
    """Vero con una scheda grafica dedicata: NVIDIA, o AMD con almeno 3 GB propri."""
    for device in glob.glob(os.path.join(root, "card*", "device")):
        if _read(os.path.join(device, "vendor")).strip() == "0x10de":
            return True
        memory = _read(os.path.join(device, "mem_info_vram_total")).strip()
        if memory.isdigit() and int(memory) >= 3 * 1024 ** 3:
            return True
    return False


def resolution_scale(emulator, height, strong):
    """Quante volte la risoluzione originale serve per riempire lo schermo."""
    if emulator == "duckstation":       # 240 righe; leggero per qualunque scheda
        return max(1, min(9, math.ceil(height / 240)))
    scale = max(1, min(6, round(height / 360)))
    return scale if strong else min(scale, 2)


# ------------------------------------------------------------------ configurazione

def settings_file(emulator, installed):
    data = os.path.dirname(emulators_linux.system_directory(emulator, installed))
    return os.path.join(data, "settings.ini" if emulator == "duckstation"
                        else os.path.join("inis", "PCSX2.ini"))


def _is_new(emulator, ini):
    """Vero finche' l'utente non ha finito la procedura guidata dell'emulatore."""
    section = "Main" if emulator == "duckstation" else "UI"
    wizard = ini.get(section, "SetupWizardIncomplete").casefold()
    if wizard:
        return wizard in ("true", "1", "yes", "on")
    if emulator == "duckstation":
        return not ini.has(section, "SettingsVersion")
    # PCSX2 scrive tutto alla prima apertura: un file senza la voce e' di una versione vecchia.
    return not ini.lines


def _bindings(emulator):
    return {key: f"SDL-0/{name}" for key, name in {**_PAD, **_FACE[emulator]}.items()}


def _add_controller(emulator, ini):
    kind = ini.get("Pad1", "Type", PAD_TYPE[emulator])
    bindings = _bindings(emulator)
    chosen = [value for key in bindings for value in ini.all("Pad1", key)
              if value and not value.startswith("Keyboard/")]
    if chosen or kind != PAD_TYPE[emulator]:
        return                          # l'utente ha gia' scelto un controller
    ini.set("Pad1", "Type", kind)
    for key, value in bindings.items():
        ini.add("Pad1", key, value)     # la tastiera resta valida
    if not any("SDL-" in value for value in ini.all("Hotkeys", "OpenPauseMenu")):
        ini.add("Hotkeys", "OpenPauseMenu", PAUSE_MENU)


def _add_folder(ini, folder):
    known = ini.all("GameList", "RecursivePaths") + ini.all("GameList", "Paths")
    if folder and os.path.realpath(folder) not in map(os.path.realpath, known):
        ini.add("GameList", "RecursivePaths", folder)


def _first_setup(emulator, ini, installed, height, strong):
    if not ini.has("Pad1"):
        for key, name in {**_KEYBOARD, **_KEYBOARD_OWN[emulator]}.items():
            ini.set("Pad1", key, f"Keyboard/{name}")
    if not ini.has("Hotkeys"):
        for key, value in _HOTKEYS[emulator].items():
            ini.set("Hotkeys", key, value)
    if emulator == "duckstation":
        ini.set("Main", "SetupWizardIncomplete", "false")
        # Altrimenti ogni avvio si ferma a proporre una voce nel menu delle applicazioni.
        ini.set("Main", "NoDesktopFile", "true")
        graphics, key = "GPU", "ResolutionScale"
    else:
        ini.set("UI", "SettingsVersion", "1")
        ini.set("UI", "SetupWizardIncomplete", "false")
        if not ini.has("EmuCore/Speedhacks", "vuThread") and (os.cpu_count() or 1) >= 4:
            ini.set("EmuCore/Speedhacks", "vuThread", "true")
        graphics, key = "EmuCore/GS", "upscale_multiplier"
    if installed.kind == emulators_linux.FEYORA:
        ini.set("AutoUpdater", "CheckAtStartup", "false")       # aggiorna FEYORA
    if ini.get(graphics, key, "1") in ("", "1", "1.0", "1.000000"):
        ini.set(graphics, key, str(resolution_scale(emulator, height, strong)))


def _is_open(emulator):
    """L'emulatore aperto riscriverebbe il file all'uscita, cancellando le modifiche."""
    programs = emulators_linux.SPECS[emulator].programs
    for process in host.psutil.process_iter(["pid", "exe", "cmdline"]):
        info = process.info
        names = [info["exe"] or "", *(info["cmdline"] or [])[:1]]
        if any(os.path.basename(name) in programs for name in names):
            return True
    return False


def _write(path, text):
    path = os.path.realpath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".feyora-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="surrogateescape") as file:
            file.write(text)
        if os.path.exists(path):
            shutil.copymode(path, temporary)
            if not os.path.exists(path + BACKUP_SUFFIX):
                shutil.copy2(path, path + BACKUP_SUFFIX)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def configure(emulator, installed, games_dir="", new_folder=False):
    """Prepara l'emulatore. Si puo' ripetere: dopo la prima volta non cambia piu' niente.

    new_folder: l'utente ha appena scelto games_dir in FEYORA, quindi va aggiunta comunque.
    """
    if emulator not in PAD_TYPE or not installed:
        return False
    try:
        path = settings_file(emulator, installed)
        try:
            with open(path, encoding="utf-8-sig", errors="surrogateescape", newline="") as file:
                before = file.read()
        except FileNotFoundError:
            before = ""
        ini = Ini(before)
        unchanged = str(ini)
        new = _is_new(emulator, ini)
        if new:
            _first_setup(emulator, ini, installed, screen_height(), strong_graphics())
        if new or not ini.has(*MARKER):
            _add_controller(emulator, ini)
            ini.set(*MARKER, "true")
        if new or new_folder:
            _add_folder(ini, games_dir)
        if str(ini) == unchanged or _is_open(emulator):
            return False
        _write(path, str(ini))
        return True
    except OSError as exc:
        # Senza questa comodita' l'emulatore si avvia lo stesso.
        logging.warning("Configurazione automatica di %s non riuscita: %s", emulator, exc)
        return False
