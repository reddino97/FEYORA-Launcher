import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("solo Linux")

import discord_social
import gamescope_discord as module
from fake_gamescope import FakeGamescope
from gamescope_hud import (ABS_HAT0Y, ABS_X, BTN_NORTH, BTN_SOUTH, BTN_WEST, EV_ABS, EV_KEY, BTN_EAST)
from gamescope_windows import Windows

GAME, DISCORD, SPLASH = 1, 2, 3


class DiscordWindowTests(unittest.TestCase):
    def setUp(self):
        self.screen = FakeGamescope()
        self.screen.open(GAME, 50, kind="gioco")
        self.windows = Windows(self.screen)
        self.windows.follow()
        self.window = module.DiscordWindow(self.screen, self.windows)
        self.place, self.launched = None, []
        for name, function in (("place", lambda: self.place),
                               ("open_here", lambda address: self.launched.append(address) or True)):
            replaced = patch.object(module.discord_presence, name, side_effect=function)
            replaced.start()
            self.addCleanup(replaced.stop)

    def opened(self):
        self.place = "here"
        self.screen.open(DISCORD, 60, kind="discord\0discord\0", size=(1280, 720))

    def test_opens_then_shows_the_same_window(self):
        self.window.show()
        self.assertEqual(self.launched, [""])
        self.opened()
        self.assertTrue(self.window.in_front())
        self.windows.show(GAME)
        self.assertFalse(self.window.in_front())
        self.window.show()
        self.assertTrue(self.window.in_front())
        self.assertEqual(self.launched, [""])       # non serve riavviarlo

    def test_older_than_the_game_it_comes_in_front(self):
        self.opened()
        self.screen.open(GAME, 50, kind="gioco")
        self.windows.follow()
        self.window.show()
        self.assertTrue(self.window.in_front())

    def test_minimised_by_itself_it_is_asked_to_show(self):
        self.opened()
        self.windows.show(GAME)
        self.screen.windows[DISCORD]["mapped"] = False      # chiuso nell'area di notifica
        self.window.show(launch=False)
        self.assertEqual(self.launched, [])
        self.window.show()
        self.assertEqual(self.launched, [module.discord_presence.HOME])
        self.opened()
        self.assertTrue(self.window.in_front())

    def test_on_the_desktop_it_is_left_alone(self):
        self.place = "desktop"
        with self.assertRaisesRegex(module.OverlayError, "discord_desktop"):
            self.window.show()

    def test_small_loading_window_is_not_the_main_one(self):
        self.screen.open(SPLASH, 60, kind="discord\0", size=(300, 350))
        self.assertTrue(self.window.in_front())
        self.place = "here"
        self.window.show()
        self.assertEqual(self.launched, [module.discord_presence.HOME])


class PadMouseTests(unittest.TestCase):
    def setUp(self):
        self.x11 = MagicMock(**{
            "center_pointer.return_value": 1080, "front.return_value": 7,
            "size.return_value": (1280, 720), "pointer.return_value": (30, 40)})
        self.mouse = module.PadMouse(self.x11, start=False)
        self.pad, self.copy = (MagicMock(axis_ranges={
            code: (-32768, 32767) for code in (0, 1, 3, 4)}) for _ in range(2))

    def press(self, code, value=1, pad=None):
        self.mouse.event(pad or self.pad, EV_KEY, code, value)

    def test_does_nothing_until_active(self):
        self.press(BTN_SOUTH)
        self.x11.fake_button.assert_not_called()

    def test_buttons_click_and_press_keys(self):
        self.mouse.set_active(True)
        self.press(BTN_SOUTH)
        self.press(BTN_SOUTH, pad=self.copy)    # il pad virtuale di Steam ripete il tasto
        self.press(BTN_SOUTH, 0, self.copy)
        self.press(BTN_SOUTH, 0)
        self.press(BTN_WEST)
        self.assertEqual([call.args for call in self.x11.fake_button.call_args_list],
                         [(1, True), (1, False), (3, True)])
        self.press(BTN_NORTH)
        self.press(BTN_EAST)
        self.mouse.event(self.pad, EV_ABS, ABS_HAT0Y, -1)
        self.assertEqual([call.args for call in self.x11.fake_key.call_args_list],
                         [(0xFF0D,), (0xFF1B,), (0xFF52,)])
        self.mouse.set_active(False)            # il tasto destro era ancora premuto
        self.assertEqual(self.x11.fake_button.call_args.args, (3, False))

    def test_stick_moves_the_pointer_once_even_with_two_pads(self):
        self.mouse.set_active(True)
        self.mouse.event(self.pad, EV_ABS, ABS_X, 2000)
        self.mouse.advance(0.1)
        self.x11.move_pointer.assert_not_called()       # zona morta
        for pad in (self.pad, self.copy):
            self.mouse.event(pad, EV_ABS, ABS_X, 32767)
        self.mouse.advance(0.1)
        self.x11.move_pointer.assert_called_once_with(150, 0)

    def test_says_where_to_draw_the_pointer_inside_the_front_window(self):
        places = []
        self.mouse.on_move = places.append
        self.mouse.set_active(True)
        self.press(BTN_SOUTH)
        self.press(BTN_SOUTH, 0)
        self.x11.pointer.assert_called_with(7)
        self.mouse.set_active(False)
        self.assertEqual(places, [(30, 40, 1280, 720, False), (30, 40, 1280, 720, True),
                                  (30, 40, 1280, 720, False), None])

    def test_right_stick_scrolls_and_triggers_do_not(self):
        self.mouse.set_active(True)
        self.pad.axis_ranges[5] = (0, 1023)
        self.mouse.event(self.pad, EV_ABS, 5, 1023)     # grilletto
        self.mouse.advance(0.1)
        self.x11.fake_button.assert_not_called()
        self.mouse.event(self.pad, EV_ABS, 4, -32768)
        self.mouse.advance(0.07)
        self.assertEqual([call.args for call in self.x11.fake_button.call_args_list],
                         [(4, True), (4, False)])


class SavedLoginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = {"status": "not_started", "connected": False, "error": ""}
        self.bridge = MagicMock(**{"FeyoraDiscordStart.return_value": 1})
        for name, value in (("_BRIDGE", self.bridge), ("_STARTED", False), ("_RESUMED_AT", 0.0),
                            ("_read_json", lambda _function: dict(self.state))):
            replaced = patch.object(discord_social, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)
        replaced = patch.object(discord_social.paths, "DATA_DIR", folder.name)
        replaced.start()
        self.addCleanup(replaced.stop)

    def test_login_is_private_and_removed_when_refused(self):
        discord_social._save_token(b"prova")
        path = discord_social._token_file()
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(discord_social._saved_token(), "prova")
        discord_social._save_token(b"")
        self.assertFalse(path.exists())
        self.assertEqual(discord_social._saved_token(), "")

    def test_saved_login_is_resumed_and_retried_with_calm(self):
        discord_social.friends()
        self.bridge.FeyoraDiscordStart.assert_not_called()      # senza accesso non parte nulla
        discord_social._save_token(b"prova")
        resume = self.bridge.FeyoraDiscordResume
        with patch.object(discord_social.time, "monotonic", return_value=100.0) as clock:
            discord_social.friends()
            resume.assert_called_once_with(discord_social.APPLICATION_ID, b"prova")
            for status, seconds, expected in (("Ready", 200, 1), ("Disconnected", 110, 1),
                                              ("Disconnected", 131, 2), ("resuming", 300, 2)):
                self.state["status"], clock.return_value = status, float(seconds)
                discord_social.friends()
                self.assertEqual(resume.call_count, expected, status)

    def test_signing_out_forgets_the_login(self):
        discord_social._save_token(b"prova")
        discord_social.friends()
        discord_social.sign_out()
        self.bridge.FeyoraDiscordSignOut.assert_called_once_with(discord_social.APPLICATION_ID)
        self.assertEqual(discord_social._saved_token(), "")


if __name__ == "__main__":
    unittest.main()
