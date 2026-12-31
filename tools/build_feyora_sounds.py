#!/usr/bin/env python3
"""Genera static/sounds/feyora: note morbide costruite da zero, senza librerie esterne.

    python3 tools/build_feyora_sounds.py [cartella]

Serve numpy. Va rieseguito solo per cambiare i suoni. Nessuna nota scivola: sono tocchi fermi,
sulla scala pentatonica di Do come la musica della Home. LENGTH e ROOM regolano quanto durano
e quanto riecheggiano. Il volume e' pareggiato per ruolo da build_sounds.py.
"""
import os
import sys

import numpy as np

import build_sounds as sounds

RATE = sounds.RATE
LENGTH = 2.15       # durata delle note
ROOM = 0.20         # quanto ambiente si sente
TAIL = 0.45         # secondi di ambiente


def clock(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def silk(note, tau):
    """Tasto elettrico morbido: brillante per un istante, poi rotondo."""
    tau *= LENGTH
    time = clock(max(.15, tau * 7))
    phase = 2 * np.pi * sounds.frequency(note) * time
    tone = np.sin(phase + 1.1 * np.exp(-time / .03) * np.sin(phase))
    tone += .12 * np.sin(4 * phase) * np.exp(-time / .012)
    return tone * np.exp(-time / tau) * (1 - np.exp(-time / .0015))


def puff(noise, seconds, low, high, tau, rise):
    """Un soffio: rumore filtrato con dolcezza."""
    time = clock(seconds)
    pitch = np.maximum(np.fft.rfftfreq(len(time), 1 / RATE), 1)
    data = np.fft.rfft(noise.normal(size=len(time)))
    data = np.fft.irfft(data / (1 + (pitch / high) ** 4) / (1 + (low / pitch) ** 4), len(time))
    return data / np.abs(data).max() * (1 - np.exp(-time / rise)) * np.exp(-time / tau)


def swell(noise, chord, seconds, rise, fall):
    """Un accordo che si apre schiarendosi e poi si spegne."""
    time = clock(seconds)
    shape = np.minimum(1, time / rise)
    shape = shape ** 2 * (3 - 2 * shape) * np.exp(-np.maximum(0, time - rise) / fall)
    total = np.zeros(len(time))
    for note, gain in chord:
        for detune in (.9988, 1.0013):
            phase = 2 * np.pi * sounds.frequency(note) * detune * time + noise.uniform(0, 6.28)
            total += gain * sum(np.sin(phase * k) / k ** 1.35 * shape ** (1 + (k - 1) * .8)
                                for k in range(1, 6))
    return total / np.abs(total).max() * np.minimum(1, (seconds - time) / (seconds * .12))


def lay(*layers):
    """Somma gli strati: (suono, guadagno, ritardo in secondi)."""
    starts = [round(delay * RATE) for _data, _gain, delay in layers]
    total = np.zeros(max(start + len(layer[0]) for start, layer in zip(starts, layers)))
    for start, (data, gain, _delay) in zip(starts, layers):
        total[start:start + len(data)] += data * gain
    return total


def skipped(noise, count):
    """Salta dei numeri casuali: l'accensione scelta all'ascolto nasce da questo punto della serie."""
    noise.uniform(size=count)
    return noise


def notes(*items):
    return lay(*((silk(note, tau), gain, delay) for note, tau, gain, delay in items))


def cues():
    noise, fill = np.random.default_rng(12), np.random.default_rng(5)
    ground = (("G2", .5), ("D3", .6), ("A3", .7), ("B3", .55), ("D4", .4))
    wide = (("C3", .6), ("G3", .7), ("D4", .5), ("E4", .5), ("G4", .3))
    return {
        "move": notes(("D4", .022, 1, 0)),
        "step": notes(("G4", .011, 1, 0)),
        "edge": lay((silk("D3", .028), 1, 0), (puff(noise, .08, 90, 500, .012, .002), .5, 0)),
        "tab": notes(("D4", .022, .6, 0), ("G4", .03, .75, .04)),
        "select": notes(("E4", .035, .6, 0), ("A4", .06, .9, .055)),
        "back": notes(("E4", .03, .7, 0), ("A3", .05, .8, .05)),
        "open": lay((notes(("A3", .06, .6, 0), ("E4", .07, .6, .045), ("A4", .09, .55, .09)), 1, 0),
                    (puff(noise, .3, 400, 2200, .09, .05), .1, 0)),
        "close": lay((notes(("E4", .04, .55, 0), ("A3", .06, .7, .045)), 1, 0),
                     (puff(noise, .2, 250, 1300, .05, .015), .08, 0)),
        "on": notes(("D4", .018, .5, 0), ("A4", .032, .9, .04)),
        "off": notes(("A4", .018, .5, 0), ("D4", .03, .9, .04)),
        "success": notes(("C4", .07, .6, 0), ("E4", .08, .65, .085), ("G4", .09, .65, .17),
                         ("C5", .13, .6, .255)),
        "error": notes(("C4", .045, .9, 0), ("A3", .07, 1, .13)),
        "favorite": notes(("G4", .05, .7, 0), ("D5", .1, .65, .075), ("G5", .09, .25, .15)),
        "shutter": lay((puff(noise, .05, 500, 3500, .007, .0008), .8, 0),
                       (puff(noise, .09, 250, 2200, .014, .001), 1, .055)),
        "ready": notes(("A3", .12, .55, 0), ("E4", .13, .6, .13), ("A4", .16, .6, .26)),
        # L'immagine del gioco riempie lo schermo in circa mezzo secondo: un colpo morbido, l'aria
        # che si apre e l'accordo pieno quando c'e' tutta. Poi si spegne piano, senza melodia,
        # mentre il gioco si carica.
        "launch": lay((silk("C2", .06), .26, 0), (silk("C3", .035), .24, 0),
                      (puff(fill, .1, 60, 420, .018, .002), .16, 0),
                      (puff(fill, 1.6, 250, 1100, .3, .2), .3, 0),
                      (puff(fill, 1.6, 900, 3200, .28, .14), .2, .2),
                      (swell(fill, wide, 5.2, .55, 1.35), 1.25, .04),
                      (notes(("G4", .42, .2, .5), ("D5", .46, .17, .53)), 1, 0)),
        "boot": lay((swell(skipped(noise, 10), ground, 4.5, 1.25, 1), .8, 0),
                    (puff(noise, 2.4, 300, 2600, .6, .9), .07, .1),
                    (notes(("D4", .27, .36, 1), ("G4", .27, .36, 1.22), ("D5", .32, .3, 1.5)), 1, 0)),
    }


# Quanto ambiente rispetto a ROOM: chi si ripete di continuo ne ha meno, o impasterebbe.
WET = {"move": .55, "step": .3, "edge": .4, "shutter": .3, "launch": 1.6, "boot": 1.8}


def main(folder=os.path.join(sounds.ROOT, "static", "sounds", "feyora")):
    os.makedirs(folder, exist_ok=True)
    for cue, data in cues().items():
        data = sounds.fade(data, .0008, min(.04, len(data) / RATE * .3))
        data = sounds.reverb(data / np.abs(data).max(), ROOM * WET.get(cue, 1), TAIL)
        sounds.save(os.path.join(folder, f"{cue}.wav"), sounds.finish(data, cue))


if __name__ == "__main__":
    main(*sys.argv[1:])
