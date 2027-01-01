"""Steam, Epic e Nexus: installazione e aggiornamenti, con comandi e rete finti."""
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import launchers

IMAGE = b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 64
NEWER = IMAGE + b"1"


class Home(unittest.TestCase):
    """Una home vuota, nessun pacchetto e nessun comando vero."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.commands, self.answers, self.programs = [], {}, {}
        os.chmod(self.home, 0o700)
        for target, name, value in (
                (launchers.Path, "home", lambda: self.home),
                (launchers.scanner, "_xdg_data_home", lambda: self.home / ".local/share"),
                (launchers.host, "which", self.programs.get),
                (launchers.host, "run", self.run_command),
                (launchers.platform, "machine", lambda: "x86_64")):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        launchers._updates.clear()
        launchers._checked_at = None

    def run_command(self, arguments, **_options):
        self.commands.append(arguments)
        text, code = self.answers.get(" ".join(arguments), ("", 1))
        return SimpleNamespace(stdout=text, stderr="", returncode=code)

    def arch(self):
        self.programs.update(pacman="/usr/bin/pacman", pkexec="/usr/bin/pkexec")
        self.answers.update({"pacman -Si steam": ("", 0), "pacman -Si epic-games-launcher-bin": ("", 0),
                             "pacman -T lib32-vulkan-driver": ("", 0)})

    def installs(self, command, name, path):
        """Il comando finto che, riuscendo, mette davvero il programma."""
        original = self.run_command

        def run(arguments, **options):
            if arguments[0] == "pkexec":
                self.commands.append(arguments)
                self.assertEqual(" ".join(arguments), command)
                self.programs[name] = path
                return SimpleNamespace(stdout="", stderr="", returncode=0)
            return original(arguments, **options)
        patcher = patch.object(launchers.host, "run", run)
        patcher.start()
        self.addCleanup(patcher.stop)


class PackageTests(Home):
    def test_steam_and_epic_come_from_the_system_repositories(self):
        self.arch()
        self.installs("pkexec pacman -S --needed --noconfirm -- steam", "steam", "/usr/bin/steam")
        self.assertIsNone(launchers.install("steam"))
        self.assertFalse([c for c in self.commands if "-Sy" in " ".join(c) or "-Syu" in c])

    def test_the_driver_matches_the_graphics_card(self):
        self.arch()
        del self.answers["pacman -T lib32-vulkan-driver"]
        owner = "pacman -Qqo /usr/lib/libGLX_nvidia.so.0"
        for vendor, text, wanted in (("0x1002", "", "lib32-vulkan-radeon"), ("0x8086", "", "lib32-vulkan-intel"),
                                     ("0x10de", "nvidia-580xx-utils\n", "lib32-nvidia-580xx-utils"),
                                     ("0x10de", "", "lib32-vulkan-nouveau")):
            self.answers.update({owner: (text, 0 if text else 1), f"pacman -Si {wanted}": ("", 0)})
            with patch.object(launchers, "_vendors", return_value={vendor}):
                self.assertEqual(launchers._steam_drivers(), [wanted])
        with patch.object(launchers, "_vendors", return_value=set()), self.assertRaisesRegex(launchers.LauncherError, "driver"):
            launchers._steam_drivers()

    def test_the_setup_installs_both_with_one_password(self):
        self.arch()
        self.installs("pkexec pacman -S --needed --noconfirm -- steam epic-games-launcher-bin", "steam", "/usr/bin/steam")
        self.programs["epic-games-launcher"] = None
        with patch.object(launchers, "program", side_effect=lambda key: self.programs.get("steam")):
            launchers.install_all(["steam", "epic"])
            launchers.install_all(["steam", "epic"])        # gia' presenti: nessun'altra password
        self.assertEqual(len([c for c in self.commands if c[0] == "pkexec"]), 1)
        with self.assertRaises(launchers.LauncherError):
            launchers.install_all(["nexus"])

    def test_failures_have_a_reason(self):
        self.arch()
        command = "pkexec pacman -S --needed --noconfirm -- epic-games-launcher-bin"
        for text, code, reason in (("", 126, "cancelled"), ("error: unable to lock database", 1, "busy"),
                                   ("error: failed retrieving file 'x'", 1, "outdated"), ("error: boh", 1, "failed")):
            self.answers[command] = (text, code)
            with self.assertLogs(level="WARNING"), self.assertRaisesRegex(launchers.LauncherError, reason):
                launchers.install("epic")

    def test_elsewhere_the_official_page_opens(self):
        self.assertEqual(launchers.install("steam"), "https://store.steampowered.com/about/")
        self.assertEqual([row["way"] for row in launchers.state()], ["page", "page", "appimage"])
        self.assertEqual(self.commands, [])


class NexusTests(Home):
    def setUp(self):
        super().setUp()
        self.release("0.6.4", IMAGE)

    def release(self, version, image, checksum=None):
        digest = checksum or hashlib.sha512(image).hexdigest()

        def get(url, limit, stream_to=None):
            if url.endswith(".sha512sum"):
                return f"{digest}  {launchers.ASSET}\n".encode()
            if stream_to is None:
                raise launchers.LauncherError("network")      # l'icona manca: si va avanti
            self.assertIn(f"/native-v{version}/", url)
            stream_to.write(image)
        for name, value in (("_get", get), ("_latest_nexus", lambda: (f"native-v{version}", version))):
            patcher = patch.object(launchers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @property
    def image(self):
        return self.home / ".local/opt/nexus-launcher" / launchers.ASSET

    def test_install_then_update(self):
        self.assertIsNone(launchers.install("nexus"))
        self.assertEqual(launchers.program("nexus"), str(self.image))
        self.assertEqual(self.image.stat().st_mode & 0o777, 0o700)
        row = launchers.state()[2]
        self.assertEqual((row["installed"], row["way"], row["version"]), (True, "appimage", "0.6.4"))
        self.assertEqual(launchers.check_updates(), {})

        self.release("0.10.0", NEWER)
        self.assertEqual(launchers.check_updates(), {})                 # gia' controllato da poco
        self.assertEqual(launchers.check_updates(force=True), {"nexus": "0.10.0"})
        launchers.install("nexus")
        self.assertEqual(self.image.read_bytes(), NEWER)
        row = launchers.state()[2]
        self.assertEqual((row["version"], row["update"]), ("0.10.0", ""))
        receipt = (self.image.parent / launchers.RECEIPT).read_text().splitlines()
        self.assertEqual(receipt, [launchers.RECEIPT_MAGIC, str(self.home / ".local/share/applications"),
                                   f"{hashlib.sha256(NEWER).hexdigest()} native-v0.10.0"])

    def test_an_older_release_never_replaces_it(self):
        self.release("0.10.0", NEWER)
        launchers.install("nexus")
        self.release("0.6.4", IMAGE)
        launchers.install("nexus")
        self.assertEqual(self.image.read_bytes(), NEWER)

    def test_a_wrong_checksum_or_file_is_not_installed(self):
        for image, checksum in ((IMAGE, "0" * 128), (b"#!/bin/sh\n" + b"x" * 30, None)):
            self.release("0.6.4", image, checksum)
            with self.assertRaisesRegex(launchers.LauncherError, "checksum"):
                launchers.install("nexus")
            self.assertFalse(self.image.exists())
            self.assertIsNone(launchers.program("nexus"))
        self.assertEqual(list((self.home / ".local/opt").glob(".nexus-installer.*")), [])

    def test_someone_elses_nexus_is_left_alone(self):
        self.image.parent.mkdir(parents=True, mode=0o700)
        self.image.write_bytes(b"altro")
        with self.assertRaisesRegex(launchers.LauncherError, "folder"):
            launchers.install("nexus")
        self.assertEqual(self.image.read_bytes(), b"altro")

    def test_a_packaged_nexus_is_updated_by_the_system(self):
        self.programs["nexus-launcher"] = "/usr/bin/nexus-launcher"
        with self.assertRaisesRegex(launchers.LauncherError, "system"):
            launchers.install("nexus")
        self.assertFalse(self.image.exists())


class UpdateTests(Home):
    def test_system_packages_are_only_announced(self):
        self.programs.update({"pacman": "/usr/bin/pacman", "checkupdates": "/usr/bin/checkupdates", "steam": "/usr/bin/steam",
                              "nexus-launcher": "/usr/bin/nexus-launcher"})
        self.answers.update({"pacman -Q steam": ("steam 1.0.0.87-3\n", 0),
                             "pacman -Q nexus-launcher-bin": ("nexus-launcher-bin 0.6.3-1\n", 0),
                             "checkupdates --nocolor": ("linux 7.4-1 -> 7.5-1\nsteam 1.0.0.87-3 -> 1.0.0.88-1\n", 0)})
        with patch.object(launchers, "_latest_nexus", return_value=("native-v0.6.4", "0.6.4")):
            self.assertEqual(launchers.check_updates(), {"steam": "1.0.0.88", "nexus": "0.6.4"})
        self.assertEqual([(r["way"], r["version"], r["update"]) for r in launchers.state() if r["installed"]],
                         [("system", "1.0.0.87", "1.0.0.88"), ("system", "0.6.3", "0.6.4")])
        self.assertFalse([c for c in self.commands if c[0] == "pkexec"])

    def test_a_download_stays_on_github_and_within_its_size(self):
        class Response(io.BytesIO):
            headers = {}
            url = "https://github.com/x"

            def raise_for_status(self):
                pass

            def iter_content(self, size):
                return iter(lambda: self.read(size), b"")
        with patch.object(launchers.requests, "get", side_effect=lambda *_a, **_k: Response(b"12345")):
            self.assertEqual(launchers._get("https://github.com/x", 5), b"12345")
            with self.assertRaisesRegex(launchers.LauncherError, "checksum"):
                launchers._get("https://github.com/x", 4)
            with patch.object(Response, "url", "https://evil.it/x"), self.assertRaisesRegex(launchers.LauncherError, "network"):
                launchers._get("https://github.com/x", 5)


if __name__ == "__main__":
    unittest.main()
