import unittest
from unittest.mock import Mock, patch

from hud_manager import HudManager


class WatchdogTests(unittest.TestCase):
    def manager(self, exit_code):
        manager = HudManager(Mock(), mode='xbox')
        manager._desired_enabled = True
        manager.process = Mock()
        manager.process.poll.return_value = exit_code
        manager.start = Mock()
        return manager

    def test_live_or_suspended_process_is_not_duplicated_or_killed(self):
        manager = self.manager(None)
        manager._check_host()
        manager.start.assert_not_called()
        manager.process.terminate.assert_not_called()

    def test_dead_host_restarts_with_backoff(self):
        manager = self.manager(1)
        with patch('hud_manager.time.monotonic', return_value=100):
            manager._check_host()
            manager._check_host()
        manager.start.assert_called_once()
        with patch('hud_manager.time.monotonic', return_value=103):
            manager._check_host()
        self.assertEqual(manager.start.call_count, 2)

    def test_disable_prevents_restart(self):
        manager = self.manager(0)
        manager.stop = Mock()
        manager._set_overlay_visible = Mock()
        manager.set_enabled(False)
        manager._check_host()
        manager.start.assert_not_called()
        self.assertTrue(manager._watchdog_stop.is_set())

    def test_failed_restart_without_process_can_retry(self):
        manager = self.manager(1)
        def fail():
            manager.process = None
            raise RuntimeError('startup timeout')
        manager.start.side_effect = fail
        manager._find_window = Mock(return_value=None)
        with patch('hud_manager.time.monotonic', return_value=100):
            manager._check_host()
        manager.start.side_effect = None
        with patch('hud_manager.time.monotonic', return_value=103):
            manager._check_host()
        self.assertEqual(manager.start.call_count, 2)


if __name__ == '__main__':
    unittest.main()
