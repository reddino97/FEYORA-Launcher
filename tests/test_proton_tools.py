"""Versioni di Proton: archivi finti, nessuna rete, Steam in una cartella temporanea."""
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from collections import namedtuple
from unittest.mock import patch

import requests
from fastapi import HTTPException

import launch_options
import proton_tools as proton
import server

CONFIG = '''"InstallConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"CompatToolMapping"
				{
					"10"
					{
						"name"		"GE-Proton11-18"
						"config"		""
						"priority"		"250"
					}
					"20"
					{
						"name"		"GE-Proton11-18"
						"config"		""
						"priority"		"250"
					}
					"30"
					{
						"name"		"proton_experimental"
						"config"		""
						"priority"		"250"
					}
				}
			}
		}
	}
}
'''
TOOL = '''"compatibilitytools"
{
  "compat_tools"
  {
    "%s"
    {
      "install_path" "."
      "display_name" "%s"
      "from_oslist"  "windows"
      "to_oslist"    "linux"
    }
  }
}
'''


def archive(name: str, extra: dict | None = None) -> bytes:
    """Un archivio come quelli di GitHub: una cartella con dentro la versione."""
    files = {f"{name}/proton": b"#!/bin/sh\n", f"{name}/version": f"1700000000 {name}\n".encode(),
             f"{name}/compatibilitytool.vdf": (TOOL % (name, name)).encode(), **(extra or {})}
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as content:
        for path, data in files.items():
            info = tarfile.TarInfo(path)
            info.size = len(data)
            content.addfile(info, io.BytesIO(data))
    return output.getvalue()


class Answer:
    def __init__(self, data=b"", document=None, url="https://objects.example/file"):
        self.data, self.document, self.url = data, document, url

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def raise_for_status(self):
        pass

    def json(self):
        return self.document

    def iter_content(self, chunk_size):
        yield self.data


@unittest.skipUnless(sys.platform.startswith("linux"), "Solo Linux")
class ProtonTests(unittest.TestCase):
    def setUp(self):
        self.steam = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.steam, ignore_errors=True)
        self.tools = os.path.join(self.steam, "compatibilitytools.d")
        os.makedirs(os.path.join(self.steam, "config"))
        os.makedirs(self.tools)
        self.config = os.path.join(self.steam, "config", "config.vdf")
        with open(self.config, "w", encoding="utf-8") as file:
            file.write(CONFIG)
        # Ne' le versioni di sistema ne' lo Steam vero di chi esegue le prove.
        for target, name, value in ((launch_options, "SYSTEM_TOOLS", ()),
                                    (launch_options, "client_running", lambda _client: False),
                                    (proton, "_latest", {})):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def add(self, name: str, managed=True):
        path = os.path.join(self.tools, name)
        os.makedirs(path)
        for file, text in (("compatibilitytool.vdf", TOOL % (name, name)),
                           ("version", f"1700000000 {name}"), ("proton", "")):
            with open(os.path.join(path, file), "w", encoding="utf-8") as output:
                output.write(text)
        if managed:
            with open(os.path.join(path, proton.MARK), "w", encoding="utf-8") as output:
                output.write("{}")
        return path

    def install(self, data: bytes, digest="", version="GE-Proton11-20", size=None):
        release = {"source": "ge", "label": "GE-Proton", "version": version,
                   "url": "https://github.com/x", "size": len(data) if size is None else size,
                   "digest": digest or hashlib.sha256(data).hexdigest()}
        with patch.object(proton, "latest", return_value=[release]), \
             patch.object(proton.requests, "get", return_value=Answer(data)) as get:
            try:
                return proton.install(self.steam, "ge")
            finally:
                self.requests = get.call_count

    def fails(self, reason: str, call, *args, **kwargs):
        with self.assertRaises(proton.ProtonError) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), reason)

    # ------------------------------------------------------------ elenco
    def test_the_list_says_who_uses_what_and_what_is_newer(self):
        self.add("GE-Proton11-18")
        self.add("GE-Proton11-9", managed=False)
        self.add("GE-Proton11-20")
        items = {item["name"]: item for item in proton.installed(self.steam)}
        self.assertEqual(list(items), ["GE-Proton11-20", "GE-Proton11-18", "GE-Proton11-9"])
        self.assertEqual([item["used"] for item in items.values()], [0, 2, 0])
        self.assertEqual([item["newer"] for item in items.values()],
                         ["", "GE-Proton11-20", "GE-Proton11-20"])
        self.assertEqual([item["managed"] for item in items.values()], [True, True, False])

    def test_a_missing_steam_is_not_an_error(self):
        self.assertEqual(proton.state(""), {"steam": False, "steam_open": False, "installed": []})
        os.remove(self.config)
        self.add("GE-Proton11-18")
        self.assertEqual(proton.state(self.steam)["installed"][0]["used"], 0)

    # ------------------------------------------------------------ ultima versione
    def releases(self, assets, cpu="x86_64_v3"):
        document = {"tag_name": "cachyos-11.0-20261204-slr", "assets": assets}
        with patch.object(proton.requests, "get", return_value=Answer(document=document)), \
             patch.object(proton, "_cpu", return_value=cpu):
            return proton._release("cachyos")

    def test_the_archive_is_the_one_for_this_processor(self):
        base = "https://github.com/CachyOS/proton-cachyos/releases/download/x/"
        names = [f"proton-cachyos-11.0-20261204-slr-{cpu}.tar.xz"
                 for cpu in ("arm64", "x86_64", "x86_64_v3")]
        assets = [{"name": name, "browser_download_url": base + name, "size": 5,
                   "digest": "sha256:" + "a" * 64} for name in names]
        for cpu in ("x86_64", "x86_64_v3"):
            self.assertTrue(self.releases(assets, cpu)["url"].endswith(f"-{cpu}.tar.xz"))
        # Senza impronta, o da un altro indirizzo, non si scarica niente.
        for change in ({"digest": None}, {"browser_download_url": "https://example.org/a"}):
            with self.assertRaises(ValueError):
                self.releases([{**asset, **change} for asset in assets])

    def test_the_latest_version_is_asked_once_an_hour(self):
        with patch.object(proton, "_release", side_effect=lambda key: {"source": key}) as ask:
            self.assertEqual(len(proton.latest()), 2)
            proton.latest()
            self.assertEqual(ask.call_count, 2)
            proton.latest(refresh=True)
            self.assertEqual(ask.call_count, 4)
        # Senza rete resta l'ultima risposta buona.
        with patch.object(proton, "_release", side_effect=requests.ConnectionError):
            self.assertEqual(len(proton.latest(refresh=True)), 2)

    # ------------------------------------------------------------ installazione
    def test_install_leaves_only_the_finished_version(self):
        self.assertEqual(self.install(archive("GE-Proton11-20")), "GE-Proton11-20")
        self.assertEqual(os.listdir(self.tools), ["GE-Proton11-20"])
        mark = os.path.join(self.tools, "GE-Proton11-20", proton.MARK)
        with open(mark, encoding="utf-8") as file:
            self.assertEqual(json.load(file), {"source": "ge", "version": "GE-Proton11-20"})
        self.install(archive("GE-Proton11-20"))
        self.assertEqual(self.requests, 0)          # c'era gia'

    def test_a_bad_archive_leaves_nothing(self):
        name = "GE-Proton11-20"
        good = archive(name)
        for data, digest in ((good, "0" * 64), (good[:200], ""), (b"non e' un archivio", ""),
                             (archive(name, {"../fuori": b"x"}), ""),
                             (archive(name, {"altra/cosa": b"x"}), "")):
            self.fails("failed", self.install, data, digest)
            self.assertEqual(os.listdir(self.tools), [])
        self.assertFalse(os.path.exists(os.path.join(self.steam, "fuori")))

    def test_install_says_why_it_cannot(self):
        disk = namedtuple("disk", "total used free")(10, 9, 1)
        with patch.object(proton.shutil, "disk_usage", return_value=disk):
            self.fails("space", self.install, archive("GE-Proton11-20"))
        with patch.object(proton, "latest", return_value=[]):
            self.fails("network", proton.install, self.steam, "ge")
        self.fails("steam", proton.install, "", "ge")
        with patch.object(proton, "_download", side_effect=requests.ConnectionError):
            self.fails("download", self.install, archive("GE-Proton11-20"))
        with proton._alone():
            self.fails("busy", self.install, archive("GE-Proton11-20"))

    def test_install_clears_what_a_power_cut_left(self):
        os.makedirs(os.path.join(self.tools, proton.STAGING + "vecchia", "content"))
        self.install(archive("GE-Proton11-20"))
        self.assertEqual(os.listdir(self.tools), ["GE-Proton11-20"])

    # ------------------------------------------------------------ rimozione e passaggio
    def test_remove_only_what_feyora_installed_and_nobody_uses(self):
        self.add("GE-Proton11-18")
        self.add("GE-Proton11-19", managed=False)
        self.add("GE-Proton11-20")
        self.fails("used", proton.remove, self.steam, "GE-Proton11-18")
        self.fails("failed", proton.remove, self.steam, "GE-Proton11-19")
        self.fails("failed", proton.remove, self.steam, "../config")
        proton.remove(self.steam, "GE-Proton11-20")
        self.assertEqual(sorted(os.listdir(self.tools)), ["GE-Proton11-18", "GE-Proton11-19"])

    def test_a_link_is_never_removed(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        shutil.move(self.add("GE-Proton11-20"), os.path.join(outside, "tool"))
        os.symlink(os.path.join(outside, "tool"), os.path.join(self.tools, "GE-Proton11-20"))
        self.fails("failed", proton.remove, self.steam, "GE-Proton11-20")
        self.assertTrue(os.path.exists(os.path.join(outside, "tool", "proton")))

    def test_move_brings_the_games_to_the_newest(self):
        self.add("GE-Proton11-18")
        self.add("GE-Proton11-20")
        self.fails("failed", proton.move, self.steam, "GE-Proton11-20")
        self.assertEqual(proton.move(self.steam, "GE-Proton11-18"),
                         {"moved": 2, "label": "GE-Proton11-20"})
        self.assertEqual(launch_options.tool_games(self.steam),
                         {"GE-Proton11-20": ["10", "20"], "proton_experimental": ["30"]})
        with open(self.config, encoding="utf-8") as file:
            self.assertEqual(file.read(), CONFIG.replace("GE-Proton11-18", "GE-Proton11-20"))

    def test_move_does_not_write_while_steam_is_open(self):
        self.add("GE-Proton11-18")
        self.add("GE-Proton11-20")
        with patch.object(launch_options, "client_running", return_value=True), \
             patch.object(launch_options, "_close_steam",
                          side_effect=launch_options.OptionsError("closed_only")) as close:
            with self.assertRaises(launch_options.OptionsError):
                proton.move(self.steam, "GE-Proton11-18")
            close.assert_not_called()
            with self.assertRaises(launch_options.OptionsError):
                proton.move(self.steam, "GE-Proton11-18", close=True)     # non si e' chiuso
            close.assert_called_once()
        with open(self.config, encoding="utf-8") as file:
            self.assertEqual(file.read(), CONFIG)

    # ------------------------------------------------------------ Epic e Nexus
    def test_epic_shows_the_version_it_uses(self):
        epic = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, epic, ignore_errors=True)
        path = os.path.join(epic, "compat", "runtime", "GE-Proton11-14")
        os.makedirs(path)
        open(os.path.join(path, "proton"), "w").close()
        with patch.object(launch_options._Json, "__init__",
                          lambda store, _path: setattr(store, "document", {"games": {}})):
            store = launch_options._Epic({"app_name": "Sugar"}, {"epic": epic})
        self.assertEqual(store.runtime, "GE-Proton11-14")

    # ------------------------------------------------------------ server
    def test_the_server_answers_with_a_reason_to_translate(self):
        with patch.object(server.scanner, "get_steam_libraries", return_value=(self.steam, [])):
            self.add("GE-Proton11-18")
            self.assertEqual(server.proton_state()["installed"][0]["name"], "GE-Proton11-18")
            for action, payload, code, detail in (
                    ("remove", {"name": "GE-Proton11-18"}, 409, "used"),
                    ("move", {"name": "GE-Proton11-18"}, 409, "failed"),
                    ("install", {"source": "altro"}, 404, "unsupported"),
                    ("altro", {}, 404, "unsupported")):
                with self.assertRaises(HTTPException) as caught:
                    server.proton_action(action, payload)
                self.assertEqual((caught.exception.status_code, caught.exception.detail),
                                 (code, detail))
            with patch.object(proton, "install", return_value="GE-Proton11-20") as install:
                self.assertEqual(server.proton_action("install", {"source": "ge"}),
                                 {"ok": True, "name": "GE-Proton11-20"})
                install.assert_called_once_with(self.steam, "ge")


if __name__ == "__main__":
    unittest.main()
