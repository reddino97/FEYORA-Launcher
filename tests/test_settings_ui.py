import re
import unittest
from pathlib import Path

import proton_tools
import server

STATIC = Path(__file__).resolve().parents[1] / "static"


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.words = (STATIC / "i18n.js").read_text(encoding="utf-8")

    def test_a_new_profile_starts_with_the_feyora_look(self):
        settings = server._settings_with_defaults({})
        self.assertEqual((settings["theme"], settings["tile_layout"], settings["music_track"]),
                         ("aurora", "portrait", "home-ambience"))

    def test_saved_choices_win_over_the_defaults(self):
        saved = {"theme": "black", "tile_layout": "landscape", "music_track": "whales"}
        settings = server._settings_with_defaults({"settings": dict(saved)})
        self.assertEqual({key: settings[key] for key in saved}, saved)

    def test_every_settings_text_is_translated(self):
        # Una chiave mancante finirebbe a schermo cosi' com'e' ("set.diag").
        keys = set(re.findall(r"'((?:set|owned|glyph|proton|hint|menu|store|cover|toast|dl)\.[a-z_0-9.]*[a-z0-9])'", self.app))
        self.assertGreater(len(keys), 80)
        # Queste si compongono: una per famiglia di Proton e una per motivo di errore.
        keys |= {f"proton.{source}_d" for source in proton_tools.SOURCES}
        statuses = re.search(r"const DOWNLOAD_ICONS = \{(.*?)\}", self.app).group(1)
        keys |= {f"dl.{status}" for status in re.findall(r"(\w+):", statuses)}
        reasons = re.search(r"const INSTALL_ERRORS = \[(.*?)\]", self.app).group(1)
        keys |= {f"dl.err.{reason}" for reason in re.findall(r"'(\w+)'", reasons)}
        sorts = re.search(r"const OWNED_SORTS = \[(.*?)\]", self.app).group(1)
        keys |= {f"owned.sort_{sort}" for sort in re.findall(r"'(\w+)'", sorts)}
        reasons = re.search(r"const PROTON_ERRORS = \[(.*?)\]", self.app).group(1)
        keys |= {f"proton.err.{reason}" for reason in re.findall(r"'(\w+)'", reasons)}
        self.assertEqual([key for key in sorted(keys) if self.words.count(f'"{key}":') != 12], [])

    def test_controller_buttons_are_icons_and_not_characters(self):
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        for name, text in (("app", self.app), ("page", page), ("words", self.words)):
            self.assertEqual(re.findall("[ⒶⒷⓍⓎ✕○□△]", text), [], name)
        self.assertLess(page.index("pad-icons.js"), page.index("i18n.js"))
        # Fra parentesi ci sono solo tasti che pad-icons.js sa disegnare.
        used = set(re.findall(r"\[([A-Z0-9]{1,2}|MENU|VIEW)\]", self.words)) | set(
            re.findall(r'data-pad="(\w+)"', page)) | {
            pad for pads in re.findall(r"\['([A-Z ]+)', '\w+\.", self.app) for pad in pads.split()}
        self.assertLessEqual({"A", "B", "X", "Y", "LB", "RB", "MENU", "VIEW"}, used)
        self.assertLessEqual(used, {"A", "B", "X", "Y", "LB", "RB", "LT", "RT", "MENU", "VIEW"})


if __name__ == "__main__":
    unittest.main()
