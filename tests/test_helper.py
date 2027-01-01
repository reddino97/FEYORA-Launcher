"""FEYORA Helper: la pagina sul telefono, la sessione, il telecomando su Linux e il firewall."""
import io
import ipaddress
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from unittest.mock import MagicMock, patch

import requests
from PIL import Image

import gamescope_discord
import helper_devices
import helper_firewall
import helper_page
import server

LAN = ipaddress.ip_network("192.168.1.0/24")


def page(language="it", **changes):
    options = {
        "accent": "feyora", "accounts": {"steam": "local", "epic": "local", "xbox": "nexus"},
        "files": server.EMU_HELPER_FILES, "remote": False, "remote_available": True,
        "statuses": {kind: {"state": "missing", "detail": "dettaglio", "detail_en": "detail"}
                     for kind in server.EMU_HELPER_FILES}}
    return helper_page.render("gettone", language, **{**options, **changes})


class PageTests(unittest.TestCase):
    def test_says_when_no_sign_in_is_needed(self):
        text = page()
        self.assertEqual(text.count("non serve accedere"), 2)
        self.assertIn("facoltativo", text)
        self.assertIn("no sign-in needed", page("en-US,en;q=0.9"))

    def test_needs_nothing_from_outside(self):
        text = page()
        self.assertNotRegex(text, r'(?:src|srcset)="(?!data:)')
        self.assertNotRegex(text, r"url\((?!data:)")
        self.assertIn("data:image/png;base64,", text)
        self.assertIn("data:font/woff2;base64,", text)

    def test_opens_on_the_requested_section_but_a_sign_in_wins(self):
        self.assertIn('"section": "files"', page(section="files"))
        self.assertIn('"section": "remote"', page(section="qualcosa"))
        self.assertIn('"section": "accounts"', page(remote_available=False))
        self.assertIn('"section": "accounts", "forced": true',
                      page(section="files", message="Fatto"))

    def test_photos_are_loaded_only_from_feyora_and_names_are_escaped(self):
        name = 'Uno & "due" 100%?_2026-01-02_10-11-12.png'
        text = page(photos=[{"name": name, "game": 'Uno & "due"', "taken": 0, "size": 9}])
        address = "/photo/" + urllib.parse.quote(name, safe="") + "/gettone"
        self.assertIn(f'src="{address}?small=1"', text)
        self.assertIn(f'href="{address}?download=1"', text)
        self.assertNotIn('"due" 100', text)
        self.assertIn("Nessuna cattura", page())
        self.assertIn('href="/backup/gettone"', page())

    def test_messages_cannot_inject_markup(self):
        text = page(message="</script><script>alert(1)</script>", failed=True)
        self.assertNotIn("<script>alert(1)", text)
        self.assertIn('class="notice bad"', text)

    def test_without_the_overlay_explains_how_to_get_the_remote(self):
        text = page(remote_available=False, remote=True)
        self.assertIn("Impostazioni → HUD", text)
        self.assertNotIn('id="pad"', text)
        self.assertIn('"remote": false', text)

    def test_linux_page_never_mentions_windows(self):
        for state in ("nexus", "signin", "missing"):
            self.assertNotIn("Windows", page(accounts={"steam": "none", "epic": "none", "xbox": state}))


class LinkTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "serve Node")
    def test_the_phone_computes_the_same_answer(self):
        pairs = [("k" * size, "n" * (size * 3 % 130)) for size in (1, 43, 63, 64, 65, 200)] + [("è", "日本")]
        program = ("const location={hash:''},localStorage={getItem:()=>''};" + helper_page.LINK
                   + f"console.log(JSON.stringify({json.dumps(pairs)}.map(([k,n])=>Link.hmac(k,n))))")
        done = subprocess.run(["node", "-e", program], capture_output=True, text=True, timeout=30, check=True)
        self.assertEqual(json.loads(done.stdout), [helper_devices.proof(*pair) for pair in pairs])

    def test_the_qr_window_shows_no_address(self):
        static = os.path.join(os.path.dirname(helper_page.__file__), "static")
        with open(os.path.join(static, "index.html"), encoding="utf-8") as file:
            self.assertNotIn("steam-setup-link", file.read())
        with open(os.path.join(static, "app.js"), encoding="utf-8") as file:
            self.assertNotIn("data.url", file.read())


class SessionTests(unittest.TestCase):
    """Una sessione vera, sul solo computer locale."""

    def setUp(self):
        self.overlay = MagicMock(**{"has_overlay.return_value": True})
        for target, name, value in (
                (server, "_steam_lan_address", lambda: ("127.0.0.1", ipaddress.ip_network("127.0.0.0/8"))),
                (server, "hud_controller", self.overlay), (helper_firewall, "PORT", 0),
                (helper_firewall, "blocker", lambda *_: None),
                (server.steam_local, "available", lambda _folder: True)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for target, name, value in ((helper_devices.paths, "DATA_DIR", folder.name),):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        helper_devices.withdraw()
        self.addCleanup(server._helper_close)
        self.addCleanup(server._steam_pair_stop)

    def start(self, **payload):
        answer = server.steam_setup_start(payload)
        self.base, _separator, self.token = answer["url"].partition("#")[0].replace("/connect/", "|").partition("|")
        return answer

    def post(self, path, body=None):
        return requests.post(f"{self.base}{path}/{self.token}", json=body or {}, timeout=5)

    def test_the_same_qr_stays_valid_and_survives_the_closed_window(self):
        first = self.start(section="files")
        self.assertEqual(self.start(section="accounts")["url"], first["url"])
        self.assertFalse(server.steam_setup_status()["seen"])
        response = requests.get(first["url"], timeout=5)
        self.assertEqual(response.status_code, 200)
        self.assertIn("img-src 'self' data:;", response.headers["Content-Security-Policy"])
        self.assertTrue(server.steam_setup_status()["seen"])
        self.assertTrue(server.steam_setup_stop()["kept"])
        self.assertEqual(requests.get(first["url"], timeout=5).status_code, 200)
        self.assertEqual(self.post("/session/end").status_code, 200)
        deadline = time.time() + 5
        while server.steam_setup_status()["status"] != "stopped" and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(server.steam_setup_status(), {"status": "stopped", "paired": 0})

    def key(self, answer):
        return answer["url"].partition("#")[2].split(".")

    def knock(self, device, key, path="/app/enter", nonce=None):
        nonce = nonce or requests.post(f"{self.base}/app/nonce", timeout=5).json()["nonce"]
        return requests.post(f"{self.base}{path}", timeout=5, json={
            "id": device, "nonce": nonce, "proof": helper_devices.proof(key, nonce)})

    def test_a_phone_that_scanned_once_gets_back_in(self):
        device, key = self.key(self.start())
        port = server._steam_setup["port"]
        self.assertEqual(self.knock(device, key).json(), {"token": self.token})
        self.assertEqual(oct(os.stat(helper_devices._file()).st_mode & 0o777), "0o600")
        server.steam_setup_stop()
        server._steam_pair_stop()                                   # sessione finita, FEYORA ancora aperta
        self.assertEqual(server.steam_setup_status(), {"status": "stopped", "paired": 1})
        answer = self.knock(device, key)
        self.assertNotEqual(answer.json()["token"], self.token)
        page = requests.get(f"{self.base}/connect/{answer.json()['token']}", timeout=5)
        self.assertEqual(page.status_code, 200)
        server._steam_pair_stop()                                   # FEYORA chiusa e riaperta
        server._helper_close()
        with patch.object(helper_firewall, "PORT", port):
            server._helper_resume()
        self.assertEqual(self.knock(device, key).status_code, 200)

    def test_the_key_never_travels_and_an_answer_works_once(self):
        device, key = self.key(self.start())
        nonce = requests.post(f"{self.base}/app/nonce", timeout=5).json()["nonce"]
        self.assertEqual(self.knock(device, key, nonce=nonce).status_code, 200)
        self.assertEqual(self.knock(device, key, nonce=nonce).status_code, 403)     # gia' usata
        self.assertEqual(self.knock(device, key, nonce="inventato").status_code, 403)
        self.assertEqual(self.knock(device, "altra").status_code, 403)
        self.assertEqual(self.knock("altro", key).status_code, 403)

    def test_only_an_open_qr_adds_a_phone_and_each_phone_has_its_key(self):
        first = self.key(self.start())
        self.assertEqual(self.knock(*first).status_code, 200)
        second = self.key(self.start())
        self.assertNotEqual(first, second)
        server.steam_setup_stop()                                   # finestra chiusa senza scansionare
        self.assertEqual(self.knock(*second).status_code, 403)
        self.assertEqual(helper_devices.count(), 1)

    def test_a_forgotten_phone_needs_the_qr_again(self):
        device, key = self.key(self.start())
        self.knock(device, key)
        self.assertEqual(self.knock(device, key, "/app/forget").status_code, 200)
        self.assertEqual(self.knock(device, key).status_code, 403)
        self.knock(*self.key(self.start()))
        server.helper_forget_all()
        self.assertEqual(helper_devices.count(), 0)
        self.assertIsNone(server._helper_running)

    def test_without_phones_nothing_listens_at_startup(self):
        with patch.object(server, "_helper_listen") as listen:
            server._helper_resume()
        listen.assert_not_called()

    def test_the_open_door_holds_no_data_and_answers_only_here(self):
        self.start()
        door = requests.get(f"{self.base}/", timeout=5)
        self.assertEqual(door.status_code, 200)
        self.assertNotIn(self.token, door.text)
        self.assertEqual(requests.get(f"{self.base}/icon.png", timeout=5).headers["Content-Type"], "image/png")
        self.assertEqual(requests.get(f"{self.base}/ping", headers={"Host": "altro.example"}, timeout=5).status_code, 403)
        foreign = requests.get(f"{self.base}/ping", headers={"Origin": "http://altro.example"}, timeout=5)
        self.assertNotIn("Access-Control-Allow-Origin", foreign.headers)

    def test_the_computer_name_works_as_an_address(self):
        with patch.object(server.socket, "gethostname", return_value="Salotto.lan"):
            self.start()
            port = server._steam_setup["port"]
            self.assertEqual(server._helper_place()["urls"], [self.base, f"http://salotto.local:{port}"])
            named = {"Host": f"salotto.local:{port}", "Origin": f"http://salotto.local:{port}"}
            self.assertEqual(requests.post(f"{self.base}/remote/disable/{self.token}", headers=named, timeout=5).status_code, 200)

    def test_closing_the_window_ends_a_session_nobody_used(self):
        self.start()
        self.assertFalse(server.steam_setup_stop()["kept"])
        self.assertEqual(server.steam_setup_status(), {"status": "stopped", "paired": 0})

    def test_use_extends_the_session_only_up_to_the_limit(self):
        self.start()
        pair = server._steam_setup
        pair["expires"] = time.time() + 5
        requests.get(f"{self.base}/connect/{self.token}", timeout=5)
        self.assertGreater(pair["expires"], time.time() + 500)
        pair["started"] = time.time() - server.HELPER_MAX_SECONDS + 3
        pair["expires"] = time.time() + 1
        requests.get(f"{self.base}/connect/{self.token}", timeout=5)
        self.assertLess(pair["expires"], time.time() + 10)

    def test_a_new_session_can_reuse_the_same_port(self):
        self.start()
        port = server._steam_setup["port"]
        requests.get(f"{self.base}/connect/{self.token}", timeout=5)
        server._steam_setup["status"] = "complete"
        with patch.object(helper_firewall, "PORT", port):
            self.start()
        self.assertEqual(server._steam_setup["port"], port)
        self.assertEqual(server._steam_setup["status"], "waiting")

    def test_a_wrong_token_opens_nothing(self):
        self.start()
        self.assertEqual(requests.get(f"{self.base}/connect/altro", timeout=5).status_code, 404)
        self.assertFalse(server.steam_setup_status()["seen"])

    def test_photos_reach_the_phone_whole_or_small(self):
        name = "Gioco_2026-01-02_10-11-12.png"
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server.screenshots, "folder", return_value=folder):
            Image.new("RGB", (1920, 1080), "red").save(os.path.join(folder, name))
            answer = self.start(section="photos")
            self.assertIn(f"/photo/{name}/{self.token}", requests.get(answer["url"], timeout=5).text)
            whole = requests.get(f"{self.base}/photo/{name}/{self.token}?download=1", timeout=5)
            self.assertIn("attachment", whole.headers["Content-Disposition"])
            self.assertEqual(Image.open(io.BytesIO(whole.content)).size, (1920, 1080))
            small = requests.get(f"{self.base}/photo/{name}/{self.token}?small=1", timeout=5)
            self.assertEqual(Image.open(io.BytesIO(small.content)).size, (640, 360))
            for path in (f"altra.png/{self.token}", f"{name}/altro", f"..%2F{name}/{self.token}"):
                self.assertEqual(requests.get(f"{self.base}/photo/{path}", timeout=5).status_code, 404)

    def test_the_backup_is_saved_and_restored_from_the_phone(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server, "DATA_FILE", os.path.join(folder, "dati.json")), \
             patch.object(server, "_follow_play"), patch.object(server.discord_activity, "configure"):
            data = server.load_data()
            data["settings"]["sgdb_key"], data["favorites"] = "chiave", ["a"]
            server.save_data(data)
            self.start(section="files")
            saved = requests.get(f"{self.base}/backup/{self.token}", timeout=5)
            self.assertIn("FEYORA-backup-", saved.headers["Content-Disposition"])
            self.assertEqual(requests.get(f"{self.base}/backup/altro", timeout=5).status_code, 404)
            os.unlink(server.DATA_FILE)

            restore = lambda body, token=self.token, **headers: requests.post(      # noqa: E731
                f"{self.base}/backup/restore/{token}", data=body, headers=headers, timeout=5)
            self.assertEqual(restore(saved.content, "altro").status_code, 404)
            wrong = restore(b"ciao", **{"Accept-Language": "en"})
            self.assertEqual((wrong.status_code, wrong.json()["detail"]),
                             (400, "This file is not a FEYORA backup."))
            with patch.object(server.settings_backup, "MAX_BYTES", 10):
                self.assertEqual(restore(saved.content).status_code, 413)
            self.assertEqual(server.steam_setup_status()["restored"], 0)
            # I browser dei telefoni nascondono l'origine: basta il codice del QR.
            self.assertEqual(restore(saved.content, Origin="null").status_code, 200)
            self.assertEqual(server.steam_setup_status()["restored"], 1)
            data = server.load_data()
            self.assertEqual((data["settings"]["sgdb_key"], data["favorites"]), ("chiave", ["a"]))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Su Windows non passa dall'overlay")
    def test_phone_gestures_reach_the_overlay_until_the_session_ends(self):
        self.start()
        move = {"type": "mouse_move", "dx": 5, "dy": -3}
        self.assertEqual(self.post("/remote/input", move).status_code, 403)
        self.assertEqual(self.post("/remote/enable").status_code, 200)
        self.assertEqual(self.post("/remote/input", move).status_code, 200)
        self.assertEqual(self.post("/remote/input", {"type": "start"}).status_code, 400)
        server._steam_pair_stop()
        self.assertEqual([call.args[0] for call in self.overlay.remote.call_args_list],
                         [{"type": "start"}, move, {"type": "stop"}])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Su Windows non passa dall'overlay")
    def test_remote_is_refused_without_the_overlay(self):
        self.overlay.has_overlay.return_value = False
        self.start()
        response = self.post("/remote/enable")
        self.assertEqual(response.status_code, 501)
        self.assertIn("overlay", response.json()["detail"])

    def test_a_refused_password_gives_the_command_to_type(self):
        self.start()
        with patch.object(helper_firewall, "blocker", return_value="ufw"), \
             patch.object(helper_firewall, "allow", return_value=False):
            response = server.helper_open_firewall()
        self.assertEqual(response.status_code, 409)
        self.assertIn("sudo ufw allow from 127.0.0.0/8", json.loads(response.body)["command"])


class PhoneMouseTests(unittest.TestCase):
    def setUp(self):
        self.x11 = MagicMock(**{
            "center_pointer.return_value": 1080, "cardinals.return_value": [7],
            "size.return_value": (1280, 720), "pointer.return_value": (30, 40)})
        self.mouse = gamescope_discord.PadMouse(self.x11, start=False)
        self.places = []
        self.mouse.on_move = self.places.append

    def test_shows_the_pointer_only_while_the_phone_drives_it(self):
        self.mouse.remote({"type": "start"})
        self.mouse.remote({"type": "mouse_move", "dx": 4, "dy": 9})
        self.x11.center_pointer.assert_called_once()
        self.x11.move_pointer.assert_called_once_with(4, 9)
        self.assertEqual(self.places[-1], (30, 40, 1280, 720, False))
        self.mouse.remote({"type": "stop"})
        self.assertIsNone(self.places[-1])

    def test_releases_what_the_phone_left_pressed(self):
        self.mouse.remote({"type": "start"})
        self.mouse.remote({"type": "mouse_button", "button": "left", "down": True})
        self.mouse.remote({"type": "stop"})
        self.assertEqual([call.args for call in self.x11.fake_button.call_args_list],
                         [(1, True), (1, False)])

    def test_every_allowed_key_can_be_pressed(self):
        self.assertEqual(set(self.mouse.REMOTE_KEYS), set(server._REMOTE_KEY_CODES))
        self.mouse.remote({"type": "key", "key": "ENTER"})
        self.x11.fake_key.assert_called_once_with(0xFF0D)
        self.mouse.remote({"type": "type_text", "text": "è!"})
        self.assertEqual([call.args[0] for call in self.x11.fake_text.call_args_list], ["è", "!"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Overlay solo su Linux")
    def test_a_broken_line_does_not_stop_the_remote(self):
        import gamescope_overlay
        mouse = MagicMock()
        with self.assertLogs(level="ERROR"):
            receiver, sender = os.pipe()
            os.write(sender, 'non json\n{"type": "type_text", "text": "è"}\n{"type"'.encode())
            os.write(sender, b': "stop"}\n')
            os.close(sender)
            gamescope_overlay._follow_remote(gamescope_overlay._lines(receiver), mouse)
            os.close(receiver)
        self.assertEqual([call.args[0] for call in mouse.remote.call_args_list],
                         [{"type": "type_text", "text": "è"}, {"type": "stop"}])

    @unittest.skipUnless(sys.platform.startswith("linux"), "solo Linux")
    def test_a_launched_game_is_followed_and_not_taken_for_a_gesture(self):
        import gamescope_overlay
        mouse, launched = MagicMock(), MagicMock()
        gamescope_overlay._follow_remote(['{"type": "launch"}'], mouse, {"launch": launched})
        launched.assert_called_once_with()
        mouse.remote.assert_not_called()


@unittest.skipUnless(sys.platform.startswith("linux"), "Solo Linux")
class FirewallTests(unittest.TestCase):
    TUPLE = "### tuple ### {} {} 0.0.0.0/0 any {} in comment=46\n"

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for target, name, value in (
                (helper_firewall.host, "system_path", lambda path: self.folder.name + path),
                (helper_firewall.host, "which", lambda _name: None),
                (helper_firewall, "_opened", set())):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(helper_firewall.host, "run")
        self.run_command = patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, enabled="yes", rules="", policy="DROP"):
        for path, text in (("etc/ufw/ufw.conf", f"ENABLED={enabled}\n"), ("etc/ufw/user.rules", rules),
                           ("etc/default/ufw", f'DEFAULT_INPUT_POLICY="{policy}"\n')):
            path = os.path.join(self.folder.name, path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)

    def test_no_firewall_means_nothing_to_ask(self):
        self.assertIsNone(helper_firewall.blocker(28470, LAN))
        self.write(enabled="no")
        self.assertIsNone(helper_firewall.blocker(28470, LAN))
        self.write(policy="ACCEPT")
        self.assertIsNone(helper_firewall.blocker(28470, LAN))

    def test_reads_the_rules_already_there(self):
        for rule, blocked in (
                (("allow tcp", "28470", "192.168.1.0/24"), False),
                (("allow any", "any", "192.168.0.0/16"), False),
                (("allow tcp", "28000:29000", "0.0.0.0/0"), False),
                (("allow tcp", "22,80", "0.0.0.0/0"), True),
                (("allow udp", "28470", "0.0.0.0/0"), True),
                (("deny tcp", "28470", "0.0.0.0/0"), True),
                (("allow tcp", "28470", "10.0.0.0/8"), True)):
            with self.subTest(rule=rule):
                self.write(rules=self.TUPLE.format(*rule))
                self.assertEqual(helper_firewall.blocker(28470, LAN), "ufw" if blocked else None)

    def test_opens_only_this_port_and_only_for_the_home_network(self):
        self.write()
        self.run_command.return_value = subprocess.CompletedProcess((), 0, "", "")
        self.assertTrue(helper_firewall.allow(28470, LAN))
        command = self.run_command.call_args.args[0]
        self.assertEqual(command[:11], ("pkexec", "ufw", "allow", "from", "192.168.1.0/24", "to",
                                        "any", "port", "28470", "proto", "tcp"))
        self.assertIsNone(helper_firewall.blocker(28470, LAN))      # non lo richiede piu'

    def test_a_closed_password_window_changes_nothing(self):
        self.write()
        self.run_command.return_value = subprocess.CompletedProcess((), 126, "", "dismissed")
        self.assertFalse(helper_firewall.allow(28470, LAN))
        self.assertEqual(helper_firewall.blocker(28470, LAN), "ufw")

    def test_firewalld_is_opened_now_and_for_the_next_start(self):
        answers = lambda command, **_options: subprocess.CompletedProcess(      # noqa: E731
            command, 1 if "--query" in " ".join(command) else 0, "", "")
        self.run_command.side_effect = answers
        with patch.object(helper_firewall.host, "which", return_value="/usr/bin/firewall-cmd"):
            self.assertEqual(helper_firewall.blocker(28470, LAN), "firewalld")
            self.assertTrue(helper_firewall.allow(28470, LAN))
        added = [call.args[0] for call in self.run_command.call_args_list
                 if "--add-rich-rule" in " ".join(call.args[0])]
        self.assertEqual(["--permanent" in command for command in added], [True, False])


if __name__ == "__main__":
    unittest.main()
