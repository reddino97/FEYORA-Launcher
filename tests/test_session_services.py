import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("servizi della sessione solo su Linux")

import session_services as services


class HeardNotificationTests(unittest.TestCase):
    """Le righe di busctl, che ascolta le notifiche dirette al desktop."""

    @staticmethod
    def notify(title, text="", hints=None):
        return {"member": "Notify", "payload": {"type": "susssasa{sv}i", "data": [
            "Steam", 0, "", title, text, [], hints or {}, -1]}}

    def test_both_kinds_of_notification_are_understood(self):
        toast = services.heard_toast(self.notify("Finito", "<b>Hades</b>"))
        self.assertEqual((toast.title, toast.text), ("Finito", "Hades"))
        toast = services.heard_toast({"member": "AddNotification", "payload": {"data": [
            "org.x", "1", {"title": {"type": "s", "data": "Da GTK"}}]}})
        self.assertEqual((toast.title, toast.text), ("Da GTK", ""))

    def test_volume_bars_and_other_messages_are_ignored(self):
        bar = {"x-canonical-private-synchronous": {"type": "s", "data": "volume"}}
        for message in (self.notify("Volume", hints=bar), {}, {"member": "Notify"},
                        {"member": "AddNotification", "payload": {"data": ["a", "1", {}]}}):
            self.assertIsNone(services.heard_toast(message))

    def listen(self, banners):
        lines = "".join(json.dumps(item) + "\n" for item in (self.notify("Uno"), self.notify("Due")))
        shown, real = [], subprocess.Popen
        with patch.object(services.host, "popen", side_effect=lambda _command, **options: real(
                    ["printf", "%s", "rotta\n" + lines], **options)), \
                patch.object(services.host, "run", return_value=MagicMock(stdout=banners)), \
                self.assertLogs(level="ERROR"):        # la riga rotta non ferma le altre
            listener = services.NotificationListener(shown.append)
            listener._thread.join(5)
            listener.close()
        return [toast.title for toast in shown]

    def test_do_not_disturb_is_respected(self):
        self.assertEqual(self.listen(b"true\n"), ["Uno", "Due"])
        self.assertEqual(self.listen(b"false\n"), [])


class WhereServicesRunTests(unittest.TestCase):
    def started(self, **environment):
        names = ("Notifications", "NotificationListener", "MediaKeys", "PolkitAgent")
        clean = {"FEYORA_LEGACY": "", "FEYORA_GAMEMODE": "", "FEYORA_GAMESCOPE_SESSION": ""}
        overlay = MagicMock()
        overlay.system.run_as_admin = None
        with patch.dict(os.environ, {**clean, **environment}), patch.multiple(
                services, **{name: MagicMock(return_value=name) if name != "PolkitAgent" else
                             MagicMock(return_value=MagicMock(run="run", name=name)) for name in names}):
            found = services.start(overlay)
        return ([item for item in found if isinstance(item, str)], overlay.system.run_as_admin)

    def test_feyora_replaces_only_what_the_desktop_does_not_do(self):
        inside = {"FEYORA_GAMESCOPE_SESSION": "1"}
        self.assertEqual(self.started(**inside), (["NotificationListener"], None))
        self.assertEqual(self.started(**inside, FEYORA_GAMEMODE="1"),
                         (["MediaKeys", "NotificationListener"], "run"))
        self.assertEqual(self.started(FEYORA_LEGACY="1"), ([], None))
        self.assertEqual(self.started(FEYORA_LEGACY="1", FEYORA_GAMEMODE="1"),
                         (["MediaKeys", "Notifications"], "run"))


class AdministratorCommandTests(unittest.TestCase):
    """PolkitAgent.run: l'agente si presenta prima che il comando parta."""

    def test_the_flatpak_answers_for_every_program_only_without_gnome(self):
        for alone, calls in (("0", 0), ("1", 1)):
            agent, bus = services.PolkitAgent.__new__(services.PolkitAgent), MagicMock()
            with patch.object(services.host, "SANDBOXED", True), patch.dict(os.environ, {
                    "FEYORA_GAMEMODE": "1", "FEYORA_GAMEMODE_ALONE": alone, "FEYORA_LEGACY": "",
                    "XDG_SESSION_ID": "7"}):
                agent._register(bus, None, ":1.5")
            self.assertEqual(bus.call.call_count, calls)
        self.assertEqual(bus.call.call_args.args[4].unpack()[0][1], {"session-id": "7"})

    def run_command(self, *command, timeout=5, refuse=False):
        from gi.repository import GLib
        agent, calls = services.PolkitAgent.__new__(services.PolkitAgent), []

        def authority(method, arguments):
            calls.append((method, arguments.unpack()[0]))
            if refuse:
                raise GLib.Error("no")
        agent._authority = authority
        return calls, lambda: agent.run(command, timeout)

    def test_polkit_knows_who_asks_before_the_command_starts(self):
        calls, run = self.run_command("sh", "-c", "echo $PPID; echo male >&2; exit 126")
        result = run()
        self.assertEqual((result.returncode, result.stderr), (126, "male\n"))
        self.assertEqual([method for method, _subject in calls],
                         ["RegisterAuthenticationAgent", "UnregisterAuthenticationAgent"])
        kind, details = calls[0][1]
        self.assertEqual((kind, details["pid"], details["uid"]),
                         ("unix-process", int(result.stdout), os.getuid()))     # il padre di pkexec
        self.assertGreater(details["start-time"], 0)

    def test_the_command_does_not_start_if_polkit_does_not_answer(self):
        with tempfile.TemporaryDirectory() as folder:
            _calls, run = self.run_command("touch", f"{folder}/eseguito", refuse=True)
            with self.assertRaises(OSError):
                run()
            self.assertEqual(os.listdir(folder), [])

    def test_waiting_ends(self):
        calls, run = self.run_command("sleep", "5", timeout=0.3)
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            run()
        self.assertLess(time.monotonic() - started, 2)      # e il comando non resta in attesa
        self.assertEqual(calls[-1][0], "UnregisterAuthenticationAgent")


class SessionServicesTests(unittest.TestCase):
    def test_notifications_are_shown_as_plain_text(self):
        from session_services import notification_toast
        toast = notification_toast("Steam", "", "Ecco <b>Tom</b> &amp;\n<a href='x'>Jerry</a>")
        self.assertEqual((toast.title, toast.text), ("Steam", "Ecco Tom & Jerry"))

    def test_polkit_messages_are_decoded(self):
        from session_services import unescape
        self.assertEqual(unescape(r"Non \303\250 valida\n"), "Non è valida")

    def test_the_relay_carries_the_cookie_and_the_password(self):
        import polkit_relay
        with tempfile.TemporaryDirectory() as folder:
            server = socket.socket(socket.AF_UNIX)
            self.addCleanup(server.close)
            server.bind(f"{folder}/helper")
            server.listen(1)
            received = []

            def helper():
                connection, _ = server.accept()
                with connection, connection.makefile("rwb") as stream:
                    received.extend((stream.readline(), stream.readline()))
                    stream.write(b"PAM_PROMPT_ECHO_OFF Password: \n")
                    stream.flush()
                    received.append(stream.readline())
                    stream.write(b"SUCCESS\n")
            thread = threading.Thread(target=helper, daemon=True)
            thread.start()
            script = Path(folder) / "relay.py"
            script.write_text(Path(polkit_relay.__file__).read_text().replace(
                polkit_relay.SOCKET, f"{folder}/helper"))
            relay = subprocess.Popen([sys.executable, "-I", str(script), str(os.getuid())],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            with relay:     # l'ingresso resta aperto: chiuderlo vuol dire annullare
                relay.stdin.write("cookie\nsegreta è\n".encode())
                relay.stdin.flush()
                output = relay.stdout.read()
            thread.join(5)
        import pwd
        self.assertEqual(received, [pwd.getpwuid(os.getuid()).pw_name.encode() + b"\n",
                                    b"cookie\n", "segreta è\n".encode()])
        self.assertEqual(output, b"PAM_PROMPT_ECHO_OFF Password: \nSUCCESS\n")


if __name__ == "__main__":
    unittest.main()
