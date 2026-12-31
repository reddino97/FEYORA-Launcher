import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("solo Linux")

import gamescope_keyboard as keyboard
import gamescope_network as module

UUID = "01234567-89ab-cdef-0123-456789abcdef"
NEW = "11111111-2222-3333-4444-555555555555"


class NetworkTests(unittest.TestCase):
    """nmcli finto: nessuna rete vera viene letta o cambiata."""

    def setUp(self):
        self.calls, self.secrets = [], []
        self.answers = {
            "general": "connected:full:enabled",
            "device status": "enp5s0:ethernet:connected (externally):" + UUID + "\n"
                             "wlan0:wifi:disconnected:\nlo:loopback:connected:x\n",
            "ipv4.dns": "ipv4.dns:8.8.8.8#dns.google,8.8.4.4#dns.google",
            "ipv6.method": "ipv6.method:auto",
            "wifi list": "*:Casa\\: mia:80:WPA2\n :Casa\\: mia:95:WPA2\n :Bar:40:\n ::70:WPA2\n"
                         " :Vicini:60:WPA2 WPA3\n",
            "UUID,TYPE": f"{UUID}:802-11-wireless\nzzz:802-3-ethernet\n",
            "802-11-wireless.ssid": "802-11-wireless.ssid:Casa\\: mia",
            "connection add": f"Connection 'x' ({NEW}) successfully added.\n"}
        self.errors = {}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "enp5s0").mkdir()
        (Path(folder.name) / "enp5s0" / "speed").write_text("2500\n")
        replaced = patch.object(module.host, "run", side_effect=self.run_command)
        replaced.start()
        self.addCleanup(replaced.stop)
        self.network = module.Network(folder.name)

    def run_command(self, command, **options):
        text = " ".join(command)
        self.calls.append(text)
        self.secrets.append(options["input"])
        code, error = next((value for key, value in self.errors.items() if key in text), (0, ""))
        return subprocess.CompletedProcess(command, code, next(
            (value for key, value in self.answers.items() if key in text), ""), error)

    def test_cable_is_recognised_with_speed_and_dns(self):
        self.assertEqual(self.network.status(), {
            "available": True, "kind": "ethernet", "internet": "full", "wifi": True,
            "device": "enp5s0", "uuid": UUID, "speed": 2500, "dns": "google",
            "servers": ("8.8.8.8", "8.8.4.4")})
        self.assertTrue(self.network.online())

    def test_cable_wins_over_wifi_and_no_link_is_offline(self):
        self.answers["device status"] = "wlan0:wifi:connected:a\neth0:ethernet:connected:b\n"
        self.assertEqual(self.network.status()["kind"], "ethernet")
        self.answers["device status"] = "wlan0:wifi:connected:a\neth0:ethernet:unavailable:\n"
        self.assertEqual(self.network.status()["kind"], "wifi")
        self.answers["device status"] = "eth0:ethernet:unavailable:\n"
        self.answers["general"] = "disconnected:none:enabled"
        status = self.network.status()
        self.assertEqual((status["kind"], status["wifi"]), ("", None))
        self.assertFalse(self.network.online())

    def test_without_networkmanager_nothing_is_said_to_be_offline(self):
        self.errors["general"] = (8, "NetworkManager is not running")
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.network.status(), {"available": False})
            self.assertTrue(self.network.online())

    def test_networks_are_listed_once_with_the_one_in_use_first(self):
        found = self.network.networks(scan=True)
        self.assertIn("nmcli device wifi rescan", self.calls)
        self.assertEqual([(item["ssid"], item["signal"], item["active"], item["saved"],
                           item["locked"]) for item in found],
                         [("Casa: mia", 80, True, True, True), ("Vicini", 60, False, False, True),
                          ("Bar", 40, False, False, False)])

    def network_named(self, name):
        return next(item for item in self.network.networks() if item["ssid"] == name)

    def test_password_never_appears_among_the_arguments(self):
        target = self.network_named("Vicini")
        self.network.connect(target, "segreta123")
        self.assertNotIn("segreta123", " ".join(self.calls))
        self.assertEqual(self.secrets[-1], "802-11-wireless-security.psk:segreta123\n")
        self.assertIn(f"up uuid {NEW} passwd-file /dev/stdin", self.calls[-1])

    def test_refused_password_leaves_no_trace(self):
        target = self.network_named("Vicini")
        self.errors["passwd-file"] = (4, "Error: Secrets were required, but not provided")
        with self.assertLogs(level="WARNING") as logs, \
                self.assertRaisesRegex(module.OverlayError, "wifi_password"):
            self.network.connect(target, "sbagliata")
        self.assertEqual(self.calls[-1], f"nmcli connection delete uuid {NEW}")
        self.assertNotIn("sbagliata", " ".join(logs.output))
        self.assertNotIn("Vicini", " ".join(logs.output))

    def test_saved_network_keeps_its_password_until_the_new_one_works(self):
        target = self.network_named("Casa: mia")
        self.network.connect(target)
        self.assertEqual(self.calls[-1], f"nmcli -w 30 connection up uuid {UUID}")
        self.network.connect(target, "nuova1234")
        self.assertEqual(self.calls[-1], f"nmcli connection delete uuid {UUID}")

    def test_unsupported_and_open_networks(self):
        for security in ("WPA2 802.1X", "WEP"):
            with self.assertRaisesRegex(module.OverlayError, "wifi_unsupported"):
                self.network.connect({"ssid": "X", "security": security, "locked": True}, "x")
        self.network.connect(self.network_named("Bar"))
        self.assertEqual(self.calls[-1], "nmcli -w 30 device wifi connect Bar")

    def test_dns_changes_both_families_without_dropping_the_connection(self):
        status = self.network.status()
        self.network.set_dns(status, "quad9")
        change, apply = self.calls[-2:]
        self.assertIn("ipv4.dns 9.9.9.9#dns.quad9.net", change)
        self.assertIn("ipv4.ignore-auto-dns yes ipv6.dns 2620:fe::fe#", change)
        self.assertEqual(apply, "nmcli device reapply enp5s0")
        self.network.set_dns(status, "auto")
        self.assertIn("ipv4.dns  ipv4.ignore-auto-dns no", self.calls[-2])
        self.answers["ipv6.method"] = "ipv6.method:disabled"
        self.errors["#"] = (2, "invalid")       # NetworkManager che non accetta il nome
        with self.assertLogs(level="WARNING"):
            self.network.set_dns(status, "cloudflare")
        self.assertIn("ipv4.dns 1.1.1.1 1.0.0.1", self.calls[-2])
        self.assertNotIn("ipv6", self.calls[-2])

    def test_unknown_servers_are_called_custom(self):
        for value, name in (("10.0.0.1", "custom"), ("", "auto"), ("1.1.1.1", "cloudflare")):
            self.answers["ipv4.dns"] = f"ipv4.dns:{value}"
            self.assertEqual(self.network.status()["dns"], name)

    def test_many_changes_become_a_single_check(self):
        done, calls = threading.Event(), []
        process = MagicMock()
        process.stdout.__enter__.return_value = ["a\n", "b\n", "c\n"]
        process.poll.return_value = 0
        watch = module.NetworkWatch(lambda: (calls.append(1), done.set()), 0.05)
        with patch.object(module.host, "popen", return_value=process):
            watch.start()
        self.assertTrue(done.wait(3))
        watch.stop()
        self.assertEqual(calls, [1])


class KeyboardTests(unittest.TestCase):
    def test_every_password_character_can_be_typed(self):
        self.assertTrue(all(len(row) == keyboard.COLUMNS for page in keyboard.PAGES for row in page))
        typed = {" ", *(character for page in keyboard.PAGES for row in page for character in row)}
        self.assertEqual({chr(code) for code in range(32, 127)} - typed, set())

    def test_moves_wrap_and_wide_keys_count_as_one(self):
        keys = keyboard.Keyboard("X")
        self.assertEqual(keys.move("left").key, "p")
        self.assertEqual(keys.move("up").move("up").key, "space")
        bottom = keys._replace(row=4)
        self.assertEqual([bottom.key, bottom.move("right").key, bottom.move("left").key],
                         ["space", "show", "done"])

    def test_typing_erasing_and_showing(self):
        keys = keyboard.Keyboard("X").press().turn("shift").press()
        self.assertEqual((keys.text, keys.page), ("qQ", keyboard.SMALL))    # una sola maiuscola
        self.assertEqual(keys.erase().text, "q")
        self.assertEqual(keys._replace(row=4).press().text, "qQ ")
        self.assertTrue(keys._replace(row=4, column=5).press().shown)
        full = keys._replace(text="x" * keyboard.MAX_LENGTH)
        self.assertEqual(full.press(), full)

    def test_typing_elsewhere_keeps_nothing_and_offers_accents(self):
        keys = keyboard.Keyboard(typing=True)
        self.assertEqual((keys.character, keys.press().text), ("q", ""))
        self.assertEqual(keys.turn("symbols").turn("symbols").page, keyboard.ACCENTS)
        self.assertEqual(keyboard.Keyboard("X").turn("symbols").turn("symbols").page, keyboard.SMALL)
        bottom = keys._replace(row=4)
        self.assertEqual([bottom.key, bottom.character], ["shift", ""])
        self.assertEqual(bottom.press().page, keyboard.CAPITAL)
        self.assertEqual(bottom.move("right").move("right").character, " ")


if __name__ == "__main__":
    unittest.main()
