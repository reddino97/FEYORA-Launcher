import os
import sys
import tempfile
import unittest
from unittest.mock import patch

if not sys.platform.startswith("linux"):
    raise unittest.SkipTest("menu delle applicazioni solo su Linux")

import desktop_apps
import server

BASE = "[Desktop Entry]\nType=Application\n"


class DesktopAppsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.system = f"{folder.name}/home", f"{folder.name}/system"
        self.program = f"{folder.name}/programma"
        self.write(self.program, "")
        os.chmod(self.program, 0o755)
        for item in (patch.dict(os.environ, XDG_DATA_HOME=self.home, XDG_DATA_DIRS=self.system,
                                XDG_CURRENT_DESKTOP="GNOME", HOME=folder.name),
                     patch.object(desktop_apps.host, "SANDBOXED", False),
                     patch.object(desktop_apps, "_theme_name", return_value="Mio")):
            item.start()
            self.addCleanup(item.stop)
        desktop_apps.refresh()
        self.addCleanup(desktop_apps.refresh)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)

    def app(self, name, text, base=None):
        self.write(f"{base or self.system}/applications/{name}",
                   BASE + text.replace("PROG", self.program))

    def test_menu_shows_what_gnome_shows(self):
        self.app("b.desktop", "Name=Beta\nName[it]=Bèta\nExec=PROG %U\n")
        self.app("a.desktop", "Name=alfa\nExec=PROG\n[Desktop Action x]\nName=Altro\n")
        self.app("sub/c.desktop", "Name=Gamma\nExec=PROG\nOnlyShowIn=GNOME;Unity;\n")
        self.app("h1.desktop", "Name=N1\nExec=PROG\nNoDisplay=true\n")
        self.app("h2.desktop", "Name=N2\nExec=PROG\nOnlyShowIn=KDE;\n")
        self.app("h3.desktop", "Name=N3\nExec=PROG\nNotShowIn=GNOME;\n")
        self.app("h4.desktop", "Name=N4\nExec=/non/esiste\n")
        for identifier in desktop_apps.OWN_IDS:
            self.app(identifier, "Name=FEYORA\nExec=PROG\n")
        self.app("d.desktop", "Name=Delta\nExec=PROG\n")
        self.app("d.desktop", "Name=Delta\nExec=PROG\nHidden=true\n", self.home)     # tolta dall'utente
        self.assertEqual([(item["id"], item["name"]) for item in desktop_apps.applications("it")],
                         [("a.desktop", "alfa"), ("b.desktop", "Bèta"), ("sub-c.desktop", "Gamma")])

    def test_command_has_no_placeholders_and_is_never_a_shell_line(self):
        self.app("a.desktop", 'Name=A\nExec=PROG "due parole; rm" --x=%c 100%% @@u %U @@\nPath=/tmp\n')
        self.assertEqual(desktop_apps.command("a.desktop"),
                         ([self.program, "due parole; rm", "--x=", "100%"], "/tmp"))
        self.assertEqual(desktop_apps.tracked_program([self.program]), self.program)
        self.assertEqual(desktop_apps.tracked_program(["/usr/bin/flatpak", "run", "x"]), "")
        with self.assertRaises(FileNotFoundError):
            desktop_apps.command("manca.desktop")

    def test_icon_comes_from_the_theme_then_from_the_common_one(self):
        self.app("a.desktop", "Name=A\nExec=PROG\nIcon=ico\n")
        self.app("b.desktop", "Name=B\nExec=PROG\nIcon=/etc/passwd\n")
        self.write(f"{self.system}/icons/hicolor/48x48/apps/ico.png", "")
        self.write(f"{self.system}/icons/hicolor/256x256/apps/ico.png", "")
        self.assertEqual(desktop_apps.icon("a.desktop"),
                         f"{self.system}/icons/hicolor/256x256/apps/ico.png")
        self.write(f"{self.system}/icons/Mio/scalable/apps/ico.svg", "")
        desktop_apps.refresh()
        self.assertEqual(desktop_apps.icon("a.desktop"),
                         f"{self.system}/icons/Mio/scalable/apps/ico.svg")
        self.assertIsNone(desktop_apps.icon("b.desktop"))       # solo immagini
        self.assertIsNone(desktop_apps.icon("../../a.desktop"))

    def test_added_app_is_listed_once_and_starts_its_command(self):
        self.app("a.desktop", "Name=A\nExec=PROG --gioca\n")
        data = {}
        with patch.object(server, "load_data", return_value=data), \
             patch.object(server, "save_data"):
            first = server.custom_add({"desktop_id": "a.desktop"})
            again = server.custom_add({"desktop_id": "a.desktop"})
            listed = server.installed_apps()["apps"]
            with self.assertRaises(server.HTTPException):
                server.custom_add({"desktop_id": "manca.desktop"})
        self.assertEqual((first["status"], again["status"]), ("ok", "exists"))
        self.assertEqual(len(data["custom_games"]), 1)
        self.assertEqual([(item["game_id"], item["added"]) for item in listed], [(first["id"], True)])


if __name__ == "__main__":
    unittest.main()
