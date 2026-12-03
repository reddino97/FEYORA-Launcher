import os
import io
import tempfile
import threading
import time
import unittest
import asyncio
import zipfile
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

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
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/emu/upload/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/epic/submit/another-token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="GET", path="/epic/submit/token"))
        self.assertTrue(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/remote/input/token"))
        self.assertFalse(server._steam_pair_origin_allowed(
            "null", pair, method="POST", path="/remote/input/other-token"))

    def test_remote_input_validation_is_allowlisted_and_bounded(self):
        self.assertEqual(server._steam_remote_validate_event(
            {"type": "mouse_move", "dx": -120, "dy": 120}),
            {"type": "mouse_move", "dx": -120, "dy": 120})
        self.assertEqual(server._steam_remote_validate_event(
            {"type": "type_text", "text": "Ciao!"}),
            {"type": "type_text", "text": "Ciao!"})
        for event in (
            {"type": "mouse_move", "dx": 121, "dy": 0},
            {"type": "mouse_button", "button": "middle", "down": True},
            {"type": "key", "key": "DELETE"},
            {"type": "type_text", "text": "x" * 257},
            {"type": "shell", "command": "anything"},
        ):
            with self.subTest(event=event), self.assertRaises(ValueError):
                server._steam_remote_validate_event(event)

    def test_remote_control_requires_activation_and_accepts_only_current_session(self):
        pair = {"token": "test-token", "expires": time.time() + 60,
                "remote_enabled": False, "remote_window_started": time.monotonic(),
                "remote_request_count": 0, "remote_mouse_down": False}
        with patch.object(server, "_steam_setup", pair), \
             patch.object(server, "sys", SimpleNamespace(platform="win32")), \
             patch.object(server, "_windows_remote_input") as inject:
            with self.assertRaises(server.HTTPException) as error:
                server.helper_remote_input("test-token", {"type": "key", "key": "ENTER"})
            self.assertEqual(error.exception.status_code, 403)

            server.helper_remote_enable("test-token")
            result = server.helper_remote_input("test-token", {"type": "key", "key": "ENTER"})
            self.assertEqual(result, {"ok": True})
            inject.assert_called_once_with({"type": "key", "key": "ENTER"})

            server.helper_remote_disable("test-token")
            self.assertFalse(pair["remote_enabled"])
            with self.assertRaises(server.HTTPException) as error:
                server.helper_remote_input("test-token", {"type": "key", "key": "ENTER"})
            self.assertEqual(error.exception.status_code, 403)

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

        with patch.object(epic_account.cache_manager, "get", return_value=None), \
             patch.object(epic_account.cache_manager, "put"), \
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
        self.assertIn("File di sistema per gli emulatori", page)
        self.assertIn("/emu/upload/test-token?", page)
        self.assertIn("rpcs3_firmware", page)
        self.assertIn("Telecomando PC", page)
        self.assertIn("Attiva telecomando", page)
        self.assertIn("remote-left-hold", page)

    def test_helper_system_file_upload_stages_only_allowlisted_file_types(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        payload = b"test-bios-content"

        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/emu/upload/test-token",
                           "query_string": b"kind=duckstation_bios&filename=system.bin",
                           "headers": [(b"content-length", str(len(payload)).encode()),
                                       (b"accept-language", b"it-IT,it;q=0.9")]}, receive)
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(server, "_steam_pair_is_current", return_value=pair), \
             patch.object(server.paths, "EMULATORS_DIR", temp_dir):
            result = asyncio.run(server.helper_upload_system_file("test-token", request))
            self.assertTrue(result["ok"])
            self.assertEqual(result["size"], len(payload))
            self.assertEqual(result["statuses"]["duckstation_bios"]["state"], "received")
            with open(result["path"], "rb") as received:
                self.assertEqual(received.read(), payload)
            self.assertTrue(result["path"].endswith(os.path.join("DuckStation", "bios", "system.bin")))

    def test_helper_system_file_upload_rejects_bad_extension(self):
        from starlette.requests import Request
        pair = {"expires": time.time() + 60, "token": "test-token"}
        request = Request({"type": "http", "method": "POST", "path": "/emu/upload/test-token",
                           "query_string": b"kind=pcsx2_bios&filename=payload.zip"})
        with patch.object(server, "_steam_pair_is_current", return_value=pair):
            with self.assertRaises(server.HTTPException) as error:
                asyncio.run(server.helper_upload_system_file("test-token", request))
        self.assertEqual(error.exception.status_code, 400)

    def test_staged_duckstation_bios_uses_portable_emulator_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            emulator_root = os.path.join(temp_dir, "emulators")
            executable_dir = os.path.join(emulator_root, "DuckStation")
            source_dir = os.path.join(emulator_root, "system-files", "DuckStation", "bios")
            os.makedirs(executable_dir)
            os.makedirs(source_dir)
            with open(os.path.join(source_dir, "system.bin"), "wb") as bios_file:
                bios_file.write(b"bios")
            with patch.object(server.paths, "EMULATORS_DIR", emulator_root):
                server._integrate_staged_emulator_files("duckstation", executable_dir)
            self.assertTrue(os.path.isfile(os.path.join(executable_dir, "portable.txt")))
            with open(os.path.join(executable_dir, "bios", "system.bin"), "rb") as bios_file:
                self.assertEqual(bios_file.read(), b"bios")

    def test_helper_system_file_status_reports_staged_and_manual_firmware(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            firmware_dir = os.path.join(temp_dir, "system-files", "RPCS3", "firmware")
            nand_dir = os.path.join(temp_dir, "system-files", "Dolphin", "nand")
            os.makedirs(firmware_dir)
            os.makedirs(nand_dir)
            with open(os.path.join(firmware_dir, "PS3UPDAT.PUP"), "wb") as firmware:
                firmware.write(b"firmware")
            with open(os.path.join(nand_dir, "nand.bin"), "wb") as nand:
                nand.write(b"nand backup")
            with patch.object(server.paths, "EMULATORS_DIR", temp_dir):
                statuses = server._helper_system_file_statuses()
                page = server._helper_system_files_panel("test-token")

        self.assertEqual(statuses["rpcs3_firmware"]["state"], "manual")
        self.assertIn("File → Install Firmware", statuses["rpcs3_firmware"]["detail"])
        self.assertEqual(statuses["dolphin_nand"]["state"], "manual")
        self.assertIn("Importa backup NAND BootMii", statuses["dolphin_nand"]["detail"])
        self.assertEqual(statuses["duckstation_bios"]["state"], "missing")
        self.assertIn('data-system-file-state="rpcs3_firmware"', page)
        self.assertIn('value="retroarch_bios"', page)
        self.assertIn("updateEmuSystemFileStatuses", page)

    def test_retroarch_system_files_are_placed_in_standard_system_folder(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = os.path.join(temp_dir, "RetroArch")
            executable_dir = install_dir
            staged_dir = os.path.join(temp_dir, "system-files", "RetroArch", "system")
            os.makedirs(staged_dir)
            os.makedirs(install_dir)
            with open(os.path.join(install_dir, "retroarch.exe"), "wb") as executable:
                executable.write(b"exe")
            with open(os.path.join(staged_dir, "example.bin"), "wb") as bios:
                bios.write(b"bios")
            with patch.object(server.paths, "EMULATORS_DIR", temp_dir):
                server._integrate_staged_emulator_files("retroarch", executable_dir)
                statuses = server._helper_system_file_statuses()
            with open(os.path.join(install_dir, "system", "example.bin"), "rb") as bios:
                self.assertEqual(bios.read(), b"bios")
        self.assertEqual(statuses["retroarch_bios"]["state"], "ready")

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
        owned = [{"appid": "GameName"}]
        with patch.object(server.epic_account, "get_owned_games", return_value=owned), \
             patch.object(scanner, "_detect_epic_exe", return_value=r"C:\Epic\EpicGamesLauncher.exe"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.epic_library_install({"appid": "GameName"})

        self.assertTrue(result["ok"])
        open_uri.assert_called_once_with(
            "com.epicgames.launcher://apps/GameName?action=install")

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

    def test_emu_select_persists_only_supported_emulator(self):
        data = {"settings": {}}
        with patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"):
            result = server.emulator_select({"emulator": "duckstation"})

        self.assertTrue(result["ok"])
        self.assertEqual(data["settings"]["emulation"]["ps1"]["emulator"], "duckstation")
        with self.assertRaises(server.HTTPException) as raised:
            server.emulator_select({"emulator": "untrusted-exe"})
        self.assertEqual(raised.exception.status_code, 400)

    def test_emu_folder_picker_persists_selected_existing_directory(self):
        data = {"settings": {}}
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server, "load_data", return_value=data), patch.object(server, "save_data"):
            result = server.emulator_games_folder({"platform": "ps1", "folder": folder})

        self.assertEqual(result["status"], "ok")
        self.assertEqual(data["settings"]["emulation"]["ps1"]["games_dir"], os.path.realpath(folder))

    def test_emu_directory_picker_lists_directories_without_files(self):
        with tempfile.TemporaryDirectory() as folder:
            child = os.path.join(folder, "Giochi")
            os.mkdir(child)
            with open(os.path.join(folder, "non-mostrare.txt"), "w", encoding="utf-8") as item:
                item.write("file")

            result = server.emulator_directories(folder)

        self.assertEqual([entry["name"] for entry in result["entries"]], ["Giochi"])
        self.assertEqual(result["entries"][0]["path"], child)

    def test_emu_library_lists_only_supported_disc_images(self):
        with tempfile.TemporaryDirectory() as folder:
            nested = os.path.join(folder, "Ridge Racer")
            os.mkdir(nested)
            for path in (os.path.join(folder, "Gran Turismo.cue"), os.path.join(nested, "Ridge Racer.chd"),
                         os.path.join(folder, "track.bin"), os.path.join(folder, "notes.txt")):
                with open(path, "wb") as game_file:
                    game_file.write(b"test")
            data = {"settings": {"emulation": {"ps1": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data):
                result = server.emulator_games()

        self.assertEqual([game["name"] for game in result["games"]], ["Gran Turismo", "Ridge Racer"])

    def test_emu_library_scans_platform_specific_formats(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("game.iso", "game.cso", "notes.txt"):
                with open(os.path.join(folder, name), "wb") as game_file:
                    game_file.write(b"test")
            data = {"settings": {"emulation": {"psp": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data):
                result = server.emulator_games("psp")

        self.assertEqual(result["platform"], "psp")
        self.assertEqual({game["name"] for game in result["games"]}, {"game"})
        self.assertEqual(result["games"][0]["platform_label"], "PSP")

    def test_emu_library_hides_dlc_files_but_keeps_similarly_named_games(self):
        with tempfile.TemporaryDirectory() as folder:
            dlc_dir = os.path.join(folder, "DLC")
            os.mkdir(dlc_dir)
            for name in ("Main Game.nsp", "Main Game - DLC.nsp", "DLCQuest.nsp"):
                with open(os.path.join(folder, name), "wb") as game_file:
                    game_file.write(b"test")
            with open(os.path.join(dlc_dir, "Expansion Pack.nsp"), "wb") as game_file:
                game_file.write(b"test")
            data = {"settings": {"emulation": {"switch": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data):
                result = server.emulator_games("switch")

        self.assertEqual({game["name"] for game in result["games"]}, {"Main Game", "DLCQuest"})

    def test_eden_switch_library_and_fullscreen_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "homebrew.nsp")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "eden.exe")
            data = {"settings": {"emulation": {"switch": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "_emulator_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                library = server.emulator_games("switch")
                result = server.emulator_launch({"path": game_path, "platform": "switch"})

        self.assertEqual([game["name"] for game in library["games"]], ["homebrew"])
        self.assertEqual(result["status"], "launched")
        launch.assert_called_once_with([exe, "-f", "-g", os.path.realpath(game_path)], cwd=folder, shell=False)

    def test_eden_resolves_only_official_stable_windows_x64_asset(self):
        response = MagicMock()
        response.text = '<a href="https://stable.eden-emu.dev/v0.2.1/Eden-Windows-v0.2.1-amd64-msvc-standard.zip">Windows x64</a>'
        with patch.object(server.requests, "get", return_value=response):
            package = server._resolve_emulator_package("eden")

        self.assertEqual(package["url"], response.text.split('href="')[1].split('"')[0])
        self.assertEqual(package["format"], "zip")

    def test_emu_all_games_combines_platform_libraries_in_one_sorted_collection(self):
        fixtures = [
            {"games": [{"name": "Zelda", "platform": "wii", "platform_label": "Wii"}]},
            {"games": [{"name": "Asteroids", "platform": "ps1", "platform_label": "PS1"}]},
        ]
        with patch.object(server, "emulator_games", side_effect=fixtures + [{"games": []}] * (len(server.EMU_PLATFORMS) - len(fixtures))) as scan:
            result = server.emulator_all_games()

        self.assertEqual([game["name"] for game in result["games"]], ["Asteroids", "Zelda"])
        self.assertEqual([game["platform"] for game in result["games"]], ["ps1", "wii"])
        self.assertEqual(result["platforms"], list(server.EMU_PLATFORMS))
        self.assertEqual(scan.call_count, len(server.EMU_PLATFORMS))

    def test_emu_all_games_hides_user_marked_dlc_titles(self):
        fixtures = [
            {"games": [
                {"id": "ps1-game", "name": "Gran Turismo", "platform": "ps1", "platform_label": "PS1"},
                {"id": "ps1-dlc", "name": "Bonus Disc", "platform": "ps1", "platform_label": "PS1"},
            ]},
        ]
        with patch.object(server, "load_data", return_value={"emu_dlc_games": ["ps1-dlc"]}), \
             patch.object(server, "emulator_games", side_effect=fixtures + [{"games": []}] * (len(server.EMU_PLATFORMS) - 1)):
            result = server.emulator_all_games()

        self.assertEqual([game["id"] for game in result["games"]], ["ps1-game"])

    def test_emu_dlc_marking_requires_a_scanned_game_and_persists(self):
        game = {"id": "ps1-game", "name": "Gran Turismo"}
        data = {"emu_dlc_games": []}
        with patch.object(server, "load_data", return_value=data), \
             patch.object(server, "save_data") as save, \
             patch.object(server, "emulator_games", side_effect=[{"games": [game]}] + [{"games": []}] * (len(server.EMU_PLATFORMS) - 1)):
            result = server.emulator_set_dlc({"id": "ps1-game", "dlc": True})

        self.assertEqual(result["status"], "ok")
        self.assertEqual(data["emu_dlc_games"], ["ps1-game"])
        save.assert_called_once_with(data)

        with patch.object(server, "load_data", return_value={"emu_dlc_games": []}), \
             patch.object(server, "emulator_games", return_value={"games": []}):
            with self.assertRaises(server.HTTPException) as error:
                server.emulator_set_dlc({"id": "not-in-library", "dlc": True})
        self.assertEqual(error.exception.status_code, 404)

    def test_steamgriddb_art_lookup_accepts_a_game_from_the_emu_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "Gran Turismo.cue")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            game_id = os.path.normcase(os.path.realpath(game_path))
            data = {"settings": {"sgdb_key": "test-key", "emulation": {"ps1": {"games_dir": folder}}}}
            art = {"gid": "123", "cover": "https://img.test/cover.jpg", "background": "https://img.test/bg.jpg"}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server.cache_manager, "get", return_value=None), \
                 patch.object(server.cache_manager, "put") as cache_put, \
                 patch.object(server.sgdb, "art_for", return_value=art) as lookup:
                result = server.sgdb_art(game_id)

        lookup.assert_called_once_with("test-key", "Gran Turismo", None)
        self.assertEqual(result["cover"], art["cover"])
        cache_key, cached_art = cache_put.call_args.args[1:3]
        self.assertEqual(cache_key, f"sgdb-art:{game_id}")
        self.assertEqual(cached_art["background"], art["background"])

    def test_emu_artwork_editor_loads_steamgriddb_suggestions(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "Gran Turismo.chd")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            game_id = os.path.normcase(os.path.realpath(game_path))
            data = {
                "settings": {"sgdb_key": "test-key", "emulation": {"ps1": {"games_dir": folder}}},
                "sgdb_cache": {game_id: {"gid": "123", "cover": "https://img.test/cover.jpg",
                                          "background": "https://img.test/bg.jpg"}},
            }
            response = MagicMock(ok=False)
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server.requests, "get", return_value=response), \
                 patch.object(server.sgdb, "covers", return_value=[{"url": "https://img.test/cover.jpg"}]), \
                 patch.object(server.sgdb, "backgrounds", return_value=[{"url": "https://img.test/bg.jpg"}]):
                result = server.get_game_cover_options(game_id)

        self.assertEqual(result["suggestions"][0]["url"], "https://img.test/cover.jpg")
        self.assertEqual(result["background_suggestions"][0]["url"], "https://img.test/bg.jpg")

    def test_emu_launch_rejects_paths_outside_selected_library(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as outside:
            games_dir = os.path.join(folder, "games")
            os.mkdir(games_dir)
            game_path = os.path.join(outside, "game.chd")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "duckstation.exe")
            data = {"settings": {"emulation": {"ps1": {"games_dir": games_dir}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "_duckstation_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                with self.assertRaises(server.HTTPException) as raised:
                    server.emulator_launch({"path": game_path})

        self.assertEqual(raised.exception.status_code, 400)
        launch.assert_not_called()

    def test_emu_launch_starts_duckstation_fullscreen(self):
        with tempfile.TemporaryDirectory() as folder:
            games_dir = os.path.join(folder, "games")
            os.mkdir(games_dir)
            game_path = os.path.join(games_dir, "game.chd")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "duckstation.exe")
            data = {"settings": {"emulation": {"ps1": {"games_dir": games_dir}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "_duckstation_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                result = server.emulator_launch({"path": game_path})

        launch.assert_called_once_with(
            [exe, "-fullscreen", "--", os.path.realpath(game_path)], cwd=folder, shell=False)
        self.assertEqual(result["status"], "launched")

    def test_emu_launch_starts_pcsx2_fullscreen_with_iso_argument(self):
        with tempfile.TemporaryDirectory() as folder:
            game_path = os.path.join(folder, "game.iso")
            with open(game_path, "wb") as game_file:
                game_file.write(b"test")
            exe = os.path.join(folder, "pcsx2-qt.exe")
            data = {"settings": {"emulation": {"ps2": {"games_dir": folder}}}}
            with patch.object(server, "load_data", return_value=data), \
                 patch.object(server, "_emulator_paths", return_value=(folder, exe)), \
                 patch.object(server.subprocess, "Popen") as launch:
                server.emulator_launch({"path": game_path, "platform": "ps2"})

        launch.assert_called_once_with(
            [exe, "-fullscreen", "-batch", "--", os.path.realpath(game_path)], cwd=folder, shell=False)

    def test_retroarch_core_scans_rom_formats_and_launches_with_selected_core(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = os.path.join(temp_dir, "RetroArch")
            core_dir = os.path.join(install_dir, "cores")
            info_dir = os.path.join(install_dir, "info")
            games_dir = os.path.join(temp_dir, "roms")
            os.mkdir(install_dir)
            for directory in (core_dir, info_dir, games_dir):
                os.mkdir(directory)
            exe = os.path.join(install_dir, "retroarch.exe")
            core_name = "snes9x_libretro.dll"
            core_path = os.path.join(core_dir, core_name)
            with open(exe, "wb") as file:
                file.write(b"exe")
            with open(core_path, "wb") as file:
                file.write(b"core")
            with open(os.path.join(info_dir, "snes9x_libretro.info"), "w", encoding="utf-8") as file:
                file.write('corename = "Snes9x Test"\nsupported_extensions = "sfc|smc"\n')
            rom_path = os.path.join(games_dir, "game.sfc")
            with open(rom_path, "wb") as file:
                file.write(b"rom")
            with open(os.path.join(games_dir, "notes.txt"), "wb") as file:
                file.write(b"not a rom")
            data = {"settings": {"emulation": {"retroarch": {
                "games_dir": games_dir, "core": core_name,
            }}}}
            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server, "load_data", return_value=data), \
                 patch.object(server.subprocess, "Popen") as launch:
                status = server.emulator_status("retroarch")
                library = server.emulator_games("retroarch")
                result = server.emulator_launch({"path": rom_path, "platform": "retroarch"})

        self.assertTrue(status["installed"])
        self.assertEqual(status["cores"][0]["name"], "Snes9x Test")
        self.assertEqual([game["name"] for game in library["games"]], ["game"])
        self.assertEqual(result["status"], "launched")
        launch.assert_called_once_with(
            [exe, "-L", core_path, "--fullscreen", os.path.realpath(rom_path)],
            cwd=install_dir, shell=False)

    def test_emu_archive_extraction_accepts_official_exe_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            valid_zip = os.path.join(temp_dir, "valid.zip")
            with zipfile.ZipFile(valid_zip, "w") as archive:
                archive.writestr("DuckStation/duckstation-qt-x64-ReleaseLTCG.exe", b"exe")
            extract_dir = os.path.join(temp_dir, "valid")
            server._safe_extract_emulator(valid_zip, extract_dir)
            self.assertTrue(os.path.isfile(os.path.join(
                extract_dir, "DuckStation", "duckstation-qt-x64-ReleaseLTCG.exe")))

            unsafe_zip = os.path.join(temp_dir, "unsafe.zip")
            with zipfile.ZipFile(unsafe_zip, "w") as archive:
                archive.writestr("../outside.exe", b"bad")
            with self.assertRaises(ValueError):
                server._safe_extract_emulator(unsafe_zip, os.path.join(temp_dir, "unsafe"))

    def test_emu_installer_verifies_release_checksum_before_install(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("duckstation-qt-x64-ReleaseLTCG.exe", b"test-emulator")
            archive_bytes = archive_buffer.getvalue()
            release_response = MagicMock()
            release_response.json.return_value = {"assets": [{
                "name": "duckstation-windows-x64-release.zip",
                "browser_download_url": "https://github.com/stenzek/duckstation/releases/download/v-test/duckstation-windows-x64-release.zip",
                "digest": "sha256:" + server.hashlib.sha256(archive_bytes).hexdigest(),
                "size": len(archive_bytes),
            }]}
            download_response = MagicMock()
            download_response.headers = {"Content-Length": str(len(archive_bytes))}
            download_response.iter_content.return_value = [archive_bytes]
            download_response.__enter__.return_value = download_response

            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server.requests, "get", side_effect=[release_response, download_response]):
                install_dir, executable = server._install_duckstation()

            self.assertTrue(os.path.isdir(install_dir))
            self.assertTrue(os.path.isfile(executable))

    def test_generic_emu_installer_downloads_official_release_into_feyora(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("PPSSPPWindows64.exe", b"exe")
            archive_bytes = archive_buffer.getvalue()
            package_url = "https://github.com/hrydgard/ppsspp/releases/download/v1.20.4/PPSSPP-v1.20.4-Windows-x64.zip"
            release_response = MagicMock()
            release_response.json.return_value = [{"assets": [{
                "name": "PPSSPP-v1.20.4-Windows-x64.zip",
                "browser_download_url": package_url,
                "digest": "sha256:" + server.hashlib.sha256(archive_bytes).hexdigest(),
                "size": len(archive_bytes),
            }]}]
            download_response = MagicMock()
            download_response.url = package_url
            download_response.headers = {"Content-Length": str(len(archive_bytes))}
            download_response.iter_content.return_value = [archive_bytes]
            download_response.__enter__.return_value = download_response

            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server.requests, "get", side_effect=[release_response, download_response]):
                install_dir, executable = server._install_emulator("psp")

            self.assertTrue(install_dir.startswith(temp_dir))
            self.assertTrue(os.path.isfile(executable))

    def test_generic_emu_update_replaces_program_and_preserves_user_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = os.path.join(temp_dir, "PPSSPP")
            os.makedirs(install_dir)
            executable_path = os.path.join(install_dir, "PPSSPPWindows64.exe")
            with open(executable_path, "wb") as file:
                file.write(b"old emulator")
            config_path = os.path.join(install_dir, "controls.ini")
            with open(config_path, "w", encoding="utf-8") as file:
                file.write("user settings")

            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("PPSSPPWindows64.exe", b"updated emulator")
            archive_bytes = archive_buffer.getvalue()
            package_url = "https://github.com/hrydgard/ppsspp/releases/download/test/PPSSPP.zip"
            package = {"url": package_url, "name": "PPSSPP.zip", "format": "zip",
                       "digest": server.hashlib.sha256(archive_bytes).hexdigest(), "size": len(archive_bytes)}
            download_response = MagicMock()
            download_response.url = package_url
            download_response.headers = {"Content-Length": str(len(archive_bytes))}
            download_response.iter_content.return_value = [archive_bytes]
            download_response.__enter__.return_value = download_response

            with patch.object(server.paths, "EMULATORS_DIR", temp_dir), \
                 patch.object(server, "_resolve_emulator_package", return_value=package), \
                 patch.object(server.requests, "get", return_value=download_response):
                result_dir, result_executable = server._install_emulator("psp", force_update=True)

            self.assertEqual(result_dir, install_dir)
            with open(result_executable, "rb") as file:
                self.assertEqual(file.read(), b"updated emulator")
            with open(config_path, encoding="utf-8") as file:
                self.assertEqual(file.read(), "user settings")

    def test_emu_install_route_uses_the_selected_platform(self):
        with patch.object(server, "_install_emulator", return_value=("/emu/PCSX2", "/emu/PCSX2/pcsx2-qt.exe")) as install:
            result = server.emulator_install({"platform": "ps2"})

        install.assert_called_once_with("ps2")
        self.assertEqual(result["emulator"], "pcsx2")
        self.assertTrue(result["installed"])

    def test_emu_install_route_rejects_unknown_platform(self):
        with self.assertRaises(server.HTTPException):
            server.emulator_install({"platform": "unknown"})

    def test_generic_emu_archive_extraction_supports_7z_and_rejects_traversal(self):
        import py7zr

        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "Dolphin.exe")
            with open(source, "wb") as executable:
                executable.write(b"exe")
            archive_path = os.path.join(temp_dir, "valid.7z")
            with py7zr.SevenZipFile(archive_path, "w") as archive:
                archive.write(source, arcname="Dolphin.exe")
            extract_path = os.path.join(temp_dir, "extract")
            server._safe_extract_package(archive_path, extract_path, "7z")
            self.assertTrue(os.path.isfile(os.path.join(extract_path, "Dolphin.exe")))

            malicious = os.path.join(temp_dir, "unsafe.zip")
            with zipfile.ZipFile(malicious, "w") as archive:
                archive.writestr("../outside.exe", b"bad")
            with self.assertRaises(ValueError):
                server._safe_extract_package(malicious, os.path.join(temp_dir, "unsafe"), "zip")


if __name__ == "__main__":
    unittest.main()
