"""Google Immagini: indirizzi ammessi e messaggi della pagina. Nessuna rete e nessuna finestra."""
import json
import unittest
import urllib.parse
from unittest.mock import patch

from fastapi import HTTPException

import image_search
import main
import server


class AddressTests(unittest.TestCase):
    def test_each_kind_asks_for_its_own_shape(self):
        for kind, only in (("cover", "t"), ("wide", "w"), ("background", "w")):
            url = image_search.search_url("Tom & Jerry #1", kind, "de")
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            self.assertTrue(image_search.allowed(url))
            self.assertEqual((query["imgar"], query["hl"], query["udm"]), ([only], ["de"], ["2"]))
            self.assertTrue(query["q"][0].startswith("Tom & Jerry #1 game "))

    def test_only_the_search_and_its_cookie_request_can_open(self):
        for url in ("https://www.google.it/search?q=a", "https://www.google.co.uk/",
                    "https://consent.google.com/ml", "https://www.google.com.br/"):
            self.assertTrue(image_search.allowed(url), url)
        for url in ("http://www.google.com/", "https://google.evil.com/", "https://www.google.evil.com/",
                    "https://www.google.com.evil.it/", "https://accounts.google.com/", "https://evil.it/",
                    "https://www.google.com@evil.it/", "file:///etc/passwd", "", None):
            self.assertFalse(image_search.allowed(url), url)


class MessageTests(unittest.TestCase):
    def picked(self, kind="background", **changes):
        data = {"event": "picked", "url": "https://cdn-3.img.nintendo.com/a.jpg", "width": 1920,
                "height": 1080, **changes}
        return image_search.read_event(json.dumps(data), kind)

    def test_a_choice_has_its_site_and_definition(self):
        found = self.picked()
        self.assertEqual((found["source"], found["sharp"]), ("Google · nintendo.com", True))
        self.assertFalse(self.picked(width=900, height=500)["sharp"])
        self.assertEqual(self.picked(url="https://www.sito.co.uk/a.jpg")["source"], "Google · sito.co.uk")

    def test_anything_else_is_ignored(self):
        for changes in ({"url": "data:image/png;base64,AA"}, {"url": "file:///a.png"}, {"url": "https://"},
                        {"url": "https://a.it/" + "a" * 5000}, {"width": "x"}, {"event": "failed"}):
            self.assertIsNone(self.picked(**changes), changes)
        for text in ("", "[]", "null", "{}"):
            self.assertIsNone(image_search.read_event(text, "cover"))
        self.assertEqual(image_search.read_event('{"event": "missing", "x": 1}', "cover"), {"event": "missing"})


class CookieTests(unittest.TestCase):
    def test_cookies_can_only_be_refused(self):
        self.assertIn("button#W0wltc", image_search.SCRIPT)
        self.assertNotIn("L2AGLb", image_search.SCRIPT)      # "Accetta tutto"


class CommandTests(unittest.TestCase):
    def test_commands_reach_the_pane(self):
        class Pane:
            calls = []

            def __getattr__(self, name):
                return lambda *options: self.calls.append((name, *options))
        search = image_search.ImageSearch(None)
        search.pane = Pane()
        with patch.object(search, "_later", side_effect=lambda work: work()):
            self.assertTrue(search.command("open", "  Gioco   2 ", "wide", "it", 58))
            search.command("left")
            search.command("press")
            search.command("alert(1)")
            search.command("end")
            self.assertFalse(search.command("open", " ", "cover"))
            self.assertFalse(search.command("open", "Gioco", "altro"))
        self.assertEqual(Pane.calls, [("open", "Gioco 2", "wide", "it", 58), ("run", 'move("left")'),
                                      ("run", "press()"), ("end",)])

    def test_windows_uses_the_browser(self):
        api = main.NativeApi()
        api._window = object()
        with patch.object(main.sys, "platform", "win32"):
            self.assertFalse(api.google_images("open", "Gioco"))
        with patch.object(server, "_open_uri") as opened:
            server.open_google_images({"query": "Gioco", "kind": "cover", "lang": "it"})
            self.assertTrue(image_search.allowed(opened.call_args.args[0]))
            with self.assertRaises(HTTPException):
                server.open_google_images({"query": "Gioco", "kind": "x"})


if __name__ == "__main__":
    unittest.main()
