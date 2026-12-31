"""Temi e accenti: stessi colori ovunque, leggibili in ogni combinazione, nessuno perso."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
import themes

STATIC = Path(__file__).resolve().parents[1] / "static"


def text(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def rules() -> list:
    """Le regole di themes.css: (selettore, {token: valore})."""
    css = re.sub(r"/\*.*?\*/", "", text("themes.css"), flags=re.S)
    return [(selector, dict(re.findall(r"(--[\w-]+):\s*([^;]+);", body)))
            for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


def palette(theme: str, accent: str):
    """I colori come li risolve il browser: vince la regola piu' precisa, poi l'ultima."""
    chosen, here = {}, {"theme": theme, "accent": accent}
    for index, (selector, tokens) in enumerate(rules()):
        wanted = re.findall(r'data-(\w+)="(\w+)"', selector)
        if all(here[kind] == value for kind, value in wanted):
            for token, value in tokens.items():
                chosen[token] = max(chosen.get(token, ((-1, 0), "")),
                                    ((len(wanted), index), value))

    def color(name: str) -> tuple:
        value = chosen[name][1]
        linked = re.fullmatch(r"var\((--[\w-]+)\)", value)
        return color(linked[1]) if linked else tuple(int(part) for part in value.split())
    return color


def contrast(first: tuple, second: tuple) -> float:
    def light(color):
        parts = [part / 12.92 if part <= .03928 else ((part + .055) / 1.055) ** 2.4
                 for part in (value / 255 for value in color)]
        return sum(weight * part for weight, part in zip((.2126, .7152, .0722), parts))
    high, low = sorted((light(first), light(second)), reverse=True)
    return (high + .05) / (low + .05)


class ColorTests(unittest.TestCase):
    def test_overlay_and_phone_use_the_colors_of_the_launcher(self):
        for accent, colors in themes.ACCENTS.items():
            color = palette("aurora", accent)
            shown = tuple("#%02x%02x%02x" % color(f"--c-{name}")
                          for name in ("primary", "secondary", "on-primary"))
            self.assertEqual(shown, colors, accent)

    def test_every_combination_can_be_read(self):
        surfaces = [f"surface{level}" for level in ("", "-container", "-container-high",
                                                    "-container-highest")]
        pairs = [("primary", surface, 4.5) for surface in surfaces]
        pairs += [("focus", surface, 3) for surface in surfaces]
        pairs += [("on-surface-variant", surface, 4.5) for surface in surfaces[:3]]
        pairs += [("on-primary", "primary", 4.5),
                  ("on-primary-container", "primary-container", 4.5),
                  ("on-secondary-container", "secondary-container", 4.5)]
        for theme in themes.THEMES:
            for accent in themes.ACCENTS:
                color = palette(theme, accent)
                for front, back, least in pairs:
                    with self.subTest(theme=theme, accent=accent, front=front, back=back):
                        found = contrast(color(f"--c-{front}"), color(f"--c-{back}"))
                        self.assertGreaterEqual(found, least)

    def test_the_page_offers_the_same_choices_with_a_name(self):
        app, words = text("app.js"), text("i18n.js")
        for kind, known in (("theme", themes.THEMES), ("accent", themes.ACCENTS)):
            listed = re.search(rf"const {kind.upper()}S = (.*);", app)[1]
            entries = re.findall(r"\['(\w+)'(, '[^']+')?\]", listed)
            self.assertEqual([entry for entry, _ in entries], list(known))
            for entry, fixed in entries:
                if not fixed:
                    self.assertEqual(words.count(f'"{kind}.{entry}":'), 12, entry)


class StyleTests(unittest.TestCase):
    def test_one_ring_shows_where_you_are(self):
        # Le altre due riguardano la tastiera, che sta fuori da #app, e l'immagine da inquadrare.
        rings = {path.name: path.read_text(encoding="utf-8").count("outline: var(--focus-width)")
                 for path in STATIC.glob("*.css")}
        self.assertEqual({name: count for name, count in rings.items() if count},
                         {"feyora-theme.css": 1, "keyboard.css": 1, "artwork.css": 1})

    def test_the_buttons_are_written_in_one_place(self):
        page = text("index.html")
        self.assertEqual(page.count('id="pad-hints"'), 1)
        self.assertEqual(text("app.js").count("$('pad-hints').innerHTML"), 1)
        self.assertNotIn("owned-page-hint", page)

    def test_the_trial_home_touches_no_other_theme(self):
        css = re.sub(r"/\*.*?\*/", "", text("beta.css"), flags=re.S)
        depth, start, selectors = 0, 0, []
        for index, char in enumerate(css):
            if char == "{":
                if depth == 0:
                    selectors.append(css[start:index].strip())
                depth += 1
            elif char == "}":
                depth -= 1
                start = index + 1
        self.assertEqual(depth, 0)
        self.assertTrue(selectors)
        for selector in selectors:
            self.assertTrue('[data-theme="beta"]' in selector or selector.startswith("@"), selector)


class MigrationTests(unittest.TestCase):
    def test_removed_themes_become_a_theme_and_a_color(self):
        for before, after in (("nexus", ("aurora", "feyora")), ("xbox", ("aurora", "green")),
                              ("ps5", ("aurora", "blue")), ("obsidian", ("black", "blue")),
                              ("white", ("white", "blue")), ("aurora", ("aurora", "feyora")),
                              ("mai-esistito", ("aurora", "feyora")), (None, ("aurora", "feyora")),
                              ([], ("aurora", "feyora"))):
            settings = {"theme": before}
            self.assertTrue(themes.migrate(settings))
            self.assertEqual((settings["theme"], settings["accent"]), after, before)
            self.assertFalse(themes.migrate(settings))

    def test_a_choice_made_today_is_left_alone(self):
        settings = {"theme": "white", "accent": "feyora"}
        self.assertFalse(themes.migrate(settings))
        self.assertEqual(settings, {"theme": "white", "accent": "feyora"})

    def test_an_unknown_color_falls_back(self):
        for accent in ("", None, "rosa", 3, []):
            self.assertEqual(themes.colors(accent), themes.ACCENTS["feyora"])
        self.assertEqual(themes.rgba("#ff0080"), (1, 0, 128 / 255, 1))

    def test_an_old_profile_is_moved_once_and_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "launcher_data.json")
            with open(path, "w", encoding="utf-8") as file:
                json.dump({"settings": {"theme": "xbox", "nick": "Prova"}, "favorites": ["a"]}, file)
            with patch.object(server, "DATA_FILE", path):
                server.load_data()
                with open(path, encoding="utf-8") as file:
                    saved = json.load(file)
        settings = saved["settings"]
        self.assertEqual((settings["theme"], settings["accent"]), ("aurora", "green"))
        self.assertEqual((settings["nick"], saved["favorites"]), ("Prova", ["a"]))


if __name__ == "__main__":
    unittest.main()
