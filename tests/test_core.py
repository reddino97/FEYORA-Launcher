import os
import sys
import io
import tempfile
import threading
import time
import unittest
import asyncio
import hashlib
import json
import shlex
import subprocess
import zipfile
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import scanner
import epic_account
import gamescope_hud
import server
import store


class WindowsImportTests(unittest.TestCase):
    def test_the_server_does_not_need_modules_that_windows_lacks(self):
        code = """
import sys
import psutil, requests, uvicorn      # le librerie esterne hanno gia' le loro versioni per Windows
class Missing:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("fcntl", "pwd", "grp", "termios", "pty", "gi"):
            raise ImportError(name)
for name in ("fcntl", "pwd", "grp", "termios", "pty"):
    sys.modules.pop(name, None)
sys.meta_path.insert(0, Missing())
import types
sys.modules["launchers"] = types.ModuleType("launchers")      # caricato solo su Linux
import server
"""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, "-B", "-c", code], cwd=root, capture_output=True, text=True, timeout=60,
                env={**os.environ, "PYTHONPATH": root, "FEYORA_DATA_DIR": folder})
        self.assertEqual(result.returncode, 0, result.stderr[-800:])


class LauncherDiscoveryTests(unittest.TestCase):
    def test_missing_launchers_expose_official_install_action(self):
        with patch.object(scanner, "_detect_steam_exe", return_value=None), \
             patch.object(scanner, "_detect_epic_exe", return_value=None):
            launchers = scanner.scan_default_launchers()

        self.assertEqual({item["launcher_key"] for item in launchers}, {"steam", "epic"})
        for item in launchers:
            self.assertTrue(item["launcher_missing"])
            self.assertIsNone(item["launch_cmd"])
            self.assertTrue(item["install_url"].startswith("https://"))

    def test_installed_launcher_exposes_executable_and_launch_uri(self):
        with patch.object(scanner, "_detect_steam_exe", return_value=r"C:\Steam\steam.exe"), \
             patch.object(scanner, "_detect_epic_exe", return_value=r"C:\Epic\EpicGamesLauncher.exe"):
            launchers = scanner.scan_default_launchers()

        for item in launchers:
            self.assertFalse(item["launcher_missing"])
            self.assertTrue(item["launch_exe"].lower().endswith(".exe"))
            self.assertTrue(item["launch_cmd"])
            self.assertIsNone(item["install_url"])


class LinuxLaunchTests(unittest.TestCase):
    def test_open_uri_uses_desktop_uri_handler_on_linux(self):
        with patch.object(server.sys, "platform", "linux"), \
             patch.object(server.subprocess, "Popen") as popen:
            server._open_uri("steam://rungameid/42")

        popen.assert_called_once_with(
            ["xdg-open", "steam://rungameid/42"], close_fds=True)

    def test_steam_game_launch_starts_client_silently(self):
        game = {"id": "steam_42", "appid": "42", "category": "steam", "name": "Game"}
        with patch.object(server.sys, "platform", "linux"), \
             patch.object(scanner, "_detect_steam_exe", return_value="/usr/bin/steam"), \
             patch.object(server, "cached_games", [game]), \
             patch.object(server, "load_data", return_value={}), \
             patch.object(server, "save_data"), \
             patch.object(server.cache_manager, "set_game_mode"), \
             patch.object(server.subprocess, "Popen") as popen:
            with self.assertLogs(level="INFO") as captured:
                result = server.launch_game({"id": "steam_42"})

        self.assertEqual(result["status"], "launched")
        popen.assert_called_once_with(
            ["/usr/bin/steam", "-silent", "-applaunch", "42"], close_fds=True)
        self.assertTrue(any("Steam launch:" in line and "appid=42" in line
                            for line in captured.output))

    def test_steam_game_launch_falls_back_when_client_command_is_missing(self):
        game = {"id": "steam_42", "appid": "42", "category": "steam", "name": "Game"}
        with patch.object(server.sys, "platform", "linux"), \
             patch.object(scanner, "_detect_steam_exe", return_value=None), \
             patch.object(server, "cached_games", [game]), \
             patch.object(server, "load_data", return_value={}), \
             patch.object(server, "save_data"), \
             patch.object(server.cache_manager, "set_game_mode"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.launch_game({"id": "steam_42"})

        self.assertEqual(result["status"], "launched")
        open_uri.assert_called_once_with("steam://rungameid/42")

    def test_gamescope_launch_injects_renderer_into_game_process(self):
        with tempfile.TemporaryDirectory() as layer_dir:
            for name in (
                "libfeyora_gamescope_hud.so",
                "libfeyora_gamescope_glx.so",
                "VK_LAYER_FEYORA_gamescope_hud.json",
            ):
                open(os.path.join(layer_dir, name), "w", encoding="utf-8").close()
            with patch.dict(os.environ, {
                "FEYORA_GAMESCOPE_LAYER_DIR": layer_dir,
                "XDG_RUNTIME_DIR": layer_dir,
            }, clear=True), patch.object(
                server.shutil, "which", return_value="/usr/bin/gamescope"
            ):
                command, environment = server._gamescope_game_command(["game-bin"])

        self.assertEqual(command[:5], [
            "/usr/bin/gamescope", "--backend", "wayland", "-f", "--",
        ])
        self.assertEqual(command[5], "env")
        self.assertIn("WAYLAND_DISPLAY=", command)
        self.assertIn(f"VK_ADD_LAYER_PATH={layer_dir}", command)
        self.assertIn(
            "VK_INSTANCE_LAYERS=VK_LAYER_FEYORA_gamescope_hud", command)
        self.assertIn(
            f"LD_PRELOAD={os.path.join(layer_dir, 'libfeyora_gamescope_glx.so')}",
            command,
        )
        self.assertEqual(command[-1], "game-bin")
        self.assertNotIn("VK_INSTANCE_LAYERS", environment)
        self.assertNotIn("VK_ADD_LAYER_PATH", environment)
        self.assertEqual(environment["FEYORA_GAMESCOPE_SESSION"], "1")

    def test_gamescope_uses_the_primary_monitor_not_the_whole_desktop(self):
        two_monitors = (
            "Screen 0: minimum 16 x 16, current 4480 x 1440, maximum 32767 x 32767\n"
            "HDMI-1 connected 1920x1080+0+0 (normal left inverted) 340mm x 190mm\n"
            "DP-2 disconnected (normal left inverted)\n"
            "DP-3 connected primary 2560x1440+1920+0 (normal left inverted) 600mm x 340mm\n"
        )
        cases = (
            (two_monitors, ["-w", "2560", "-h", "1440"]),
            (two_monitors.replace("primary ", ""), ["-w", "1920", "-h", "1080"]),
            ("", []),
        )
        for output, expected in cases:
            with self.subTest(expected=expected), patch.object(
                    server.subprocess, "run", return_value=MagicMock(stdout=output)):
                self.assertEqual(server._gamescope_resolution_arguments(), expected)
        with patch.object(server.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(server._gamescope_resolution_arguments(), [])

    def test_session_launch_does_not_nest_gamescope_or_inject_code(self):
        with patch.dict(os.environ, {"FEYORA_GAMESCOPE_SESSION": "1",
                                     "FEYORA_GAMESCOPE_HUD_LAYER": "0"}):
            self.assertEqual(server._gamescope_game_command(["game-bin"]), (["game-bin"], None))

    @unittest.skipUnless(sys.platform.startswith("linux"), "script Linux")
    def test_gamescope_script_uses_the_primary_monitor(self):
        root = os.path.dirname(os.path.abspath(server.__file__))
        with tempfile.TemporaryDirectory() as folder:
            def script(name, body):
                path = os.path.join(folder, name)
                with open(path, "w", encoding="utf-8") as file:
                    file.write("#!/bin/sh\n" + body)
                os.chmod(path, 0o755)

            script("xrandr", "cat <<'END'\n"
                   "Screen 0: minimum 16 x 16, current 4480 x 1440, maximum 32767 x 32767\n"
                   "HDMI-1 connected 1920x1080+0+0 (normal) 340mm x 190mm\n"
                   "DP-3 connected primary 2560x1440+1920+0 (normal) 600mm x 340mm\nEND\n")
            script("gamescope", 'echo "ARGS $*"\n')
            result = server.subprocess.run(
                ["bash", os.path.join(root, "run-gamescope.sh")],
                env={"PATH": folder + os.pathsep + os.environ["PATH"],
                     "XDG_RUNTIME_DIR": folder},
                capture_output=True, text=True, check=True)
        self.assertNotIn("LD_PRELOAD", result.stdout)
        self.assertIn("-f -w 2560 -h 1440 -- env WAYLAND_DISPLAY= ", result.stdout)

    def test_system_volume_reads_and_changes_the_default_output(self):
        calls = []

        def fake_run(command, **_options):
            calls.append(command[1:])
            return MagicMock(returncode=0, stdout="Volume: 0.45 [MUTED]\n")

        with patch.object(server.subprocess, "run", side_effect=fake_run):
            self.assertEqual(server.get_system_volume(), {"volume": 45, "muted": True})
            server.change_system_volume({"action": "up"})
            with self.assertRaises(server.HTTPException) as invalid:
                server.change_system_volume({"action": "rm"})
        self.assertIn(["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"], calls)
        self.assertEqual(invalid.exception.status_code, 400)
        with patch.object(server.subprocess, "run", side_effect=FileNotFoundError):
            with self.assertRaises(server.HTTPException) as missing:
                server.get_system_volume()
        self.assertEqual(missing.exception.status_code, 503)

    def test_launch_does_not_invent_playtime(self):
        game = {"id": "steam_42", "appid": "42", "category": "steam", "name": "Game"}
        state = {"playtime": {"steam_42": 2.5}}
        with patch.object(server.sys, "platform", "linux"), \
             patch.object(scanner, "_detect_steam_exe", return_value="/usr/bin/steam"), \
             patch.object(server, "cached_games", [game]), \
             patch.object(server, "load_data", return_value=state), \
             patch.object(server, "save_data"), \
             patch.object(server.cache_manager, "set_game_mode"), \
             patch.object(server.subprocess, "Popen"), \
             patch.object(server.playtime_tracker, "track") as track:
            server.launch_game({"id": "steam_42"})
            self.assertEqual(state["playtime"], {"steam_42": 2.5})
            track.call_args.args[1](1800)
        self.assertEqual(state["playtime"], {"steam_42": 3.0})

    def test_running_external_steam_launches_with_visible_hud_warning(self):
        game = {"id": "steam_42", "appid": "42", "category": "steam", "name": "Game"}
        state = {"settings": {"hud_enabled": True}}
        wrapped_command = ["/usr/bin/gamescope", "--", "steam", "-applaunch", "42"]
        wrapped_environment = {"FEYORA_GAMESCOPE_SESSION": "1"}
        with patch.object(server.sys, "platform", "linux"), \
             patch.object(scanner, "_detect_steam_exe", return_value="/usr/bin/steam"), \
             patch.object(server, "cached_games", [game]), \
             patch.object(server, "load_data", return_value=state), \
             patch.object(server, "save_data"), \
             patch.object(server.cache_manager, "set_game_mode"), \
             patch.object(server, "_gamescope_game_command",
                          return_value=(wrapped_command, wrapped_environment)), \
             patch.object(server, "_steam_is_running_outside_gamescope",
                          return_value=True), \
             patch.object(server.subprocess, "Popen") as popen:
            result = server.launch_game({"id": "steam_42"})

        self.assertEqual(result["status"], "launched")
        self.assertIn("overlay FEYORA potrebbe non essere visibile",
                      result["hud_warning"])
        popen.assert_called_once_with(
            wrapped_command, close_fds=True, env=wrapped_environment)

    def test_epic_game_launch_uses_launcher_uri(self):
        game = {
            "id": "epic_namespace:item:artifact",
            "app_name": "namespace:item:artifact",
            "category": "epic",
            "name": "Game",
        }
        with patch.object(server, "cached_games", [game]), \
             patch.object(server, "load_data", return_value={}), \
             patch.object(server, "save_data"), \
             patch.object(server.cache_manager, "set_game_mode"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.launch_game({"id": game["id"]})

        self.assertEqual(result["status"], "launched")
        open_uri.assert_called_once_with(
            "com.epicgames.launcher://apps/namespace%3Aitem%3Aartifact?action=launch&silent=true")


    def test_epic_v2_installations_are_read_from_xdg_data_home(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_dir = os.path.join(temp_dir, "games", "sample")
            os.makedirs(game_dir)
            installations_dir = os.path.join(temp_dir, "com.epicgames.eglv2")
            os.makedirs(installations_dir)
            record = {
                "installationId": "install-1",
                "complete": True,
                "dir": game_dir,
                "namespace": "namespace",
                "itemId": "item",
                "artifactId": "artifact",
                "displayName": "Sample Game",
            }
            installations_file = os.path.join(installations_dir, "installations.jsonl")
            with open(installations_file, "w", encoding="utf-8") as stream:
                stream.write(json.dumps(record) + "\n")

            with patch.object(scanner.sys, "platform", "linux"), \
                 patch.dict(os.environ, {"XDG_DATA_HOME": temp_dir}):
                detected_file = scanner._epic_v2_installations_file()
                games = scanner.scan_epic_games()

        self.assertEqual(detected_file, installations_file)
        self.assertIn(("Sample Game", "epic_namespace:item:artifact"),
                      [(game["name"], game["id"]) for game in games])

    def test_epic_launcher_is_detected_from_linux_path(self):
        with patch.object(scanner.sys, "platform", "linux"), \
             patch.object(scanner.shutil, "which", return_value="/usr/bin/epic-games-launcher") as which:
            result = scanner._detect_epic_exe()

        self.assertEqual(result, "/usr/bin/epic-games-launcher")
        which.assert_called_once_with("epic-games-launcher")

    def _create_nexus_profile(self, data_home):
        profile = os.path.join(data_home, "nexus", "profile")
        shortcut_dir = os.path.join(profile, "shortcuts")
        library = os.path.join(data_home, "nexus-library")
        install_dir = os.path.join(library, "Sample-Game")
        os.makedirs(shortcut_dir)
        os.makedirs(install_dir)

        launcher = os.path.join(data_home, "Nexus Launcher.AppImage")
        with open(launcher, "w", encoding="utf-8") as stream:
            stream.write("AppImage test fixture")
        os.chmod(launcher, 0o755)

        profile_id = hashlib.sha256(os.fsencode(os.path.realpath(profile))).hexdigest()[:12]
        launch_script = os.path.join(shortcut_dir, "launch-game")
        with open(launch_script, "w", encoding="utf-8") as stream:
            stream.write(
                "#!/bin/sh\n"
                f"# X-Nexus-Profile={profile_id}\n"
                "unset APPIMAGE APPDIR\n"
                f"export XDG_DATA_HOME={shlex.quote(data_home)}\n"
                f"export NEXUS_LAUNCHER_BINARY={shlex.quote(launcher)}\n"
                f"exec {shlex.quote(launcher)} --profile {shlex.quote(profile)} "
                "--launch-game \"$@\"\n"
            )
        os.chmod(launch_script, 0o755)

        receipt = {
            "schema": 5,
            "state": "complete",
            "title": "Sample Game",
            "directoryName": "Sample-Game",
            "library": {"path": library},
        }
        receipt_path = os.path.join(profile, "rust-install-game-123.json")
        with open(receipt_path, "w", encoding="utf-8") as stream:
            json.dump(receipt, stream)
        return profile, launch_script

    def test_nexus_receipts_are_scanned_and_launched_via_managed_script(self):
        with tempfile.TemporaryDirectory() as data_home:
            profile, launch_script = self._create_nexus_profile(data_home)
            with patch.object(scanner.sys, "platform", "linux"), \
                 patch.dict(os.environ, {"XDG_DATA_HOME": data_home}):
                games = scanner.scan_nexus_games()

                self.assertEqual(len(games), 1)
                game = games[0]
                self.assertEqual(game["id"], "nexus_game-123")
                self.assertEqual(game["name"], "Sample Game")
                self.assertEqual(game["nexus_profile"], os.path.realpath(profile))

                with patch.object(server, "cached_games", [game]), \
                     patch.object(server, "load_data", return_value={}), \
                     patch.object(server, "save_data"), \
                     patch.object(server.cache_manager, "set_game_mode"), \
                     patch.object(server.subprocess, "Popen") as popen:
                    result = server.launch_game({"id": game["id"]})

        self.assertEqual(result["status"], "launched")
        popen.assert_called_once_with([launch_script, "game-123"], close_fds=True)

    def test_nexus_games_survive_a_moved_launcher(self):
        """Da AppImage a pacchetto lo script di Nexus punta a un file che non c'e' piu'."""
        with tempfile.TemporaryDirectory() as data_home:
            profile, _script = self._create_nexus_profile(data_home)
            os.remove(os.path.join(data_home, "Nexus Launcher.AppImage"))
            packaged = "/usr/bin/nexus-launcher"
            with patch.object(scanner.sys, "platform", "linux"), \
                 patch.dict(os.environ, {"XDG_DATA_HOME": data_home}):
                with patch.object(scanner.host, "which", return_value=None):
                    self.assertEqual(scanner.scan_nexus_games(), [])

                    # Senza pacchetto vale la voce di menu creata dall'AppImage.
                    moved = os.path.join(data_home, "Nexus nuovo.AppImage")
                    with open(moved, "w", encoding="utf-8") as stream:
                        stream.write("AppImage test fixture")
                    os.chmod(moved, 0o755)
                    os.makedirs(os.path.join(data_home, "applications"))
                    entry = os.path.join(data_home, "applications", "org.xodusgaming.nexus.desktop")
                    with open(entry, "w", encoding="utf-8") as stream:
                        stream.write(f'[Desktop Entry]\nExec="{moved}"\n')
                    self.assertEqual(server._nexus_game_command(scanner.scan_nexus_games()[0])[0], moved)

                with patch.object(scanner.host, "which", return_value=packaged):
                    game = scanner.scan_nexus_games()[0]
                    self.assertEqual(server._nexus_game_command(game), [
                        packaged, "--profile", os.path.realpath(profile),
                        "--launch-game", "game-123"])

    def test_home_music_widget_uses_the_open_linux_player(self):
        import asyncio
        import gamescope_media
        track = {"bus": "b", "key": "s", "name": "Spotify", "dedicated": True, "playing": True,
                 "title": "Sun", "artist": "A", "art": "", "position": 3.0, "length": 9.0}
        browser = {**track, "name": "Chrome", "dedicated": False}
        with patch.object(server.sys, "platform", "linux"), \
             patch.object(server, "_linux_players", None), \
             patch.object(gamescope_media.MediaPlayers, "open_players",
                          return_value=[browser, track]) as players, \
             patch.object(gamescope_media, "_bus_call") as call:
            state = asyncio.run(server.get_media())
            self.assertEqual((state["active"], state["app"], state["title"], state["has_thumb"]),
                             (True, "Spotify", "Sun", False))
            self.assertEqual(asyncio.run(server.media_control({"cmd": "toggle"})), {"ok": True})
            self.assertEqual(call.call_args.args[-1], "PlayPause")
            players.return_value = [browser]
            self.assertEqual(asyncio.run(server.get_media()), {"available": True, "active": False})
            self.assertEqual(asyncio.run(server.media_control({"cmd": "next"})), {"ok": False})

    def test_microsoft_catalog_answers(self):
        self.assertEqual(server.store._ms_ids_from_suggest(
            {"Results": [{"Products": [{"ProductId": "A"}, {}]}, {"Products": [{"ProductId": "B"}]}]}, 5),
            ["A", "B"])
        self.assertIsNone(server.store._ms_ids_from_suggest({"x": 1}, 5))
        options = server.store.make_opts({})
        with patch.object(server.store, "_get", return_value=[{"siglId": "x"}, {"id": "A"}, {"id": "B"}]), \
             patch.object(server.store, "ms_products") as products:
            server.store.ms_new(options, 1)
        products.assert_called_once_with(["A"], options)

    def test_nexus_copies_details_and_artwork(self):
        with tempfile.TemporaryDirectory() as data_home:
            profile, _script = self._create_nexus_profile(data_home)
            library = os.path.join(data_home, "nexus-library")
            os.makedirs(os.path.join(library, "Sample-Game-2"))
            with open(os.path.join(profile, "rust-install-game-456.json"), "w", encoding="utf-8") as stream:
                json.dump({"schema": 5, "state": "complete", "title": "Sample Game", "bytes": 42,
                           "base": "9NBLGGH2JHXJ", "offer": "9NXP44L49SHJ",
                           "directoryName": "Sample-Game-2", "library": {"path": library}}, stream)
            with open(os.path.join(profile, "launcher-state.json"), "w", encoding="utf-8") as stream:
                json.dump({"gamePreferences": {"game-456": {"lastPlayed": "2026-12-28T15:29:03.725Z"},
                                               "game-123": {"lastPlayed": None}}}, stream)
            with patch.object(scanner.sys, "platform", "linux"), \
                 patch.dict(os.environ, {"XDG_DATA_HOME": data_home}):
                games = scanner.scan_nexus_games()
        self.assertEqual([game["name"] for game in games], ["Sample Game", "Sample Game (2)"])
        self.assertEqual([game["size_bytes"] for game in games], [0, 42])
        self.assertEqual([int(game["last_played"]) for game in games], [0, 1798471743])

        saved = {}
        catalog = {"9NBLGGH2JHXJ": {"cover": "https://example.test/c.png", "background": None},
                   "9NXP44L49SHJ": {"cover": "https://example.test/x.png",
                                    "background": "https://example.test/b.png"}}
        with patch.object(server, "cached_games", games), \
             patch.object(server, "load_data", return_value={}), \
             patch.object(server.cache_manager, "get", side_effect=lambda _c, key: saved.get(key)), \
             patch.object(server.cache_manager, "put",
                          side_effect=lambda _c, key, value, **_o: saved.update({key: value})), \
             patch.object(server.store, "ms_artwork", return_value=catalog) as download:
            first = server.games_art()
            self.assertEqual(server.games_art(), first)
        download.assert_called_once()
        self.assertEqual(first["games"]["nexus_game-456"], {
            "cover": "https://example.test/c.png", "background": "https://example.test/b.png"})
        self.assertEqual(first["games"]["nexus_game-123"], {"cover": None, "background": None})


class GamescopeHudTests(unittest.TestCase):
    def test_guide_button_opens_and_closes_hud(self):
        self.assertEqual(gamescope_hud.decode_controller_event(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_MODE, 1), "toggle")
        self.assertIsNone(gamescope_hud.decode_controller_event(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_MODE, 0))

    def test_controller_navigation_ignores_unrelated_keys(self):
        self.assertEqual(gamescope_hud.decode_controller_event(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_DPAD_DOWN, 1), "next")
        self.assertEqual(gamescope_hud.decode_controller_event(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_SOUTH, 1), "confirm")
        self.assertIsNone(gamescope_hud.decode_controller_event(
            gamescope_hud.EV_KEY, 30, 1))

    def test_linux_hud_requires_a_desktop_runtime_directory(self):
        manager = gamescope_hud.GamescopeHudManager()
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": ""}):
            with self.assertRaisesRegex(RuntimeError, "XDG_RUNTIME_DIR"):
                manager.start()

    def test_shared_hud_state_round_trips_visibility_and_selection(self):
        with tempfile.TemporaryDirectory() as runtime_dir:
            state_path = os.path.join(runtime_dir, "hud-state")
            writer = gamescope_hud._SharedHudState(state_path, create=True)
            reader = gamescope_hud._SharedHudState(state_path)
            try:
                writer.update(visible=True, selected=2)
                self.assertEqual(reader.read(), (True, 2))
                writer.update(visible=False)
                self.assertEqual(reader.read(), (False, 2))
            finally:
                reader.close()
                writer.close()

    def test_hud_host_shares_state_with_gamescope_layer(self):
        manager = gamescope_hud.GamescopeHudManager()
        process = MagicMock()
        process.pid = 1234
        process.poll.return_value = None
        child_environment = {}

        def start_process(_command, env, close_fds, pass_fds, **_pipe):
            child_environment.update(env)
            os.write(pass_fds[0], b"ready")
            return process

        with tempfile.TemporaryDirectory() as runtime_dir:
            state_path = os.path.join(runtime_dir, "hud-state")
            with patch.dict(os.environ, {
                "FEYORA_GAMESCOPE_SESSION": "1",
                "FEYORA_HUD_STATE_PATH": state_path,
                "XDG_RUNTIME_DIR": runtime_dir,
                "DISPLAY": ":2",
                "WAYLAND_DISPLAY": "wayland-0",
            }), patch.object(
                gamescope_hud.subprocess, "Popen", side_effect=start_process
            ):
                manager.start()
                self.assertEqual(child_environment["FEYORA_HUD_STATE_PATH"], state_path)
                self.assertEqual(child_environment["WAYLAND_DISPLAY"], "wayland-0")
                manager.stop()

            state = gamescope_hud._SharedHudState(state_path)
            try:
                self.assertEqual(state.read(), (False, 0))
            finally:
                state.close()


class StoreCacheTests(unittest.TestCase):
    def test_concurrent_requests_are_deduplicated(self):
        store.clear_cache()
        calls = [0]
        lock = threading.Lock()

        def load():
            with lock:
                calls[0] += 1
            time.sleep(0.05)
            return "value"

        with ThreadPoolExecutor(max_workers=6) as pool:
            result = list(pool.map(lambda _: store.cached(("test",), 30, load), range(6)))

        self.assertEqual(calls[0], 1)
        self.assertEqual(result, ["value"] * 6)

    def test_expired_entry_is_reloaded(self):
        store.clear_cache()
        calls = [0]

        def load():
            calls[0] += 1
            return calls[0]

        self.assertEqual(store.cached(("ttl",), 0.01, load), 1)
        time.sleep(0.02)
        self.assertEqual(store.cached(("ttl",), 0.01, load), 2)


class DataPersistenceTests(unittest.TestCase):
    def test_save_and_load_use_valid_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_file = os.path.join(temp_dir, "launcher_data.json")
            with patch.object(server, "DATA_FILE", data_file):
                payload = {"settings": {"lang": "it"}, "favorites": ["launcher_steam"]}
                server.save_data(payload)
                self.assertTrue(os.path.isfile(data_file))
                self.assertEqual(server.load_data()["favorites"], ["launcher_steam"])


class SteamOwnedLibraryTests(unittest.TestCase):
    def setUp(self):
        # Qui i pacchetti degli emulatori sono quelli Windows, su qualunque sistema
        # girino i test; quelli Linux stanno in test_emulators_linux.py.
        windows = patch.object(server, "LINUX_EMULATORS", False)
        windows.start()
        self.addCleanup(windows.stop)

    def test_qr_origin_check_allows_same_local_origin_variants_only(self):
        pair = {"base_url": "http://192.168.1.20:54321", "token": "token"}

        self.assertTrue(server._steam_pair_origin_allowed(None, pair))
        self.assertTrue(server._steam_pair_origin_allowed("http://192.168.1.20:54321", pair))
        self.assertTrue(server._steam_pair_origin_allowed("http://192.168.1.20:54321/", pair))
        self.assertFalse(server._steam_pair_origin_allowed("http://192.168.1.21:54321", pair))
        self.assertFalse(server._steam_pair_origin_allowed("http://192.168.1.20:54322", pair))
        self.assertFalse(server._steam_pair_origin_allowed("https://192.168.1.20:54321", pair))
        self.assertFalse(server._steam_pair_origin_allowed("null", pair))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/save-key/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/save-key/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "https://unusual-browser-origin.invalid", pair,
            method="POST", path="/save-key/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/save-key/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/callback/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/epic/start/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "https://unusual-browser-origin.invalid", pair,
            method="POST", path="/epic/submit/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/emu/upload/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/epic/submit/another-token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="GET", path="/epic/submit/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/remote/input/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/remote/input/other-token"))

    def test_remote_input_validation_is_allowlisted_and_bounded(self):
        self.assertEqual(server._steam_remote_validate_event(
            {"type": "mouse_move", "dx": -120, "dy": 120}),
            {"type": "mouse_move", "dx": -120, "dy": 120})
        self.assertEqual(server._steam_remote_validate_event(
            {"type": "type_text", "text": "Ciao!"}),
            {"type": "type_text", "text": "Ciao!"})
        for event in (
            {"type": "mouse_move", "dx": 121, "dy": 0},
            {"type": "mouse_button", "button": "middle", "down": True},
            {"type": "key", "key": "DELETE"},
            {"type": "type_text", "text": "x" * 257},
            {"type": "shell", "command": "anything"},
        ):
            with self.subTest(event=event), self.assertRaises(ValueError):
                server._steam_remote_validate_event(event)

    def test_remote_control_requires_activation_and_accepts_only_current_session(self):
        pair = {"token": "test-token", "expires": time.time() + 60,
                "remote_enabled": False, "remote_window_started": time.monotonic(),
                "remote_request_count": 0, "remote_mouse_down": False}
        with patch.object(server, "_steam_setup", pair), \
             patch.object(server, "sys", SimpleNamespace(platform="win32")), \
             patch.object(server, "_windows_remote_input") as inject:
            with self.assertRaises(server.HTTPException) as error:
                server.helper_remote_input("test-token", {"type": "key", "key": "ENTER"})
            self.assertEqual(error.exception.status_code, 403)

            server.helper_remote_enable("test-token")
            result = server.helper_remote_input("test-token", {"type": "key", "key": "ENTER"})
            self.assertEqual(result, {"ok": True})
            inject.assert_called_once_with({"type": "key", "key": "ENTER"})

            server.helper_remote_disable("test-token")
            self.assertFalse(pair["remote_enabled"])
            with self.assertRaises(server.HTTPException) as error:
                server.helper_remote_input("test-token", {"type": "key", "key": "ENTER"})
            self.assertEqual(error.exception.status_code, 403)

    def test_epic_catalog_items_are_loaded_concurrently_and_filtered(self):
        import threading

        barrier = threading.Barrier(2, timeout=2)
        records = [
            {"appName": "game_b", "namespace": "ns", "catalogItemId": "b"},
            {"appName": "game_a", "namespace": "ns", "catalogItemId": "a"},
        ]

        def library_page(url, access_token, params=None):
            return {"records": records, "responseMetadata": {}}

        def catalog_item(asset, access_token):
            barrier.wait()
            return {"categories": [{"path": "applications"}], "title": asset["appName"]}

        with patch.object(epic_account.cache_manager, "get", return_value=None), \
             patch.object(epic_account.cache_manager, "put"), \
             patch.object(epic_account, "_get_access_token", return_value="test-access-token"), \
             patch.object(epic_account, "_epic_get", side_effect=library_page), \
             patch.object(epic_account, "_catalog_item", side_effect=catalog_item):
            games = epic_account.get_owned_games(force=True)

        self.assertEqual([game["name"] for game in games], ["game_a", "game_b"])

    def test_qr_page_shows_key_form_only_after_steam_login(self):
        pair = {"steam_id": "76561198000000000", "status": "steam_connected",
                "expires": time.time() + 60, "token": "test-token"}
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "is_connected", return_value=False):
            page = server._feyora_helper_page("test-token")

        self.assertIn('action="/save-key/test-token"', page)
        self.assertIn('name="key" type="password"', page)
        self.assertIn("inviata tramite HTTP", page)

    def test_helper_home_shows_connected_store_state_and_other_stores(self):
        pair = {"steam_id": "76561198000000000", "status": "complete",
                "existing_accounts": {"steam": False}, "expires": time.time() + 60,
                "token": "test-token"}
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_local, "available", return_value=False), \
             patch.object(server.xbox_library, "available", return_value=False), \
             patch.object(server.scanner, "nexus_launcher", return_value="nexus-launcher"), \
             patch.object(server, "_remote_available", return_value=True), \
             patch.object(server.epic_account, "is_connected", return_value=False):
            page = server._feyora_helper_page("test-token")

        self.assertIn("FEYORA Helper", page)
        self.assertIn("Connesso a FEYORA", page)
        self.assertIn('action="/epic/start/test-token"', page)
        self.assertIn("Collega Epic Games", page)
        self.assertIn("installati con l’app Xbox" if sys.platform == "win32"
                      else "Apri Nexus sul PC", page)
        self.assertIn("File di sistema per gli emulatori", page)
        self.assertIn("rpcs3_firmware", page)
        self.assertIn("Telecomando PC", page)
        self.assertIn("Attiva telecomando", page)
        self.assertIn("remote-left-hold", page)

    def test_helper_system_file_upload_stages_only_allowlisted_file_types(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        payload = b"test-bios-content"

        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/emu/upload/test-token",
                           "query_string": b"kind=duckstation_bios&filename=system.bin",
                           "headers": [(b"content-length", str(len(payload)).encode()),
                                       (b"accept-language", b"it-IT,it;q=0.9")]}, receive)
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.paths, "EMULATORS_DIR", temp_dir):
            result = asyncio.run(server.helper_upload_system_file("test-token", request))
            self.assertTrue(result["ok"])
            self.assertEqual(result["size"], len(payload))
            self.assertEqual(result["statuses"]["duckstation_bios"]["state"], "received")
            with open(result["path"], "rb") as received:
                self.assertEqual(received.read(), payload)
            self.assertTrue(result["path"].endswith(os.path.join("DuckStation", "bios", "system.bin")))

    def test_helper_system_file_upload_rejects_bad_extension(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        request = Request({"type": "http", "method": "POST", "path": "/emu/upload/test-token",
                           "query_string": b"kind=pcsx2_bios&filename=payload.zip"})
        with patch.object(server, "_steam_pair_is_current", return_value=pair):
            with self.assertRaises(server.HTTPException) as error:
                asyncio.run(server.helper_upload_system_file("test-token", request))
        self.assertEqual(error.exception.status_code, 400)

    def test_staged_duckstation_bios_uses_portable_emulator_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            emulator_root = os.path.join(temp_dir, "emulators")
            executable_dir = os.path.join(emulator_root, "DuckStation")
            source_dir = os.path.join(emulator_root, "system-files", "DuckStation", "bios")
            os.makedirs(executable_dir)
            os.makedirs(source_dir)
            with open(os.path.join(source_dir, "system.bin"), "wb") as bios_file:
                bios_file.write(b"bios")
            with patch.object(server.paths, "EMULATORS_DIR", emulator_root):
                server._integrate_staged_emulator_files("duckstation", executable_dir)
            self.assertTrue(os.path.isfile(os.path.join(executable_dir, "portable.txt")))
            with open(os.path.join(executable_dir, "bios", "system.bin"), "rb") as bios_file:
                self.assertEqual(bios_file.read(), b"bios")

    def test_helper_system_file_status_reports_staged_and_manual_firmware(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            firmware_dir = os.path.join(temp_dir, "system-files", "RPCS3", "firmware")
            nand_dir = os.path.join(temp_dir, "system-files", "Dolphin", "nand")
            os.makedirs(firmware_dir)
            os.makedirs(nand_dir)
            with open(os.path.join(firmware_dir, "PS3UPDAT.PUP"), "wb") as firmware:
                firmware.write(b"firmware")
            with open(os.path.join(nand_dir, "nand.bin"), "wb") as nand:
                nand.write(b"nand backup")
            with patch.object(server.paths, "EMULATORS_DIR", temp_dir):
                statuses = server._helper_system_file_statuses()
                pair = {"expires": time.time() + 60, "token": "test-token"}
                with patch.object(server, "_steam_pair_is_current", return_value=pair):
                    page = server._feyora_helper_page("test-token")

        self.assertEqual(statuses["rpcs3_firmware"]["state"], "manual")
        self.assertIn("File → Install Firmware", statuses["rpcs3_firmware"]["detail"])
        self.assertEqual(statuses["dolphin_nand"]["state"], "manual")
        self.assertIn("Importa backup NAND BootMii", statuses["dolphin_nand"]["detail"])
        self.assertEqual(statuses["duckstation_bios"]["state"], "missing")
        self.assertIn('data-file-state="rpcs3_firmware">Manca un passaggio', page)
        self.assertIn('data-send="retroarch_bios"', page)

    def test_retroarch_system_files_are_placed_in_standard_system_folder(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = os.path.join(temp_dir, "RetroArch")
            executable_dir = install_dir
            staged_dir = os.path.join(temp_dir, "system-files", "RetroArch", "system")
            os.makedirs(staged_dir)
            os.makedirs(install_dir)
            with open(os.path.join(install_dir, "retroarch.exe"), "wb") as executable:
                executable.write(b"exe")
            with open(os.path.join(staged_dir, "example.bin"), "wb") as bios:
                bios.write(b"bios")
            with patch.object(server.paths, "EMULATORS_DIR", temp_dir):
                server._integrate_staged_emulator_files("retroarch", executable_dir)
                statuses = server._helper_system_file_statuses()
            with open(os.path.join(install_dir, "system", "example.bin"), "rb") as bios:
                self.assertEqual(bios.read(), b"bios")
        self.assertEqual(statuses["retroarch_bios"]["state"], "ready")

    def test_epic_helper_start_shows_official_login_and_code_form(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        request = Request({"type": "http", "headers": [(b"accept-language", b"it-IT,it;q=0.9")]})
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "is_connected", return_value=False), \
             patch.object(server.epic_account, "begin_login", return_value="https://www.epicgames.com/id/api/redirect?clientId=34a02cf8f4414e29b15921876da36f9a&responseType=code"):
            response = asyncio.run(server.epic_helper_start("test-token", request))

        self.assertEqual(response.status_code, 200)
        page = response.body.decode("utf-8")
        self.assertIn('href="https://www.epicgames.com/id/api/redirect?clientId=34a02cf8f4414e29b15921876da36f9a&amp;responseType=code"', page)
        self.assertIn('action="/epic/submit/test-token"', page)
        self.assertIn('name="callback"', page)

    def test_epic_helper_exchanges_pasted_single_use_code(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        form_body = b"callback=single-use-auth-code-123"

        async def receive():
            return {"type": "http.request", "body": form_body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/epic/submit/test-token",
                           "headers": [(b"accept-language", b"it-IT,it;q=0.9")]}, receive)
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "finish_login", return_value=True) as finish_login, \
             patch.object(server.epic_account, "is_connected", return_value=True):
            response = asyncio.run(server.epic_helper_submit("test-token", request))

        self.assertEqual(response.status_code, 200)
        self.assertIn("Epic è collegato", response.body.decode("utf-8"))
        finish_login.assert_called_once_with("single-use-auth-code-123")

    def test_epic_login_url_contains_client_id(self):
        self.assertIn("clientId=" + server.epic_account._CLIENT_ID,
                      server.epic_account.begin_login())

    def test_epic_login_accepts_authorization_code_json(self):
        class FakeResponse:
            def raise_for_status(self):
                pass

            @staticmethod
            def json():
                return {"access_token": "test-token", "account_id": "test-account",
                        "expires_in": 3600}

        with patch.object(server.epic_account, "_auth",
                          {"status": "waiting", "started_at": time.time(), "error": ""}), \
             patch.object(server.epic_account.requests, "post", return_value=FakeResponse()) as post, \
             patch.object(server.epic_account, "_save_tokens"):
            self.assertTrue(server.epic_account.finish_login(
                '{"authorizationCode":"single-use-auth-code-123"}'))

        self.assertEqual(post.call_args.kwargs["data"]["code"], "single-use-auth-code-123")

    def test_qr_key_submission_verifies_and_saves_key(self):
        pair = {"steam_id": "76561198000000000", "status": "steam_connected",
                "expires": time.time() + 60, "token": "test-token", "key_attempts": 0}
        data = {"settings": {}}
        key = "a" * 32
        with patch.object(server, "_steam_setup", pair), \
             patch.object(server, "_request_steam_owned_games", return_value=[{"appid": 42}]), \
             patch.object(server, "load_data", return_value=data), \
             patch.object(server, "save_data") as save_data:
            server._steam_setup_apply_key(pair, key)

        save_data.assert_called_once_with(data)
        self.assertEqual(data["settings"]["steam_web_api_key"], key)
        self.assertEqual(pair["status"], "complete")

    def test_qr_key_submission_rejects_invalid_key_without_calling_steam(self):
        pair = {"steam_id": "76561198000000000", "status": "steam_connected",
                "expires": time.time() + 60, "token": "test-token", "key_attempts": 0}
        with patch.object(server, "_steam_setup", pair), \
             patch.object(server, "_request_steam_owned_games") as request_games:
            with self.assertRaises(server.HTTPException) as raised:
                server._steam_setup_apply_key(pair, "not-a-key")

        self.assertEqual(raised.exception.status_code, 400)
        request_games.assert_not_called()

    def test_settings_never_return_web_api_key(self):
        with patch.object(server, "load_data", return_value={"settings": {
            "steam_web_api_key": "a" * 32, "steam_id": "76561198000000000"
        }}):
            settings = server.get_settings()

        self.assertNotIn("steam_web_api_key", settings)
        self.assertTrue(settings["steam_library_enabled"])

    @patch.object(scanner, "epic_owned_games", return_value=None)
    def test_epic_library_excludes_installed_games(self, _local):
        with patch.object(server.epic_account, "get_owned_games", return_value=[
            {"appid": "installed"}, {"appid": "not-installed"}
        ]), patch.object(scanner, "scan_epic_games", return_value=[{"id": "epic_installed"}]):
            result = server.epic_library()

        self.assertEqual([game["appid"] for game in result["games"]], ["not-installed"])
        self.assertEqual(result["owned_total"], 2)

    @patch.object(scanner, "epic_owned_games", return_value=None)
    def test_epic_install_only_opens_owned_game(self, _local):
        owned = [{"appid": "GameName"}]
        with patch.object(server.epic_account, "get_owned_games", return_value=owned), \
             patch.object(scanner, "_detect_epic_exe", return_value=r"C:\Epic\EpicGamesLauncher.exe"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.epic_library_install({"appid": "GameName"})

        self.assertTrue(result["ok"])
        open_uri.assert_called_once_with(
            "com.epicgames.launcher://apps/GameName?action=install")

    @patch.object(scanner, "epic_owned_games", return_value=None)
    def test_epic_install_rejects_unowned_game(self, _local):
        with patch.object(server.epic_account, "get_owned_games", return_value=[]), \
             patch.object(server, "_open_uri") as open_uri:
            with self.assertRaises(server.HTTPException) as raised:
                server.epic_library_install({"appid": "SomeoneElsesGame"})

        self.assertEqual(raised.exception.status_code, 403)
        open_uri.assert_not_called()

    def test_epic_library_setting_cannot_be_forged(self):
        data = {"settings": {}}
        with patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"), \
             patch.object(server.epic_local, "available", return_value=False), \
             patch.object(server.epic_account, "is_connected", return_value=False):
            result = server.update_settings({"epic_library_enabled": True})

        self.assertNotIn("epic_library_enabled", data["settings"])
        self.assertFalse(result["settings"]["epic_library_enabled"])

    def test_library_excludes_installed_games(self):
        with patch.object(server, "_steam_owned_games", return_value=[
            {"appid": 10, "name": "Installed"}, {"appid": 20, "name": "Not installed"}
        ]), patch.object(scanner, "scan_steam_games", return_value=[{"appid": "10"}]):
            result = server.steam_library()

        self.assertEqual([game["appid"] for game in result["games"]], ["20"])
        self.assertEqual(result["owned_total"], 2)

    def test_install_only_opens_owned_steam_app(self):
        with patch.object(server, "_steam_owned_games", return_value=[{"appid": 42}]), \
             patch.object(scanner, "_detect_steam_exe", return_value=r"C:\Steam\steam.exe"), \
             patch.object(server.installs, "forget"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.steam_library_install({"appid": "42", "window": True})

        self.assertTrue(result["ok"])
        open_uri.assert_called_once_with("steam://install/42")

    def test_install_rejects_app_not_owned(self):
        with patch.object(server, "_steam_owned_games", return_value=[]):
            with self.assertRaises(server.HTTPException) as raised:
                server.steam_library_install({"appid": "42"})

        self.assertEqual(raised.exception.status_code, 403)

    def test_emu_select_persists_only_supported_emulator(self):
        data = {"settings": {}}
        with patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"):
            result = server.emulator_select({"emulator": "duckstation"})

        self.assertTrue(result["ok"])
        self.assertEqual(data["settings"]["emulation"]["ps1"]["emulator"], "duckstation")
        with self.assertRaises(server.HTTPException) as raised:
            server.emulator_select({"emulator": "untrusted-exe"})
        self.assertEqual(raised.exception.status_code, 400)

    def test_emu_folder_picker_persists_selected_existing_directory(self):
        data = {"settings": {}}
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"):
            result = server.emulator_games_folder({"platform": "ps1", "folder": folder})

        self.assertEqual(result["status"], "ok")
        self.assertEqual(data["settings"]["emulation"]["ps1"]["games_dir"], os.path.realpath(folder))

    def test_emu_directory_picker_lists_directories_without_files(self):
        with tempfile.TemporaryDirectory() as folder:
            child = os.path.join(folder, "Giochi")
            os.mkdir(child)
            with open(os.path.join(folder, "non-mostrare.txt"), "w", encoding="utf-8") as item:
                item.write("file")

            result = server.emulator_directories(folder)

        self.assertEqual([entry["name"] for entry in result["entries"]], ["Giochi"])
        self.assertEqual(result["entries"][0]["path"], child)

    def test_emu_library_lists_only_supported_disc_images(self):
        with tempfile.TemporaryDirectory() as folder:
            nested = os.path.join(folder, "Ridge Racer")
            os.mkdir(nested)
            for path in (os.path.join(folder, "Gran Turismo.cue"), os.path.join(nested, "Ridge Racer.chd"),
                         os.path.join(folder, "track.bin"), os.path.join(folder, "notes.txt")):
                with open(path, "wb") as game_file:
                    game_file.write(b"test")
            data = {"settings": {"emulation": {"ps1": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data):
                result = server.emulator_games()

        self.assertEqual([game["name"] for game in result["games"]], ["Gran Turismo", "Ridge Racer"])

    def test_emu_library_scans_platform_specific_formats(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("game.iso", "game.cso", "notes.txt"):
                with open(os.path.join(folder, name), "wb") as game_file:
                    game_file.write(b"test")
            data = {"settings": {"emulation": {"psp": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data):
                result = server.emulator_games("psp")

        self.assertEqual(result["platform"], "psp")
        self.assertEqual({game["name"] for game in result["games"]}, {"game"})
        self.assertEqual(result["games"][0]["platform_label"], "PSP")

    def test_emu_library_hides_dlc_files_but_keeps_similarly_named_games(self):
        with tempfile.TemporaryDirectory() as folder:
            dlc_dir = os.path.join(folder, "DLC")
            os.mkdir(dlc_dir)
            for name in ("Main Game.nsp", "Main Game - DLC.nsp", "DLCQuest.nsp"):
                with open(os.path.join(folder, name), "wb") as game_file:
                    game_file.write(b"test")
            with open(os.path.join(dlc_dir, "Expansion Pack.nsp"), "wb") as game_file:
                game_file.write(b"test")
            data = {"settings": {"emulation": {"switch": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data):
                result = server.emulator_games("switch")

        self.assertEqual({game["name"] for game in result["games"]}, {"Main Game", "DLCQuest"})

    def test_eden_switch_library_and_fullscreen_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "homebrew.nsp")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "eden.exe")
            data = {"settings": {"emulation": {"switch": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "save_data"), \
                 patch.object(server, "_emulator_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                library = server.emulator_games("switch")
                result = server.emulator_launch({"path": game_path, "platform": "switch"})

        self.assertEqual([game["name"] for game in library["games"]], ["homebrew"])
        self.assertEqual(result["status"], "launched")
        launch.assert_called_once_with([exe, "-f", "-g", os.path.realpath(game_path)], cwd=folder, shell=False)

    def test_eden_resolves_only_official_stable_windows_x64_asset(self):
        response = MagicMock()
        response.text = '<a href="https://stable.eden-emu.dev/v0.2.1/Eden-Windows-v0.2.1-amd64-msvc-standard.zip">Windows x64</a>'
        with patch.object(server.requests, "get", return_value=response):
            package = server._resolve_emulator_package("eden")

        self.assertEqual(package["url"], response.text.split('href="')[1].split('"')[0])
        self.assertEqual(package["format"], "zip")

    def test_rpcs3_installer_asks_for_the_latest_build(self):
        name = "rpcs3-v0.0.44-20795-f39f6671_win64_msvc.7z"
        url = f"https://github.com/RPCS3/rpcs3-binaries-win/releases/download/build-1/{name}"
        response = MagicMock()
        response.json.return_value = {"assets": [
            {"name": name, "browser_download_url": url, "digest": "sha256:" + "a" * 64, "size": 1}]}
        with patch.object(server.requests, "get", return_value=response) as get:
            package = server._resolve_emulator_package("rpcs3")
        self.assertTrue(get.call_args.args[0].endswith("/releases/latest"))
        self.assertEqual(package["url"], url)

    def test_emu_all_games_combines_platform_libraries_in_one_sorted_collection(self):
        fixtures = [
            {"games": [{"name": "Zelda", "platform": "wii", "platform_label": "Wii"}]},
            {"games": [{"name": "Asteroids", "platform": "ps1", "platform_label": "PS1"}]},
        ]
        with patch.object(server, "emulator_games", side_effect=fixtures + [{"games": []}] * (len(server.EMU_PLATFORMS) - len(fixtures))) as scan:
            result = server.emulator_all_games()

        self.assertEqual([game["name"] for game in result["games"]], ["Asteroids", "Zelda"])
        self.assertEqual([game["platform"] for game in result["games"]], ["ps1", "wii"])
        self.assertEqual(result["platforms"], list(server.EMU_PLATFORMS))
        self.assertEqual(scan.call_count, len(server.EMU_PLATFORMS))

    def test_emu_all_games_hides_user_marked_dlc_titles(self):
        fixtures = [
            {"games": [
                {"id": "ps1-game", "name": "Gran Turismo", "platform": "ps1", "platform_label": "PS1"},
                {"id": "ps1-dlc", "name": "Bonus Disc", "platform": "ps1", "platform_label": "PS1"},
            ]},
        ]
        with patch.object(server, "load_data", return_value={"emu_dlc_games": ["ps1-dlc"]}), \
             patch.object(server, "emulator_games", side_effect=fixtures + [{"games": []}] * (len(server.EMU_PLATFORMS) - 1)):
            result = server.emulator_all_games()

        self.assertEqual([game["id"] for game in result["games"]], ["ps1-game"])

    def test_emu_dlc_marking_requires_a_scanned_game_and_persists(self):
        game = {"id": "ps1-game", "name": "Gran Turismo"}
        data = {"emu_dlc_games": []}
        with patch.object(server, "load_data", return_value=data), \
             patch.object(server, "save_data") as save, \
             patch.object(server, "emulator_games", side_effect=[{"games": [game]}] + [{"games": []}] * (len(server.EMU_PLATFORMS) - 1)):
            result = server.emulator_set_dlc({"id": "ps1-game", "dlc": True})

        self.assertEqual(result["status"], "ok")
        self.assertEqual(data["emu_dlc_games"], ["ps1-game"])
        save.assert_called_once_with(data)

        with patch.object(server, "load_data", return_value={"emu_dlc_games": []}), \
             patch.object(server, "emulator_games", return_value={"games": []}):
            with self.assertRaises(server.HTTPException) as error:
                server.emulator_set_dlc({"id": "not-in-library", "dlc": True})
        self.assertEqual(error.exception.status_code, 404)

    def test_steamgriddb_art_lookup_accepts_a_game_from_the_emu_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "Gran Turismo.cue")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            game_id = os.path.normcase(os.path.realpath(game_path))
            data = {"settings": {"sgdb_key": "test-key", "emulation": {"ps1": {"games_dir": folder}}}}
            art = {"gid": "123", "cover": "https://img.test/cover.jpg", "background": "https://img.test/bg.jpg"}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server.cache_manager, "get", return_value=None), \
                 patch.object(server.cache_manager, "put") as cache_put, \
                 patch.object(server.sgdb, "art_for", return_value=art) as lookup:
                result = server.sgdb_art(game_id)

        lookup.assert_called_once_with("test-key", "Gran Turismo", None)
        self.assertEqual(result["cover"], art["cover"])
        cache_key, cached_art = cache_put.call_args.args[1:3]
        self.assertEqual(cache_key, f"sgdb-art:{game_id}")
        self.assertEqual(cached_art["background"], art["background"])

    def test_emu_artwork_editor_loads_steamgriddb_suggestions(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "Gran Turismo.chd")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            game_id = os.path.normcase(os.path.realpath(game_path))
            data = {
                "settings": {"sgdb_key": "test-key", "emulation": {"ps1": {"games_dir": folder}}},
                "sgdb_cache": {game_id: {"gid": "123", "cover": "https://img.test/cover.jpg",
                                          "background": "https://img.test/bg.jpg"}},
            }
            response = MagicMock(ok=False)
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server.requests, "get", return_value=response), \
                 patch.object(server.sgdb, "covers", return_value=[{"url": "https://img.test/cover.jpg"}]), \
                 patch.object(server.sgdb, "backgrounds", return_value=[{"url": "https://img.test/bg.jpg"}]):
                result = server.get_game_cover_options(game_id, "")

        self.assertEqual(result["suggestions"][0]["url"], "https://img.test/cover.jpg")
        self.assertEqual(result["background_suggestions"][0]["url"], "https://img.test/bg.jpg")

    def test_emu_launch_rejects_paths_outside_selected_library(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as outside:
            games_dir = os.path.join(folder, "games")
            os.mkdir(games_dir)
            game_path = os.path.join(outside, "game.chd")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "duckstation.exe")
            data = {"settings": {"emulation": {"ps1": {"games_dir": games_dir}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "_duckstation_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                with self.assertRaises(server.HTTPException) as raised:
                    server.emulator_launch({"path": game_path})

        self.assertEqual(raised.exception.status_code, 400)
        launch.assert_not_called()

    def test_emu_launch_starts_duckstation_fullscreen(self):
        with tempfile.TemporaryDirectory() as folder:
            games_dir = os.path.join(folder, "games")
            os.mkdir(games_dir)
            game_path = os.path.join(games_dir, "game.chd")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "duckstation.exe")
            data = {"settings": {"emulation": {"ps1": {"games_dir": games_dir}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "save_data"), \
                 patch.object(server, "_duckstation_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                result = server.emulator_launch({"path": game_path})

        launch.assert_called_once_with(
            [exe, "-fullscreen", "--", os.path.realpath(game_path)], cwd=folder, shell=False)
        self.assertEqual(result["status"], "launched")

    def test_emu_launch_starts_pcsx2_fullscreen_with_iso_argument(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "game.iso")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "pcsx2-qt.exe")
            data = {"settings": {"emulation": {"ps2": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "save_data"), \
                 patch.object(server, "_emulator_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                server.emulator_launch({"path": game_path, "platform": "ps2"})

        launch.assert_called_once_with(
            [exe, "-fullscreen", "-batch", "--", os.path.realpath(game_path)], cwd=folder, shell=False)

    def test_retroarch_core_scans_rom_formats_and_launches_with_selected_core(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = os.path.join(temp_dir, "RetroArch")
            core_dir = os.path.join(install_dir, "cores")
            info_dir = os.path.join(install_dir, "info")
            games_dir = os.path.join(temp_dir, "roms")
            os.mkdir(install_dir)
            for directory in (core_dir, info_dir, games_dir):
                os.mkdir(directory)
            exe = os.path.join(install_dir, "retroarch.exe")
            core_name = "snes9x_libretro.dll"
            core_path = os.path.join(core_dir, core_name)
            with open(exe, "wb") as file:
                file.write(b"exe")
            with open(core_path, "wb") as file:
                file.write(b"core")
            with open(os.path.join(info_dir, "snes9x_libretro.info"), "w", encoding="utf-8") as file:
                file.write('corename = "Snes9x Test"\nsupported_extensions = "sfc|smc"\n')
            rom_path = os.path.join(games_dir, "game.sfc")
            with open(rom_path, "wb") as file:
                file.write(b"rom")
            with open(os.path.join(games_dir, "notes.txt"), "wb") as file:
                file.write(b"not a rom")
            data = {"settings": {"emulation": {"retroarch": {
                "games_dir": games_dir, "core": core_name,
            }}}}
            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"), \
                 patch.object(server.subprocess, "Popen") as launch:
                status = server.emulator_status("retroarch")
                library = server.emulator_games("retroarch")
                result = server.emulator_launch({"path": rom_path, "platform": "retroarch"})

        self.assertTrue(status["installed"])
        self.assertEqual(status["cores"][0]["name"], "Snes9x Test")
        self.assertEqual([game["name"] for game in library["games"]], ["game"])
        self.assertEqual(result["status"], "launched")
        launch.assert_called_once_with(
            [exe, "-L", core_path, "--fullscreen", os.path.realpath(rom_path)],
            cwd=install_dir, shell=False)

    def test_emu_archive_extraction_accepts_official_exe_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            valid_zip = os.path.join(temp_dir, "valid.zip")
            with zipfile.ZipFile(valid_zip, "w") as archive:
                archive.writestr("DuckStation/duckstation-qt-x64-ReleaseLTCG.exe", b"exe")
            extract_dir = os.path.join(temp_dir, "valid")
            server._safe_extract_emulator(valid_zip, extract_dir)
            self.assertTrue(os.path.isfile(os.path.join(
                extract_dir, "DuckStation", "duckstation-qt-x64-ReleaseLTCG.exe")))

            unsafe_zip = os.path.join(temp_dir, "unsafe.zip")
            with zipfile.ZipFile(unsafe_zip, "w") as archive:
                archive.writestr("../outside.exe", b"bad")
            with self.assertRaises(ValueError):
                server._safe_extract_emulator(unsafe_zip, os.path.join(temp_dir, "unsafe"))

    def test_emu_installer_verifies_release_checksum_before_install(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("duckstation-qt-x64-ReleaseLTCG.exe", b"test-emulator")
            archive_bytes = archive_buffer.getvalue()
            release_response = MagicMock()
            release_response.json.return_value = {"assets": [{
                "name": "duckstation-windows-x64-release.zip",
                "browser_download_url": "https://github.com/stenzek/duckstation/releases/download/v-test/duckstation-windows-x64-release.zip",
                "digest": "sha256:" + server.hashlib.sha256(archive_bytes).hexdigest(),
                "size": len(archive_bytes),
            }]}
            download_response = MagicMock()
            download_response.headers = {"Content-Length": str(len(archive_bytes))}
            download_response.iter_content.return_value = [archive_bytes]
            download_response.__enter__.return_value = download_response

            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server.requests, "get", side_effect=[release_response, download_response]):
                install_dir, executable = server._install_duckstation()

            self.assertTrue(os.path.isdir(install_dir))
            self.assertTrue(os.path.isfile(executable))

    def test_generic_emu_installer_downloads_official_release_into_feyora(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("PPSSPPWindows64.exe", b"exe")
            archive_bytes = archive_buffer.getvalue()
            package_url = "https://github.com/hrydgard/ppsspp/releases/download/v1.20.4/PPSSPP-v1.20.4-Windows-x64.zip"
            release_response = MagicMock()
            release_response.json.return_value = [{"assets": [{
                "name": "PPSSPP-v1.20.4-Windows-x64.zip",
                "browser_download_url": package_url,
                "digest": "sha256:" + server.hashlib.sha256(archive_bytes).hexdigest(),
                "size": len(archive_bytes),
            }]}]
            download_response = MagicMock()
            download_response.url = package_url
            download_response.headers = {"Content-Length": str(len(archive_bytes))}
            download_response.iter_content.return_value = [archive_bytes]
            download_response.__enter__.return_value = download_response

            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server.requests, "get", side_effect=[release_response, download_response]):
                install_dir, executable = server._install_emulator("psp")

            self.assertTrue(install_dir.startswith(temp_dir))
            self.assertTrue(os.path.isfile(executable))

    def test_generic_emu_update_replaces_program_and_preserves_user_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = os.path.join(temp_dir, "PPSSPP")
            os.makedirs(install_dir)
            executable_path = os.path.join(install_dir, "PPSSPPWindows64.exe")
            with open(executable_path, "wb") as file:
                file.write(b"old emulator")
            config_path = os.path.join(install_dir, "controls.ini")
            with open(config_path, "w", encoding="utf-8") as file:
                file.write("user settings")

            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("PPSSPPWindows64.exe", b"updated emulator")
            archive_bytes = archive_buffer.getvalue()
            package_url = "https://github.com/hrydgard/ppsspp/releases/download/test/PPSSPP.zip"
            package = {"url": package_url, "name": "PPSSPP.zip", "format": "zip",
                       "digest": server.hashlib.sha256(archive_bytes).hexdigest(), "size": len(archive_bytes)}
            download_response = MagicMock()
            download_response.url = package_url
            download_response.headers = {"Content-Length": str(len(archive_bytes))}
            download_response.iter_content.return_value = [archive_bytes]
            download_response.__enter__.return_value = download_response

            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server, "_resolve_emulator_package", return_value=package), \
                 patch.object(server.requests, "get", return_value=download_response):
                result_dir, result_executable = server._install_emulator("psp", force_update=True)

            self.assertEqual(result_dir, install_dir)
            with open(result_executable, "rb") as file:
                self.assertEqual(file.read(), b"updated emulator")
            with open(config_path, encoding="utf-8") as file:
                self.assertEqual(file.read(), "user settings")

    def test_emu_install_route_uses_the_selected_platform(self):
        with patch.object(server, "_install_emulator", return_value=("/emu/PCSX2", "/emu/PCSX2/pcsx2-qt.exe")) as install:
            result = server.emulator_install({"platform": "ps2"})

        install.assert_called_once_with("ps2")
        self.assertEqual(result["emulator"], "pcsx2")
        self.assertTrue(result["installed"])

    def test_emu_install_route_rejects_unknown_platform(self):
        with self.assertRaises(server.HTTPException):
            server.emulator_install({"platform": "unknown"})

    def test_generic_emu_archive_extraction_supports_7z_and_rejects_traversal(self):
        import py7zr

        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "Dolphin.exe")
            with open(source, "wb") as executable:
                executable.write(b"exe")
            archive_path = os.path.join(temp_dir, "valid.7z")
            with py7zr.SevenZipFile(archive_path, "w") as archive:
                archive.write(source, arcname="Dolphin.exe")
            extract_path = os.path.join(temp_dir, "extract")
            server._safe_extract_package(archive_path, extract_path, "7z")
            self.assertTrue(os.path.isfile(os.path.join(extract_path, "Dolphin.exe")))

            malicious = os.path.join(temp_dir, "unsafe.zip")
            with zipfile.ZipFile(malicious, "w") as archive:
                archive.writestr("../outside.exe", b"bad")
            with self.assertRaises(ValueError):
                server._safe_extract_package(malicious, os.path.join(temp_dir, "unsafe"), "zip")


if __name__ == "__main__":
    unittest.main()
