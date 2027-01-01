import json
import os
import re
import struct
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

import installs
import launch_options
import scanner
import server
import steam_appinfo

GB = 1024 ** 3
Usage = namedtuple("Usage", "total used free")


def appinfo(apps):
    """Un file della cache di Steam, nella forma vera."""
    strings, data, index = [], b"", b""

    def key(name):
        if name not in strings:
            strings.append(name)
        return struct.pack("<I", strings.index(name))

    def block(values):
        out = b""
        for name, value in values.items():
            if isinstance(value, dict):
                out += b"\0" + key(name) + block(value)
            elif isinstance(value, int):
                out += b"\7" + key(name) + struct.pack("<Q", value)
            else:
                out += b"\1" + key(name) + value.encode() + b"\0"
        return out + b"\x08"
    for appid, values in apps.items():
        record = b"h" * 20 + block({"appinfo": values})
        index += struct.pack("<3I", appid, len(data), len(record)).ljust(80, b"\0")
        data += record
    texts = b"".join(text.encode() + b"\0" for text in strings)
    header = struct.pack("<9I", 0x0756442A, 1, 0, 256, len(apps), len(index), len(strings),
                         len(texts), len(data))
    return header + b"\0" * 8 + index + texts + data


def depot(size, download, **more):
    return {**more, "manifests": {"public": {"gid": "1", "size": str(size), "download": str(download)}}}


GAME = {"common": {"name": "Gioco: Uno", "type": "game", "oslist": "windows,linux"},
        "config": {"installdir": "Gioco Uno"},
        "depots": {"1": depot(6 * GB, 3 * GB, config={"oslist": "linux"}),
                   "2": depot(9 * GB, 9 * GB, config={"oslist": "windows"}),
                   "3": depot(1 * GB, 1 * GB),
                   "4": depot(5 * GB, 5 * GB, dlcappid="99"),
                   "5": depot(5 * GB, 5 * GB, config={"language": "french"}),
                   "branches": {"public": {"buildid": "1"}}}}


class Steam(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.steam = self.root / "Steam"
        (self.steam / "steamapps").mkdir(parents=True)
        (self.steam / "config").mkdir()
        self.disk = self.root / "dati"
        self.disk.mkdir()
        cache = self.steam / "appcache" / "appinfo"
        cache.mkdir(parents=True)
        (cache / "appinfo_00.vdf").write_bytes(appinfo({42: GAME, 7: {"common": {"name": "Niente"}}}))
        (cache / "appinfo_01.vdf").write_bytes(b"rotto")
        text = launch_options._render("libraryfolders", {
            "0": {"path": str(self.steam), "label": "", "apps": {}}}, 0) + "\n"
        for name in ("config", "steamapps"):
            (self.steam / name / "libraryfolders.vdf").write_text(text)
        self.events, self.open, self.playing = [], False, False
        self.free = {str(self.steam): 100 * GB, str(self.disk): 200 * GB}
        self.mounts = [
            {"target": "/", "device": "/dev/a", "fstype": "ext4", "options": "rw", "size": 500 * GB},
            {"target": str(self.disk), "device": "/dev/b", "fstype": "ext4", "options": "rw",
             "label": "Dati", "size": 500 * GB}]
        installs._requests.clear()
        installs._tracks.clear()
        installs._running.clear()
        installs._steam_started = 0.0
        for target, name, value in (
                (scanner, "get_steam_libraries", self.libraries),
                (scanner, "_detect_steam_exe", lambda: "/usr/bin/steam"),
                (scanner, "_epic_v2_installations_file", lambda: None),
                (scanner, "_nexus_profile_dir", lambda: None),
                (installs, "_mounts", lambda: self.mounts),
                (installs, "SYSTEM_MOUNTS", re.compile("/boot")),    # le prove stanno in /tmp
                (installs, "GATHER", 0), (installs, "SETTLE", 0),
                (installs.shutil, "disk_usage", self.usage),
                (installs.host, "popen", self.popen),
                (launch_options, "client_running", lambda _name: self.open),
                (launch_options, "steam_playing", lambda: self.playing),
                (launch_options, "need_closed", self.close)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def libraries(self):
        text = (self.steam / "steamapps" / "libraryfolders.vdf").read_text()
        roots = [entry for entry in (launch_options.vdf_get(text, ("libraryfolders", str(number), "path"))
                                     for number in range(3) if f'"{number}"\n' in text) if entry]
        return str(self.steam), [os.path.join(root, "steamapps") for root in roots]

    def usage(self, path):
        free = next(free for root, free in self.free.items() if str(path).startswith(root))
        return Usage(500 * GB, 500 * GB - free, free)

    def popen(self, command, **_options):
        self.events.append(command)
        self.open = True

    def close(self, store, allowed):
        self.assertEqual((store, allowed), ("steam", True))
        self.events.append("chiuso")
        self.open = False

    def ask(self, appid="42", name="Gioco: Uno", place=None):
        answer = installs.request(appid, name, place)
        if installs._worker:
            installs._worker.join(5)
        return answer

    def manifest(self, root=None, appid="42"):
        return Path(root or self.steam) / "steamapps" / f"appmanifest_{appid}.acf"

    def change(self, **values):
        base = {"appid": "42", "Universe": "1", "name": "Gioco: Uno", "StateFlags": "1026",
                "installdir": "Gioco Uno", "buildid": "0"}
        self.manifest().write_text(launch_options._render("AppState", {**base, **values}, 0))


class RequestTest(Steam):
    def test_sizes_count_only_what_steam_would_install(self):
        found = steam_appinfo.details(str(self.steam), ["42", "7", "1000"])
        self.assertEqual(found["42"], {"name": "Gioco: Uno", "folder": "Gioco Uno",
                                       "size": 7 * GB, "download": 4 * GB})
        self.assertEqual(found["7"]["size"], 0)
        self.assertNotIn("1000", found)
        self.assertEqual(steam_appinfo.details("/non/esiste", ["42"]), {})

    def test_single_disk_starts_at_once_with_steam_hidden(self):
        self.mounts.pop()
        self.assertIsNone(self.ask())
        values = installs._values(str(self.manifest()))
        self.assertEqual(values, {"appid": "42", "Universe": "1", "name": "Gioco: Uno",
                                  "StateFlags": "1026", "installdir": "Gioco Uno"})
        # Anche a Steam chiuso: puo' aver lasciato qualche processo.
        self.assertEqual(self.events, ["chiuso", ["/usr/bin/steam", "-silent"]])
        self.assertFalse(installs._requests)

    def test_open_steam_is_closed_first_and_comes_back_hidden(self):
        self.open = True
        self.ask(place=str(self.steam))
        self.assertEqual(self.events, ["chiuso", ["/usr/bin/steam", "-silent"]])
        self.assertTrue(self.manifest().exists())

    def test_more_disks_ask_where_and_the_new_one_becomes_a_library(self):
        answer = self.ask()
        self.assertEqual(answer["size"], 7 * GB)
        self.assertEqual([(place["id"], place["label"], place["main"]) for place in answer["places"]],
                         [(str(self.disk / "SteamLibrary"), "Dati", False), (str(self.steam), "", True)])
        self.assertEqual(self.events, [])
        root = str(self.disk / "SteamLibrary")
        self.ask(place=root)
        self.assertTrue(self.manifest(root).exists())
        for folder in ("config", "steamapps"):
            text = (self.steam / folder / "libraryfolders.vdf").read_text()
            self.assertEqual(launch_options.vdf_get(text, ("libraryfolders", "1", "path")), root)
            self.assertEqual(launch_options.vdf_get(text, ("libraryfolders", "0", "path")), str(self.steam))
        installs._add_library(str(self.steam), root)        # la seconda volta non la ripete
        self.assertIsNone(launch_options.vdf_get(text, ("libraryfolders", "2", "path")))

    def test_unsuitable_disks_are_not_offered(self):
        self.assertEqual(len(installs.places()), 2)
        for change in ({"fstype": "ntfs3"}, {"options": "ro,relatime"}, {"size": GB}, {"device": "/dev/a"}):
            with self.subTest(change):
                before = dict(self.mounts[1])
                self.mounts[1].update(change)
                self.assertEqual(len(installs.places()), 1)
                self.mounts[1] = before

    def test_refusals(self):
        self.free = dict.fromkeys(self.free, GB)
        with self.assertRaisesRegex(installs.InstallError, "space"):
            self.ask(place=str(self.steam))
        self.free = dict.fromkeys(self.free, 100 * GB)
        with self.assertRaisesRegex(installs.InstallError, "failed"):
            self.ask(place="/etc")
        self.playing = True
        with self.assertRaisesRegex(installs.InstallError, "playing"):
            self.ask(place=str(self.steam))
        self.playing = False
        self.change()
        with self.assertRaisesRegex(installs.InstallError, "installed"):
            self.ask(place=str(self.steam))
        self.assertEqual(self.events, [])

    def test_steam_reopens_even_when_writing_fails(self):
        self.open = True
        with patch.object(installs, "_write_manifest", side_effect=OSError("disco")), \
                self.assertLogs(level="ERROR"):
            self.ask(place=str(self.steam))
        self.assertEqual(self.events[-1], ["/usr/bin/steam", "-silent"])
        self.assertEqual([(item["status"], item["reason"]) for item in installs.downloads()],
                         [("error", "failed")])
        installs.forget("42")
        self.assertEqual(installs.downloads(), [])


class ProgressTest(Steam):
    def read(self):
        for track in installs._tracks.values():
            track.next_walk = 0
        installs._running.clear()
        return installs.downloads()

    @patch.object(steam_appinfo, "details", lambda *_: {})
    def test_cover_fills_with_what_is_on_disk_and_never_goes_back(self):
        self.open = True
        self.change(BytesToStage=str(1000 * 4096), BytesToDownload=str(1000 * 4096))
        first, = self.read()
        self.assertEqual((first["id"], first["status"], first["fraction"]), ("steam_42", "queued", 0))
        folder = self.steam / "steamapps" / "downloading" / "42" / "dati"
        folder.mkdir(parents=True)
        (folder / "a").write_bytes(b"x" * 400 * 4096)
        item, = self.read()
        self.assertEqual(item["status"], "downloading")
        self.assertAlmostEqual(item["fraction"], .4, delta=.02)
        (folder / "a").unlink()                         # Steam sposta i file nella cartella finale
        self.assertAlmostEqual(self.read()[0]["fraction"], .4, delta=.02)
        self.change(BytesToStage=str(1000 * 4096), BytesStaged=str(1000 * 4096))
        self.assertEqual(self.read()[0]["fraction"], .99)
        self.change(StateFlags="4")
        self.assertEqual(self.read(), [])
        self.assertFalse(installs._tracks)

    def test_states(self):
        self.change(BytesToStage="100")
        self.assertEqual((self.read()[0]["status"], self.read()[0]["reason"]), ("paused", "closed"))
        self.open = True
        self.change(StateFlags="1538", BytesToStage="100")
        self.assertEqual((self.read()[0]["status"], self.read()[0]["reason"]), ("paused", ""))
        self.change(UpdateResult="12", BytesToStage="100")
        self.assertEqual((self.read()[0]["status"], self.read()[0]["reason"]), ("error", "space"))

    def test_ignored_manifest_is_reported_and_can_be_dropped(self):
        installs._write_manifest(str(self.steam), "42", "Gioco: Uno", "Gioco Uno")
        self.open = True
        self.assertEqual(self.read()[0]["status"], "starting")
        installs._tracks["steam_42"].ignored_since -= installs.IGNORED + 1
        self.assertEqual((self.read()[0]["status"], self.read()[0]["reason"]), ("error", "ignored"))
        installs.forget("42")
        self.assertFalse(self.manifest().exists())
        self.change()                                   # riscritto da Steam: non e' piu' nostro
        installs.forget("42")
        self.assertTrue(self.manifest().exists())

    def test_updates_of_installed_games(self):
        self.open = True
        self.change(StateFlags="6", BytesToStage="100", BytesStaged="100", SizeOnDisk="5")
        item, = self.read()         # i byte sono quelli dell'aggiornamento precedente
        self.assertEqual((item["status"], item["update"], item["fraction"]), ("available", True, None))
        self.change(StateFlags="1030", BytesToStage="100", BytesStaged="40", SizeOnDisk="5")
        item, = self.read()
        self.assertEqual((item["update"], item["fraction"]), (True, .4))
        self.change(StateFlags="1026", BytesToStage="1000", BytesStaged="100", SizeOnDisk="5")
        item, = self.read()         # una fase nuova riparte dal suo totale
        self.assertEqual((item["update"], item["fraction"]), (True, .1))
        self.change(StateFlags="4", SizeOnDisk="5")
        self.assertEqual(self.read(), [])

    def test_small_first_phases_do_not_look_like_the_whole_game(self):
        self.open = True
        self.change(BytesToStage=str(GB), BytesStaged=str(GB))
        self.assertAlmostEqual(self.read()[0]["fraction"], 1 / 7, places=3)

    def test_tools_and_removed_games_are_not_downloads(self):
        self.change(name="Proton 11.0")
        self.assertEqual(self.read(), [])
        self.change(StateFlags="0")
        self.assertEqual(self.read(), [])

    def test_epic_progress_comes_from_its_records(self):
        epic = self.root / "epic"
        (epic / "cache" / "prod").mkdir(parents=True)
        games = self.root / "Games" / "Uno"
        games.mkdir(parents=True)
        (games / "a").write_bytes(b"x" * 100 * 4096)
        entry = {"installationId": "I", "complete": False, "dir": str(games), "namespace": "n",
                 "itemId": "i", "artifactId": "app", "pendingVersion": "2"}
        path = epic / "installations.jsonl"
        path.write_text("rotto\n" + json.dumps(entry) + "\n")
        (epic / "cache" / "prod" / "whole-build-size-cache.json").write_text(json.dumps(
            {"entries": {"n:i:app": {"installSize": 200 * 4096.0, "downloadSize": 10.0}}}))
        self.open = True
        installs._epic_names.clear()
        with patch.object(scanner, "_epic_v2_installations_file", return_value=str(path)):
            item, = self.read()
            self.assertEqual((item["id"], item["store"], item["appid"], item["name"], item["size"]),
                             ("epic_n:i:app", "epic", "app", "Uno", 10))
            self.assertAlmostEqual(item["fraction"], .5, delta=.02)
            with path.open("a") as file:
                file.write(json.dumps({**entry, "complete": True}) + "\n")
            self.assertEqual(self.read(), [])

    def test_nexus_jobs_have_no_percentage(self):
        profile = self.root / "nexus"
        profile.mkdir()
        (profile / ".nexus-waiting-installs-v1.json").write_text(json.dumps(
            {"schema": 1, "jobs": [{"productId": "AAA000000001", "title": "Uno"}, {"productId": "../x"}]}))
        self.open = True
        with patch.object(scanner, "_nexus_profile_dir", return_value=profile), \
                patch.object(installs.xbox_library, "known", return_value={"cover": "c"}):
            item, = self.read()
        self.assertEqual((item["id"], item["name"], item["cover"], item["status"], item["fraction"]),
                         ("xbox_AAA000000001", "Uno", "c", "downloading", None))


class UpdateCheckTest(Steam):
    def setUp(self):
        super().setUp()
        config = self.steam / "userdata" / "1" / "config"
        config.mkdir(parents=True)
        (config / "localconfig.vdf").write_text("")
        self.change(StateFlags="4")
        self.told = []
        for target, name, value in (
                (installs, "_checked", False), (scanner, "scan_epic_games", lambda: [{"id": "epic_1"}]),
                (scanner, "_detect_epic_exe", lambda: "/usr/bin/epic-games-launcher"),
                (installs, "before_hidden_start", lambda: self.told.append(len(self.events)))):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_steam_opens_hidden_once(self):
        self.assertEqual(installs.check_updates(False), ["steam"])
        self.assertEqual(self.events, [["/usr/bin/steam", "-silent"]])
        self.assertEqual(self.told, [0])        # l'overlay lo sa prima che si apra
        self.open = False
        self.assertEqual(installs.check_updates(True), [])

    def test_epic_needs_the_overlay(self):
        with patch.object(scanner, "_detect_steam_exe", return_value=None):
            self.assertEqual(installs.check_updates(True), ["epic"])
        self.assertEqual(self.events, [["/usr/bin/epic-games-launcher", "--autostart"]])

    def test_open_clients_and_empty_libraries_are_left_alone(self):
        self.open = True
        self.assertEqual(installs.check_updates(True), [])
        self.open, installs._checked = False, False
        self.manifest().unlink()
        self.assertEqual(installs.check_updates(False), [])
        self.assertEqual(self.events, [])

    def test_the_setting_turns_it_off(self):
        with patch.object(server, "load_data", return_value={"settings": {"update_check": False}}):
            self.assertEqual(server.check_game_updates(), {"opened": []})
        self.assertEqual(self.events, [])


@unittest.skipUnless(sys.platform.startswith("linux"), "solo Linux")
class RoutesTest(unittest.TestCase):
    def install(self, answer=None, error=None, **payload):
        with patch.object(server, "_steam_owned_games", return_value=[{"appid": 42, "name": "Uno"}]), \
                patch.object(scanner, "_detect_steam_exe", return_value="/usr/bin/steam"), \
                patch.object(installs, "request", return_value=answer, side_effect=error) as request, \
                patch.object(installs, "forget") as forget, patch.object(server, "_open_uri") as open_uri:
            try:
                return server.steam_library_install({"appid": "42", **payload}), request, forget, open_uri
            except server.HTTPException as exc:
                return exc, request, forget, open_uri

    def test_background_choice_and_official_window(self):
        result, request, _forget, open_uri = self.install()
        self.assertEqual(result, {"ok": True, "background": True})
        request.assert_called_once_with("42", "Uno", None)
        open_uri.assert_not_called()
        result = self.install({"size": 1, "places": [1, 2]})[0]
        self.assertEqual(result, {"ok": False, "background": True, "size": 1, "places": [1, 2]})
        self.install(place="/mnt/x")[1].assert_called_once_with("42", "Uno", "/mnt/x")
        result, request, forget, open_uri = self.install(window=True)
        request.assert_not_called()
        forget.assert_called_once_with("42")
        open_uri.assert_called_once_with("steam://install/42")
        result = self.install(error=installs.InstallError("space"))[0]
        self.assertEqual((result.status_code, result.detail), (409, "space"))

    def test_actions(self):
        with patch.object(installs, "start_steam") as start, patch.object(installs, "forget") as forget, \
                patch.object(server, "_open_uri") as open_uri, patch.object(server.host, "popen") as popen, \
                patch.object(scanner, "_detect_epic_exe", return_value="/usr/bin/epic-games-launcher"):
            server.manage_install("resume", {"store": "steam"})
            start.assert_called_once_with()
            server.manage_install("forget", {"store": "steam", "appid": "42"})
            forget.assert_called_once_with("42")
            server.manage_install("open", {"store": "steam"})
            open_uri.assert_called_once_with("steam://open/downloads")
            server.manage_install("resume", {"store": "epic"})
            popen.assert_called_once_with(["/usr/bin/epic-games-launcher"], close_fds=True)
            for action, store in (("open", "altro"), ("cancella", "steam")):
                with self.assertRaises(server.HTTPException):
                    server.manage_install(action, {"store": store})


if __name__ == "__main__":
    unittest.main()
