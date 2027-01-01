"""Le pagine dei negozi dentro FEYORA e il pulsante Acquista. Nessuna rete e nessuna finestra."""
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import main
import server
import shop_page


class AddressTests(unittest.TestCase):
    def test_shop_windows_open(self):
        for url in ("https://store.steampowered.com/app/620/Portal_2/", "https://store.steampowered.com/agecheck/app/1091500/",
                    "https://store.epicgames.com/it/p/alan-wake-2", "https://www.xbox.com/it-IT/games/store/x/9NBLGGH2JHXJ",
                    "https://www.microsoft.com/it-it/p/x/9NBLGGH2JHXJ",
                    "https://www.instant-gaming.com/it/ricerca/?q=portal"):
            self.assertTrue(shop_page.allowed(url), url)

    def test_sign_in_cart_and_payment_never_open(self):
        for url in ("https://store.steampowered.com/login/?redir=app", "https://store.steampowered.com/cart/",
                    "https://store.steampowered.com/join/", "https://checkout.steampowered.com/checkout/",
                    "https://login.steampowered.com/jwt", "https://www.epicgames.com/id/login",
                    "https://www.epicgames.com/store/purchase?offers=1", "https://store.epicgames.com/it/cart",
                    "https://www.xbox.com/it-IT/auth/msa?action=logIn", "https://login.live.com/oauth20_authorize.srf",
                    "https://www.instant-gaming.com/it/cart/", "https://www.instant-gaming.com/it/user/login"):
            self.assertFalse(shop_page.allowed(url), url)
            self.assertTrue(shop_page.private(url), url)

    def test_other_sites_never_open(self):
        for url in ("http://store.steampowered.com/app/620/", "https://store.steampowered.com.evil.it/app/620/",
                    "https://store.steampowered.com@evil.it/", "https://steamcommunity.com/app/620",
                    "https://www.microsoft.com/it-it/", "file:///etc/passwd", "javascript:alert(1)", "", None):
            self.assertFalse(shop_page.allowed(url), url)


class View:
    def __init__(self, uri):
        self.uri, self.went_back = uri, 0

    def get_uri(self):
        return self.uri

    def get_visible(self):
        return True

    def can_go_back(self):
        return True

    def go_back(self):
        self.went_back += 1

    def evaluate_javascript(self, *_):
        pass


class PaneTests(unittest.TestCase):
    def setUp(self):
        self.told = []
        self.pane = shop_page.ShopPane(None, None, self.told.append)
        self.pane.view = View("https://store.steampowered.com/app/620/Portal_2/")

    def test_inner_frames_are_checked_too(self):
        self.assertFalse(self.pane.passes("https://www.epicgames.com/store/purchase?offers=1", "webPurchase"))
        self.assertTrue(self.pane.passes("https://store.epicgames.com/it/p/x", None))

    def test_the_user_is_told_only_after_pressing(self):
        self.pane.refused("https://store.steampowered.com/cart/")
        self.assertEqual(self.told, [])
        self.pane.run("press()")
        self.pane.refused("https://ads.example.com/")
        self.assertEqual(self.told, [])
        self.pane.refused("https://store.steampowered.com/cart/")
        self.assertEqual(self.told, [{"event": "private"}])

    def test_back_returns_to_the_game_then_closes(self):
        self.pane.run("press()")
        self.pane.view.uri = "https://store.steampowered.com/search/?tags=1"
        self.pane.back()
        self.assertEqual((self.pane.view.went_back, self.told), (1, []))
        self.pane.view.uri = "https://store.steampowered.com/app/620/Portal_2/"
        self.pane.back()
        self.assertEqual((self.pane.view.went_back, self.told), (1, [{"event": "close"}]))

    def test_only_known_messages_are_read(self):
        self.assertEqual(self.pane.read('{"event": "close", "x": 1}'), {"event": "close"})
        for text in ("", "[]", "null", '{"event": "ready"}', '{"event": ["close"]}'):
            self.assertIsNone(self.pane.read(text), text)

    def test_optional_cookies_are_never_accepted(self):
        self.assertIn("#rejectAllButton", shop_page.SCRIPT)
        for accept in ("acceptAllButton", "onetrust-accept"):
            self.assertNotIn(accept, shop_page.SCRIPT)


class CommandTests(unittest.TestCase):
    def test_commands_reach_the_pane(self):
        class Pane:
            calls = []

            def __getattr__(self, name):
                return lambda *options: self.calls.append((name, *options))
        shop = shop_page.Shop(None)
        self.assertFalse(shop.command("back"))
        shop.pane = Pane()
        address = "https://store.steampowered.com/app/620/"
        with patch.object(shop, "_later", side_effect=lambda work: work()):
            self.assertTrue(shop.command("open", address, 76, 9999))
            self.assertFalse(shop.command("open", "https://store.steampowered.com/cart/", 76, 46))
            for name in ("rt", "lt", "down", "press", "back", "alert(1)", "end"):
                shop.command(name)
        self.assertEqual(Pane.calls, [("open", address, 76, 400), ("run", "page(1)"), ("run", "page(-1)"),
                                      ("run", 'move("down")'), ("run", "press()"), ("back",), ("end",)])

    def test_elsewhere_the_browser_is_used(self):
        api = main.NativeApi()
        self.assertFalse(api.shop_page("open", "https://store.steampowered.com/app/620/", 0, 0))


class BuyTests(unittest.TestCase):
    def test_steam_opens_its_client_and_the_others_their_site(self):
        steam, epic = "https://store.steampowered.com/app/620", "https://store.epicgames.com/it/p/x"
        with patch.object(server.scanner, "_detect_steam_exe", return_value="/usr/bin/steam"):
            self.assertEqual(server._buy_uri("steam", steam), "steam://store/620")
            self.assertEqual(server._buy_uri("epic", epic), epic)
            instant = "https://www.instant-gaming.com/it/ricerca/?q=portal"
            self.assertEqual(server._buy_uri("instant", instant), instant)
            for shop, url in (("epic", steam), ("steam", "http://store.steampowered.com/app/620"), ("gog", epic),
                              ("steam", "https://store.steampowered.com@evil.it/app/620"), ("steam", None)):
                self.assertIsNone(server._buy_uri(shop, url), (shop, url))
        with patch.object(server.scanner, "_detect_steam_exe", return_value=None):
            self.assertEqual(server._buy_uri("steam", steam), steam)

    def test_nothing_opens_for_an_unknown_address(self):
        with patch.object(server, "_open_uri") as opened, self.assertRaises(HTTPException):
            server.store_buy({"store": "steam", "url": "https://evil.it/app/620"})
        opened.assert_not_called()

    def test_a_bought_game_is_recognised(self):
        with patch.object(server, "_steam_owned_games", return_value=[{"appid": 620, "name": "Portal 2"}]) as read:
            self.assertEqual(server.store_owned("steam", "x", "https://store.steampowered.com/app/620"), {"owned": True})
            self.assertEqual(server.store_owned("steam", "Portal 2", "https://store.steampowered.com/app/62"), {"owned": False})
            read.assert_called_with(force=True)
        with patch.object(server, "_epic_owned_games", return_value=[{"name": "Alan Wake 2"}]):
            self.assertEqual(server.store_owned("epic", "ALAN WAKE 2 Deluxe Edition"), {"owned": True})
        with patch.object(server, "_epic_owned_games", side_effect=ValueError):
            self.assertEqual(server.store_owned("epic", "Alan Wake 2"), {"owned": None})


if __name__ == "__main__":
    unittest.main()
