"""close-steam.sh con processi finti, in uno spazio dei processi a parte: lo Steam vero non si vede."""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "linux_session", "close-steam.sh")
ISOLATED = ["bwrap", "--unshare-pid", "--die-with-parent", "--dev-bind", "/", "/", "--proc", "/proc"]


def can_isolate():
    return (sys.platform.startswith("linux") and shutil.which("bwrap")
            and subprocess.run([*ISOLATED, "true"], capture_output=True).returncode == 0)


@unittest.skipUnless(can_isolate(), "serve bubblewrap")
class CloseSteamTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        os.makedirs(f"{self.home}/bin")
        os.mkfifo(f"{self.home}/steam.pipe")
        # "steam" come processo e' una copia di sleep, come comando prende nota.
        shutil.copy(shutil.which("sleep"), f"{self.home}/steam")
        with open(f"{self.home}/bin/steam", "w", encoding="utf-8") as file:
            file.write('#!/bin/sh\necho "$@" >> "$HOME/calls"\n'
                       '[ ! -e "$HOME/obeys" ] || kill "$(cat "$HOME/client")"\n')
        os.chmod(f"{self.home}/bin/steam", 0o755)
        # I processi finti nascono adesso: per dirli vecchi si cambia l'eta' che ps racconta.
        with open(f"{self.home}/bin/ps", "w", encoding="utf-8") as file:
            file.write('#!/bin/sh\ncase "$2" in etimes=) cat "$HOME/age" ;; *) exec /usr/bin/ps "$@" ;; esac\n')
        os.chmod(f"{self.home}/bin/ps", 0o755)

    def run_script(self, before, *arguments, age=500):
        with open(f"{self.home}/age", "w", encoding="utf-8") as file:
            file.write(str(age))
        commands = textwrap.dedent(before) + textwrap.dedent('''
            sleep 0.3
            sh "$SCRIPT" "$@"; echo "code=$?"
            echo "left=$(pgrep -c -x steam)"
        ''')
        answer = subprocess.run(
            [*ISOLATED, "sh", "-c", commands, "sh", *arguments], capture_output=True, text=True,
            timeout=40, env={"HOME": self.home, "SCRIPT": SCRIPT,
                             "PATH": f"{self.home}/bin:/usr/bin:/bin"})
        values = dict(line.split("=") for line in answer.stdout.split())
        calls = ""
        if os.path.exists(f"{self.home}/calls"):
            with open(f"{self.home}/calls", encoding="utf-8") as file:
                calls = file.read().strip()
        return int(values["code"]), int(values["left"]), calls

    OPEN = '"$HOME/steam" 60 3<>"$HOME/steam.pipe" & echo $! > "$HOME/client"\n'
    LEFT_BEHIND = '"$HOME/steam" 60 &\n'

    def test_nothing_to_close(self):
        self.assertEqual(self.run_script("", "5"), (0, 0, ""))
        self.assertEqual(self.run_script("", "check")[0], 1)

    def test_steam_is_asked_to_close(self):
        open(f"{self.home}/obeys", "w").close()
        self.assertEqual(self.run_script(self.OPEN, "check")[0], 0)
        self.assertEqual(self.run_script(self.OPEN, "5"), (0, 0, "-shutdown"))

    def test_what_a_dead_steam_left_behind_is_not_steam(self):
        """Il guasto vero: gli si chiedeva di chiudersi e non rispondeva nessuno."""
        self.assertEqual(self.run_script(self.LEFT_BEHIND, "check")[0], 1)
        self.assertEqual(self.run_script(self.LEFT_BEHIND, "5"), (0, 0, ""))

    def test_steam_that_does_not_close_is_left_alone(self):
        self.assertEqual(self.run_script(self.OPEN, "2"), (1, 1, "-shutdown"))

    def test_steam_still_starting_is_open_and_never_killed(self):
        self.assertEqual(self.run_script(self.LEFT_BEHIND, "check", age=5)[0], 0)
        self.assertEqual(self.run_script(self.LEFT_BEHIND, "1", age=5), (1, 1, ""))

    def test_a_running_game_keeps_its_processes(self):
        game = self.LEFT_BEHIND + 'sh -c "sleep 60; : SteamLaunch AppId=10" &\n'
        self.assertEqual(self.run_script(game, "5"), (0, 1, ""))


if __name__ == "__main__":
    unittest.main()
