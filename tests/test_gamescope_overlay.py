import collections
import operator
import os
import re
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("overlay Gamescope solo su Linux")

try:
    import cairo
    import gi
except ImportError:
    cairo = gi = None

import gamescope_canvas as canvas
import gamescope_hud
import gamescope_icons
import gamescope_osd as osd
import gamescope_overlay as overlay
import gamescope_panel as panel
import gamescope_view as view_module
from gamescope_keyboard import Keyboard
from gamescope_media import OverlayError

GAME = {"window": 5, "pid": 50, "title": "Gioco"}


def window(number, title, **values):
    return {"window": number, "title": title, "front": False, "app": "", "launcher": False,
            "discord": False, "icon": None, "preview": None, **values}


WINDOWS = [window(5, "Gioco", front=True), window(6, "Posta", app="firefox"),
           window(1, "FEYORA", launcher=True)]
DEVICES = {
    "in_call": False,
    "outputs": [{"id": "1", "name": "Cuffie", "default": True, "form": ""},
                {"id": "2", "name": "Casse", "default": False, "form": ""}],
    "inputs": [{"id": "3", "name": "Microfono USB", "default": True, "form": ""}],
    "apps": [{"name": "Gioco", "ids": ["7", "8"], "volume": 80, "muted": False},
             {"name": "Spotify", "ids": ["9"], "volume": 50, "muted": True}]}
CABLE = {"available": True, "kind": "ethernet", "internet": "full", "wifi": True, "speed": 1000,
         "device": "eth", "uuid": "u", "dns": "google", "servers": ("8.8.8.8",)}
NETWORKS = [{"ssid": name, "signal": signal, "security": security, "active": active,
             "saved": saved, "locked": True} for name, signal, security, active, saved in (
                 ("Casa", 90, "WPA2", True, True), ("Salvata", 60, "WPA2", False, True),
                 ("Nuova", 40, "WPA2 WPA3", False, False), ("Ufficio", 9, "WPA2 802.1X", False, False))]
PAD, SPEAKER, NEW = ({"path": path, "name": name, "icon": icon, "paired": paired,
                      "connected": connected, "battery": battery}
                     for path, name, icon, paired, connected, battery in (
                         ("/pad", "Controller", "sports_esports", True, True, 80),
                         ("/cassa", "Cassa", "speaker", True, False, None),
                         ("/nuovo", "Tastiera", "keyboard", False, False, None)))
BLUETOOTH = {"available": True, "adapter": "/hci0", "on": True, "can_scan": True,
             "devices": [PAD, SPEAKER, NEW]}
MODS = {"reason": "", "optiscaler": {"on": False, "reason": ""},
        "noexcuse": {"on": False, "reason": "mods_gpu"}}
APPS = [{"id": "decibels.desktop", "name": "Decibels"},
        {"id": "spotify.desktop", "name": "Spotify"}]


def player(name, key, playing=False, **values):
    return {"bus": f"org.mpris.MediaPlayer2.{key}", "name": name, "key": key, "playing": playing,
            "dedicated": True, "title": "Brano", "artist": "Artista",
            "art": "", "position": 10.0, "length": 100.0, **values}


def fake_system():
    system = MagicMock()
    system.game.return_value = dict(GAME)
    system.launcher_in_front.return_value = False
    system.in_front.return_value = True
    system.game_details.return_value = {"started": None, "picture": None}
    system.controller_battery.return_value = None
    system.controller_batteries.return_value = {}
    system.screen.return_value = {name: {"ready": True, "on": False} for name in ("vrr", "hdr")}
    system.audio_devices.return_value = DEVICES
    system.volume.return_value = (45, False)
    system.microphone.return_value = (100, False)
    system.players.installed.return_value = APPS
    system.players.open_players.return_value = []
    system.start_player.return_value = ""
    system.players.current.side_effect = lambda players: players[0] if players else None
    system.players.favourite.return_value = APPS[1]
    system.pictures.get.return_value = None
    system.performance.return_value = {
        "cpu": 12.4, "cpu_temp": 40.2, "gpu": 50, "gpu_temp": None,
        "ram": (8 * 2**30, 32 * 2**30), "vram": None}
    system.osd_level, system.osd_position = "essential", "top-left"
    system.osd_sample.return_value = None
    system.launcher_in_front.return_value = False
    system.fps_limit, system.filter, system.sharpness = 0, "linear", "medium"
    system.power_profile.return_value = "balanced"
    system.is_remembered.return_value = False
    system.eac_state.return_value = "ready"
    system.game_mode.return_value = "available"
    system.boots.return_value = False
    system.discord_place.return_value = "here"
    system.network.status.return_value = CABLE
    system.network.networks.return_value = NETWORKS
    system.network.online.return_value = True
    system.bluetooth.status.return_value = BLUETOOTH
    system.game_mods.return_value = MODS
    system.discord_window.in_front.return_value = False
    system.discord_window.wait_front.return_value = True
    system.player_in_front.return_value = False
    system.choosing_file.return_value = False
    system.players.find.return_value = None
    system.x11.size.side_effect = lambda window=None: (1280, 720) if window else (1920, 1080)
    system.front_window.return_value = (5, 50)
    system.open_windows.return_value = WINDOWS
    system.close_window.return_value = True
    return system


class OverlayHostTests(unittest.TestCase):
    def setUp(self):
        monitor = patch.object(gamescope_hud, "_ControllerMonitor")
        monitor.start()
        self.addCleanup(monitor.stop)
        # Il lavoro in background viene eseguito subito, cosi' i test sono ripetibili.
        worker = patch.object(overlay, "_Worker")
        worker.start().return_value.submit.side_effect = lambda function, *args: function(*args)
        self.addCleanup(worker.stop)
        self.state = overlay._OverlayState(lambda function, *args: function(*args))
        self.state.window, self.state.osd = MagicMock(), MagicMock()
        self.state.window.update.side_effect = lambda *_args: self.state.mark_drawn()
        self.system = fake_system()
        self.sound = MagicMock()
        self.mouse = MagicMock()
        self.host = overlay._OverlayHost(self.state, self.system, sound=self.sound,
                                         mouse=self.mouse)
        self.physical, self.virtual = MagicMock(name="fisico"), MagicMock(name="virtuale")
        self.host.monitor.controllers = {"a": self.physical, "b": self.virtual}

    def press(self, *controls):
        for control in controls:
            self.host._handle_control(control, self.physical)

    def open(self, section="game", action=None):
        self.press("guide")
        self.press(*["rb"] * overlay.SECTIONS.index(section))
        if action:
            actions = [tile.action for tile in self.state.view.tiles]
            self.press(*["right"] * actions.index(action))

    def test_guide_opens_the_window_and_keeps_every_pad_away_from_the_game(self):
        self.open()
        visible, view = self.state.window.update.call_args.args[:2]
        self.assertTrue(visible)
        self.assertEqual((view.title, view.section, view.selected), ("Gioco", 0, 0))
        self.physical.grab.assert_called_with(True)
        self.virtual.grab.assert_called_with(True)
        self.press("b")
        self.assertFalse(self.state.window.update.call_args.args[0])
        self.physical.grab.assert_called_with(False)
        self.virtual.grab.assert_called_with(False)

    def heard(self, *controls):
        self.sound.play.reset_mock()
        self.press(*controls)
        return [(call.args[0], call.args[1]) for call in self.sound.play.call_args_list]

    def test_every_command_has_its_own_sound(self):
        self.assertEqual(self.heard("guide"), [("open", 0)])
        self.assertEqual(self.heard("right", "left"), [("move", 0), ("move", -2)])
        self.assertEqual(self.heard("rb", "lb"), [("tab", 0), ("tab", -3)])
        self.assertEqual(self.heard("b"), [("close", 0)])
        self.open("audio", "volume_up")
        self.assertEqual(self.heard("a"), [("step", 0)])
        self.system.change_volume.side_effect = OverlayError("failed")
        self.assertEqual(self.heard("a"), [("error", 0)])

    def test_sounds_follow_the_launcher_settings_when_the_panel_opens(self):
        with patch.object(overlay, "read_json", return_value={"settings": {"sfx_volume": 20}}):
            self.press("guide")
        self.sound.configure.assert_called_with({"sfx_volume": 20})

    def test_game_is_blurred_only_while_the_panel_is_open(self):
        def blurred():
            return [call.args[0] for call in self.system.blur.call_args_list]
        self.host._tick()
        self.assertEqual(blurred(), [False])        # puo' averla lasciata un overlay interrotto
        self.open()
        self.press("rb", "b")
        self.assertEqual(blurred(), [False, True, False])
        self.system.take_preview.assert_called_once_with()

    def test_chosen_filter_is_visible_for_a_moment_without_blur(self):
        self.open("scaling", "fsr")
        self.press("a")
        self.assertEqual(self.system.blur.call_args.args, (False,))
        self.host._sharp_until = 0.0
        self.host._tick()
        self.assertEqual(self.system.blur.call_args.args, (True,))

    def test_duplicate_guide_from_the_virtual_pad_does_not_close_the_panel(self):
        with patch.object(gamescope_hud.time, "monotonic", return_value=100.0):
            self.host._handle_control("guide", self.physical)
            self.host._handle_control("guide", self.virtual)
        self.assertTrue(self.host.visible)
        with patch.object(gamescope_hud.time, "monotonic", return_value=101.0):
            self.host._handle_control("guide", self.virtual)
        self.assertFalse(self.host.visible)

    def test_pad_stays_with_the_game_when_the_window_is_not_drawn(self):
        self.state.window.update.side_effect = None
        self.host.RENDER_TIMEOUT_SECONDS = 0
        with self.assertLogs(level="WARNING"):
            self.press("guide")
        self.assertFalse(self.host.visible)
        self.physical.grab.assert_called_with(False)

    def test_every_pad_commands_the_panel_whoever_opened_it(self):
        self.host._handle_control("guide", self.virtual)    # la copia di Steam e' arrivata prima
        self.press("rb")
        self.assertEqual(self.host.section, 1)

    def test_pad_that_appears_while_the_panel_is_open_is_kept_from_the_game(self):
        late = MagicMock()
        self.host._on_connected(late)
        late.grab.assert_not_called()
        self.open()
        self.host._on_connected(late)
        late.grab.assert_called_once_with(True)

    def test_shoulder_buttons_change_section_and_wrap(self):
        self.open()
        seen = []
        for _ in overlay.SECTIONS:
            self.press("rb")
            seen.append(self.state.view.section)
        self.assertEqual(seen, [1, 2, 3, 4, 5, 6, 7, 0])
        self.press("lb")
        self.assertEqual(self.state.view.section, len(overlay.SECTIONS) - 1)
        self.press("right", "up", "x", "start")   # tasti senza funzione: nessun effetto
        self.assertEqual((self.state.view.section, self.state.view.selected), (7, 1))

    def test_every_enabled_tile_runs_its_own_function(self):
        self.system.players.open_players.return_value = [player("X", "x", True)]
        self.system.screenshot.return_value = "/x/a.png"
        self.system.filter = "fsr"
        expected = {
            ("game", "to_launcher"): ("show_launcher",), ("game", "screenshot"): ("screenshot",),
            ("windows", "window:5"): ("show_window", 5),
            ("windows", "window:6"): ("show_window", 6),
            ("windows", "window:1"): ("show_window", 1),
            ("audio", "volume_down"): ("change_volume", "down"),
            ("system", "suspend"): ("power", "suspend"),
            ("audio", "volume_mute"): ("change_volume", "mute"),
            ("audio", "volume_up"): ("change_volume", "up"),
            ("audio", "microphone"): ("toggle_microphone",),
            ("music", "previous"): ("players.control", "Previous"),
            ("music", "play"): ("players.control", "PlayPause"),
            ("music", "next"): ("players.control", "Next"),
            ("music", "open_player"): ("start_player", "spotify.desktop"),
            ("internet", "wifi_power"): ("network.set_wifi", False),
            ("performance", "osd_level"): ("next_osd", "level"),
            ("performance", "osd_position"): ("next_osd", "position"),
            ("performance", "fps_limit"): ("next_fps_limit",),
            ("performance", "power"): ("next_power_profile",),
            ("performance", "vrr"): ("toggle_screen", "vrr"),
            ("performance", "hdr"): ("toggle_screen", "hdr"),
            ("scaling", "linear"): ("set_filter", "linear"), ("scaling", "fsr"): ("set_filter", "fsr"),
            ("scaling", "nis"): ("set_filter", "nis"), ("scaling", "pixel"): ("set_filter", "pixel"),
            ("scaling", "sharpness"): ("next_sharpness",),
            ("scaling", "remember"): ("toggle_remember",)}
        tested = set()
        with patch.object(overlay.time, "sleep"):
            for section in overlay.SECTIONS:
                self.open(section)
                actions = [tile.action for tile in self.state.view.tiles]
                self.press("b")
                for action in actions:
                    if action in ("resume", "mouse", "keyboard", *overlay.CONFIRMED, *overlay.CONFIRMED_IN_GAME, *overlay.MODS,
                                  "bt_power", *self.host.POPUPS):
                        continue
                    with self.subTest(section=section, action=action):
                        method, *arguments = expected[section, action]
                        self.open(section, action)
                        self.press("a")
                        operator.attrgetter(method)(self.system).assert_called_with(*arguments)
                        tested.add((section, action))
                        if self.host.visible:
                            self.press("b")
        self.assertEqual(tested, set(expected))

    def batteries(self, **levels):
        self.system.controller_batteries.return_value = levels
        self.host._watched_at = self.host._battery_at = -100
        self.host._tick()
        calls = self.state.window.show_toast.call_args_list
        texts = [call.args[0].text for call in calls
                 if call.args[0] and call.args[0].icon == "battery_alert"]
        self.state.window.show_toast.reset_mock()
        return texts

    def test_a_low_controller_is_announced_once_for_each_threshold(self):
        self.assertEqual(self.batteries(a=21), [])
        self.assertEqual(self.batteries(a=20), ["Batteria al 20%"])
        self.assertEqual(self.batteries(a=18), [])
        self.assertEqual(self.batteries(a=22), [])      # la misura oscilla
        self.assertEqual(self.batteries(a=19), [])
        self.assertEqual(self.batteries(a=9), ["Batteria al 9%"])
        self.assertEqual(self.batteries(a=8), [])
        self.assertEqual(self.batteries(), [])          # in carica
        self.assertEqual(self.batteries(a=8, b=60), ["Batteria al 8%"])

    def test_no_battery_warning_over_the_open_panel(self):
        self.open("game")
        self.assertEqual(self.batteries(a=5), [])
        self.press("b")
        self.assertEqual(self.batteries(a=5), ["Batteria al 5%"])

    def test_vrr_and_hdr_explain_why_they_are_unavailable(self):
        for ready, on, enabled in ((False, False, False), (True, False, True), (False, True, True)):
            self.system.screen.return_value = dict.fromkeys(("vrr", "hdr"), {"ready": ready, "on": on})
            self.open("performance")
            tiles = {tile.action: tile for tile in self.state.view.tiles}
            for name in ("vrr", "hdr"):
                self.assertEqual((tiles[name].enabled, tiles[name].active), (enabled, on))
                self.assertIn(tiles[name].disabled_reason, view_module.LABELS["it"])
                self.assertIn(tiles[name].disabled_reason, view_module.LABELS["en"])
            self.press("b")

    def front(self, value=True):
        self.system.discord_window.in_front.return_value = value
        self.host._watched_at = -10
        self.host._tick()

    def test_discord_starts_with_the_mouse_on_and_then_obeys_like_the_others(self):
        self.system.front_window.return_value = (8, 80)
        self.front()
        self.mouse.set_active.assert_called_with(True)
        self.physical.grab.assert_called_with(True)
        self.virtual.grab.assert_called_with(True)
        self.assertEqual(self.state.window.show_toast.call_args.args[0].keys[-1][0], "VIEW")
        self.host._on_raw_event(self.physical, 1, 2, 3)
        self.mouse.event.assert_called_once_with(self.physical, 1, 2, 3)
        self.press("guide")
        self.mouse.set_active.assert_called_with(False)     # il pannello usa gli stessi tasti
        self.press("b")
        self.mouse.set_active.assert_called_with(True)
        self.physical.grab.assert_called_with(True)         # il gioco non deve ricevere nulla
        self.press("select")
        self.mouse.set_active.assert_called_with(False)
        self.physical.grab.assert_called_with(False)
        self.assertIsNone(self.state.window.show_toast.call_args.args[0])
        self.front()
        self.mouse.set_active.assert_called_with(False)     # resta spento
        self.open("game", "mouse")
        self.press("a")
        self.mouse.set_active.assert_called_with(True)
        self.press("select")
        self.host.open_discord()                            # riaprirlo lo riaccende
        self.mouse.set_active.assert_called_with(True)

    def test_mouse_is_switched_on_for_one_program_only(self):
        self.open("game", "mouse")
        self.assertEqual(self.state.view.tiles[self.state.view.selected].value, "No")
        self.press("a")
        self.assertFalse(self.host.visible)
        self.mouse.set_active.assert_called_with(True)
        self.physical.grab.assert_called_with(True)
        self.assertEqual(self.state.window.show_toast.call_args.args[0].icon, "mouse")
        self.system.front_window.return_value = (6, 60)     # si passa a un altro programma
        self.front(False)
        self.mouse.set_active.assert_called_with(False)
        self.physical.grab.assert_called_with(False)
        self.system.front_window.return_value = (7, 50)     # un'altra finestra del primo
        self.front(False)
        self.mouse.set_active.assert_called_with(True)
        self.press("select")
        self.mouse.set_active.assert_called_with(False)
        self.open("game", "mouse")
        self.press("a", "guide")
        self.assertTrue(self.state.view.tiles[2].active)
        self.press("right", "right", "a")
        self.mouse.set_active.assert_called_with(False)

    def test_windows_are_shown_with_the_last_used_first(self):
        self.open("windows")
        view = self.state.view
        self.assertEqual([tile.label for tile in view.tiles], ["Gioco", "Posta", "FEYORA"])
        self.assertEqual((view.title, view.detail), ("Gioco", "In primo piano"))
        self.press("right")
        self.assertEqual((self.state.view.title, self.state.view.detail),
                         ("Posta", "Aperta dietro · firefox"))
        self.press("a")
        self.system.show_window.assert_called_once_with(6)
        self.assertFalse(self.host.visible)

    def test_window_is_closed_politely_or_by_force_with_a_second_press(self):
        self.open("windows")
        self.press("right", "x")
        self.system.close_window.assert_called_once_with(6)
        self.assertIn("Posta", self.state.view.message)
        self.system.close_window.return_value = False
        self.press("x")
        self.assertIn("Y la chiude", self.state.view.message)
        self.press("y")
        self.system.force_close.assert_not_called()
        self.system.open_windows.return_value = [WINDOWS[0], WINDOWS[2]]
        self.host._refresh(False)       # nel frattempo Posta si e' chiusa da sola
        self.press("left", "y")
        self.system.force_close.assert_not_called()         # e' un'altra finestra
        self.press("y")
        self.system.force_close.assert_called_once_with(5)
        self.assertTrue(self.host.visible)

    def test_feyora_is_not_closed_from_the_windows(self):
        self.open("windows")
        self.press("left", "y", "y", "x")
        self.assertIn("FEYORA", self.state.view.message)
        self.system.force_close.assert_not_called()
        self.system.close_window.assert_not_called()
        self.press("b", "guide", "x", "y")      # altrove X e Y non fanno nulla
        self.system.close_window.assert_not_called()

    def test_view_button_stays_with_the_game(self):
        self.system.front_window.reset_mock()
        self.press("select")
        self.system.front_window.assert_not_called()

    def test_launcher_button_opens_discord_but_spares_a_call_on_the_desktop(self):
        self.system.discord_place.return_value = "desktop"
        self.system.audio_devices.return_value = {**DEVICES, "in_call": True}
        self.host.open_discord()
        self.system.discord_window.move_here.assert_not_called()
        self.assertIn("chiamata", self.state.window.show_toast.call_args.args[0].text)
        self.host.open_discord()            # ripremuto subito: e' una conferma
        self.system.discord_window.move_here.assert_called_once_with()
        self.host.open_discord()            # e la volta dopo si ricomincia
        self.system.discord_window.move_here.assert_called_once_with()
        self.system.audio_devices.return_value = DEVICES
        self.host._move_until = 0.0
        self.host.open_discord()
        self.assertEqual(self.system.discord_window.move_here.call_count, 2)
        self.system.discord_place.return_value = "here"
        self.host.open_discord()
        self.system.discord_window.show.assert_called_once_with(True)

    def test_missing_connection_is_announced_once_and_leads_to_internet(self):
        self.host.on_network_change()
        self.state.window.show_toast.assert_not_called()
        self.system.network.online.return_value = False
        self.host.on_network_change()
        self.host.on_network_change()
        toast = self.state.window.show_toast.call_args.args[0]
        self.assertEqual((toast.title, toast.icon), ("Non connesso", "wifi_off"))
        self.state.window.show_toast.assert_called_once()
        self.press("guide")
        self.assertEqual(overlay.SECTIONS[self.host.section], "internet")
        self.system.network.online.return_value = True
        self.host.on_network_change()           # col pannello aperto lo dice il pannello
        self.assertEqual(self.state.view.message, "Di nuovo connesso")
        self.state.window.show_toast.assert_called_once()

    def network(self, **values):
        self.system.network.status.return_value = {**CABLE, **values}

    def finish(self):
        self.host._waiting.join(5)

    def test_new_network_asks_for_the_password(self):
        self.open("internet", "wifi_networks")
        self.press("a", "down", "down", "a")
        keyboard = self.state.view.popup.keyboard
        self.assertEqual((keyboard.target, keyboard.key), ("Nuova", "q"))
        self.press("a", "a", "x", "start")
        self.assertIn("8 caratteri", self.state.view.message)
        self.system.network.connect.assert_not_called()
        self.press(*["a"] * 7, "start")
        self.finish()
        self.system.network.connect.assert_called_once_with(NETWORKS[2], "q" * 8)
        self.assertEqual((self.state.view.popup, self.state.view.message), (None, "Connesso"))

    def test_bluetooth_devices_are_searched_only_while_the_list_is_open(self):
        scan = self.system.bluetooth.scan
        self.open("internet", "bt_devices")
        self.assertNotIn(((True,),), scan.call_args_list)
        self.press("a")
        scan.assert_called_with(True)
        self.assertEqual([(row.label, row.detail) for row in self.state.view.popup.rows], [
            ("I tuoi dispositivi", ""), ("Controller", "Connesso · 80%"),
            ("Cassa", "Non connesso"), ("Nelle vicinanze", ""), ("Tastiera", "Da abbinare")])
        self.press("guide")
        scan.assert_called_with(False)

    def test_bluetooth_device_connects_in_the_background(self):
        self.open("internet", "bt_devices")
        self.press("a", "down", "down", "a")
        self.finish()
        self.system.bluetooth.connect.assert_called_once_with(NEW)
        self.assertEqual(self.state.view.message, "Connesso")
        self.assertIsNotNone(self.state.view.popup)     # si vede il risultato nell'elenco

    def test_bluetooth_says_why_a_device_does_not_connect(self):
        self.system.bluetooth.connect.side_effect = OverlayError("bt_away")
        self.open("internet", "bt_devices")
        self.press("a", "down", "a")
        self.finish()
        self.assertIn("accendilo", self.state.view.message)

    def test_losing_the_controller_needs_a_second_press(self):
        bluetooth = self.system.bluetooth
        self.open("internet", "bt_devices")
        self.press("a", "a")
        bluetooth.disconnect.assert_not_called()
        self.press("a")
        self.finish()
        bluetooth.disconnect.assert_called_once_with(PAD)
        self.press("b", "right", "a")
        bluetooth.set_power.assert_not_called()
        self.press("a")
        bluetooth.set_power.assert_called_once_with(BLUETOOTH, False)

    def test_removing_a_bluetooth_device_needs_a_second_press_on_the_same_one(self):
        forget = self.system.bluetooth.forget
        self.open("internet", "bt_devices")
        self.press("a", "x", "down", "x")
        forget.assert_not_called()
        self.press("x")
        self.finish()
        forget.assert_called_once_with(BLUETOOTH, SPEAKER)
        self.press("down", "x", "x")        # quello nuovo non e' abbinato
        forget.assert_called_once()

    def test_an_empty_bluetooth_list_waits_until_b(self):
        self.system.bluetooth.status.return_value = {**BLUETOOTH, "devices": []}
        self.open("internet", "bt_devices")
        self.press("a", "down", "a", "x")
        self.assertEqual([row.label for row in self.state.view.popup.rows],
                         ["Cerco dispositivi in abbinamento…"])
        self.press("b")
        self.assertIsNone(self.state.view.popup)

    def test_refused_password_can_be_typed_again(self):
        self.system.network.connect.side_effect = OverlayError("wifi_password")
        self.open("internet", "wifi_networks")
        self.press("a", "down", "a")            # rete salvata: si prova con la sua password
        self.finish()
        self.system.network.connect.assert_called_once_with(NETWORKS[1], "")
        self.assertEqual(self.state.view.popup.keyboard.target, "Salvata")
        self.assertEqual(self.state.view.message, "Password non accettata")
        self.press("b")
        self.assertIsNone(self.state.view.popup.keyboard)       # di nuovo l'elenco
        self.press("rb")
        self.assertIsNone(self.state.view.popup)

    def test_keyboard_appears_on_text_only_and_only_when_allowed(self):
        self.mouse.place.return_value = (30, 700, 1280, 720, False)
        self.state.typing = MagicMock()
        self.host._desk = True
        self.mouse.over_text.return_value = False
        self.host._clicked()
        self.assertIsNone(self.host._typing)
        self.mouse.over_text.return_value = True
        with patch.object(overlay, "read_json",
                          return_value={"settings": {"virtual_keyboard": False}}):
            self.host._clicked()
        self.assertIsNone(self.host._typing)
        with patch.object(overlay, "read_json", return_value={"settings": {}}):
            self.host._clicked()
        self.assertTrue(self.host._typing_top)      # il campo e' in basso: sta sopra
        self.mouse.pause.assert_called_once_with(True)

    def test_typing_goes_to_the_program_and_b_stops(self):
        self.mouse.place.return_value = (30, 40, 1280, 720, False)
        self.state.typing = MagicMock()
        self.host._open_typing()
        for control in ("a", "lt", "a", "y", "x", "b"):
            self.host._handle_typing(control)
        self.assertEqual([call.args[0] for call in self.mouse.write.call_args_list],
                         ["q", "Q", " "])
        self.mouse.press.assert_called_once_with(overlay.PadMouse.BACKSPACE)
        self.assertIsNone(self.host._typing)
        self.mouse.pause.assert_called_with(False)
        self.state.typing.assert_called_with(None)
        self.host._open_typing()
        self.host._handle_typing("start")
        self.mouse.press.assert_called_with(overlay.PadMouse.ENTER)

    def test_keyboard_opens_over_a_game_and_gives_the_pads_back(self):
        self.state.typing = MagicMock()
        for way in ("tile", "combo"):
            with self.subTest(way=way):
                if way == "tile":
                    self.open("game", "keyboard")
                    self.press("a")
                else:                       # Guida tenuto premuto e X, come su Steam
                    self.host._on_raw_event(self.physical, overlay.EV_KEY, overlay.BTN_MODE, 1)
                    self.press("guide", "x")
                    self.host._on_raw_event(self.physical, overlay.EV_KEY, overlay.BTN_MODE, 0)
                self.assertFalse(self.host.visible)
                self.assertFalse(self.host._desk)           # senza mouse gamepad
                self.assertTrue(self.host._typing)
                self.physical.grab.assert_called_with(True)
                self.host._follow_front()
                self.virtual.grab.assert_called_with(True)
                self.mouse.write.reset_mock()
                self.press("a")
                self.mouse.write.assert_called_once_with("q")
                self.press("start")
                self.mouse.press.assert_called_with(overlay.PadMouse.ENTER)
                self.assertIsNone(self.host._typing)
                self.physical.grab.assert_called_with(False)
                self.virtual.grab.assert_called_with(False)
        self.press("x")                     # senza Guida X resta del gioco
        self.assertIsNone(self.host._typing)

    def test_music_player_opens_behind_and_says_where_it_is(self):
        toast = self.state.window.show_toast
        self.system.start_player.return_value = ""
        self.host.open_player()
        self.assertTrue(self.host.music.active)
        self.assertEqual(toast.call_args.args[0].text,
                         "Si apre in sottofondo: lo trovi in Finestre")
        self.host.open_player()                 # premuto due volte: non lo avvia ancora
        self.system.start_player.assert_called_once_with("spotify.desktop")
        self.mouse.set_active.assert_not_called()
        self.host.music.stop()
        for place, text in (("here", "È già aperto: lo trovi in Finestre"),
                            ("desktop", "È già aperto sul desktop: comandalo da qui")):
            self.host._started = ("", 0.0)
            self.system.start_player.return_value = place
            self.host.open_player()
            self.assertEqual(toast.call_args.args[0].text, text)
            self.assertFalse(self.host.music.active)
        self.system.players.favourite.return_value = None
        self.host.open_player()
        self.assertEqual(self.state.window.show_toast.call_args.args[0].text,
                         "Nessun lettore musicale installato")

    def test_a_waiting_client_is_announced_and_guide_leads_to_it(self):
        self.system.x11.title.return_value = "Epic Games Launcher"
        self.host._client_waiting(9)
        self.assertEqual(self.state.window.show_toast.call_args.args[0].title,
                         "Epic Games Launcher")
        self.press("guide")
        self.assertEqual(overlay.SECTIONS[self.state.view.section], "windows")
        self.press("b")
        self.system.game_started.return_value = True
        self.host._game_started(True)
        self.press("guide")
        self.assertEqual(self.state.view.section, 0)

    def test_trigger_counts_once_per_pull(self):
        pad = MagicMock(triggers={5: ("rt", 500)})
        self.assertEqual([self.host._trigger(pad, overlay.EV_ABS, 5, value)
                          for value in (100, 600, 900, 100, 700)], ["", "rt", "", "", "rt"])

    def test_company_networks_are_left_to_the_desktop(self):
        self.open("internet", "wifi_networks")
        self.press("a", "up", "a")
        self.assertIn("desktop", self.state.view.message)
        self.system.network.connect.assert_not_called()

    def test_dns_and_wifi_are_changed(self):
        self.open("internet", "dns")
        self.press("a")
        self.assertEqual(self.row(), "dns:google")
        self.press("up", "a")
        self.system.network.set_dns.assert_called_once_with(CABLE, "cloudflare")
        self.assertIsNone(self.state.view.popup)
        with patch.object(overlay.time, "sleep"):
            self.press("left", "a")
        self.system.network.set_wifi.assert_called_once_with(False)

    def test_mod_needs_a_second_press_and_explains_the_next_start(self):
        self.open("scaling", "optiscaler")
        self.press("a")
        self.system.mods.switch.assert_not_called()
        self.assertIn("mai online", self.state.view.message)
        self.press("a")
        self.finish()
        self.system.mods.switch.assert_called_once_with(MODS, "optiscaler")
        self.assertIn("prossimo avvio", self.state.view.message)
        self.press("right", "a", "a")
        self.system.mods.switch.assert_called_once()
        self.assertIn("RX 7000", self.state.view.message)

    def test_active_mod_can_always_be_removed_and_its_menu_opened(self):
        mods = {**MODS, "optiscaler": {"on": True, "reason": "mods_online"}}
        self.system.game_mods.return_value = mods
        self.open("scaling", "optiscaler")
        self.press("a")
        self.finish()
        self.system.mods.switch.assert_called_once_with(mods, "optiscaler")
        self.assertIn("Tolto", self.state.view.message)
        self.press("right", "right", "a")
        self.system.open_mod_menu.assert_called_once_with("optiscaler")
        self.assertFalse(self.host.visible)
        self.mouse.set_active.assert_called_with(True)      # il menu si usa col puntatore

    def test_closing_the_game_needs_a_second_press(self):
        self.open("game", "close_game")
        self.press("a")
        self.system.close_game.assert_not_called()
        self.assertIn("persi", self.state.view.message)
        self.press("left", "right", "a")   # spostarsi annulla la conferma
        self.system.close_game.assert_not_called()
        self.press("a")
        self.system.close_game.assert_called_once_with()
        self.assertFalse(self.host.visible)

    def test_power_commands_need_a_second_press(self):
        for action in ("power_off", "reboot"):
            with self.subTest(action):
                self.open("system", action)
                self.press("a")
                self.system.power.assert_not_called()
                self.assertIn("persi", self.state.view.message)
                self.press("right", "left", "a")   # spostarsi annulla la conferma
                self.system.power.assert_not_called()
                self.press("a")
                self.system.power.assert_called_once_with(action)
                self.system.power.reset_mock()
                self.press("b")

    def test_suspending_closes_the_panel_first(self):
        self.open("system", "suspend")
        self.system.power.side_effect = lambda _action: self.assertFalse(self.host.visible)
        self.press("a")
        self.system.power.assert_called_once_with("suspend")

    def test_eac_restart_reports_a_refused_password(self):
        self.system.reboot_eac.side_effect = OverlayError("eac_cancelled")
        self.open("system", "reboot_eac")
        self.press("a")
        self.system.reboot_eac.assert_not_called()
        self.press("a")
        self.host._waiting.join(5)
        self.system.reboot_eac.assert_called_once_with()
        self.assertEqual(self.state.view.message, "Riavvio con EAC annullato")

    def test_restart_in_gnome_is_offered_only_if_the_computer_starts_in_feyora(self):
        self.system.boots.return_value = False
        self.open("system")
        self.assertNotIn("reboot_gnome", [tile.action for tile in self.state.view.tiles])
        self.press("b")
        self.system.boots.return_value = True
        self.open("system", "reboot_gnome")
        self.press("a")
        self.system.reboot_gnome.assert_not_called()    # chiede conferma
        self.press("a")
        self.system.reboot_gnome.assert_called_once_with()

    def test_game_mode_is_entered_from_the_desktop(self):
        self.system.game.return_value = None
        self.system.game_mode_installed.return_value = False
        self.system.enter_game_mode.side_effect = OverlayError("gamemode_cancelled")
        self.open("system", "gamemode")
        self.press("a")         # nessun gioco aperto: basta una pressione
        self.host._waiting.join(5)
        self.system.enter_game_mode.assert_called_once_with()
        self.assertIn("non installata", self.state.view.message)

    def test_return_to_desktop_closes_the_game_first(self):
        self.system.game_mode.return_value = "active"
        order = []
        self.system.close_game.side_effect = lambda: order.append("gioco")
        self.system.to_desktop.side_effect = lambda: order.append("desktop")
        self.open("system", "to_desktop")
        self.press("a")
        self.assertEqual(order, [])     # c'e' un gioco: chiede conferma
        self.press("a")
        self.assertEqual(order, ["gioco", "desktop"])
        self.system.game.return_value = None
        self.press("b")
        self.open("system", "to_desktop")
        self.press("a")
        self.assertEqual(order, ["gioco", "desktop", "desktop"])

    def test_eac_restart_asks_the_password_in_game_mode_too(self):
        self.system.game_mode.return_value = "active"
        self.open("system", "reboot_eac")
        self.press("a")
        self.system.reboot_eac.assert_not_called()      # serve la conferma
        self.press("a")
        self.host._waiting.join(5)
        self.system.reboot_eac.assert_called_once_with()

    def test_eac_restart_is_offered_only_where_it_is_set_up(self):
        self.system.eac_state.return_value = None
        self.system.game_mode.return_value = ""
        self.open("system")
        self.assertEqual([tile.action for tile in self.state.view.tiles],
                         ["power_off", "reboot", "suspend"])

    def test_expired_confirmation_does_not_close_the_game(self):
        self.open("game", "close_game")
        self.press("a")
        self.host._confirm_until = 0.0
        self.press("a")
        self.system.close_game.assert_not_called()

    def test_disabled_tile_explains_why_and_does_nothing(self):
        self.system.game.return_value = None
        self.open("game", "close_game")
        self.press("a", "a")
        self.system.close_game.assert_not_called()
        self.assertEqual(self.state.view.message, "Nessun gioco aperto")
        self.press("rb")
        self.assertEqual(self.state.view.message, "")

    def test_launcher_in_front_offers_to_go_back_to_the_game(self):
        self.system.in_front.return_value = False
        for launcher, detail in ((True, True), (False, False)):     # False: c'e' Discord davanti
            with self.subTest(launcher=launcher):
                self.system.show_game.reset_mock()
                self.system.launcher_in_front.return_value = launcher
                self.open("game", "to_game")
                self.assertEqual(self.host.labels["behind"] in self.state.view.detail, detail)
                self.press("a")
                self.system.show_game.assert_called_once_with()
                self.assertFalse(self.host.visible)

    def test_without_a_game_feyora_is_reachable_from_discord(self):
        self.system.game.return_value = None
        self.open("game", "to_launcher")
        self.press("a")
        self.system.show_launcher.assert_called_once_with()

    def test_errors_are_shown_in_the_panel(self):
        self.system.next_power_profile.side_effect = OverlayError("unavailable")
        self.open("performance", "power")
        with self.assertLogs(level="WARNING"):
            self.press("a")
        self.assertEqual(self.state.view.message, "Funzione non disponibile")

    def rows(self):
        return [row.key for row in self.state.view.popup.rows if row.key]

    def row(self):
        popup = self.state.view.popup
        return popup.rows[popup.selected].key

    def test_output_window_lists_outputs_and_microphones(self):
        self.open("audio", "output")
        self.press("a")
        self.system.set_default_device.assert_not_called()
        self.assertEqual(self.rows(), ["device:1", "device:2", "device:3"])
        self.assertEqual(self.row(), "device:1")     # parte da quella in uso
        self.press("down", "a")
        self.system.set_default_device.assert_called_once_with("2")
        self.assertEqual(self.row(), "device:2")     # resta aperta per scegliere il microfono
        self.press("down", "a", "down")
        self.system.set_default_device.assert_called_with("3")
        self.assertEqual(self.row(), "device:1")
        self.press("b")
        self.assertIsNone(self.state.view.popup)
        self.assertTrue(self.host.visible)
        self.press("b")
        self.assertFalse(self.host.visible)

    def test_shoulder_buttons_leave_the_small_window(self):
        self.open("audio", "output")
        self.press("a", "rb")
        self.assertIsNone(self.state.view.popup)
        self.assertEqual(self.state.view.section, 3)

    def test_mixer_changes_every_stream_of_the_chosen_app(self):
        self.open("audio", "mixer")
        self.press("a", "right")
        self.system.change_volume.assert_called_with("up", "7", "8")
        self.press("down", "left")
        self.system.change_volume.assert_called_with("down", "9")
        self.press("a")
        self.system.change_volume.assert_called_with("mute", "9")
        self.system.audio_devices.return_value = {**DEVICES, "apps": []}
        self.host._refresh(False)
        self.assertIsNone(self.state.view.popup)

    def test_player_window_changes_or_opens_a_player(self):
        self.system.players.open_players.return_value = [
            player("Spotify", "spotify.desktop"), player("Chrome", "chromium", dedicated=False)]
        self.system.players.find.side_effect = {"chromium": player("Chrome", "chromium")}.get
        self.open("music", "players")
        self.press("a")
        self.assertEqual(self.rows(), ["player:spotify.desktop", "player:chromium",
                                       "player:decibels.desktop"])
        self.press("down", "a")
        self.system.players.choose.assert_called_with("chromium")
        self.assertIsNone(self.state.view.popup)
        self.assertEqual(self.state.view.message, "")
        self.press("a", "up", "a")
        self.system.players.choose.assert_called_with("decibels.desktop")
        self.system.start_player.assert_called_once_with("decibels.desktop")
        self.assertTrue(self.host.visible)      # si apre dietro: il pannello resta

    def test_counter_is_updated_only_while_it_is_on(self):
        self.host._tick()
        self.state.osd.update.assert_not_called()
        self.system.osd_sample.return_value = sample = osd.Sample("essential", "top-left")
        self.host._tick()
        self.state.osd.update.assert_called_once_with(sample, self.state.accent, False)
        self.system.osd_sample.return_value = None
        self.host._tick()
        self.host._tick()
        self.assertEqual(self.state.osd.update.call_count, 2)
        self.assertIsNone(self.state.osd.update.call_args.args[0])
        self.assertEqual(self.host._pause(), overlay.OSD_SECONDS)
        self.system.osd_level = "off"
        self.assertEqual(self.host._pause(), 1)

    def test_counter_does_not_cover_feyora(self):
        self.system.osd_sample.return_value = sample = osd.Sample("essential", "top-left")
        self.host._tick()
        self.system.launcher_in_front.return_value = True
        self.host._update_osd()     # la finestra resta aperta: riaprirla farebbe un lampo
        self.assertEqual(self.state.osd.update.call_args.args, (sample, self.state.accent, True))
        self.host.visible = True     # nel pannello si sta scegliendo dove metterlo
        self.host._update_osd()
        self.assertEqual(self.state.osd.update.call_args.args, (sample, self.state.accent, False))

    def test_closed_panel_reads_nothing(self):
        self.system.reset_mock()
        self.host._refresh(True)
        self.system.game.assert_not_called()

    def test_reduced_motion_follows_the_launcher_setting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "launcher_data.json")
            with patch.object(overlay.paths, "DATA_FILE", path):
                for content, expected in ((
                        '{"settings": {"reduce_motion": true, "accent": "green"}}', True),
                                          ("{", True), ('{"settings": {}}', False)):
                    with open(path, "w", encoding="utf-8") as file:
                        file.write(content)
                    self.open()
                    self.assertEqual(self.state.window.update.call_args.args[2:4],
                                     (expected, "green" if expected else ""), content)
                    self.press("b")

    def test_stop_releases_the_system(self):
        self.host.stop()
        self.system.close.assert_called_once_with()


class ViewTests(unittest.TestCase):
    def test_every_section_is_drawable_before_any_data_arrives(self):
        for language in overlay.LABELS:
            for section in range(len(overlay.SECTIONS)):
                with self.subTest(language=language, section=section):
                    view = overlay.build_view(overlay.LABELS[language], section, 9, {})
                    self.assertEqual(view.selected, len(view.tiles) - 1)
                    self.assertTrue(all(tile.label and tile.icon in gamescope_icons.ICONS
                                        for tile in view.tiles))
                    self.assertTrue(all(tile.disabled_reason in (
                        "", *overlay.LABELS[language]) for tile in view.tiles))

    def test_languages_have_the_same_labels(self):
        self.assertEqual(set(overlay.LABELS["it"]), set(overlay.LABELS["en"]))

    def test_every_icon_exists(self):
        for name in ("gamescope_view.py", "gamescope_panel.py", "gamescope_osd.py"):
            with open(os.path.join(os.path.dirname(overlay.__file__), name),
                      encoding="utf-8") as file:
                used = set(re.findall(r'"([a-z]+(?:_[a-z]+)+)"', file.read()))
            self.assertFalse({item for item in used if item.startswith((
                "volume_o", "select_w", "web_", "mic_", "skip_", "play_a", "queue_", "library_", "memory_",
                "developer_", "grid_", "blur_", "auto_", "photo_", "picture_i", "desktop_",
                "open_in", "wifi_o", "signal_", "network_wifi", "settings_e"))} - set(gamescope_icons.ICONS), name)

    def test_connection_is_described_in_words(self):
        labels, section = overlay.LABELS["it"], overlay.SECTIONS.index("internet")

        def seen(**values):
            view = overlay.build_view(labels, section, 0, {
                "network": {**CABLE, **values}, "networks": NETWORKS})
            return view.title, view.detail, view.icon
        self.assertEqual(seen(), ("Connesso via cavo", "Ethernet · 1 Gb/s · DNS Google", "lan"))
        self.assertEqual(seen(kind="wifi", dns="auto"),
                         ("Connesso in Wi-Fi", "Casa · 90% · DNS Automatico", "wifi"))
        self.assertIn("non raggiungibile", seen(internet="limited")[1])
        nothing = {"kind": "", "internet": "none", "uuid": "", "dns": ""}
        for wifi, hint in ((True, "scegli una rete"), (False, "accendi"), (None, "cavo di rete")):
            title, detail, icon = seen(**nothing, wifi=wifi)
            self.assertEqual((title, icon), ("Non connesso", "wifi_off"))
            self.assertIn(hint, detail)
        self.assertEqual(seen(available=False)[0], "Rete non gestibile da qui")

    def test_bluetooth_tiles_say_why_they_are_disabled(self):
        def tiles(**values):
            view = overlay.build_view(overlay.LABELS["it"], overlay.SECTIONS.index("internet"), 0,
                                      {"bluetooth": {**BLUETOOTH, **values}})
            return [(tile.value, tile.enabled, tile.disabled_reason) for tile in view.tiles[-2:]]
        self.assertEqual([row[:2] for row in tiles()], [("1 connesso", True), ("Sì", True)])
        self.assertEqual(tiles(on=False, devices=[])[0], ("--", False, "bt_disabled"))
        self.assertEqual(tiles(devices=[], can_scan=False)[0], ("Nessuno", False, "bt_no_tool"))
        self.assertEqual([row[1:] for row in tiles(available=False, on=False, devices=[])],
                         [(False, "bt_missing")] * 2)

    def test_missing_sensors_are_skipped(self):
        metrics = fake_system().performance()
        self.assertEqual(
            [(item.name, item.value, item.detail) for item in
             view_module._performance_meters(metrics)],
            [("CPU", "12%", "40 °C"), ("GPU", "50%", ""), ("RAM", "25%", "8.0 / 32 GB")])
        self.assertEqual([row[1:3] for row in osd.rows(metrics)],
                         [("GPU", "50%"), ("CPU", "12%  40°"), ("RAM", "8.0 GB")])

    def test_scaling_section_says_whether_the_filter_matters(self):
        labels = overlay.LABELS["it"]
        section = overlay.SECTIONS.index("scaling")
        data = {"game": GAME, "screen_size": (1920, 1080), "game_size": (1280, 720)}
        view = overlay.build_view(labels, section, 0, data)
        self.assertEqual(view.tabs[section][1], "Scaling")
        self.assertEqual(view.title, "1280×720 → 1920×1080")
        self.assertIn("in uso", view.detail)
        data["game_size"] = (1920, 1080)
        view = overlay.build_view(labels, section, 0, data)
        self.assertEqual(view.title, "1920×1080")
        self.assertIn("abbassa", view.detail)

    def test_play_time_is_readable(self):
        labels = overlay.LABELS["it"]
        with patch.object(view_module.time, "time", return_value=10_000):
            self.assertEqual(view_module._duration(labels, 10_000 - 125), "In gioco da 2 min")
            self.assertEqual(view_module._duration(labels, 10_000 - 4000), "In gioco da 1 h 6 min")


class SpringTests(unittest.TestCase):
    def test_spring_reaches_a_target_changed_midway(self):
        spring = canvas.Spring(0)
        spring.target = 1
        spring.step(0.05)
        self.assertTrue(0 < spring.value < 1)
        spring.target = -1
        for _ in range(120):
            spring.step(1 / 60)
        self.assertTrue(spring.settled())
        self.assertEqual(spring.value, -1)

    def test_a_late_frame_does_not_make_the_spring_explode(self):
        spring = canvas.Spring(0, 520, 34)
        spring.target = 1
        spring.step(0.5)
        self.assertAlmostEqual(spring.value, 1, delta=0.1)


class OverlayWindowTests(unittest.TestCase):
    def setUp(self):
        self.window = panel.OverlayWindow.__new__(panel.OverlayWindow)
        self.window.scale = 1
        self.window.window = MagicMock()
        self.window.window.get_size.return_value = (1920, 1080)
        self.window._reset_motion()
        self.frame = 0

    def view(self, section=0, selected=0, **changes):
        labels = overlay.LABELS["it"]
        return overlay.build_view(labels, section, selected, {"game": GAME})._replace(**changes)

    def run_frames(self, limit=240):
        """Fa avanzare il frame clock finche' l'animazione si ferma da sola."""
        clock = MagicMock()
        for count in range(limit):
            self.frame += 1
            clock.get_frame_time.return_value = self.frame * 16667
            if not self.window._tick(None, clock):
                return count + 1
        return None

    def opacity(self):
        return self.window.window.set_opacity.call_args.args[0]

    def test_opening_starts_transparent_and_stops_redrawing_when_settled(self):
        self.window.update(True, self.view())
        self.assertEqual(self.opacity(), 0)
        self.window.window.show.assert_called_once_with()
        self.assertIsNotNone(self.run_frames())
        self.assertEqual(self.opacity(), 1)
        self.assertEqual(self.window._tick_id, 0)

    def test_closing_uses_opacity_because_gamescope_keeps_hidden_overlays(self):
        self.window.update(True, self.view())
        self.run_frames()
        self.window.update(False, self.view())
        frames = self.run_frames()
        self.assertLess(frames, 40)
        self.assertEqual(self.opacity(), 0)
        self.window.window.hide.assert_not_called()

    def test_reopening_while_closing_continues_from_the_current_position(self):
        self.window.update(True, self.view())
        self.run_frames()
        self.window.update(False, self.view())
        self.run_frames(4)
        halfway = self.window.open.value
        self.assertTrue(0 < halfway < 1)
        self.window.update(True, self.view())
        self.assertEqual(self.window.open.value, halfway)
        self.run_frames()
        self.assertEqual(self.opacity(), 1)

    def test_sections_slide_in_the_direction_of_the_button(self):
        self.window.update(True, self.view(0))
        for section, direction in ((1, 1), (0, -1), (len(overlay.SECTIONS) - 1, -1), (0, 1)):
            self.window.update(True, self.view(section))
            self.assertEqual(self.window.direction, direction, section)

    def test_reduced_motion_jumps_to_the_final_state(self):
        self.window.update(True, self.view(2, 1), True)
        self.assertEqual(self.opacity(), 1)
        self.assertEqual((self.window.tab.value, self.window.select.value), (2, 1))
        self.window.window.add_tick_callback.assert_not_called()

    def test_equalizer_keeps_moving_only_while_music_plays(self):
        self.window.update(True, self.view(2, playing=True))
        self.assertIsNone(self.run_frames())
        height = self.window.window.queue_draw_area.call_args.args[3]
        self.assertLess(height, 120)    # a riposo si ridisegna solo la fascia del brano
        self.window.update(True, self.view(2, playing=False))
        self.assertIsNotNone(self.run_frames())


    def test_small_window_scrolls_only_as_much_as_needed(self):
        rows = tuple(view_module.Row(str(index), f"device:{index}") for index in range(20))
        shown = panel.POPUP_MAX - panel.POPUP_TOP - panel.POPUP_END
        for selected in (0, 5, 19, 12, 0):
            popup = view_module.Popup("T", "tune", rows, selected, 0)
            self.window.update(True, self.view(1, 0, popup=popup))
            top = selected * panel.ROW - self.window.scroll.target
            self.assertTrue(0 <= top <= shown - panel.ROW, selected)
        self.run_frames()
        self.window.update(True, self.view(1))
        self.assertIsNotNone(self.run_frames())
        self.assertEqual(self.window.pop.value, 0)


@unittest.skipUnless(cairo and gi, "PyGObject non installato")
class DrawingTests(unittest.TestCase):
    """Disegna davvero ogni sezione su un'immagine in memoria."""

    def test_every_section_and_window_can_be_drawn(self):
        window = panel.OverlayWindow.__new__(panel.OverlayWindow)
        window.canvas, window.scale, window.window = canvas.Canvas(), 1, MagicMock()
        window.window.get_size.return_value = (1920, 1080)
        window.on_drawn = MagicMock()
        window._reset_motion()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
        widget = MagicMock()
        widget.get_allocated_width.return_value = 1920
        widget.get_allocated_height.return_value = 1080
        media = player("Spotify", "spotify.desktop", True)
        data = {"game": GAME, "devices": DEVICES, "volume": (45, False), "battery": 80,
                "media": media, "players": [media], "player_apps": APPS, "favourite": APPS[1],
                "network": CABLE, "networks": NETWORKS, "mods": MODS,
                "read_at": 0.0, "metrics": fake_system().performance(), "power": "balanced"}
        drawn = set()
        for values in ({}, data):
            for section in range(len(overlay.SECTIONS)):
                for popup in ("", *view_module.POPUPS):
                    view = overlay.build_view(overlay.LABELS["it"], section, 0, values,
                                              popup=popup)
                    window.update(True, view, True, "aurora")
                    self.assertTrue(window._draw(widget, cairo.Context(surface)))
                    drawn.add(bytes(surface.get_data()))
        self.assertEqual(window.on_drawn.call_count, 2 * len(overlay.SECTIONS) * (1 + len(view_module.POPUPS)))
        self.assertGreater(len(drawn), 25)

    def test_pointer_is_drawn_where_gamescope_puts_the_window(self):
        window = panel.OverlayWindow.__new__(panel.OverlayWindow)
        window.canvas, window.scale, window.window = canvas.Canvas(), 1, MagicMock()
        window.window.get_size.return_value = (1920, 1080)
        window.on_drawn = MagicMock()
        window._reset_motion()
        widget = MagicMock()
        widget.get_allocated_width.return_value = 1920
        widget.get_allocated_height.return_value = 1080

        def point(x, y):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
            window._draw(widget, cairo.Context(surface))
            start = y * surface.get_stride() + x * 4
            return bytes(surface.get_data()[start:start + 4])
        # 1280x960 diventa 1440x1080, con 240 punti neri per lato.
        self.assertEqual(panel.on_screen((640, 480, 1280, 960, False), 1920, 1080), (960, 540))
        self.assertEqual(panel.on_screen((0, 0, 1280, 960, False), 1920, 1080), (240, 0))
        window.move_pointer((640, 480, 1280, 960, False))
        self.assertEqual(window.window.set_opacity.call_args.args, (1.0,))
        self.assertEqual(point(966, 556), b"\xff" * 4)
        window.update(True, view_module.View(), True)       # il pannello prende il suo posto
        self.assertNotEqual(point(966, 556), b"\xff" * 4)
        window.update(False, view_module.View(), True)
        window.move_pointer(None)
        self.assertEqual(window.window.set_opacity.call_args.args, (0.0,))
        self.assertEqual(point(966, 556), b"\0" * 4)

    def test_password_keyboard_can_be_drawn(self):
        window = panel.OverlayWindow.__new__(panel.OverlayWindow)
        window.canvas, window.scale, window.window = canvas.Canvas(), 1, MagicMock()
        window.window.get_size.return_value = (1920, 1080)
        window.on_drawn = MagicMock()
        window._reset_motion()
        widget = MagicMock()
        widget.get_allocated_width.return_value = 1920
        widget.get_allocated_height.return_value = 1080
        drawn = set()
        keyboard = Keyboard("Casa", "p" * 63)
        for item in (keyboard, keyboard.press(), keyboard.turn("shift"), keyboard._replace(shown=True),
                     keyboard._replace(row=4)):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
            window.update(True, overlay.build_view(
                overlay.LABELS["it"], overlay.SECTIONS.index("internet"), 0, {},
                popup="wifi_networks", keyboard=item), True, "aurora")
            window._draw(widget, cairo.Context(surface))
            drawn.add(bytes(surface.get_data()))
        self.assertEqual(len(drawn), 4)     # piena, un altro carattere non cambia nulla

    def test_message_appears_above_the_game_and_leaves_by_itself(self):
        window = panel.OverlayWindow.__new__(panel.OverlayWindow)
        window.canvas, window.scale, window.window = canvas.Canvas(), 1, MagicMock()
        window.window.get_size.return_value = (1920, 1080)
        window.on_drawn = MagicMock()
        window._reset_motion()
        widget = MagicMock()
        widget.get_allocated_width.return_value = 1920
        widget.get_allocated_height.return_value = 1080

        def drawn():
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
            window._draw(widget, cairo.Context(surface))
            return any(bytes(surface.get_data()))
        toast = view_module.Toast("language", "Luca", "Testo lungo " * 40, keys=(("Y", "Rispondi"),
                                                                            ("GUIDE", "Apri")))
        with patch("gi.repository.GLib.timeout_add"):
            window.show_toast(toast, "aurora", reduced=True)
            self.assertTrue(drawn())
            window._expire_toast()          # non e' ancora il momento
            self.assertEqual(window.drop.target, 1)
            window.toast_until = 0
            window._expire_toast()
            self.assertFalse(drawn())
            window.on_drawn.assert_not_called()     # il pannello non risulta aperto
            window.update(True, view_module.View(), True)
            window.show_toast(toast, "aurora", reduced=True)
            self.assertEqual(window.drop.target, 0)

    def test_counter_can_be_drawn_with_and_without_data(self):
        for level, size in osd.SIZES.items():
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *size)
            target = canvas.Canvas()
            target.context = cairo.Context(surface)
            osd.draw_osd(target, osd.Sample(level, "top-left"))
            empty = bytes(surface.get_data())
            osd.draw_osd(target, osd.Sample(
                level, "top-left", 60.0, 16.6, (16.0, 17.0, 40.0),
                osd.rows(fake_system().performance())))
            self.assertNotEqual(bytes(surface.get_data()), empty)


class FrameTimesTests(unittest.TestCase):
    def test_fps_are_the_average_of_the_received_frames(self):
        frames = osd.FrameTimes.__new__(osd.FrameTimes)
        frames.history = collections.deque(maxlen=osd.HISTORY)
        frames.drawn = collections.Counter()
        frames._latest, frames._latest_at = (None, None), 0.0

        def message(milliseconds, version=1):
            return osd.FrameTimes.HEADER.pack(
                version, 9, int(milliseconds * 1e6), 2560, 1440) + b"resto"
        frames._messages = lambda: [message(10), message(30), message(5, version=2),
                                    message(0), message(3000), b"corto"]     # 3 s: una pausa
        fps, average = frames.read()
        self.assertAlmostEqual(fps, 50)
        self.assertAlmostEqual(average, 20)
        self.assertEqual(list(frames.history), [10, 30])
        self.assertEqual(frames.drawn, {9: 4})      # contano anche quelli lenti
        self.assertEqual(frames.output, (2560, 1440))
        frames._messages = list
        self.assertEqual(frames.read(), (fps, average))     # due letture ravvicinate
        frames._latest_at -= osd.STALE_SECONDS
        self.assertEqual(frames.read(), (None, None))


class WorkerTests(unittest.TestCase):
    def test_a_failing_operation_does_not_stop_the_worker(self):
        done = MagicMock()
        worker = overlay._Worker(MagicMock(), lambda: None)
        worker.start()
        with self.assertLogs(level="ERROR"):
            worker.submit(lambda: 1 / 0)
            worker.submit(done)
            worker.stop()
        done.assert_called_once_with()
        self.assertFalse(worker.thread.is_alive())


class OverlaySelectionTests(unittest.TestCase):
    def test_window_is_used_only_inside_a_session_without_the_old_renderer(self):
        for session, layer, expected in (("1", "0", True), ("1", "1", False), ("", "", False)):
            with self.subTest(session=session, layer=layer), patch.dict(os.environ, {
                    "FEYORA_GAMESCOPE_SESSION": session, "FEYORA_GAMESCOPE_HUD_LAYER": layer}):
                self.assertEqual(gamescope_hud.uses_overlay_window(), expected)


if __name__ == "__main__":
    unittest.main()
