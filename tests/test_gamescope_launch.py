import collections
import unittest
from unittest.mock import MagicMock

import sys
if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("overlay Gamescope solo su Linux")

import gamescope_launch as launch
import launch_state
from gamescope_launch import LaunchWatch, LoadingWindow, QuietStart
from unittest.mock import patch

FEYORA, OTHER = 10, 11


class Screen:
    """Finestre e fotogrammi finti; davanti va l'ultima aperta che non sia nascosta."""

    def __init__(self):
        self.items, self.hidden, self.frames = {}, set(), collections.Counter()
        self.order, self.forced = [FEYORA], 0
        self.players = set()
        self.windows = MagicMock()
        self.windows.front.side_effect = self.front

    def open(self, window, big=True, client=False, player=False):
        self.items[window] = (big, client)
        self.players.add(window) if player else self.players.discard(window)
        self.order.insert(0, window)

    def shut(self, window):
        self.order.remove(window)
        del self.items[window]

    def front(self):
        return next(item for item in self.order if item not in self.hidden)

    def loading_windows(self, _everything=False):
        return [LoadingWindow(item, item * 100, *self.items[item], item in self.hidden,
                              item in self.players)
                for item in self.order if item != FEYORA]

    def count_frames(self, _active):
        return self.frames

    def show_window(self, window):
        self.hidden.discard(window)
        while self.front() != window:
            self.hidden.add(self.front())

    def show_launcher(self):
        self.show_window(FEYORA)


class LaunchWatchTests(unittest.TestCase):
    def setUp(self):
        self.screen, self.now, self.answers, self.reports = Screen(), 0.0, [], []
        self.waiting = []
        self.watch = LaunchWatch(self.screen, self.report, self.waiting.append, lambda: self.now)
        self.watch.begin()

    def report(self, sure):
        self.reports.append(sure)
        return self.answers.pop(0) if self.answers else True

    def run_for(self, seconds, fps=60):
        """Ritorna le finestre viste davanti, dopo ogni giro."""
        seen = set()
        for _ in range(round(seconds * 10)):
            self.now += 0.1
            self.screen.frames[self.screen.front() * 100] += fps // 10
            self.watch.tick()
            seen.add(self.screen.front())
        return seen

    def test_helper_windows_stay_behind_until_the_game_draws(self):
        self.screen.open(20, big=False)                 # finestra di avvio
        self.assertEqual(self.run_for(4), {FEYORA})
        self.screen.shut(20)
        self.screen.open(21, big=False)                 # anti-cheat
        self.assertEqual(self.run_for(6), {FEYORA})
        self.screen.open(22)                            # il gioco
        self.assertEqual(self.run_for(2), {22})
        self.assertEqual(self.reports, [])
        self.run_for(2)
        self.assertEqual(self.reports, [False])
        self.assertFalse(self.watch.active)

    def test_a_black_window_is_not_a_started_game(self):
        self.screen.open(22)
        self.run_for(15, fps=0)
        self.assertEqual(self.reports, [])
        self.run_for(4)
        self.assertEqual(len(self.reports), 1)

    def test_a_still_window_is_trusted_after_a_while(self):
        self.screen.open(22)
        self.run_for(launch.STILL_SECONDS + 1, fps=0)
        self.assertEqual(len(self.reports), 1)

    def test_a_launcher_that_closes_starts_the_wait_again(self):
        self.screen.open(22)
        self.run_for(2)
        self.screen.shut(22)
        self.run_for(10)
        self.assertEqual(self.reports, [])
        self.assertTrue(self.watch.active)

    def test_a_question_is_shown_after_a_while(self):
        self.screen.open(20, big=False)
        self.assertEqual(self.run_for(launch.HELPER_SECONDS - 1), {FEYORA})
        self.run_for(2)
        self.assertEqual(self.screen.front(), 20)
        self.assertEqual(self.reports, [])

    def test_clients_stay_behind_and_are_announced_once(self):
        for big in (True, False):
            with self.subTest(big=big):
                self.setUp()
                self.screen.open(20, big, client=True)
                self.assertEqual(self.run_for(60), {FEYORA})
                self.assertEqual((self.waiting, self.reports), ([20], []))
                self.screen.open(22)
                self.assertEqual(self.run_for(4), {22})
                self.assertEqual(self.reports, [False])

    def test_a_client_already_open_cannot_come_forward(self):
        self.watch.stop()
        self.screen.open(20, client=True)
        self.screen.show_launcher()
        self.watch.begin()
        self.screen.show_window(20)         # riceve la richiesta e si mette davanti
        self.assertEqual(self.run_for(30), {FEYORA})
        self.assertEqual(self.waiting, [])

    def test_a_client_never_covers_the_game_that_is_opening(self):
        self.screen.open(22)
        self.run_for(1)
        self.screen.open(20, client=True)
        self.assertEqual(self.run_for(1), {22})

    def test_the_user_can_leave_a_window_and_it_does_not_come_back(self):
        self.screen.open(20)                # un launcher sconosciuto, fermo
        self.assertEqual(self.run_for(3, fps=0), {20})
        self.screen.show_launcher()
        self.watch.chosen()
        self.assertEqual(self.run_for(60, fps=0), {FEYORA})
        self.screen.open(22)                # il gioco vero arriva lo stesso davanti
        self.assertEqual(self.run_for(4), {22})
        self.assertEqual(self.reports, [False])

    def test_the_user_can_open_the_client_to_answer(self):
        self.screen.open(20, client=True)
        self.run_for(12)
        self.screen.show_window(20)
        self.watch.chosen()
        self.assertEqual(self.run_for(60), {20})
        self.assertEqual(self.reports, [])

    def test_a_client_opened_on_purpose_is_a_program_like_any_other(self):
        self.watch.stop()
        self.watch.begin(app=True)
        self.screen.open(20, client=True)
        self.assertEqual(self.run_for(4), {20})
        self.assertEqual(self.reports, [False])

    def test_a_small_game_is_recognised_later(self):
        self.screen.open(20, big=False)
        self.run_for(launch.HELPER_SECONDS + launch.SMALL_STEADY_SECONDS - 1)
        self.assertEqual(self.reports, [])
        self.run_for(2)
        self.assertEqual(len(self.reports), 1)

    def test_a_window_that_grows_comes_to_the_front(self):
        self.screen.open(20, big=False)
        self.run_for(1)
        self.screen.items[20] = (True, False)
        self.run_for(.2)
        self.assertEqual(self.screen.front(), 20)

    def test_going_back_to_feyora_ends_the_wait(self):
        self.screen.open(22)
        self.run_for(1)
        self.screen.show_launcher()
        self.run_for(.1)
        self.assertEqual(self.reports, [True])

    def test_a_client_is_never_the_game(self):
        self.screen.open(22, client=True)
        self.run_for(40)
        self.assertEqual(self.reports, [])

    def test_a_refused_window_is_trusted_in_the_end(self):
        self.answers = [False] * 50
        self.screen.open(22)
        self.run_for(launch.DOUBT_SECONDS - 2)
        self.assertNotIn(True, self.reports)
        self.run_for(6)
        self.assertIn(True, self.reports)

    def test_windows_already_open_are_left_alone(self):
        self.watch.stop()
        self.screen.open(OTHER, big=False)
        self.watch.begin()
        self.assertEqual(self.run_for(3), {OTHER})


class QuietStartTests(unittest.TestCase):
    def setUp(self):
        self.screen, self.now = Screen(), 0.0
        self.quiet = QuietStart(self.screen, lambda: self.now)

    def tick(self, seconds=0.1):
        self.now += seconds
        self.quiet.tick()
        return self.screen.front()

    def test_client_windows_stay_behind_feyora(self):
        self.quiet.begin()
        self.screen.open(20, client=True)
        self.assertEqual(self.tick(), FEYORA)
        self.screen.open(21, big=False, client=True)
        self.assertEqual(self.tick(), FEYORA)
        self.tick(launch.QUIET_SECONDS)
        self.assertFalse(self.quiet.active)

    def test_the_game_or_the_window_in_use_stays_in_front(self):
        self.screen.open(OTHER)
        self.screen.open(12, client=True)       # un client gia' aperto, che si sta usando
        self.quiet.begin()
        self.assertEqual(self.tick(), 12)
        self.screen.shut(12)
        self.assertEqual(self.tick(), OTHER)
        self.screen.open(20, client=True)
        self.assertEqual(self.tick(), OTHER)

    def test_the_music_player_stays_behind_the_game(self):
        self.quiet = QuietStart(self.screen, lambda: self.now, music=True)
        self.screen.open(OTHER)
        self.quiet.begin()
        self.screen.open(20, big=False, player=True)        # spotify-launcher che si aggiorna
        self.assertEqual(self.tick(60), OTHER)
        self.screen.open(21)                    # Spotify, prima di dire chi e'
        self.assertEqual(self.tick(), 21)
        self.screen.players.add(21)
        self.assertEqual(self.tick(), OTHER)
        self.screen.open(30)                    # un altro gioco, aperto intanto
        self.assertEqual(self.tick(), 30)
        self.tick(launch.SETTLE_SECONDS)
        self.assertFalse(self.quiet.active)

    def test_a_player_already_in_use_is_not_pushed_back(self):
        self.quiet = QuietStart(self.screen, lambda: self.now, music=True)
        self.screen.open(20, player=True)
        self.quiet.begin()
        self.assertEqual(self.tick(), 20)

    def test_it_stops_when_the_user_asks_for_the_client(self):
        self.quiet.begin()
        self.quiet.stop()
        self.screen.open(20, client=True)
        self.assertEqual(self.tick(), 20)


class LaunchStateTests(unittest.TestCase):
    GAME = {"id": "steam_7", "appid": "7", "category": "steam"}

    def phase(self, playing):
        with patch.object(launch_state.playtime_tracker, "is_playing", return_value=playing):
            return launch_state.read()["phase"]

    def test_follows_the_process_until_it_draws(self):
        launch_state.begin(self.GAME)
        self.assertEqual([self.phase(False), self.phase(True)], ["starting", "open"])
        with patch.object(launch_state.playtime_tracker, "is_running", return_value=True):
            self.assertTrue(launch_state.started())
        self.assertEqual(self.phase(True), "started")

    def test_a_game_that_closes_early_is_over(self):
        launch_state.begin(self.GAME)
        self.phase(True)
        self.assertEqual(self.phase(False), "ended")

    def test_another_launcher_is_not_the_game(self):
        launch_state.begin(self.GAME)
        with patch.object(launch_state.playtime_tracker, "is_running", return_value=False):
            self.assertFalse(launch_state.started())
            self.assertEqual(self.phase(False), "starting")
            self.assertTrue(launch_state.started(sure=True))

    def test_a_program_without_a_known_process_is_trusted(self):
        launch_state.begin({"id": "x", "source": "Desktop"})
        self.assertTrue(launch_state.started())


if __name__ == "__main__":
    unittest.main()
