import sys
import unittest

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("overlay Gamescope solo su Linux")

from fake_gamescope import FakeGamescope
from gamescope_fullscreen import KIND, STATE, fits

FIXED = [48, 0, 0, 0, 0, 640, 360, 640, 360]


class Screen(FakeGamescope):
    atom = staticmethod(lambda name: name)

    def unmanaged(self, window):
        return self.windows[window].get("unmanaged", False)


class FullscreenTests(unittest.TestCase):
    def fits(self, size=(640, 360), **properties):
        screen = Screen()
        screen.open(1, 5, "Finestra", size=size, **properties)
        return fits(screen, 1)

    def test_programs_fill_the_screen_even_with_a_fixed_size(self):
        self.assertTrue(self.fits())
        self.assertTrue(self.fits(**{KIND: [f"{KIND}_DIALOG"], "WM_NORMAL_HINTS": FIXED,
                                     "WM_CLIENT_LEADER": [9]}))

    def test_a_game_keeps_the_resolution_it_was_given(self):
        self.assertFalse(self.fits(WM_NORMAL_HINTS=FIXED))
        self.assertTrue(self.fits(WM_NORMAL_HINTS=[16, 0, 0, 0, 0, 640, 360]))    # solo un minimo

    def test_everything_else_is_left_alone(self):
        for properties in ({KIND: [f"{KIND}_POPUP_MENU", f"{KIND}_NORMAL"]}, {"unmanaged": True},
                           {"STEAM_OVERLAY": [1]}, {"GAMESCOPE_EXTERNAL_OVERLAY": [1]},
                           {STATE: [f"{STATE}_FULLSCREEN"]}, {"size": (1920, 1080)}):
            self.assertFalse(self.fits(**properties), properties)


if __name__ == "__main__":
    unittest.main()
