import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import installs
import nexus_core
import paths

ONE, TWO = "AAA000000001", "AAA000000002"
FAKE = Path(__file__).with_name("fake_nexus.py")


@unittest.skipUnless(os.name == "posix", "solo Linux")
class NexusCoreTests(unittest.TestCase):
    """Il dialogo vero, con un Core finto al posto di Nexus."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.profile = self.home / "nexus" / "profile"
        (self.profile / "Games").mkdir(parents=True)
        self.launcher = self.home / "nexus-launcher"
        shutil.copy(FAKE, self.launcher)
        self.nexus_open, self.disk = False, "ext2/ext3"
        for target, name, value in (
                (paths, "DATA_DIR", str(self.home)),
                (nexus_core, "_program", lambda: (self.profile, str(self.launcher))),
                (nexus_core, "_disk_kind", lambda _path: self.disk),
                (nexus_core.Path, "home", classmethod(lambda _cls: self.home)),
                (nexus_core, "_wait_for_previous", lambda: None),
                (nexus_core, "_refused", False),
                (nexus_core.launch_options, "client_running", lambda _name: self.nexus_open),
                (nexus_core.xbox_library, "_market", lambda _profile: "IT"),
                (installs.xbox_library, "known", lambda _product: {"name": "Uno", "cover": "c"})):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.forget_everything)

    def forget_everything(self):
        nexus_core._wanted.clear()
        nexus_core.release()
        nexus_core._core, nexus_core._refused = None, False
        nexus_core._failed.clear()
        nexus_core._updates.clear()

    def state(self, **values):
        (self.profile / "fake.json").write_text(json.dumps(values))

    def asked(self):
        path = self.profile / "fake.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def wait(self, ready):
        for _ in range(100):
            found = installs._nexus_downloads()
            if ready(found):
                return found
            time.sleep(.05)
        self.fail(f"non arriva: {found}")

    def test_install_shows_progress_pauses_and_finishes(self):
        self.state(size=1000, step=10, stale=2)
        self.assertIsNone(nexus_core.install(ONE))
        item = self.wait(lambda found: found and found[0]["status"] == "downloading")[0]
        self.assertEqual((item["id"], item["appid"], item["name"], item["cover"], item["control"], item["can_pause"]),
                         (f"nexus_{ONE}-1", ONE, "Uno", "c", True, True))
        self.assertTrue(0 < item["fraction"] < 1)
        nexus_core.pause(ONE)
        self.assertEqual(self.wait(lambda found: found[0]["status"] == "paused")[0]["reason"], "")
        self.assertIn(ONE, json.loads((self.home / "nexus_downloads.json").read_text()))
        nexus_core.resume(ONE)
        self.wait(lambda found: not found)
        nexus_core._settle(nexus_core._core)
        self.assertEqual(json.loads((self.home / "nexus_downloads.json").read_text()), {})

    def test_game_launch_stops_the_download_which_then_resumes(self):
        self.state(size=1000, step=5)
        nexus_core.install(ONE)
        self.wait(lambda found: found and found[0]["status"] == "downloading")
        with patch.object(nexus_core, "_when_free"):
            self.assertTrue(nexus_core.release())
        item = installs._nexus_downloads()[0]
        self.assertEqual((item["status"], item["reason"], item["appid"]), ("paused", "held", ONE))
        self.assertIn(["shutdown", f"{ONE}-1"], self.asked())       # con la conferma che il Core vuole
        nexus_core._when_free(appears=0, pause=0)
        self.wait(lambda found: found and found[0]["status"] == "downloading")

    def test_restart_resumes_what_was_left(self):
        self.state(size=1000, step=5, downloads=[
            {"id": f"{ONE}-1", "productId": ONE, "status": "paused", "recovered": True, "title": "Uno", "kind": "install"}])
        (self.home / "nexus_downloads.json").write_text(json.dumps({ONE: f"{ONE}-1"}))
        nexus_core.start()
        self.wait(lambda found: found and found[0]["status"] == "downloading")

    def test_cancel_deletes_the_partial_files(self):
        self.state(size=1000, step=5)
        nexus_core.install(ONE)
        self.wait(lambda found: found and found[0]["status"] == "downloading")
        nexus_core.cancel(ONE)
        self.assertIn(["cancel-download", f"{ONE}-1", "delete-files", "visto"], self.asked())
        self.wait(lambda found: not found)

    def test_refusals_say_why(self):
        self.state(signed=False)
        with self.assertRaises(nexus_core.CoreError) as caught:
            nexus_core.install(ONE)
        self.assertEqual((str(caught.exception), caught.exception.window), ("signin", True))
        nexus_core.release()
        self.state(size=1000, free=1001)
        with self.assertRaises(nexus_core.CoreError) as caught:
            nexus_core.install(ONE)
        self.assertEqual((str(caught.exception), caught.exception.window), ("space", False))

    def test_open_nexus_keeps_the_command(self):
        self.nexus_open = True
        self.assertFalse(nexus_core.available())
        with self.assertRaises(nexus_core.CoreError) as caught:
            nexus_core.install(ONE)
        self.assertTrue(caught.exception.window)
        self.assertEqual(self.asked(), [])

    def test_another_protocol_falls_back_to_the_window(self):
        self.state(protocol="nexus-native-2")
        self.assertTrue(nexus_core.available())
        with self.assertRaises(nexus_core.CoreError) as caught:
            nexus_core.install(ONE)
        self.assertTrue(caught.exception.window)
        self.assertFalse(nexus_core.available())

    def test_btrfs_gets_a_library_that_survives_a_reboot(self):
        self.disk = "btrfs"
        self.assertIsNone(nexus_core.install(ONE))      # stesso disco: nessuna scelta da fare
        started = next(row for row in self.asked() if row[0] == "start-install")
        self.assertEqual(started[1]["libraryId"], "library-1")
        self.assertEqual([row[1] for row in self.asked() if row[0] == "add-game-library"],
                         [os.path.realpath(self.home / "Games" / "Xbox")])
        nexus_core.install(TWO)
        self.assertEqual(sum(row[0] == "add-game-library" for row in self.asked()), 1)

    def test_two_disks_ask_where(self):
        self.state(size=1000, libraries=[{"id": "library-1", "path": "/dev", "name": "Dati"}])
        choice = nexus_core.install(ONE)
        self.assertEqual([(place["id"], place["main"], place["label"]) for place in choice["places"]],
                         [("default", True, ""), ("library-1", False, "Dati")])
        self.assertFalse(any(row[0] == "start-install" for row in self.asked()))
        self.assertIsNone(nexus_core.install(ONE, "library-1"))

    def test_updates_wait_for_the_user(self):
        game = f"{TWO}-9"
        self.state(size=1000, step=5, games=[{"id": game, "title": "Due", "storeId": TWO}])
        nexus_core.find_updates()
        nexus_core.release()
        item = installs._nexus_downloads()[0]
        self.assertEqual((item["id"], item["appid"], item["status"], item["update"]),
                         (f"nexus_{game}", game, "available", True))
        nexus_core.update(game)
        self.wait(lambda found: [row["status"] for row in found] == ["downloading"])

    def test_failed_install_stays_until_dismissed(self):
        self.state(downloads=[{"id": f"{ONE}-1", "productId": ONE, "status": "failed", "title": "Uno"}])
        nexus_core._wanted[ONE] = f"{ONE}-1"
        nexus_core._settle(nexus_core._open())
        self.assertEqual([(row["status"], row["reason"]) for row in installs._nexus_downloads()], [("error", "xbox")])
        nexus_core.forget(ONE)
        self.assertEqual(installs._nexus_downloads(), [])


if __name__ == "__main__":
    unittest.main()
