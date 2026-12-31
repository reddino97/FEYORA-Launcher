"""FEYORA Legacy: gli stessi comandi dell'overlay, agganciati al desktop invece che a Gamescope."""
import mmap
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import discord_presence
import emulators_linux
import game_mode
import gamescope_media
import gamescope_view
import host
import legacy_frame
import legacy_overlay
import legacy_x11
import server
import session
from fake_gamescope import FakeGamescope

LEGACY = {"FEYORA_LEGACY": "1", "FEYORA_GAMESCOPE_SESSION": ""}


class FakeDesktop(FakeGamescope):
    """Un desktop finto: qui davanti ci va la finestra scelta, senza nascondere le altre."""

    def __init__(self):
        super().__init__()
        self.active, self.captured = 0, []

    def open(self, window, *arguments, **options):
        super().open(window, *arguments, **options)
        self.active = window

    def front(self):
        return self.active if self.active in self.windows else 0

    def opened(self):
        return [self.active, *(item for item in self.windows if item != self.active)
                ] if self.front() else list(self.windows)

    def pid(self, window):
        return self.windows[window]["pid"]

    def activate(self, window):
        self.active = window

    def capture(self, window, path):
        self.captured.append((window, path))


class DesktopWindowsTests(unittest.TestCase):
    def setUp(self):
        self.x11 = FakeDesktop()
        self.windows = legacy_x11.DesktopWindows(self.x11)
        self.x11.open(1, 10)
        self.windows.follow()
        self.x11.open(2, 20)
        self.windows.follow()

    def test_any_window_comes_to_the_front_and_stays_as_it_is(self):
        self.assertTrue(self.windows.show(1))
        self.assertEqual(self.x11.front(), 1)
        self.assertEqual([item for item, _pid in self.windows.known()], [1, 2])
        self.windows.restore()
        self.assertFalse(any(legacy_x11.Windows.OPACITY in item
                             for item in self.x11.windows.values()))
        self.assertFalse(self.windows.show(99))

    def test_never_takes_the_focus_from_a_wayland_program(self):
        self.x11.active = 0     # davanti c'e' una finestra che X11 non vede
        self.windows.base = 1
        self.windows.follow()
        self.x11.shut(2)
        self.windows.follow()
        self.assertEqual(self.x11.front(), 0)


class DesktopSystemTests(unittest.TestCase):
    LAUNCHER = 1

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "overlay_games.json")
        Path(self.path).write_text('{"Gioco": {"filter": "fsr", "sharpness": "high", "fps_limit": 30}}')
        self.frames = MagicMock(history=[16.0], output=None, drawn={})
        self.frames.read.return_value = (60.0, 16.6)
        self.marked = {20}
        for target, name, value in (
                (legacy_overlay.DesktopSystem, "_connect", FakeDesktop),
                (legacy_overlay.DesktopSystem, "_open_frames", lambda _self: self.frames),
                (legacy_overlay.DesktopSystem, "_steam_reaper",
                 staticmethod(lambda pid: "reaper" if pid == 30 else None)),
                (legacy_overlay.DesktopSystem, "_process_name", staticmethod(lambda _pid: "app")),
                (legacy_overlay.host, "has_environment", lambda pid, _text: pid in self.marked)):
            change = patch.object(target, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.system = legacy_overlay.DesktopSystem(self.LAUNCHER, self.path, self.path + ".p")
        self.screen = self.system.x11
        self.screen.open(10, self.LAUNCHER, "FEYORA")

    def test_a_program_of_the_desktop_is_never_the_game(self):
        self.screen.open(40, 40, "Documento importante")
        self.assertIsNone(self.system.game())
        self.assertEqual(self.system.loading_windows(), [])
        with self.assertRaises(legacy_overlay.GameSystem.close_game.__globals__["OverlayError"]):
            self.system.close_game()
        self.assertEqual(len(self.system.open_windows()), 2)    # ma ci si puo' passare

    def test_games_opened_by_feyora_or_steam_are_recognised(self):
        self.screen.open(20, 20, "Emulatore")
        self.assertEqual(self.system.game()["title"], "Emulatore")
        self.screen.shut(20)
        self.screen.open(30, 30, "Gioco di Steam")
        self.assertEqual(self.system.game()["title"], "Gioco di Steam")

    def test_what_opens_during_a_launch_is_the_game_even_from_another_client(self):
        self.screen.open(40, 40, "Gia' aperto")
        self.system.loading_windows()
        self.system.count_frames(True)
        self.screen.open(50, 50, "Gioco di Epic")
        self.assertEqual([item.window for item in self.system.loading_windows()], [50])
        self.system.count_frames(False)
        self.assertEqual(self.system.game()["title"], "Gioco di Epic")

    def test_a_game_left_behind_feyora_can_be_brought_forward(self):
        self.screen.open(20, 20, "Gioco")
        self.screen.activate(10)
        self.assertTrue(self.system.loading_windows()[0].hidden)
        self.system.show_game()
        self.assertFalse(self.system.loading_windows()[0].hidden)

    def test_only_the_game_in_front_is_counted(self):
        self.screen.open(20, 20, "Gioco")
        self.assertIsNone(self.system.osd_sample())
        self.system.next_osd("level")
        self.assertEqual(self.system.osd_sample().fps, 60.0)
        self.frames.watch.assert_called_with({20: 20}, 20)
        self.screen.activate(10)
        self.system.osd_sample()
        self.frames.watch.assert_called_with({}, 10)
        self.system.next_osd("level")
        self.system.next_osd("level")
        self.assertIsNone(self.system.osd_sample())
        self.frames.close.assert_called_once()

    def test_gamescope_is_never_asked_for_anything(self):
        self.screen.open(20, 20, "Gioco")
        with patch.object(legacy_overlay.GameSystem.screenshot.__globals__["screenshots"],
                          "folder", return_value=os.path.dirname(self.path)), \
                patch("gamescope_system._run") as run:
            self.system.watch()
            self.system.blur(True)
            path = self.system.screenshot()
            self.system.close()
        run.assert_not_called()
        self.assertEqual(self.screen.captured, [(20, path)])
        self.assertEqual(self.screen.values, {})    # nessuna proprieta' sullo schermo

    def test_nvidia_cards_report_through_their_driver(self):
        self.system._gpu = None
        answer = MagicMock(stdout="37, 61, 812, 2048\n")
        with patch.object(legacy_overlay.host, "which", return_value="/usr/bin/nvidia-smi"), \
                patch.object(legacy_overlay.host, "run", return_value=answer) as run:
            data = self.system.performance()
            self.system.performance()
            run.assert_called_once()
            self.assertEqual((data["gpu"], data["gpu_temp"], data["vram"]),
                             (37, 61, (812 * 2**20, 2048 * 2**20)))
            answer.stdout = "[N/A], 61, [N/A], [N/A]\n"
            self.assertEqual(self.system._nvidia(), {"gpu": None, "gpu_temp": 61, "vram": None})
            answer.stdout = "NVIDIA-SMI has failed\n"
            self.assertEqual(self.system._nvidia(), {})


class VirtualMouseTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        with patch.object(legacy_x11.os, "open", return_value=99), \
                patch.object(legacy_x11.fcntl, "ioctl"):
            self.mouse = legacy_x11.VirtualMouse()
        event = legacy_x11.VirtualMouse.EVENT
        for name, change in (("write", lambda _fd, data: self.sent.extend(
                event.unpack_from(data, at)[2:] for at in range(0, len(data), event.size))),):
            replaced = patch.object(legacy_x11.os, name, change)
            replaced.start()
            self.addCleanup(replaced.stop)

    def test_movement_clicks_and_wheel(self):
        self.mouse.move(3, -4)
        self.mouse.button(1, True)
        self.mouse.button(5, True)
        self.mouse.button(5, False)     # lo scatto e' uno solo
        self.assertEqual([item for item in self.sent if item != (0, 0, 0)],
                         [(2, 0, 3), (2, 1, -4), (1, 0x110, 1), (2, 8, -1)])

    def test_modifiers_are_held_around_the_key(self):
        with patch.object(legacy_x11.time, "sleep"):
            self.mouse.tap(18, 42, 100)
        self.assertEqual([item for item in self.sent if item != (0, 0, 0)],
                         [(1, 42, 1), (1, 100, 1), (1, 18, 1), (1, 18, 0), (1, 100, 0), (1, 42, 0)])


@patch.dict(os.environ, LEGACY)
class LegacySwitchTests(unittest.TestCase):
    def test_the_overlay_is_a_window_and_game_mode_does_not_need_gamescope(self):
        self.assertTrue(session.has_overlay())
        with patch.object(game_mode.host, "which", side_effect=lambda name: name != "gamescope"):
            self.assertTrue(game_mode.available())
        with patch.object(game_mode.host, "which", side_effect=lambda name: name != "mutter"):
            self.assertFalse(game_mode.available())
        with patch.dict(os.environ, {"FEYORA_LEGACY": ""}):
            self.assertFalse(session.has_overlay())

    def test_games_start_without_gamescope(self):
        with patch.object(server.host, "popen") as popen, \
                patch.object(server.sys, "platform", "linux"):
            warning = server._start_game_process(["steam", "steam://rungameid/1"],
                                                 hud_enabled=True, steam_launch=True)
        self.assertIsNone(warning)
        self.assertEqual(popen.call_args.args[0], ["steam", "steam://rungameid/1"])
        self.assertTrue(emulators_linux._needs_x11(False))

    def test_only_what_feyora_starts_itself_gets_the_opengl_hook(self):
        with patch.object(server.host, "popen") as popen, \
                patch.object(server.sys, "platform", "linux"), \
                patch.object(legacy_frame, "preload", return_value={"LD_PRELOAD": "x"}):
            server._start_game_process(["emulatore"], hud_enabled=True)
            self.assertEqual(popen.call_args.kwargs["env"], {"LD_PRELOAD": "x"})
            for options in ({"steam_launch": True, "hud_enabled": True},
                            {"uri_launch": True, "hud_enabled": True}, {"hud_enabled": False}):
                server._start_game_process(["steam"], **options)
                self.assertNotIn("env", popen.call_args.kwargs)

    def test_flatpak_marks_what_it_opens(self):
        with patch.object(host, "SANDBOXED", True):
            command = host.command(["steam"])
        self.assertIn("--env=FEYORA_LEGACY=1", command)
        self.assertIn("--env=WAYLAND_DISPLAY=", command)

    def test_programs_of_the_desktop_are_already_here(self):
        with patch.object(discord_presence, "running", return_value=True):
            self.assertEqual(discord_presence.place(), "here")
        with patch.object(gamescope_media.host, "has_environment", return_value=False):
            self.assertFalse(gamescope_media.MediaPlayers.on_desktop({"bus": "x"}))

    def test_what_only_gamescope_can_do_is_not_shown(self):
        labels = gamescope_view.LABELS["it"]
        shown = {tile.action for part in (gamescope_view._performance, gamescope_view._scaling)
                 for tile in part(labels, {"game": {"title": "Gioco"}})["tiles"]}
        self.assertTrue({"osd_level", "osd_position", "fps_limit", "power", "optiscaler"} <= shown)
        self.assertFalse({"vrr", "hdr", "fsr", "sharpness", "remember"} & shown)


class FakeGame:
    """Fa quello che fanno i ganci di frame_layer, ma da Python."""

    def __init__(self, name, width=1280, height=720, window=7, magic=legacy_frame.MAGIC):
        self.connection = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.connection.settimeout(2)
        self.connection.connect(f"\0{name}")
        self.connection.send(legacy_frame.HELLO.pack(magic, 1, window, 99, width, height, 0))
        self.memory = None
        _data, descriptors, _flags, _address = socket.recv_fds(self.connection, 1, 1)
        for descriptor in descriptors:
            self.memory = mmap.mmap(descriptor, 0)
            os.close(descriptor)

    def get(self, offset, kind="I"):
        return struct.unpack_from(f"<{kind}", self.memory, offset)[0]

    def set(self, offset, value):
        struct.pack_into("<I", self.memory, offset, value)

    def present(self, milliseconds=10.0):
        count = self.get(legacy_frame.PRESENTED)
        self.set(legacy_frame.TIMES + count % 256 * 4, int(milliseconds * 1000))
        self.set(legacy_frame.PRESENTED_AT, time.monotonic_ns() // 1_000_000 & 0xFFFFFFFF)
        self.set(legacy_frame.PRESENTED, count + 1)

    def picture(self, plane):
        place = legacy_frame.PLANES + plane * legacy_frame.PLANE_SIZE
        sequence, _opacity, _drawn, offset, capacity = struct.unpack_from("<5I", self.memory, place)
        x, y, width, height = struct.unpack_from(
            "<iiII", self.memory, place + legacy_frame.IMAGES + 16 * (sequence & 1))
        start = offset + capacity * (sequence & 1)
        return (x, y, width, height), self.memory[start:start + width * height * 4]


@unittest.skipUnless(sys.platform.startswith("linux"), "solo Linux")
class FrameServerTests(unittest.TestCase):
    def setUp(self):
        self.server = legacy_frame.FrameServer(f"feyora-prova-{os.getpid()}-{id(self)}")
        self.server.start(lambda window: 500 + window if window else 0)
        self.addCleanup(self.server.close)

    def join(self, *arguments, **options):
        game = FakeGame(self.server.name, *arguments, **options)
        self.addCleanup(game.connection.close)
        return game

    def wait(self, check):
        deadline = time.monotonic() + 2
        while not check() and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertTrue(check())

    def test_a_game_is_known_by_its_window_and_only_while_it_draws(self):
        game = self.join()
        self.assertIsNone(self.server.of(507))      # non ha ancora mostrato nulla
        game.present()
        self.assertEqual(self.server.of(507).size, (1280, 720))
        self.assertIsNone(self.server.of(99))
        game.set(legacy_frame.PRESENTED_AT, game.get(legacy_frame.PRESENTED_AT) - 1500)
        self.assertIsNone(self.server.of(507))      # fermo: ci pensa la finestra
        game.present()
        game.connection.close()
        self.wait(lambda: self.server.of(507) is None)

    def test_without_a_window_the_game_says_its_own_process(self):
        self.join(window=0).present()
        self.assertIsNotNone(self.server.of(99))

    def test_the_last_surface_of_a_process_wins(self):
        self.join(800, 600).present()
        self.join(1920, 1080).present()
        self.assertEqual(self.server.of(507).size, (1920, 1080))

    def test_strangers_and_absurd_sizes_are_refused(self):
        for options in ({"magic": 5}, {"width": 100}, {"height": 90000}):
            self.assertIsNone(self.join(**options).memory)
        self.join().present()       # e il server risponde ancora
        self.assertIsNotNone(self.server.of(507))

    def test_the_picture_arrives_whole_and_never_over_the_one_in_use(self):
        import cairo
        game = self.join()
        game.present()
        frame = self.server.of(507)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1280, 720)
        context = cairo.Context(surface)
        pictures = []
        for red in (1, 0):
            context.set_source_rgb(red, 0, 0)
            context.paint()
            frame.paint(legacy_frame.PANEL, surface, 0, 0, cairo.RectangleInt(100, 50, 30, 20))
            pictures.append(game.picture(legacy_frame.PANEL))
        self.assertEqual(pictures[0], ((100, 50, 30, 20), b"\x00\x00\xff\xff" * 600))
        self.assertEqual(pictures[1], ((100, 50, 30, 20), b"\x00\x00\x00\xff" * 600))
        # Fuori dallo schermo non si scrive nulla.
        frame.paint(legacy_frame.PANEL, surface, 1270, 0, cairo.RectangleInt(0, 0, 40, 10))
        self.assertEqual(game.picture(legacy_frame.PANEL)[0], (1270, 0, 10, 10))
        frame.paint(legacy_frame.COUNTER, surface, 0, 0, cairo.RectangleInt(0, 0, 1280, 720))
        self.assertEqual(game.picture(legacy_frame.COUNTER)[0], (0, 0, 640, 360))

    def test_a_game_that_does_not_show_the_hud_goes_back_to_the_window(self):
        import cairo
        for shows in (True, False):
            game = self.join()
            game.present()
            frame = self.server.of(507)
            frame.set_opacity(legacy_frame.PANEL, 1)
            frame.paint(legacy_frame.PANEL, cairo.ImageSurface(cairo.FORMAT_ARGB32, 9, 9), 0, 0,
                        cairo.RectangleInt(0, 0, 9, 9))
            if shows:
                game.set(legacy_frame.PLANES + legacy_frame.DRAWN, game.get(legacy_frame.PLANES))
            for _ in range(legacy_frame.STUCK_FRAMES):
                game.present()
            if shows:
                frame.check(legacy_frame.PANEL)
            else:
                with self.assertLogs(level="WARNING"):
                    frame.check(legacy_frame.PANEL)
            self.assertEqual(frame.alive(), shows)

    def test_frame_times_are_read_once_even_after_a_long_pause(self):
        game = self.join()
        game.present(8)
        game.present(12.5)
        frame = self.server.of(507)
        self.assertEqual(frame.times(), [8, 12.5])
        self.assertEqual(frame.times(), [])
        for _ in range(1000):
            game.present(5)
        self.assertEqual(set(frame.times()), {5})

    def test_the_limit_reaches_games_opened_before_and_after(self):
        before = self.join()
        self.server.set_fps_limit(40)
        self.assertEqual([game.get(legacy_frame.FPS_LIMIT) for game in (before, self.join())],
                         [40, 40])

    def test_a_capture_waits_for_frames_without_the_hud(self):
        game = self.join()
        game.present()
        with self.server.hidden(507):
            self.assertEqual(game.get(legacy_frame.HIDDEN), 1)
        self.assertEqual(game.get(legacy_frame.HIDDEN), 0)
        with self.server.hidden(12345):     # non collegato: si cattura subito
            pass

    def test_python_and_c_agree_on_the_layout(self):
        self.assertEqual(legacy_frame.PLANES + 2 * legacy_frame.PLANE_SIZE, 1160)
        self.assertIn("sizeof(struct feyora_header) == 1160",
                      (ROOT / "frame_layer/frame_shared.h").read_text(encoding="utf-8"))


class HookInstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "fonte").mkdir()
        for change in (patch.object(legacy_frame.paths, "USER_DIR", str(self.root / "dati/FEYORA")),
                       patch.dict(os.environ, {"FEYORA_FRAME_DIR": str(self.root / "fonte"),
                                               "FEYORA_FRAME": "", "LD_PRELOAD": "altro.so"})):
            change.start()
            self.addCleanup(change.stop)

    def test_without_compiled_hooks_nothing_changes(self):
        self.assertFalse(legacy_frame.install())
        self.assertIsNone(legacy_frame.preload(None))
        self.assertFalse((self.root / "dati").exists())
        legacy_frame.uninstall()

    def test_registers_only_what_exists_and_removes_it_at_the_end(self):
        for name in ("vulkan.64", "gl.64", "gl.32"):
            (self.root / f"fonte/libfeyora_frame_{name}.so").write_bytes(b"x")
        self.assertTrue(legacy_frame.install())
        folder = self.root / "dati/vulkan/implicit_layer.d"
        self.assertEqual([item.name for item in folder.iterdir()], ["feyora_frame.64.json"])
        layer = legacy_frame.json.loads((folder / "feyora_frame.64.json").read_text())["layer"]
        self.assertTrue(os.path.isfile(layer["library_path"]))
        self.assertTrue(layer["disable_environment"])
        libraries = [str(self.root / f"dati/FEYORA/frame/libfeyora_frame_gl.{bits}.so")
                     for bits in (64, 32)]
        self.assertEqual(legacy_frame.preload({"A": "1"}),
                         {"A": "1", "LD_PRELOAD": ":".join(libraries)})
        self.assertEqual(legacy_frame.preload()["LD_PRELOAD"], ":".join(["altro.so", *libraries]))
        with patch.dict(os.environ, {"FEYORA_FRAME": "0"}):
            self.assertIsNone(legacy_frame.preload(None))
        legacy_frame.uninstall()
        self.assertEqual(list(folder.iterdir()), [])

    @unittest.skipUnless(shutil.which("cc") and os.path.exists("/usr/include/vulkan/vk_layer.h"),
                         "serve un compilatore")
    def test_the_hooks_compile_without_warnings(self):
        subprocess.run([str(ROOT / "frame_layer/build.sh"), str(self.root / "fatti"), "64"],
                       check=True, env={**os.environ, "CFLAGS": "-Werror", "LD_PRELOAD": ""})
        for part, name in (("vulkan", "vkNegotiateLoaderLayerInterfaceVersion"),
                           ("gl", "glXSwapBuffers")):
            library = (self.root / f"fatti/libfeyora_frame_{part}.64.so").read_bytes()
            self.assertIn(name.encode(), library)


class PackageTests(unittest.TestCase):
    def test_flatpak_command_opens_feyora_directly(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder, "python3")
            fake.write_text('#!/bin/sh\necho "$@"\n')
            fake.chmod(0o755)
            found = subprocess.run(
                ["sh", str(ROOT / "packaging/flatpak/feyora.sh"), "--window"], text=True, check=True,
                capture_output=True, env={"PATH": f"{folder}:/usr/bin", "HOME": folder, **LEGACY})
        self.assertEqual(found.stdout.strip(), "/app/share/feyora/main.py --window")


if __name__ == "__main__":
    unittest.main()
