import json
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("solo Linux")

import gamescope_bluetooth as module
from gamescope_media import OverlayError

HCI = "/org/bluez/hci0"


def values(**items):
    return {name: {"type": "v", "data": value} for name, value in items.items()}


def device(name, adapter=HCI, battery=None, **items):
    found = {module.DEVICE: values(Alias=name, Adapter=adapter, **items)}
    if battery is not None:
        found["org.bluez.Battery1"] = values(Percentage=battery)
    return found


class BluetoothTests(unittest.TestCase):
    """BlueZ finto: nessun dispositivo vero viene letto o cambiato."""

    def setUp(self):
        self.objects = {
            HCI: {module.ADAPTER: values(Powered=True)},
            f"{HCI}/pad": device("Controller", Paired=True, Connected=True, battery=70,
                                 Icon="input-gaming"),
            f"{HCI}/cuffie": device("Cuffie", Paired=True, Connected=False, Icon="audio-headset"),
            f"{HCI}/nuovo": device("Mouse", Paired=False, Name="Mouse", RSSI=-50, Icon="input-mouse"),
            f"{HCI}/anonimo": device("AA-BB", Paired=False, RSSI=-60),
            f"{HCI}/lontano": device("Vecchio", Paired=False, Name="Vecchio"),
            f"{HCI}/bloccato": device("No", Paired=True, Blocked=True)}
        self.calls, self.errors = [], {}
        for name, value in (("run", self.run_command), ("which", lambda _name: "/x"),
                            ("popen", MagicMock())):
            replaced = patch.object(module.host, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)
        self.popen = module.host.popen
        self.popen.return_value.poll.return_value = None
        self.bluetooth = module.Bluetooth()

    def run_command(self, command, **_options):
        text = " ".join(command)
        self.calls.append(text)
        error = next((value for key, value in self.errors.items() if key in text), "")
        return subprocess.CompletedProcess(command, bool(error), json.dumps(
            {"type": "a", "data": [self.objects]}) if "GetManagedObjects" in text else "", error)

    def asked(self):
        return [call.split("org.bluez ", 1)[-1].replace("org.bluez.", "") for call in self.calls]

    def test_lists_paired_devices_first_and_only_named_ones_nearby(self):
        status = self.bluetooth.status()
        self.assertTrue(status["on"] and status["available"] and status["can_scan"])
        self.assertEqual([(item["name"], item["icon"], item["paired"], item["battery"])
                          for item in status["devices"]],
                         [("Controller", "sports_esports", True, 70),
                          ("Cuffie", "headphones", True, None), ("Mouse", "mouse", False, None)])

    def test_a_powered_adapter_is_preferred(self):
        self.objects["/org/bluez/hci1"] = self.objects.pop(HCI)
        self.objects[HCI] = {module.ADAPTER: values(Powered=False)}
        status = self.bluetooth.status()
        self.assertEqual((status["adapter"], status["devices"]), ("/org/bluez/hci1", []))

    def test_no_adapter_or_no_service_is_not_available(self):
        del self.objects[HCI]
        self.assertFalse(self.bluetooth.status()["available"])
        self.errors["GetManagedObjects"] = "Call failed: The name is not activatable"
        self.assertFalse(self.bluetooth.status()["available"])

    def test_new_device_is_paired_trusted_then_connected(self):
        self.bluetooth.connect({"path": "/d", "paired": False})
        self.assertEqual(self.asked(), ["/d Device1 Pair", "/d Device1 Trusted b true",
                                        "/d Device1 Connect"])
        self.calls.clear()
        self.bluetooth.connect({"path": "/d", "paired": True})
        self.assertEqual(self.asked(), ["/d Device1 Connect"])

    def test_errors_become_advice(self):
        for text, expected in (("Call failed: Page Timeout", "bt_away"),
                               ("Call failed: Host is down", "bt_away"),
                               ("Call failed: Authentication Rejected", "bt_refused"),
                               ("Call failed: br-connection-key-missing", "bt_refused"),
                               ("Call failed: Boh", "bt_failed")):
            with self.subTest(text=text), self.assertRaisesRegex(OverlayError, expected), \
                    self.assertLogs(level="WARNING"):
                self.errors["Connect"] = text
                self.bluetooth.connect({"path": "/d", "paired": True})

    def test_search_starts_once_and_stops_before_connecting(self):
        self.bluetooth.status()
        self.bluetooth.scan(True)
        self.bluetooth.scan(True)
        self.popen.assert_called_once()
        self.bluetooth.connect({"path": "/d", "paired": True})
        self.popen.return_value.terminate.assert_called_once()
        self.bluetooth.scan(False)
        self.popen.return_value.terminate.assert_called_once()

    def test_turning_on_unblocks_the_radio_and_waits_for_it(self):
        self.errors["Powered"] = "Call failed: Busy"

        def ready(_seconds):
            self.errors.clear()
        with patch.object(module.time, "sleep", side_effect=ready), self.assertLogs(level="WARNING"):
            self.bluetooth.set_power({"adapter": HCI}, True)
        self.assertEqual(self.calls[0], "rfkill unblock bluetooth")
        self.assertEqual(self.asked()[1:], [f"{HCI} Adapter1 Powered b true"] * 2)
        self.calls.clear()
        self.bluetooth.set_power({"adapter": HCI}, False)
        self.assertEqual(self.asked(), [f"{HCI} Adapter1 Powered b false"])


if __name__ == "__main__":
    unittest.main()
