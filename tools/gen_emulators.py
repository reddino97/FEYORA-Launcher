"""Disegna le copertine di Gestione emulatori: static/emulators/<console>.svg e <console>-bg.svg.

Illustrazioni originali e generiche, senza marchi ne' immagini di altri: si possono pubblicare.
Lanciare `python tools/gen_emulators.py` dopo ogni modifica.
"""
import math
import os

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "emulators")


def rect(x, y, w, h, r=0, fill="#fff", **more):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"{attrs(more)}/>'


def circle(x, y, r, fill="#fff", **more):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}"{attrs(more)}/>'


def path(d, fill="none", **more):
    return f'<path d="{d}" fill="{fill}"{attrs(more)}/>'


def attrs(values):
    return "".join(f' {name.replace("_", "-")}="{value}"' for name, value in values.items())


def grad(name, *stops, x2=0, y2=1):
    inner = "".join(f'<stop offset="{at}" stop-color="{color}"/>' for at, color in stops)
    return f'<linearGradient id="{name}" x1="0" y1="0" x2="{x2}" y2="{y2}">{inner}</linearGradient>'


def cross(x, y, size, fill):
    """Croce direzionale."""
    arm = size * .36
    return rect(x - arm / 2, y - size / 2, arm, size, arm * .25, fill) + rect(x - size / 2, y - arm / 2, size, arm, arm * .25, fill)


def four(x, y, gap, r, fills):
    return "".join(circle(x + dx * gap, y + dy * gap, r, fill)
                   for (dx, dy), fill in zip(((0, -1), (1, 0), (0, 1), (-1, 0)), fills))


def stick(x, y, r, outer="#15181f", inner="#3a404c"):
    return circle(x, y, r, outer) + circle(x, y, r * .72, inner) + circle(x, y - r * .1, r * .5, "#fff", opacity=".08")


def screen(x, y, w, h, r, colors=("#1fb6d6", "#26306f"), name="s"):
    """Uno schermo acceso su un paesaggio."""
    clip = f"{name}c"
    return (f'<defs>{grad(name, (0, colors[0]), (1, colors[1]))}<clipPath id="{clip}">{rect(x, y, w, h, r)}</clipPath></defs>'
            + rect(x, y, w, h, r, f"url(#{name})") + f'<g clip-path="url(#{clip})">'
            + circle(x + w * .72, y + h * .36, h * .17, "#fff6c9", opacity=".92")
            + path(f"M{x} {y+h*.78}L{x+w*.24} {y+h*.42}L{x+w*.45} {y+h*.74}L{x+w*.62} {y+h*.52}L{x+w} {y+h*.86}V{y+h}H{x}Z", "#0d1738", opacity=".55")
            + path(f"M{x} {y+h*.9}Q{x+w*.3} {y+h*.68} {x+w*.6} {y+h*.86}T{x+w} {y+h*.8}V{y+h}H{x}Z", "#0a1230", opacity=".8")
            + path(f"M{x} {y}H{x+w*.42}L{x+w*.16} {y+h}H{x}Z", "#fff", opacity=".09") + "</g>")


def shadow(x, y, rx, ry=13):
    return f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="#000" opacity=".34"/>'


# ------------------------------------------------------------------ apparecchi, 400 x 300
def ps1():
    return (f'<defs>{grad("a", (0, "#d9dbe0"), (1, "#a4a8b2"))}{grad("b", (0, "#c9ccd3"), (1, "#8d919c"))}</defs>'
            + shadow(200, 246, 168) + rect(48, 74, 304, 164, 16, "url(#b)") + rect(48, 66, 304, 142, 16, "url(#a)")
            + circle(200, 132, 62, "#b4b8c1") + circle(200, 132, 57, "#ced1d7") + circle(200, 132, 22, "#b9bdc6") + circle(200, 132, 18, "#dfe1e5")
            + path("M143 132A57 57 0 0 1 200 75", stroke="#fff", stroke_width="3", opacity=".55", stroke_linecap="round")
            + circle(92, 150, 17, "#8b8f9a") + circle(92, 148, 15, "#dadce1") + circle(308, 150, 17, "#8b8f9a") + circle(308, 148, 15, "#dadce1")
            + circle(92, 184, 4, "#52e08a") + "".join(rect(66, 84 + i * 7, 42, 3, 1.5, "#8f939e") + rect(292, 84 + i * 7, 42, 3, 1.5, "#8f939e") for i in range(5))
            + "".join(rect(x, 212, 74, 19, 5, "#4b4f5a") + "".join(circle(x + 12 + i * 10, 221.5, 2.3, "#a9adb8") for i in range(6)) for x in (96, 230)))


def ps2():
    ribs = "".join(rect(64, 158 + i * 11, 272, 5, 2, "#05070c") for i in range(5))
    return (f'<defs>{grad("a", (0, "#343a49"), (1, "#161a24"))}{grad("b", (0, "#20242f"), (1, "#0c0e14"))}</defs>'
            + shadow(200, 236, 170) + rect(52, 142, 296, 86, 8, "url(#b)") + ribs
            + rect(40, 76, 320, 74, 8, "url(#a)") + rect(40, 76, 320, 3, 1.5, "#6f7890", opacity=".7")
            + rect(64, 92, 176, 20, 3, "#090b11") + rect(64, 92, 176, 2, 1, "#4b5369") + rect(250, 92, 30, 20, 3, "#090b11")
            + rect(292, 92, 50, 8, 2, "#0a0c12") + rect(292, 105, 50, 8, 2, "#0a0c12")
            + "".join(rect(x, 122, 60, 15, 3, "#07090e") + "".join(circle(x + 9 + i * 8.4, 129.5, 2, "#7b849b") for i in range(6)) for x in (64, 132))
            + circle(322, 130, 6, "#2f7bff") + circle(322, 130, 12, "#2f7bff", opacity=".28") + rect(206, 128, 58, 3, 1.5, "#2f7bff"))


def ps3():
    return (f'<defs>{grad("a", (0, "#4a4f60"), (.35, "#1b1e28"), (1, "#090a0f"))}{grad("b", (0, "#b9c0d2"), (1, "#656c80"))}</defs>'
            + shadow(200, 232, 176)
            + path("M30 178Q32 222 60 224H340Q368 222 370 178Z", "#0d0f16")
            + path("M26 176Q40 84 200 80T374 176Q374 186 364 186H36Q26 186 26 176Z", "url(#a)")
            + path("M52 148Q92 98 200 94T332 130", stroke="#fff", stroke_width="5", opacity=".22", stroke_linecap="round")
            + rect(26, 182, 348, 6, 3, "url(#b)") + rect(118, 200, 164, 7, 3.5, "#000") + rect(118, 206, 164, 1.5, .7, "#545b70")
            + "".join(rect(56 + i * 14, 198, 8, 12, 2, "#000") for i in range(2)) + circle(318, 204, 4, "#ff4747") + circle(338, 204, 4, "#48a3ff"))


def psp():
    return (f'<defs>{grad("a", (0, "#3b4150"), (.5, "#1a1d27"), (1, "#0c0e14"))}</defs>' + shadow(200, 222, 182, 11)
            + rect(10, 88, 380, 126, 62, "#07080c") + rect(10, 82, 380, 126, 62, "url(#a)")
            + path("M58 88H342", stroke="#fff", stroke_width="2.5", opacity=".35", stroke_linecap="round")
            + rect(92, 92, 216, 106, 5, "#000") + screen(98, 97, 204, 96, 2, ("#39c6d9", "#2b3e8f"))
            + cross(52, 130, 42, "#525a6d") + circle(54, 172, 9, "#0a0b10") + circle(54, 171, 7.5, "#4b5263")
            + four(348, 134, 15, 8, ("#5a6276",) * 4) + "".join(rect(130 + i * 22, 201, 14, 3.5, 1.7, "#6e778c") for i in range(7))
            + circle(362, 176, 2.5, "#57e68d"))


def gamecube():
    return (f'<defs>{grad("a", (0, "#9d8ee8"), (1, "#7566c6"))}{grad("b", (0, "#6a5bb9"), (1, "#40357f"))}{grad("c", (0, "#4d4191"), (1, "#2d2560"))}</defs>'
            + shadow(204, 262, 138) + path("M92 96L204 62L322 90L210 128Z", "url(#a)") + path("M92 96L210 128V262L92 220Z", "url(#b)")
            + path("M322 90L210 128V262L322 212Z", "url(#c)")
            + '<ellipse cx="207" cy="95" rx="62" ry="19" fill="#5a4ca5"/><ellipse cx="207" cy="93" rx="57" ry="16.5" fill="#8f80de"/><ellipse cx="207" cy="93" rx="19" ry="6" fill="#4b3f92"/>'
            + "".join(f'<ellipse cx="{109 + i * 25}" cy="{154 + i * 7.6}" rx="9" ry="11.5" fill="#17122f"/><ellipse cx="{109 + i * 25}" cy="{154 + i * 7.6}" rx="5" ry="7" fill="#b9b3d9"/>' for i in range(4))
            + path("M102 182L200 214V242L102 207Z", "#2e2663") + path("M151 198V225", stroke="#57499f", stroke_width="2")
            + path("M322 118Q352 122 350 160T322 196V182Q336 174 336 155T322 132Z", "#8b8fa0")
            + "".join(path(f"M{232 + i * 12} {140 - i * 4}V{188 - i * 4.6}", stroke="#1d1745", stroke_width="5", stroke_linecap="round") for i in range(6))
            + circle(206, 116, 3, "#ff9d3d"))


def wii():
    return (f'<defs>{grad("a", (0, "#ffffff"), (1, "#c9d3dc"), x2=1, y2=0)}{grad("b", (0, "#dfe6ec"), (1, "#a9b5c0"), x2=1, y2=0)}</defs>'
            + shadow(190, 264, 120) + path("M112 262L128 238H214L236 262Z", "#8d98a4") + rect(124, 34, 92, 212, 7, "url(#a)") + path("M216 40L240 52V236L216 246Z", "url(#b)")
            + rect(136, 58, 11, 124, 5, "#2aa9ff", opacity=".35") + rect(138, 62, 7, 116, 3.5, "#5fd0ff")
            + rect(166, 62, 3, 112, 1.5, "#b6c1cb") + circle(160, 200, 5, "#52e08a") + circle(180, 200, 5, "#c0cad3") + rect(152, 216, 36, 12, 3, "#b3bec9")
            + '<g transform="rotate(14 300 160)">' + rect(276, 66, 48, 190, 13, "url(#a)") + rect(276, 66, 48, 190, 13, "none", stroke="#a9b5c0", stroke_width="1.5")
            + cross(300, 98, 27, "#c2ccd5") + circle(300, 136, 11, "#cfd8e0") + circle(300, 136, 8.5, "#eef2f5") + "".join(circle(286 + i * 14, 166, 4.5, "#c6d0d9") for i in range(3))
            + "".join(circle(300, 200 + i * 15, 5.5, "#cbd4dc") for i in range(2)) + "".join(circle(287 + i * 8.6, 240, 2, "#39b4ff" if i == 0 else "#b6c1cb") for i in range(4)) + "</g>")


def wiiu():
    return (f'<defs>{grad("a", (0, "#3a4250"), (1, "#14171e"))}</defs>' + shadow(200, 246, 180)
            + path("M22 112Q22 66 66 66H334Q378 66 378 112V190Q378 240 334 240H66Q22 240 22 190Z", "#08090d")
            + path("M22 106Q22 60 66 60H334Q378 60 378 106V184Q378 234 334 234H66Q22 234 22 184Z", "url(#a)")
            + path("M64 65H336", stroke="#fff", stroke_width="2.5", opacity=".3", stroke_linecap="round")
            + rect(92, 82, 216, 128, 6, "#000") + screen(99, 88, 202, 115, 3, ("#33d0c4", "#1d4a8c"))
            + stick(57, 104, 18) + stick(343, 104, 18) + cross(57, 156, 36, "#535c6e") + four(343, 156, 14, 7.5, ("#5b6478",) * 4)
            + circle(327, 196, 4, "#5b6478") + circle(327, 211, 4, "#5b6478") + circle(200, 222, 6, "#5b6478") + circle(200, 222, 3, "#39d3ff"))


def n3ds():
    return (f'<defs>{grad("a", (0, "#ef5468"), (1, "#a72138"))}{grad("b", (0, "#d23a50"), (1, "#8a172c"))}</defs>' + shadow(200, 276, 142, 11)
            + rect(66, 20, 268, 118, 13, "url(#a)") + rect(82, 32, 236, 94, 7, "#121319") + screen(100, 38, 200, 82, 2, ("#ffb35c", "#8f2f7a"), "t")
            + rect(66, 138, 268, 11, 5, "#6f1022") + rect(66, 148, 268, 120, 13, "url(#b)") + rect(66, 148, 268, 3, 1.5, "#ff9aa8", opacity=".6")
            + rect(134, 158, 132, 92, 6, "#121319") + screen(141, 164, 118, 80, 2, ("#42c9dc", "#2b3e8f"), "u")
            + circle(100, 182, 17, "#5f0e1f") + circle(100, 181, 13.5, "#c9ccd4") + cross(100, 226, 30, "#1c1d25") + four(300, 190, 13, 7, ("#1c1d25",) * 4)
            + rect(290, 228, 20, 6, 3, "#1c1d25") + rect(290, 240, 20, 6, 3, "#1c1d25") + "".join(circle(192 + i * 8, 144, 1.7, "#ffc9d0") for i in range(3)))


def switch():
    return (f'<defs>{grad("a", (0, "#2fc9f2"), (1, "#0a86b5"))}{grad("b", (0, "#ff6a5e"), (1, "#cf2a31"))}{grad("c", (0, "#30343d"), (1, "#14161b"))}</defs>' + shadow(200, 236, 184)
            + path("M76 66H54Q16 66 16 104V188Q16 226 54 226H76Z", "url(#a)") + path("M324 66H346Q384 66 384 104V188Q384 226 346 226H324Z", "url(#b)")
            + rect(74, 64, 252, 164, 5, "url(#c)") + rect(84, 76, 232, 140, 5, "#000") + screen(92, 82, 216, 128, 3, ("#ff9a6a", "#4a2f8f"))
            + stick(46, 106, 17) + four(46, 158, 13, 6.5, ("#13333f",) * 4) + four(354, 112, 13, 6.5, ("#4a1216",) * 4) + stick(354, 168, 17)
            + rect(56, 78, 13, 4, 2, "#0b3f52") + rect(331, 78, 13, 4, 2, "#571318") + rect(335.5, 73.5, 4, 13, 2, "#571318")
            + rect(54, 198, 9, 9, 2, "#0b3f52") + circle(341, 202, 5.5, "#571318"))


def retroarch():
    pixels = (".11...11.", "1111.1111", "1..111111", "1.1111111", "111111111", ".1111111.", "..11111..", "...111...", "....1....")
    sprite = "".join(rect(168.5 + x * 7, 78 + y * 7, 7, 7, 0, "#b9ff5a") for y, row in enumerate(pixels) for x, cell in enumerate(row) if cell == "1")
    return (f'<defs>{grad("a", (0, "#e9dfc8"), (1, "#b7a987"))}{grad("b", (0, "#173b2b"), (1, "#071510"))}{grad("c", (0, "#4b5162"), (1, "#242833"))}</defs>' + shadow(200, 268, 160, 11)
            + rect(104, 36, 192, 158, 16, "url(#a)") + rect(118, 48, 164, 120, 18, "#3c372b") + rect(124, 54, 152, 108, 20, "url(#b)") + sprite
            + "".join(rect(124, 58 + i * 8, 152, 1.5, 0, "#000", opacity=".22") for i in range(13)) + path("M138 62Q168 56 200 56", stroke="#fff", stroke_width="5", opacity=".22", stroke_linecap="round")
            + circle(262, 181, 5, "#6d6450") + circle(246, 181, 5, "#6d6450") + rect(122, 178, 44, 5, 2.5, "#8f8468") + circle(180, 181, 3, "#ff5b4d")
            + rect(150, 194, 100, 9, 3, "#93876a")
            + path("M118 210H282Q324 210 324 238T282 266Q262 266 250 252H150Q138 266 118 266Q76 266 76 238T118 210Z", "#151821")
            + path("M118 205H282Q324 205 324 233T282 261Q262 261 250 247H150Q138 261 118 261Q76 261 76 233T118 205Z", "url(#c)")
            + cross(118, 232, 34, "#0f1118") + four(282, 232, 13, 7.5, ("#4aa3ff", "#ff5b4d", "#ffd34a", "#58d977")) + rect(178, 230, 18, 6, 3, "#0f1118") + rect(204, 230, 18, 6, 3, "#0f1118"))


# ------------------------------------------------------------------ sfondi, 640 x 360
def line(d, width=2, opacity=.16):
    return path(d, stroke="#fff", stroke_width=width, opacity=opacity)


def discs():
    return "".join(circle(470, 150, r, "none", stroke="#fff", stroke_width=w, opacity=o) for r, w, o in ((60, 2, .3), (110, 26, .07), (170, 2, .2), (215, 40, .06), (290, 2, .14), (350, 46, .04)))


def towers():
    return "".join(rect(18 + i * 38, 360 - h, 20, h, 2, "#9cc4ff", opacity=f"{.05 + .035 * (i * 7 % 5):.3f}")
                   for i, h in enumerate((90, 170, 120, 250, 150, 300, 200, 340, 230, 280, 180, 320, 140, 260, 110, 210)))


def waves(rows=6, height=34):
    return "".join(line("M-20 " + " ".join([f"{y}"] + [f"Q{x + 70} {y + (height if k % 2 else -height)} {x + 140} {y}" for k, x in enumerate(range(-20, 660, 140))]), 2 + i % 3 * 3, .07 + .03 * (i % 3))
                   for i, y in enumerate(range(70, 70 + rows * 46, 46)))


def bubbles():
    return waves(4, 52) + "".join(circle(x, y, r, "#fff", opacity=o) for x, y, r, o in ((80, 70, 42, .06), (560, 90, 70, .07), (610, 260, 34, .1), (40, 280, 60, .05), (330, 40, 22, .08)))


def cubes():
    found, s = "", 46
    for row in range(-1, 6):
        for column in range(-1, 9):
            x, y = column * s * 1.732 + (row % 2) * s * .866, row * s * 1.5
            tone = (row * 3 + column * 5) % 7
            found += path(f"M{x:.1f} {y}l{s*.866:.1f} {s/2}l{-s*.866:.1f} {s/2}l{-s*.866:.1f} {-s/2}Z", "#fff", opacity=f"{.03 + tone * .014:.3f}")
            found += path(f"M{x:.1f} {y + s}l{s*.866:.1f} {-s/2}v{s}l{-s*.866:.1f} {s/2}Z", "#000", opacity=f"{.04 + tone * .012:.3f}")
    return found


def arcs():
    return "".join(path(f"M{-60 + i * 30} 400A{440 - i * 44} {440 - i * 44} 0 0 1 {820 - i * 58} 400", stroke="#fff", stroke_width=18, opacity=f"{.05 + i * .014:.3f}") for i in range(7))


def frames():
    return "".join(rect(x, y, w, h, 22, "none", stroke="#fff", stroke_width=3, opacity=o) + rect(x, y, w, h, 22, "#fff", opacity=".03")
                   for x, y, w, h, o in ((-40, 40, 220, 130, .18), (60, 210, 260, 150, .12), (430, -30, 260, 150, .16), (380, 190, 300, 170, .2), (230, 60, 180, 110, .1)))


def parallax():
    shapes = ((90, 90, 62), (560, 80, 84), (600, 290, 56), (60, 300, 78), (320, 30, 40))
    return "".join(circle(x - 7, y, r, "none", stroke="#41e0ff", stroke_width=4, opacity=".3") + circle(x + 7, y, r, "none", stroke="#ffb23f", stroke_width=4, opacity=".34") for x, y, r in shapes)


def halves():
    return path("M0 0H300L210 360H0Z", "#12a5d8", opacity=".62") + "".join(line(f"M{x} -10L{x - 95} 370", 10, .07) for x in range(40, 760, 62))


def grid():
    lit = {(1, 1), (2, 1), (1, 2), (13, 1), (14, 2), (12, 2), (14, 6), (13, 7), (2, 6), (1, 7), (3, 7), (7, 0), (8, 0), (15, 4), (0, 4)}
    return ("".join(rect(x * 40 + 2, y * 40 + 2, 36, 36, 4, "#b9ff5a" if (x, y) in lit else "#fff", opacity=".2" if (x, y) in lit else ".035") for x in range(16) for y in range(9)))


CONSOLES = {        # apparecchio, sfondo, colori dello sfondo
    "ps1": (ps1, discs, "#5d6a86", "#232838"), "ps2": (ps2, towers, "#1f4fc4", "#07103a"),
    "ps3": (ps3, waves, "#6d4f8f", "#1a1330"), "psp": (psp, bubbles, "#3f8fae", "#123046"),
    "gamecube": (gamecube, cubes, "#c0763a", "#4a2158"), "wii": (wii, arcs, "#2f9fd6", "#0d4a72"),
    "wiiu": (wiiu, frames, "#12a0b8", "#0b3a5c"), "3ds": (n3ds, parallax, "#37507f", "#141c33"),
    "switch": (switch, halves, "#e0393c", "#8c1626"), "retroarch": (retroarch, grid, "#2f7a4c", "#0d2a22")}


def write(name, width, height, body):
    # Gli id valgono dentro il singolo file: caricati come immagini non si confondono.
    with open(os.path.join(OUT, name + ".svg"), "w", encoding="utf-8") as file:
        file.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width * 2}" height="{height * 2}">{body}</svg>\n')


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for console, (device, motif, light, dark) in CONSOLES.items():
        write(console, 400, 300, device())
        write(console + "-bg", 640, 360, f'<defs>{grad("g", (0, light), (1, dark), x2=1)}<radialGradient id="r" cx=".5" cy=".42" r=".6"><stop offset="0" stop-color="#fff" stop-opacity=".22"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient></defs>'
              + rect(0, 0, 640, 360, 0, "url(#g)") + motif() + rect(0, 0, 640, 360, 0, "url(#r)"))
