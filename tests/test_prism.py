import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("istanze di Prism Launcher solo su Linux")

from fastapi import HTTPException

import playtime_tracker
import prism_local
import scanner
import server


class PrismTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.data, self.installed = self.home / "share/PrismLauncher", {"prismlauncher"}
        for target, name, value in (
                (prism_local.Path, "home", lambda: self.home),
                (prism_local.host, "which", lambda name: name in self.installed and f"/usr/bin/{name}"),
                (scanner, "_xdg_data_home", lambda: self.home / "share")):
            replaced = patch.object(target, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)

    def instance(self, folder, name="", played=0, seconds=0, components=(), data=None, inside="instances"):
        path = (data or self.data) / inside / folder
        path.mkdir(parents=True)
        (path / "instance.cfg").write_text(
            f"[General]\nname={name}\nlastLaunchTime={played}\ntotalTimePlayed={seconds}\n"
            "[UI]\nname=altro\n", encoding="utf-8")
        (path / "mmc-pack.json").write_text(json.dumps({"components": [
            {"uid": uid, "version": version} for uid, version in components]}))
        return path

    def test_many_instances_are_one_game_with_the_last_played_first(self):
        self.instance("vecchia", "Vanilla", 1000_000, 3600, [("net.minecraft", "1.21.8")])
        self.instance("nuova", '"Mod, \\x263a \\"pro\\""', 2000_000, 1800, [
            ("net.minecraft", "26.4.1"), ("net.fabricmc.fabric-loader", "0.20.1")])
        self.instance("_TEMP", "A meta'")
        game, = scanner.scan_prism_games()
        self.assertEqual((game["name"], game["last_played"], game["store_hours"]),
                         ("Minecraft", 2000, 1.5))
        self.assertEqual([(item["id"], item["name"], item["version"], item["loader"])
                          for item in game["instances"]],
                         [("nuova", 'Mod, \u263a "pro"', "26.4.1", "Fabric"),
                          ("vecchia", "Vanilla", "1.21.8", "")])

    def test_nothing_appears_without_instances_or_without_prism(self):
        self.assertEqual(scanner.scan_prism_games(), [])
        self.instance("una")
        self.installed.clear()
        self.assertEqual(scanner.scan_prism_games(), [])

    def test_a_broken_instance_does_not_hide_the_others(self):
        (self.instance("rotta") / "mmc-pack.json").write_text("{")
        self.instance("sana", "Sana", 5000)
        game, = scanner.scan_prism_games()
        self.assertEqual([item["name"] for item in game["instances"]], ["Sana", "rotta"])

    def test_the_flatpak_and_a_chosen_folder_are_read_too(self):
        flatpak = self.home / ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher"
        self.instance("stessa", "Flatpak", 9000, data=flatpak)
        self.instance("stessa", "Altrove", 1000, inside="../../dischi/mc")
        (self.data).mkdir(parents=True, exist_ok=True)
        (self.data / "prismlauncher.cfg").write_text(f"[General]\nInstanceDir={self.home}/dischi/mc\n")
        self.installed.add("flatpak")
        first, second = scanner.scan_prism_games()[0]["instances"]
        self.assertEqual((first["name"], second["name"]), ("Flatpak", "Altrove"))
        self.assertEqual(prism_local.command(first), [
            "flatpak", "run", "org.prismlauncher.PrismLauncher", "--launch", "stessa"])
        self.assertEqual(prism_local.command(second), ["prismlauncher", "--launch", "stessa"])

    def test_a_new_instance_changes_the_library(self):
        self.instance("una")
        with patch.object(scanner, "get_steam_libraries", return_value=("", [])), \
                patch.object(scanner, "_epic_v2_installations_file", return_value=None), \
                patch.object(scanner, "_nexus_profile_dir", return_value=None):
            before = scanner.install_stamp()
            self.assertEqual(scanner.install_stamp(), before)
            with patch.object(server, "cached_games", scanner.scan_prism_games()):
                contents = server._library_contents()
            self.instance("due")
            self.assertNotEqual(scanner.install_stamp(), before)
            with patch.object(server, "cached_games", scanner.scan_prism_games()):
                self.assertNotEqual(server._library_contents(), contents)

    def launch(self, instance=None, elsewhere=False):
        self.tracked, self.saved = [], {}
        with patch.object(server, "cached_games", scanner.scan_prism_games()), \
                patch.object(server, "load_data", return_value=self.saved), \
                patch.object(server, "save_data"), patch.object(server, "_tell_overlay"), \
                patch.object(server.cache_manager, "set_game_mode"), \
                patch.object(server.playtime_tracker, "track", lambda game, *_a, **_o: self.tracked.append(game)), \
                patch.object(server.prism_local, "open_elsewhere", return_value=elsewhere), \
                patch.dict(os.environ, {"FEYORA_GAMESCOPE_SESSION": "1", "XDG_SESSION_TYPE": "wayland"}), \
                patch.object(server.host, "popen") as popen:
            server.launch_game({"id": "prism_minecraft", "instance": instance})
        return popen.call_args

    def test_the_chosen_instance_starts_and_its_time_is_measured(self):
        old, new = self.instance("vecchia", played=1), self.instance("nuova", played=2_000)
        called = self.launch("vecchia")
        self.assertEqual(called.args[0], ["prismlauncher", "--launch", "vecchia"])
        self.assertEqual(called.kwargs["env"]["XDG_SESSION_TYPE"], "x11")
        self.assertIn("prism_minecraft", self.saved["last_played"])
        matches = playtime_tracker.build_matcher(self.tracked[0])
        self.assertTrue(matches("/usr/bin/java", ["java", f"-Djava.library.path={old}/natives"]))
        self.assertFalse(matches("/usr/bin/java", ["java", f"-Djava.library.path={new}/natives"]))
        self.assertFalse(matches("/usr/bin/nano", ["nano", f"{old}/instance.cfg"]))
        self.assertEqual(self.launch().args[0][-1], "nuova")       # senza scelta, l'ultima giocata

    def test_a_missing_instance_or_a_prism_on_the_desktop_is_explained(self):
        self.instance("una")
        for arguments, detail in ((("altra",), "prism_gone"), (("una", True), "prism_open")):
            with self.assertRaises(HTTPException) as raised:
                self.launch(*arguments)
            self.assertEqual(raised.exception.detail, detail)

    def test_only_a_prism_outside_feyora_is_in_the_way(self):
        processes = [SimpleNamespace(pid=pid, name=lambda name=name: name)
                     for pid, name in ((1, "prismlauncher"), (2, "bash"))]
        for inside, expected in ((True, False), (False, True), (None, False)):
            with patch.object(prism_local.host, "psutil", SimpleNamespace(
                    process_iter=lambda: processes)), \
                    patch.object(prism_local.host, "has_environment", return_value=inside):
                self.assertEqual(prism_local.open_elsewhere(), expected)


if __name__ == "__main__":
    unittest.main()
