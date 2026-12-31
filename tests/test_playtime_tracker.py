import itertools
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import playtime_tracker as tracker


class MatcherTests(unittest.TestCase):
    def test_steam_game_is_found_through_the_reaper_and_not_the_client(self):
        matches = tracker.build_matcher({"category": "steam", "appid": "42"})
        self.assertTrue(matches("/steam/reaper", ["reaper", "SteamLaunch", "AppId=42", "--"]))
        self.assertFalse(matches("/steam/reaper", ["reaper", "SteamLaunch", "AppId=420", "--"]))
        self.assertFalse(matches("/usr/bin/steam", ["steam", "-silent", "-applaunch", "42"]))

    @unittest.skipIf(os.name == "nt", "percorsi POSIX")
    def test_install_folder_matches_native_and_proton_processes(self):
        matches = tracker.build_matcher(
            {"category": "epic", "install_path": "/home/u/Games/Foo"})
        self.assertTrue(matches("/home/u/Games/Foo/bin/foo", []))
        self.assertTrue(matches("/usr/bin/wine", ["Z:\\home\\u\\Games\\Foo\\foo.exe"]))
        self.assertFalse(matches("/home/u/Games/FooBar/foo", []))

    @unittest.skipIf(os.name == "nt", "percorsi POSIX")
    def test_custom_game_matches_only_its_executable(self):
        matches = tracker.build_matcher(
            {"source": "Custom", "launch_exe": "/usr/bin/foo", "install_path": "/usr/bin"})
        self.assertTrue(matches("/usr/bin/foo", []))
        self.assertTrue(matches("/usr/bin/bash", ["bash", "/usr/bin/foo"]))
        self.assertFalse(matches("/usr/bin/firefox", ["firefox"]))

    def test_unidentifiable_games_are_not_tracked(self):
        for path in ("", "/", os.path.expanduser("~")):
            self.assertIsNone(tracker.build_matcher({"category": "epic", "install_path": path}))


class WatchTests(unittest.TestCase):
    def play(self, intervals, stop_at=10_000):
        """intervals: periodi (inizio, fine) in cui il gioco e' in esecuzione."""
        now = [0]
        added = []

        def sleep(seconds):
            now[0] += seconds
            self.assertLess(now[0], stop_at, "la misurazione non termina")

        tracker._watch(None, added.append,
                       lambda _m: any(a <= now[0] < b for a, b in intervals),
                       lambda: now[0], sleep)
        return sum(added)

    def test_counts_only_the_time_the_game_was_running(self):
        self.assertAlmostEqual(self.play([(30, 3630)]), 3600, delta=2 * tracker.POLL_SECONDS)

    def test_short_gap_between_launcher_and_game_does_not_end_the_session(self):
        self.assertAlmostEqual(self.play([(0, 100), (108, 600)]), 600,
                               delta=2 * tracker.POLL_SECONDS)

    def test_game_that_never_starts_counts_nothing(self):
        self.assertEqual(self.play([]), 0)

    def test_running_game_is_known_and_changes_are_reported(self):
        changes, seen = [], []
        running = iter([False, True, True, *[False] * 10])
        with patch.object(tracker, "is_running", side_effect=lambda _m: next(running)), \
                patch.object(tracker.time, "sleep", side_effect=lambda _s: seen.append(
                    tracker.playing())), \
                patch.object(tracker.time, "monotonic", side_effect=itertools.count(0, 5)), \
                patch.object(tracker, "on_change", lambda: changes.append(tracker.playing())), \
                patch.object(tracker.threading, "Thread") as thread:
            thread.side_effect = lambda target, **_options: SimpleNamespace(start=target)
            self.assertTrue(tracker.track({"id": "a", "name": "Hades"}, cover="https://x/y.jpg",
                                          matcher=lambda *_args: True))
        self.assertIsNone(seen[0])
        self.assertEqual((seen[1]["name"], seen[1]["cover"]), ("Hades", "https://x/y.jpg"))
        self.assertEqual([game and game["name"] for game in changes], ["Hades", None])
        self.assertIsNone(tracker.playing())


if __name__ == "__main__":
    unittest.main()
