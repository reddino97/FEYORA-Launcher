"""Opzioni di avvio, giochi nascosti, catture, schermo acceso e backup. Tutto su file finti."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

import keep_awake
import launch_options as options
import screenshots
import server
import settings_backup as backup

LINUX = sys.platform.startswith("linux")
PNG = b"\x89PNG\r\n\x1a\n"
LOCAL = '''"UserLocalConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"apps"
				{
					"10"
					{
						"LastPlayed"		"5"
						"LaunchOptions"		"FOO=\\"a b\\" mangohud %command% -novid"
					}
					"20"
					{
						"LastPlayed"		"6"
					}
				}
			}
		}
	}
	"friends"
	{
		"PersonaName"		"Uno \\"due\\" { tre"
	}
}
'''
CONFIG = '''"InstallConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"SurveyDate"		"x"
			}
		}
	}
}
'''
TOOL = '''"compatibilitytools"
{
  "compat_tools"
  {
    "GE-Proton9-1" // nome interno
    {
      "install_path" "."
      "display_name" "GE-Proton 9.1"
      "from_oslist"  "windows"
      "to_oslist"    "linux"
    }
  }
}
'''


class LaunchLineTests(unittest.TestCase):
    def test_every_toggle_goes_on_and_off_without_leaving_traces(self):
        for text in ("", "-novid", "FOO=1 mangohud %command% -novid", '"/opt/a b/run" %command%'):
            for name in options.TOGGLES:
                with self.subTest(text=text, name=name):
                    on = options.change(text, {name: True})
                    self.assertEqual([key for key, value in options.read(on).items() if value], [name])
                    self.assertEqual(options.others(on), options.others(text))
                    off = options.change(on, {name: False})
                    self.assertEqual(options.others(off), options.others(text))
                    self.assertFalse(any(options.read(off).values()))

    def test_builds_the_line_the_stores_expect(self):
        line = options.change("mangohud %command% -novid", {
            "not_deck": True, "gamemode": True, "dx11": True})
        self.assertEqual(line, "SteamDeck=0 mangohud gamemoderun %command% -novid -dx11")
        self.assertIn("ENABLE_GAMESCOPE_WSI=1", options.change("", {"hdr": True}))
        self.assertEqual(options.change("-novid", {"dx11": True}), "-novid -dx11")

    def test_replaces_a_different_value_and_ignores_what_did_not_change(self):
        self.assertEqual(options.change("SteamDeck=1 %command%", {"not_deck": True}),
                         "SteamDeck=0 %command%")
        odd = "  A=1   %command%  "
        self.assertEqual(options.change(odd, {"not_deck": False, "sconosciuto": True}), odd)


class VdfTests(unittest.TestCase):
    PATH = (*options.STEAM_APPS, "10", "LaunchOptions")

    def test_reads_escaped_values(self):
        self.assertEqual(options.vdf_get(LOCAL, self.PATH), 'FOO="a b" mangohud %command% -novid')
        self.assertIsNone(options.vdf_get(LOCAL, (*options.STEAM_APPS, "99", "LaunchOptions")))

    def test_changes_only_the_requested_entry(self):
        value = 'A="c:\\\\x" %command%'
        changed = options.vdf_set(LOCAL, self.PATH, value)
        self.assertEqual(options.vdf_get(changed, self.PATH), value)
        before, after = LOCAL.splitlines(), changed.splitlines()
        self.assertEqual(len(before), len(after))
        self.assertEqual(sum(a != b for a, b in zip(before, after)), 1)

    def test_adds_what_is_missing_and_removes_it_again(self):
        for number in ("20", "30"):
            path = (*options.STEAM_APPS, number, "LaunchOptions")
            added = options.vdf_set(LOCAL, path, "-x")
            self.assertEqual(options.vdf_get(added, path), "-x")
            self.assertEqual(options.vdf_get(added, self.PATH), options.vdf_get(LOCAL, self.PATH))
        path = (*options.STEAM_APPS, "20", "LaunchOptions")
        self.assertEqual(options.vdf_set(options.vdf_set(LOCAL, path, "-x"), path, None), LOCAL)

    def test_refuses_damaged_files(self):
        for text in ('"UserLocalConfigStore"\n{', '"Altro"\n{\n}\n', ""):
            with self.subTest(text=text), self.assertRaises(ValueError):
                options.vdf_set(text, self.PATH, "x")


@unittest.skipUnless(LINUX, "Solo Linux")
class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.folders = {name: f"{self.root}/{name}" for name in ("steam", "epic", "nexus")}
        self.user = self.write("steam/userdata/1/config/localconfig.vdf", LOCAL)
        self.config = self.write("steam/config/config.vdf", CONFIG)
        self.write("steam/compatibilitytools.d/GE/compatibilitytool.vdf", TOOL)
        self.epic = self.write("epic/settings/game-settings.json", json.dumps(
            {"games": {"n:i:a": {"autoUpdate": True, "additionalCommandsEnabled": False,
                                 "additionalCommands": "vecchio"}}, "altro": "è"}, indent=2))
        self.nexus = self.write("nexus/launcher-state.json", json.dumps({"gamePreferences": {
            "g": {"launchTools": {"launchOptions": "gamemoderun %command%", "x": 1}}}, "y": [1]}))
        for name in ("steamapps/common/Proton 9.0 (Beta)", "steamapps/common/Proton 6.3"):
            os.makedirs(f"{self.root}/{name}")
        self.libraries = (f"{self.root}/steamapps",)
        self.running = set()
        for target, name, value in (
                (options, "SYSTEM_TOOLS", ()),
                (options, "_pgrep", lambda *words: words[-1] in self.running),
                (options.host, "which", lambda _name: "/usr/bin/x")):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(options.host, "run", side_effect=self.run_command)
        self.commands = patcher.start()
        self.addCleanup(patcher.stop)
        self.steam_obeys = True

    def run_command(self, command, **_options):
        if command[0] == "pgrep":       # per Nexus si guarda anche la riga di comando
            found = f"7 /usr/bin/{command[-1]}\n8 x --rust-core y\n" if command[-1] in self.running else "8 x --rust-core y\n"
            return subprocess.CompletedProcess(command, 0, found)
        self.assertEqual(os.path.basename(command[1]), "close-steam.sh")
        if command[2] == "check":
            return subprocess.CompletedProcess(command, 0 if "steam" in self.running else 1)
        if "steam" in self.running and not self.steam_obeys:
            return subprocess.CompletedProcess(command, 1)
        if self.steam_obeys:
            self.running.clear()
        return subprocess.CompletedProcess(command, 0)

    def write(self, name, text):
        path = f"{self.root}/{name}"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        os.chmod(path, 0o600)
        return path

    @staticmethod
    def text(path):
        with open(path, encoding="utf-8") as file:
            return file.read()

    def apply(self, game, wanted, *args, **values):
        options.apply(game, self.folders, wanted, *args, libraries=self.libraries, **values)
        return options.state(game, self.folders, self.libraries)

    def test_steam_options_and_proton(self):
        game = {"category": "steam", "appid": 10}
        state = self.apply(game, {"not_deck": True}, "GE-Proton9-1")
        self.assertTrue(state["toggles"]["not_deck"])
        self.assertEqual(state["others"], 'FOO="a b" mangohud %command% -novid')
        self.assertEqual(state["proton"], "GE-Proton9-1")
        self.assertEqual(dict(state["protons"]), {
            "GE-Proton9-1": "GE-Proton 9.1", "proton_9": "Proton 9.0 (Beta)",
            "proton_63": "Proton 6.3", "proton_experimental": "Proton Experimental"})
        self.assertEqual(self.text(f"{self.user}.feyora-backup"), LOCAL)
        self.assertEqual(stat.S_IMODE(os.stat(self.user).st_mode), 0o600)
        self.assertEqual(self.apply(game, {"not_deck": False}, "")["proton"], "")
        self.assertEqual(self.text(self.user), LOCAL)

    def test_an_unknown_proton_is_refused(self):
        with self.assertRaisesRegex(options.OptionsError, "failed"):
            self.apply({"category": "steam", "appid": 10}, {}, "inventato")
        self.assertEqual(self.text(self.config), CONFIG)

    def test_epic_and_nexus_keep_everything_else(self):
        state = self.apply({"category": "epic", "app_name": "n:i:a"}, {"hdr": True})
        self.assertTrue(state["toggles"]["hdr"])
        self.assertIsNone(state["proton"])
        document = json.loads(self.text(self.epic))
        self.assertEqual(document["altro"], "è")
        self.assertTrue(document["games"]["n:i:a"]["additionalCommandsEnabled"])
        self.assertNotIn("vecchio", document["games"]["n:i:a"]["additionalCommands"])

        self.apply({"category": "nexus", "nexus_game_id": "g"}, {"gamemode": False})
        document = json.loads(self.text(self.nexus))
        self.assertEqual(document, {"gamePreferences": {
            "g": {"launchTools": {"launchOptions": "%command%" if document["gamePreferences"]["g"][
                "launchTools"]["launchOptions"] else "", "x": 1}}}, "y": [1]})

    def test_a_game_never_opened_says_so(self):
        for game in ({"category": "nexus", "nexus_game_id": "altro"}, {"category": "steam"}):
            with self.subTest(game=game), self.assertRaisesRegex(options.OptionsError, "first_run"):
                options.state(game, self.folders)

    def test_nothing_is_written_while_the_client_is_open(self):
        for category, extra in (("steam", {"appid": 10}), ("epic", {"app_name": "n:i:a"}),
                                ("nexus", {"nexus_game_id": "g"})):
            self.running = {options.CLIENTS[category][1]}
            for close in (False, True) if category != "steam" else (False,):
                with self.subTest(category=category, close=close), \
                     self.assertRaisesRegex(options.OptionsError, "closed_only"):
                    self.apply({"category": category, **extra}, {"log": True}, close=close)
        self.assertFalse([call for call in self.commands.call_args_list if call.args[0][0] != "pgrep"
                          and call.args[0][-1] != "check"])
        self.assertEqual(self.text(self.user), LOCAL)

    def test_steam_is_closed_only_with_consent_and_never_during_a_game(self):
        game, name = {"category": "steam", "appid": 10}, options.CLIENTS["steam"][1]
        self.running = {name}
        self.assertTrue(self.apply(game, {"log": True}, close=True)["toggles"]["log"])
        closing = [call for call in self.commands.call_args_list if call.args[0][-1] != "check"]
        self.assertEqual(len(closing), 1)
        self.running = {name, "[S]teamLaunch AppId="}
        with self.assertRaisesRegex(options.OptionsError, "playing"):
            self.apply(game, {"log": False}, close=True)
        self.running, self.steam_obeys = {name}, False
        with self.assertRaisesRegex(options.OptionsError, "closed_only"):
            self.apply(game, {"log": False}, close=True)
        self.assertIn("PROTON_LOG=1", self.text(self.user))


@unittest.skipUnless(LINUX, "Solo Linux")
class ScreenshotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        for index, name in enumerate(("Un gioco_2026-01-02_10-11-12.png", "altro.png", "nota.txt")):
            with open(f"{self.root}/{name}", "wb") as file:
                file.write(PNG)
            os.utime(f"{self.root}/{name}", (index + 1, index + 1))
        os.symlink("/etc/passwd", f"{self.root}/furbo.png")

    def test_lists_only_real_images_from_the_newest(self):
        self.assertEqual([(item["name"], item["game"]) for item in screenshots.listing(self.root)],
                         [("altro.png", "altro"), ("Un gioco_2026-01-02_10-11-12.png", "Un gioco")])
        self.assertEqual(screenshots.listing(self.root + "/manca"), [])

    def test_a_name_never_leaves_the_folder(self):
        self.assertEqual(screenshots.path("altro.png", self.root), f"{self.root}/altro.png")
        for name in ("../altro.png", "/etc/passwd", "nota.txt", "furbo.png", ""):
            self.assertIsNone(screenshots.path(name, self.root))
        with patch.object(screenshots.host, "run") as run:
            self.assertFalse(screenshots.trash("../altro.png", self.root))
            run.assert_not_called()
            run.return_value.returncode = 0
            self.assertTrue(screenshots.trash("altro.png", self.root))
            self.assertEqual(run.call_args.args[0], ["gio", "trash", "--", f"{self.root}/altro.png"])

    def test_the_home_is_never_taken_for_the_pictures_folder(self):
        home = os.path.expanduser("~")
        for answer, expected in ((home, f"{home}/Pictures"), ("", f"{home}/Pictures"),
                                 ("/x/Immagini", "/x/Immagini")):
            with patch.object(screenshots.host, "run") as run:
                run.return_value.stdout = answer + "\n"
                self.assertEqual(screenshots.folder(), f"{expected}/FEYORA")


@unittest.skipUnless(LINUX, "Solo Linux")
class KeepAwakeTests(unittest.TestCase):
    def setUp(self):
        for patcher in (patch.object(keep_awake, "_cookie", None),
                        patch.dict(os.environ, {"FEYORA_GAMEMODE": ""})):
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(keep_awake, "_call", return_value=(7,))
        self.call = patcher.start()
        self.addCleanup(patcher.stop)

    def test_asks_once_and_gives_back(self):
        for wanted in (False, True, True, False, False):
            keep_awake.update(wanted)
        self.assertEqual([call.args[0] for call in self.call.call_args_list], ["Inhibit", "UnInhibit"])
        self.assertEqual(self.call.call_args.args[-1], 7)

    def test_a_desktop_without_it_is_not_an_error(self):
        self.call.side_effect = RuntimeError
        keep_awake.update(True)
        self.assertIsNone(keep_awake._cookie)

    def test_game_mode_already_does_it(self):
        with patch.dict(os.environ, {"FEYORA_GAMEMODE": "1"}):
            keep_awake.update(True)
        self.call.assert_not_called()

    def test_follows_the_game_and_the_setting(self):
        for playing, setting, expected in ((("g", 1), True, True), (None, True, False),
                                           (("g", 1), False, False)):
            with patch.object(server.playtime_tracker, "playing", return_value=playing), \
                 patch.object(server, "load_data", return_value={"settings": {"keep_awake": setting}}), \
                 patch.object(server.discord_activity, "wake"), \
                 patch.object(server.keep_awake, "update") as update:
                server._follow_play()
                update.assert_called_once_with(expected)


class DataTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        patcher = patch.object(server, "DATA_FILE", os.path.join(self.root, "launcher_data.json"))
        patcher.start()
        self.addCleanup(patcher.stop)


class BackupTests(DataTestCase):
    def read(self, raw):
        return backup.read(raw, server.DEFAULT_DATA["settings"])

    def save(self, **values):
        data = server.load_data()
        settings = values.pop("settings", {})
        data.update(values)
        data["settings"].update(settings)
        server.save_data(data)
        return data

    def test_a_round_trip_brings_back_choices_and_keys_but_no_sign_in(self):
        app = os.path.join(self.root, "gioco.sh")
        open(app, "wb").close()
        server.custom_add({"path": app, "name": "Mio"})
        data = self.save(favorites=["a"], hidden_games=["b"], playtime={"a": 100},
                         custom_covers={"a": "https://x/y.png", "b": "/home/x/y.png"},
                         settings={"sgdb_key": "S", "itad_key": "I", "steam_web_api_key": "SEGRETO",
                                   "steam_id": "IDENTITA", "theme": "black",
                                   "accent": "violet", "keep_awake": False})
        raw = backup.export(data, server.DEFAULT_DATA["settings"])
        self.assertNotIn(b"SEGRETO", raw)
        self.assertNotIn(b"IDENTITA", raw)
        self.assertNotIn(b"/home/x", raw)

        os.unlink(server.DATA_FILE)
        self.save(favorites=["c"], playtime={"a": 500}, settings={"steam_web_api_key": "MIA"})
        with patch.object(server, "_follow_play"), patch.object(server.discord_activity, "configure"):
            server._restore_backup(self.read(raw))
        restored = server.load_data()
        settings = restored["settings"]
        self.assertEqual((settings["sgdb_key"], settings["itad_key"]), ("S", "I"))
        self.assertEqual((settings["theme"], settings["accent"]), ("black", "violet"))
        self.assertIs(settings["keep_awake"], False)
        self.assertEqual(settings["steam_web_api_key"], "MIA")
        self.assertEqual(restored["favorites"], ["c", "a"])
        self.assertEqual(restored["hidden_games"], ["b"])
        self.assertEqual(restored["playtime"], {"a": 500})
        self.assertEqual([game["name"] for game in restored["custom_games"]], ["Mio"])

    def test_empty_keys_do_not_erase_the_ones_in_use(self):
        raw = backup.export({"settings": {"sgdb_key": ""}}, server.DEFAULT_DATA["settings"])
        self.assertNotIn("sgdb_key", self.read(raw)["settings"])

    def test_a_hud_that_cannot_start_does_not_stop_the_rest(self):
        raw = backup.export({"settings": {"hud_enabled": True, "theme": "white", "accent": "orange"}},
                            server.DEFAULT_DATA["settings"])
        with patch.object(server, "hud_controller", None), patch.object(server, "_follow_play"), \
             patch.object(server.discord_activity, "configure"), self.assertLogs(level="WARNING"):
            server._restore_backup(self.read(raw))
        self.assertEqual(server.load_data()["settings"]["theme"], "white")

    def test_a_backup_from_before_the_accents_keeps_its_color(self):
        raw = backup.export({"settings": {"theme": "ps5"}}, server.DEFAULT_DATA["settings"])
        settings = self.read(raw)["settings"]
        self.assertEqual((settings["theme"], settings["accent"]), ("aurora", "blue"))

    def test_refuses_other_files_and_newer_versions(self):
        for raw, reason in ((b"\xff\x00", "not_backup"), (b"[]", "not_backup"), (b"{}", "not_backup"),
                            (b"[" * 100000, "not_backup"),
                            (json.dumps({"kind": backup.KIND, "version": 2}).encode(), "newer")):
            with self.subTest(raw=raw[:9]), self.assertRaisesRegex(ValueError, reason):
                self.read(raw)

    def test_drops_values_of_the_wrong_kind(self):
        content = self.read(json.dumps({
            "kind": backup.KIND, "version": 1,
            "settings": {"theme": 5, "keep_awake": "si", "inventata": 1, "virtual_keyboard": False},
            "favorites": ["a", 3, None], "hidden_games": "abc", "custom_games": [1, {"name": 4}],
            "playtime": {"a": -1, "b": True, "c": 4}, "last_played": [],
            "custom_covers": {"a": "javascript:alert(1)", "b": "https://x/y"},
            "cover_positions": {"a": {"x": 50, "y": 101}, "b": {"x": 1, "y": 2}}}).encode())
        self.assertEqual(content["settings"], {"virtual_keyboard": False})
        self.assertEqual(content["favorites"], ["a"])
        self.assertEqual(content["hidden_games"], [])
        self.assertEqual(content["custom_games"], [{}])
        self.assertEqual(content["playtime"], {"c": 4})
        self.assertEqual(content["custom_covers"], {"b": "https://x/y"})
        self.assertEqual(content["cover_positions"], {"b": {"x": 1, "y": 2}})


class EndpointTests(DataTestCase):
    def test_hide_and_show_a_game(self):
        self.assertTrue(server.hide_game({"id": "a", "hidden": True})["is_hidden"])
        server.hide_game({"id": "a", "hidden": True})
        self.assertEqual(server.load_data()["hidden_games"], ["a"])
        server.hide_game({"id": "a", "hidden": False})
        self.assertEqual(server.load_data()["hidden_games"], [])
        with self.assertRaises(HTTPException):
            server.hide_game({"hidden": True})

    @unittest.skipUnless(LINUX, "Solo Linux")
    def test_options_answer_with_a_reason_to_translate(self):
        game = {"id": "steam_10", "category": "steam", "appid": 10}
        with patch.object(server, "cached_games", [game]), \
             patch.object(server.scanner, "get_steam_libraries", return_value=(self.root, [])), \
             patch.object(server.launch_options, "apply") as apply, \
             patch.object(server.launch_options, "state", side_effect=options.OptionsError("first_run")):
            for call, code in ((lambda: server.game_options("steam_10"), 409),
                               (lambda: server.game_options("altro"), 404),
                               (lambda: server.set_game_options({"id": "steam_10", "toggles": {"log": 1}}), 400),
                               (lambda: server.set_game_options({"id": "steam_10", "proton": 3}), 400)):
                with self.assertRaises(HTTPException) as caught:
                    call()
                self.assertEqual(caught.exception.status_code, code)
            apply.assert_not_called()


class InstalledGamesTests(unittest.TestCase):
    """La libreria segue i client: cio' che si installa compare senza premere nulla."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = os.path.join(folder.name, "steamapps")
        os.mkdir(self.library)
        for target, name, value in (
                (server.scanner, "get_steam_libraries", lambda: (folder.name, [self.library])),
                (server.scanner, "_epic_v2_installations_file", lambda: None),
                (server.scanner, "_nexus_profile_dir", lambda: None),
                (server.scanner, "_xdg_data_home", lambda: Path(folder.name)),
                (server.scanner.prism_local, "_homes", lambda home: [(home / "PrismLauncher", False)]),
                (server.scanner, "scan_default_launchers", lambda: [{"id": "launcher_steam", "name": "Steam"}]),
                (server.scanner.steam_local, "activity", lambda _steam: {}),
                (server, "_apply_steam_art", lambda _games, download: None),
                (server, "cached_games", []), (server, "_library_stamp", None),
                (server, "_library_revision", 0)):
            replaced = patch.object(target, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)
        self.install(1, "Primo")
        server.refresh_games_cache()

    def install(self, appid, name, state=4):
        with open(os.path.join(self.library, f"appmanifest_{appid}.acf"), "w", encoding="utf-8") as file:
            file.write(f'"appid" "{appid}"\n"name" "{name}"\n"StateFlags" "{state}"\n'
                       f'"installdir" "{name}"\n')

    def names(self):
        return {game["name"] for game in server.cached_games if game["id"] != "launcher_steam"}

    def test_a_game_appears_only_when_it_is_ready(self):
        self.assertEqual(server.games_revision(), {"revision": 0})
        self.install(2, "Secondo", 1026)            # sta ancora scaricando
        self.assertEqual(server.games_revision(), {"revision": 0})
        self.assertEqual(self.names(), {"Primo"})
        self.install(2, "Secondo", 4)
        self.assertEqual(server.games_revision(), {"revision": 1})
        self.assertEqual(self.names(), {"Primo", "Secondo"})
        self.install(2, "Secondo", 1030)            # un aggiornamento non lo toglie
        self.assertEqual(server.games_revision(), {"revision": 1})
        os.remove(os.path.join(self.library, "appmanifest_1.acf"))
        self.assertEqual(server.games_revision(), {"revision": 2})
        self.assertEqual(self.names(), {"Secondo"})

    def test_nothing_is_read_again_while_nothing_changes(self):
        with patch.object(server.scanner, "scan_all_games") as scan:
            server.games_revision()
        scan.assert_not_called()


class OverlayRequestsTests(unittest.TestCase):
    def test_spotify_opens_behind_feyora_when_the_overlay_is_there(self):
        overlay, players = MagicMock(), MagicMock()
        players.open_players.return_value = []
        with patch.object(server, "_linux_media", return_value=(players, None)), patch.object(server, "hud_controller", overlay), \
                patch.object(server.sys, "platform", "linux"), \
                patch.object(server, "_open_uri") as open_uri:
            self.assertEqual(server.open_external({"target": "spotify"}), {"ok": True})
            overlay.remote.assert_called_once_with({"type": "player"})
            open_uri.assert_not_called()
            overlay.has_overlay.return_value = False
            self.assertEqual(server.open_external({"target": "spotify"}), {"ok": True})
            open_uri.assert_called_once_with("spotify:", foreground=False)
            players.open_players.return_value = [{"bus": "org.mpris.MediaPlayer2.spotify"}]
            self.assertEqual(server.open_external({"target": "spotify"}), {"ok": True})
            open_uri.assert_called_once()       # gia' aperto: non deve venire davanti


if __name__ == "__main__":
    unittest.main()
