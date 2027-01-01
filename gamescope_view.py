"""Contenuto dell'overlay Linux: che cosa mostrare, senza disegnare nulla.

collect() legge i dati (thread di lavoro), build_view() li trasforma in una View
immutabile che OverlayWindow disegna.
"""
from __future__ import annotations

import re
import time
from typing import NamedTuple

import session
from gamescope_keyboard import ACCENTS, SYMBOLS, Keyboard
from gamescope_network import DNS

SECTIONS = ("game", "windows", "audio", "music", "internet", "performance", "scaling", "system")
SECTION_ICONS = {"game": "sports_esports", "windows": "select_window",
                 "audio": "volume_up", "music": "music_note",
                 "internet": "language",
                 "performance": "speed", "scaling": "aspect_ratio",
                 "system": "power_settings_new"}

NETWORK_SECONDS = 3     # ogni quanto si rilegge la rete mentre la sezione e' aperta
MAX_WINDOWS = 9         # tessere leggibili una accanto all'altra: le meno recenti restano fuori

LABELS = {
    "it": {
        "vrr": "Refresh variabile", "hdr": "HDR",
        "vrr_missing": "Questo schermo non lo offre: nel desktop accendilo prima nelle impostazioni Schermi",
        "hdr_missing": "Questo schermo non lo offre: nel desktop accendilo prima nelle impostazioni Schermi",
        "hdr_on_hint": "HDR acceso. Per ogni gioco attivalo anche in Dettagli → Opzioni di avvio",
        "pad_low": "Controller quasi scarico", "pad_low_hint": "Batteria al {}%",
        "game": "Gioco", "audio": "Audio", "music": "Musica", "performance": "Prestazioni",
        "scaling": "Scaling", "resume": "Riprendi", "to_launcher": "Vai a FEYORA",
        "to_game": "Torna al gioco", "screenshot": "Cattura", "close_game": "Chiudi gioco",
        "confirm": "Premi ancora", "no_game": "Nessun gioco aperto",
        "no_game_hint": "Aprine uno da FEYORA", "playing_for": "In gioco da {}",
        "just_opened": "Appena aperto",
        "behind": "Aperto dietro FEYORA", "hours": "{} h {} min", "minutes": "{} min",
        "volume_down": "Abbassa", "volume_mute": "Muto", "volume_unmute": "Riattiva",
        "volume_up": "Alza", "output": "Cambia uscita", "microphone": "Microfono",
        "mixer": "Volume app", "muted": "Muto", "active": "Attivo",
        "devices_title": "Uscite e microfoni", "outputs": "Uscite", "inputs": "Microfoni",
        "mixer_title": "Volume delle app", "no_apps": "Nessuna app sta suonando",
        "previous": "Precedente", "play": "Riproduci", "pause": "Pausa", "next": "Successivo",
        "open_player": "Apri {}", "players": "Cambia lettore",
        "players_title": "Lettori musicali", "players_open": "Aperti",
        "players_closed": "Da aprire",
        "player_behind": "Si apre in sottofondo: lo trovi in Finestre",
        "player_here": "È già aperto: lo trovi in Finestre",
        "player_desktop": "È già aperto sul desktop: comandalo da qui",
        "no_player": "Nessun lettore musicale aperto", "no_player_hint": "Aprilo con {}",
        "no_player_app": "Nessun lettore musicale installato",
        "moving": "Discord si apre qui…", "opening": "Si apre fra qualche secondo",
        "call_elsewhere": "Sei in chiamata sul desktop: aprirlo qui la chiude. Premi ancora",
        "key_pointer": "Puntatore", "key_click": "Clic", "key_open": "Apri",
        "bt": "Bluetooth", "bt_devices": "Dispositivi", "bt_title": "Dispositivi Bluetooth",
        "bt_count": "{} connessi", "bt_one": "1 connesso", "bt_zero": "Nessuno",
        "bt_yours": "I tuoi dispositivi", "bt_near": "Nelle vicinanze",
        "bt_searching": "Cerco dispositivi in abbinamento…", "bt_battery": "Connesso · {}%",
        "bt_on": "Connesso", "bt_off": "Non connesso", "bt_new": "Da abbinare",
        "bt_missing": "Bluetooth non disponibile", "bt_no_tool": "Per cercare dispositivi serve bluez-utils",
        "bt_disabled": "Il Bluetooth è spento",
        "bt_connecting": "Connessione a {}…", "bt_done": "Connesso", "bt_gone": "Scollegato",
        "bt_away": "Non risponde: accendilo e avvicinalo", "bt_failed": "Bluetooth: operazione non riuscita",
        "bt_refused": "Abbinamento rifiutato: rimuovilo e rimettilo in abbinamento",
        "bt_pad": "Scollega il controller. Premi ancora per confermare",
        "bt_pads": "Il controller si scollegherà. Premi ancora per confermare",
        "bt_forget": "Rimuovere {}? Premi ancora {}", "bt_forgotten": "Rimosso",
        "hint_connect": "Collega o scollega", "hint_forget": "Rimuovi",
        "internet": "Connessione", "no_network": "Rete non gestibile da qui",
        "no_network_hint": "Serve NetworkManager", "cable": "Connesso via cavo",
        "ethernet": "Ethernet", "by_wifi": "Connesso in Wi-Fi", "connected": "Connesso",
        "no_internet": "Internet non raggiungibile",
        "portal": "Serve l'accesso dalla pagina web della rete",
        "offline": "Non connesso", "offline_hint": "Collega il cavo o scegli una rete Wi-Fi",
        "offline_wifi_off": "Collega il cavo o accendi il Wi-Fi",
        "offline_cable": "Collega il cavo di rete", "online_again": "Di nuovo connesso",
        "wifi": "Wi-Fi", "wifi_networks": "Reti Wi-Fi", "dns": "DNS", "dns_title": "Server DNS",
        "dns_auto": "Automatico", "dns_custom": "Personalizzato", "dns_auto_hint": "Del tuo router",
        "limit_missing": "Questo gioco non accetta il limite FPS di FEYORA",
        "dns_changed": "DNS cambiato", "no_wifi": "Nessuna scheda Wi-Fi",
        "wifi_disabled": "Il Wi-Fi è spento", "no_networks": "Nessuna rete trovata",
        "net_active": "Connessa", "net_saved": "Salvata", "net_open": "Aperta",
        "net_locked": "Protetta", "connecting": "Connessione a {}…", "wifi_done": "Connesso",
        "wifi_password": "Password non accettata", "wifi_gone": "Rete non più raggiungibile",
        "wifi_short": "La password ha almeno 8 caratteri",
        "wifi_unsupported": "Questa rete va configurata dal desktop",
        "network_missing": "Serve NetworkManager", "network_failed": "Rete non cambiata",
        "keyboard_title": "Password di {}", "key_space": "Spazio", "key_show": "Mostra",
        "key_hide": "Nascondi", "key_done": "Connetti", "hint_type": "Scrivi",
        "hint_erase": "Cancella", "key_shift": "Maiuscole", "key_symbols": "Simboli", "key_accents": "Accenti",
        "key_letters": "Lettere", "hint_stop": "Esci", "key_keyboard": "Tastiera", "hint_cancel": "Annulla",
        "osd_level": "Contatore FPS", "essential": "Essenziale", "full": "Completo",
        "osd_position": "Posizione", "top-left": "Alto sx", "top-right": "Alto dx",
        "bottom-left": "Basso sx", "bottom-right": "Basso dx",
        "fps_limit": "Limite FPS", "power": "Profilo energia",
        "off": "No", "on": "Sì", "power-saver": "Risparmio", "balanced": "Bilanciato",
        "performance_mode": "Massimo",
        "linear": "Lineare", "fsr": "FSR", "nis": "NIS", "pixel": "Pixel",
        "linear_hint": "Morbido", "fsr_hint": "Dettagliato", "nis_hint": "Contrastato",
        "pixel_hint": "Retrò", "sharpness": "Nitidezza", "high": "Alta", "medium": "Media",
        "low": "Bassa", "remember": "Ricorda",
        "upscaled": "Il filtro è in uso", "native":
        "Il gioco è già alla risoluzione dello schermo: per usare il filtro abbassala nel gioco",
        "blocked": "Bloccato", "mod_menu": "Menu mod",
        "optiscaler": "OptiScaler", "noexcuse": "NoExcuse",
        "mods_checking": "Controllo il gioco: riprova fra poco",
        "mods_warning": "Solo per giocare da soli, mai online. Premi ancora per attivarlo",
        "mods_steam": "Funziona solo con i giochi avviati da Steam",
        "mods_native": "Questo gioco è per Linux: serve la versione Windows con Proton",
        "mods_proton": "Scegli Proton-CachyOS o GE-Proton per questo gioco, in Steam",
        "mods_unknown": "Bloccato: non riesco a verificare che sia solo per giocatore singolo",
        "mods_online": "Bloccato: il gioco ha una parte online o condivisa, rischi il ban",
        "mods_anticheat": "Bloccato: il gioco contiene un anti-cheat, rischi il ban",
        "mods_own_fix": "Questo gioco ha già una tua correzione di protonfixes: non la tocco",
        "mods_gpu": "NoExcuse su Linux richiede una Radeon RX 7000 o RX 9000",
        "mods_no_fsr": "Il gioco non include la generazione di fotogrammi FSR 3.1",
        "mods_download": "Scaricamento non riuscito: controlla la connessione",
        "mods_changed": "Il file scaricato non è quello atteso: non lo uso",
        "mods_files": "Non riesco a modificare i file del gioco",
        "mods_verify": "Manca il file originale: in Steam verifica l'integrità dei file",
        "optiscaler_wait": "Preparo OptiScaler…",
        "noexcuse_wait": "Scarico NoExcuse dal sito del suo autore…",
        "optiscaler_on": "Attivo dal prossimo avvio del gioco: poi scegli DLSS o FSR nel gioco",
        "noexcuse_on": "Attivo dal prossimo avvio: poi accendi la generazione FSR nel gioco",
        "mod_removed": "Tolto: vale dal prossimo avvio del gioco",
        "closing": "Chiusura del gioco…", "close_warning": "I progressi non salvati andranno persi",
        "saved": "Immagine salvata: {}",
        "remembered": "Impostazioni ricordate per questo gioco",
        "forgotten": "Impostazioni dimenticate per questo gioco",
        "failed": "Operazione non riuscita", "unavailable": "Funzione non disponibile",
        "hint_select": "Scegli", "hint_close": "Chiudi", "hint_back": "Indietro",
        "hint_mute": "Muto", "hint_volume": "Volume",
        "system": "Arresta", "computer": "Computer", "power_off": "Spegni",
        "reboot": "Riavvia", "suspend": "Sospendi", "reboot_eac": "Riavvia con EAC",
        "reboot_gnome": "Riavvia in GNOME",
        "confirm_hint": "Premi ancora per confermare",
        "power_hint": "Il gioco aperto verrà chiuso: salva prima la partita",
        "eac_ready": "Per Fortnite serve il riavvio con Easy Anti-Cheat",
        "eac_active": "Avviato con Easy Anti-Cheat: vale fino al prossimo riavvio",
        "eac_password": "Scrivi la password nella finestra che si apre",
        "eac_cancelled": "Riavvio con EAC annullato", "eac_failed": "Riavvio con EAC non riuscito",
        "going_down": "Il computer si sta spegnendo…", "restarting": "Il computer si riavvia…",
        "gamemode": "Modalità gioco", "to_desktop": "Torna al desktop",
        "entering": "Passo alla modalità gioco…", "leaving": "Torno al desktop…",
        "gamemode_password": "Solo la prima volta serve la password di amministratore",
        "gamemode_cancelled": "Modalità gioco non installata: serve la password",
        "gamemode_failed": "La modalità gioco non si è avviata",
        "session_ready": "Pronta: esci da GNOME e scegli FEYORA nella schermata di accesso",
        "password_title": "Serve la password", "password_ok": "Conferma",
        "password_wrong": "Password sbagliata: riprova",
        "windows": "Finestre", "window_front": "In primo piano", "window_back": "Aperta dietro",
        "no_windows": "Nessuna finestra aperta", "window_gone": "Questa finestra è già chiusa",
        "hint_switch": "Passa qui", "hint_close_window": "Chiudi finestra",
        "hint_force": "Forza chiusura", "closing_window": "Chiusura di {}…",
        "window_closed": "{}: finestra chiusa",
        "client_waiting": "È aperto in background: se il gioco non parte, forse aspetta una risposta",
        "still_open": "Ancora aperta: forse aspetta una risposta. Y la chiude con la forza",
        "force_warning": "Premi ancora Y: ciò che non è salvato andrà perso",
        "own_window": "FEYORA non si chiude da qui", "mouse": "Mouse gamepad",
        "mouse_on": "Mouse gamepad attivo",
        "key_right_click": "Clic destro", "key_enter": "Invio", "key_esc": "Esc",
        "mouse_off": "Disattiva",
    },
    "en": {
        "vrr": "Variable refresh", "hdr": "HDR",
        "vrr_missing": "Not offered by this screen: on the desktop, turn it on first in Displays settings",
        "hdr_missing": "Not offered by this screen: on the desktop, turn it on first in Displays settings",
        "hdr_on_hint": "HDR is on. Also turn it on for each game in Details → Launch options",
        "pad_low": "Controller battery low", "pad_low_hint": "{}% left",
        "game": "Game", "audio": "Audio", "music": "Music", "performance": "Performance",
        "scaling": "Scaling", "resume": "Resume", "to_launcher": "Go to FEYORA",
        "to_game": "Back to game", "screenshot": "Capture", "close_game": "Close game",
        "confirm": "Press again", "no_game": "No game open",
        "no_game_hint": "Open one from FEYORA", "playing_for": "Playing for {}",
        "just_opened": "Just opened",
        "behind": "Open behind FEYORA", "hours": "{} h {} min", "minutes": "{} min",
        "volume_down": "Lower", "volume_mute": "Mute", "volume_unmute": "Unmute",
        "volume_up": "Raise", "output": "Change output", "microphone": "Microphone",
        "mixer": "App volume", "muted": "Muted", "active": "On",
        "devices_title": "Outputs and microphones", "outputs": "Outputs", "inputs": "Microphones",
        "mixer_title": "App volume", "no_apps": "No app is playing sound",
        "previous": "Previous", "play": "Play", "pause": "Pause", "next": "Next",
        "open_player": "Open {}", "players": "Change player",
        "players_title": "Music players", "players_open": "Open",
        "players_closed": "Installed",
        "player_behind": "Opening in the background: find it in Windows",
        "player_here": "Already open: find it in Windows",
        "player_desktop": "Already open on the desktop: control it from here",
        "no_player": "No music player open", "no_player_hint": "Use {}",
        "no_player_app": "No music player installed",
        "moving": "Discord is opening here…", "opening": "It opens in a few seconds",
        "call_elsewhere": "You are in a call on the desktop: opening it here ends it. Press again",
        "key_pointer": "Pointer", "key_click": "Click", "key_open": "Open",
        "bt": "Bluetooth", "bt_devices": "Devices", "bt_title": "Bluetooth devices",
        "bt_count": "{} connected", "bt_one": "1 connected", "bt_zero": "None",
        "bt_yours": "Your devices", "bt_near": "Nearby",
        "bt_searching": "Looking for devices in pairing mode…", "bt_battery": "Connected · {}%",
        "bt_on": "Connected", "bt_off": "Not connected", "bt_new": "Not paired",
        "bt_missing": "Bluetooth is not available", "bt_no_tool": "bluez-utils is needed to find devices",
        "bt_disabled": "Bluetooth is off",
        "bt_connecting": "Connecting to {}…", "bt_done": "Connected", "bt_gone": "Disconnected",
        "bt_away": "No answer: turn it on and bring it closer", "bt_failed": "Bluetooth: that did not work",
        "bt_refused": "Pairing refused: remove it and put it in pairing mode again",
        "bt_pad": "This disconnects the controller. Press again to confirm",
        "bt_pads": "The controller will disconnect. Press again to confirm",
        "bt_forget": "Remove {}? Press {} again", "bt_forgotten": "Removed",
        "hint_connect": "Connect or disconnect", "hint_forget": "Remove",
        "internet": "Connection", "no_network": "Network not available here",
        "no_network_hint": "NetworkManager is needed", "cable": "Connected by cable",
        "ethernet": "Ethernet", "by_wifi": "Connected over Wi-Fi", "connected": "Connected",
        "no_internet": "Internet cannot be reached",
        "portal": "Sign in on the network's web page first",
        "offline": "Not connected", "offline_hint": "Plug in the cable or choose a Wi-Fi network",
        "offline_wifi_off": "Plug in the cable or turn Wi-Fi on",
        "offline_cable": "Plug in the network cable", "online_again": "Connected again",
        "wifi": "Wi-Fi", "wifi_networks": "Wi-Fi networks", "dns": "DNS", "dns_title": "DNS server",
        "dns_auto": "Automatic", "dns_custom": "Custom", "dns_auto_hint": "From your router",
        "limit_missing": "This game does not accept FEYORA's FPS limit",
        "dns_changed": "DNS changed", "no_wifi": "No Wi-Fi adapter",
        "wifi_disabled": "Wi-Fi is off", "no_networks": "No networks found",
        "net_active": "Connected", "net_saved": "Saved", "net_open": "Open",
        "net_locked": "Secured", "connecting": "Connecting to {}…", "wifi_done": "Connected",
        "wifi_password": "Password not accepted", "wifi_gone": "Network no longer in range",
        "wifi_short": "The password has at least 8 characters",
        "wifi_unsupported": "Set this network up from the desktop",
        "network_missing": "NetworkManager is needed", "network_failed": "Network not changed",
        "keyboard_title": "Password for {}", "key_space": "Space", "key_show": "Show",
        "key_hide": "Hide", "key_done": "Connect", "hint_type": "Type",
        "hint_erase": "Delete", "key_shift": "Shift", "key_symbols": "Symbols", "key_accents": "Accents",
        "key_letters": "Letters", "hint_stop": "Exit", "key_keyboard": "Keyboard", "hint_cancel": "Cancel",
        "osd_level": "FPS counter", "essential": "Essential", "full": "Full",
        "osd_position": "Position", "top-left": "Top left", "top-right": "Top right",
        "bottom-left": "Bottom left", "bottom-right": "Bottom right",
        "fps_limit": "FPS limit", "power": "Power profile",
        "off": "Off", "on": "On", "power-saver": "Saver", "balanced": "Balanced",
        "performance_mode": "Maximum",
        "linear": "Linear", "fsr": "FSR", "nis": "NIS", "pixel": "Pixel",
        "linear_hint": "Soft", "fsr_hint": "Detailed", "nis_hint": "Contrast",
        "pixel_hint": "Retro", "sharpness": "Sharpness", "high": "High", "medium": "Medium",
        "low": "Low", "remember": "Remember",
        "upscaled": "The filter is in use", "native":
        "The game already matches the screen: lower its resolution to use the filter",
        "blocked": "Blocked", "mod_menu": "Mod menu",
        "optiscaler": "OptiScaler", "noexcuse": "NoExcuse",
        "mods_checking": "Checking the game: try again in a moment",
        "mods_warning": "Only for playing alone, never online. Press again to turn it on",
        "mods_steam": "It works only with games started from Steam",
        "mods_native": "This is a Linux game: the Windows version with Proton is needed",
        "mods_proton": "Choose Proton-CachyOS or GE-Proton for this game in Steam",
        "mods_unknown": "Blocked: I cannot verify that it is single-player only",
        "mods_online": "Blocked: the game has an online or shared part, you risk a ban",
        "mods_anticheat": "Blocked: the game contains an anti-cheat, you risk a ban",
        "mods_own_fix": "This game already has a protonfixes fix of yours: left alone",
        "mods_gpu": "NoExcuse on Linux needs a Radeon RX 7000 or RX 9000",
        "mods_no_fsr": "The game does not include FSR 3.1 frame generation",
        "mods_download": "Download failed: check the connection",
        "mods_changed": "The downloaded file is not the expected one: not used",
        "mods_files": "The game files cannot be changed",
        "mods_verify": "The original file is missing: verify the game files in Steam",
        "optiscaler_wait": "Preparing OptiScaler…",
        "noexcuse_wait": "Downloading NoExcuse from its author's site…",
        "optiscaler_on": "On from the next start of the game: then choose DLSS or FSR in the game",
        "noexcuse_on": "On from the next start: then turn on FSR frame generation in the game",
        "mod_removed": "Removed from the next start of the game",
        "closing": "Closing the game…", "close_warning": "Unsaved progress will be lost",
        "saved": "Image saved: {}",
        "remembered": "Settings remembered for this game",
        "forgotten": "Settings forgotten for this game",
        "failed": "Operation failed", "unavailable": "Feature not available",
        "hint_select": "Select", "hint_close": "Close", "hint_back": "Back",
        "hint_mute": "Mute", "hint_volume": "Volume",
        "system": "Shut down", "computer": "Computer", "power_off": "Shut down",
        "reboot": "Restart", "suspend": "Suspend", "reboot_eac": "Restart with EAC",
        "reboot_gnome": "Restart in GNOME",
        "confirm_hint": "Press again to confirm",
        "power_hint": "The open game will be closed: save first",
        "eac_ready": "Fortnite needs a restart with Easy Anti-Cheat",
        "eac_active": "Started with Easy Anti-Cheat: lasts until the next restart",
        "eac_password": "Type your password in the window that opens",
        "eac_cancelled": "Restart with EAC cancelled", "eac_failed": "Restart with EAC failed",
        "going_down": "The computer is shutting down…", "restarting": "The computer is restarting…",
        "gamemode": "Game mode", "to_desktop": "Return to desktop",
        "entering": "Switching to game mode…", "leaving": "Returning to the desktop…",
        "gamemode_password": "The administrator password is needed only the first time",
        "gamemode_cancelled": "Game mode not installed: the password is needed",
        "gamemode_failed": "Game mode did not start",
        "session_ready": "Ready: log out of GNOME and choose FEYORA on the login screen",
        "password_title": "Password required", "password_ok": "Confirm",
        "password_wrong": "Wrong password: try again",
        "windows": "Windows", "window_front": "In front", "window_back": "Open behind",
        "no_windows": "No open windows", "window_gone": "This window is already closed",
        "hint_switch": "Switch to", "hint_close_window": "Close window",
        "hint_force": "Force close", "closing_window": "Closing {}…",
        "window_closed": "{}: window closed",
        "client_waiting": "Open in the background: if the game does not start, it may need an answer",
        "still_open": "Still open: it may be asking something. Y closes it by force",
        "force_warning": "Press Y again: anything unsaved will be lost",
        "own_window": "FEYORA cannot be closed from here", "mouse": "Gamepad mouse",
        "mouse_on": "Gamepad mouse on",
        "key_right_click": "Right click", "key_enter": "Enter", "key_esc": "Esc",
        "mouse_off": "Turn off",
    },
}


class Tile(NamedTuple):
    action: str
    label: str
    icon: str
    value: str = ""         # testo grande sotto l'icona
    enabled: bool = True
    active: bool = False
    disabled_reason: str = "unavailable"    # chiave in LABELS, vuota = nessun avviso
    art: object = None      # superficie Cairo al posto dell'icona
    preview: object = None  # e una come sfondo della tessera


class Meter(NamedTuple):
    name: str
    value: str
    fraction: float
    icon: str = ""
    detail: str = ""
    ring: bool = False


class Progress(NamedTuple):
    position: float         # secondi, al momento read_at
    length: float
    read_at: float          # time.monotonic()


class Row(NamedTuple):
    label: str
    key: str = ""           # vuota = titolo di un gruppo, non selezionabile
    icon: str = ""
    checked: bool = False
    detail: str = ""
    fraction: float | None = None   # barra del volume


class Popup(NamedTuple):
    """Finestrella con un elenco, aperta sopra la tessera numero anchor."""
    title: str
    icon: str
    rows: tuple
    selected: int           # indice in rows
    anchor: int
    keyboard: Keyboard | None = None    # al posto dell'elenco
    keys: dict | None = None            # nomi dei suoi tasti larghi


class Toast(NamedTuple):
    """Avviso in alto, mostrato sopra il gioco quando il pannello e' chiuso."""
    icon: str
    title: str
    text: str = ""
    keys: tuple = ()            # (tasto, che cosa fa)
    seconds: float = 6


class Typing(NamedTuple):
    """La tastiera per scrivere in un altro programma, da sola sullo schermo."""
    keyboard: Keyboard
    keys: dict
    hints: tuple
    top: bool = False       # in alto, quando il campo scelto sta in basso


def typing_view(labels: dict, keyboard: Keyboard, top: bool) -> Typing:
    names = {"space": "key_space", "done": "key_enter", "shift": "key_shift",
             "symbols": "key_accents" if keyboard.page == SYMBOLS else
                        "key_letters" if keyboard.page == ACCENTS else "key_symbols"}
    return Typing(keyboard, {key: labels[label] for key, label in names.items()}, (
        ("A", labels["hint_type"]), ("X", labels["hint_erase"]), ("Y", labels["key_space"]),
        ("LT", labels["key_shift"]), ("RT", labels["key_symbols"]),
        ("MENU", labels["key_enter"]), ("B", labels["hint_stop"])), top)


class View(NamedTuple):
    """Tutto cio' che serve per disegnare un fotogramma."""
    tabs: tuple = ()            # (icona, nome)
    section: int = 0
    title: str = ""
    detail: str = ""
    icon: str = ""              # segnaposto quando non c'e' una copertina
    picture: object = None      # copertina, superficie Cairo
    art: object = None          # icona vera dell'applicazione, senza copertina
    badge: str = ""
    progress: Progress | None = None
    meters: tuple = ()
    tiles: tuple = ()
    selected: int = 0
    popup: Popup | None = None
    message: str = ""
    hints: tuple = ()
    clock: str = ""
    battery: int | None = None
    playing: bool = False       # musica in riproduzione: anima l'equalizzatore
    confirm_until: float = 0.0  # scadenza della conferma, in time.monotonic()
    presses: int = 0            # cresce a ogni conferma: fa partire l'effetto pressione


# ---------------------------------------------------------------- lettura
def collect(system, section: str, previous: dict, entering: bool) -> dict:
    """Legge solo i dati della sezione aperta. Thread di lavoro."""
    data = {"battery": system.controller_battery()}
    if section == "game":
        game = system.game()
        details = system.game_details(game) if game else {}
        return {**data, "game": game, "launcher_front": system.launcher_in_front(),
                "game_front": bool(game) and system.in_front(game["window"]),
                "started": details.get("started"), "game_picture": details.get("picture")}
    if section == "windows":
        return {**data, "windows": system.open_windows()}
    if section == "audio":
        return {**data, "volume": system.volume(), "microphone": system.microphone(),
                "devices": system.audio_devices()}
    if section == "music":
        apps = system.players.installed(refresh=entering)
        players = system.players.open_players()
        media = system.players.current(players)
        return {**data, "players": players, "player_apps": apps, "media": media,
                "favourite": system.players.favourite(), "read_at": time.monotonic(),
                "media_picture": system.pictures.get(media["art"]) if media else None}
    if section == "internet":
        data["bluetooth"] = system.bluetooth.status()
        if not entering and time.monotonic() - previous.get("network_at", 0) < NETWORK_SECONDS:
            return data
        status = system.network.status()
        return {**data, "network": status, "network_at": time.monotonic(),
                "networks": system.network.networks(entering) if status.get("wifi") else []}
    if section == "performance":
        # powerprofilesctl e' uno script lento: si rilegge solo quando serve.
        power = system.power_profile() if entering else previous.get("power")
        return {**data, "metrics": system.performance(), "osd_level": system.osd_level,
                "osd_position": system.osd_position, "fps_limit": system.fps_limit,
                "can_limit": system.can_limit_fps(),
                "power": power, "screen": system.screen()}
    if section == "system":
        # Lo stato di avvio non cambia finche' il computer resta acceso.
        eac = system.eac_state() if entering else previous.get("eac")
        mode = system.game_mode() if entering else previous.get("mode")
        return {**data, "game": system.game(), "eac": eac, "mode": mode,
                "boots": system.boots()}
    game = system.game()
    return {**data, "game": game, "filter": system.filter, "sharpness": system.sharpness,
            "game_size": system.x11.size(game["window"]) if game else None,
            "screen_size": system.x11.size(),
            "mods": system.game_mods(game) if game else None,
            "remembered": bool(game and system.is_remembered(game["title"]))}


# ---------------------------------------------------------------- sezioni
def _performance_meters(metrics: dict) -> tuple:
    def usage(name, icon, value, temperature):
        return Meter(name, f"{value:.0f}%", value / 100, icon,
                     f"{temperature:.0f} °C" if temperature is not None else "", True)

    def memory(name, icon, values):
        used, total = values
        return Meter(name, f"{100 * used / total:.0f}%", used / total, icon,
                     f"{used / 2**30:.1f} / {total / 2**30:.0f} GB", True)

    meters = []
    if metrics.get("cpu") is not None:
        meters.append(usage("CPU", "memory", metrics["cpu"], metrics.get("cpu_temp")))
    if metrics.get("gpu") is not None:
        meters.append(usage("GPU", "monitor", metrics["gpu"], metrics.get("gpu_temp")))
    if metrics.get("ram"):
        meters.append(memory("RAM", "memory_alt", metrics["ram"]))
    if metrics.get("vram"):
        meters.append(memory("VRAM", "developer_board", metrics["vram"]))
    return tuple(meters)


def _duration(labels: dict, started: float | None) -> str:
    if not started:
        return ""
    minutes = max(0, int(time.time() - started)) // 60
    if not minutes:
        return labels["just_opened"]
    text = (labels["hours"].format(*divmod(minutes, 60)) if minutes >= 60
            else labels["minutes"].format(minutes))
    return labels["playing_for"].format(text)


def _device_icon(device: dict, microphone: bool) -> str:
    if microphone:
        return "mic"
    text = f"{device['name']} {device['form']}".lower()
    if re.search(r"head(set|phone)|cuffi|buds", text):
        return "headphones"
    return "desktop_windows" if "hdmi" in text or "displayport" in text else "speaker"


def _game(labels, data, confirming) -> dict:
    game = data.get("game")
    launcher = data.get("launcher_front")
    behind = bool(game) and not data.get("game_front", True)    # c'e' altro davanti
    move = "to_game" if behind else "to_launcher"
    return {
        "title": game["title"] if game else labels["no_game"],
        "detail": (labels["no_game_hint"] if not game else " · ".join(filter(None, (
            _duration(labels, data.get("started")), labels["behind"] if game and launcher else "")))),
        "icon": "sports_esports", "picture": data.get("game_picture") if game else None,
        "tiles": (
            Tile("resume", labels["resume"], "play_arrow"),
            Tile(move, labels[move], "swap_horiz",
                 enabled=behind or bool(game) or launcher is False, disabled_reason="no_game"),
            _mouse_tile(labels, data),
            Tile("keyboard", labels["key_keyboard"], "keyboard"),
            Tile("screenshot", labels["screenshot"], "photo_camera"),
            Tile("close_game", labels["confirm" if confirming else "close_game"], "close",
                 enabled=bool(game), active=confirming, disabled_reason="no_game"))}


def _mouse_tile(labels, data) -> Tile:
    state = bool(data.get("mouse"))
    return Tile("mouse", labels["mouse"], "mouse", labels["on" if state else "off"], active=state)


def _windows(labels, data, selected: int) -> dict:
    """Una tessera per finestra, dalla usata piu' di recente."""
    windows = (data.get("windows") or [])[:MAX_WINDOWS]
    if not windows:
        return {"title": labels["no_windows"] if "windows" in data else "",
                "icon": "select_window",
                "tiles": (Tile("resume", labels["resume"], "play_arrow"),)}

    def icon(item):
        return ("home" if item["launcher"] else "headset_mic" if item["discord"]
                else "web_asset")
    chosen = windows[min(selected, len(windows) - 1)]
    state = labels["window_front" if chosen["front"] else "window_back"]
    app = chosen["app"] if chosen["app"].lower() != chosen["title"].lower() else ""
    return {"title": chosen["title"], "detail": " · ".join(filter(None, (state, app))),
            "icon": icon(chosen), "art": chosen["icon"],
            "tiles": tuple(Tile(f"window:{item['window']}", item["title"], icon(item),
                                active=item["front"], art=item["icon"], preview=item["preview"])
                           for item in windows)}


def _audio(labels, data) -> dict:
    devices = data.get("devices") or {}

    def meter(level, group, icon, muted_icon):
        percent, muted = level or (0, False)
        name = next((item["name"] for item in devices.get(group, ()) if item["default"]),
                    labels[group])
        return Meter(name, "--" if not level else labels["muted"] if muted else f"{percent}%",
                     0 if muted else percent / 100, muted_icon if muted else icon)

    volume, microphone = data.get("volume"), data.get("microphone")
    muted, silent = bool(volume and volume[1]), bool(microphone and microphone[1])
    ready = volume is not None
    return {
        "meters": (meter(volume, "outputs", "volume_up", "volume_off"),
                   meter(microphone, "inputs", "mic", "mic_off")),
        "tiles": (
            Tile("volume_down", labels["volume_down"], "volume_down", enabled=ready),
            Tile("volume_mute", labels["volume_unmute" if muted else "volume_mute"],
                 "volume_off", enabled=ready, active=muted),
            Tile("volume_up", labels["volume_up"], "volume_up", enabled=ready),
            Tile("output", labels["output"], "headphones",
                 enabled=bool(devices.get("outputs") or devices.get("inputs"))),
            Tile("microphone", labels["microphone"], "mic_off" if silent else "mic",
                 value=labels["muted" if silent else "active"] if microphone else "--",
                 enabled=microphone is not None, active=silent),
            Tile("mixer", labels["mixer"], "tune", enabled=bool(devices.get("apps")),
                 disabled_reason="no_apps"))}


def _music(labels, data) -> dict:
    media, favourite = data.get("media"), data.get("favourite")
    playing = bool(media and media["playing"])
    open_label = labels["open_player"].format(favourite["name"] if favourite else "Spotify")
    controls = {"enabled": bool(media), "disabled_reason": "no_player"}
    content = {
        "title": labels["no_player"], "icon": "library_music",
        "detail": labels["no_player_hint"].format(f"“{open_label}”") if favourite else "",
        "tiles": (
            Tile("previous", labels["previous"], "skip_previous", **controls),
            Tile("play", labels["pause" if playing else "play"],
                 "pause" if playing else "play_arrow", **controls),
            Tile("next", labels["next"], "skip_next", **controls),
            Tile("open_player", open_label, "open_in_new", enabled=bool(favourite),
                 disabled_reason="no_player_app"),
            Tile("players", labels["players"], "queue_music",
                 enabled=bool(data.get("players") or data.get("player_apps")),
                 disabled_reason="no_player_app"))}
    if media:
        content.update(title=media["title"] or media["name"], detail=media["artist"],
                       badge=media["name"], picture=data.get("media_picture"), playing=playing)
        if media["length"]:
            content["progress"] = Progress(media["position"], media["length"], data["read_at"])
    return content


def _dns_name(labels, name: str) -> str:
    return next((item[1] for item in DNS if item[0] == name), None) or labels[f"dns_{name}"]


def _speed(megabits: int) -> str:
    return f"{megabits / 1000:g} Gb/s" if megabits >= 1000 else f"{megabits} Mb/s"


def _signal_icon(percent: int) -> str:
    return ("signal_wifi_4_bar" if percent >= 75 else "network_wifi_3_bar" if percent >= 50
            else "network_wifi_2_bar" if percent >= 25 else "network_wifi_1_bar")


def _internet(labels, data) -> dict:
    status, networks = data.get("network") or {}, data.get("networks") or []
    kind, wifi = status.get("kind"), status.get("wifi")
    current = next((item for item in networks if item["active"]), None)
    dns = f"DNS {_dns_name(labels, status.get('dns') or 'auto')}"
    problem = {"portal": labels["portal"], "limited": labels["no_internet"],
               "none": labels["no_internet"]}.get(status.get("internet"), "")
    if not status:
        title, detail, icon = "", (), "language"
    elif not status["available"]:
        title, detail, icon = labels["no_network"], (labels["no_network_hint"],), "warning"
    elif kind == "ethernet":
        speed = status.get("speed")
        title, icon = labels["cable"], "lan"
        detail = (problem, labels["ethernet"], _speed(speed) if speed else "", dns)
    elif kind == "wifi":
        title, icon = labels["by_wifi"], "wifi"
        detail = (problem, *((current["ssid"], f"{current['signal']}%") if current else ()), dns)
    elif kind:
        title, detail, icon = labels["connected"], (problem, dns), "language"
    else:
        title, icon = labels["offline"], "wifi_off"
        detail = (labels["offline_cable" if wifi is None else "offline_hint" if wifi
                         else "offline_wifi_off"],)
    ready = bool(status.get("available"))
    return {
        "title": title, "detail": " · ".join(filter(None, detail)), "icon": icon,
        "tiles": (
            Tile("wifi_networks", labels["wifi_networks"], "wifi",
                 enabled=bool(networks), active=kind == "wifi",
                 disabled_reason="network_missing" if not ready else "no_wifi" if wifi is None
                 else "no_networks" if wifi else "wifi_disabled"),
            Tile("wifi_power", labels["wifi"], "wifi" if wifi else "wifi_off",
                 labels["on" if wifi else "off"], enabled=wifi is not None, active=bool(wifi),
                 disabled_reason="no_wifi" if ready else "network_missing"),
            Tile("dns", labels["dns"], "dns", _dns_name(labels, status["dns"])
                 if status.get("dns") else "--", enabled=bool(status.get("uuid")),
                 disabled_reason="offline" if ready else "network_missing"),
            *_bluetooth(labels, data.get("bluetooth") or {}))}


def _bluetooth(labels, status) -> tuple:
    ready, on = bool(status.get("available")), bool(status.get("on"))
    listed = bool(status.get("devices") or status.get("can_scan"))
    count = sum(item["connected"] for item in status.get("devices", ()))
    return (
        Tile("bt_devices", labels["bt_devices"], "bluetooth_connected" if count else "bluetooth",
             (labels["bt_zero"] if not count else labels["bt_one"] if count == 1
              else labels["bt_count"].format(count)) if on else "--",
             enabled=on and listed, active=bool(count),
             disabled_reason="bt_missing" if not ready else "bt_no_tool" if on else "bt_disabled"),
        Tile("bt_power", labels["bt"], "bluetooth" if on else "bluetooth_disabled",
             labels["on" if on else "off"], enabled=ready, active=on, disabled_reason="bt_missing"))


def _performance(labels, data) -> dict:
    power, limit = data.get("power"), data.get("fps_limit", 0)
    level = data.get("osd_level", "off")
    screen = data.get("screen") or {}

    def display(name, icon):
        state = screen.get(name) or {"ready": False, "on": False}
        return Tile(name, labels[name], icon, labels["on" if state["on"] else "off"]
                    if state["ready"] or state["on"] else "--",
                    enabled=state["ready"] or state["on"],      # spegnerlo si puo' sempre
                    active=state["on"], disabled_reason=f"{name}_missing")
    return {
        "meters": _performance_meters(data.get("metrics") or {}),
        "tiles": (
            Tile("osd_level", labels["osd_level"], "monitor", labels[level],
                 active=level != "off"),
            Tile("osd_position", labels["osd_position"], "picture_in_picture",
                 labels[data.get("osd_position", "top-left")], enabled=level != "off",
                 disabled_reason=""),
            Tile("fps_limit", labels["fps_limit"], "timer",
                 str(limit) if limit else labels["off"], active=bool(limit),
                 enabled=data.get("can_limit", True), disabled_reason="limit_missing"),
            Tile("power", labels["power"], "eco" if power == "power-saver" else "bolt",
                 labels.get("performance_mode" if power == "performance" else power, "--"),
                 enabled=bool(power)),
            # VRR e HDR li comanda Gamescope: in FEYORA Legacy non ci sono.
            *(() if session.legacy() else (display("vrr", "sync"), display("hdr", "hdr_on"))))}


def _scaling(labels, data) -> dict:
    game, current = data.get("game"), data.get("filter", "linear")
    if session.legacy():    # i filtri sono di Gamescope: restano le mod
        return {"title": game["title"] if game else labels["no_game"], "icon": "aspect_ratio",
                "detail": "" if game else labels["no_game_hint"], "tiles": _mods(labels, data)}
    sizes = [f"{size[0]}×{size[1]}" if size else "" for size in
             (data.get("game_size"), data.get("screen_size"))]
    known, remembered = game and all(sizes), bool(data.get("remembered"))
    icons = {"linear": "blur_on", "fsr": "auto_awesome", "nis": "contrast", "pixel": "grid_view"}
    return {
        "title": (" → ".join(dict.fromkeys(sizes)) if known else labels["no_game"]),
        "detail": labels["native" if sizes[0] == sizes[1] else "upscaled"] if known
        else labels["no_game_hint"],
        "icon": "aspect_ratio",
        "tiles": (
            *(Tile(item, labels[f"{item}_hint"], icon, labels[item], active=item == current)
              for item, icon in icons.items()),
            Tile("sharpness", labels["sharpness"], "tune", labels[data.get("sharpness", "medium")],
                 enabled=current in ("fsr", "nis"), disabled_reason=""),
            Tile("remember", labels["remember"], "bookmark", labels["on" if remembered else "off"],
                 enabled=bool(game), active=remembered, disabled_reason="no_game"),
            *_mods(labels, data))}


def _mods(labels, data) -> tuple:
    """Le mod che si inseriscono nel gioco: solo dove non si rischia il ban."""
    found, tiles = data.get("mods"), []
    for name, icon in (("optiscaler", "extension"), ("noexcuse", "layers")):
        state = found[name] if found else {
            "on": False, "reason": "mods_checking" if data.get("game") else "no_game"}
        free = state["on"] or not state["reason"]       # spegnerla si puo' sempre
        tiles.append(Tile(name, labels[name], icon if free or not found else "lock",
                          labels["on" if state["on"] else "off" if free else "blocked"]
                          if found else "--",
                          enabled=free, active=state["on"], disabled_reason=state["reason"]))
    active = next((tile.action for tile in tiles if tile.active), "")
    if active:
        tiles.append(Tile("mod_menu", labels["mod_menu"], "menu",
                          {"optiscaler": "Ins", "noexcuse": "Home"}[active]))
    return tuple(tiles)


def _system(labels, data, confirming: str) -> dict:
    eac, mode = data.get("eac"), data.get("mode")

    def tile(action, icon, **values):
        waiting = action == confirming
        return Tile(action, labels["confirm" if waiting else action], icon,
                    **{**values, "active": waiting or values.get("active", False)})

    tiles = [tile("power_off", "power_settings_new"), tile("reboot", "restart_alt"),
             tile("suspend", "bedtime")]
    if mode:
        tiles.insert(0, tile("to_desktop", "desktop_windows") if mode == "active"
                     else tile("gamemode", "sports_esports"))
    if data.get("boots"):       # il computer si accende in FEYORA
        tiles.append(tile("reboot_gnome", "computer"))
    if eac:     # solo dove CachyOS ha gia' preparato l'avvio per Easy Anti-Cheat
        tiles.append(tile("reboot_eac", "verified_user", active=eac == "active"))
    return {"title": labels["computer"], "icon": "desktop_windows", "tiles": tuple(tiles),
            "detail": labels["power_hint"] if data.get("game")
            else labels[f"eac_{eac}"] if eac else ""}


# ---------------------------------------------------------------- finestrelle
POPUPS = {"output": ("devices_title", "headphones"), "mixer": ("mixer_title", "tune"),
          "players": ("players_title", "queue_music"),
          "wifi_networks": ("wifi_networks", "wifi"), "dns": ("dns_title", "dns"),
          "bt_devices": ("bt_title", "bluetooth")}


def popup_rows(labels: dict, kind: str, data: dict) -> tuple:
    devices = data.get("devices") or {}
    if kind == "wifi_networks":
        return tuple(Row(item["ssid"], f"wifi:{item['ssid']}", _signal_icon(item["signal"]),
                         item["active"], labels["net_active" if item["active"] else "net_saved"
                                                if item["saved"] else "net_locked"
                                                if item["locked"] else "net_open"])
                     for item in data.get("networks") or ())
    if kind == "bt_devices":
        status = data.get("bluetooth") or {}
        groups = {True: [], False: []}
        for item in status.get("devices", ()):
            detail = (labels["bt_new"] if not item["paired"] else labels["bt_off"]
                      if not item["connected"] else labels["bt_on"] if item["battery"] is None
                      else labels["bt_battery"].format(item["battery"]))
            groups[item["paired"]].append(Row(item["name"], f"bt:{item['path']}", item["icon"],
                                              item["connected"], detail))
        rows = [Row(labels["bt_yours"]), *groups[True]] if groups[True] else []
        if groups[False] or status.get("can_scan"):
            rows += [Row(labels["bt_near" if groups[False] else "bt_searching"]), *groups[False]]
        return tuple(rows)
    if kind == "dns":
        status = data.get("network") or {}
        current = status.get("dns")
        rows = [Row(labels["dns_auto"], "dns:auto", "settings_ethernet", current == "auto",
                    labels["dns_auto_hint"])]
        rows += [Row(name, f"dns:{key}", "dns", current == key, v4[0])
                 for key, name, v4, *_ in DNS]
        if current == "custom":
            rows.append(Row(labels["dns_custom"], "dns:custom", "tune", True,
                            ", ".join(status["servers"][:2])))
        return tuple(rows)
    if kind == "mixer":
        return tuple(Row(item["name"], f"app:{item['name']}",
                         "volume_off" if item["muted"] else "volume_up",
                         detail=labels["muted"] if item["muted"] else f"{item['volume']}%",
                         fraction=0 if item["muted"] else item["volume"] / 100)
                     for item in devices.get("apps", ()))
    if kind == "output":
        groups = [(labels[group], [
            Row(item["name"], f"device:{item['id']}", _device_icon(item, group == "inputs"),
                item["default"]) for item in devices.get(group, ())])
            for group in ("outputs", "inputs")]
    else:
        media, players = data.get("media"), data.get("players") or []
        opened = {item["key"] for item in players}
        groups = [
            (labels["players_open"], [
                Row(item["name"], f"player:{item['key']}",
                    "music_note" if item["dedicated"] else "public",
                    bool(media) and item["key"] == media["key"], item["title"])
                for item in players]),
            (labels["players_closed"], [
                Row(item["name"], f"player:{item['id']}", "open_in_new")
                for item in data.get("player_apps") or () if item["id"] not in opened])]
    return tuple(row for title, rows in groups if rows for row in (Row(title), *rows))


def selected_row(rows: tuple, key: str) -> int:
    """Riga con quella chiave; se non c'e' piu', quella in uso o la prima selezionabile."""
    choices = [index for index, row in enumerate(rows) if row.key]
    return next((index for index in choices if rows[index].key == key), None) or next(
        (index for index in choices if rows[index].checked), choices[0] if choices else 0)


# ---------------------------------------------------------------- vista
def build_view(labels: dict, section: int, selected: int, data: dict, message: str = "",
               confirm_until: float = 0.0, presses: int = 0, popup: str = "",
               popup_key: str = "", keyboard: Keyboard | None = None) -> View:
    name = SECTIONS[section]
    if name == "game":
        content = _game(labels, data, bool(confirm_until))
    elif name == "windows":
        content = _windows(labels, data, selected)
    elif name == "system":
        content = _system(labels, data, "")
        if confirm_until:
            chosen = content["tiles"][min(selected, len(content["tiles"]) - 1)].action
            content = _system(labels, data, chosen)
    else:
        content = {"audio": _audio, "music": _music, "internet": _internet, "performance": _performance,
                   "scaling": _scaling}[name](labels, data)
    selected = min(selected, len(content["tiles"]) - 1)
    hints = (("A", labels["hint_select"]), ("B", labels["hint_close"]))
    if name == "windows" and data.get("windows"):
        hints = (("A", labels["hint_switch"]), ("X", labels["hint_close_window"]),
                 ("Y", labels["hint_force"]), ("B", labels["hint_back"]))
    window = None
    if popup:
        title, icon = POPUPS[popup]
        rows = popup_rows(labels, popup, data)
        window = Popup(labels[title], icon, rows, selected_row(rows, popup_key), selected)
        hints = (("A", labels["hint_select"]), ("B", labels["hint_back"]))
        if popup == "bt_devices":
            hints = (("A", labels["hint_connect"]), ("X", labels["hint_forget"]), hints[1])
        if popup == "mixer":
            hints = (("LEFT_RIGHT", labels["hint_volume"]), ("A", labels["hint_mute"]), hints[1])
    if keyboard:
        window = Popup(labels["keyboard_title"].format(keyboard.target), "key", (), 0, selected,
                       keyboard, {"space": labels["key_space"], "done": labels["key_done"],
                                  "show": labels["key_hide" if keyboard.shown else "key_show"]})
        hints = (("A", labels["hint_type"]), ("X", labels["hint_erase"]),
                 ("Y", labels["key_space"]), ("LT", labels["key_shift"]),
                 ("RT", labels["key_symbols"]), ("MENU", labels["key_done"]),
                 ("B", labels["hint_cancel"]))
    return View(tabs=tuple((SECTION_ICONS[item], labels[item]) for item in SECTIONS),
                section=section, selected=selected, popup=window, message=message,
                hints=hints, clock=time.strftime("%H:%M"),
                battery=data.get("battery"), confirm_until=confirm_until, presses=presses,
                **content)
