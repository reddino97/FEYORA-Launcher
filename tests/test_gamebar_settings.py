import tempfile
import unittest
from pathlib import Path

from gamebar_settings import GAMEBAR_VALUES, GameBarSettings


class _Key:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class _Registry:
    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_SET_VALUE = 2
    REG_DWORD = 4
    REG_SZ = 1

    def __init__(self, initial=None):
        self.values = dict(initial or {})

    def OpenKey(self, root, subkey, *args):
        path = (root, subkey)
        if not any(k[:2] == path for k in self.values):
            raise FileNotFoundError(subkey)
        return _Key(path)

    def CreateKeyEx(self, root, subkey, *args):
        return _Key((root, subkey))

    def QueryValueEx(self, key, name):
        try:
            return self.values[(key.path[0], key.path[1], name)]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc

    def SetValueEx(self, key, name, _reserved, value_type, value):
        self.values[(key.path[0], key.path[1], name)] = (value, value_type)

    def DeleteValue(self, key, name):
        del self.values[(key.path[0], key.path[1], name)]


class GameBarSettingsTests(unittest.TestCase):
    def test_disable_and_restore_original_values_and_types(self):
        initial = {
            ("HKCU", GAMEBAR_VALUES[0][0], GAMEBAR_VALUES[0][1]): (1, _Registry.REG_DWORD),
            ("HKCU", GAMEBAR_VALUES[1][0], GAMEBAR_VALUES[1][1]): ("custom", _Registry.REG_SZ),
        }
        registry = _Registry(initial)
        with tempfile.TemporaryDirectory() as folder:
            settings = GameBarSettings(registry, Path(folder) / "snapshot.json")
            self.assertTrue(settings.disable()["restart_required"])
            for subkey, name in GAMEBAR_VALUES:
                self.assertEqual(registry.values[("HKCU", subkey, name)], (0, _Registry.REG_DWORD))
            self.assertTrue(settings.restore()["restored"])
            self.assertEqual(registry.values, initial)

    def test_restore_removes_values_that_were_missing(self):
        registry = _Registry()
        with tempfile.TemporaryDirectory() as folder:
            settings = GameBarSettings(registry, Path(folder) / "snapshot.json")
            settings.disable()
            settings.restore()
            self.assertEqual(registry.values, {})


if __name__ == "__main__":
    unittest.main()
