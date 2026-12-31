"""Independent widget service integration: no HUD host, renderer or settings required."""
import json
import os
import threading
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from gamebar_bridge import GameBarBridge
from gamebar_service import GameBarService

class WidgetServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.bridge = GameBarBridge(self.folder)
        self.desktop = Mock()
        self.target = dict(id='123', title='Test game', pid=555)
        self.desktop.track.return_value = self.target
        self.desktop.windows.return_value = [self.target]
        self.magpie = Mock()
        self.magpie.scaling_modes.return_value = (['FSR', 'NIS'], 0)
        self.magpie.find_executable.return_value = 'Magpie.exe'
        self.magpie.is_scaling.return_value = False
        self.magpie.status.return_value = 'Magpie pronto'
        self.monitor = Mock()
        self.monitor.snapshot.return_value = dict(fps=60, cpu_percent=20)
        self.osd = Mock()
        self.osd.position_name = 'top_left'
        self.service = GameBarService(bridge=self.bridge, desktop=self.desktop,
            magpie=self.magpie, monitor=self.monitor, osd=self.osd)
        self.addCleanup(self.service.close)
        self.sequence = 0

    def heartbeat(self, visible=True, category='home', close=0):
        temporary = self.folder / 'heartbeat.tmp'
        temporary.write_text(json.dumps(dict(session='test', visible=visible, category=category, close=close)))
        temporary.replace(self.folder / 'heartbeat.json')
        self.bridge.next_poll = 0

    def command(self, value):
        self.sequence += 1
        (self.folder / f'command-{self.sequence:012d}.json').write_text(json.dumps(dict(
            session='test', sequence=self.sequence, kind='action', value=value)))
        self.bridge.next_poll = 0

    def wait(self, condition):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if condition(): return
            time.sleep(.02)
        self.fail('Timed out waiting for service operation')

    def test_service_renders_no_hud_and_executes_audio_without_hud(self):
        with patch.dict('sys.modules', hud_host=None, hud_renderer=None, hud_manager=None):
            self.heartbeat(category='audio')
            self.service.start()
            self.wait(lambda: (self.folder / 'state.json').exists())
            self.command('volume_up')
            self.wait(lambda: self.desktop.execute.called)
            self.desktop.execute.assert_called_with('volume_up')
            state = json.loads((self.folder / 'state.json').read_text())
            self.assertEqual(state['protocol'], 2)
            self.assertNotIn('image', state)
            self.monitor.start.assert_not_called()

    def test_performance_lifecycle_is_widget_owned(self):
        self.heartbeat(category='performance')
        self.service.tick()
        self.monitor.start.assert_called_with(555)
        self.heartbeat(False)
        self.service.tick()
        self.monitor.stop.assert_called_once()

    def test_scaling_waits_for_dismissal_then_targets_the_game(self):
        self.heartbeat(category='scaling')
        self.service.tick()
        self.command('magpie_toggle')
        self.service.tick()
        self.magpie.toggle_scaling.assert_not_called()
        self.assertEqual(self.bridge.close_sequence, 1)
        self.heartbeat(False, close=1)
        self.service.tick()
        self.wait(lambda: self.magpie.toggle_scaling.called)
        self.magpie.toggle_scaling.assert_called_with(123)
        self.desktop.focus.assert_called_with(self.target)

    def test_expired_or_missing_dismissal_never_executes(self):
        self.heartbeat()
        self.service.tick()
        self.service.dispatch('launcher')
        action, session, _, target = self.service.pending
        self.service.pending = action, session, time.monotonic()-1, target
        self.service.tick()
        self.desktop.execute.assert_not_called()
        self.assertIsNone(self.service.pending)

    def test_rejects_unknown_actions_and_unadvertised_targets(self):
        for action in ['powershell.exe', 'switch_window:999', 'magpie_mode:999', None]:
            self.assertFalse(self.service.valid_action(action))
            self.service.dispatch(action)
        self.desktop.execute.assert_not_called()

    def test_uses_same_media_and_discord_apis_but_not_hud_actions(self):
        self.service.request = Mock(return_value={'ok': True, 'connected': True})
        self.service.execute('spotify_next', None)
        self.service.request.assert_called_with('/api/media/control', {'cmd': 'next'})
        self.service.execute('discord_connect', None)
        self.service.request.assert_called_with('/api/discord/social/connect', {})
        self.assertTrue(self.service.snapshot()['discord']['connected'])

    def test_osd_owned_by_widget(self):
        self.service.execute('performance_osd', None)
        self.osd.set_enabled.assert_called_with(True)
        self.assertTrue(self.service.snapshot()['osd'])
        self.service.execute('performance_osd', None)
        self.osd.set_enabled.assert_called_with(False)

    @unittest.skipUnless(os.name == 'nt', 'Windows surface')
    def test_independent_osd_can_create_and_destroy_hidden_window(self):
        from gamebar_osd import PerformanceOsd
        osd = PerformanceOsd(self.monitor)
        self.addCleanup(osd.close)
        osd.thread = threading.Thread(target=osd._run, daemon=True)
        osd.thread.start()
        self.assertTrue(osd.ready.wait(3))
        self.assertIsNone(osd.error)
        self.assertTrue(osd.hwnd)
        osd.close()
        self.assertFalse(osd.thread.is_alive())

if __name__ == '__main__': unittest.main()
