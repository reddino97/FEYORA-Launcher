"""Configurazione iniziale: tastiera, data e ora e testi, con comandi finti."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

import server
import settings_backup
import system_setup

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "bin").mkdir()

    def command(self, name, text):
        path = self.folder / "bin" / name
        path.write_text("#!/bin/sh\n" + text, encoding="utf-8")
        path.chmod(0o755)

    def sh(self, *arguments, **variables):
        return subprocess.run(["sh", *arguments], capture_output=True, text=True, timeout=10, check=False,
                              env={"PATH": f"{self.folder}/bin:/usr/bin:/bin", **variables})


class KeyboardTests(Folder):
    def setUp(self):
        super().setUp()
        symbols = self.folder / "symbols"
        symbols.mkdir()
        for name in ("us", "it", "de"):
            (symbols / name).write_text('xkb_symbols "basic" {};\nxkb_symbols "intl" {};\n')
        self.variables = {"FEYORA_XKB_SYMBOLS": str(symbols), "FEYORA_DATA_DIR": str(self.folder)}
        self.command("gsettings", """echo "[('xkb', 'us+intl'), ('xkb', 'it')]"\n""")
        self.command("localectl", 'printf "  X11 Layout: de,us\\n X11 Variant: \\n"\n')

    def layout(self, *arguments, **variables):
        return self.sh(str(ROOT / "linux_session/keyboard.sh"), *arguments,
                       **{**self.variables, **variables}).stdout.strip()

    def test_the_choice_wins_then_the_desktop_then_the_system(self):
        self.assertEqual(self.layout(XDG_CURRENT_DESKTOP="ubuntu:GNOME"), "us intl")
        self.assertEqual(self.layout(), "de")
        (self.folder / "keyboard").write_text("it\n")
        self.assertEqual(self.layout(XDG_CURRENT_DESKTOP="GNOME"), "it")
        self.assertEqual(self.layout("system", XDG_CURRENT_DESKTOP="GNOME"), "us intl")

    def test_an_unknown_layout_is_never_given_to_gamescope(self):
        for text in ("xx", "us nope", "../us", "us $(id)", ""):
            (self.folder / "keyboard").write_text(text)
            self.assertEqual(self.layout(), "de", text)

    def test_only_listed_layouts_are_saved(self):
        with patch.object(system_setup.paths, "DATA_DIR", str(self.folder)), \
                patch.object(system_setup, "_asked_to_session", return_value="de neo"):
            system_setup.set_keyboard("us intl")
            self.assertEqual((self.folder / "keyboard").read_text(), "us intl\n")
            system_setup.set_keyboard("de neo")           # quella del sistema, anche se non e' in elenco
            with self.assertRaises(system_setup.SetupError):
                system_setup.set_keyboard("it; reboot")
            self.assertEqual(system_setup.keyboard()["layouts"][0], ["de neo", "de neo"])

    def test_gamescope_receives_it(self):
        script = (ROOT / "run-gamescope.sh").read_text(encoding="utf-8")
        self.assertLess(script.index("export XKB_DEFAULT_LAYOUT="), script.index("gamescope --backend"))


class ClockTests(Folder):
    def run_clock(self, code=0, **change):
        calls = []

        def run(*arguments, **_options):
            calls.append(arguments)
            text = {"show": "Timezone=Europe/Rome\nCanNTP=yes\nNTP=yes\n",
                    "list-timezones": "Europe/Rome\nEurope/Paris\nEtc/UTC\nUTC\n"}.get(arguments[1], "")
            return SimpleNamespace(stdout=text, stderr="", returncode=code if arguments[0] == "pkexec" else 0)

        with patch.object(system_setup, "_run", run):
            try:
                system_setup.set_clock(**change)
            finally:
                self.asked = [call[5:] for call in calls if call[0] == "pkexec"]
        return self.asked

    def test_the_password_is_asked_once_and_only_for_changes(self):
        self.assertEqual(self.run_clock(zone="Europe/Rome", auto=True), [])
        self.assertEqual(self.run_clock(zone="Europe/Paris", auto=True), [("Europe/Paris", "", "")])
        self.assertEqual(self.run_clock(zone="Europe/Paris", moment="2027-01-31 20:45"),
                         [("Europe/Paris", "false", "2027-01-31 20:45:00")])

    def test_only_known_values_reach_the_administrator(self):
        for change in ({"zone": "Europe/Rome; reboot"}, {"zone": "UTC"}, {"moment": "2027-02-31 10:00"}, {"moment": "now"}):
            with self.assertRaisesRegex(system_setup.SetupError, "failed"):
                self.run_clock(**change)
            self.assertEqual(self.asked, [])

    def test_a_closed_password_window_is_not_a_failure(self):
        for code, reason in ((126, "cancelled"), (127, "cancelled"), (3, "failed")):
            with self.assertLogs(level="WARNING"), self.assertRaisesRegex(system_setup.SetupError, reason):
                self.run_clock(code, auto=False)

    def test_the_command_waits_for_the_automatic_time_to_stop(self):
        log = self.folder / "log"
        self.command("timedatectl", f'echo "$@" >> {log}\n[ "$1" != set-time ] || [ "$(grep -c "set-time " {log})" -ge 2 ]\n')
        done = self.sh("-c", system_setup.CHANGE_CLOCK, "feyora", "Europe/Paris", "false", "2027-01-31 20:45:00")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(log.read_text().splitlines(), ["set-timezone Europe/Paris", "set-ntp false"]
                         + ["set-time 2027-01-31 20:45:00"] * 2)


class RouteTests(unittest.TestCase):
    def test_sign_in_opens_only_installed_clients(self):
        with patch.object(server.launchers, "program", side_effect={"steam": "/usr/bin/steam"}.get), \
                patch.object(server.host, "popen") as popen, patch.object(server, "_tell_overlay"):
            server.setup_signin({"store": "steam"})
            self.assertEqual(popen.call_args.args[0], ["/usr/bin/steam"])
            for store in ("epic", "/bin/sh", ""):
                with self.assertRaises(HTTPException):
                    server.setup_signin({"store": store})
            self.assertEqual(popen.call_count, 1)

    def test_an_account_counts_only_with_its_client(self):
        rows = [{"id": "steam", "installed": True}, {"id": "epic", "installed": False}, {"id": "nexus", "installed": True}]
        with patch.object(server.launchers, "state", return_value=rows), \
                patch.object(system_setup, "signed_in", return_value={"steam": True, "epic": True, "nexus": False}):
            stores = server.setup_stores()["stores"]
        self.assertEqual([row["signed"] for row in stores], [True, False, False])

    def test_the_reason_reaches_the_page(self):
        with patch.object(system_setup, "set_clock", side_effect=system_setup.SetupError("cancelled")), \
                self.assertRaises(HTTPException) as failure:
            server.set_setup_clock({"auto": False})
        self.assertEqual((failure.exception.status_code, failure.exception.detail), (409, "cancelled"))

    def test_progress_does_not_travel_with_a_backup(self):
        self.assertIn("setup_step", settings_backup.PRIVATE)


class PageTests(unittest.TestCase):
    def setUp(self):
        self.page = (STATIC / "setup.js").read_text(encoding="utf-8")
        self.words = (STATIC / "i18n.js").read_text(encoding="utf-8")

    def test_every_text_is_translated(self):
        keys = set(re.findall(r"'((?:su|set|lc|emu|btn|hint|glyph|tab)\.[a-z_0-9.]*[a-z0-9])'", self.page))
        lessons = re.findall(r"\{ id: '(\w+)', (?:start|does)", self.page)
        self.assertEqual(len(lessons), 8)
        keys |= {f"su.g.{name}{part}" for name in lessons for part in ("", "_d")}
        areas = re.search(r"const AREAS = \[(.*?)\]", self.page).group(1)
        keys |= {f"su.area.{area.lower()}" for area in re.findall(r"'(\w+)'", areas)}
        keys |= {f"su.store.{store}" for store in server.launchers.CLIENTS}
        keys |= {f"su.{part}" for part in ("day", "month", "year", "hour", "minute")}
        self.assertEqual([key for key in sorted(keys) if self.words.count(f'"{key}":') != 12], [])

    def test_every_step_has_its_screen(self):
        steps = re.findall(r"'(\w+)'", re.search(r"const STEPS = \[(.*?)\]", self.page).group(1))
        screens = self.page[self.page.index("const SCREENS"):]
        for step in steps:
            self.assertRegex(screens, rf"\n    (?:async )?{step}[(:]")

    def test_every_console_has_its_pictures(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        block = app[app.index("const EMU_SYSTEMS = {"):]
        names = re.findall(r"^  '?(\w+)'?: \[", block[:block.index("};")], re.M)
        names += re.findall(r"'(\w+)'", re.search(r"const GAMES = \[(.*?)\]", self.page).group(1))
        self.assertGreater(len(names), 10)
        for name in names:
            for part in ("", "-bg"):
                self.assertTrue((STATIC / "emulators" / f"{name}{part}.svg").is_file(), name + part)


if __name__ == "__main__":
    unittest.main()
