"""Un Gamescope finto: davanti va l'ultima finestra aperta che non sia trasparente."""
from gamescope_windows import Windows


class FakeGamescope:
    def __init__(self):
        self.windows: dict[int, dict] = {}      # dalla piu' vecchia
        self.values, self.asked, self.disconnected, self.polite = {}, [], [], True

    # ------------------------------------------------------------ per i test
    def open(self, window, pid=0, title="", kind="", size=(1920, 1080), parent=0, **properties):
        self.windows.pop(window, None)          # riaperta: diventa la piu' recente
        self.windows[window] = {"pid": pid, "title": title, "class": kind, "size": size,
                                "mapped": True, "WM_TRANSIENT_FOR": [parent] if parent else [],
                                **properties}

    def shut(self, window):
        del self.windows[window]

    def visible(self):
        return [window for window, item in reversed(self.windows.items())
                if item["mapped"] and item.get(Windows.OPACITY, [1])[0]]

    def front(self):
        return self.cardinals("GAMESCOPE_FOCUSED_WINDOW")[0]

    # ------------------------------------------------------------ come X11
    def cardinals(self, name, window=None, length=1024):
        if window:
            return self.windows.get(window, {}).get(name, [])
        if name == "GAMESCOPE_FOCUSED_WINDOW":
            front = next(iter(self.visible()), 0)
            return [next((item for item in self.visible()       # il dialogo sta sopra
                          if self.windows[item]["WM_TRANSIENT_FOR"] == [front]), front)]
        if name == "GAMESCOPE_FOCUSABLE_WINDOWS":
            return [value for window in self.visible()
                    for value in (window, window, self.windows[window]["pid"])]
        return self.values.get(name, [])

    def set_cardinal(self, name, value, window=None):
        target = self.windows.get(window, {}) if window else self.values
        target[name] = [value]

    def delete(self, name, window):
        self.windows.get(window, {}).pop(name, None)

    def children(self):
        return list(self.windows)

    def viewable(self, window):
        return self.windows.get(window, {}).get("mapped", False)

    def title(self, window):
        return self.windows.get(window, {}).get("title", "")

    def window_class(self, window):
        return self.windows.get(window, {}).get("class", "")

    def size(self, window=None):
        return self.windows[window]["size"] if window in self.windows else (1920, 1080)

    def ask_to_close(self, window):
        self.asked.append(window)
        if self.polite:
            self.shut(window)
        return True

    def disconnect(self, window):
        self.disconnected.append(window)
        self.shut(window)
