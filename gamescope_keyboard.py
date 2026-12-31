"""Tastiera su schermo dell'overlay: solo lo stato, il disegno sta in gamescope_panel.py."""
from __future__ import annotations

from typing import NamedTuple

# Le prime tre contengono tutti i caratteri ammessi nelle password Wi-Fi.
PAGES = (
    ("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.-"),
    ("1234567890", "QWERTYUIOP", 'ASDFGHJKL"', "ZXCVBNM;:_"),
    ("1234567890", "!?@#$%&*()", "+=/\\|<>[]^", "{}~`-_.,;:"),
    ("àèéìòùáíóú", "äöüßñçâêîô", "ÀÈÉÌÒÙÁÍÓÚ", "ÄÖÜÑÇ€£¥§°"))
SMALL, CAPITAL, SYMBOLS, ACCENTS = range(4)
COLUMNS = 10
# Ultima riga: (tasto, prima colonna, larghezza in colonne).
WIDE = (("space", 0, 4), ("show", 4, 3), ("done", 7, 3))
WIDE_TYPING = (("shift", 0, 2), ("symbols", 2, 2), ("space", 4, 3), ("done", 7, 3))
MAX_LENGTH = 63


class Keyboard(NamedTuple):
    target: str = ""        # nome della rete
    text: str = ""
    page: int = SMALL
    row: int = 1
    column: int = 0
    shown: bool = False     # password in chiaro
    typing: bool = False    # scrive in un altro programma, che mostra lui il testo

    @property
    def rows(self) -> tuple:
        return PAGES[self.page]

    @property
    def wide(self) -> tuple:
        return WIDE_TYPING if self.typing else WIDE

    @property
    def key(self) -> str:
        """Il carattere scelto, oppure il nome di un tasto dell'ultima riga."""
        if self.row < len(self.rows):
            return self.rows[self.row][self.column]
        return next(name for name, start, width in self.wide
                    if start <= self.column < start + width)

    @property
    def character(self) -> str:
        """Quello che il tasto scelto scrive; "" se fa altro."""
        return " " if self.key == "space" else self.key if len(self.key) == 1 else ""

    def move(self, direction: str) -> Keyboard:
        rows = len(self.rows) + 1
        if direction in ("up", "down"):
            return self._replace(row=(self.row + (1 if direction == "down" else -1)) % rows)
        step = 1 if direction == "right" else -1
        if self.row < rows - 1:
            return self._replace(column=(self.column + step) % COLUMNS)
        names = [name for name, *_ in self.wide]
        _name, start, width = self.wide[(names.index(self.key) + step) % len(names)]
        return self._replace(column=start + width // 2)

    def press(self) -> Keyboard:
        """Il tasto scelto; "done" lo riconosce chi la usa."""
        if self.key == "show":
            return self._replace(shown=not self.shown)
        if self.key in ("shift", "symbols"):
            return self.turn(self.key)
        return self.write(self.character)

    def write(self, character: str) -> Keyboard:
        if not character:
            return self
        # Come sul telefono, la maiuscola vale per una lettera sola.
        after = self._replace(page=SMALL) if self.page == CAPITAL and character != " " else self
        if self.typing:
            return after
        return self if len(self.text) >= MAX_LENGTH else after._replace(text=self.text + character)

    def erase(self) -> Keyboard:
        return self._replace(text=self.text[:-1])

    def turn(self, key: str) -> Keyboard:
        """"shift" alterna le maiuscole, "symbols" scorre simboli, accenti e lettere."""
        if key == "shift":
            return self._replace(page=SMALL if self.page == CAPITAL else CAPITAL)
        return self._replace(page={SYMBOLS: ACCENTS if self.typing else SMALL,
                                   ACCENTS: SMALL}.get(self.page, SYMBOLS))
