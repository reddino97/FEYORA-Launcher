import os
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch

import gamescope_hud


class GamescopeVulkanHudTests(unittest.TestCase):
    def test_native_gamepad_events_map_to_launcher_actions(self):
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_DPAD_RIGHT, 1), "right")
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_SOUTH, 1), "a")
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_EAST, 1), "b")
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_KEY, gamescope_hud.BTN_MODE, 1), "guide")

    def test_native_hat_and_stick_axes_map_to_directions(self):
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_ABS, gamescope_hud.ABS_HAT0X, -1), "left")
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_ABS, gamescope_hud.ABS_HAT0Y, 1), "down")
        axis_range = (-32768, 32767)
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_ABS, gamescope_hud.ABS_X, -20000, axis_range), "left")
        self.assertEqual(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_ABS, gamescope_hud.ABS_Y, 20000, axis_range), "down")
        self.assertIsNone(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_ABS, gamescope_hud.ABS_X, 5000, axis_range))
        self.assertIsNone(gamescope_hud.decode_gamepad_action(
            gamescope_hud.EV_ABS, gamescope_hud.ABS_HAT0X, 0))

    def test_axis_events_are_deduplicated_and_repeat_while_held(self):
        callback = MagicMock()
        monitor = gamescope_hud._ControllerMonitor(
            callback, decoder=gamescope_hud.decode_gamepad_action)
        fd = os.open(os.devnull, os.O_RDONLY)
        try:
            controller = gamescope_hud._Controller("/dev/null", "test", fd)
            with patch.object(gamescope_hud.time, "monotonic", return_value=5):
                monitor._dispatch_event(
                    controller, gamescope_hud.EV_ABS, gamescope_hud.ABS_HAT0X, 1)
                monitor._dispatch_event(
                    controller, gamescope_hud.EV_ABS, gamescope_hud.ABS_HAT0X, 1)
            self.assertEqual(controller.axis_repeat_at[gamescope_hud.ABS_HAT0X], 5.4)
            callback.assert_called_once_with("right", controller)

            monitor._repeat_axis_actions([controller], 5.39)
            callback.assert_called_once_with("right", controller)
            monitor._repeat_axis_actions([controller], 5.4)
            self.assertEqual(callback.call_count, 2)

            monitor._dispatch_event(
                controller, gamescope_hud.EV_ABS, gamescope_hud.ABS_HAT0X, 0)
            monitor._repeat_axis_actions([controller], 10)
            self.assertEqual(callback.call_count, 2)
        finally:
            os.close(fd)

    def _face_button_action(self, vendor, code):
        def fake_ioctl(_fd, request, argument=0, mutate=False):
            if request != gamescope_hud._eviocgid():
                raise OSError
            gamescope_hud._INPUT_ID.pack_into(argument, 0, 3, vendor, 0, 0)

        callback = MagicMock()
        monitor = gamescope_hud._ControllerMonitor(
            callback, decoder=gamescope_hud.decode_gamepad_action)
        with patch.object(gamescope_hud, "_ioctl", side_effect=fake_ioctl):
            controller = gamescope_hud._Controller("/dev/null", "test", -1)
        monitor._dispatch_event(controller, gamescope_hud.EV_KEY, code, 1)
        return callback.call_args.args[0]

    def test_x_and_y_follow_the_labels_on_xbox_and_the_position_on_playstation(self):
        xbox, sony = 0x045E, 0x054C
        self.assertEqual(self._face_button_action(xbox, gamescope_hud.BTN_NORTH), "x")
        self.assertEqual(self._face_button_action(xbox, gamescope_hud.BTN_WEST), "y")
        self.assertEqual(self._face_button_action(xbox, gamescope_hud.BTN_SOUTH), "a")
        self.assertEqual(self._face_button_action(sony, gamescope_hud.BTN_NORTH), "y")
        self.assertEqual(self._face_button_action(sony, gamescope_hud.BTN_WEST), "x")

    def test_command_repeated_by_the_virtual_pad_counts_once(self):
        callback = MagicMock()
        monitor = gamescope_hud._ControllerMonitor(
            callback, decoder=gamescope_hud.decode_gamepad_action)
        with patch.object(gamescope_hud, "_ioctl", side_effect=OSError):
            physical, virtual = (gamescope_hud._Controller("", name, -1) for name in "ab")
        with patch.object(gamescope_hud.time, "monotonic") as clock:
            for moment, controller in ((1.0, physical), (1.01, virtual), (1.09, physical),
                                       (1.10, virtual), (2.0, virtual)):
                clock.return_value = moment
                monitor._dispatch_event(controller, gamescope_hud.EV_KEY,
                                        gamescope_hud.BTN_SOUTH, 1)
        self.assertEqual(callback.call_args_list, [
            call("a", physical), call("a", physical), call("a", virtual)])

    def test_grabbing_a_pad_first_releases_what_was_pressed(self):
        """Il gioco non deve continuare a correre, ne' Steam a credere premuto Guida."""
        hud = gamescope_hud
        pressed = {hud.BTN_MODE, hud.BTN_SOUTH}
        axes = {hud.ABS_X: (30000, -32768, 32767), hud.ABS_Y: (200, -32768, 32767),
                hud.ABS_Z: (900, 0, 1023)}
        order, callback = [], MagicMock()

        def ioctl(_fd, request, argument=0, _mutate=False):
            if request == hud._eviocgrab():
                order.append(("grab", argument))
            elif request == hud._eviocgkey(len(argument)):
                for code in pressed:
                    argument[code // 8] |= 1 << (code % 8)
            else:
                state = next((value for code, value in axes.items()
                              if request == hud._eviocgabs(code)), None)
                if state is None:
                    raise OSError
                hud._ABS_INFO.pack_into(argument, 0, *state, 0, 0, 0)

        def write(_fd, data):
            order.append([event[2:] for event in hud._EVENT.iter_unpack(data) if event[2]])

        monitor = hud._ControllerMonitor(callback, decoder=hud.decode_gamepad_action)
        with patch.object(hud, "_ioctl", side_effect=ioctl), \
             patch.object(hud.os, "write", side_effect=write):
            controller = hud._Controller("", "pad", -1)
            controller.grab(True)
            self.assertEqual(order, [[
                (hud.EV_KEY, hud.BTN_SOUTH, 0), (hud.EV_ABS, hud.ABS_X, 0),
                (hud.EV_ABS, hud.ABS_Z, 0)], ("grab", 1)])
            for value in (0, 29000, 0, 30000):      # il primo e' quello appena scritto
                monitor._dispatch_event(controller, hud.EV_ABS, hud.ABS_X, value)
            callback.assert_called_once_with("right", controller)   # solo dopo il rilascio
            order.clear()
            controller.grab(False)
            self.assertEqual(order, [("grab", 0), [(hud.EV_KEY, hud.BTN_MODE, 1)],
                                     [(hud.EV_KEY, hud.BTN_MODE, 0)]])
            callback.reset_mock()
            for value in (1, 0):
                monitor._dispatch_event(controller, hud.EV_KEY, hud.BTN_MODE, value)
            callback.assert_not_called()

    def test_bridge_trusts_gamescope_about_the_window_in_front(self):
        window, x11 = MagicMock(), MagicMock()
        with patch.object(gamescope_hud, "_ControllerMonitor"):
            bridge = gamescope_hud.GamescopeGamepadBridge(window)
        bridge._x11 = x11
        window.native.is_active.return_value = False    # GTK non se n'e' ancora accorto
        window.native.get_window.return_value.get_xid.return_value = 42
        with patch.object(gamescope_hud, "uses_overlay_window", return_value=True):
            x11.front.return_value = 7
            bridge._on_action("a", MagicMock())
            window.evaluate_js.assert_not_called()
            x11.front.return_value = 42
            bridge._on_action("a", MagicMock())
        window.evaluate_js.assert_called_once()

    def test_bridge_ignores_buttons_while_a_game_has_the_focus(self):
        window = MagicMock()
        with patch.object(gamescope_hud, "_ControllerMonitor"):
            bridge = gamescope_hud.GamescopeGamepadBridge(window)
        window.native.is_active.return_value = False
        bridge._on_action("a", MagicMock())
        window.evaluate_js.assert_not_called()
        window.native.is_active.return_value = True
        bridge._on_action("a", MagicMock())
        window.evaluate_js.assert_called_once()

    def test_bridge_dispatches_actions_to_the_webview(self):
        window = MagicMock()
        with patch.object(gamescope_hud, "_ControllerMonitor"):
            bridge = gamescope_hud.GamescopeGamepadBridge(window)
            bridge._on_action("left", MagicMock())

        window.evaluate_js.assert_called_once_with(
            'window.GamepadManager && window.GamepadManager.handleAction("left",true);'
        )

    def test_frozen_hud_host_restarts_through_the_bundled_executable(self):
        manager = gamescope_hud.GamescopeHudManager()
        process = MagicMock()
        process.pid = 1234
        process.poll.return_value = None
        commands = []
        child_environment = {}

        def start_process(command, env, close_fds, pass_fds, **_pipe):
            commands.append(command)
            child_environment.update(env)
            os.write(pass_fds[0], b"ready")
            return process

        with tempfile.TemporaryDirectory() as runtime_dir:
            with patch.dict(os.environ, {
                "FEYORA_GAMESCOPE_SESSION": "",
                "XDG_RUNTIME_DIR": runtime_dir,
            }, clear=True), patch.object(gamescope_hud.sys, "frozen", True, create=True), \
                 patch.object(gamescope_hud.subprocess, "Popen",
                              side_effect=start_process):
                manager.start()
                self.assertEqual(
                    commands,
                    [[gamescope_hud.sys.executable, "--feyora-gamescope-hud"]],
                )
                self.assertEqual(
                    child_environment["FEYORA_HUD_STATE_PATH"],
                    os.path.join(runtime_dir, "feyora-vulkan-hud-state"),
                )
                manager.stop()

    def test_guide_and_navigation_update_layer_state(self):
        with tempfile.TemporaryDirectory() as runtime_dir:
            state_path = os.path.join(runtime_dir, "hud-state")
            state = gamescope_hud._SharedHudState(state_path, create=True)
            state.read_rendered = MagicMock(return_value=True)
            controller = MagicMock()
            with patch.object(gamescope_hud, "_ControllerMonitor"):
                host = gamescope_hud._GamescopeHudHost(state)
                try:
                    host._handle_control("toggle", controller)
                    self.assertEqual(state.read(), (True, 0))
                    host._handle_control("next", controller)
                    self.assertEqual(state.read(), (True, 1))
                    host._handle_control("toggle", controller)
                    self.assertEqual(state.read(), (False, 1))
                finally:
                    host.stop()
                    state.close()

    def test_hud_does_not_grab_controller_without_render_ack(self):
        with tempfile.TemporaryDirectory() as runtime_dir:
            state_path = os.path.join(runtime_dir, "hud-state")
            state = gamescope_hud._SharedHudState(state_path, create=True)
            controller = MagicMock()
            with patch.object(gamescope_hud, "_ControllerMonitor"), \
                 patch.object(gamescope_hud._GamescopeHudHost,
                              "RENDER_TIMEOUT_SECONDS", 0):
                host = gamescope_hud._GamescopeHudHost(state)
                try:
                    with self.assertLogs(level="WARNING"):
                        host._handle_control("toggle", controller)
                    # La richiesta non deve restare in sospeso per il gioco successivo.
                    self.assertEqual(state.read(), (False, 0))
                    self.assertNotIn(call(True), controller.grab.mock_calls)
                finally:
                    host.stop()
                    state.close()

    def test_hud_grabs_controller_after_render_ack(self):
        with tempfile.TemporaryDirectory() as runtime_dir:
            state_path = os.path.join(runtime_dir, "hud-state")
            state = gamescope_hud._SharedHudState(state_path, create=True)
            state.read_rendered = MagicMock(return_value=True)
            controller = MagicMock()
            with patch.object(gamescope_hud, "_ControllerMonitor"):
                host = gamescope_hud._GamescopeHudHost(state)
                try:
                    host._handle_control("toggle", controller)
                    controller.grab.assert_called_once_with(True)
                finally:
                    host.stop()
                    state.close()

    def test_visibility_change_clears_render_acknowledgement(self):
        with tempfile.TemporaryDirectory() as runtime_dir:
            state_path = os.path.join(runtime_dir, "hud-state")
            state = gamescope_hud._SharedHudState(state_path, create=True)
            try:
                gamescope_hud._HUD_STATE.pack_into(
                    state.mapping, 0, gamescope_hud._HUD_MAGIC, 0, 0, 1)
                self.assertTrue(state.read_rendered())
                state.update(visible=True)
                self.assertFalse(state.read_rendered())
            finally:
                state.close()


if __name__ == "__main__":
    unittest.main()
