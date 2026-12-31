"""I giochi per gli emulatori inviati dal telefono: di quale console sono e dove metterli.

Molte estensioni (.iso, .bin, .cso...) valgono per piu' console: decide l'inizio del file, che
il telefono manda prima del resto. Quando non basta si chiede all'utente, senza indovinare.

Un posto e' una console ("ps2") o, per i dischi che RetroArch distingue solo dal nome della
cartella, "retroarch/Saturn".
"""
import os
import re
import struct
import zlib

import emulators_linux

HEAD_BYTES = 2 * 1024 * 1024        # quanto manda il telefono per riconoscere il gioco
CD_BYTES = 900 * 1024 * 1024        # un disco piu' grande non e' un CD
DISC_SYSTEMS = {"Saturn": "Sega Saturn", "Dreamcast": "Sega Dreamcast", "Mega CD": "Sega Mega CD",
                "PC Engine CD": "PC Engine CD", "Neo Geo CD": "Neo Geo CD"}
DISC_PLACES = tuple(f"retroarch/{name}" for name in DISC_SYSTEMS)
INDEXES = {".cue", ".gdi", ".m3u"}                              # elencano altri file
TRACKS = {".bin", ".img", ".sub", ".sbi", ".raw", ".wav"}       # da soli non si avviano
ARCHIVES = {".zip", ".7z"}
_SYNC = b"\x00" + b"\xff" * 10 + b"\x00"
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.I)


def safe_name(name):
    """Il nome del file senza cartelle, o "" se qualche disco non lo accetterebbe."""
    name = str(name).replace("\\", "/").rsplit("/", 1)[-1].strip()
    if (not name or name[0] == "." or name[-1] == "." or len(name.encode("utf-8", "replace")) > 240
            or re.search(r'[\x00-\x1f\x7f<>:"|?*\ud800-\udfff]', name) or _RESERVED.match(name)):
        return ""
    return name


def _extension(name):
    return os.path.splitext(name)[1].lower()


def places(name, platforms):
    """Tutti i posti possibili per un file con questo nome. platforms: server.EMU_PLATFORMS."""
    extension = _extension(name)
    found = [platform for platform, spec in platforms.items() if extension in spec["extensions"]]
    if extension in TRACKS and "ps1" not in found:
        found.insert(0, "ps1")
    if extension in (".gdi", ".cdi"):
        return ["retroarch/Dreamcast"]
    if extension in emulators_linux.DISC_EXTENSIONS or extension in TRACKS:
        found += DISC_PLACES
    if extension in emulators_linux.AUTOMATIC_CORES or extension in ARCHIVES or extension == ".bin":
        found.append("retroarch")
    return found


def label(place, platforms):
    platform, _separator, folder = place.partition("/")
    if platform == "retroarch":
        return DISC_SYSTEMS.get(folder, "RetroArch")
    return platforms[platform]["name"]


def _sector(head, number):
    """Un settore dei dati, da un'immagine normale o da una traccia grezza di CD."""
    if head.startswith(_SYNC):
        start = number * 2352 + (16 if head[15:16] == b"\x01" else 24)
    else:
        start = number * 2048
    return head[start:start + 2048]


def _inflated(head):
    """L'inizio di un disco .cso, decompresso."""
    if len(head) < 24:
        return b""
    total, size, _version, shift = struct.unpack_from("<QIBB", head, 8)
    if not 512 <= size <= 1024 * 1024 or shift > 16:
        return b""
    output, blocks = bytearray(), min(total, HEAD_BYTES) // size
    if 24 + 4 * (blocks + 1) > len(head):
        return b""
    index = struct.unpack_from(f"<{blocks + 1}I", head, 24)
    for start, end in zip(index, index[1:]):
        first, last = (start & 0x7fffffff) << shift, (end & 0x7fffffff) << shift
        if last > len(head):
            break
        try:
            output += (head[first:first + size] if start >> 31
                       else zlib.decompressobj(-15).decompress(head[first:last], size))
        except zlib.error:
            break
    return bytes(output)


def _pbp(head):
    """Un .pbp e' un gioco PSP o un classico PS1: lo dice la categoria in PARAM.SFO."""
    try:
        sfo = head[struct.unpack_from("<I", head, 8)[0]:]
        keys, values, count = struct.unpack_from("<III", sfo, 8)
        for number in range(min(count, 64)):
            key, _kind, length, _room, value = struct.unpack_from("<HHIII", sfo, 20 + 16 * number)
            if sfo[keys + key:].startswith(b"CATEGORY\0"):
                category = sfo[values + value:values + value + length].rstrip(b"\0")
                return "ps1" if category == b"ME" else "psp"
    except struct.error:
        pass
    return ""


def _disc(head, size):
    if head[0x1c:0x20] == b"\xc2\x33\x9f\x3d":
        return "gamecube"
    if head[0x18:0x1c] == b"\x5d\x1c\x9e\xa3" or head.startswith(b"WBFS"):
        return "wii"
    if head[:4] in (b"RVZ\x01", b"WIA\x01"):
        return {1: "gamecube", 2: "wii"}.get(int.from_bytes(head[0x48:0x4c], "big"), "")
    if head.startswith(b"\x01\xc0\x0b\xb1"):    # .gcz
        return {0: "gamecube", 1: "wii"}.get(int.from_bytes(head[4:8], "little"), "")
    first = _sector(head, 0)
    for mark, place in ((b"SEGA SEGASATURN", "retroarch/Saturn"),
                        (b"SEGA SEGAKATANA", "retroarch/Dreamcast"),
                        (b"SEGADISCSYSTEM", "retroarch/Mega CD")):
        if first.startswith(mark):
            return place
    if _sector(head, 1).startswith(b"PlayStation3"):
        return "ps3"
    volume = _sector(head, 16)
    if volume[1:6] != b"CD001":
        return ""
    system = volume[8:40].strip()
    if system == b"PSP GAME":
        return "psp"
    if system == b"PLAYSTATION":        # PS1 e PS2: li distingue SYSTEM.CNF
        if re.search(rb"BOOT2\s*=\s*cdrom", head):
            return "ps2"
        if re.search(rb"BOOT\s*=\s*cdrom", head):
            return "ps1"
        return "ps2" if size > CD_BYTES else ""
    return ""


def recognise(name, head, size, platforms):
    """Il posto di questo gioco, o "" se va chiesto. ValueError: "archive" o "unsupported"."""
    possible, extension = places(name, platforms), _extension(name)
    if not possible:
        raise ValueError("unsupported")
    if extension == ".zip" and head.startswith(b"PK\x03\x04"):
        # RetroArch apre gli zip delle console a cartuccia e arcade, gli altri emulatori no.
        inner = head[30:30 + int.from_bytes(head[26:28], "little")].decode("utf-8", "replace")
        kinds = {place.partition("/")[0] for place in places(inner, platforms)}
        if kinds - {"retroarch"} and _extension(inner) != ".bin":
            raise ValueError("archive")
    if extension in (".md", ".bin") and b"SEGA" in head[0x100:0x110]:
        return "retroarch"
    if extension == ".md":      # e' un testo Markdown
        raise ValueError("unsupported")
    if len(possible) == 1:
        return possible[0]
    if head.startswith(b"CISO"):
        head = _inflated(head)
    found = _pbp(head) if head.startswith(b"\0PBP") else _disc(head, size)
    return found if found in possible else ""


def missing_files(path):
    """I file elencati da un .cue, .gdi o .m3u che non gli stanno accanto."""
    if _extension(path) not in INDEXES:
        return []
    with open(path, "rb") as file:
        text = file.read(65536).decode("utf-8", "replace")
    if _extension(path) == ".cue":
        names = re.findall(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', text, re.M | re.I)
        names = [quoted or plain for quoted, plain in names]
    elif _extension(path) == ".gdi":
        names = [quoted or plain for quoted, plain in re.findall(
            r'^\s*\d+\s+\d+\s+\d+\s+\d+\s+(?:"([^"]+)"|(\S+))', text, re.M)]
    else:
        names = [line.strip() for line in text.splitlines() if line.strip()[:1] not in ("", "#")]
    folder = os.path.dirname(path)
    return [name for name in dict.fromkeys(names)
            if not os.path.isfile(os.path.join(folder, name.replace("\\", "/")))]


def is_orphan(path, playable):
    """Vero per una traccia senza il suo .cue: l'emulatore, e la libreria, non la vedono."""
    extension, folder = _extension(path), os.path.dirname(path)
    if extension not in TRACKS or extension in playable:
        return False
    name = os.path.basename(path).encode("utf-8")
    for other in os.listdir(folder):
        if _extension(other) in INDEXES:
            with open(os.path.join(folder, other), "rb") as file:
                if name in file.read(65536):
                    return False
    return True
