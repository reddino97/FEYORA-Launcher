import os
import tempfile
import threading
import time
import unittest
import asyncio
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import scanner
import epic_account
import server
import store


class LauncherDiscoveryTests(unittest.TestCase):
    def test_missing_launchers_expose_official_install_action(self):
        with patch.object(scanner, "_detect_steam_exe", return_value=None), \
             patch.object(scanner, "_detect_epic_exe", return_value=None):
            launchers = scanner.scan_default_launchers()

        self.assertEqual({item["launcher_key"] for item in launchers}, {"steam", "epic"})
        for item in launchers:
            self.assertTrue(item["launcher_missing"])
            self.assertIsNone(item["launch_cmd"])
            self.assertTrue(item["install_url"].startswith("https://"))

    def test_installed_launcher_exposes_executable_and_launch_uri(self):
        with patch.object(scanner, "_detect_steam_exe", return_value=r"C:\Steam\steam.exe"), \
             patch.object(scanner, "_detect_epic_exe", return_value=r"C:\Epic\EpicGamesLauncher.exe"):
            launchers = scanner.scan_default_launchers()

        for item in launchers:
            self.assertFalse(item["launcher_missing"])
            self.assertTrue(item["launch_exe"].lower().endswith(".exe"))
            self.assertTrue(item["launch_cmd"])
            self.assertIsNone(item["install_url"])


class StoreCacheTests(unittest.TestCase):
    def test_concurrent_requests_are_deduplicated(self):
        store.clear_cache()
        calls = [0]
        lock = threading.Lock()

        def load():
            with lock:
                calls[0] += 1
            time.sleep(0.05)
            return "value"

        with ThreadPoolExecutor(max_workers=6) as pool:
            result = list(pool.map(lambda _: store.cached(("test",), 30, load), range(6)))

        self.assertEqual(calls[0], 1)
        self.assertEqual(result, ["value"] * 6)

    def test_expired_entry_is_reloaded(self):
        store.clear_cache()
        calls = [0]

        def load():
            calls[0] += 1
            return calls[0]

        self.assertEqual(store.cached(("ttl",), 0.01, load), 1)
        time.sleep(0.02)
        self.assertEqual(store.cached(("ttl",), 0.01, load), 2)


class DataPersistenceTests(unittest.TestCase):
    def test_save_and_load_use_valid_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_file = os.path.join(temp_dir, "launcher_data.json")
            with patch.object(server, "DATA_FILE", data_file):
                payload = {"settings": {"lang": "it"}, "favorites": ["launcher_steam"]}
                server.save_data(payload)
                self.assertTrue(os.path.isfile(data_file))
                self.assertEqual(server.load_data()["favorites"], ["launcher_steam"])


class SteamOwnedLibraryTests(unittest.TestCase):
    def test_qr_origin_check_allows_same_local_origin_variants_only(self):
        pair = {"base_url": "http://192.168.1.20:54321", "token": "token"}

        self.assertTrue(server._steam_pair_origin_allowed(None, pair))
        self.assertTrue(server._steam_pair_origin_allowed("http://192.168.1.20:54321", pair))
        self.assertTrue(server._steam_pair_origin_allowed("http://192.168.1.20:54321/", pair))
        self.assertFalse(server._steam_pair_origin_allowed("http://192.168.1.21:54321", pair))
        self.assertFalse(server._steam_pair_origin_allowed("http://192.168.1.20:54322", pair))
        self.assertFalse(server._steam_pair_origin_allowed("https://192.168.1.20:54321", pair))
        self.assertFalse(server._steam_pair_origin_allowed("null", pair))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/save-key/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/save-key/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "https://unusual-browser-origin.invalid", pair,
            method="POST", path="/save-key/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/save-key/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/callback/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/epic/start/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "https://unusual-browser-origin.invalid", pair,
            method="POST", path="/epic/submit/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/epic/submit/another-token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="GET", path="/epic/submit/token"))

    def test_epic_catalog_items_are_loaded_concurrently_and_filtered(self):
        import threading

        barrier = threading.Barrier(2, timeout=2)
        records = [
            {"appName": "game_b", "namespace": "ns", "catalogItemId": "b"},
            {"appName": "game_a", "namespace": "ns", "catalogItemId": "a"},
        ]

        def library_page(url, access_token, params=None):
            return {"records": records, "responseMetadata": {}}

        def catalog_item(asset, access_token):
            barrier.wait()
            return {"categories": [{"path": "applications"}], "title": asset["appName"]}

        with patch.object(epic_account, "_library_cache", {"at": 0.0, "games": []}), \
             patch.object(epic_account, "_get_access_token", return_value="test-access-token"), \
             patch.object(epic_account, "_epic_get", side_effect=library_page), \
             patch.object(epic_account, "_catalog_item", side_effect=catalog_item):
            games = epic_account.get_owned_games(force=True)

        self.assertEqual([game["name"] for game in games], ["game_a", "game_b"])

    def test_qr_page_shows_key_form_only_after_steam_login(self):
        pair = {"steam_id": "76561198000000000", "status": "steam_connected",
                "expires": time.time() + 60, "token": "test-token"}
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "is_connected", return_value=False):
            page = server._steam_connect_page("test-token")

        self.assertIn('action="/save-key/test-token"', page)
        self.assertIn('name="key" type="password"', page)
        self.assertIn("inviata tramite HTTP", page)

    def test_helper_home_shows_connected_store_state_and_other_stores(self):
        pair = {"steam_id": "76561198000000000", "status": "complete",
                "existing_accounts": {"steam": False}, "expires": time.time() + 60,
                "token": "test-token"}
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "is_connected", return_value=False):
            page = server._steam_connect_page("test-token")

        self.assertIn("FEYORA Helper", page)
        self.assertIn("Connesso a FEYORA", page)
        self.assertIn('action="/epic/start/test-token"', page)
        self.assertIn("Collega Epic Games", page)
        self.assertIn("Connetti a Xbox", page)
        self.assertIn("disabled", page)

    def test_epic_helper_start_shows_official_login_and_code_form(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        request = Request({"type": "http", "headers": [(b"accept-language", b"it-IT,it;q=0.9")]})
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "is_connected", return_value=False), \
             patch.object(server.epic_account, "begin_login", return_value="https://www.epicgames.com/id/api/redirect?clientId=34a02cf8f4414e29b15921876da36f9a&responseType=code"):
            response = asyncio.run(server.epic_helper_start("test-token", request))

        self.assertEqual(response.status_code, 200)
        page = response.body.decode("utf-8")
        self.assertIn('href="https://www.epicgames.com/id/api/redirect?clientId=34a02cf8f4414e29b15921876da36f9a&amp;responseType=code"', page)
        self.assertIn('action="/epic/submit/test-token"', page)
        self.assertIn('name="callback"', page)

    def test_epic_helper_exchanges_pasted_single_use_code(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        form_body = b"callback=single-use-auth-code-123"

        async def receive():
            return {"type": "http.request", "body": form_body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/epic/submit/test-token",
                           "headers": [(b"accept-language", b"it-IT,it;q=0.9")]}, receive)
        with patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.epic_account, "finish_login", return_value=True) as finish_login, \
             patch.object(server.epic_account, "is_connected", return_value=True):
            response = asyncio.run(server.epic_helper_submit("test-token", request))

        self.assertEqual(response.status_code, 200)
        self.assertIn("Epic è collegato", response.body.decode("utf-8"))
        finish_login.assert_called_once_with("single-use-auth-code-123")

    def test_epic_login_url_contains_client_id(self):
        self.assertIn("clientId=" + server.epic_account._CLIENT_ID,
                      server.epic_account.begin_login())

    def test_epic_login_accepts_authorization_code_json(self):
        class FakeResponse:
            def raise_for_status(self):
                pass

            @staticmethod
            def json():
                return {"access_token": "test-token", "account_id": "test-account",
                        "expires_in": 3600}

        with patch.object(server.epic_account, "_auth",
                          {"status": "waiting", "started_at": time.time(), "error": ""}), \
             patch.object(server.epic_account.requests, "post", return_value=FakeResponse()) as post, \
             patch.object(server.epic_account, "_save_tokens"):
            self.assertTrue(server.epic_account.finish_login(
                '{"authorizationCode":"single-use-auth-code-123"}'))

        self.assertEqual(post.call_args.kwargs["data"]["code"], "single-use-auth-code-123")

    def test_qr_key_submission_verifies_and_saves_key(self):
        pair = {"steam_id": "76561198000000000", "status": "steam_connected",
                "expires": time.time() + 60, "token": "test-token", "key_attempts": 0}
        data = {"settings": {}}
        key = "a" * 32
        with patch.object(server, "_steam_setup", pair), \
             patch.object(server, "_request_steam_owned_games", return_value=[{"appid": 42}]), \
             patch.object(server, "load_data", return_value=data), \
             patch.object(server, "save_data") as save_data:
            server._steam_setup_apply_key(pair, key)

        save_data.assert_called_once_with(data)
        self.assertEqual(data["settings"]["steam_web_api_key"], key)
        self.assertEqual(pair["status"], "complete")

    def test_qr_key_submission_rejects_invalid_key_without_calling_steam(self):
        pair = {"steam_id": "76561198000000000", "status": "steam_connected",
                "expires": time.time() + 60, "token": "test-token", "key_attempts": 0}
        with patch.object(server, "_steam_setup", pair), \
             patch.object(server, "_request_steam_owned_games") as request_games:
            with self.assertRaises(server.HTTPException) as raised:
                server._steam_setup_apply_key(pair, "not-a-key")

        self.assertEqual(raised.exception.status_code, 400)
        request_games.assert_not_called()

    def test_settings_never_return_web_api_key(self):
        with patch.object(server, "load_data", return_value={"settings": {
            "steam_web_api_key": "a" * 32, "steam_id": "76561198000000000"
        }}):
            settings = server.get_settings()

        self.assertNotIn("steam_web_api_key", settings)
        self.assertTrue(settings["steam_library_enabled"])

    def test_epic_library_excludes_installed_games(self):
        with patch.object(server.epic_account, "get_owned_games", return_value=[
            {"appid": "installed"}, {"appid": "not-installed"}
        ]), patch.object(scanner, "scan_epic_games", return_value=[{"id": "epic_installed"}]):
            result = server.epic_library()

        self.assertEqual([game["appid"] for game in result["games"]], ["not-installed"])
        self.assertEqual(result["owned_total"], 2)

    def test_epic_install_only_opens_owned_game(self):
        owned = [{"appid": "GameName", "namespace": "namespace-id",
                  "catalog_item_id": "catalog-id"}]
        with patch.object(server.epic_account, "get_owned_games", return_value=owned), \
             patch.object(scanner, "_detect_epic_exe", return_value=r"C:\Epic\EpicGamesLauncher.exe"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.epic_library_install({"appid": "GameName"})

        self.assertTrue(result["ok"])
        open_uri.assert_called_once_with(
            "com.epicgames.launcher://apps/namespace-id%3Acatalog-id%3AGameName?action=installer")

    def test_epic_install_rejects_unowned_game(self):
        with patch.object(server.epic_account, "get_owned_games", return_value=[]), \
             patch.object(server, "_open_uri") as open_uri:
            with self.assertRaises(server.HTTPException) as raised:
                server.epic_library_install({"appid": "SomeoneElsesGame"})

        self.assertEqual(raised.exception.status_code, 403)
        open_uri.assert_not_called()

    def test_epic_library_setting_cannot_be_forged(self):
        data = {"settings": {}}
        with patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"), \
             patch.object(server.epic_account, "is_connected", return_value=False):
            result = server.update_settings({"epic_library_enabled": True})

        self.assertNotIn("epic_library_enabled", data["settings"])
        self.assertFalse(result["settings"]["epic_library_enabled"])

    def test_library_excludes_installed_games(self):
        with patch.object(server, "_steam_owned_games", return_value=[
            {"appid": 10, "name": "Installed"}, {"appid": 20, "name": "Not installed"}
        ]), patch.object(scanner, "scan_steam_games", return_value=[{"appid": "10"}]):
            result = server.steam_library()

        self.assertEqual([game["appid"] for game in result["games"]], ["20"])
        self.assertEqual(result["owned_total"], 2)

    def test_install_only_opens_owned_steam_app(self):
        with patch.object(server, "_steam_owned_games", return_value=[{"appid": 42}]), \
             patch.object(scanner, "_detect_steam_exe", return_value=r"C:\Steam\steam.exe"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.steam_library_install({"appid": "42"})

        self.assertTrue(result["ok"])
        open_uri.assert_called_once_with("steam://install/42")

    def test_install_rejects_app_not_owned(self):
        with patch.object(server, "_steam_owned_games", return_value=[]):
            with self.assertRaises(server.HTTPException) as raised:
                server.steam_library_install({"appid": "42"})

        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
