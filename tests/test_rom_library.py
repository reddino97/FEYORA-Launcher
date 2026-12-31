"""Giochi inviati dal telefono: la console si riconosce dal contenuto, senza indovinare."""
import ipaddress
import os
import struct
import tempfile
import unittest
import zlib
from unittest.mock import patch

import requests

import helper_firewall
import rom_library
import server

PLATFORMS = server.EMU_PLATFORMS


def disc(system=b"", *, first=b"", extra=b"", raw=False):
    """Un'immagine con descrittore ISO 9660, anche come traccia grezza da 2352 byte."""
    sectors = [bytearray(2048) for _ in range(24)]
    sectors[0][:len(first)] = first
    if system:
        sectors[16][:8 + 32] = b"\x01CD001\x01\x00" + system.ljust(32)
    sectors[20][:len(extra)] = extra
    if raw:
        head = b"\x00" + b"\xff" * 10 + b"\x00" + b"\x00\x02\x00\x02" + bytes(8)
        return b"".join(head + bytes(item) + bytes(280) for item in sectors)
    return b"".join(bytes(item) for item in sectors)


def compressed(image):
    blocks = [image[at:at + 2048] for at in range(0, len(image), 2048)]
    data, index, at = b"", [], 24 + 4 * (len(blocks) + 1)
    for block in blocks:
        worker = zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = worker.compress(block) + worker.flush()
        index.append(at + len(data))
        data += packed
    index.append(at + len(data))
    return struct.pack("<4sIQIBBH", b"CISO", 24, len(image), 2048, 1, 0, 0) + struct.pack(
        f"<{len(index)}I", *index) + data


def pbp(category):
    keys, value = b"CATEGORY\0", category + b"\0"
    sfo = struct.pack("<4sIIII", b"\0PSF", 0x101, 36, 36 + len(keys), 1) + struct.pack(
        "<HHIII", 0, 0x204, len(value), 4, 0) + keys + value
    return struct.pack("<4sII", b"\0PBP", 0x10000, 40).ljust(40, b"\0") + sfo


class RecogniseTests(unittest.TestCase):
    def place(self, name, head=b"", size=0):
        return rom_library.recognise(name, head, size or len(head), PLATFORMS)

    def test_the_extension_is_enough_when_only_one_console_uses_it(self):
        for name, place in (("a.xci", "switch"), ("a.3ds", "3ds"), ("a.WUA", "wiiu"), ("a.pkg", "ps3"),
                            ("a.sfc", "retroarch"), ("a.gba", "retroarch"), ("a.zso", "ps2"),
                            ("a.gdi", "retroarch/Dreamcast")):
            self.assertEqual(self.place(name), place, name)

    def test_the_content_decides_between_consoles(self):
        ps1, ps2 = b"BOOT = cdrom:\\SLUS_000.01;1", b"BOOT2 = cdrom0:\\SLUS_200.01;1"
        wii = bytes(0x18) + b"\x5d\x1c\x9e\xa3" + bytes(64)
        cube = bytes(0x1c) + b"\xc2\x33\x9f\x3d" + bytes(64)
        rvz = lambda kind: b"RVZ\x01".ljust(0x48, b"\0") + struct.pack(">I", kind)      # noqa: E731
        ps3 = bytearray(disc(b"PS3VOLUME"))
        ps3[2048:2060] = b"PlayStation3"
        for name, head, place in (
                ("a.iso", disc(b"PLAYSTATION", extra=ps2), "ps2"),
                ("a.iso", disc(b"PLAYSTATION", extra=ps1), "ps1"),
                ("a.bin", disc(b"PLAYSTATION", extra=ps1, raw=True), "ps1"),
                ("a.iso", disc(b"PSP GAME"), "psp"), ("a.cso", compressed(disc(b"PSP GAME")), "psp"),
                ("a.cso", compressed(disc(b"PLAYSTATION", extra=ps2)), "ps2"),
                ("a.iso", bytes(ps3), "ps3"), ("a.iso", wii, "wii"), ("a.iso", cube, "gamecube"),
                ("a.rvz", rvz(1), "gamecube"), ("a.rvz", rvz(2), "wii"), ("a.wbfs", b"WBFS", "wii"),
                ("a.pbp", pbp(b"ME"), "ps1"), ("a.pbp", pbp(b"EG"), "psp"),
                ("a.bin", disc(first=b"SEGA SEGASATURN ", raw=True), "retroarch/Saturn"),
                ("a.bin", bytes(0x100) + b"SEGA MEGA DRIVE ", "retroarch")):
            self.assertEqual(self.place(name, head), place, (name, place))
        self.assertEqual(self.place("a.iso", disc(b"PLAYSTATION"), 4 << 30), "ps2")

    def test_what_is_not_certain_is_asked(self):
        for name, head in (("a.iso", b""), ("a.iso", disc(b"PLAYSTATION")), ("a.chd", b"MComprHD"),
                           ("a.cue", b'FILE "a.bin" BINARY'), ("a.cso", b"CISO" + b"\xff" * 40),
                           ("a.pbp", b"\0PBP" + b"\xff" * 60), ("a.cso", b"CISO")):
            self.assertEqual(self.place(name, head), "", name)
            self.assertGreater(len(rom_library.places(name, PLATFORMS)), 1)

    def test_refuses_what_no_emulator_would_open(self):
        archive = lambda name: b"PK\x03\x04" + bytes(22) + struct.pack("<HH", len(name), 0) + name      # noqa: E731
        self.assertEqual(self.place("a.zip", archive(b"gioco.nes")), "retroarch")
        for name, head, reason in (("a.zip", archive(b"gioco.iso"), "archive"),
                                   ("foto.jpg", b"", "unsupported"), ("LEGGIMI.md", b"# Ciao", "unsupported")):
            with self.assertRaisesRegex(ValueError, reason):
                self.place(name, head)

    def test_names_cannot_leave_the_folder(self):
        self.assertEqual(rom_library.safe_name("../../etc/Pokémon [!] (Europe).3ds"), "Pokémon [!] (Europe).3ds")
        for name in ("", "..", ".nascosto.iso", "a\0.iso", "a:b.iso", "CON.iso", "a" * 250 + ".iso", "a/"):
            self.assertEqual(rom_library.safe_name(name), "", name)

    def test_every_disc_folder_selects_a_core(self):
        with tempfile.TemporaryDirectory() as folder:
            for place in rom_library.DISC_PLACES:
                path = os.path.join(folder, place.partition("/")[2], "a.chd")
                self.assertTrue(rom_library.emulators_linux._wanted_cores(path, folder), place)


class UploadTests(unittest.TestCase):
    """Una sessione vera, con dati e cartella personale temporanei."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        for item in (
                patch.object(server, "_steam_lan_address",
                             lambda: ("127.0.0.1", ipaddress.ip_network("127.0.0.0/8"))),
                patch.object(server, "DATA_FILE", os.path.join(self.home, "dati.json")),
                patch.object(server, "_emulator_paths", lambda _platform: ("", None)),
                patch.object(helper_firewall, "PORT", 0),
                patch.object(helper_firewall, "blocker", lambda *_: None),
                patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home})):
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(server._steam_pair_stop)
        url = server.steam_setup_start({"section": "files"})["url"]
        self.base, _separator, self.token = url.replace("/connect/", "|").partition("|")

    def ask(self, path, name, body=b"", *, token=None, **query):
        return requests.post(f"{self.base}/rom/{path}/{token or self.token}", data=body, timeout=5,
                             params={"filename": name, "size": len(body), **query}, headers={"Origin": "null"})

    def games_dir(self, platform):
        return server._settings_with_defaults(server.load_data())["emulation"][platform]["games_dir"]

    def test_a_game_reaches_its_library(self):
        game = disc(b"PSP GAME")
        self.assertEqual(self.ask("check", "Gioco è.iso", game).json()["place"], "psp")
        self.assertEqual(self.games_dir("psp"), "")
        answer = self.ask("upload", "Gioco è.iso", game, place="psp")
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertIn("installa PPSSPP", answer.json()["message"])
        folder = os.path.join(os.path.realpath(self.home), "ROM", "PSP")
        self.assertEqual((self.games_dir("psp"), os.listdir(folder)), (folder, ["Gioco è.iso"]))
        self.assertEqual([item["name"] for item in server.emulator_games("psp")["games"]], ["Gioco è"])
        self.assertEqual(server.steam_setup_status()["roms"], 1)
        self.assertTrue(self.ask("check", "Gioco è.iso", size=len(game), place="psp").json()["exists"])

    def test_the_chosen_folder_is_used_and_never_overwritten(self):
        chosen = os.path.join(self.home, "Miei")
        os.mkdir(chosen)
        server.emulator_games_folder({"platform": "retroarch", "folder": chosen})
        self.assertEqual(self.ask("upload", "a.chd", b"uno", place="retroarch/Saturn").status_code, 200)
        path = os.path.join(chosen, "Saturn", "a.chd")
        self.assertEqual(self.ask("check", "a.chd", size=99, place="retroarch/Saturn").status_code, 409)
        self.assertEqual(self.ask("upload", "a.chd", b"altro", place="retroarch/Saturn").status_code, 409)
        with open(path, "rb") as file:
            self.assertEqual(file.read(), b"uno")
        os.rename(chosen, chosen + "2")         # disco scollegato
        answer = self.ask("upload", "b.chd", b"due", place="retroarch/Saturn")
        self.assertEqual((answer.status_code, os.path.exists(chosen)), (409, False))

    def test_says_which_files_are_missing(self):
        cue = b'FILE "a.bin" BINARY\n  TRACK 01 MODE2/2352\n'
        self.assertIn(".cue", self.ask("upload", "b.bin", b"x", place="ps1").json()["message"])
        answer = self.ask("upload", "a.cue", cue, place="ps1").json()
        self.assertEqual((answer["complete"], "a.bin" in answer["message"]), (False, True))
        self.assertTrue(self.ask("upload", "a.bin", b"x", place="ps1").json()["complete"])

    def test_a_partial_or_refused_file_leaves_nothing(self):
        self.assertEqual(self.ask("upload", "a.nsp", b"corto", size=99, place="switch").status_code, 400)
        self.assertEqual(self.ask("upload", "a.nsp", b"lungo", size=2, place="switch").status_code, 400)
        self.assertEqual(os.listdir(os.path.join(self.home, "ROM", "Switch")), [])
        for query in ({"place": "ps1"}, {"place": "../ps1"}, {"place": ""}):
            self.assertEqual(self.ask("upload", "a.nsp", b"x", **query).status_code, 400, query)
        self.assertEqual(self.ask("upload", "a.nsp", b"x", place="switch", token="altro").status_code, 404)
        with patch.object(server, "ROM_FREE_SPACE", 1 << 62):
            self.assertEqual(self.ask("check", "a.nsp", size=5, place="switch").status_code, 507)
        self.assertEqual(server.steam_setup_status()["roms"], 0)


if __name__ == "__main__":
    unittest.main()
