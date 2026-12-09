import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from hud_input import request_overlay, select_controller


def pad(buttons=0):
    return SimpleNamespace(Gamepad=SimpleNamespace(wButtons=buttons))


class HudInputTests(unittest.TestCase):
    def test_controller_in_slot_three_can_trigger(self):
        devices = {3: pad(0x30)}
        slot, state = select_controller(devices.get, 0x30)
        self.assertEqual(slot, 3)
        self.assertEqual(state.Gamepad.wButtons, 0x30)

    def test_active_chord_wins_over_idle_first_pad(self):
        devices = {0: pad(), 2: pad(0x30)}
        slot, _ = select_controller(devices.get, 0x30, 0)
        self.assertEqual(slot, 2)
        devices[2] = pad()
        self.assertEqual(select_controller(devices.get, 0x30, slot)[0], 2)
        del devices[2]
        self.assertEqual(select_controller(devices.get, 0x30, slot)[0], 0)

    def test_disconnection_clears_slot(self):
        self.assertEqual(select_controller({}.get, 0x30, 3), (None, None))

    def test_xbox_repeated_requests_keep_native_hud_as_primary(self):
        native, gamebar = Mock(), Mock()
        request_overlay('xbox', native, gamebar)
        request_overlay('xbox', native, gamebar)
        self.assertEqual(native.call_count, 2)
        gamebar.assert_not_called()
        request_overlay('native', native, gamebar)
        self.assertEqual(native.call_count, 3)


if __name__ == '__main__':
    unittest.main()
