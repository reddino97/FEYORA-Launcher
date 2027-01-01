"""Accensione in FEYORA: gli script eseguiti davvero, con comandi di sistema finti."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import game_mode
import session
from gamescope_media import OverlayError
from gamescope_system import GameSystem

SCRIPTS = Path(game_mode.__file__).parent / "linux_session"


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bash"), "solo Linux")
class ScriptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.bin, self.runtime = self.folder / "bin", self.folder / "run"
        self.state = self.folder / "share/FEYORA/console"
        for path in (self.bin, self.runtime, self.state):
            path.mkdir(parents=True)
        self.log = self.folder / "comandi"
        for name in ("notify-send", "sleep", "steam"):
            self.fake(name)
        self.fake("pgrep", "exit 1")
        self.fake("systemctl", '[ "$2" != show-environment ] || printf "%s\\n" '
                  '"XDG_DATA_DIRS=/flatpak" "HOME=/altrove" "WAYLAND_DISPLAY=wayland-0"')
        self.fake("gnome-session", 'echo "desktop $XDG_CURRENT_DESKTOP [$FEYORA_GAMEMODE]" '
                  '>> "$HOME/comandi"')
        self.environment = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.folder),
            "XDG_DATA_HOME": str(self.folder / "share"), "XDG_RUNTIME_DIR": str(self.runtime),
            "XDG_CURRENT_DESKTOP": "FEYORA-Gamescope:GNOME", "XDG_SESSION_ID": "5"}

    def fake(self, name, body=""):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.log}"\n{body}\n')
        path.chmod(0o755)

    def called(self, name):
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line for line in lines if line.split()[0] == name]

    def start(self, *command, **environment):
        (self.state / "command").write_bytes(b"".join(item.encode() + b"\0" for item in command))
        process = subprocess.Popen(["bash", str(SCRIPTS / "console-session.sh")],
                                   env={**self.environment, **environment})
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def request(self, text):
        return f'echo {text} > "$XDG_RUNTIME_DIR/feyora-gamemode/request"'

    def test_feyora_drives_the_screen_and_the_desktop_opens_in_the_same_login(self):
        (self.state / "monitor").write_text("DP-3 1920 1080 200\n")
        output = self.folder / "ambiente"
        self.fake("guscio", 'exec bash -c "$3"')        # la shell di accesso dell'utente
        process = self.start("sh", "-c", f"env > {output}; {self.request('ready')}; "
                             + self.request("desktop"), SHELL=str(self.bin / "guscio"))
        self.assertEqual(process.wait(20), 0)
        found = dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)
        self.assertEqual([found[f"FEYORA_{name}"] for name in (
            "GAMEMODE", "GAMEMODE_ALONE", "GAMEMODE_MONITOR", "GAMESCOPE_BACKEND")],
            ["1", "1", "DP-3 1920 1080 200", "drm"])
        self.assertEqual((found["XDG_DATA_DIRS"], found["HOME"]), ("/flatpak", str(self.folder)))
        self.assertNotIn("WAYLAND_DISPLAY", found)
        self.assertEqual(len(self.called("guscio")), 1)
        self.assertEqual(self.called("desktop"), ["desktop GNOME []"])
        self.assertEqual(self.called("notify-send"), [])
        self.assertEqual((self.state / "failures").read_text(), "0\n")

    def test_gnome_is_chosen_for_one_start_only(self):
        (self.state / "next").write_text("gnome\n")
        command = ("sh", "-c", f"echo feyora >> {self.log}; {self.request('ready')}")
        self.assertEqual(self.start(*command).wait(20), 0)
        self.assertEqual((len(self.called("desktop")), self.called("feyora")), (1, []))
        self.assertFalse((self.state / "next").exists())
        self.assertEqual(self.start(*command).wait(20), 0)
        self.assertEqual(len(self.called("feyora")), 1)

    def test_two_failed_starts_open_gnome(self):
        self.assertEqual(self.start("sh", "-c", f"echo feyora >> {self.log}; exit 1").wait(20), 0)
        self.assertEqual((len(self.called("feyora")), len(self.called("desktop"))), (2, 1))

    def test_a_computer_switched_off_while_blocked_counts_as_a_failed_start(self):
        (self.state / "failures").write_text("2\n")
        self.assertEqual(self.start("sh", "-c", f"echo feyora >> {self.log}").wait(20), 0)
        self.assertEqual((self.called("feyora"), len(self.called("desktop"))), ([], 1))

    def test_a_feyora_that_never_appears_is_closed(self):
        (self.state / "failures").write_text("1\n")
        process = self.start(sys.executable, "-c", "import time; time.sleep(60)",
                             FEYORA_SESSION_PATIENCE="1")
        self.assertEqual(process.wait(20), 0)
        self.assertEqual(len(self.called("desktop")), 1)

    def test_a_removed_feyora_opens_gnome_at_once(self):
        self.fake("flatpak", "exit 1")
        self.assertEqual(self.start("flatpak", "org.feyora.Launcher").wait(20), 0)
        self.assertEqual(len(self.called("desktop")), 1)

    def test_the_flatpak_is_found_again_after_an_update(self):
        launcher = self.folder / "nuova/files/share/feyora/flatpak-gamescope.sh"
        launcher.parent.mkdir(parents=True)
        launcher.write_text(f'#!/bin/sh\necho "feyora $1" >> "{self.log}"\n{self.request("ready")}\n')
        launcher.chmod(0o755)
        self.fake("flatpak", f"echo {self.folder}/nuova")
        self.assertEqual(self.start("flatpak", "org.feyora.Launcher").wait(20), 0)
        self.assertEqual(self.called("feyora"), ["feyora org.feyora.Launcher"])

    def test_portals_open_inside_gamescope_only_without_gnome(self):
        self.fake("gamescope", 'echo "ARGS $*"')
        for alone in ("0", "1"):
            result = subprocess.run(["bash", str(SCRIPTS.parent / "run-gamescope.sh")], env={
                **self.environment, "FEYORA_GAMEMODE": "1", "FEYORA_GAMEMODE_ALONE": alone},
                capture_output=True, text=True, check=True)
            self.assertEqual("dbus-update-activation-environment" in result.stdout, alone == "1")

    def setup_script(self, script, *arguments, automatic="false", fails=""):
        self.fake("busctl", f'case "$*" in *FindUserById*) echo \'o "/utente"\' ;; '
                  f'*get-property*) echo "b {automatic}" ;; *"{fails or "nessuno"}"*) exit 1 ;; esac')
        return subprocess.run(["sh", str(script), *arguments], env={
            **self.environment, "DESTDIR": str(self.folder / "root"), "PKEXEC_UID": "1000"},
            capture_output=True).returncode

    def test_setup_changes_only_its_own_things_and_puts_them_back(self):
        root = self.folder / "root"
        other = root / "usr/share/wayland-sessions/gnome.desktop"
        other.parent.mkdir(parents=True)
        other.write_text("GNOME")
        files = lambda: [path for path in root.rglob("*") if path.is_file()]
        calls = lambda: [line.split("User ", 1)[1] for line in self.called("busctl") if " Set" in line]
        installed = root / "usr/local/lib/feyora-gamemode"
        self.assertEqual(self.setup_script(SCRIPTS / "console-setup.sh"), 0)
        self.assertEqual(calls(), ["SetAutomaticLogin b true", "SetSession s feyora-gamescope"])
        self.assertEqual((root / game_mode.BOOT_ENTRY[1:]).stem, "feyora-gamescope")
        for name in ("session.sh", "close-steam.sh"):
            self.assertTrue(os.access(installed / name, os.X_OK))
        self.assertEqual(self.setup_script(installed / "setup.sh", "remove"), 0)
        self.assertEqual(calls()[2:], ["SetAutomaticLogin b false", "SetSession s gnome"])
        self.assertEqual(files(), [other])
        # L'accesso automatico c'era gia': non si toglie.
        self.setup_script(SCRIPTS / "console-setup.sh", automatic="true")
        self.setup_script(installed / "setup.sh", "remove")
        self.assertEqual(calls()[4:], ["SetSession s feyora-gamescope", "SetSession s gnome"])
        # Se GDM non si puo' impostare non resta niente a meta'.
        self.assertNotEqual(self.setup_script(SCRIPTS / "console-setup.sh",
                                              fails="SetAutomaticLogin b true"), 0)
        self.assertEqual(files(), [other])


class BootTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.entry = os.path.join(folder.name, "feyora.desktop")
        for target, value in (("paths.USER_DIR", folder.name), ("BOOT_ENTRY", self.entry),
                              ("available", lambda: True), ("active", lambda: False)):
            owner, _dot, name = target.rpartition(".")
            item = patch.object(getattr(game_mode, owner) if owner else game_mode, name, value)
            item.start()
            self.addCleanup(item.stop)
        for target, name, value in ((game_mode.host, "which", lambda name: name),
                                    (game_mode.host, "system_path", lambda path: path),
                                    (session, "legacy", lambda: False)):
            item = patch.object(target, name, value)
            item.start()
            self.addCleanup(item.stop)

    def answers(self, *results):
        return patch.object(game_mode.host, "run", side_effect=[
            subprocess.CompletedProcess([], code, output, "") for code, output in results])

    def test_turning_it_on_remembers_the_desktop_and_asks_the_password_once(self):
        with self.answers((0, "gdm.service\n"), (0, "DP-3 1920 1080 200"), (0, "")) as run:
            game_mode.set_boot(True)
        self.assertEqual(run.call_args.args[0], ["pkexec", "sh", f"{SCRIPTS}/console-setup.sh"])
        with open(game_mode._console("monitor"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "DP-3 1920 1080 200\n")
        open(self.entry, "w").close()
        with self.answers() as run:
            game_mode.set_boot(True)            # gia' acceso
        run.assert_not_called()
        game_mode.next_boot("gnome")
        with self.answers((0, "")) as run:
            game_mode.set_boot(False)
        self.assertEqual(run.call_args.args[0][-1], "remove")
        self.assertEqual(game_mode.next_boot(), "")

    def test_the_flatpak_is_remembered_by_name(self):
        with patch.object(game_mode.host, "SANDBOXED", True), self.answers((0, "")), \
                patch.dict(os.environ, {"FLATPAK_ID": "org.feyora.Launcher"}):
            game_mode.remember_desktop()
        with open(game_mode._console("command"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "flatpak\0org.feyora.Launcher\0")

    def test_it_needs_gdm(self):
        with self.answers((0, "sddm.service\n")):
            self.assertFalse(game_mode.boot_available())

    def test_restart_in_gnome_is_forgotten_if_the_restart_fails(self):
        system = object.__new__(GameSystem)
        with patch.object(GameSystem, "power") as power:
            system.reboot_gnome()
            power.assert_called_once_with("reboot")
            self.assertEqual(game_mode.next_boot(), "gnome")
            power.side_effect = OverlayError("failed")
            with self.assertRaises(OverlayError):
                system.reboot_gnome()
            self.assertEqual(game_mode.next_boot(), "")


if __name__ == "__main__":
    unittest.main()
