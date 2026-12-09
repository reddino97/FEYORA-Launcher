"""FEYORA adapter for the Magpie 0.13.0 Windows hotkey window."""
from __future__ import annotations

import os
import json
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PureWindowsPath


MAGPIE_HOTKEY_WINDOW = "Magpie_Hotkey"
MAGPIE_SCALING_WINDOW = "Window_Magpie_967EB565-6F73-4E94-AE53-00CC42592A22"
WM_HOTKEY = 0x0312
MAGPIE_SCALE_ACTION = 0  # ShortcutAction::Scale in Magpie 0.13.0
HWND_MESSAGE = -3
HWND_BROADCAST = 0xFFFF
MAGPIE_RELEASES_API = "https://api.github.com/repos/Blinue/Magpie/releases/latest"
MAGPIE_MAX_ARCHIVE = 300 * 1024 * 1024


class MagpieError(RuntimeError):
    """Magpie is missing or could not accept the requested action."""


class MagpieProvider:
    """Controls the installed Magpie app without bundling or changing it.

    The hotkey-window message is based on Magpie 0.13.0 source and is an
    implementation detail, so it must be rechecked when upgrading Magpie.
    """

    def __init__(self):
        if os.name != "nt":
            raise MagpieError("Il provider Magpie e disponibile solo su Windows.")
        import ctypes
        from ctypes import wintypes

        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.ctypes = ctypes
        self.user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND,
                                              wintypes.LPCWSTR, wintypes.LPCWSTR]
        self.user32.FindWindowExW.restype = wintypes.HWND
        self.user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        self.user32.FindWindowW.restype = wintypes.HWND
        self.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                             wintypes.WPARAM, wintypes.LPARAM]
        self.user32.PostMessageW.restype = wintypes.BOOL
        self.user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        self.user32.RegisterWindowMessageW.restype = wintypes.UINT
        self.user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        self.user32.SetForegroundWindow.restype = wintypes.BOOL

    def _hotkey_window(self):
        return self.user32.FindWindowExW(self.ctypes.c_void_p(HWND_MESSAGE), None,
                                         MAGPIE_HOTKEY_WINDOW, None)

    def status(self) -> str:
        if self.is_scaling():
            state = "Scaling attivo"
        elif self._hotkey_window() or self.find_executable():
            state = "Magpie pronto"
        else:
            return "Magpie non trovato"
        try:
            modes, current = self.scaling_modes()
            return f"{state} · Modello: {modes[current]}"
        except MagpieError:
            return state

    def is_scaling(self) -> bool:
        return bool(self.user32.FindWindowW(MAGPIE_SCALING_WINDOW, None))

    def toggle_scaling(self, foreground_hwnd=None) -> None:
        hotkey_window = self._hotkey_window()
        if not hotkey_window:
            exe = self.find_executable()
            if not exe:
                raise MagpieError(
                    "Magpie non trovato. Avvia Magpie 0.13.0 o installalo, poi riprova."
                )
            subprocess.Popen([str(exe), "-t"], close_fds=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                hotkey_window = self._hotkey_window()
                if hotkey_window:
                    break
                time.sleep(0.05)
            if not hotkey_window:
                raise MagpieError(
                    "Magpie e stato avviato ma non espone la finestra hotkey 0.13.0. "
                    "Verifica che la versione sia compatibile e che i due programmi "
                    "abbiano lo stesso livello di privilegi."
                )

        # Source mapping: ShortcutAction::Scale is enum value 0; its handler
        # starts scaling the foreground window, or toggles an active session off.
        if foreground_hwnd and not self.user32.SetForegroundWindow(foreground_hwnd):
            raise MagpieError("Windows non ha restituito il focus al gioco; riprova dal pannello HUD.")
        if foreground_hwnd:
            time.sleep(0.12)
        if not self.user32.PostMessageW(hotkey_window, WM_HOTKEY, MAGPIE_SCALE_ACTION, 0):
            error = self._last_error()
            raise MagpieError(f"Magpie non ha ricevuto il comando di scaling: {error}")

    def open(self) -> None:
        if self._hotkey_window():
            show_message = self.user32.RegisterWindowMessageW("WM_MAGPIE_SHOWME")
            if show_message and self.user32.PostMessageW(HWND_BROADCAST, show_message, 0, 0):
                return
        exe = self.find_executable()
        if not exe:
            raise MagpieError("Magpie non trovato. Avvialo o installalo prima di usarlo da FEYORA.")
        subprocess.Popen([str(exe)], close_fds=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    @staticmethod
    def install_dir() -> Path:
        appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return appdata / "FEYORA" / "components" / "Magpie"

    @classmethod
    def config_path(cls) -> Path:
        """Return the Magpie 0.13 config used by portable or normal installs."""
        exe = cls.find_executable()
        if exe:
            portable = exe.parent / "config" / "config.json"
            if portable.is_file():
                return portable
        local_app_data = Path(os.environ.get("LOCALAPPDATA") or
                              Path.home() / "AppData" / "Local")
        return local_app_data / "Magpie" / "config" / "v5" / "config.json"

    @classmethod
    def scaling_modes(cls) -> tuple[list[str], int]:
        """Read available scaling mode names and the default profile selection."""
        path = cls.config_path()
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MagpieError(f"Impossibile leggere la configurazione di Magpie: {exc}") from exc
        modes = [str(item.get("name", "")).strip()
                 for item in config.get("scalingModes", [])
                 if isinstance(item, dict) and str(item.get("name", "")).strip()]
        profiles = config.get("profiles", [])
        default_profile = next((profile for profile in profiles
                                if isinstance(profile, dict) and not profile.get("pathRule")), None)
        if default_profile is None and profiles and isinstance(profiles[0], dict):
            default_profile = profiles[0]
        current = default_profile.get("scalingMode", 0) if default_profile else 0
        if not modes:
            raise MagpieError("Magpie non ha modelli di scaling disponibili.")
        if not isinstance(current, int) or current < 0 or current >= len(modes):
            current = 0
        return modes, current

    def set_scaling_mode(self, mode_index: int, foreground_hwnd=None) -> str:
        """Select a configured mode, restarting Magpie in the tray to apply it."""
        config_path = self.config_path()
        try:
            config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MagpieError(f"Impossibile leggere la configurazione di Magpie: {exc}") from exc

        modes = [item.get("name", "").strip()
                 for item in config.get("scalingModes", [])
                 if isinstance(item, dict) and isinstance(item.get("name"), str)
                 and item.get("name", "").strip()]
        profiles = config.get("profiles", [])
        if not modes or not profiles or not isinstance(profiles, list):
            raise MagpieError("La configurazione Magpie non contiene profili o modelli validi.")
        profile = next((item for item in profiles
                        if isinstance(item, dict) and not item.get("pathRule")), None)
        if profile is None:
            profile = profiles[0] if isinstance(profiles[0], dict) else None
        if profile is None:
            raise MagpieError("Non è stato trovato il profilo predefinito di Magpie.")

        current = profile.get("scalingMode", 0)
        if not isinstance(current, int) or current < 0 or current >= len(modes):
            current = 0
        if not isinstance(mode_index, int) or mode_index < 0 or mode_index >= len(modes):
            raise MagpieError("Il modello selezionato non è disponibile nella configurazione Magpie.")
        if current == mode_index:
            return modes[mode_index]
        was_running = bool(self._hotkey_window())
        was_scaling = self.is_scaling()

        if was_running:
            quit_message = self.user32.RegisterWindowMessageW("WM_MAGPIE_QUIT")
            if not quit_message or not self.user32.PostMessageW(
                    HWND_BROADCAST, quit_message, 0, 0):
                raise MagpieError("Non riesco a chiudere Magpie per applicare il nuovo modello.")
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and self._hotkey_window():
                time.sleep(0.05)
            if self._hotkey_window():
                raise MagpieError("Magpie è ancora in esecuzione; il modello non è stato modificato.")

        profile["scalingMode"] = mode_index
        temp_path = config_path.with_suffix(config_path.suffix + ".feyora-tmp")
        try:
            temp_path.write_text(json.dumps(config, ensure_ascii=False, indent=4) + "\n",
                                 encoding="utf-8")
            os.replace(temp_path, config_path)
        except OSError as exc:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            if was_running:
                exe = self.find_executable()
                if exe:
                    subprocess.Popen([str(exe), "-t"], close_fds=True,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            raise MagpieError(f"Impossibile salvare il modello Magpie: {exc}") from exc

        if was_running:
            exe = self.find_executable()
            if not exe:
                raise MagpieError("Il modello è stato salvato, ma Magpie.exe non è stato trovato.")
            subprocess.Popen([str(exe), "-t"], close_fds=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and not self._hotkey_window():
                time.sleep(0.05)
            if not self._hotkey_window():
                raise MagpieError("Il modello è stato salvato, ma Magpie non si è riavviato.")
            if was_scaling:
                self.toggle_scaling(foreground_hwnd)
        return modes[mode_index]

    def cycle_scaling_mode(self, foreground_hwnd=None) -> str:
        """Select the next configured mode."""
        modes, current = self.scaling_modes()
        return self.set_scaling_mode((current + 1) % len(modes), foreground_hwnd)

    @classmethod
    def installed_version(cls) -> str | None:
        try:
            return (cls.install_dir() / ".feyora-version").read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    @classmethod
    def latest_release(cls) -> tuple[str, str]:
        request = urllib.request.Request(
            MAGPIE_RELEASES_API,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "FEYORA-Launcher"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                if response.status != 200:
                    raise MagpieError("GitHub non ha restituito la release Magpie.")
                release = json.loads(response.read(2 * 1024 * 1024))
        except MagpieError:
            raise
        except Exception as exc:
            raise MagpieError(f"Controllo aggiornamenti Magpie non riuscito: {exc}") from exc
        version = str(release.get("tag_name", "")).removeprefix("v")
        if not version or release.get("draft") or release.get("prerelease"):
            raise MagpieError("La release stabile di Magpie non è disponibile.")
        asset = next((item for item in release.get("assets", [])
                      if item.get("name") == f"Magpie-v{version}-x64.zip"), None)
        url = str((asset or {}).get("browser_download_url", ""))
        if not url.startswith("https://github.com/Blinue/Magpie/releases/download/") or not url.endswith(".zip"):
            raise MagpieError("Archivio x64 ufficiale Magpie non trovato nella release.")
        size = int(asset.get("size") or 0)
        if size <= 0 or size > MAGPIE_MAX_ARCHIVE:
            raise MagpieError("Dimensione dell'archivio Magpie non valida.")
        return version, url

    @classmethod
    def install_or_update(cls, force: bool = False, progress=None) -> dict:
        if progress is None:
            from download_progress import report as progress
        progress("preparing")
        version, url = cls.latest_release()
        current = cls.installed_version()
        exe = cls.install_dir() / "Magpie.exe"
        if exe.is_file() and not force:
            if current == version:
                return {"installed": True, "updated": False, "installed_now": False, "version": version}
            # Unknown/manual installs are left untouched by the update action.
            if current is None:
                raise MagpieError("Magpie è già presente ma la versione non è gestita da Feyora. Rimuovi o sposta quella cartella prima di installarlo qui.")
        hotkey = cls._find_hotkey_window_readonly()
        if hotkey:
            raise MagpieError("Chiudi Magpie prima di aggiornarlo da Feyora.")

        target = cls.install_dir()
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="magpie-download-", dir=target.parent))
        backup = target.with_name("Magpie.previous")
        archive_path = staging / "magpie.zip"
        unpacked = staging / "unpacked"
        unpacked.mkdir()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "FEYORA-Launcher"})
            with urllib.request.urlopen(request, timeout=30) as response, archive_path.open("wb") as archive:
                final_url = response.geturl()
                final = urllib.parse.urlparse(final_url)
                if final.scheme != "https" or final.hostname not in {
                    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
                }:
                    raise MagpieError("Il download è stato reindirizzato fuori da GitHub.")
                downloaded = 0
                total = int(response.headers.get("Content-Length") or 0)
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAGPIE_MAX_ARCHIVE:
                        raise MagpieError("L'archivio Magpie supera il limite consentito.")
                    archive.write(chunk)
                    progress("downloading", downloaded, total)
            progress("installing")
            try:
                with zipfile.ZipFile(archive_path) as bundle:
                    total_unpacked = 0
                    for entry in bundle.infolist():
                        path = PureWindowsPath(entry.filename)
                        parts = entry.filename.replace("\\", "/").split("/")
                        if path.is_absolute() or path.drive or ".." in parts or entry.filename.startswith(("/", "\\")):
                            raise MagpieError("Archivio Magpie non valido: percorso non consentito.")
                        total_unpacked += entry.file_size
                        if total_unpacked > 800 * 1024 * 1024:
                            raise MagpieError("L'archivio Magpie supera il limite di estrazione.")
                    bundle.extractall(unpacked)
            except zipfile.BadZipFile as exc:
                raise MagpieError("Il download Magpie non è un archivio ZIP valido.") from exc
            exe_source = next(unpacked.rglob("Magpie.exe"), None)
            if not exe_source:
                raise MagpieError("Nell'archivio ufficiale non è stato trovato Magpie.exe.")
            payload = exe_source.parent
            (payload / ".feyora-version").write_text(version, encoding="utf-8")
            if backup.exists():
                shutil.rmtree(backup)
            if target.exists():
                target.replace(backup)
            try:
                payload.replace(target)
            except Exception:
                if backup.exists() and not target.exists():
                    backup.replace(target)
                raise
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            return {"installed": True, "updated": current is not None,
                    "installed_now": current is None, "version": version}
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    @staticmethod
    def _find_hotkey_window_readonly() -> bool:
        if os.name != "nt":
            return False
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND,
                                         wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowExW.restype = wintypes.HWND
        return bool(user32.FindWindowExW(ctypes.c_void_p(HWND_MESSAGE), None,
                                        MAGPIE_HOTKEY_WINDOW, None))

    @staticmethod
    def find_executable() -> Path | None:
        candidates = []
        candidates.append(MagpieProvider.install_dir() / "Magpie.exe")
        path_entry = os.environ.get("FEYORA_MAGPIE_EXE")
        if path_entry:
            candidates.append(Path(path_entry))
        for program_dir in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                            os.environ.get("LOCALAPPDATA")):
            if program_dir:
                base = Path(program_dir)
                candidates.extend((base / "Magpie" / "Magpie.exe",
                                  base / "Programs" / "Magpie" / "Magpie.exe"))
        downloads = Path.home() / "Downloads"
        candidates.extend((downloads / "Magpie" / "Magpie.exe",
                           downloads / "Magpie-0.13.0" / "Magpie.exe"))
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()

        try:
            import winreg
            app_path = r"Software\Microsoft\Windows\CurrentVersion\App Paths\Magpie.exe"
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, app_path) as key:
                        value, _ = winreg.QueryValueEx(key, None)
                    exe = Path(value.strip('"'))
                    if exe.is_file():
                        return exe
                except OSError:
                    continue
        except (ImportError, OSError):
            pass
        return None

    @staticmethod
    def _last_error() -> str:
        import ctypes
        code = ctypes.get_last_error()
        return f"errore Windows {code}" if code else "controlla che Magpie sia ancora aperto"
