"""Copertine e sfondi: quale immagine scegliere e quali proporre. Nessuna rete."""
import io
import tempfile
import unittest
from unittest.mock import patch

import requests
from PIL import Image

import artwork
import server
import sgdb


def item(url, width=0, height=0, score=0, **more):
    return {"url": url, "width": width, "height": height, "score": score, **more}


def picture(width, height, kind="JPEG") -> bytes:
    output = io.BytesIO()
    Image.effect_noise((width, height), 60).convert("RGB").save(output, kind)
    return output.getvalue()


class Answer:
    is_redirect = is_permanent_redirect = False

    def __init__(self, data, status=200, sent=None):
        self.data, self.status, self.sent = data, status, sent
        self.headers = {"Content-Type": "image/jpeg", "Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def raise_for_status(self):
        if self.status != 200:
            raise requests.HTTPError()

    def iter_content(self, size):
        for start in range(0, len(self.data), size):
            if self.sent is not None:
                self.sent.append(start)
            yield self.data[start:start + size]


class ChoiceTests(unittest.TestCase):
    def test_sharp_means_not_enlarged_on_a_full_hd_screen(self):
        for size, sharp in (((3840, 1240), True), ((1920, 1080), True), ((2560, 1440), True),
                            ((1920, 620), False), ((1438, 810), False), ((0, 0), False), (None, False)):
            self.assertEqual(artwork.is_sharp("background", size), sharp, size)
        self.assertTrue(artwork.is_sharp("cover", (600, 900)))
        self.assertFalse(artwork.is_sharp("cover", (460, 215)))

    def test_votes_decide_only_among_sharp_images(self):
        found = [item("piccola", 1920, 620, 90), item("votata", 3840, 1240, 10),
                 item("altra", 3840, 1240, 5), item("minuscola", 460, 215, 99)]
        with patch.object(sgdb, "_get", return_value=found):
            self.assertEqual([entry["url"] for entry in sgdb.backgrounds("k", 1)],
                             ["votata", "altra", "piccola", "minuscola"])

    def test_covers_have_the_shape_of_the_tile(self):
        wide, tall = item("larga", 920, 430), item("alta", 600, 900)
        self.assertEqual(artwork.rank("cover", [wide, tall])[0], tall)
        self.assertEqual(artwork.rank("wide", [tall, wide])[0], wide)

    def test_the_official_image_stays_when_the_other_is_smaller(self):
        def pick(found, official_size):
            return artwork.choose("background", "ufficiale", lambda _url: official_size, found)
        small, large = item("sgdb", 1920, 620), item("sgdb", 3840, 1240)
        self.assertEqual(pick(small, (3840, 1240)), "ufficiale")
        self.assertEqual(pick(small, None), "sgdb")
        self.assertEqual(pick(large, (3840, 2160)), "sgdb")
        self.assertEqual(pick(None, (1, 1)), "ufficiale")
        self.assertEqual(artwork.choose("cover", None, None, small), "sgdb")

    def test_the_automatic_choice_uses_the_measures(self):
        game = {"id": "steam_1", "name": "Gioco", "appid": 1, "poster_url": "https://s/c.jpg",
                "banner_url": "https://s/b.jpg"}
        found = {"cover": item("https://g/c.png", 600, 900), "background": item("https://g/b.png", 1920, 620)}
        art = {"gid": 7, "cover": "https://g/c.png", "background": "https://g/b.png", "found": found}
        old = {"cover": "x", "background": "y"}      # scelta fatta dalle versioni precedenti
        with patch.object(server, "load_data", return_value={"settings": {"sgdb_key": "k"}}), \
             patch.object(server, "cached_games", [game]), \
             patch.object(server.cache_manager, "get", return_value=old), \
             patch.object(server.cache_manager, "put") as put, \
             patch.object(server, "_image_size", return_value=[3840, 1240]), \
             patch.object(server.sgdb, "art_for", return_value=art):
            answer = server.sgdb_art("steam_1")
        self.assertEqual((answer["cover"], answer["background"]), ("https://g/c.png", "https://s/b.jpg"))
        self.assertEqual(put.call_args.args[2]["choice"], server.ART_CHOICE)


class SuggestionTests(unittest.TestCase):
    def suggest(self, steam, community, sizes, wide=False, **game):
        with patch.object(artwork, "_steam", return_value=steam), \
             patch.object(artwork, "_steamgriddb", return_value=community):
            return artwork.suggestions({"name": "Gioco", "source": "Epic Games", **game}, "k", None,
                                       wide, sizes.get)

    def test_sharp_first_without_repeats_or_missing_images(self):
        own = "https://e/sfondo.jpg"
        steam = ([], [{"url": own, "source": "Steam"}, {"url": "https://s/manca.jpg", "source": "Steam"}])
        community = ([], [item("https://g/piccola.png", 1920, 620, source="SteamGridDB"),
                          item("https://g/grande.png", 3840, 1240, source="SteamGridDB")])
        covers, backgrounds = self.suggest(steam, community, {own: (2560, 1440)}, banner_url=own)
        self.assertEqual(covers, [])
        self.assertEqual([(entry["url"], entry["sharp"]) for entry in backgrounds],
                         [(own, True), ("https://g/grande.png", True), ("https://g/piccola.png", False)])
        self.assertEqual(backgrounds[0]["source"], "Epic Games")

    def test_the_games_own_image_is_offered_even_if_it_does_not_answer(self):
        covers, _ = self.suggest(([], []), ([], []), {}, poster_url="https://e/c.jpg")
        self.assertEqual([entry["url"] for entry in covers], ["https://e/c.jpg"])

    def test_steam_is_searched_only_for_the_same_title(self):
        class Found:
            raise_for_status = staticmethod(lambda: None)
            json = staticmethod(lambda: {"items": [{"id": 5, "name": "Gioco 2"}, {"id": 6, "name": "GIOCO!"}]})
        with patch.object(artwork.requests, "get", return_value=Found()):
            self.assertEqual(artwork._steam_app("Gioco")["id"], 6)
            self.assertEqual(artwork._steam_app("Altro"), {})
            # Scritto a mano, il titolo puo' essere sbagliato: vale anche il piu' vicino.
            self.assertEqual(artwork._steam_app("Altro", similar=True)["id"], 5)

    def test_a_typed_title_says_which_game_was_found(self):
        def answer(_key, path, _params=None):
            if path.startswith("/search/"):
                self.assertTrue(path.endswith("/Giocco%202"))
                return [{"id": 9, "name": "Gioco 2"}]
            self.assertIn("/game/9", path)
            return [item("https://g/a.png", 3840, 1240)]
        with patch.object(sgdb, "_get", side_effect=answer), \
             patch.object(artwork, "_steam_app", return_value={}):
            covers, backgrounds = artwork.search("Giocco 2", "k", False, lambda _url: None)
        self.assertEqual(backgrounds[0]["game"], "Gioco 2")
        self.assertEqual(len(covers), 1)

    def test_the_page_searches_the_typed_title(self):
        game = {"id": "steam_1", "name": "Gioco (2)", "appid": 1}
        with patch.object(server, "load_data", return_value={"settings": {}}), \
             patch.object(server, "cached_games", [game]), \
             patch.object(artwork, "search", return_value=([], [])) as search, \
             patch.object(artwork, "suggestions", return_value=([], [])) as usual:
            server.get_game_cover_options("steam_1", " Altro ")
            self.assertEqual(search.call_args.args[0], "Altro")
            usual.assert_not_called()
            server.get_game_cover_options("steam_1", "")
            self.assertEqual(usual.call_args.args[0]["name"], "Gioco")

    def test_without_network_there_are_no_suggestions(self):
        with patch.object(artwork.requests, "get", side_effect=requests.ConnectionError()), \
             patch.object(sgdb, "_get", side_effect=sgdb.SgdbError("offline")):
            self.assertEqual(artwork.suggestions({"name": "Gioco"}, "k", None, False, lambda _url: None),
                             ([], []))


class SizeTests(unittest.TestCase):
    def test_only_the_beginning_is_downloaded_and_the_answer_is_kept(self):
        data, sent = picture(1600, 1200), []
        self.assertGreater(len(data), 200 * 1024)
        kept = {}
        with patch.object(server, "_validate_public_image_url", side_effect=lambda url: url), \
             patch.object(server.requests, "get", return_value=Answer(data, sent=sent)), \
             patch.object(server.cache_manager, "get", side_effect=lambda _c, key: kept.get(key)), \
             patch.object(server.cache_manager, "put", side_effect=lambda _c, key, value, ttl: kept.update({key: value})):
            self.assertEqual(server._image_size("https://e/a.jpg"), [1600, 1200])
            read = len(sent)
            self.assertLess(read * 64 * 1024, len(data))
            self.assertEqual(server._image_size("https://e/a.jpg"), [1600, 1200])
            self.assertEqual(len(sent), read)

    def test_missing_images_have_no_size(self):
        with patch.object(server, "_validate_public_image_url", side_effect=lambda url: url), \
             patch.object(server.requests, "get", return_value=Answer(b"", 404)), \
             patch.object(server.cache_manager, "get", return_value=None):
            self.assertIsNone(server._image_size("https://e/a.jpg"))

    def test_images_from_the_pc_are_measured_on_disk(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server, "COVERS_DIR", folder):
            with open(folder + "/a.jpg", "wb") as file:
                file.write(picture(300, 200))
            self.assertEqual(server._image_size("/covers/a.jpg"), [300, 200])
            self.assertIsNone(server._image_size("/covers/manca.jpg"))

    def test_a_background_keeps_the_height_the_screen_needs(self):
        # Prima 3840x1240 diventava 2880x930 e sullo schermo veniva ingrandita di nuovo.
        box = server._image_box(2112, 1188)
        self.assertEqual(box, (2112, 1200))
        data, _ = server._resize_image(picture(3840, 1240), (2880, 1620), box)
        with Image.open(io.BytesIO(data)) as image:
            self.assertGreaterEqual(image.height, 1188)


if __name__ == "__main__":
    unittest.main()
