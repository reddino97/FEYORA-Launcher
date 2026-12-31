"""Modalita' gioco: script di sessione eseguiti davvero, con comandi di sistema finti."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import game_mode

SCRIPTS = Path(game_mode.__file__).parent / "linux_session"


class CommandTests(unittest.TestCase):
    def answers(self, *codes, installed=True):
        """Risultati finti dei comandi, nell'ordine; il primo dice se il servizio c'e'."""
        outputs = [subprocess.CompletedProcess([], 0, game_mode.VERSION if installed else "", "")]
        outputs += [subprocess.CompletedProcess([], code, "", "") for code in codes]
        return patch.object(game_mode.host, "run", side_effect=outputs)

    def setUp(self):
        for name, value in (("available", True), ("active", False)):
            item = patch.object(game_mode, name, return_value=value)
            item.start()
            self.addCleanup(item.stop)

    def test_password_is_asked_only_the_first_time(self):
        with self.answers(0, installed=False) as run, self.assertRaises(StopIteration):
            game_mode.enter()
        self.assertEqual(run.call_args_list[1].args[0],
                         ["pkexec", "sh", f"{SCRIPTS}/setup.sh"])
        with self.answers(0) as run:
            game_mode.enter(42)
        self.assertEqual(run.call_args.args[0][:3], ["sh", f"{SCRIPTS}/start.sh", "42"])

    def test_refused_password_and_failed_start_have_their_own_message(self):
        with self.answers(126, installed=False), self.assertLogs(level="WARNING"), \
                self.assertRaisesRegex(game_mode.GameModeError, "gamemode_cancelled"):
            game_mode.enter()
        with self.answers(1), self.assertLogs(level="WARNING"), \
                self.assertRaisesRegex(game_mode.GameModeError, "gamemode_failed"):
            game_mode.enter()

    def test_service_version_matches_the_installer(self):
        self.assertIn(f"<<'EOF'\n{game_mode.VERSION}\n[Unit]",
                      (SCRIPTS / "setup.sh").read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("node"), "serve node")
    def test_permissions_cover_only_the_own_session_and_the_eac_reboot(self):
        setup = (SCRIPTS / "setup.sh").read_text(encoding="utf-8")
        rules = setup.split("cat > \"$RULE\" <<'EOF'\n")[1].split("\nEOF\n")[0]
        execute, units = "org.freedesktop.policykit.exec", "org.freedesktop.systemd1.manage-units"
        eac = {"program": "/usr/bin/eac-setup", "command_line": "/usr/bin/eac-setup boot"}
        own = {"unit": "feyora-gamemode@anna.service", "verb": "start"}
        cases = [
            (execute, eac, True, True),
            (execute, eac, False, False),       # da un altro computer
            (execute, {**eac, "command_line": "/usr/bin/eac-setup"}, True, False),
            (execute, {**eac, "command_line": "/usr/bin/eac-setup -y"}, True, False),
            (execute, {**eac, "program": "/tmp/eac-setup"}, True, False),
            (units, eac, True, False),
            (units, own, True, True),
            (units, {**own, "unit": "feyora-gamemode@luca.service"}, True, False),
            (units, {**own, "verb": "restart"}, True, False)]
        script = f"""
const rules = [], polkit = {{Result: {{YES: "yes"}}, addRule: rule => rules.push(rule)}};
{rules}
console.log(JSON.stringify({json.dumps(cases)}.map(([id, details, local]) =>
    rules.some(rule => rule({{id, lookup: name => details[name]}},
                            {{user: "anna", local}}) === "yes"))));"""
        found = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(found.stdout), [case[3] for case in cases])

    def test_flatpak_starts_gamescope_without_the_sandbox_service(self):
        with patch.object(game_mode.host, "SANDBOXED", True), \
                patch.dict(os.environ, {"FLATPAK_ID": "org.feyora.Launcher"}):
            command = game_mode._command()
        self.assertTrue(command[0].endswith("/flatpak-gamescope.sh"))
        self.assertNotIn("flatpak", command)


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bash"), "solo Linux")
class SessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.bin, self.runtime = self.folder / "bin", self.folder / "run"
        self.bin.mkdir()
        self.runtime.mkdir()
        self.log = self.folder / "comandi"
        for name in ("systemctl", "loginctl", "steam", "gnome-session-inhibit", "notify-send",
                     "xrandr"):
            self.fake(name)
        self.fake("systemctl", '[ "$2" != is-active ]')
        (self.bin / "pgrep").write_text("#!/bin/sh\nexit 1\n")     # Steam non e' aperto
        (self.bin / "pgrep").chmod(0o755)
        self.environment = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.folder),
            "XDG_RUNTIME_DIR": str(self.runtime), "DISPLAY": ":9", "WAYLAND_DISPLAY": "wayland-9",
            "XDG_SESSION_ID": "7", "GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", "LANG": "it_IT.UTF-8",
            "FEYORA_DATA_DIR": "/dati", "FEYORA_DESKTOP_MONITOR": "DP-3 1920 1080 200"}

    def fake(self, name, body=""):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.log}"\n{body}\n')
        path.chmod(0o755)

    def called(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def start(self, *command):
        subprocess.run(["sh", str(SCRIPTS / "start.sh"), "0", *command], env=self.environment,
                       check=True, timeout=10)

    def session(self, *command):
        self.start(*command)
        process = subprocess.Popen(
            ["bash", str(self.runtime / "feyora-gamemode/session.sh")], env={
                "PATH": self.environment["PATH"], "HOME": str(self.folder),
                "XDG_RUNTIME_DIR": str(self.runtime), "XDG_SESSION_ID": "12"})
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        return process

    def test_start_saves_the_command_and_asks_only_for_its_own_service(self):
        self.start("echo", "due parole")
        user = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(self.called(), [
            f"systemctl --quiet is-active feyora-gamemode@{user}.service",
            f"systemctl start feyora-gamemode@{user}.service"])
        self.assertEqual((self.runtime / "feyora-gamemode/command").read_bytes(),
                         b"echo\0due parole\0")

    def test_start_goes_back_to_a_session_that_is_already_open(self):
        self.fake("systemctl")
        self.fake("loginctl", '[ "$1" = activate ] || echo "12 1000 io seat0 99 user tty8 no -"')
        self.start("true")
        self.assertIn("loginctl activate 12", self.called())
        self.assertFalse((self.runtime / "feyora-gamemode").exists())

    def test_feyora_gets_the_desktop_environment_without_its_screen(self):
        output = self.folder / "ambiente"
        self.assertEqual(self.session("sh", "-c", f"env > {output}").wait(10), 0)
        found = dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)
        self.assertEqual(found["LANG"], "it_IT.UTF-8")
        self.assertEqual(found["FEYORA_DATA_DIR"], "/dati")
        self.assertEqual(found["XDG_SESSION_ID"], "12")
        self.assertEqual((found["FEYORA_GAMEMODE"], found["FEYORA_GAMESCOPE_BACKEND"]),
                         ("1", "drm"))
        self.assertEqual(found["FEYORA_GAMEMODE_MONITOR"], "DP-3 1920 1080 200")
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "GAMESCOPE_WAYLAND_DISPLAY"):
            self.assertNotIn(name, found)

    def test_requests_run_from_the_active_session(self):
        process = self.session("sleep", "20")
        request = self.runtime / "feyora-gamemode/request"
        with patch.dict(os.environ, self.environment):
            for _ in range(100):
                if request.exists():
                    break
                time.sleep(0.05)
            game_mode.request("suspend")
            game_mode.request("rm")         # sconosciuta: ignorata
        for _ in range(60):
            if "systemctl suspend" in self.called():
                break
            time.sleep(0.05)
        self.assertIn("systemctl suspend", self.called())
        self.assertFalse(any("rm" in line.split() for line in self.called()))
        process.terminate()                 # come "systemctl stop"
        self.assertNotEqual(process.wait(10), None)

    def test_early_failure_is_reported_on_the_desktop(self):
        self.assertEqual(self.session("false").wait(10), 1)
        self.assertTrue(any(line.startswith("notify-send") for line in self.called()))

    def test_monitor_names_match_the_kernel(self):
        outputs = {
            "DP-3 connected primary 2560x1440+1920+0 (normal) 600mm x 340mm\n"
            "   2560x1440     60.00 + 143.97*\n"
            "HDMI-1 connected 1920x1080+0+0 (normal)\n   1920x1080     59.96*+\n":
                "DP-3 2560 1440 144",
            "eDP-1 connected (normal left)\nHDMI-1 connected 1920x1080+0+0 (normal)\n"
            "   1920x1080     59.96*+\nDP-1 connected 800x600+0+0\n   800x600  75*\n":
                "HDMI-A-1 1920 1080 60",
            "HDMI-A-1 connected primary 1920x1080+0+0\n   1920x1080  119.88*\n":
                "HDMI-A-1 1920 1080 120",
            "Screen 0: minimum 16 x 16\n": ""}
        for output, expected in outputs.items():
            with self.subTest(expected):
                self.fake("xrandr", f"cat <<'END'\n{output}END")
                found = subprocess.run(["sh", str(SCRIPTS / "monitor.sh")], env=self.environment,
                                       capture_output=True, text=True, check=True)
                self.assertEqual(found.stdout.strip(), expected)

    def test_gamescope_drives_the_monitor_only_in_game_mode(self):
        self.fake("gamescope", 'echo "ARGS $*"')
        result = subprocess.run(
            ["bash", str(SCRIPTS.parent / "run-gamescope.sh")], env={
                **self.environment, "FEYORA_GAMEMODE": "1", "FEYORA_GAMESCOPE_BACKEND": "drm",
                "FEYORA_GAMEMODE_MONITOR": "DP-3 1920 1080 200"},
            capture_output=True, text=True, check=True)
        self.assertIn("ARGS --backend drm --hide-cursor-delay 3000 -O DP-3 -W 1920 -H 1080 "
                      "-w 1920 -h 1080 -r 200 -- env WAYLAND_DISPLAY= ", result.stdout)


if __name__ == "__main__":
    unittest.main()
