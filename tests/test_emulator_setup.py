import os
import unittest
from unittest.mock import patch

import emulator_setup as setup
import emulators_linux as emulators
import server
from test_emulators_linux import LinuxEmulatorCase, write

DUCKSTATION = ".local/share/duckstation/settings.ini"
PCSX2 = ".config/PCSX2/inis/PCSX2.ini"


class IniTests(unittest.TestCase):
    def test_edits_leave_every_other_line_alone(self):
        text = "; nota\n[Pad1]\nCross = Keyboard/K\n\n[GPU]\nX = 1\nX = 2\n"
        ini = setup.Ini(text)
        self.assertEqual(str(ini), text)
        ini.add("Pad1", "cross", "SDL-0/A")
        ini.set("GPU", "X", "3")
        ini.set("Main", "Y", "z")
        self.assertEqual(str(ini), "; nota\n[Pad1]\nCross = Keyboard/K\ncross = SDL-0/A\n\n"
                                   "[GPU]\nX = 3\n\n[Main]\nY = z\n")
        self.assertEqual(ini.all("pad1", "Cross"), ["Keyboard/K", "SDL-0/A"])
        self.assertFalse(ini.has("GPU", "Y"))


class ScreenTests(LinuxEmulatorCase):
    def output(self, name, modes, enabled="enabled"):
        folder = os.path.join(self.home, "drm", name)
        write(os.path.join(folder, "modes"), modes)
        write(os.path.join(folder, "enabled"), enabled.encode())

    def test_height_of_the_active_screen(self):
        root = os.path.join(self.home, "drm")
        self.assertEqual(setup.screen_height(root), 1080)
        self.output("card1-DP-1", b"3840x2160\n", "disabled")
        self.output("card1-HDMI-A-1", b"2560x1440\n1920x1080\n")
        self.output("card1-eDP-1", b"800x1280\n")
        self.assertEqual(setup.screen_height(root), 1440)

    def test_scale_fills_the_screen_and_spares_small_graphics(self):
        scales = [(setup.resolution_scale("duckstation", height, False),
                   setup.resolution_scale("pcsx2", height, True),
                   setup.resolution_scale("pcsx2", height, False)) for height in (720, 1080, 1440, 2160)]
        self.assertEqual(scales, [(3, 2, 2), (5, 3, 2), (6, 4, 2), (9, 6, 2)])

    def test_strong_graphics(self):
        root = os.path.join(self.home, "drm")
        device = os.path.join(root, "card0", "device")
        write(os.path.join(device, "vendor"), b"0x1002\n")
        write(os.path.join(device, "mem_info_vram_total"), str(1024 ** 3).encode())
        self.assertFalse(setup.strong_graphics(root))
        write(os.path.join(device, "mem_info_vram_total"), str(8 * 1024 ** 3).encode())
        self.assertTrue(setup.strong_graphics(root))


class ConfigureTests(LinuxEmulatorCase):
    def setUp(self):
        super().setUp()
        for name, value in (("_is_open", False), ("screen_height", 1080), ("strong_graphics", True)):
            patcher = patch.object(setup, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def configure(self, emulator, *arguments, **options):
        self.appimage(emulator)
        return setup.configure(emulator, emulators.find(emulator, self.root), *arguments, **options)

    def read(self, name):
        with open(os.path.join(self.home, name), encoding="utf-8") as file:
            return setup.Ini(file.read())

    def test_new_installations_are_ready_for_the_controller(self):
        for emulator, name, south, graphics in (
                ("duckstation", DUCKSTATION, "SDL-0/A", ("GPU", "ResolutionScale", "5")),
                ("pcsx2", PCSX2, "SDL-0/FaceSouth", ("EmuCore/GS", "upscale_multiplier", "3"))):
            with self.subTest(emulator):
                self.assertTrue(self.configure(emulator, "/giochi"))
                ini = self.read(name)
                self.assertEqual(ini.all("Pad1", "Cross"), ["Keyboard/K", south])
                self.assertEqual(ini.get("Pad1", "Type"), setup.PAD_TYPE[emulator])
                self.assertEqual(ini.all("Hotkeys", "OpenPauseMenu"),
                                 ["Keyboard/Escape", setup.PAUSE_MENU])
                self.assertEqual(ini.get(*graphics[:2]), graphics[2])
                self.assertEqual(ini.all("GameList", "RecursivePaths"), ["/giochi"])
                main = "Main" if emulator == "duckstation" else "UI"
                self.assertEqual(ini.get(main, "SetupWizardIncomplete"), "false")
                self.assertEqual(ini.get("AutoUpdater", "CheckAtStartup"), "false")
                self.assertFalse(self.configure(emulator, "/giochi"))
                self.assertEqual(os.listdir(os.path.dirname(os.path.join(self.home, name))),
                                 [os.path.basename(name)])

    def test_untouched_settings_file_is_completed_and_kept_as_a_copy(self):
        original = b"[Pad1]\nCross = Keyboard/K\nCircle = Keyboard/L\n\n[Hotkeys]\nOpenPauseMenu = Keyboard/Escape\n"
        path = write(os.path.join(self.home, DUCKSTATION), original)
        os.chmod(path, 0o600)
        self.assertTrue(self.configure("duckstation"))
        with open(path + setup.BACKUP_SUFFIX, "rb") as file:
            self.assertEqual(file.read(), original)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(self.read(DUCKSTATION).all("Pad1", "Circle"), ["Keyboard/L", "SDL-0/B"])

    def test_choices_of_the_user_are_kept(self):
        write(os.path.join(self.home, PCSX2), b"""[UI]
SettingsVersion = 1
SetupWizardIncomplete = false
[EmuCore/GS]
upscale_multiplier = 1
[Pad1]
Type = DualShock2
Cross = SDL-1/FaceEast
""")
        self.configure("pcsx2", "/giochi")
        ini = self.read(PCSX2)
        self.assertEqual(ini.all("Pad1", "Cross"), ["SDL-1/FaceEast"])
        self.assertFalse(ini.has("Pad1", "Circle"))
        self.assertEqual(ini.get("EmuCore/GS", "upscale_multiplier"), "1")
        self.assertFalse(ini.has("GameList"))

    def test_a_controller_removed_later_does_not_come_back(self):
        self.configure("duckstation")
        path = os.path.join(self.home, DUCKSTATION)
        with open(path, encoding="utf-8") as file:
            kept = [line for line in file if "SDL-" not in line]
        with open(path, "w", encoding="utf-8") as file:
            file.writelines(kept)
        self.assertFalse(self.configure("duckstation"))
        self.assertEqual(self.read(DUCKSTATION).all("Pad1", "Cross"), ["Keyboard/K"])

    def test_a_folder_chosen_in_feyora_reaches_the_emulator_once(self):
        self.configure("duckstation")
        self.assertTrue(self.configure("duckstation", "/nuova", new_folder=True))
        self.assertFalse(self.configure("duckstation", "/nuova", new_folder=True))
        self.assertEqual(self.read(DUCKSTATION).all("GameList", "RecursivePaths"), ["/nuova"])

    def test_nothing_is_written_while_the_emulator_is_open(self):
        with patch.object(setup, "_is_open", return_value=True):
            self.assertFalse(self.configure("duckstation"))
        self.assertFalse(os.path.exists(os.path.join(self.home, DUCKSTATION)))

    def test_problems_do_not_stop_the_emulator(self):
        write(os.path.join(self.home, ".local/share/duckstation"))
        with self.assertLogs(level="WARNING"):
            self.assertFalse(self.configure("duckstation"))
        self.assertFalse(setup.configure("ppsspp", None))


class ServerTests(LinuxEmulatorCase):
    def setUp(self):
        super().setUp()
        self.games = os.path.join(self.home, "giochi")
        os.makedirs(self.games)
        self.data = {"settings": {"emulation": {}}}
        for name, options in (("load_data", {"return_value": self.data}), ("save_data", {})):
            patcher = patch.object(server, name, **options)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_status_says_one_missing_thing_at_a_time(self):
        def missing():
            return server.emulator_status("ps1")["missing"]
        self.assertEqual(missing(), "emulator")
        self.appimage("duckstation")
        self.assertEqual(missing(), "bios")
        self.assertEqual(server.emulator_status("ps1")["bios_dir"], "~/.local/share/duckstation/bios")
        write(os.path.join(self.home, ".local/share/duckstation/bios/a.bin"), b"\0" * 512 * 1024)
        self.assertEqual(missing(), "folder")
        with patch.object(setup, "_is_open", return_value=False):
            server.emulator_games_folder({"platform": "ps1", "folder": self.games})
        self.assertEqual(missing(), "")
        with open(os.path.join(self.home, DUCKSTATION), encoding="utf-8") as file:
            self.assertIn(f"RecursivePaths = {self.games}\n", file.read())

    def test_opening_an_emulator_installed_earlier_configures_it_first(self):
        self.appimage("pcsx2")
        with patch.object(server, "_start_game_process") as start, \
                patch.object(setup, "_is_open", return_value=False):
            start.side_effect = lambda *_args, **_options: self.assertTrue(
                os.path.isfile(os.path.join(self.home, PCSX2)))
            server.emulator_open({"platform": "ps2"})
        start.assert_called_once()


if __name__ == "__main__":
    unittest.main()
