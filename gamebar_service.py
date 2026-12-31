"""Independent widget backend, started by the launcher regardless of HUD settings.

The extension owns its XAML, focus, categories and navigation. This service sends
only domain data and executes allowlisted actions using existing providers.
"""
import json
import logging
import threading
import time
import urllib.request
from copy import deepcopy
from gamebar_bridge import GameBarBridge
from hud_runtime import HudWorker


class GameBarService:
    def __init__(self, base_url='', token='', bridge=None, desktop=None, magpie=None, monitor=None, osd=None):
        if desktop is None:
            from gamebar_desktop import DesktopActions
            desktop = DesktopActions()
        if magpie is None:
            from magpie_provider import MagpieProvider
            magpie = MagpieProvider()
        if monitor is None:
            from performance_monitor import PerformanceMonitor
            monitor = PerformanceMonitor()
        if osd is None:
            from gamebar_osd import PerformanceOsd
            osd = PerformanceOsd(monitor)
        self.bridge = bridge or GameBarBridge()
        self.desktop, self.magpie, self.monitor, self.osd = desktop, magpie, monitor, osd
        self.base_url, self.token = base_url.rstrip('/'), token
        self.work = HudWorker('GameBarActions', capacity=16)
        self.refresh_work = HudWorker('GameBarStatus', capacity=4)
        self.stop_event = threading.Event()
        self.lock = threading.RLock()
        self.thread = None
        self.pending = None
        self.target = None
        self.next_refresh = 0
        self.next_publish = 0
        self.monitoring = False
        self.restart_monitor = False
        self.magpie_game_paths = set()
        self.magpie_paths_loaded = False
        self.last_auto_magpie_pid = None
        self.model = dict(status='FEYORA connesso', busy=[], osd=False, osd_position=self.osd.position_name,
                          windows=[], target_pid=None,
                          display=dict(width=0, height=0, options=[]),
                          magpie=dict(installed=False, modes=[], current=-1, active=False, status='Verifica Magpie…'),
                          discord=dict(connected=False, friends=[], status='unavailable'), performance={})

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name='FeyoraGameBarService', daemon=True)
        self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)
        self.work.close(timeout=0)
        self.refresh_work.close(timeout=0)
        self.osd.close()
        self.monitor.stop()

    def request(self, path, body=None):
        if not self.base_url:
            raise RuntimeError('Game Bar service is not connected to FEYORA')
        request = urllib.request.Request(self.base_url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Cookie': 'feyora_session=' + self.token, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=3) as response:
            return json.load(response)

    def snapshot(self):
        with self.lock:
            return deepcopy(self.model)

    def _run(self):
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception:
                logging.exception('Game Bar service update failed')
            self.stop_event.wait(.05 if self.bridge.active else .5)

    def tick(self):
        if not self.magpie_paths_loaded:
            try:
                saved = self.request('/api/settings').get('magpie_games', [])
                self.magpie_game_paths = {str(path).lower() for path in saved if path}
                self.magpie_paths_loaded = True
            except Exception:
                logging.exception('Could not load remembered Magpie games')
        commands = self.bridge.poll()
        current = self.desktop.track()
        if not self.bridge.active:
            self.target = current or self.target
        elif self.target is None:
            self.target = current
        self._auto_magpie_for_target()
        if self.pending:
            action, session, deadline, target = self.pending
            if self.bridge.session != session or time.monotonic() > deadline:
                self.pending = None
                self._status('Operazione annullata: chiusura del widget non confermata.')
            elif self.bridge.dismissed:
                self.pending = None
                self._submit(action, target)
        for command in commands:
            if command.get('kind') == 'action' and not self.pending:
                self.dispatch(command.get('value'))
        with self.lock:
            wanted = (self.bridge.active and self.bridge.category == 'performance') or self.model['osd']
        if self.restart_monitor:
            self.monitor.stop()
            self.restart_monitor = False
        if wanted:
            self.monitor.start((self.target or {}).get('pid'))
        elif self.monitoring:
            self.monitor.stop()
        self.monitoring = wanted
        now = time.monotonic()
        if self.bridge.active and now >= self.next_refresh:
            self.next_refresh = now + 2
            category = self.bridge.category
            self.refresh_work.submit('status', lambda: self.refresh(category))
        if self.bridge.active and now >= self.next_publish:
            self.next_publish = now + .15
            with self.lock:
                self.model['performance'] = self.monitor.snapshot()
                self.model['target'] = (self.target or {}).get('title', 'Nessun gioco selezionato')
                self.model['target_pid'] = (self.target or {}).get('pid')
            try:
                self.bridge.publish(self.snapshot())
            except PermissionError:
                pass

    def _status(self, message):
        with self.lock:
            self.model['status'] = str(message)

    def _auto_magpie_for_target(self):
        target = self.target
        if not target:
            return
        pid = target.get('pid')
        if pid == self.last_auto_magpie_pid:
            return
        self.last_auto_magpie_pid = pid
        exe = str(target.get('exe') or '').lower()
        if not exe or exe not in self.magpie_game_paths:
            return
        try:
            if self.magpie.is_scaling():
                return
            self.desktop.focus(target)
            self.magpie.toggle_scaling(int(target['id']))
            self._status('Magpie attivato automaticamente per questo gioco')
        except Exception:
            logging.exception('Automatic Magpie activation failed')

    def refresh(self, category):
        try:
            modes, current = self.magpie.scaling_modes()
            magpie = dict(installed=bool(self.magpie.find_executable()), modes=modes, current=current,
                          active=self.magpie.is_scaling(), status=self.magpie.status())
        except Exception as exc:
            magpie = dict(installed=bool(self.magpie.find_executable()), modes=[], current=-1,
                          active=False, status=str(exc))
        with self.lock:
            self.model['magpie'] = magpie
        if category == 'home':
            windows = self.desktop.windows()
            with self.lock:
                self.model['windows'] = windows
        if category == 'scaling':
            try:
                saved = self.request('/api/settings').get('magpie_games', [])
                self.magpie_game_paths = {str(path).lower() for path in saved if path}
                self.magpie_paths_loaded = True
                target_exe = str((self.target or {}).get('exe') or '').lower()
                with self.lock:
                    self.model['magpie_remembered'] = bool(target_exe and target_exe in self.magpie_game_paths)
            except Exception:
                logging.exception('Could not load remembered Magpie games')
        if category == 'discord':
            try:
                discord = self.request('/api/discord/social/friends')
            except Exception as exc:
                discord = dict(connected=False, friends=[], error=str(exc))
            with self.lock:
                self.model['discord'] = discord
        if category == 'system':
            try:
                display = self.desktop.display_output()
            except Exception as exc:
                display = dict(width=0, height=0, options=[], error=str(exc))
            with self.lock:
                self.model['display'] = display

    def valid_action(self, action):
        if not isinstance(action, str):
            return False
        if action in {'close', 'force_close', 'launcher', 'window_switcher', 'magpie_toggle', 'magpie_open',
                      'magpie_install', 'magpie_info', 'magpie_remember', 'performance_osd',
                      'performance_osd_position', 'presentmon_install',
                      'taskmgr', 'volume_up', 'volume_down', 'volume_mute', 'sndvol', 'audio_settings',
                      'spotify_prev', 'spotify_toggle', 'spotify_next', 'discord_connect',
                      'discord_refresh', 'discord_open', 'snip', 'screenshots', 'gamebar_settings'}:
            return True
        with self.lock:
            if action.startswith('display_mode:'):
                value = action.partition(':')[2]
                return any(item.get('id') == value for item in self.model['display'].get('options', []))
            if action.startswith('magpie_mode:'):
                value = action.partition(':')[2]
                return value.isdigit() and int(value) < len(self.model['magpie']['modes'])
            if action.startswith('switch_window:'):
                return any(item['id'] == action.partition(':')[2] for item in self.model['windows'])
        return False

    def dispatch(self, action):
        if not self.valid_action(action):
            self._status('Comando non disponibile. Aggiorna il widget.')
            return
        external = {'close', 'force_close', 'launcher', 'magpie_toggle', 'magpie_open', 'magpie_info', 'taskmgr',
                    'sndvol', 'audio_settings', 'discord_connect', 'discord_open', 'snip',
                    'screenshots', 'gamebar_settings'}
        if action in external or action.startswith(('magpie_mode:', 'switch_window:', 'display_mode:')):
            self.bridge.close_sequence += 1
            self.pending = (action, self.bridge.session, time.monotonic() + 5, self.target)
            self._status('Ritorno al gioco…')
        else:
            self._submit(action, self.target)

    def _submit(self, action, target):
        with self.lock:
            if action in self.model['busy']:
                return
            self.model['busy'].append(action)
        def execute():
            try:
                if self.stop_event.is_set():
                    return
                result = self.execute(action, target)
                if action == 'force_close':
                    self._status('Chiusura forzata completata: ' + result)
                elif action.startswith('display_mode:'):
                    self._status('Output impostato: ' + result)
                else:
                    self._status('Operazione completata')
            except Exception as exc:
                self._status('Errore: ' + str(exc))
                logging.exception('Game Bar action failed: %s', action)
            finally:
                with self.lock:
                    self.model['busy'].remove(action)
                self.next_refresh = 0
        if not self.work.submit(action, execute):
            with self.lock:
                self.model['busy'].remove(action)
            self._status('Attendi il completamento delle operazioni in corso.')

    def execute(self, action, target):
        hwnd = int(target['id']) if target else None
        if action == 'force_close':
            closed = self.desktop.force_close(target)
            if self.target and target and self.target.get('pid') == target.get('pid'):
                self.target = None
            return closed
        elif action.startswith('display_mode:'):
            width, height = action.partition(':')[2].split('x', 1)
            return self.desktop.set_display_output(int(width), int(height))
        elif action == 'close':
            self.desktop.focus(target)
        elif action == 'window_switcher':
            windows = self.desktop.windows()
            with self.lock:
                self.model['windows'] = windows
        elif action.startswith('switch_window:'):
            window_id = action.partition(':')[2]
            window = next((item for item in self.desktop.windows() if item['id'] == window_id), None)
            if window is None:
                raise RuntimeError('La finestra non è più disponibile')
            self.desktop.focus(window)
        elif action == 'magpie_toggle':
            if not target:
                raise RuntimeError('Apri il widget mentre il gioco è in primo piano')
            self.desktop.focus(target)
            self.magpie.toggle_scaling(hwnd)
        elif action == 'magpie_remember':
            if not target or not target.get('exe'):
                raise RuntimeError('Apri il widget mentre il gioco è in primo piano')
            exe = str(target['exe']).lower()
            if exe in self.magpie_game_paths:
                self.magpie_game_paths.remove(exe)
            else:
                self.magpie_game_paths.add(exe)
            self.request('/api/settings', {'magpie_games': sorted(self.magpie_game_paths)})
            with self.lock:
                self.model['magpie_remembered'] = exe in self.magpie_game_paths
        elif action.startswith('magpie_mode:'):
            self.magpie.set_scaling_mode(int(action.partition(':')[2]), hwnd)
        elif action == 'magpie_open':
            self.magpie.open()
        elif action == 'magpie_install':
            def progress(phase, received=0, total=0):
                self._status(f'Download Magpie: {received * 100 // total}%' if total else 'Installazione Magpie…')
            self.magpie.install_or_update(progress=progress)
        elif action == 'presentmon_install':
            self._status('Download PresentMon…')
            self.monitor.install_presentmon()
            self.restart_monitor = True
        elif action == 'performance_osd':
            with self.lock:
                enabled = not self.model['osd']
            self.osd.set_enabled(enabled)
            with self.lock:
                self.model['osd'] = enabled
        elif action == 'performance_osd_position':
            position = self.osd.cycle_position()
            with self.lock:
                self.model['osd_position'] = position
        elif action.startswith('spotify_'):
            result = self.request('/api/media/control', {'cmd': {'spotify_prev': 'prev',
                'spotify_toggle': 'toggle', 'spotify_next': 'next'}[action]})
            if not result.get('ok'):
                raise RuntimeError(result.get('error') or 'Spotify non disponibile')
        elif action in ('discord_connect', 'discord_refresh'):
            data = self.request('/api/discord/social/connect', {}) if action == 'discord_connect' else self.request('/api/discord/social/friends')
            with self.lock:
                self.model['discord'] = data
        else:
            self.desktop.execute(action)
