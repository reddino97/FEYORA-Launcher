"""Suoni dell'overlay: gli stessi del launcher, mescolati dal server audio al gioco.

Usa libpulse-simple, presente ovunque ci sia PipeWire o PulseAudio e nel runtime Flatpak.
Se manca, o se il server audio non risponde, l'overlay resta muto e funziona lo stesso.
"""
from __future__ import annotations

import array
import ctypes
import logging
import os
import queue
import sys
import threading
import time
import wave

STREAM_NAME = "FEYORA overlay"     # il mixer dell'overlay la riconosce e non la elenca
SOUNDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "sounds")
DEFAULT_STYLE = "feyora"
# Il sistema ricorda il volume di ogni programma. Per l'overlay, che i mixer non mostrano, un
# volume finito a zero resterebbe cosi' per sempre: il suo si sceglie solo in FEYORA.
STREAM_PROPERTIES = "state.restore-props=false"
RETRY_SECONDS = 30                 # dopo un errore del server audio
IDLE_SECONDS = 4                   # dopo l'ultimo suono la scheda audio torna libera
BLOCK = 0.01                       # secondi scritti per volta: quanto aspetta un suono nuovo
BUFFER = 0.04
MAX_VOICES = 6
_PLAYBACK, _S16LE, _UNSET = 1, 3, 0xFFFFFFFF


class _SampleSpec(ctypes.Structure):
    _fields_ = [("format", ctypes.c_int), ("rate", ctypes.c_uint32), ("channels", ctypes.c_uint8)]


class _BufferAttributes(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in
                ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]


class PulseOutput:
    """Una connessione mono a 16 bit; write() si blocca finche' c'e' posto."""

    def __init__(self, rate: int):
        library = ctypes.CDLL("libpulse-simple.so.0")
        library.pa_simple_new.restype = ctypes.c_void_p
        library.pa_simple_new.argtypes = [
            ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p,
            ctypes.POINTER(_SampleSpec), ctypes.c_void_p, ctypes.POINTER(_BufferAttributes),
            ctypes.POINTER(ctypes.c_int)]
        library.pa_simple_write.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int)]
        library.pa_simple_free.argtypes = [ctypes.c_void_p]
        self._library, error = library, ctypes.c_int()
        wanted = int(rate * BUFFER) * 2
        # libpulse-simple non accetta proprieta': le legge da questa variabile mentre si collega.
        before = os.environ.get("PULSE_PROP")
        os.environ["PULSE_PROP"] = " ".join(filter(None, (before, STREAM_PROPERTIES)))
        try:
            self._stream = library.pa_simple_new(
                None, b"FEYORA", _PLAYBACK, None, STREAM_NAME.encode(),
                ctypes.byref(_SampleSpec(_S16LE, rate, 1)), None,
                ctypes.byref(_BufferAttributes(_UNSET, wanted, wanted // 2, _UNSET, _UNSET)),
                ctypes.byref(error))
        finally:
            if before is None:
                del os.environ["PULSE_PROP"]
            else:
                os.environ["PULSE_PROP"] = before
        if not self._stream:
            raise OSError(f"server audio non disponibile ({error.value})")

    def write(self, data: bytes) -> None:
        error = ctypes.c_int()
        if self._library.pa_simple_write(self._stream, data, len(data), ctypes.byref(error)) < 0:
            raise OSError(f"scrittura audio non riuscita ({error.value})")

    def close(self) -> None:
        if self._stream:
            self._library.pa_simple_free(self._stream)
            self._stream = None


class SoundPlayer:
    """play() ritorna subito: un thread mescola le voci e apre l'uscita solo quando serve."""

    def __init__(self, folder: str = SOUNDS_DIR, output=PulseOutput):
        self._folder, self._output = folder, output
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._cache: dict[tuple[str, str], tuple[int, array.array] | None] = {}
        self._retry_at = 0.0       # fino ad allora l'uscita audio si considera guasta
        self._warned = False
        self.enabled, self.volume, self.style = True, 0.7, DEFAULT_STYLE
        self._thread = threading.Thread(target=self._run, name="FeyoraOverlaySound", daemon=True)
        self._thread.start()

    def configure(self, settings: dict) -> None:
        """Segue le impostazioni del launcher."""
        self.enabled = settings.get("sfx") is not False and settings.get("hud_sfx") is not False
        volume = settings.get("sfx_volume")
        self.volume = min(1.0, max(0.0, (70 if volume is None else float(volume)) / 100))
        style = str(settings.get("sfx_style") or DEFAULT_STYLE)
        self.style = style if os.path.isdir(os.path.join(self._folder, style)) else DEFAULT_STYLE

    def play(self, cue: str, semitones: float = 0) -> None:
        if self.enabled and self.volume > 0 and time.monotonic() >= self._retry_at:
            self._queue.put((self.style, cue, self.volume, 2 ** (semitones / 12)))

    def stop(self) -> None:
        self._queue.put(None)
        self._thread.join(timeout=1)

    # ------------------------------------------------------------ thread del suono
    def _load(self, style: str, cue: str) -> tuple[int, array.array] | None:
        key = (style, cue)
        if key not in self._cache:
            try:
                with wave.open(os.path.join(self._folder, style, f"{cue}.wav"), "rb") as file:
                    samples = array.array("h", file.readframes(file.getnframes()))
                    if sys.byteorder == "big":
                        samples.byteswap()
                    self._cache[key] = file.getframerate(), samples
            except (OSError, EOFError, wave.Error) as exc:
                logging.warning("Suono dell'overlay non leggibile: %s (%s)", cue, exc)
                self._cache[key] = None
        return self._cache[key]

    def _voice(self, request) -> tuple[int, list[float]] | None:
        style, cue, volume, ratio = request
        sound = self._load(style, cue)
        if sound is None:
            return None
        rate, samples = sound
        if ratio == 1:
            return rate, [value * volume for value in samples]
        last = len(samples) - 1
        shifted = []
        for index in range(int(last / ratio)):
            place = index * ratio
            low = int(place)
            shifted.append((samples[low] + (samples[low + 1] - samples[low]) * (place - low)) * volume)
        return rate, shifted

    def _run(self) -> None:
        while (request := self._queue.get()) is not None:
            try:
                if not self._session(request):
                    return
            except OSError as exc:
                # Non si riprova a ogni tasto, ma il server audio puo' tornare; si avvisa una volta.
                if not self._warned:
                    logging.warning("Overlay senza suoni: %s", exc)
                self._warned = True
                self._retry_at = time.monotonic() + RETRY_SECONDS
                if not self._forget():
                    return
            except Exception:
                logging.exception("Suono dell'overlay non riuscito")

    def _forget(self) -> bool:
        """Butta i suoni rimasti in attesa, ormai vecchi. Falso se bisogna smettere."""
        while True:
            try:
                if self._queue.get_nowait() is None:
                    return False
            except queue.Empty:
                return True

    def _session(self, request) -> bool:
        """Suona finche' arrivano richieste, poi libera l'uscita. Falso se bisogna smettere."""
        first = self._voice(request)
        if first is None:
            return True
        rate, samples = first
        size = int(rate * BLOCK)
        voices, silent = [[samples, 0]], 0
        output = self._output(rate)
        self._warned = False
        try:
            while silent < IDLE_SECONDS / BLOCK:
                while True:
                    try:
                        request = self._queue.get_nowait()
                    except queue.Empty:
                        break
                    if request is None:
                        return False
                    voice = self._voice(request)
                    if voice:
                        voices = [*voices[1 - MAX_VOICES:], [voice[1], 0]]
                block = [0.0] * size
                for voice in voices:
                    samples, start = voice
                    for index, value in enumerate(samples[start:start + size]):
                        block[index] += value
                    voice[1] += size
                voices = [voice for voice in voices if voice[1] < len(voice[0])]
                silent = 0 if voices else silent + 1
                data = array.array("h", (int(max(-32767, min(32767, value))) for value in block))
                if sys.byteorder == "big":
                    data.byteswap()
                output.write(data.tobytes())
        finally:
            output.close()
        return True
