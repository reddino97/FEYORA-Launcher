import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("solo Linux")

import game_mods as module
from gamescope_media import OverlayError

PROXY, AMD = b"noexcuse", b"amd firmato"


def store(*kinds, app="42"):
    return json.dumps({app: {"success": True, "data": {
        "categories": [{"id": kind} for kind in kinds]}}}).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ModTestCase(unittest.TestCase):
    """Cartelle temporanee e nessuna richiesta vera."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.game = self.home / "steamapps/common/Gioco"
        self.dll = self.game / "bin" / module.GENERATOR
        self.dll.parent.mkdir(parents=True)
        self.dll.write_bytes(b"originale")
        self.proton = self.home / "Proton/proton"
        (self.proton.parent / "protonfixes").mkdir(parents=True)
        self.proton.write_text("PROTON_USE_OPTISCALER")
        self.command = ("reaper", "SteamLaunch", "AppId=42", "--", str(self.proton),
                        "waitforexitandrun", f"{self.game}/bin/gioco.exe", "-dx12")
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            for name, data in (("LICENSE", b"l"), ("README.md", b"r"), (module.OPTIONS, b"ini"),
                               (module.GENERATOR, PROXY), ("altro.exe", b"no")):
                archive.writestr(name, data)
        self.answers = {"store.steampowered": store(2, 22), "NoExcuse": packed.getvalue(),
                        "FidelityFX": AMD}
        self.asked = []
        for name, value in (("_download", self.download), ("NOEXCUSE_SHA256", digest(packed.getvalue())),
                            ("NOEXCUSE_DLL_SHA256", digest(PROXY)), ("NOEXCUSE_SIZE", len(PROXY)),
                            ("CORE_SHA256", digest(AMD))):
            replaced = patch.object(module, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)
        self.mods = self.create()
        self.fix = self.home / ".config/protonfixes/localfixes/42.py"

    def create(self, generation=module.RDNA3):
        return module.GameMods(str(self.home / "mods"), generation, str(self.home))

    def download(self, address):
        self.asked.append(address)
        answer = next(value for key, value in self.answers.items() if key in address)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def state(self, command=None, mods=None):
        mods, ready = mods or self.mods, threading.Event()
        mods.on_ready = ready.set
        found = mods.state(command or self.command)
        if found is None:
            self.assertTrue(ready.wait(5))
            found = mods.state(command or self.command)
        return found

    def reasons(self, *arguments):
        found = self.state(*arguments)
        return found["optiscaler"]["reason"], found["noexcuse"]["reason"]


class GateTests(ModTestCase):
    def test_single_player_game_is_allowed_and_checked_once(self):
        self.assertEqual(self.reasons(), ("", ""))
        self.state()
        self.assertEqual(len(self.asked), 1)

    def test_anything_shared_or_unknown_is_blocked(self):
        for answer, reason in ((store(2, 1), "mods_online"), (store(2, 9, 38), "mods_online"),
                               (store(2, 8), "mods_online"), (store(2, 24), "mods_online"),
                               (store(22), "mods_unknown"), (store(), "mods_unknown"),
                               (b'{"42": {"success": false}}', "mods_unknown"),
                               (b"guasto", "mods_unknown"), (OSError(), "mods_unknown")):
            with self.subTest(answer=answer):
                self.answers["store.steampowered"] = answer
                self.assertEqual(self.reasons(None, self.create()), (reason, reason))

    def test_anti_cheat_files_block_even_a_single_player_game(self):
        for name in ("EasyAntiCheat/x", "BattlEye/x", "start_protected_game.exe", "vgk.sys",
                     "EAAntiCheat.Installer.exe", "GameGuard.des", "PunkBuster/x", "BEClient_x64.dll"):
            path = self.game / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"")
            with self.subTest(name):
                self.assertEqual(self.reasons(None, self.create())[0], "mods_anticheat")
            path.unlink()
            if path.parent != self.game:
                path.parent.rmdir()
        self.assertEqual(self.asked, [])        # basta quello

    def test_no_answer_is_asked_again_later(self):
        self.answers["store.steampowered"] = OSError()
        self.assertEqual(self.reasons()[0], "mods_unknown")
        self.answers["store.steampowered"] = store(2)
        self.assertEqual(self.reasons()[0], "mods_unknown")
        self.mods._retry_at = {key: 0 for key in self.mods._retry_at}
        ready = threading.Event()
        self.mods.on_ready = ready.set
        self.mods.state(self.command)
        self.assertTrue(ready.wait(5))
        self.assertEqual(self.reasons(), ("", ""))

    def test_other_games_are_explained(self):
        self.assertEqual(self.reasons(("gioco",))[0], "mods_steam")
        self.assertEqual(self.reasons(("reaper", "AppId=42", "--", "/x/gioco"))[0], "mods_native")
        self.assertEqual(self.reasons(("AppId=42", str(self.proton), "run", "/altrove/a.exe"))[0],
                         "mods_steam")
        self.proton.write_text("vecchio")
        self.assertEqual(self.reasons()[0], "mods_proton")

    def test_noexcuse_needs_the_card_and_the_library(self):
        self.assertEqual(self.reasons(None, self.create(10)), ("", "mods_gpu"))
        self.dll.unlink()
        self.assertEqual(self.reasons(None, self.create()), ("", "mods_no_fsr"))


class SwitchTests(ModTestCase):
    def switch(self, name, mods=None):
        mods = mods or self.mods
        return mods.switch(self.state(None, mods), name)

    def run_fix(self, included="", environment=()):
        """Carica la correzione come fa protonfixes, con un modulo incluso finto."""
        package = self.home / "py/protonfixes/gamefixes-steam"
        package.mkdir(parents=True, exist_ok=True)
        if included:
            (package / "42.py").write_text(included)
        code = ("import importlib, os; m = importlib.import_module('42');"
                "m.early_with_id('42'); m.main();"
                "print([os.environ.get(n) for n in ('PROTON_USE_OPTISCALER',"
                "'DXIL_SPIRV_CONFIG', 'INCLUSA')])")
        return subprocess.run((sys.executable, "-c", code), capture_output=True, text=True,
                              check=True, timeout=20, env={
                                  "PYTHONPATH": f"{self.fix.parent}:{self.home}/py",
                                  "PYTHONDONTWRITEBYTECODE": "1", **dict(environment)}).stdout.strip()

    def test_optiscaler_is_only_a_setting_for_this_game(self):
        self.assertTrue(self.switch("optiscaler"))
        self.assertTrue(self.state()["optiscaler"]["on"])
        self.assertEqual(self.run_fix(), "['1', None, None]")
        self.assertEqual(self.dll.read_bytes(), b"originale")
        self.assertFalse(self.switch("optiscaler"))
        self.assertFalse(self.fix.exists())

    def test_the_fix_included_in_proton_still_runs(self):
        self.switch("optiscaler")
        self.assertEqual(self.run_fix(
            "import os\ndef main():\n    os.environ['INCLUSA'] = 'si'\n"), "['1', None, 'si']")
        self.assertEqual(self.run_fix(
            "import os\ndef early_with_id(i):\n    os.environ['INCLUSA'] = i\n",
            {"PROTON_USE_OPTISCALER": "0"}), "['0', None, '42']")       # scelta dell'utente

    def test_a_fix_of_the_user_is_never_touched(self):
        self.fix.parent.mkdir(parents=True)
        self.fix.write_text("def main(): pass\n")
        self.assertEqual(self.reasons(), ("mods_own_fix", "mods_own_fix"))
        with self.assertRaisesRegex(OverlayError, "mods_own_fix"):
            self.switch("optiscaler")
        self.assertEqual(self.fix.read_text(), "def main(): pass\n")

    def test_noexcuse_is_installed_and_the_original_comes_back(self):
        before = {path.name: path.read_bytes() for path in self.dll.parent.iterdir()}
        self.assertTrue(self.switch("noexcuse"))
        self.assertEqual({path.name: path.read_bytes() for path in self.dll.parent.iterdir()}, {
            module.GENERATOR: PROXY, module.GENERATOR + ".old": b"originale",
            module.CORE: AMD, module.OPTIONS: b"ini"})
        self.assertEqual(self.run_fix(), "[None, 'wmma_rdna3_workaround', None]")
        self.assertEqual(sorted(os.listdir(self.home / "mods/noexcuse-1.7.2")),
                         sorted(["LICENSE", "README.md", module.CORE, module.OPTIONS, module.GENERATOR]))
        self.assertTrue(self.state()["noexcuse"]["on"])
        self.assertFalse(self.switch("noexcuse"))
        self.assertEqual({path.name: path.read_bytes() for path in self.dll.parent.iterdir()}, before)
        asked = len(self.asked)
        self.switch("noexcuse")
        self.assertFalse(any("NoExcuse" in item for item in self.asked[asked:]))   # gia' scaricato

    def test_the_two_replace_each_other(self):
        self.switch("noexcuse")
        self.switch("optiscaler")
        found = self.state()
        self.assertEqual((found["optiscaler"]["on"], found["noexcuse"]["on"]), (True, False))
        self.assertEqual(self.dll.read_bytes(), b"originale")
        self.switch("noexcuse")
        found = self.state()
        self.assertEqual((found["optiscaler"]["on"], found["noexcuse"]["on"]), (False, True))

    def test_changed_download_is_refused_before_touching_the_game(self):
        for name in ("NoExcuse", "FidelityFX"):
            with self.subTest(name), patch.dict(self.answers, {name: b"altro"}), \
                    self.assertLogs(level="WARNING"), \
                    self.assertRaisesRegex(OverlayError, "mods_changed"):
                self.switch("noexcuse")
        self.assertEqual(os.listdir(self.dll.parent), [module.GENERATOR])
        self.answers["NoExcuse"] = OSError()
        with self.assertRaisesRegex(OverlayError, "mods_download"):
            mods = module.GameMods(str(self.home / "vuota"), module.RDNA3, str(self.home))
            self.switch("noexcuse", mods)

    def test_game_updated_by_steam_keeps_its_new_library(self):
        self.switch("noexcuse")
        self.dll.write_bytes(b"piu' nuova")
        self.mods = self.create()
        self.assertFalse(self.state()["noexcuse"]["on"])
        self.switch("noexcuse")
        self.assertEqual(Path(f"{self.dll}.old").read_bytes(), b"piu' nuova")

    def test_failed_copy_puts_everything_back(self):
        write = module._write

        def full(path, data):
            if data == PROXY and str(self.game) in path:
                raise OSError("disco pieno")
            write(path, data)
        with patch.object(module, "_write", side_effect=full), self.assertLogs(level="WARNING"), \
                self.assertRaisesRegex(OverlayError, "mods_files"):
            self.switch("noexcuse")
        self.assertEqual(os.listdir(self.dll.parent), [module.GENERATOR])
        self.assertFalse(self.fix.exists())

    def test_game_that_becomes_online_can_only_be_cleaned(self):
        self.switch("noexcuse")
        self.answers["store.steampowered"] = store(2, 1)
        self.mods = self.create()
        self.assertEqual(self.state()["noexcuse"], {"on": True, "reason": "mods_online"})
        with self.assertRaisesRegex(OverlayError, "mods_online"):
            self.switch("optiscaler")
        self.assertFalse(self.switch("noexcuse"))
        self.assertEqual(self.dll.read_bytes(), b"originale")


if __name__ == "__main__":
    unittest.main()
