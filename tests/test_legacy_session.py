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

SCRIPTS = Path(game_mode.__file__).parent / "linux_session"
LINUX = sys.platform.startswith("linux") and shutil.which("bash")


@unittest.skipUnless(LINUX, "solo Linux")
class LegacySessionTests(unittest.TestCase):
    """legacy-session.sh con un Mutter finto, che esegue soltanto il comando."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.bin, self.runtime = self.folder / "bin", self.folder / "run"
        self.state = self.folder / "share/FEYORA/session"
        for path in (self.bin, self.runtime, self.state):
            path.mkdir(parents=True)
        self.log = self.folder / "comandi"
        for name in ("systemctl", "dbus-update-activation-environment", "notify-send"):
            self.fake(name)
        self.fake("mutter", 'shift 3; exec "$@"')
        self.fake("gnome-session", 'echo "desktop $XDG_CURRENT_DESKTOP" >> "$HOME/comandi"')
        self.fake("sleep")
        self.environment = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.folder),
            "XDG_DATA_HOME": str(self.folder / "share"), "XDG_RUNTIME_DIR": str(self.runtime),
            "XDG_CURRENT_DESKTOP": "FEYORA:GNOME", "XDG_SESSION_ID": "5"}

    def fake(self, name, body=""):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.log}"\n{body}\n')
        path.chmod(0o755)

    def called(self, name):
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line for line in lines if line.split()[0] == name]

    def failures(self):
        return (self.state / "failures").read_text().strip()

    def start(self, *command, **environment):
        (self.state / "command").write_bytes(b"".join(item.encode() + b"\0" for item in command))
        process = subprocess.Popen(["bash", str(SCRIPTS / "legacy-session.sh")],
                                   env={**self.environment, **environment})
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def request(self, text):
        return f'echo {text} > "$XDG_RUNTIME_DIR/feyora-gamemode/request"'

    def test_two_failed_starts_open_gnome_in_the_same_login(self):
        self.assertEqual(self.start("false").wait(20), 0)
        self.assertEqual(len(self.called("mutter")), 2)
        self.assertEqual(self.called("desktop"), ["desktop GNOME"])
        self.assertEqual(self.failures(), "0")      # al prossimo accesso si riprova

    def test_a_computer_switched_off_while_blocked_counts_as_a_failed_start(self):
        (self.state / "failures").write_text("2\n")
        self.assertEqual(self.start("true").wait(10), 0)
        self.assertEqual(self.called("mutter"), [])
        self.assertEqual(len(self.called("gnome-session")), 1)

    def test_a_feyora_that_never_appears_is_closed(self):
        (self.state / "failures").write_text("1\n")
        process = self.start(sys.executable, "-c", "import time; time.sleep(60)",
                             FEYORA_SESSION_PATIENCE="1")
        self.assertEqual(process.wait(20), 0)
        self.assertEqual(len(self.called("mutter")), 1)
        self.assertEqual(len(self.called("gnome-session")), 1)

    def test_closing_feyora_goes_back_to_the_login_screen(self):
        self.assertEqual(self.start("sh", "-c", self.request("ready")).wait(10), 0)
        self.assertEqual(self.called("gnome-session"), [])
        self.assertEqual(self.failures(), "0")

    def test_going_back_to_the_desktop_opens_gnome(self):
        self.assertEqual(self.start("sh", "-c", self.request("ready") + "; "
                                    + self.request("desktop")).wait(10), 0)
        self.assertEqual(self.called("desktop"), ["desktop GNOME"])
        self.assertEqual(self.called("notify-send"), [])

    def test_the_flatpak_gets_the_environment_of_the_session(self):
        self.fake("flatpak", self.request("ready"))
        self.assertEqual(self.start("flatpak", "org.feyora.Legacy").wait(10), 0)
        shared = self.runtime / "app/org.feyora.Legacy/feyora-session"
        self.assertEqual(self.called("flatpak"), [
            "flatpak run --env=FEYORA_GAMEMODE=1 --env=XDG_SESSION_ID=5 "
            f"--env=FEYORA_HOST_ENVIRONMENT={shared} org.feyora.Legacy"])
        self.assertEqual(shared.stat().st_mode & 0o777, 0o600)
        found = shared.read_bytes().split(b"\0")
        self.assertIn(b"FEYORA_LEGACY=1", found)
        self.assertIn(b"WAYLAND_DISPLAY=", found)

    def test_setup_adds_and_removes_only_its_own_files(self):
        root = self.folder / "root"
        other = root / "usr/share/wayland-sessions/gnome.desktop"
        other.parent.mkdir(parents=True)
        other.write_text("GNOME")
        run = lambda script, *arguments: subprocess.run(
            ["sh", str(script), *arguments], env={**self.environment, "DESTDIR": str(root)},
            check=True)
        run(SCRIPTS / "legacy-setup.sh")
        entry = root / game_mode.ENTRY[1:]
        self.assertEqual(entry.read_text().splitlines()[0], game_mode.ENTRY_VERSION)
        installed = root / "usr/local/lib/feyora"
        self.assertEqual((installed / "session.sh").read_bytes(),
                         (SCRIPTS / "legacy-session.sh").read_bytes())
        self.assertTrue(os.access(installed / "session.sh", os.X_OK))
        run(installed / "setup.sh", "remove")
        self.assertEqual([path for path in root.rglob("*") if path.is_file()], [other])


@unittest.skipUnless(LINUX, "solo Linux")
@patch.dict(os.environ, {"FEYORA_LEGACY": "1", "FEYORA_GAMEMODE": ""})
class LegacyGameModeTests(unittest.TestCase):
    def test_entering_installs_the_session_and_remembers_what_to_open(self):
        outputs = [subprocess.CompletedProcess([], code, "", "") for code in (0, 0)]
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(game_mode.paths, "USER_DIR", folder), \
                patch.object(game_mode.host, "which", return_value="/usr/bin/x"), \
                patch.object(game_mode.host, "SANDBOXED", True), \
                patch.dict(os.environ, {"FLATPAK_ID": "org.feyora.Legacy"}), \
                patch.object(game_mode.host, "run", side_effect=outputs) as run:
            game_mode.enter(42)
            self.assertEqual((Path(folder) / "session/command").read_bytes(),
                             b"flatpak\0org.feyora.Legacy\0")
        self.assertEqual(run.call_args.args[0], ["pkexec", "sh", f"{SCRIPTS}/legacy-setup.sh"])


if __name__ == "__main__":
    unittest.main()
