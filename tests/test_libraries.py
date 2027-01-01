import json
import os
import stat
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import epic_account
import epic_local
import scanner
import server
import steam_local
import store
import xbox_library


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        saved = {}
        for name, replacement in (
                ("get", lambda _category, key: saved.get(key)),
                ("put", lambda _category, key, value, **_options: saved.update({key: value}))):
            item = patch.object(steam_local.cache_manager, name, side_effect=replacement)
            item.start()
            self.addCleanup(item.stop)

    def write(self, path, content):
        path = os.path.join(self.folder, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as file:
            file.write(content if isinstance(content, bytes) else
                       (content if isinstance(content, str) else json.dumps(content)).encode())
        return path


class EpicTests(Files):
    def item(self, title, platforms=("Windows",), categories=("games", "applications"), **values):
        return {"item": {"title": title, "categories": [{"path": path} for path in categories],
                         "releaseInfo": [{"platform": list(platforms)}],
                         "keyImages": [{"type": "DieselGameBoxTall", "url": f"https://x/{title}.jpg"}], **values}}

    def setUp(self):
        super().setUp()
        self.write("cache/prod/catalog-cache.json", {"items": {
            "1": self.item("Zeta"), "2": self.item("alfa", ("Win32", "Mac")), "3": self.item("Telefono", ("Android",)),
            "4": self.item("Extra", mainGameItem={"id": "1"}), "5": self.item("Club", (), ("subscription",))}})
        self.write("cache/prod/account/vecchio/library-cache.json", {"items": []})
        os.utime(os.path.join(self.folder, "cache/prod/account/vecchio/library-cache.json"), (1, 1))
        self.write("cache/prod/account/nuovo/library-cache.json", {"items": [
            {"appId": {"namespaceId": "n", "itemId": key, "appName": f"app{key}"}, "owned": True}
            for key in "12345"] + [{"appId": None}, "rotto"]})
        self.write("cache/prod/account/nuovo/playtime-cache.json",
                   {"items": [{"artifactId": "app1", "totalTime": 5400}]})
        self.write("last-played.json", {"nuovo": {"n:1:app1": "2026-12-01T10:00:00.000Z"}})
        self.write("cache/disk-size-cache.json", {"entries": [{"app_id": {"appName": "app1"}, "bytes": 42.0}]})

    def test_only_pc_games_of_the_last_account_are_listed(self):
        games = epic_local.owned_games(self.folder)
        self.assertEqual([(game["name"], game["appid"], game["catalog_item_id"]) for game in games],
                         [("alfa", "app2", "2"), ("Zeta", "app1", "1")])
        self.assertEqual(games[1]["cover_url"], "https://x/Zeta.jpg")

    def test_installed_games_get_title_cover_and_hours(self):
        self.write("installations.jsonl", json.dumps({
            "installationId": "i", "complete": True, "dir": os.path.join(self.folder, "zetagame"),
            "namespace": "n", "itemId": "1", "artifactId": "app1"}))
        with patch.object(scanner, "_epic_data_dir", return_value=self.folder), \
             patch.dict(os.environ, PROGRAMDATA=self.folder):
            game, = scanner.scan_epic_games()
        self.assertEqual((game["name"], game["poster_url"], game["store_hours"], game["size_bytes"]),
                         ("Zeta", "https://x/Zeta.jpg", 1.5, 42))
        self.assertGreater(game["last_played"], 0)

    def test_broken_or_missing_files_are_an_empty_library(self):
        self.write("cache/prod/catalog-cache.json", "{")
        self.assertEqual(epic_local.owned_games(self.folder), [])
        self.assertFalse(epic_local.available(os.path.join(self.folder, "manca")))
        self.assertIsNone(epic_local.details(self.folder)("n", "1", "app1")["name"])

    def test_library_needs_no_account_when_the_client_is_installed(self):
        with patch.object(scanner, "_epic_data_dir", return_value=self.folder), \
             patch.object(epic_account, "is_connected", return_value=False), \
             patch.object(epic_account, "get_owned_games") as account, \
             patch.object(scanner, "scan_epic_games", return_value=[{"app_name": "n:1:app1"}]), \
             patch.object(scanner, "_detect_epic_exe", return_value="/usr/bin/epic"), \
             patch.object(server, "_open_uri") as open_uri:
            result = server.epic_library()
            self.assertTrue(server.epic_library_status()["connected"])
            server.epic_library_install({"appid": "app2"})
        account.assert_not_called()
        self.assertEqual([game["appid"] for game in result["games"]], ["app2"])
        open_uri.assert_called_once_with("com.epicgames.launcher://apps/n%3A2%3Aapp2?action=install")

    @unittest.skipIf(os.name == "nt", "su Windows protegge DPAPI")
    def test_tokens_are_readable_only_by_the_user(self):
        path = os.path.join(self.folder, "token")
        with patch.object(epic_account, "_TOKEN_FILE", path):
            epic_account._save_tokens({"access_token": "x"})
            self.assertEqual(epic_account._load_tokens(), {"access_token": "x"})
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)


class SteamTests(Files):
    def setUp(self):
        super().setUp()
        packages = b"".join(
            b"\x00appids\x00" + b"".join(b"\x02%d\x00" % index + struct.pack("<I", appid)
                                         for index, appid in enumerate(group)) + b"\x08"
            for group in ((10, 20), (8, 30, 250820), ()))
        self.write("appcache/packageinfo.vdf", b"\x28\x55\x56\x06" + packages)
        for appid in (10, 20, 30, 99, 250820):      # 99 e' nella libreria ma non fra le licenze
            self.write(f"appcache/librarycache/{appid}/header.jpg", "")
        self.write("userdata/1/config/localconfig.vdf", '''"UserLocalConfigStore"
{
\t"Software"
\t{
\t\t"apps"
\t\t{
\t\t\t"10"
\t\t\t{
\t\t\t\t"cloud"
\t\t\t\t{
\t\t\t\t\t"Playtime"\t\t"999"
\t\t\t\t}
\t\t\t\t"LastPlayed"\t\t"1700000000"
\t\t\t\t"Playtime"\t\t"90"
\t\t\t}
\t\t\t"20"
\t\t\t{
\t\t\t}
\t\t}
\t}
}
''')
        hashed = "a" * 40 + "/library_capsule_2x.jpg"
        self.catalog = {"response": {"store_items": [
            {"appid": 10, "success": 1, "type": 0, "name": "Gioco",
             "assets": {"library_capsule_2x": hashed, "library_hero": "library_hero.jpg"}},
            {"appid": 20, "success": 1, "type": 4, "name": "DLC"}, {"id": 30, "success": 15}]}}

    def test_owned_games_come_from_licences_and_the_public_catalog(self):
        self.assertEqual(steam_local.owned_ids(self.folder), {"10", "20", "30"})
        answer = SimpleNamespace(raise_for_status=lambda: None, json=lambda: self.catalog)
        with patch.object(steam_local.requests, "get", return_value=answer) as get:
            games = steam_local.owned_games(self.folder)
            steam_local.owned_games(self.folder)
        get.assert_called_once()        # anche chi non e' un gioco resta in cache
        self.assertEqual(json.loads(get.call_args.kwargs["params"]["input_json"])["ids"],
                         [{"appid": 10}, {"appid": 20}, {"appid": 30}])
        self.assertEqual(games, [{
            "appid": 10, "name": "Gioco", "playtime_forever": 90,
            "cover_url": steam_local._IMAGES + "10/" + "a" * 40 + "/library_capsule_2x.jpg"}])

    def test_activity_ignores_nested_blocks(self):
        self.assertEqual(steam_local.activity(self.folder), {"10": (90, 1700000000), "20": (0, 0)})
        self.assertEqual(steam_local.activity(self.folder + "/manca"), {})

    def test_server_uses_the_client_when_no_key_is_saved(self):
        with patch.object(server, "load_data", return_value={}), \
             patch.object(server, "_steam_folder", return_value=self.folder), \
             patch.object(steam_local, "owned_games", return_value=[{"appid": 10}]) as local:
            self.assertEqual(server._steam_owned_games(), [{"appid": 10}])
            self.assertTrue(server._store_libraries({})["steam_library_enabled"])
        local.assert_called_once_with(self.folder)
        with patch.object(server, "load_data", return_value={}), \
             patch.object(server, "_steam_folder", return_value=None):
            with self.assertRaises(server.HTTPException):
                server._steam_owned_games()

    def test_hours_are_the_highest_between_store_and_launcher(self):
        games = [{"id": "steam_1", "name": "A", "store_hours": 5}, {"id": "steam_2", "name": "B", "store_hours": 1}]
        with patch.object(server, "cached_games", games), \
             patch.object(server, "load_data", return_value={"playtime": {"steam_1": 2, "steam_2": 3}}):
            self.assertEqual([game["hours"] for game in server.get_games()["games"]], [5, 3])


def licence(product, parent=None, **values):
    return {"productId": product, "status": "Active", "isTrial": False, "sharingSource": "None",
            "endDate": "2099-01-01T00:00:00Z", "satisfiedByProductId": parent, "special": False,
            "isPositron": False, **values}


@unittest.skipUnless(sys.platform.startswith("linux"), "Nexus esiste solo su Linux")
class XboxTests(Files):
    PLAN = "CFQ7TTC0KGQ8"
    A, B, C, D, E = (f"AAA00000000{number}" for number in range(1, 6))

    def setUp(self):
        super().setUp()
        self.active = "b" * 64
        self.profile = Path(self.folder)
        self.answer = self.write("answer.json", {})
        os.chmod(self.write("nexus-backends/current.json", {"schema": 1, "active": self.active}), 0o600)
        program = self.write(f"nexus-backends/{self.active}/xodus-cli",
                             f'#!/bin/sh\nenv > "{self.folder}/env"\necho "$*" > "{self.folder}/arguments"\n'
                             f'cat "{self.answer}"\n')
        os.chmod(program, 0o700)
        for name, value in (("_nexus_profile_dir", self.profile), ("nexus_launcher", "/usr/bin/nexus-launcher")):
            item = patch.object(scanner, name, return_value=value)
            item.start()
            self.addCleanup(item.stop)

    def ask(self, *rows):
        self.write("answer.json", {"schema": 1, "account": "privato", "entitlements": list(rows)})
        return xbox_library._ask()

    def test_command_is_read_only_and_sees_only_the_nexus_profile(self):
        self.write(".nexus-store-market-v1", "GB")
        self.assertTrue(xbox_library.available())
        with patch.dict(os.environ, SEGRETO="x"):
            self.assertEqual(self.ask(licence(self.A)), {self.A: False})
        arguments = (self.profile / "arguments").read_text().split()
        self.assertEqual(arguments[4:], ["library", "--json", "--market", "GB", "--read-only",
                                         "--include-pc-game-pass"])
        environment = (self.profile / "env").read_text()
        self.assertNotIn("SEGRETO", environment)
        self.assertIn(f"HOME={self.folder}/portable-sdk/sdk/home", environment)

    def test_only_valid_licences_count_and_game_pass_is_marked(self):
        found = self.ask(
            licence(self.PLAN), licence(self.A), licence(self.B, self.PLAN), licence(self.C, self.D),
            licence(self.D, status="Expired"), licence(self.E, endDate="2020-01-01T00:00:00Z"),
            licence("AAA000000006", isTrial=True), licence("AAA000000007", special=True),
            licence("AAA000000008", "AAA000000009"), licence("AAA000000009", "AAA000000008"), None)
        self.assertEqual(found, {self.A: False, self.B: True})

    def test_expired_sign_in_is_explained(self):
        self.write("answer.json", {"schema": 1, "state": "needs-profile-lease"})
        with self.assertRaisesRegex(xbox_library.XboxError, "rinnovare"):
            xbox_library._ask()
        os.chmod(self.profile / "nexus-backends" / self.active / "xodus-cli", 0o777)    # modificabile da altri
        self.assertFalse(xbox_library.available())

    def test_library_hides_installed_games_and_nexus_installs(self):
        names = {self.A: {"name": "Zeta", "cover": "c"}, self.B: {"name": "alfa", "cover": None}}
        self.write("answer.json", {"entitlements": [licence(self.A), licence(self.B), licence(self.C)]})
        with patch.object(store, "ms_games", return_value=names) as catalog, \
             patch.object(scanner, "scan_nexus_games", return_value=[{"nexus_products": [self.A]}]), \
             patch.object(server.nexus_core, "available", return_value=False), \
             patch.object(server.host, "popen") as popen:
            result = server.xbox_games()
            server.xbox_games()
            server.xbox_install({"appid": self.B})
            with self.assertRaises(server.HTTPException):
                server.xbox_install({"appid": "--profile"})
        catalog.assert_called_once()
        self.assertEqual([(game["name"], game["game_pass"]) for game in result["games"]], [("alfa", False)])
        self.assertEqual(result["owned_total"], 2)
        popen.assert_called_once_with(["/usr/bin/nexus-launcher", "--open-product", self.B], close_fds=True)

    def test_catalog_keeps_games_that_run_on_pc(self):
        def product(key, title, platform=None, parts=(), kind="Game"):
            packages = [{"PackageFormat": "MSIXVC", "PlatformDependencies": [{"PlatformName": platform}]}]
            return {"ProductId": key, "ProductType": kind, "LocalizedProperties": [{"ProductTitle": title}],
                    "DisplaySkuAvailabilities": [{"Sku": {"SkuType": "full", "Properties": {
                        "Packages": packages if platform else [],
                        "BundledSkus": [{"BigId": part} for part in parts]}}}]}
        products = {self.A: product(self.A, "PC", "Windows.Desktop"),
                    self.B: product(self.B, "Console", "Windows.Xbox"),
                    self.C: product(self.C, "Edizione", parts=[self.A]),
                    self.D: product(self.D, "Contenuto", "Windows.Desktop", kind="Durable")}
        with patch.object(store, "_get", side_effect=lambda _url, params: {
                "Products": [products[key] for key in params["bigIds"].split(",")]}):
            found = store.ms_games(sorted(products), store.make_opts({}))
        self.assertEqual({key: game["name"] for key, game in found.items()}, {self.A: "PC", self.C: "Edizione"})


class XboxWindowsTests(Files):
    def test_package_name_is_the_one_windows_uses(self):
        self.assertEqual(scanner._xbox_family_name(
            "Microsoft.X", "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US"),
            "Microsoft.X_8wekyb3d8bbwe")

    def test_games_of_the_xbox_app_are_found(self):
        self.write("Halo/Content/MicrosoftGame.config", '''<Game configVersion="1">
<Identity Name="Microsoft.Halo" Publisher="CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US"/>
<ExecutableList><Executable Name="Halo.exe" Id="HaloGame"/></ExecutableList>
<ShellVisuals DefaultDisplayName="ms-resource:Title"/><StoreId>9PP5G1F0C2B6</StoreId></Game>''')
        self.write("Rotto/Content/MicrosoftGame.config", "<Game>")
        with patch.object(scanner, "_xbox_folders", return_value=[self.folder]), \
             patch.object(scanner.sys, "platform", "win32"):
            game, = scanner.scan_xbox_games()
        self.assertEqual((game["name"], game["launch_cmd"], game["nexus_products"]),
                         ("Halo", "shell:appsFolder\\Microsoft.Halo_8wekyb3d8bbwe!HaloGame", ["9PP5G1F0C2B6"]))


if __name__ == "__main__":
    unittest.main()
