import json
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("overlay Gamescope solo su Linux")

try:
    import cairo
    from gi.repository import GLib
except ImportError:
    cairo = GLib = None

import gamescope_media as media

needs_gtk = unittest.skipUnless(cairo and GLib, "PyGObject non installato")

SPOTIFY, DECIBELS = ({"id": "spotify-launcher.desktop", "window": "spotify", "name": "Spotify"},
                     {"id": "org.gnome.Decibels.desktop", "window": "", "name": "Lettore audio"})


def png(folder, name="copertina.png", size=(30, 45)):
    path = os.path.join(folder, name)
    cairo.ImageSurface(cairo.FORMAT_RGB24, *size).write_to_png(path)
    return path


class InstalledPlayersTests(unittest.TestCase):
    def test_only_visible_music_players_are_listed(self):
        apps = {
            "spotify-launcher": "Name=Spotify (Launcher)\nStartupWMClass=Spotify\n"
                                "Categories=Audio;Music;Player;",
            "decibels": "Name=Decibels\nName[it]=Suoni\nCategories=AudioVideo;Audio;Player;",
            "pavucontrol": "Name=Volume\nCategories=AudioVideo;Audio;Mixer;",
            "video": "Name=Video\nCategories=AudioVideo;Video;Player;",
            "nascosto": "Name=N\nNoDisplay=true\nCategories=Music;",
            "azione": "Name=A\nCategories=Game;\n[Desktop Action x]\nCategories=Music;"}
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as shared:
            for folder in (home, shared):
                os.mkdir(f"{folder}/applications")
            for name, content in apps.items():
                with open(f"{shared}/applications/{name}.desktop", "w", encoding="utf-8") as file:
                    file.write("[Desktop Entry]\n" + content + "\n")
            with open(f"{home}/applications/decibels.desktop", "w", encoding="utf-8") as file:
                file.write("[Desktop Entry]\nHidden=true\n")   # l'utente l'ha nascosto
            players = media.MediaPlayers({}, MagicMock())
            with patch.dict(os.environ, XDG_DATA_HOME=home, XDG_DATA_DIRS=shared):
                self.assertEqual(players.installed(), [SPOTIFY])
                os.remove(f"{home}/applications/decibels.desktop")
                self.assertEqual(len(players.installed()), 1)
                self.assertEqual([item["name"] for item in players.installed(refresh=True)],
                                 ["Decibels", "Spotify"])


@needs_gtk
class PlayersTests(unittest.TestCase):
    def setUp(self):
        self.saved = MagicMock()
        self.players = media.MediaPlayers({}, self.saved)
        self.players._installed = [DECIBELS, SPOTIFY]
        self.buses = {}         # nome -> (identita', stato)
        self.calls = []
        call = patch.object(media, "_bus_call", side_effect=self.bus_call)
        run = patch.object(media, "_run")
        call.start(), self.addCleanup(call.stop)
        self.run_command = run.start()
        self.addCleanup(run.stop)

    def bus_call(self, name, _path, _interface, method, arguments=None):
        self.calls.append((name, method))
        if method == "ListNames":
            return [["org.freedesktop.DBus", *(f"{media.MPRIS}.{item}" for item in self.buses)]]
        if method == "GetAll":
            identity, state = self.buses[name.removeprefix(media.MPRIS + ".")]
            return [state if arguments.unpack()[0].endswith(".Player") else identity]
        return ()

    def add(self, bus, identity, entry, status="Paused", **metadata):
        self.buses[bus] = ({"Identity": identity, "DesktopEntry": entry, "CanRaise": True},
                           {"PlaybackStatus": status, "Position": 15_000_000,
                            "Metadata": metadata})

    def test_open_players_are_matched_with_the_installed_apps(self):
        self.add("chromium.instance20900", "Chrome", "google-chrome")
        self.add("spotify", "Spotify", "spotify", **{
            "xesam:title": "Sun", "xesam:artist": ["A", "B"], "mpris:length": 187_000_000})
        self.add("Decibels", "Decibels", "org.gnome.Decibels")
        players = self.players.open_players()
        self.assertEqual([(item["key"], item["dedicated"]) for item in players],
                         [("org.gnome.Decibels.desktop", True),
                          ("spotify-launcher.desktop", True), ("chromium", False)])
        spotify = players[1]
        self.assertEqual((spotify["title"], spotify["artist"], spotify["position"],
                          spotify["length"]), ("Sun", "A, B", 15.0, 187.0))

    def test_the_chosen_player_wins_over_the_one_that_is_playing(self):
        self.add("chromium.instance1", "Chrome", "google-chrome", "Playing")
        self.add("spotify", "Spotify", "spotify")
        self.assertEqual(self.players.current()["key"], "chromium")
        self.players.choose("spotify-launcher.desktop")
        self.saved.assert_called_once_with()
        self.run_command.assert_not_called()    # gia' aperto
        self.assertEqual(self.players.current()["name"], "Spotify")
        self.players.control("Next")
        self.assertEqual(self.calls[-1], (media.MPRIS + ".spotify", "Next"))
        del self.buses["spotify"]
        self.assertEqual(self.players.current()["key"], "chromium")

    def test_a_player_is_started_directly_so_it_stays_inside_gamescope(self):
        self.assertEqual(self.players.favourite(), SPOTIFY)
        with patch.object(media.desktop_apps, "command",
                          return_value=(["spotify-launcher"], None)), \
                patch.object(media.host, "popen") as popen:
            self.players.launch("spotify-launcher.desktop")
            self.assertEqual(popen.call_args.args, (["spotify-launcher"],))
            with self.assertRaisesRegex(media.OverlayError, "no_player_app"):
                self.players.launch("; rm.desktop")
        self.run_command.assert_not_called()        # niente systemd-run: e' il desktop

    def test_player_windows_are_recognised(self):
        self.assertTrue(self.players.owns("spotify\0spotify\0"))
        self.assertTrue(self.players.owns("org.gnome.Decibels\0org.gnome.Decibels\0"))
        self.assertFalse(self.players.owns("steam_app_1\0steam_app_1\0"))
        self.assertFalse(self.players.owns(""))

    def test_the_desktop_player_quits_politely_and_then_by_force(self):
        self.add("spotify", "Spotify", "spotify")
        self.buses["spotify"][0]["CanQuit"] = True
        found = self.players.find("spotify-launcher.desktop")
        gone = media.host.psutil.NoSuchProcess(7)
        process = MagicMock(pid=7)
        process.name.return_value = "spotify"
        with patch.object(media, "_process", return_value=7), patch.object(media.time, "sleep"), \
                patch.object(media.host.psutil, "Process", side_effect=[process, process, gone]):
            self.players.leave_desktop(found)
        self.assertEqual(self.calls[-1], (media.MPRIS + ".spotify", "Quit"))
        process.terminate.assert_not_called()
        with patch.object(media, "_process", return_value=7), patch.object(media.time, "sleep"), \
                patch.object(media.host.psutil, "Process", return_value=process), \
                self.assertRaisesRegex(media.OverlayError, "failed"):
            self.players.leave_desktop(found, 0.02)
        process.terminate.assert_called_with()

    def test_without_players_the_controls_fail_politely(self):
        with self.assertRaises(media.OverlayError) as error:
            self.players.control("Next")
        self.assertEqual(str(error.exception), "no_player")


@needs_gtk
class PictureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def test_cover_and_preview_have_the_expected_size(self):
        path = png(self.folder)
        for source in (path, f"file://{path}"):
            cover = media.load_picture(source)
            self.assertEqual((cover.get_width(), cover.get_height()),
                             (round(media.COVER_HEIGHT * 30 / 45), media.COVER_HEIGHT))
        preview = media.load_preview(png(self.folder, "schermo.png", (192, 108)))
        self.assertEqual((preview.get_width(), preview.get_height()), (480, 270))

    def test_window_icon_is_the_smallest_that_is_large_enough(self):
        def image(size, value):
            return [size, size, *[value] * size * size]
        values = [*image(16, 0xFF0000FF), *image(128, 0x80FF0000), *image(256, 0xFF00FF00)]
        icon = media.window_icon(values)
        self.assertEqual((icon.get_width(), bytes(icon.get_data()[:4])), (128, b"\0\0\x80\x80"))
        self.assertEqual(media.window_icon(values[:258 + 40]).get_width(), 16)     # troncata
        for broken in ([], [0, 0], [99999, 1, 5], [64]):
            self.assertIsNone(media.window_icon(broken))

    def test_loader_works_in_background_and_does_not_retry_failures(self):
        loader, ready = media.PictureLoader(), threading.Event()
        loader.on_ready = ready.set
        cover = png(self.folder)
        self.assertIsNone(loader.get(cover))
        self.assertTrue(ready.wait(5))
        self.assertIsNotNone(loader.get(cover))
        self.assertIsNone(loader.get(""))
        with patch.object(media, "load_picture", side_effect=OSError) as load:
            for _ in range(3):
                self.assertIsNone(loader.get("/manca.png"))
            for thread in threading.enumerate():
                if thread.name == "FeyoraOverlayPicture":
                    thread.join(5)
        load.assert_called_once_with("/manca.png")

    def test_only_local_files_and_https_are_read(self):
        for source in ("http://esempio.it/a.jpg", "ftp://esempio.it/a.jpg"):
            with self.assertRaises(ValueError):
                media._read(source)


class JsonTests(unittest.TestCase):
    def test_damaged_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.json")
            self.assertEqual(media.read_json(path), {})
            for content in ("{", "[]", ""):
                with open(path, "w", encoding="utf-8") as file:
                    file.write(content)
                self.assertEqual(media.read_json(path), {})
            media.write_json(path, {"è": 1})
            with open(path, encoding="utf-8") as file:
                self.assertEqual(json.load(file), {"è": 1})
            self.assertEqual(os.listdir(folder), ["a.json"])


if __name__ == "__main__":
    unittest.main()
