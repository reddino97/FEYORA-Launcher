"""Temi e colori d'accento: quali esistono e come si chiamano oggi quelli tolti.

I colori della pagina stanno in static/themes.css. Qui ci sono solo quelli che servono fuori dal
launcher, cioe' nell'overlay e nella pagina per il telefono, sempre scuri qualunque sia il tema.
"""
DEFAULT_THEME, DEFAULT_ACCENT = "aurora", "feyora"
THEMES = ("aurora", "beta", "black", "white")
# Colore di cio' che e' attivo, seconda luce, testo sopra il primo.
ACCENTS = {
    "feyora": ("#d8ef49", "#24b9d2", "#081212"),
    "blue": ("#74b8ff", "#5c8eff", "#041224"),
    "green": ("#70e08a", "#30b88c", "#04180a"),
    "violet": ("#bea4ff", "#9c78fa", "#14082c"),
    "orange": ("#ffb054", "#f47e4e", "#241000"),
}
# Prima dell'accento il colore faceva parte del tema: chi ne aveva uno lo ritrova.
_BEFORE_ACCENTS = {
    "nexus": ("aurora", "feyora"),
    "xbox": ("aurora", "green"),
    "ps5": ("aurora", "blue"),
    "obsidian": ("black", "blue"),
    "white": ("white", "blue"),
}


def migrate(settings) -> bool:
    """Porta ai temi di oggi impostazioni salvate prima dell'accento. True se le ha cambiate."""
    if "accent" in settings:
        return False
    theme = settings.get("theme")
    known = theme if isinstance(theme, str) else ""
    theme, accent = _BEFORE_ACCENTS.get(known, (known, DEFAULT_ACCENT))
    settings["theme"] = theme if theme in THEMES else DEFAULT_THEME
    settings["accent"] = accent
    return True


def colors(accent) -> tuple:
    """I tre colori dell'accento, in esadecimale."""
    return ACCENTS.get(accent if isinstance(accent, str) else "", ACCENTS[DEFAULT_ACCENT])


def rgba(color: str) -> tuple:
    """'#rrggbb' nei quattro valori fra 0 e 1 usati da Cairo."""
    return (*(int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)), 1)
