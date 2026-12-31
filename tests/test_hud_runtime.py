import ctypes
import json
import threading
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch, MagicMock

from hud_runtime import HudWorker
import discord_social


class WorkerTests(unittest.TestCase):
    def test_slow_action_does_not_block_submit_and_queue_is_bounded(self):
        started, release = threading.Event(), threading.Event()
        worker = HudWorker("test-hud", capacity=1)
        try:
            def slow():
                started.set()
                release.wait(2)
            self.assertTrue(worker.submit("slow", slow))
            self.assertTrue(started.wait(1))
            self.assertFalse(worker.submit("slow", slow))
            self.assertTrue(worker.submit("next", lambda: None))
            self.assertFalse(worker.submit("overflow", lambda: None))
        finally:
            release.set()
            worker.close(drain=True)

    def test_visibility_coalesces_to_latest_and_drains_on_shutdown(self):
        entered, release = threading.Event(), threading.Event()
        values = []
        worker = HudWorker("test-visibility", capacity=1)
        try:
            def initial():
                entered.set()
                release.wait(2)
                values.append(True)
            worker.submit("visible", initial, replace=True)
            self.assertTrue(entered.wait(1))
            worker.submit("visible", lambda: values.append(True), replace=True)
            worker.submit("visible", lambda: values.append(False), replace=True)
        finally:
            release.set()
            worker.close(drain=True)
        self.assertEqual(values, [True, False])
        self.assertFalse(worker.submit("late", lambda: None))

    def test_failed_background_work_does_not_kill_worker(self):
        worker = HudWorker("test-exception")
        done = threading.Event()
        with self.assertLogs(level="ERROR"):
            worker.submit("error", lambda: 1 / 0)
            worker.submit("next", done.set)
            worker.close(drain=True)
        self.assertTrue(done.is_set())


class DiscordTests(unittest.TestCase):
    def test_installed_build_uses_bundled_runtime_without_development_sdk(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "discord_bridge.dll").touch()
            (root / "discord_partner_sdk.dll").touch()
            with patch.object(discord_social, "LINUX", False), \
                 patch.object(discord_social.paths, "FROZEN", True), \
                 patch.object(discord_social.sys, "executable", str(root / "FEYORA.exe")), \
                 patch.object(discord_social, "_sdk_root", return_value=root / "missing-sdk"), \
                 patch.object(discord_social, "_enabled", return_value=True), \
                 patch.object(discord_social, "_BRIDGE", None), \
                 patch.object(discord_social, "_SDK_DLL_DIRECTORY", None), \
                 patch.object(discord_social.ctypes, "CDLL", return_value=MagicMock()) as load, \
                 patch.object(discord_social.os, "add_dll_directory", create=True) as directory:
                self.assertTrue(discord_social.available())
                load.assert_called_once_with(str(root / "discord_bridge.dll"))
                directory.assert_called_once_with(str(root))

    def test_small_response_does_not_allocate_two_megabytes(self):
        capacities = []
        def native(buffer, capacity):
            capacities.append(capacity)
            buffer.value = b'{"connected":false}'
            return len(buffer.value) + 1
        self.assertEqual(discord_social._read_json(native), {"connected": False})
        self.assertEqual(capacities, [8192])

    def test_growing_friend_list_retries_without_parsing_truncated_json(self):
        payload = json.dumps(["friend"] * 3000).encode()
        def native(buffer, capacity):
            ctypes.memmove(buffer, payload, min(len(payload), capacity - 1))
            return len(payload) + 1
        self.assertEqual(len(discord_social._read_json(native)), 3000)

    def test_oversized_native_response_is_rejected(self):
        with self.assertRaises(ValueError):
            discord_social._read_json(lambda *_: 3 * 1024 * 1024)

    def test_unopened_social_panel_does_not_start_sdk_callbacks(self):
        with patch.object(discord_social, "_load", return_value=object()), \
             patch.object(discord_social, "_STARTED", False), \
             patch.object(discord_social, "start") as start:
            self.assertEqual(discord_social.friends()["status"], "disconnected")
            start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
