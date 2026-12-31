import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import host
import host_agent

INFO = {"name": "org.example.App", "app-path": "/var/lib/flatpak/app/x/files"}


class PlainSystemTests(unittest.TestCase):
    def test_nothing_changes_outside_a_flatpak(self):
        self.assertFalse(host.SANDBOXED)
        self.assertEqual(host.command(["steam", "-silent"]), ["steam", "-silent"])
        self.assertEqual(host.system_path("/usr/share"), "/usr/share")
        self.assertEqual(host.pid(), os.getpid())
        self.assertIs(host.psutil, host._psutil)
        self.assertEqual(host.run([sys.executable, "-c", "print(1)"], capture_output=True,
                                  text=True).stdout, "1\n")


class SandboxTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("SANDBOXED", True), ("_info", INFO)):
            self._patch(patch.object(host, name, value))
        self._patch(patch.dict(os.environ, {"KEPT": "1", "GONE": "1"}, clear=True))

    def _patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_changed_variables_reach_the_system(self):
        self.assertEqual(
            host.command(["steam", "-silent"], env={"KEPT": "1", "NEW": "2"}, cwd="/home/me"),
            ["flatpak-spawn", "--host", "--unset-env=GONE", "--env=NEW=2",
             "--directory=/home/me", "steam", "-silent"])

    def test_sandbox_paths_become_system_paths(self):
        self.assertEqual(host.command(["env", "LD_PRELOAD=/a:/app/lib/x.so", "/app/run",
                                       "/run/host/usr/lib/core.so", "/home/me/app/game"])[2:],
                         ["env", f"LD_PRELOAD=/a:{INFO['app-path']}/lib/x.so",
                          f"{INFO['app-path']}/run", "/usr/lib/core.so", "/home/me/app/game"])

    def test_a_gamescope_session_keeps_its_own_environment(self):
        with tempfile.NamedTemporaryFile() as file:
            file.write(b"DISPLAY=:7\0WAYLAND_DISPLAY=\0A=x=y\0")
            file.flush()
            os.environ["FEYORA_HOST_ENVIRONMENT"] = file.name
            result = host.command(["game"], env={**os.environ, "LC_ALL": "C"})
        self.assertEqual(result, ["flatpak-spawn", "--host", "--clear-env", "--env=DISPLAY=:7",
                                  "--env=WAYLAND_DISPLAY=", "--env=A=x=y", "--env=LC_ALL=C", "game"])

    def test_run_and_popen_translate_their_options(self):
        with patch.object(host.subprocess, "run") as run, patch.object(host.subprocess, "Popen") as popen:
            host.run(["wpctl"], env={**os.environ, "LC_ALL": "C"}, timeout=3)
            host.popen(["game"], cwd="/games", close_fds=True)
        run.assert_called_once_with(["flatpak-spawn", "--host", "--env=LC_ALL=C", "wpctl"], timeout=3)
        popen.assert_called_once_with(["flatpak-spawn", "--host", "--directory=/games", "game"],
                                      close_fds=True)

    def test_programs_are_searched_on_the_system(self):
        self._patch(patch.dict(host._programs, clear=True))
        found = subprocess.CompletedProcess([], 0, "/usr/bin/steam\n", "")
        with patch.object(host, "run", return_value=found) as run:
            self.assertEqual([host.which("steam"), host.which("steam")], ["/usr/bin/steam"] * 2)
        run.assert_called_once()
        with patch.object(host, "run", return_value=subprocess.CompletedProcess([], 1, "", "")):
            self.assertIsNone(host.which("missing"))


class ProcessTests(unittest.TestCase):
    """L'agente vero, avviato senza flatpak-spawn: deve dire le stesse cose di psutil."""

    def setUp(self):
        self.agent = host._Agent()
        patcher = patch.object(host, "_agent", self.agent)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.agent._stop)
        self.view = host._HostPsutil()

    def _family(self):
        code = "import subprocess,sys;subprocess.Popen(['sleep','30']);subprocess.run(['sleep','30'])"
        parent = subprocess.Popen([sys.executable, "-c", code])
        self.addCleanup(parent.wait)
        self.addCleanup(parent.kill)
        deadline = time.monotonic() + 5
        while len(host._psutil.Process(parent.pid).children()) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        return parent

    def test_processes_look_like_psutil(self):
        parent = self._family()
        real, seen = host._psutil.Process(parent.pid), self.view.Process(parent.pid)
        for name in ("name", "exe", "cmdline"):
            self.assertEqual(getattr(seen, name)(), getattr(real, name)(), name)
        self.assertAlmostEqual(seen.create_time(), real.create_time(), delta=1.5)
        self.assertEqual(seen.uids().real, os.getuid())
        self.assertEqual({item.pid for item in seen.children(recursive=True)},
                         {item.pid for item in real.children(recursive=True)})
        self.assertEqual([item.pid for item in seen.parents()], [item.pid for item in real.parents()])
        self.assertIn(parent.pid, [item.info["pid"] for item in self.view.process_iter()])
        self.assertGreater(self.view.virtual_memory().total, 0)

    def test_processes_can_be_closed(self):
        children = self.view.Process(self._family().pid).children()
        self.assertEqual(len(children), 2)
        for item in children:
            item.terminate()
        gone, alive = self.view.wait_procs(children, timeout=5)
        self.assertEqual((len(gone), alive), (2, []))

    def test_a_reused_pid_is_not_touched(self):
        item = self.view.Process(self._family().pid)
        item._data = {**item._data, "ticks": 1}
        with self.assertRaises(host._psutil.Error):
            item.terminate()

    def test_own_pid_and_environment(self):
        found = host_agent.find(os.readlink("/proc/self/ns/pid"), os.getpid())
        self.assertEqual(found, os.getpid())
        self.assertIsNone(host_agent.process(2 ** 22 + 5))
        child = subprocess.Popen(["sleep", "30"], env={"MARK": "1"})
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        time.sleep(0.1)
        self.assertIs(self.agent.ask("environ", pid=child.pid, text="MARK=1"), True)
        self.assertIs(self.agent.ask("environ", pid=child.pid, text="MARK=2"), False)

    def test_a_dead_agent_is_restarted(self):
        self.agent.ask("process", pid=1)
        self.agent._process.kill()
        self.agent._process.wait()
        self.assertEqual(self.agent.ask("process", pid=os.getpid())["pid"], os.getpid())

    def test_without_an_agent_no_process_is_found(self):
        with patch.object(host, "popen", side_effect=FileNotFoundError), self.assertLogs(level="WARNING"):
            self.assertEqual(self.view.process_iter(), [])


if __name__ == "__main__":
    unittest.main()
