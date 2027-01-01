import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("overlay Gamescope solo su Linux")

import psutil

import gamescope_system as module
from fake_gamescope import FakeGamescope

def node(number, kind, name, volumes=None, mute=False, **values):
    properties = {"media.class": kind, "node.name": name,
                  **{key.replace("_", "."): value for key, value in values.items()}}
    parameters = {"Props": [{"channelVolumes": volumes, "mute": mute}]} if volumes else {}
    return {"id": number, "info": {"props": properties, "params": parameters}}


PW_DUMP = [
    {"id": 1, "type": "PipeWire:Interface:Core", "info": None},
    {"id": 2, "props": {"metadata.name": "settings"}, "metadata": [{"key": "a", "value": 1}]},
    {"id": 3, "props": {"metadata.name": "default"}, "metadata": [
        {"key": "default.audio.sink", "value": {"name": "casse"}},
        {"key": "default.audio.source", "value": {"name": "mic"}}]},
    node(35, "Audio/Sink", "cuffie", node_nick="PRO X", node_description="PRO X Stereo"),
    node(46, "Audio/Sink", "hdmi", node_nick="Navi", node_description="Navi (HDMI 1)"),
    node(47, "Audio/Sink", "casse", node_nick="Navi", node_description="Navi (HDMI 2)"),
    node(61, "Audio/Source", "mic", node_description="Microfono"),
    node(70, "Stream/Output/Audio", "g1", [0.125, 0.001], application_name="Gioco"),
    node(71, "Stream/Output/Audio", "g2", [1.0], True, application_name="Gioco"),
    node(72, "Stream/Input/Audio", "rec", [1.0], application_name="OBS"),
    node(73, "Video/Source", "webcam")]


class SystemTestCase(unittest.TestCase):
    LAUNCHER, LAUNCHER_WINDOW = 1, 10   # pid 1: mai un processo del gioco

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = os.path.join(folder.name, "overlay_games.json")
        self.commands = []
        run = patch.object(module, "_run", side_effect=self.run_command)
        run.start()
        self.addCleanup(run.stop)
        self.outputs = {}
        self.system = self.create()

    def create(self):
        with patch.object(module, "X11", FakeGamescope):
            return module.GameSystem(self.LAUNCHER, self.settings,
                                     self.settings.replace("games", "preferences"))

    def run_command(self, *command, **_options):
        self.commands.append(command)
        return self.outputs.get(command[-1] if len(command) == 1 else command[1], "")

    def start_process(self, *command):
        process = subprocess.Popen(command or ("sleep", "30"))
        self.addCleanup(lambda: (process.poll() is None and process.kill(), process.wait()))
        return process

    def open_windows(self, *windows):
        self.screen = self.system.x11
        self.screen.windows.clear()
        self.screen.open(self.LAUNCHER_WINDOW, self.LAUNCHER)
        for window, pid, title in windows:
            self.screen.open(window, pid, title)


class WindowTests(SystemTestCase):
    def test_discord_is_never_taken_for_the_game(self):
        self.open_windows((20, os.getppid(), "Gioco"))
        self.assertEqual(self.system.game()["window"], 20)
        self.screen.windows[20]["class"] = "discord\0discord\0"
        self.assertIsNone(self.system.game())

    def test_clients_and_music_are_never_taken_for_the_game(self):
        self.open_windows((20, os.getppid(), "Finestra"))
        self.system.players._installed = [
            {"id": "spotify-launcher.desktop", "window": "spotify", "name": "Spotify"}]
        for name in ("epicgameslauncher", "org.xodusgaming.nexus", "steam"):
            self.screen.windows[20]["class"] = f"{name}\0{name}\0"
            self.assertIsNone(self.system.game())
            self.assertTrue(self.system.loading_windows()[0].client)
        self.screen.windows[20]["class"] = "spotify\0spotify\0"
        self.assertIsNone(self.system.game())
        self.assertEqual(self.system.loading_windows(), [])
        self.assertEqual(len(self.system.loading_windows(True)), 1)
        self.screen.windows[20]["class"] = "steam_app_0\0steam_app_0\0"
        with patch.object(module.psutil.Process, "name", return_value="EpicGamesLaunch"):
            self.assertIsNone(self.system.game())
        self.assertFalse(self.system.loading_windows()[0].client)

    def test_a_window_made_fullscreen_still_counts_as_small(self):
        self.open_windows((20, 5, "Launcher"), (30, 6, "Minecraft 26.4.1"))
        for window, size in ((20, [480, 270]), (30, [854, 480])):
            self.screen.windows[window]["_FEYORA_SIZE"] = size
        self.assertEqual({item.window: item.big for item in self.system.loading_windows()},
                         {20: False, 30: True})
        del self.screen.windows[20]["_FEYORA_SIZE"]
        self.assertTrue(all(item.big for item in self.system.loading_windows()))

    def test_a_player_already_open_is_left_alone(self):
        self.open_windows()
        players = self.system.players = MagicMock()
        players.owns.return_value = False
        players.names.return_value = {"spotify"}
        players.find.return_value = None
        self.assertEqual(self.system.start_player("s"), "")
        players.launch.assert_called_once_with("s")
        players.find.return_value = {"bus": "b"}
        players.on_desktop.return_value = True
        self.assertEqual(self.system.start_player("s"), "desktop")
        self.screen.open(20, 5, "Spotify")
        self.screen.windows[20]["class"] = "spotify\0Spotify\0"
        self.system.show_launcher()
        players.find.return_value = None        # aperto, ma non ancora pronto ai comandi
        self.assertEqual(self.system.start_player("s"), "here")
        self.assertNotEqual(self.screen.front(), 20)
        players.launch.assert_called_once()

    def test_the_spotify_download_window_counts_as_the_player(self):
        self.open_windows((20, 5, "Downloading spotify"), (30, 6, "Password"))
        for window in (20, 30):
            self.screen.windows[window]["class"] = "zenity\0Zenity\0"
        self.assertEqual({item.window: item.player for item in
                          self.system.loading_windows(True)}, {20: True, 30: False})

    def test_game_ignores_the_launcher_and_steam(self):
        self.open_windows()
        self.assertIsNone(self.system.game())
        self.assertEqual(self.system.launcher_window, self.LAUNCHER_WINDOW)
        process = self.start_process()
        self.open_windows((20, process.pid, "Gioco"))
        self.assertEqual(self.system.game(), {"window": 20, "pid": process.pid, "title": "Gioco"})
        with patch.object(module.psutil.Process, "name", return_value="steamwebhelper"):
            self.assertIsNone(self.system.game())

    def test_game_and_launcher_take_turns_until_the_game_ends(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "Gioco"))
        self.system.show_launcher()
        self.assertTrue(self.system.launcher_in_front())
        self.system.show_game()
        self.assertEqual(self.screen.front(), 20)
        self.screen.shut(20)
        self.system.watch()
        self.assertTrue(self.system.launcher_in_front())
        with self.assertRaisesRegex(module.OverlayError, "no_game"):
            self.system.show_game()

    def test_stopping_the_overlay_shows_every_window_again(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "Gioco"))
        self.system.show_launcher()
        self.system.close()
        self.assertEqual(self.screen.visible(), [20, self.LAUNCHER_WINDOW])

    def test_every_window_is_listed_once_with_its_own_icon(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "Posta"), (21, process.pid, "Allegati"))
        self.screen.windows[21]["WM_TRANSIENT_FOR"] = [20]
        self.screen.windows[20].update({
            "class": "navigator\0firefox\0", "_NET_WM_ICON": [1, 1, 0x80FF0000]})
        self.system.watch()
        icons = patch.object(module, "window_icon", side_effect=lambda values: values or None)
        icons.start()
        self.addCleanup(icons.stop)
        first, second = self.system.open_windows()
        self.assertEqual((first["title"], first["app"], first["front"], first["launcher"]),
                         ("Posta", "firefox", True, False))
        self.assertEqual(first["icon"], [1, 1, 0x80FF0000])
        self.assertEqual((second["title"], second["front"], second["launcher"], second["icon"]),
                         ("FEYORA", False, True, None))
        self.system.show_window(self.LAUNCHER_WINDOW)
        self.assertEqual([item["title"] for item in self.system.open_windows()],
                         ["FEYORA", "Posta"])

    def test_closing_politely_then_by_force(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "Editor"), (21, process.pid, "Altro"))
        self.assertTrue(self.system.close_window(21))
        self.assertIsNone(process.poll())           # il programma ha ancora una finestra
        self.screen.polite = False                  # chiede se salvare, o non risponde
        with patch.object(module, "CLOSE_SECONDS", 0):
            self.assertFalse(self.system.close_window(20))
        self.system.force_close(20)
        self.assertIsNotNone(process.poll())
        self.assertEqual(self.screen.disconnected, [])

    def test_window_without_a_known_process_is_disconnected(self):
        self.open_windows((20, 0, "Ignota"))
        self.system.force_close(20)
        self.assertEqual(self.screen.disconnected, [20])
        self.assertTrue(self.system.launcher_in_front())

    def test_feyora_and_closed_windows_are_refused(self):
        self.open_windows()
        for method in (self.system.close_window, self.system.force_close):
            with self.assertRaisesRegex(module.OverlayError, "unavailable"):
                method(self.LAUNCHER_WINDOW)
            with self.assertRaisesRegex(module.OverlayError, "window_gone"):
                method(99)
        with self.assertRaisesRegex(module.OverlayError, "window_gone"):
            self.system.show_window(99)

    def test_steam_is_ended_without_its_games(self):
        def process(pid, name, *children, command=()):
            item = MagicMock(pid=pid)
            item.name.return_value, item.cmdline.return_value = name, command
            item.children.return_value = children
            return item
        game = process(103, "gioco")
        reaper = process(102, "reaper", game, command=("reaper", "SteamLaunch", "AppId=1"))
        helper = process(101, "steamwebhelper")
        steam = process(100, "steam", helper, reaper, game)
        helper.parents.return_value = [steam, process(1, "systemd")]
        with patch.object(self.system, "_protected", return_value={5}), \
                patch.object(module.psutil, "Process", return_value=helper):
            self.assertEqual(self.system._steam_processes(101), [steam, helper])
            self.system._protected.return_value = {103}     # FEYORA aperta da Steam
            self.assertEqual(self.system._steam_processes(101), [])


class CloseGameTests(SystemTestCase):
    def test_steam_game_is_closed_with_its_helpers_but_not_the_rest(self):
        reaper = self.start_process(
            sys.executable, "-c",
            "import subprocess,sys;a=[subprocess.Popen(['sleep','30']) for _ in range(2)];"
            "[p.wait() for p in a]", "SteamLaunch", "AppId=1")
        other = self.start_process()
        deadline = time.monotonic() + 5
        while len(psutil.Process(reaper.pid).children()) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        children = psutil.Process(reaper.pid).children()
        self.assertEqual(len(children), 2)
        self.open_windows((20, children[0].pid, "Gioco"))
        self.system.close_game()
        _gone, alive = psutil.wait_procs(children, timeout=5)
        self.assertEqual(alive, [])
        self.assertIsNone(other.poll())

    def test_launcher_and_overlay_are_never_targets(self):
        targets = {item.pid for item in self.system._game_processes(os.getpid())}
        self.assertNotIn(os.getpid(), targets)
        self.assertFalse(targets & {item.pid for item in psutil.Process().parents()})


class AudioTests(SystemTestCase):
    def test_volume_parsing(self):
        for output, expected in (("Volume: 0.45\n", (45, False)),
                                 ("Volume: 1.00 [MUTED]\n", (100, True)), ("", None)):
            self.outputs["get-volume"] = output
            self.assertEqual(self.system.volume(), expected)

    def test_devices_and_apps_come_from_pipewire(self):
        self.outputs["pw-dump"] = json.dumps(PW_DUMP)
        devices = self.system.audio_devices()
        # Due uscite con lo stesso nome breve mostrano quello completo.
        self.assertEqual([(item["id"], item["name"], item["default"])
                          for item in devices["outputs"]],
                         [("35", "PRO X", False), ("46", "Navi (HDMI 1)", False),
                          ("47", "Navi (HDMI 2)", True)])
        self.assertEqual([(item["name"], item["default"]) for item in devices["inputs"]],
                         [("Microfono", True)])
        self.assertEqual(devices["apps"], [
            {"name": "Gioco", "ids": ["70", "71"], "muted": False, "volume": 100}])
        self.outputs["pw-dump"] = "guasto"
        self.assertEqual(self.system.audio_devices(), {"outputs": [], "inputs": [], "apps": [],
                                                       "in_call": False})

    def test_discord_call_is_recognised_whatever_the_stream_is_called(self):
        voices = node(80, "Stream/Output/Audio", "WEBRTC VoiceEngine", [1.0],
                      application_name="WEBRTC VoiceEngine", application_process_binary="Discord")
        microphone = node(81, "Stream/Input/Audio", "x", application_process_binary="vesktop.bin")
        for extra, expected in (([], False), ([voices], False), ([voices, microphone], True)):
            self.outputs["pw-dump"] = json.dumps([*PW_DUMP, *extra])
            devices = self.system.audio_devices()
            self.assertEqual(devices["in_call"], expected)
            self.assertEqual([item["ids"] for item in devices["apps"]
                              if item["name"] == "Discord"], [["80"]] if extra else [])

    def test_launcher_address_is_not_passed_on_to_the_programs(self):
        with patch.dict(os.environ, {"FEYORA_SERVER": "http://127.0.0.1:1 sessione=x"}):
            system = self.create()
            self.assertNotIn("FEYORA_SERVER", os.environ)
        with patch.object(module.urllib.request, "urlopen") as opened:
            opened.return_value.__enter__.return_value.read.return_value = b"{}"
            system._ask_launcher("prova")
            self.assertEqual(opened.call_args.args[0].get_header("Cookie"), "sessione=x")

    def test_commands_reach_the_chosen_nodes(self):
        self.system.set_default_device("46")
        self.system.change_volume("up", "70", "71")
        self.system.toggle_microphone()
        self.assertEqual(self.commands, [
            ("wpctl", "set-default", "46"),
            ("wpctl", "set-volume", "-l", "1.0", "70", "5%+"),
            ("wpctl", "set-volume", "-l", "1.0", "71", "5%+"),
            ("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle")])


class CounterTests(SystemTestCase):
    def test_level_and_position_are_kept_for_the_next_session(self):
        self.assertIsNone(self.system.osd_sample())
        with patch.object(module.osd, "FrameTimes") as frames:
            frames.return_value.read.return_value = (60.0, 16.6)
            frames.return_value.history = [16.6]
            frames.return_value.output = (1920, 1080)
            self.system.next_osd("level")
            self.system.next_osd("position")
            system = self.create()
            sample = system.osd_sample()
            self.assertEqual((sample.level, sample.position, sample.fps, sample.rows),
                             ("essential", "top-right", 60.0, ()))
            system.next_osd("level")
            self.assertTrue(system.osd_sample().rows)
            system.next_osd("level")
            self.assertIsNone(system.osd_sample())

    def test_unknown_preferences_fall_back_to_the_defaults(self):
        self.system.preferences.update(osd_level="x", osd_position=3)
        self.assertEqual((self.system.osd_level, self.system.osd_position), ("off", "top-left"))


class ControllerBatteryTests(SystemTestCase):
    def test_only_a_gamepad_battery_is_shown(self):
        with tempfile.TemporaryDirectory() as root:
            for name, device, capacity in (("mouse", "mouse0", "10"), ("pad", "js0", "85")):
                os.makedirs(f"{root}/{name}/device/input/input5/{device}")
                with open(f"{root}/{name}/capacity", "w", encoding="ascii") as file:
                    file.write(capacity + "\n")
            self.assertEqual(self.system.controller_battery(root), 85)
            self.assertIsNone(self.system.controller_battery(root + "/mouse"))

    def test_batteries_to_watch_leave_out_what_is_charging(self):
        with tempfile.TemporaryDirectory() as root:
            for name, device, values in (
                    ("pad", "js0", {"capacity": "15", "status": "Discharging"}),
                    ("cavo", "js1", {"capacity": "10", "status": "Charging"}),
                    ("livello", "js2", {"capacity_level": "Low", "status": "Discharging"}),
                    ("muto", "js3", {"capacity_level": "Unknown", "status": "Unknown"}),
                    ("mouse", "mouse3", {"capacity": "5", "status": "Discharging"})):
                os.makedirs(f"{root}/{name}/device/input/input5/{device}")
                for key, value in values.items():
                    with open(f"{root}/{name}/{key}", "w", encoding="ascii") as file:
                        file.write(value + "\n")
            self.assertEqual(self.system.controller_batteries(root), {"pad": 15, "livello": 15})

    def test_vrr_and_hdr_are_asked_to_gamescope_and_remembered(self):
        values = self.system.x11.values
        self.assertEqual(self.system.screen()["vrr"], {"ready": False, "on": False})
        values["GAMESCOPE_VRR_CAPABLE"] = [1]
        self.assertTrue(self.system.screen()["vrr"]["ready"])
        self.assertFalse(self.system.screen()["hdr"]["ready"])
        self.assertTrue(self.system.toggle_screen("vrr"))
        self.assertEqual(values["GAMESCOPE_VRR_ENABLED"], [1])
        self.assertNotIn("GAMESCOPE_DISPLAY_HDR_ENABLED", values)
        again = self.create()
        self.assertEqual(again.x11.values["GAMESCOPE_VRR_ENABLED"], [1])
        self.assertFalse(again.toggle_screen("vrr"))
        self.assertEqual(again.x11.values["GAMESCOPE_VRR_ENABLED"], [0])
        self.assertNotIn("GAMESCOPE_VRR_ENABLED", self.create().x11.values)


class ArtworkTests(SystemTestCase):
    def test_steam_cover_is_found_in_new_and_old_folders(self):
        with tempfile.TemporaryDirectory() as root, patch.object(module, "STEAM_FOLDERS", (root,)):
            cache = f"{root}/appcache/librarycache"
            os.makedirs(f"{cache}/10/abc")
            names = [f"{cache}/10/abc/library_capsule.jpg", f"{cache}/10/abc/library_hero.jpg",
                     f"{cache}/20_library_600x900.jpg"]
            for name in names:
                open(name, "wb").close()
            self.assertEqual(self.system._steam_cover("10"), names[0])
            self.assertEqual(self.system._steam_cover("20"), names[2])
            self.assertEqual(self.system._steam_cover("1"), "")


class ImageTests(SystemTestCase):
    def test_fps_limit_cycles_back_to_unlimited(self):
        for _ in module.FPS_LIMITS:
            self.system.next_fps_limit()
        self.assertEqual([item[-1] for item in self.commands], ["30", "40", "60", "90", "120", "0"])

    def test_only_limits_that_the_screen_can_keep_are_offered(self):
        """A 60 Hz Gamescope prende 40 e lascia 60: misurato, non si propone."""
        for refresh, limits in ((60, (0, 30, 60)), (120, (0, 30, 40, 60, 120)),
                                (144, (0, 24, 36, 48, 72, 144)), (165, (0, 27, 41, 55, 82, 165))):
            self.system.x11.values["GAMESCOPE_DISPLAY_REFRESH_RATE_FEEDBACK"] = [refresh]
            self.assertEqual(self.system.fps_limits(), limits)
            self.assertTrue(all(refresh // (refresh // limit) == limit for limit in limits if limit))
        self.system.x11.values["GAMESCOPE_DISPLAY_REFRESH_RATE_FEEDBACK"] = [60]
        for wanted, kept in ((40, 60), (30, 30), (120, 60), (0, 0)):
            self.system.set_fps_limit(wanted)
            self.assertEqual(self.system.fps_limit, kept)

    def test_a_limit_that_is_not_remembered_ends_with_its_game(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "Gioco"))
        self.system.set_fps_limit(30)
        self.system.watch()
        self.open_windows()
        self.system.watch()                         # solo un cambio di finestra
        self.open_windows((20, process.pid, "Gioco"))
        self.system.watch()
        self.assertEqual(self.system.fps_limit, 30)
        self.open_windows()
        for _ in range(5):
            self.system.watch()
        self.assertEqual(self.system.fps_limit, 0)

    def test_settings_are_remembered_per_game_and_removed_when_it_ends(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "Gioco"))
        self.system.set_filter("fsr")
        self.system.set_fps_limit(60)
        self.assertTrue(self.system.toggle_remember())

        self.system = self.create()   # nuova sessione
        self.open_windows()
        self.system.watch()
        self.assertEqual(self.system.filter, "linear")
        self.open_windows((20, process.pid, "Gioco"))
        self.system.watch()
        self.assertEqual((self.system.filter, self.system.fps_limit), ("fsr", 60))
        self.open_windows()
        self.system.watch()
        self.assertEqual((self.system.filter, self.system.fps_limit), ("linear", 0))

        self.open_windows((20, process.pid, "Gioco"))
        self.system.watch()
        self.assertFalse(self.system.toggle_remember())
        self.assertEqual(self.create().remembered, {})

    def test_damaged_settings_are_ignored(self):
        for content in ("{", "[]", '{"G": {"filter": "x"}}', '{"G": 1}'):
            with open(self.settings, "w", encoding="utf-8") as file:
                file.write(content)
            self.assertEqual(self.create().remembered, {}, content)

    def test_screenshot_name_is_safe(self):
        process = self.start_process()
        self.open_windows((20, process.pid, "../Gio/co: \"1\""))
        folder = os.path.dirname(self.settings)

        def run(*command, **_options):
            with open(command[-1], "wb") as file:
                file.write(b"png" + module.PNG_END)
            return ""
        with patch.object(module, "_run", side_effect=run), \
                patch.object(module.screenshots, "folder", return_value=f"{folder}/FEYORA"):
            path = self.system.screenshot()
        self.assertEqual(os.path.dirname(path), os.path.join(folder, "FEYORA"))
        self.assertTrue(os.path.basename(path).startswith("Gioco 1_"), path)

    def test_preview_uses_a_temporary_capture_and_never_fails(self):
        seen = []

        def run(*command, **_options):
            seen.append(command[-1])
            with open(command[-1], "wb") as file:
                file.write(b"png" + module.PNG_END)
            return ""
        with patch.object(module, "_run", side_effect=run), \
                patch.object(module, "load_preview", side_effect=["miniatura", ValueError]) as load:
            self.open_windows()
            self.system.take_preview()
            self.assertEqual(self.system.open_windows()[0]["preview"], "miniatura")
            self.system.take_preview()
        load.assert_called_with(seen[-1])
        self.assertFalse(any(map(os.path.exists, seen)))
        with patch.object(module, "_run", side_effect=module.OverlayError("failed")):
            self.system.take_preview()


    def test_blur_is_switched_off_at_the_end(self):
        with patch.object(self.system.x11, "set_cardinal") as change:
            self.system.blur(True)
            self.assertEqual(change.call_args.args, ("GAMESCOPE_BLUR_MODE", 1))
            self.system.close()
            self.assertIn(("GAMESCOPE_BLUR_MODE", 0), [call.args for call in change.call_args_list])


class PowerTests(SystemTestCase):
    def test_power_profile_cycle_uses_only_available_profiles(self):
        self.outputs.update(get="balanced\n", list="* balanced:\n    x: y\n\n  power-saver:\n")
        self.system.next_power_profile()
        self.assertEqual(self.commands[-1], ("powerprofilesctl", "set", "power-saver"))



class ShutdownTests(unittest.TestCase):
    """Nessun comando vero: qui spegnerebbe il computer di chi esegue i test."""

    def answer(self, code=0, output=""):
        answer = subprocess.CompletedProcess([], code, output, "")
        return patch.object(module.host, "run", return_value=answer)

    def test_every_power_command(self):
        for action, command in (("power_off", "poweroff"), ("reboot", "reboot"),
                                ("suspend", "suspend")):
            with self.answer() as run:
                module.GameSystem.power(None, action)
            self.assertEqual(run.call_args.args[0], ("systemctl", command))

    def test_power_in_game_mode_goes_through_the_active_session(self):
        with patch.object(module.game_mode, "active", return_value=True), \
                patch.object(module.game_mode, "request") as request, self.answer() as run:
            module.GameSystem.power(None, "power_off")
        request.assert_called_once_with("poweroff")
        run.assert_not_called()

    def test_return_to_desktop_works_even_without_the_launcher(self):
        system = MagicMock()
        system._ask_launcher.side_effect = OSError
        with patch.object(module.game_mode, "request") as request:
            module.GameSystem.to_desktop(system)
        system._ask_launcher.assert_called_once_with("gamemode/leave", "POST", 3)
        request.assert_called_once_with("desktop")

    def test_eac_uses_the_official_restart(self):
        system = MagicMock(run_as_admin=None)
        reopen = patch.object(module, "reopen").start()
        self.addCleanup(patch.stopall)
        with self.answer() as run:
            module.GameSystem.reboot_eac(system)
        self.assertEqual(run.call_args.args[0], ("pkexec", "/usr/bin/eac-setup", "boot"))
        reopen.prepare.assert_called_once_with()
        reopen.cancel.assert_not_called()
        # Senza riavvio FEYORA non deve riaprirsi al prossimo accesso.
        for code, reason in ((126, "eac_cancelled"), (1, "eac_failed")):
            reopen.cancel.reset_mock()
            with self.answer(code), self.assertLogs(level="WARNING"), \
                    self.assertRaisesRegex(module.OverlayError, reason):
                module.GameSystem.reboot_eac(system)
            reopen.cancel.assert_called_once_with()
        # In modalita' gioco la finestra della password e' di FEYORA.
        system.run_as_admin = MagicMock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        with self.answer() as run:
            module.GameSystem.reboot_eac(system)
        run.assert_not_called()
        self.assertEqual(system.run_as_admin.call_args.args[0],
                         ("pkexec", "/usr/bin/eac-setup", "boot"))
        reopen.cancel.reset_mock()
        system.run_as_admin.side_effect = subprocess.TimeoutExpired("pkexec", 180)
        with self.assertRaisesRegex(module.OverlayError, "eac_cancelled"):
            module.GameSystem.reboot_eac(system)
        reopen.cancel.assert_called_once_with()

    def test_only_the_eac_entry_counts_as_active(self):
        # Il kernel giusto aperto da Limine non supera i controlli di Easy Anti-Cheat.
        for code, entry, state in ((0, "cachyos-eac.conf", "active"),
                                   (0, "CachyOS.linux-cachyos-eac", "ready"), (0, "", "ready")):
            with self.answer(code, entry):
                self.assertEqual(module.GameSystem.eac_state(None), state)
        with self.answer(1), self.assertLogs(level="WARNING"):
            self.assertIsNone(module.GameSystem.eac_state(None))


if __name__ == "__main__":
    unittest.main()
