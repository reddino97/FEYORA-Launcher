"""FEYORA che si riapre dopo il riavvio: il file passa dal vero generatore di systemd."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import reopen

GENERATOR = "/usr/lib/systemd/user-generators/systemd-xdg-autostart-generator"


class ReopenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / 'con "virgolette" e l\'apostrofo, 100%'
        self.file = self.folder / "autostart" / reopen.NAME
        environment = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.folder)})
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("FEYORA_LEGACY", "FEYORA_GAMEMODE", "APPIMAGE", "FLATPAK_ID"):
            os.environ.pop(name, None)

    def test_reopens_the_same_copy_in_the_same_mode(self):
        self.assertTrue(reopen._command()[-1].endswith("/run-gamescope.sh"))
        os.environ["APPIMAGE"] = "/a/FEYORA.AppImage"
        self.assertEqual(reopen._command(), ["env", "FEYORA_RUN_GAMESCOPE=1", "/a/FEYORA.AppImage"])
        os.environ["FEYORA_GAMEMODE"] = "1"
        self.assertEqual(reopen._command(), ["/a/FEYORA.AppImage", "--gamemode"])
        os.environ["FLATPAK_ID"] = "org.feyora.Launcher"
        with patch.object(reopen.host, "SANDBOXED", True):
            self.assertEqual(reopen._command(),
                             ["flatpak", "run", "org.feyora.Launcher", "--gamemode"])
            os.environ["FEYORA_GAMEMODE"] = "0"
            self.assertEqual(reopen._command(), ["flatpak", "run", "org.feyora.Launcher"])

    def test_cancel_leaves_nothing_behind(self):
        reopen.cancel()
        reopen.prepare()
        self.assertTrue(self.file.exists())
        reopen.cancel()
        self.assertFalse(self.file.exists())

    def test_the_legacy_session_already_reopens_by_itself(self):
        os.environ.update(FEYORA_LEGACY="1", FEYORA_GAMEMODE="1")
        reopen.prepare()
        self.assertFalse(self.file.exists())

    def test_a_disk_error_does_not_stop_the_restart(self):
        with patch("builtins.open", side_effect=OSError), self.assertLogs(level="ERROR"):
            reopen.prepare()

    @unittest.skipUnless(os.access(GENERATOR, os.X_OK), "serve systemd")
    def test_systemd_runs_it_once_with_the_exact_arguments(self):
        result = self.folder / "esito"
        arguments = [sys.executable, "-c", "import json,sys; open(sys.argv[1],'w').write("
                     "json.dumps(sys.argv[2:]))", str(result), "due parole", 'più "z" 50%']
        with patch.object(reopen, "_command", return_value=arguments):
            reopen.prepare()
        units = self.folder / "unita"
        units.mkdir()
        subprocess.run([GENERATOR, units, units, units], check=True, timeout=10, env={
            "HOME": str(self.folder), "XDG_CONFIG_HOME": str(self.folder),
            "XDG_CONFIG_DIRS": str(self.folder / "vuota"), "PATH": os.environ["PATH"]})
        unit = next(units.glob("app-*reopen@autostart.service")).read_text(encoding="utf-8")
        line = next(row for row in unit.splitlines() if row.startswith("ExecStart="))
        self.assertTrue(line.startswith("ExecStart=:"))     # ":" = niente variabili di systemd
        command = shlex.split(line.removeprefix("ExecStart=:").replace("%%", "%"))
        subprocess.run(command, check=True, timeout=10)
        self.assertEqual(json.loads(result.read_text()), arguments[4:])
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
