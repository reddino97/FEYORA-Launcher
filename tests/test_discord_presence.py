import json
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

import discord_presence as discord
import discord_relay

GAME = {"name": "Hades", "cover": "https://example.com/hades.jpg", "started": 1700000000.5}


class FakeDiscord:
    """Risponde come Discord sull'altro capo di una coppia di socket."""

    def __init__(self, accepts=lambda activity: True, refuse=False):
        self.accepts, self.refuse = accepts, refuse
        self.activities, self.handshake = [], None
        ours, self.channel = socket.socketpair()
        ours.settimeout(5)
        self.client_side = ours
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _read(self, size):
        data = b""
        while len(data) < size:
            part = self.channel.recv(size - len(data))
            if not part:
                raise EOFError
            data += part
        return data

    def message(self):
        kind, size = struct.unpack("<II", self._read(8))
        return kind, json.loads(self._read(size))

    def reply(self, kind, payload):
        data = json.dumps(payload).encode()
        packet = struct.pack("<II", kind, len(data)) + data
        self.channel.sendall(packet[:5])      # i messaggi possono arrivare a pezzi
        self.channel.sendall(packet[5:])

    def _serve(self):
        try:
            _kind, self.handshake = self.message()
            if self.refuse:
                self.reply(discord.CLOSE, {"code": 4000, "message": "Invalid Client ID"})
                return
            self.reply(discord.FRAME, {"cmd": "DISPATCH", "evt": "READY", "data": {"user": {
                "id": "123", "username": "tizio", "global_name": "Tizio", "avatar": "a_1f"}}})
            while True:
                _kind, request = self.message()
                activity = request["args"]["activity"]
                self.reply(discord.PING, {"n": 1})
                if self.message()[0] != discord.PONG:
                    return
                if activity and not self.accepts(activity):
                    self.reply(discord.FRAME, {"nonce": request["nonce"], "evt": "ERROR",
                                               "data": {"code": 4000, "message": "not allowed"}})
                    continue
                self.activities.append(activity)
                self.reply(discord.FRAME, {"nonce": request["nonce"], "evt": None, "data": {}})
        except (EOFError, OSError):
            pass

    def close(self):
        self.channel.shutdown(socket.SHUT_RDWR)
        self.channel.close()


@unittest.skipIf(os.name == "nt", "coppie di socket Unix")
class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.game, self.now, self.servers = None, 1000.0, []
        self.presence = discord.Presence(
            lambda: self.game, lambda: self.servers[-1].client_side if self.servers else None,
            lambda: self.now)
        self.addCleanup(self.presence._disconnect)

    def serve(self, **options):
        self.servers.append(FakeDiscord(**options))
        return self.servers[-1]

    def test_game_is_shown_and_removed(self):
        server = self.serve()
        self.presence.update()
        self.assertEqual(server.handshake, {"v": 1, "client_id": str(discord.APPLICATION_ID)})
        self.assertEqual(self.presence.user["name"], "Tizio")
        self.assertEqual(self.presence.user["avatar"],
                         "https://cdn.discordapp.com/avatars/123/a_1f.png?size=128")
        self.game = dict(GAME)
        self.presence.update()
        self.game = None
        self.presence.update()
        first, playing, last = server.activities
        self.assertIsNone(first)
        self.assertIsNone(last)
        self.assertEqual((playing["name"], playing["details"]), ("Hades", "Hades"))
        self.assertEqual(playing["timestamps"], {"start": 1700000000})
        self.assertEqual(playing["assets"]["large_image"], GAME["cover"])

    def test_unchanged_game_is_sent_again_only_after_a_while(self):
        server, self.game = self.serve(), dict(GAME)
        for _ in range(3):
            self.presence.update()
            self.now += 5
        self.assertEqual(len(server.activities), 1)
        self.presence.update()
        self.assertEqual(len(server.activities), 2)

    def test_older_clients_receive_only_the_fields_they_know(self):
        def accepts(activity):
            return not {"name", "status_display_type"} & set(activity)
        server, self.game = self.serve(accepts=accepts), dict(GAME)
        self.presence.update()
        self.assertEqual(server.activities[-1]["details"], "Hades")
        self.assertIn("assets", server.activities[-1])
        self.assertEqual(self.presence._level, 2)

    def test_refused_connection_is_reported_and_retried_after_a_minute(self):
        self.serve(refuse=True)
        self.presence.update()
        self.assertEqual(self.presence.error, "Invalid Client ID")
        self.assertIsNone(self.presence.user)
        server = self.serve()
        self.presence.update()
        self.assertIsNone(server.handshake)
        self.now += discord.REJECTED_SECONDS
        self.presence.update()
        self.assertEqual((self.presence.error, self.presence.user["name"]), ("", "Tizio"))

    def test_reconnects_when_discord_is_restarted(self):
        self.game = dict(GAME)
        self.serve()
        self.presence.update()
        self.servers.pop().close()
        self.now += discord.REFRESH_SECONDS
        self.presence.update()
        self.assertIsNone(self.presence.user)
        server = self.serve()
        self.presence.update()
        self.assertEqual(server.activities[-1]["details"], "Hades")

    def test_nothing_is_opened_until_enabled_and_disabling_disconnects(self):
        opened = threading.Event()
        server = FakeDiscord()

        def open_channel():
            opened.set()
            return server.client_side
        presence = discord.Presence(lambda: None, open_channel)
        presence.configure(False)
        self.assertIsNone(presence._thread)
        self.assertFalse(opened.is_set())
        presence.configure(True)
        self.assertTrue(opened.wait(3))
        presence.stop()
        self.assertIsNone(presence.user)
        server.thread.join(timeout=3)
        self.assertFalse(server.thread.is_alive())   # il collegamento e' stato chiuso

    def test_only_public_covers_are_sent(self):
        for cover in ("", None, "/covers/a.jpg", "http://127.0.0.1/a.jpg", "https://" + "a" * 300):
            for activity in discord.activities({**GAME, "cover": cover}):
                self.assertNotIn("assets", activity)
        self.assertEqual(len(discord.activities({**GAME, "name": "X" * 200})[0]["details"]), 128)
        self.assertEqual(discord.activities({**GAME, "name": "X"})[0]["details"], "X ")


@unittest.skipIf(os.name == "nt", "socket Unix")
class RelayTests(unittest.TestCase):
    def test_finds_the_socket_and_skips_a_dead_one(self):
        with tempfile.TemporaryDirectory() as folder:
            dead, alive = (os.path.join(folder, f"discord-ipc-{n}") for n in (0, 1))
            with socket.socket(socket.AF_UNIX) as closed:
                closed.bind(dead)
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(alive)
                server.listen()
                paths = [path for path in discord_relay.socket_paths({"XDG_RUNTIME_DIR": folder})
                         if path.startswith(folder)]
                self.assertEqual(paths[:2], [dead, alive])
                self.assertIn(f"{folder}/app/com.discordapp.Discord/discord-ipc-0", paths)
                found = discord_relay.connect(paths)
                self.assertIsNotNone(found)
                found.close()
            self.assertIsNone(discord_relay.connect([dead]))

    def test_sandbox_talks_through_the_relay_outside(self):
        with tempfile.TemporaryDirectory() as folder, \
                socket.socket(socket.AF_UNIX) as server:
            server.bind(os.path.join(folder, "discord-ipc-0"))
            server.listen()
            fake = FakeDiscord.__new__(FakeDiscord)
            fake.accepts, fake.refuse, fake.activities = (lambda _a: True), False, []

            def accept():
                fake.channel = server.accept()[0]
                fake._serve()
            thread = threading.Thread(target=accept, daemon=True)
            thread.start()
            environment = {**os.environ, "XDG_RUNTIME_DIR": folder}
            popen = discord.host.popen
            with patch.object(discord.host, "SANDBOXED", True), \
                    patch.object(discord, "running", return_value=True), \
                    patch.object(discord.host, "popen", side_effect=lambda command, **options:
                                 __import__("subprocess").Popen(
                                     [sys.executable, *command[1:]], env=environment, **options)):
                channel = discord._open_channel()
            self.assertIs(discord.host.popen, popen)
            with patch.object(discord.host, "pid", return_value=7):
                connection = discord.Connection(channel)
                connection.set_activity(discord.activities(GAME)[0])
            self.assertEqual(fake.activities[0]["name"], "Hades")
            connection.close()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())      # chiuso anche il socket di Discord


@unittest.skipUnless(sys.platform.startswith("linux"), "avvio su Linux")
class ClientTests(unittest.TestCase):
    def open(self, programs, minimized=False, code=0):
        with patch.object(discord.host, "which",
                          side_effect=lambda name: f"/usr/bin/{name}" if name in programs else None), \
                patch.object(discord.os.path, "lexists", return_value=False), \
                patch.object(discord.host, "run", return_value=MagicMock(
                    returncode=code, stderr="")) as run, \
                patch.object(discord.host, "popen") as popen:
            return discord.open_client(minimized), run, popen

    def test_opens_on_the_desktop_through_systemd(self):
        opened, run, popen = self.open({"discord", "systemd-run"}, minimized=True)
        self.assertTrue(opened)
        self.assertEqual(run.call_args.args[0][-2:], ["/usr/bin/discord", "--start-minimized"])
        popen.assert_not_called()

    def test_opens_directly_without_systemd(self):
        for programs, code in (({"discord"}, 0), ({"discord", "systemd-run"}, 1)):
            opened, _run, popen = self.open(programs, code=code)
            self.assertTrue(opened)
            self.assertEqual(popen.call_args.args[0], ["/usr/bin/discord"])

    @staticmethod
    def process(name, *command):
        return MagicMock(pid=1, info={"name": name}, **{"cmdline.return_value": list(command)})

    def test_place_is_read_from_our_own_option(self):
        ours = self.process("Discord", "discord", discord.MARK)
        other = self.process("Discord", "discord", "--type=gpu")
        game = self.process("gioco", discord.MARK)
        for found, expected in (([game], None), ([other], "desktop"), ([other, ours], "here")):
            with patch.object(discord.host.psutil, "process_iter", return_value=found):
                self.assertEqual(discord.place(), expected)

    def test_opens_here_on_an_address(self):
        with patch.object(discord, "client", return_value=("Discord", ["discord"])), \
                patch.object(discord.host, "popen") as popen:
            self.assertTrue(discord.open_here(discord.HOME))
            self.assertEqual(popen.call_args.args[0], [
                "discord", "--ozone-platform=x11", discord.MARK, "--url", "--", discord.HOME])

    def test_leaves_the_desktop_or_says_it_did_not(self):
        item = self.process("Discord")
        with patch.object(discord, "_processes", side_effect=[[item], [item], []]):
            self.assertTrue(discord.leave_desktop())
        item.terminate.assert_called_once_with()
        with patch.object(discord, "_processes", return_value=[item]):
            self.assertFalse(discord.leave_desktop(seconds=0))

    def test_missing_client_and_flatpak(self):
        self.assertFalse(self.open({"systemd-run"})[0])
        with patch.object(discord.host, "which", return_value=None), \
                patch.object(discord.os.path, "lexists",
                             side_effect=lambda path: path.endswith("com.discordapp.Discord")):
            self.assertEqual(discord.client(),
                             ("Discord", ["flatpak", "run", "com.discordapp.Discord"]))


if __name__ == "__main__":
    unittest.main()
