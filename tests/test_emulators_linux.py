import hashlib
import io
import os
import tempfile
import unittest
import zipfile
import zlib
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import emulators_linux as emulators
import server

APPIMAGE = b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\0" * 64
MEGA_DRIVE = b"\0" * 0x100 + b"SEGA MEGA DRIVE " + b"\0" * 64


def write(path, content=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as file:
        file.write(content)
    return path


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def response(content=b"", json=None, text="", url=""):
    result = MagicMock(url=url, text=text, headers={"Content-Length": str(len(content))})
    result.json.return_value = json
    result.iter_content.return_value = [content]
    result.__enter__.return_value = result
    return result


class LinuxEmulatorCase(unittest.TestCase):
    """Cartella utente finta e nessun programma reale raggiungibile."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = os.path.realpath(temporary.name)
        self.root = os.path.join(self.home, "emulators")
        self.bin = os.path.join(self.home, "bin")
        os.makedirs(self.bin)
        environment = {name: value for name, value in os.environ.items()
                       if not name.startswith(("XDG_", "FEYORA_", "APP", "LD_"))}
        environment.update(HOME=self.home, PATH=self.bin)
        for patcher in (patch.dict(os.environ, environment, clear=True),
                        patch.object(server.paths, "EMULATORS_DIR", self.root),
                        patch.object(server, "LINUX_EMULATORS", True),
                        patch.object(emulators.platform, "machine", return_value="x86_64")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def program(self, name):
        path = write(os.path.join(self.bin, name))
        os.chmod(path, 0o755)
        return path

    def appimage(self, emulator):
        path = write(emulators.appimage_path(emulator, self.root), APPIMAGE)
        os.chmod(path, 0o755)
        return path

    def core(self, name, extensions):
        cores = os.path.join(emulators._portable_retroarch(
            emulators.appimage_path("retroarch", self.root)), "cores")
        write(os.path.join(cores, name + "_libretro.info"),
              f'corename = "{name}"\nsupported_extensions = "{extensions}"\n'.encode())
        return write(os.path.join(cores, name + "_libretro.so"))


class FindTests(LinuxEmulatorCase):
    def test_every_platform_has_a_linux_specification(self):
        self.assertEqual({spec["emulator"] for spec in server.EMU_PLATFORMS.values()},
                         set(emulators.SPECS))

    def test_nothing_installed(self):
        for emulator in emulators.SPECS:
            self.assertIsNone(emulators.find(emulator, self.root))

    def test_feyora_copy_comes_before_the_system_one(self):
        self.program("pcsx2-qt")
        found = emulators.find("pcsx2", self.root)
        self.assertEqual((found.kind, found.updatable), (emulators.SYSTEM, False))
        path = self.appimage("pcsx2")
        found = emulators.find("pcsx2", self.root)
        self.assertEqual((found.kind, found.path, found.updatable), (emulators.FEYORA, path, True))

    def test_user_flatpak_is_found_and_updatable(self):
        flatpak = self.program("flatpak")
        write(os.path.join(self.home, ".local/share/flatpak/exports/bin/org.DolphinEmu.dolphin-emu"))
        found = emulators.find("dolphin", self.root)
        self.assertEqual(found.command, (flatpak, "run", "--user", "org.DolphinEmu.dolphin-emu"))
        self.assertTrue(found.updatable)

    def test_system_retroarch_without_cores_is_not_enough(self):
        self.program("retroarch")
        with patch.object(emulators, "retroarch_directories",
                          return_value=([os.path.join(self.home, "cores")], [])):
            self.assertIsNone(emulators.find("retroarch", self.root))
            write(os.path.join(self.home, "cores", "mgba_libretro.so"))
            self.assertEqual(emulators.find("retroarch", self.root).kind, emulators.SYSTEM)


class CommandTests(LinuxEmulatorCase):
    def arguments(self, emulator, **options):
        path = self.appimage(emulator)
        command = emulators.game_command(emulators.find(emulator, self.root),
                                         "/g/a b.iso", "/g", **options)
        self.assertEqual(command[0], path)
        return command[1:]

    def test_game_arguments(self):
        game = "/g/a b.iso"
        self.assertEqual(self.arguments("duckstation"), ["-batch", "-fullscreen", "--", game])
        self.assertEqual(self.arguments("pcsx2"), ["-batch", "-fullscreen", "--", game])
        self.assertEqual(self.arguments("ppsspp"), ["--fullscreen", game])
        self.assertEqual(self.arguments("rpcs3"), ["--no-gui", "--fullscreen", game])
        self.assertEqual(self.arguments("azahar"), ["-f", game])
        self.assertEqual(self.arguments("cemu"), ["-f", "-g", game])
        self.assertEqual(self.arguments("eden"), ["-f", "-g", game])
        self.assertEqual(self.arguments("retroarch", core={"path": "/c.so"}),
                         ["-L", "/c.so", "--fullscreen", game])

    def test_flatpak_sees_the_games_and_stays_inside_gamescope(self):
        installed = emulators.Installed("dolphin", emulators.FLATPAK, "/x",
                                        ("flatpak", "run", "--user", "app"), True)
        self.assertEqual(emulators.game_command(installed, "/g/a.iso", "/g"),
                         ["flatpak", "run", "--user", "--filesystem=/g:ro", "app", "--batch",
                          "--exec=/g/a.iso", "--config=Dolphin.Display.Fullscreen=True"])
        with patch.dict(os.environ, FEYORA_GAMESCOPE_SESSION="1"):
            self.assertIn("--nosocket=wayland", emulators.open_command(installed))

    def test_environment_drops_the_feyora_bundle(self):
        self.appimage("retroarch")
        installed = emulators.find("retroarch", self.root)
        with patch.dict(os.environ, APPDIR="/tmp/.mount_F", APPIMAGE="/F.AppImage",
                        GI_TYPELIB_PATH="/tmp/.mount_F/usr/lib/gi", XDG_CONFIG_HOME="/c",
                        XDG_DATA_DIRS="/tmp/.mount_F/usr/share:/usr/share",
                        LD_LIBRARY_PATH="/tmp/_MEI1", LD_LIBRARY_PATH_ORIG="/opt/lib"), \
                patch.object(emulators.sys, "frozen", True, create=True), \
                patch.object(emulators, "_fuse_available", return_value=False):
            env = emulators.environment(installed)
        for name in ("APPDIR", "APPIMAGE", "GI_TYPELIB_PATH", "LD_LIBRARY_PATH_ORIG",
                     "XDG_CONFIG_HOME"):
            self.assertNotIn(name, env)
        self.assertEqual(env["XDG_DATA_DIRS"], "/usr/share")
        self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/lib")
        self.assertEqual(env["APPIMAGE_EXTRACT_AND_RUN"], "1")
        self.assertEqual(env["DISABLE_AUTO_UPDATES"], "1")


class AutomaticCoreTests(LinuxEmulatorCase):
    def choose(self, name, content=b"x", games="roms"):
        folder = os.path.join(self.home, games)
        cores = [{"id": core + "_libretro.so"} for core in emulators.RETROARCH_CORES]
        core = emulators.automatic_core(write(os.path.join(folder, name), content), folder, cores)
        return core and core["id"].removesuffix("_libretro.so")

    def test_core_follows_the_extension(self):
        for name, core in (("a.SFC", "snes9x"), ("a.nes", "nestopia"), ("a.gba", "mgba"),
                           ("a.z64", "mupen64plus_next"), ("a.nds", "melondsds"),
                           ("a.gdi", "flycast"), ("a.txt", None)):
            self.assertEqual(self.choose(name), core, name)

    def test_mega_drive_roms_are_not_confused_with_other_files(self):
        self.assertEqual(self.choose("gioco.bin", MEGA_DRIVE), "genesis_plus_gx")
        self.assertEqual(self.choose("gioco.md", MEGA_DRIVE), "genesis_plus_gx")
        self.assertIsNone(self.choose("traccia.bin", b"\0" * 600))
        self.assertIsNone(self.choose("LEGGIMI.md", b"# Titolo\n"))

    def test_zip_uses_the_rom_inside_or_the_arcade_core(self):
        self.assertEqual(self.choose("a.zip", make_zip({"a.gba": b"x", "note.txt": b"x"})), "mgba")
        self.assertEqual(self.choose("mslug.zip", make_zip({"201-p1.p1": b"x"})), "fbneo")
        self.assertEqual(self.choose("rotto.zip", b"non uno zip"), "fbneo")
        self.assertIsNone(self.choose("neogeo.zip", make_zip({"sp-s2.sp1": b"x"})))

    def test_discs_use_the_folder_name(self):
        self.assertEqual(self.choose("Dreamcast/a.chd"), "flycast")
        self.assertEqual(self.choose("a.cue", games="Sega Saturn"), "mednafen_saturn")
        self.assertIsNone(self.choose("a.cue"))


class SystemFileTests(LinuxEmulatorCase):
    def test_folders_match_the_linux_emulators(self):
        for emulator, expected in (("duckstation", ".local/share/duckstation/bios"),
                                   ("pcsx2", ".config/PCSX2/bios"), ("cemu", ".local/share/Cemu")):
            self.appimage(emulator)
            self.assertEqual(server._emulator_system_dir(emulator, ""),
                             os.path.join(self.home, expected))

    def test_flatpak_feyora_finds_the_folder_duckstation_uses_on_the_system(self):
        # Il Flatpak di FEYORA imposta sempre XDG_CONFIG_HOME, ma l'emulatore non la riceve.
        self.appimage("duckstation")
        config = os.path.join(self.home, ".config")
        with patch.object(emulators.host, "SANDBOXED", True), \
                patch.object(emulators, "find", return_value=emulators.Installed(
                    "duckstation", emulators.FEYORA, "/x/DuckStation.AppImage", ("/x",))), \
                patch.dict(os.environ, XDG_CONFIG_HOME=config):
            self.assertEqual(server._emulator_system_dir("duckstation", ""),
                             os.path.join(self.home, ".local/share/duckstation/bios"))
            os.environ["HOST_XDG_CONFIG_HOME"] = config
            self.assertEqual(server._emulator_system_dir("duckstation", ""),
                             os.path.join(config, "duckstation/bios"))

    def test_received_files_are_copied_but_newer_ones_are_kept(self):
        self.appimage("cemu")
        source = write(os.path.join(self.root, "system-files", "Cemu", "keys.txt"), b"vecchio")
        server._integrate_staged_emulator_files("cemu", os.path.join(self.root, "Cemu"))
        target = os.path.join(self.home, ".local/share/Cemu/keys.txt")
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(server._helper_system_file_statuses()["cemu_keys"]["state"], "ready")
        write(target, b"modificato")
        os.utime(source, (1, 1))
        server._integrate_staged_emulator_files("cemu", os.path.join(self.root, "Cemu"))
        with open(target, "rb") as file:
            self.assertEqual(file.read(), b"modificato")

    def test_missing_bios_respects_the_folder_chosen_in_the_emulator(self):
        self.appimage("pcsx2")
        installed = emulators.find("pcsx2", self.root)
        default = os.path.join(self.home, ".config/PCSX2/bios")
        self.assertEqual(emulators.missing_bios("pcsx2", installed), default)
        write(os.path.join(default, "note.txt"))
        self.assertEqual(emulators.missing_bios("pcsx2", installed), default)
        chosen = os.path.join(self.home, "miei")
        write(os.path.join(chosen, "ps1.bin"), b"\0" * 512 * 1024)     # troppo piccolo per PS2
        write(os.path.join(self.home, ".config/PCSX2/inis/PCSX2.ini"),
              f"[UI]\nBios = no\n[Folders]\nBios = {self.home}/miei\n".encode())
        self.assertEqual(emulators.missing_bios("pcsx2", installed), chosen)
        write(os.path.join(chosen, "ps2.bin"), b"\0" * 4 * 1024 * 1024)
        self.assertIsNone(emulators.missing_bios("pcsx2", installed))
        self.assertIsNone(emulators.missing_bios("ppsspp", installed))


class InstallTests(LinuxEmulatorCase):
    def release(self, content, digest=None):
        name = "PPSSPP-v2.0.2-anylinux-x86_64.AppImage"
        url = f"https://github.com/hrydgard/ppsspp/releases/download/v2.0.2/{name}"
        return [response(json={"assets": [
            {"name": name + ".zsync", "browser_download_url": url + ".zsync"},
            {"name": name, "browser_download_url": url, "size": len(content),
             "digest": "sha256:" + (digest or hashlib.sha256(content).hexdigest())}]}),
            response(content, url=url)]

    def install(self, content, **options):
        with patch.object(server.requests, "get", side_effect=self.release(content, **options)):
            return server._install_emulator("psp", force_update=os.path.exists(
                emulators.appimage_path("ppsspp", self.root)))

    def test_appimage_is_installed_and_updated(self):
        folder, executable = self.install(APPIMAGE)
        self.assertEqual(executable, os.path.join(self.root, "PPSSPP", "PPSSPP.AppImage"))
        self.assertTrue(os.access(executable, os.X_OK))
        self.install(APPIMAGE + b"nuovo")
        with open(executable, "rb") as file:
            self.assertTrue(file.read().endswith(b"nuovo"))
        self.assertEqual(os.listdir(self.root), ["PPSSPP"])

    def test_bad_downloads_keep_the_previous_version(self):
        _folder, executable = self.install(APPIMAGE)
        for content, options in ((b"<html>errore</html>", {}), (APPIMAGE + b"?", {"digest": "0" * 64})):
            with self.assertRaises(ValueError):
                self.install(content, **options)
            with open(executable, "rb") as file:
                self.assertEqual(file.read(), APPIMAGE)

    def test_system_emulator_is_not_replaced(self):
        self.program("PPSSPPSDL")
        with self.assertRaisesRegex(ValueError, "gestito dal sistema"):
            emulators.install("ppsspp", self.root, download=None, extract=None, update=True)

    def test_eden_link_is_read_from_the_official_page(self):
        link = "https://stable.eden-emu.dev/v0.2.1/Eden-Linux-v0.2.1-amd64-gcc-standard.AppImage"
        page = f'<a href="{link}.zsync">z</a><a href="{link}">Linux</a>'
        with patch.object(emulators.requests, "get", return_value=response(text=page)):
            self.assertEqual(emulators.resolve_package("eden")["url"], link)

    def test_retroarch_installs_verified_cores_and_keeps_user_files(self):
        library = b"core"
        archives = {"mgba": library, "snes9x": b"manomesso"}
        index = "".join(f"2026-12-28 {zlib.crc32(library):08x} {core}_libretro.so.zip\n"
                        for core in archives)

        def get(url, **_options):
            if url.endswith(".index-extended"):
                return response(text=index)
            if url == emulators.RETROARCH_INFO_URL:
                return response(make_zip({"mgba_libretro.info": b'corename = "mGBA"\n'
                                          b'supported_extensions = "gba"\n'}))
            core = url.rsplit("/", 1)[-1].removesuffix("_libretro.so.zip")
            return response(make_zip({f"{core}_libretro.so": archives[core]}))

        def extract(_archive, folder):
            write(os.path.join(folder, "RetroArch-Linux-x86_64", "RetroArch-Linux-x86_64.AppImage"),
                  APPIMAGE)

        config = write(emulators._portable_retroarch(
            emulators.appimage_path("retroarch", self.root)) + "/retroarch.cfg", b"mio")
        with patch.object(emulators.requests, "get", side_effect=get), \
                patch.object(emulators, "resolve_package", return_value={"name": "r.7z"}), \
                self.assertLogs(level="WARNING"):
            emulators.install("retroarch", self.root, extract=extract,
                              download=lambda _package, path: write(path))
        self.assertEqual([core["name"] for core in server._retroarch_cores()], ["mGBA"])
        with open(config, "rb") as file:
            self.assertEqual(file.read(), b"mio")

    def test_dolphin_uses_a_user_flatpak(self):
        with self.assertRaisesRegex(ValueError, "Flatpak non è installato"):
            emulators.install("dolphin", self.root, download=None, extract=None)
        self.program("flatpak")
        export = os.path.join(self.home, ".local/share/flatpak/exports/bin/org.DolphinEmu.dolphin-emu")

        def run(command, **_options):
            if command[1] == "install":
                write(export)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with patch.object(emulators.subprocess, "run", side_effect=run) as calls:
            installed = emulators.install("dolphin", self.root, download=None, extract=None)
        self.assertEqual(installed.path, export)
        self.assertTrue(all("--user" in call.args[0] for call in calls.call_args_list))

    def test_flatpak_errors_are_reported(self):
        self.program("flatpak")
        failed = SimpleNamespace(returncode=1, stdout="", stderr="avviso\nerrore: spazio esaurito\n")
        with patch.object(emulators.subprocess, "run", return_value=failed), \
                self.assertRaisesRegex(RuntimeError, "spazio esaurito"):
            emulators.install("dolphin", self.root, download=None, extract=None)


class ServerTests(LinuxEmulatorCase):
    def setUp(self):
        super().setUp()
        self.games = os.path.join(self.home, "roms")
        self.data = {"settings": {"hud_enabled": False, "emulation": {
            name: {"games_dir": self.games} for name in ("retroarch", "ps2", "psp")}}}
        for patcher in (patch.object(server, "load_data", return_value=self.data),
                        patch.object(server, "save_data"),
                        patch.object(server.cache_manager, "set_game_mode")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_retroarch_lists_and_launches_with_the_automatic_core(self):
        retroarch = self.appimage("retroarch")
        mgba, snes = self.core("mgba", "gba"), self.core("snes9x", "sfc|zip")
        game = write(os.path.join(self.games, "a.gba"))
        write(os.path.join(self.games, "b.sfc"))
        write(os.path.join(self.games, "note.txt"))
        status = server.emulator_status("retroarch")
        self.assertTrue(status["automatic_core"] and status["updatable"])
        self.assertFalse(status["system_managed"])
        self.assertEqual([item["name"] for item in server.emulator_games("retroarch")["games"]],
                         ["a", "b"])
        self.assertEqual(server._emulator_game_by_id(self.data, game)["platform"], "retroarch")
        with patch.object(server.subprocess, "Popen") as launch:
            server.emulator_launch({"platform": "retroarch", "path": game})
        self.assertEqual(launch.call_args.args[0], [retroarch, "-L", mgba, "--fullscreen", game])
        # Una scelta manuale vale per tutti i giochi.
        self.data["settings"]["emulation"]["retroarch"]["core"] = os.path.basename(snes)
        self.assertEqual([item["name"] for item in server.emulator_games("retroarch")["games"]], ["b"])

    def test_missing_bios_is_explained_before_launching(self):
        self.appimage("pcsx2")
        game = write(os.path.join(self.games, "a.iso"))
        with patch.object(server.subprocess, "Popen") as launch, \
                self.assertRaises(server.HTTPException) as error:
            server.emulator_launch({"platform": "ps2", "path": game})
        self.assertIn("~/.config/PCSX2/bios", error.exception.detail)
        launch.assert_not_called()

    def test_open_starts_the_emulator_without_a_game(self):
        with self.assertRaises(server.HTTPException):
            server.emulator_open({"platform": "psp"})
        path = self.appimage("ppsspp")
        with patch.object(server.subprocess, "Popen") as launch:
            server.emulator_open({"platform": "psp"})
        self.assertEqual(launch.call_args.args[0], [path])
        self.assertEqual(launch.call_args.kwargs["cwd"], self.home)

    def test_folder_picker_uses_the_user_folders(self):
        os.makedirs(os.path.join(self.home, "Scaricati", ".nascosta"))
        os.makedirs(os.path.join(self.home, "Scaricati", "Giochi"))
        write(os.path.join(self.home, ".config/user-dirs.dirs"),
              b'XDG_DOWNLOAD_DIR="$HOME/Scaricati"\nXDG_DESKTOP_DIR="$HOME/"\n')
        entries = server.emulator_directories(None)["entries"]
        self.assertEqual([entry["name"] for entry in entries][:2], ["Cartella personale", "Scaricati"])
        self.assertEqual(entries[-1]["path"], "/")
        self.assertEqual([entry["name"] for entry in
                          server.emulator_directories(entries[1]["path"])["entries"]], ["Giochi"])


if __name__ == "__main__":
    unittest.main()
