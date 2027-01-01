import ast
import pathlib
import re
import unittest

import helper_page
import server
import texts_errors
import translations
from gamescope_view import LABELS

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAME = {"HDR", "Bluetooth", "Ethernet", "Wi-Fi", "DNS", "FSR", "NIS", "OptiScaler", "NoExcuse",
        "Esc", "Tab", "OK"}        # uguali in tutte le lingue


def fields(text):
    return sorted(re.findall(r"\{\w*\}|%[a-zA-Z]", text))


def pairs(name):
    """Le coppie tr("italiano", "inglese") scritte in un file."""
    for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and len(node.args) == 2 and all(
                isinstance(item, ast.Constant) and isinstance(item.value, str) for item in node.args):
            called = node.func
            if (isinstance(called, ast.Name) and called.id == "tr") or (
                    isinstance(called, ast.Call) and getattr(called.func, "id", "") == "_helper_tr"):
                yield tuple(item.value for item in node.args)


class TableTests(unittest.TestCase):
    def test_every_row_has_every_language_and_the_same_fields(self):
        for english, row in translations._table().items():
            self.assertEqual(tuple(row), translations.CODES)
            for code, text in row.items():
                with self.subTest(english=english, code=code):
                    self.assertTrue(text.strip())
                    if not english.startswith("@"):
                        self.assertEqual(len(fields(text)), len(fields(english)))
                        self.assertEqual(set(re.findall(r"\{\w*\}", text)), set(re.findall(r"\{\w*\}", english)))

    def test_the_overlay_has_no_missing_text(self):
        table = translations._table()
        self.assertEqual(set(LABELS["it"]), set(LABELS["en"]))
        self.assertEqual([key for key, text in LABELS["en"].items()
                          if text not in table and f"@{key}" not in table and text not in SAME], [])
        for code in translations.CODES:
            self.assertEqual(set(translations.labels(LABELS, code)), set(LABELS["en"]))

    def test_the_phone_page_has_no_missing_text(self):
        table, found = translations._table(), 0
        for name in ("helper_page.py", "server.py"):
            for italian, english in pairs(name):
                found += 1
                with self.subTest(italian=italian):
                    self.assertTrue(english in table or english in SAME)
                    self.assertEqual(len(fields(italian)), len(fields(english)))
        self.assertGreater(found, 90)

    def test_every_error_has_its_translation(self):
        table = translations._table()
        for line in texts_errors.ITALIAN.strip().splitlines():
            italian, english = line.split("|")
            with self.subTest(italian=italian):
                self.assertIn(english, table)
                self.assertLessEqual(set(re.findall(r"\{\w+\}", english)), set(re.findall(r"\{\w+\}", italian)))


class LanguageTests(unittest.TestCase):
    def test_the_nearest_language_is_chosen(self):
        for tag, code in (("pt-PT,pt;q=0.9", "pt-BR"), ("de-AT", "de"), ("zh-TW", "zh"), ("it_IT", "it"),
                          ("sv,fr;q=0.5", "fr"), ("sv", "en"), ("", "en"), (None, "en")):
            with self.subTest(tag=tag):
                self.assertEqual(translations.language(tag), code)

    def test_errors_keep_names_and_unknown_text(self):
        self.assertEqual(translations.error("Installa prima l’emulatore per PS2.", "fr"),
                         "Installez d'abord l'émulateur pour PS2.")
        self.assertIn("nicht mit der offiziellen", translations.error(
            "Installazione Dolphin non riuscita: il checksum non corrisponde", "de"))
        for text in ("closed_only", "un testo mai visto", {"a": 1}, None):
            self.assertEqual(translations.error(text, "de"), text)
        self.assertEqual(translations.error("Immagine troppo grande", "it"), "Immagine troppo grande")

    def test_the_phone_page_speaks_the_language_of_the_phone(self):
        for tag, word in (("ru-RU,ru;q=0.9", "Аккаунты"), ("ja", "アカウント"), ("pl", "Konta"), ("sv", "Accounts")):
            page = helper_page.render(
                "gettone", tag, accent="feyora", accounts={"steam": "none", "epic": "none", "xbox": "missing"},
                files=server.EMU_HELPER_FILES, remote=False, remote_available=True,
                statuses=server._helper_system_file_statuses(tag))
            self.assertIn(word, page)
            self.assertIn(f'<html lang="{translations.language(tag)}">', page)

    def test_the_interface_receives_errors_in_its_language(self):
        from unittest.mock import patch
        with patch.object(server, "load_data", return_value={"settings": {"lang": "es"}}):
            response = server.translated_error(None, server.HTTPException(404, "Immagine troppo grande"))
        self.assertEqual(response.status_code, 404)
        self.assertIn("La imagen es demasiado grande", response.body.decode())

    def test_the_overlay_follows_a_change_of_language(self):
        from unittest.mock import MagicMock, patch
        import gamescope_overlay
        host = gamescope_overlay._OverlayHost.__new__(gamescope_overlay._OverlayHost)
        host.speak("pl")
        self.assertEqual(host.labels, translations.labels(LABELS, "pl"))
        with patch.object(server, "load_data", return_value={"settings": {}}), patch.object(server, "save_data"), \
             patch.object(server, "hud_controller", MagicMock()) as manager, \
             patch.object(server, "_tell_overlay") as tell:
            server.update_settings({"lang": "pt"})
        self.assertEqual(manager.language, "pt-BR")
        tell.assert_called_once_with("language pt-BR")


if __name__ == "__main__":
    unittest.main()
