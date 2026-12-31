import array
import re
import sys
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import gamescope_sound
from gamescope_sound import SoundPlayer

ROOT = Path(__file__).resolve().parents[1]
SOUNDS = ROOT / "static" / "sounds"
STYLES = ("feyora", "console", "cinema", "arcade", "zen")


class FakeOutput:
    """Raccoglie i campioni al posto della scheda audio."""

    def __init__(self, rate):
        self.rate, self.data, self.closed = rate, array.array("h"), threading.Event()
        FakeOutput.opened.append(self)

    def write(self, data):
        self.data.frombytes(data)

    def close(self):
        self.closed.set()


class SoundFilesTests(unittest.TestCase):
    def test_every_style_has_every_sound(self):
        script = (ROOT / "static" / "sfx.js").read_text(encoding="utf-8")
        cues = re.findall(r"'([\w-]+)'", re.search(r"SOUND_CUES = \[(.*?)\]", script, re.S).group(1))
        overlay = (ROOT / "gamescope_overlay.py").read_text(encoding="utf-8")
        used = set(re.findall(r'_play\("(\w+)"', overlay)) | {"close", "off"}
        self.assertGreater(len(cues), 12)
        for style in STYLES:
            self.assertIn(f"'{style}'", script)
            for cue in {*cues, *used, "boot"}:
                with wave.open(str(SOUNDS / style / f"{cue}.wav")) as file:
                    self.assertEqual((file.getnchannels(), file.getsampwidth()), (1, 2))
                    samples = array.array("h", file.readframes(file.getnframes()))
                self.assertTrue(500 < max(map(abs, samples)) < 24000, (style, cue))
                self.assertLess(max(abs(samples[0]), abs(samples[-1])), 40, (style, cue))

    def test_launcher_only_asks_for_sounds_that_exist(self):
        script = (ROOT / "static" / "sfx.js").read_text(encoding="utf-8")
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for name in set(re.findall(r"'(play[A-Z]\w+)'", app)):
            self.assertRegex(script, rf"\n  {name}\(")


class SoundPlayerTests(unittest.TestCase):
    def setUp(self):
        FakeOutput.opened = []
        idle = patch.object(gamescope_sound, "IDLE_SECONDS", 0.05)
        idle.start()
        self.addCleanup(idle.stop)
        self.player = SoundPlayer(str(SOUNDS), FakeOutput)
        self.addCleanup(self.player.stop)

    def finished(self, count=1):
        for _ in range(200):
            if len(FakeOutput.opened) >= count:
                break
            threading.Event().wait(0.01)
        output = FakeOutput.opened[count - 1]
        self.assertTrue(output.closed.wait(3))
        return output

    def test_follows_the_launcher_settings(self):
        self.player.configure({"sfx_volume": 30, "sfx_style": "arcade"})
        self.assertEqual((self.player.enabled, self.player.volume, self.player.style),
                         (True, 0.3, "arcade"))
        self.player.configure({"sfx_style": "../../etc"})
        self.assertEqual((self.player.volume, self.player.style), (0.7, "feyora"))
        for silent in ({"sfx": False}, {"hud_sfx": False}, {"sfx_volume": 0}):
            self.player.configure(silent)
            self.player.play("select")
        self.assertEqual(FakeOutput.opened, [])

    def test_plays_at_the_chosen_volume_and_frees_the_device(self):
        with wave.open(str(SOUNDS / "feyora" / "select.wav")) as file:
            peak = max(map(abs, array.array("h", file.readframes(file.getnframes()))))
        self.player.configure({"sfx_volume": 50})
        self.player.play("select")
        output = self.finished()
        self.assertEqual(output.rate, 44100)
        self.assertAlmostEqual(max(map(abs, output.data)), peak / 2, delta=2)

    def test_a_missing_sound_or_device_is_not_an_error(self):
        with self.assertLogs(level="WARNING"):
            self.player.play("inesistente")
            self.player.play("move")
            self.finished()
        broken = SoundPlayer(str(SOUNDS), lambda _rate: (_ for _ in ()).throw(OSError("muto")))
        with self.assertLogs(level="WARNING") as log:
            broken.play("move")
            while not broken._retry_at:
                threading.Event().wait(0.01)
            broken.play("move")
            broken.stop()
        self.assertEqual(len(log.output), 1)

    def test_sound_returns_when_the_audio_server_does(self):
        answers = [OSError("scaduto")]

        def output(rate):
            if answers:
                raise answers.pop()
            return FakeOutput(rate)
        player = SoundPlayer(str(SOUNDS), output)
        self.addCleanup(player.stop)
        with patch.object(gamescope_sound, "RETRY_SECONDS", 0.05), self.assertLogs(level="WARNING"):
            player.play("move")
            while not player._retry_at:
                threading.Event().wait(0.01)
        threading.Event().wait(0.06)
        player.play("move")
        self.assertTrue(any(self.finished().data))


@unittest.skipUnless(sys.platform.startswith("linux"), "solo Linux")
class StartupSoundTests(unittest.TestCase):
    def test_overlay_does_not_list_itself_in_the_mixer(self):
        from gamescope_system import GameSystem
        volume = {"Props": [{"channelVolumes": [1.0], "mute": False}]}
        def node(name, media):
            return {"media.class": "Stream/Output/Audio", "application.name": name, "media.name": media}
        apps = GameSystem._playing_apps([(1, node("FEYORA", gamescope_sound.STREAM_NAME), volume),
                                         (2, node("Spotify", "brano"), volume)])
        self.assertEqual([app["name"] for app in apps], ["Spotify"])


if __name__ == "__main__":
    unittest.main()
