#!/usr/bin/env python3
"""Genera static/sounds/{console,cinema,arcade,zen}: i suoni dell'interfaccia e dell'overlay.

Parte da due librerie con audio CC0, scaricate a parte:
    git clone https://github.com/romainsimon/uisfx
    git clone https://github.com/Calinou/kenney-interface-sounds
    python3 tools/build_sounds.py uisfx kenney-interface-sounds
Servono ffmpeg e numpy. Va rieseguito solo per cambiare i suoni.

La musica della Home e' in Do/Sol: ogni suono viene portato su una nota della scala
pentatonica di Do, cosi' non stona. Il volume e' pareggiato per ruolo e non per picco:
spostarsi deve restare sotto a confermare.
"""
import glob
import os
import subprocess
import sys
import wave

import numpy as np

RATE = 44100
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# Volume percepito di ogni suono (dB, finestra di 50 ms con pesatura A).
LEVELS = {"move": -30, "step": -28.5, "edge": -30, "tab": -27.5, "select": -24, "back": -26,
          "open": -26, "close": -27, "on": -25, "off": -27, "success": -23, "error": -24,
          "favorite": -22, "shutter": -27, "ready": -26, "launch": -22, "boot": -23}

# Strato: (libreria/file, nota finale o None, guadagno dB, ritardo ms, durata massima ms)
CONSOLE = {
    "move": [("scifi/focus", "E5", 0, 0, 0), ("k/click_003", None, -15, 0, 0)],
    "step": [("scifi/hover", "G5", 0, 0, 0), ("k/tick_002", None, -17, 0, 0)],
    "edge": [("scifi/blocked", "G3", 0, 0, 170), ("k/click_005", None, -12, 0, 0)],
    "tab": [("scifi/swipe", "C5", 0, 0, 0), ("k/open_001", None, -27, 0, 0)],
    "select": [("scifi/select", "G5", 0, 0, 0), ("cinematic/select", "G4", -5, 0, 0),
               ("k/click_002", None, -14, 0, 0)],
    "back": [("scifi/back", "G4", 0, 0, 0), ("cinematic/back", "C4", -5, 0, 0)],
    "open": [("scifi/open", "G5", 0, 0, 0), ("cinematic/open", "C5", -4, 0, 0),
             ("k/open_002", None, -28, 0, 0)],
    "close": [("scifi/close", "G4", 0, 0, 0), ("cinematic/close", "C4", -4, 0, 0),
              ("k/close_002", None, -28, 0, 0)],
    "on": [("scifi/toggle-on", "G5", 0, 0, 0), ("k/switch_002", None, -18, 0, 60)],
    "off": [("scifi/toggle-off", "E4", 0, 0, 0), ("k/switch_002", None, -20, 0, 60)],
    "success": [("scifi/success", "G5", 0, 0, 0), ("glass/success", "G5", -7, 40, 0)],
    "error": [("scifi/error", "D4", 0, 0, 0), ("cinematic/error", "D3", -4, 0, 520)],
    "favorite": [("glass/achievement", "C6", 0, 0, 1000), ("scifi/reaction", "G5", -6, 0, 0)],
    "shutter": [("k/click_003", None, 0, 0, 0), ("k/scratch_003", None, -9, 12, 110),
                ("k/click_002", None, -2, 95, 0)],
    "ready": [("glass/wake", "C5", 0, 0, 0), ("dreamy/wake", "G4", -5, 60, 0)],
    "launch": [("cinematic/start", "C4", 0, 0, 0), ("scifi/wake", "C5", -4, 0, 0),
               ("glass/achievement", "C6", -6, 260, 0), ("cinematic/achievement", "G4", -4, 200, 0)],
}
# Le serie prese da un solo carattere di UI SFX: suono di FEYORA -> suono della libreria, nota.
SINGLE = {"move": ("focus", "E5"), "step": ("hover", "G5"), "edge": ("blocked", "G3"),
          "tab": ("swipe", "C5"), "select": ("select", "G5"), "back": ("back", "G4"),
          "open": ("open", "G5"), "close": ("close", "G4"), "on": ("toggle-on", "G5"),
          "off": ("toggle-off", "E4"), "success": ("success", "G5"), "error": ("error", "D4"),
          "favorite": ("achievement", "C6"), "shutter": ("snap", None),
          "ready": ("wake", "C5"), "launch": ("level-up", "C6")}
# Il cinema resta un'ottava sotto: e' il corpo basso a dargli carattere.
CINEMA_NOTES = {"move": "E4", "step": "G4", "edge": "C3", "tab": "E4", "select": "C5", "back": "C4",
                "open": "C5", "close": "C4", "on": "C5", "off": "G3", "success": "G4", "error": "D3",
                "favorite": "E5", "ready": "C4", "launch": "C5"}
REVERB = {"console": 0.16, "cinema": 0.24, "arcade": 0.0, "zen": 0.0}
WET = {"select", "open", "close", "success", "favorite", "ready", "launch", "boot"}


def read(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(RATE),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    data = np.frombuffer(raw, np.float32).astype(float)
    loud = np.nonzero(np.abs(data) > np.abs(data).max() * 0.004)[0]
    return data[loud[0]:loud[-1] + 1]


def frequency(note):
    return 440 * 2 ** ((NOTES[note[0]] + 12 * (int(note[1:]) + 1) - 69) / 12)


def partials(data):
    """Note suonate nel tempo: (altezza in semitoni, energia) delle finestre di 50 ms."""
    size, step, found = 1 << 15, int(0.012 * RATE), []
    width = min(len(data), int(0.05 * RATE))
    bins = np.fft.rfftfreq(size, 1 / RATE)
    for start in range(0, max(1, len(data) - width), step):
        spectrum = np.abs(np.fft.rfft(data[start:start + width] * np.hanning(width), size)) ** 2
        spectrum[bins < 90] = 0
        for _ in range(3):
            top = spectrum.argmax()
            if spectrum[top] <= 0:
                break
            found.append((69 + 12 * np.log2(bins[top] / 440), spectrum[top]))
            spectrum[(bins > bins[top] * 0.94) & (bins < bins[top] * 1.06)] = 0
    return np.array(found)


def in_key(pitches, energy):
    """Quanta energia cade sulla scala pentatonica di Do; l'accordo di Do vale di piu'."""
    score = 0
    for note, weight in ((0, 1), (4, 1), (7, 1), (2, 0.8), (9, 0.75)):
        away = (pitches - note + 6) % 12 - 6
        score = np.maximum(score, weight * np.exp(-(away / 0.3) ** 2))
    return (score * energy).sum() / energy.sum()


def retune(data, note):
    """Sposta il suono vicino alla nota chiesta, dove tutte le sue note stanno in scala."""
    pitches, energy = partials(data).T
    energy = np.sqrt(energy)
    ending = np.median(pitches[-9::3])
    wanted = 69 + 12 * np.log2(frequency(note) / 440) - ending
    wanted = (wanted + 6) % 12 - 6          # l'ottava piu' vicina: il timbro non si snatura
    shifts = np.arange(wanted - 3.5, wanted + 3.5, 0.05)
    shift = max(shifts, key=lambda s: in_key(pitches + s, energy) - 0.015 * abs(s - wanted))
    ratio = 2 ** (shift / 12)
    size = len(data) * 4
    fine = np.fft.irfft(np.fft.rfft(data), size) * 4
    return np.interp(np.arange(0, len(data) - 1, ratio) * 4, np.arange(size), fine)


def fade(data, attack=0.0015, release=0.02):
    data = data.copy()
    a, r = max(1, int(attack * RATE)), min(len(data), int(release * RATE))
    data[:a] *= np.linspace(0, 1, a)
    data[-r:] *= np.linspace(1, 0, r) ** 2
    return data


def mix(layers):
    total = np.zeros(max(int(delay * RATE / 1000) + len(data) for data, _gain, delay in layers))
    for data, gain, delay in layers:
        start = int(delay * RATE / 1000)
        total[start:start + len(data)] += data / np.abs(data).max() * 10 ** (gain / 20)
    return total


def reverb(data, amount, seconds=0.45):
    """Un piccolo ambiente: rumore che decade, con gli acuti smorzati."""
    if not amount:
        return data
    size = int(seconds * RATE)
    noise = np.random.default_rng(7).normal(size=size) * np.exp(-np.arange(size) / RATE * 11)
    noise = np.convolve(noise, np.ones(9) / 9, "same")
    noise[:int(0.012 * RATE)] = 0
    noise /= np.sqrt((noise ** 2).sum())
    length = len(data) + size
    wet = np.fft.irfft(np.fft.rfft(data, 2 * length) * np.fft.rfft(noise, 2 * length))[:length]
    return np.pad(data, (0, size)) + wet * amount


def loudness(data):
    size = max(len(data), RATE // 4)
    f2 = np.maximum(np.fft.rfftfreq(size, 1 / RATE), 1) ** 2
    weight = 1.2589 * 12194 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * (f2 + 12194 ** 2) * np.sqrt(
        (f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)))
    heard = np.fft.irfft(np.fft.rfft(data, size) * weight, size) ** 2
    window = int(0.05 * RATE)
    return 10 * np.log10(np.convolve(heard, np.ones(window) / window, "same").max() + 1e-12)


def finish(data, cue):
    data = data - data.mean()
    data = data * 10 ** ((LEVELS[cue] - loudness(data)) / 20)
    peak = np.abs(data).max()
    if peak > 0.7:            # mai vicino alla saturazione, anche con piu' suoni insieme
        data *= 0.7 / peak
    kept = np.nonzero(np.abs(data) > 0.0004)[0]
    return fade(data[kept[0]:kept[-1] + 1])


def bell(note, seconds, bright=0.3):
    time = np.arange(int(seconds * RATE)) / RATE
    base = 2 * np.pi * frequency(note) * time
    tone = np.sin(base) * np.exp(-time * 2.6) + bright * np.sin(base * 2) * np.exp(-time * 5) \
        + bright * 0.4 * np.sin(base * 3) * np.exp(-time * 9)
    return tone * (1 - np.exp(-time * 220))


def pad(note, seconds, rise):
    time = np.arange(int(seconds * RATE)) / RATE
    shape = np.minimum(1, time / rise) ** 2 * np.minimum(1, (seconds - time) / (seconds * 0.55)) ** 1.6
    base = 2 * np.pi * frequency(note) * time
    return sum(np.sin(base * detune) for detune in (0.9985, 1, 1.0015)) * shape


def boot(style, library):
    """L'accensione: un fondo che sale e un arpeggio che si apre sull'accordo di Do."""
    if style == "arcade":
        tone = library("arcade/focus")
        return mix([(fade(retune(tone, note)), gain, delay) for note, gain, delay in (
            ("C5", -2, 0), ("E5", -2, 120), ("G5", -2, 240), ("C6", 0, 360), ("G5", -6, 600),
            ("C6", -3, 720))])
    low = style == "cinema"
    chimes = (("G3", 900), ("C4", 1080), ("D4", 1260), ("G4", 1440), ("C5", 1740)) if low else (
        ("G4", 900), ("C5", 1060), ("D5", 1220), ("G5", 1380), ("C6", 1660))
    layers = [(pad(note, 4.6, 1.5), gain, 0) for note, gain in (
        (("C2", 0), ("G2", -5), ("C3", -4), ("E3", -11)) if low else
        (("C3", 0), ("G3", -4), ("C4", -6), ("E4", -11)))]
    layers += [(bell(note, 2.8, 0.18 if low else 0.3), -3, delay) for note, delay in chimes]
    return mix([*layers, (retune(library("cinematic/start"), "C3"), -2, 820)])


def save(path, data):
    with wave.open(path, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((np.clip(data, -1, 1) * 32767).round().astype("<i2").tobytes())


def main(uisfx, kenney):
    packs = os.path.join(uisfx, "packages", "uisfx", "sounds")
    clicks = {os.path.basename(p)[:-4]: p for p in glob.glob(f"{kenney}/addons/*/*.wav")}

    def library(name):
        pack, sound = name.split("/")
        return read(clicks[sound] if pack == "k" else f"{packs}/{pack}/{sound}.ogg")

    def layer(name, note, gain, delay, longest):
        data = library(name)
        data = retune(data, note) if note else data
        if longest:
            data = data[:int(longest * RATE / 1000)]
        return fade(data, attack=0.0004), gain, delay

    sets = {"console": CONSOLE}
    for style, pack in (("cinema", "cinematic"), ("arcade", "arcade"), ("zen", "zen")):
        sets[style] = {cue: [(f"{pack}/{sound}", None if style == "zen" else CINEMA_NOTES.get(cue)
                              if style == "cinema" else note, 0, 0, 0)]
                       for cue, (sound, note) in SINGLE.items()}
    for style, cues in sets.items():
        folder = os.path.join(ROOT, "static", "sounds", style)
        os.makedirs(folder, exist_ok=True)
        made = {cue: mix([layer(*item) for item in layers]) for cue, layers in cues.items()}
        if style != "zen":
            made["boot"] = boot(style, library)
        else:            # l'accensione e l'avvio "Zen" restano il canto dei delfini
            made["boot"] = read(os.path.join(folder, "dolphin-song.mp3"))
            made["launch"] = made["boot"]
        for cue, data in made.items():
            if cue in WET:
                data = reverb(data / np.abs(data).max(), REVERB[style])
            save(os.path.join(folder, f"{cue}.wav"), finish(data, cue))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
