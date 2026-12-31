#!/usr/bin/env python3
"""Ricava dai font del launcher quelli dell'HUD Linux e le sue icone.

Pango non legge i WOFF2 usati dalla pagina web, e le icone Material Symbols pesano
piu' di 1 MB: qui diventano due TTF e un piccolo modulo Python con i soli tracciati.
Serve fontTools (con brotli). Va rieseguito solo per aggiungere icone o cambiare font.
"""
import os

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(ROOT, "static", "fonts")
# Nomi di famiglia propri: non si confondono con eventuali copie installate nel sistema.
FAMILIES = {"Feyora Text": ("manrope-latin-600-normal", "hud-text"),
            "Feyora Display": ("sora-latin-700-normal", "hud-display")}
ICONS = """
apps aspect_ratio auto_awesome blur_on bolt bookmark check close contrast desktop_windows eco
equalizer grid_view headphones home info library_music memory memory_alt mic mic_off monitor
music_note open_in_new pause photo_camera picture_in_picture play_arrow queue_music schedule
skip_next skip_previous speaker speed sports_esports swap_horiz timer tune volume_down volume_off
volume_up balance developer_board battery_full public power_settings_new restart_alt bedtime
verified_user headset_mic mouse select_window web_asset language lan dns wifi wifi_off lock
signal_wifi_4_bar network_wifi_1_bar network_wifi_2_bar network_wifi_3_bar settings_ethernet
warning key extension layers menu bluetooth bluetooth_connected bluetooth_disabled keyboard
smartphone battery_alert sync hdr_on
""".split()


class CurvePen(BasePen):
    """Tracciato in coordinate di 24 unita', centrato nell'origine, y verso il basso."""

    def __init__(self, glyph_set, units):
        super().__init__(glyph_set)
        self.units, self.commands = units, []

    def _add(self, kind, *points):
        numbers = (f"{value:g}" for x, y in points
                   for value in (round((x / self.units - 0.5) * 24, 2),
                                 round((0.5 - y / self.units) * 24, 2)))
        self.commands.append(kind + " ".join(numbers))

    def _moveTo(self, point):
        self._add("M", point)

    def _lineTo(self, point):
        self._add("L", point)

    def _curveToOne(self, first, second, third):
        self._add("C", first, second, third)

    def _closePath(self):
        self.commands.append("Z")


def convert_fonts() -> None:
    for family, (source, target) in FAMILIES.items():
        font = TTFont(os.path.join(FONTS, source + ".woff2"))
        font.flavor = None
        names = font["name"]
        names.names = [item for item in names.names if item.nameID in (0, 13, 14)]  # licenza
        for number, text in ((1, family), (2, "Regular"), (4, family),
                             (6, family.replace(" ", ""))):
            names.setName(text, number, 3, 1, 0x409)
        font["OS/2"].usWeightClass = 400
        font["OS/2"].fsSelection = 0x40
        font["head"].macStyle = 0
        font.save(os.path.join(FONTS, target + ".ttf"))


def convert_icons() -> None:
    font = TTFont(os.path.join(FONTS, "material-symbols-outlined.woff2"))
    instantiateVariableFont(font, {"FILL": 1, "GRAD": 0, "opsz": 40, "wght": 500}, inplace=True)
    glyph_names, characters = {}, {name: chr(code) for code, name in font.getBestCmap().items()}
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            table = getattr(table, "ExtSubTable", table)
            for first, ligatures in getattr(table, "ligatures", {}).items():
                for item in ligatures:
                    text = "".join(characters.get(name, "?") for name in (first, *item.Component))
                    glyph_names[text] = item.LigGlyph
    glyph_set, units = font.getGlyphSet(), font["head"].unitsPerEm
    with open(os.path.join(ROOT, "gamescope_icons.py"), "w", encoding="utf-8") as file:
        file.write('"""Generato da build-hud-assets.py: icone Material Symbols (Apache 2.0)."""\n'
                   "ICONS = {\n")
        for name in sorted(ICONS):
            pen = CurvePen(glyph_set, units)
            glyph_set[glyph_names[name]].draw(pen)
            file.write(f'    "{name}":\n        "{"".join(pen.commands)}",\n')
        file.write("}\n")


if __name__ == "__main__":
    convert_fonts()
    convert_icons()
