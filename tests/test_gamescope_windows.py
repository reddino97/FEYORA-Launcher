import sys
import unittest

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("overlay Gamescope solo su Linux")

from fake_gamescope import FakeGamescope
from gamescope_windows import Windows, is_text_cursor

LAUNCHER, GAME, BROWSER, DIALOG = 10, 20, 30, 40


class TextCursorTests(unittest.TestCase):
    def test_name_or_shape_of_the_text_cursor(self):
        self.assertTrue(is_text_cursor("xterm", []))
        self.assertFalse(is_text_cursor("left_ptr", [1] * 20))
        beam = [7] + [2] * 16 + [7]
        arrow = [*range(1, 13), 6, 5, 4, 3, 3, 2]
        self.assertEqual([is_text_cursor("", rows) for rows in (beam, arrow, [], [1] * 5)],
                         [True, False, False, False])


class WindowsTests(unittest.TestCase):
    def setUp(self):
        self.screen = FakeGamescope()
        self.screen.open(LAUNCHER, 1)
        self.windows = Windows(self.screen)
        self.windows.base = LAUNCHER
        self.windows.follow()
        for window in (GAME, BROWSER):
            self.screen.open(window, window)
            self.windows.follow()

    def recent(self):
        return [window for window, _pid in self.windows.known()]

    def test_any_window_comes_to_the_front_and_none_is_closed(self):
        for window in (LAUNCHER, GAME, BROWSER, GAME, LAUNCHER, BROWSER):
            self.assertTrue(self.windows.show(window))
            self.assertEqual(self.screen.front(), window)
            self.assertEqual(self.recent()[0], window)
            self.assertEqual(sorted(self.recent()), [LAUNCHER, GAME, BROWSER])
        self.assertTrue(all(item["mapped"] for item in self.screen.windows.values()))

    def test_closing_the_front_window_goes_back_to_the_previous_one(self):
        self.windows.show(GAME)
        self.windows.show(LAUNCHER)
        self.windows.show(BROWSER)
        self.screen.shut(BROWSER)       # Gamescope da solo sceglierebbe il gioco
        self.windows.follow()
        self.assertEqual(self.screen.front(), LAUNCHER)
        self.windows.show(GAME)
        self.screen.shut(GAME)
        self.windows.follow()
        self.assertEqual(self.screen.front(), LAUNCHER)

    def test_a_new_window_is_never_covered_by_an_old_one(self):
        self.windows.show(LAUNCHER)
        self.screen.shut(BROWSER)
        self.screen.open(50, 50)
        self.windows.follow()
        self.assertEqual((self.screen.front(), self.recent()[0]), (50, 50))

    def test_feyora_returns_when_everything_else_is_gone(self):
        self.screen.open(LAUNCHER, 1)   # piu' recente del gioco: va nascosta per vederlo
        self.windows.follow()
        self.windows.show(GAME)
        self.screen.shut(GAME)
        self.screen.shut(BROWSER)
        self.windows.recent = [GAME]    # l'overlay riavviato non ha ancora visto FEYORA
        self.windows.follow()
        self.assertEqual(self.screen.front(), LAUNCHER)

    def test_dialogs_follow_the_window_that_opened_them(self):
        self.windows.show(GAME)
        self.screen.open(DIALOG, GAME, parent=GAME)
        self.assertTrue(self.windows.show(LAUNCHER))
        self.assertEqual(self.screen.visible(), [LAUNCHER])
        self.assertTrue(self.windows.show(GAME))
        self.assertEqual(self.screen.front(), DIALOG)
        self.assertEqual(self.windows.owner(DIALOG), GAME)

    def test_own_transparency_is_given_back(self):
        self.screen.set_cardinal(Windows.OPACITY, 77, BROWSER)
        self.windows.show(GAME)
        self.windows.show(BROWSER)
        self.assertEqual(self.screen.cardinals(Windows.OPACITY, BROWSER), [77])
        self.windows.show(LAUNCHER)
        self.windows.restore()
        self.assertEqual(self.screen.cardinals(Windows.OPACITY, BROWSER), [77])
        self.assertEqual(self.screen.cardinals(Windows.OPACITY, GAME), [])

    def test_windows_left_transparent_by_an_interrupted_overlay_return(self):
        self.windows.show(LAUNCHER)
        self.assertEqual(self.screen.visible(), [LAUNCHER])
        self.screen.values.clear()
        Windows(self.screen)
        self.assertEqual(self.screen.values, {"GAMESCOPECTRL_BASELAYER_WINDOW": [0]})
        self.assertEqual(self.screen.visible(), [BROWSER, GAME, LAUNCHER])

    def test_window_minimised_by_its_program_can_reappear(self):
        self.windows.show(LAUNCHER)
        self.screen.windows[BROWSER]["mapped"] = False
        self.assertNotIn(BROWSER, self.recent())
        self.assertEqual(self.screen.cardinals(Windows.OPACITY, BROWSER), [])

    def test_missing_window_is_reported(self):
        self.assertFalse(self.windows.show(99))
        self.assertEqual(self.screen.front(), BROWSER)


if __name__ == "__main__":
    unittest.main()
