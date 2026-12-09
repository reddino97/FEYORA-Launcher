import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from gamebar_bridge import GameBarBridge

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.bridge = GameBarBridge(self.folder)
        self.heartbeat()

    def heartbeat(self, visible=True, session='test'):
        (self.folder / 'heartbeat.json').write_text(json.dumps(dict(visible=visible, session=session)))

    def command(self, seq, session='test'):
        path = self.folder / f'command-{seq:012d}.json'
        path.write_text(json.dumps(dict(session=session, sequence=seq, kind='key', value='next')))
        return path

    def poll(self):
        self.bridge.next_poll = 0
        return self.bridge.poll()

    def test_orders_consumes_and_deduplicates_commands(self):
        self.command(2)
        self.command(1)
        self.assertEqual([x['sequence'] for x in self.poll()], [1, 2])
        self.command(2)
        self.assertEqual(self.poll(), [])

    def test_rejects_foreign_and_stale_commands(self):
        self.command(1, 'other')
        path = self.command(2)
        os.utime(path, (time.time()-10, time.time()-10))
        self.assertEqual(self.poll(), [])

    def test_hidden_and_expired_views_do_not_process_input(self):
        self.command(1)
        self.heartbeat(False)
        self.assertEqual(self.poll(), [])
        self.assertFalse(self.bridge.active)
        self.heartbeat()
        path = self.folder / 'heartbeat.json'
        os.utime(path, (time.time()-10, time.time()-10))
        self.assertEqual(self.poll(), [])
        self.assertFalse(self.bridge.active)

    def test_reopen_resets_sequence(self):
        self.command(10)
        self.poll()
        self.heartbeat(session='new')
        self.command(1, 'new')
        self.assertEqual(len(self.poll()), 1)

    def test_service_restart_resumes_dismissal_counter(self):
        (self.folder / 'heartbeat.json').write_text(json.dumps(dict(session='test', visible=True, close=4)))
        self.poll()
        self.assertEqual(self.bridge.close_sequence, 4)

    def test_publishes_domain_state_not_hud_pixels_or_navigation(self):
        self.poll()
        self.bridge.publish(dict(performance={'fps': 60}, magpie={'modes': ['FSR']}))
        state = json.loads((self.folder / 'state.json').read_text())
        self.assertEqual(state['protocol'], 2)
        self.assertEqual(state['performance']['fps'], 60)
        self.assertNotIn('image', state)
        self.assertNotIn('targets', state)

if __name__ == '__main__': unittest.main()
