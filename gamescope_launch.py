"""Capisce quando un gioco appena avviato e' davvero partito.

Prima del gioco passano spesso altre finestre: il client, un launcher, l'anti-cheat. Finche' il
gioco non disegna davvero, quelle piccole restano dietro la schermata di avvio di FEYORA. Quelle
dei client (Steam, Epic, Nexus...) vi restano sempre: se si fermano, un avviso dice dove sono.
"""
from __future__ import annotations

import time
from typing import NamedTuple

from gamescope_media import OverlayError

TICK_SECONDS = 0.1          # una finestra di passaggio si vede al massimo per questo tempo
FRAMES = 20                 # disegnati da una finestra perche' non sia solo un'immagine ferma
STEADY_SECONDS = 3          # da quanto disegna: i launcher si chiudono prima
SMALL_STEADY_SECONDS = 10
STILL_SECONDS = 20          # grande e davanti, ma i fotogrammi non arrivano
HELPER_SECONDS = 12         # oltre, una finestra piccola forse aspetta una risposta
CLIENT_SECONDS = 10         # oltre, un client forse aspetta una risposta: lo si dice
DOUBT_SECONDS = 60          # il processo del gioco non si riconosce: ci si fida della finestra
QUIET_SECONDS = 90          # in cui un client aperto nascosto puo' mostrare le sue finestre
MUSIC_SECONDS = 300         # lo stesso per un lettore: spotify-launcher prima lo aggiorna
SETTLE_SECONDS = 20         # dopo la finestra del lettore, per le altre che apre
GIVE_UP_SECONDS = 900       # Steam puo' aggiornare il gioco prima di avviarlo


class LoadingWindow(NamedTuple):
    window: int
    pid: int
    big: bool
    client: bool            # di Steam, Epic, Nexus...: non e' mai il gioco
    hidden: bool
    player: bool = False    # del lettore musicale


class LaunchWatch:
    """Usata da un solo thread. report(sure) avvisa FEYORA, che risponde se e' d'accordo.

    waiting(finestra) segnala, una volta per avvio, un client fermo li' dietro.
    """

    def __init__(self, system, report, waiting=lambda _window: None, clock=time.monotonic):
        self.system, self._report, self._waiting, self._clock = system, report, waiting, clock
        self.active = False

    def begin(self, app: bool = False) -> None:
        """app: si e' aperto un programma, magari proprio un client o un lettore musicale."""
        self._since, self._app = self._clock(), app
        self._old = {item.window for item in self._windows()}
        self._seen: dict[int, float] = {}   # finestra piccola -> da quando c'e'
        self._shown: set[int] = set()       # gia' mostrate, o scelte dall'utente
        self._left: set[int] = set()        # lasciate dall'utente: non tornano da sole
        self._told = False
        self._leave()
        self.system.count_frames(True)
        self.active = True

    def _windows(self) -> list[LoadingWindow]:
        return [item._replace(client=item.client and not self._app)
                for item in self.system.loading_windows(self._app)]

    def stop(self) -> None:
        self.active = False
        self.system.count_frames(False)

    def chosen(self) -> None:
        """L'utente ha appena scelto dall'overlay la finestra che ora sta davanti."""
        if self.active:
            front = self.system.windows.front()
            self._left = {item.window for item in self._windows()
                          if item.big or item.window in self._shown} - {front}
            self._shown.add(front)

    def _leave(self) -> None:
        self._candidate, self._first = 0, 0.0

    def tick(self) -> None:
        if not self.active:
            return
        now = self._clock()
        if now - self._since > GIVE_UP_SECONDS:
            self.stop()
            return
        windows = {item.window: item for item in self._windows()}
        frames, front = self.system.count_frames(True), self.system.windows.front()
        if self._candidate not in windows:
            self._leave()
        shown = windows.get(front)
        if shown and shown.client and front in self._shown:
            return      # l'utente sta rispondendo al client
        if shown and not shown.client and (shown.big or front in self._shown):
            self._judge(shown, frames, now)
        elif not (shown and shown.client) and self._candidate and (
                self._drawn(windows[self._candidate], frames) >= FRAMES):
            self._tell(now, True)       # l'utente e' tornato a FEYORA a gioco aperto
        else:
            self._keep_behind(windows, front, now)

    def _drawn(self, item: LoadingWindow, frames) -> int:
        return frames[item.pid] - self._base

    def _judge(self, item: LoadingWindow, frames, now: float) -> None:
        if self._candidate != item.window:
            self._candidate = item.window
            self._first = self._from = now
            self._base = frames[item.pid]
        waited = now - self._from
        steady = STEADY_SECONDS if item.big else SMALL_STEADY_SECONDS
        if waited >= steady and self._drawn(item, frames) >= FRAMES or waited >= STILL_SECONDS:
            self._tell(now, now - self._first >= DOUBT_SECONDS)

    def _tell(self, now: float, sure: bool) -> None:
        if self._report(sure):
            self.stop()
        else:
            self._from = now        # era un launcher: si riguarda fra un po'

    def _keep_behind(self, windows: dict, front: int, now: float) -> None:
        new = [item for item in windows.values() if item.window not in self._old]
        game = next((item for item in new if item.big and not item.client
                     and item.window not in self._left), None)
        if game and game.hidden:        # era nata piccola, poi ha riempito lo schermo
            self._bring(game)
            return
        if front in windows and windows[front].client:      # anche se era gia' aperto prima
            self._bring(game)
        for item in new:
            if item is game or item.window in self._shown or item.window in self._left:
                continue
            waited = now - self._seen.setdefault(item.window, now)
            if item.client:
                if waited >= CLIENT_SECONDS and not (self._told or game):
                    self._told = True
                    self._waiting(item.window)
                continue
            if waited >= HELPER_SECONDS:
                self._shown.add(item.window)
                self._bring(item)
                return
            if item.window == front:
                self._bring(game)
                return

    def _bring(self, item: LoadingWindow | None) -> None:
        """Davanti quella finestra, o FEYORA."""
        try:
            self.system.show_window(item.window) if item else self.system.show_launcher()
        except OverlayError:
            pass        # chiusa nel frattempo: si riprova al prossimo giro


class QuietStart:
    """FEYORA ha aperto un programma che deve restare dietro: un client, per scaricare, o con
    `music` il lettore musicale. Si raggiunge comunque dalle Finestre dell'overlay."""

    def __init__(self, system, clock=time.monotonic, music: bool = False):
        self.system, self._clock, self._music = system, clock, music
        self.active = False

    def _windows(self) -> dict[int, LoadingWindow]:
        return {item.window: item for item in self.system.loading_windows(True)}

    def _stays_behind(self, item: LoadingWindow) -> bool:
        return item.window not in self._old and (item.player if self._music else item.client)

    def begin(self) -> None:
        if not self.active:
            self._used = [self.system.windows.front()]      # dalla piu' recente
            self._old = set(self._windows())
        self._until = self._clock() + (MUSIC_SECONDS if self._music else QUIET_SECONDS)
        self.active = True

    def stop(self) -> None:
        self.active = False

    def tick(self) -> None:
        if not self.active:
            return
        now = self._clock()
        if now > self._until:
            self.stop()
            return
        windows, front = self._windows(), self.system.windows.front()
        if front not in windows or not self._stays_behind(windows[front]):
            if front != self._used[0]:          # cio' che si stava usando
                self._used = [front, *(item for item in self._used if item != front)]
            return
        if self._music and windows[front].big:  # il lettore c'e': ne manca al piu' un'altra
            self._until = min(self._until, now + SETTLE_SECONDS)
        # Spotify dice chi e' solo dopo aver aperto la finestra: per un attimo puo' essere
        # sembrata quella in uso.
        before = next((item for item in self._used if item not in windows
                       or not self._stays_behind(windows[item])), 0)
        try:
            if before in windows:
                self.system.show_window(before)
            else:
                self.system.show_launcher()
        except OverlayError:
            pass        # chiusa nel frattempo: si riprova al prossimo giro
