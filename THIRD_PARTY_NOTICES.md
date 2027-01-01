# Avvisi sulle dipendenze di terze parti

## LiquidGlass (super glass)

La funzione opzionale del tema Aurora include @ybouane/liquidglass 1.0.3
(licenza MIT dichiarata upstream) e html-to-image incorporato nel bundle.
Provenienza, hash originale, modifica locale e licenza incorporata sono in
[static/vendor/liquidglass/NOTICE.md](static/vendor/liquidglass/NOTICE.md).

Il pacchetto originale Discord Social SDK resta fuori dal repository. La build ordinaria non include runtime Discord; la build opt-in distribuisce il solo runtime necessario insieme all'app integrata e ai relativi avvisi.

## OptiScaler e NoExcuse-FG

FEYORA non include né ridistribuisce nessuno dei due. Se l'utente li accende per un gioco, OptiScaler viene scaricato da Proton, mentre [NoExcuse-FG](https://github.com/versodv/NoExcuse-FG) (tutti i diritti riservati, uso personale e non commerciale) e la libreria [AMD FidelityFX](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK) vengono scaricati sul suo computer dalle pagine ufficiali, con la relativa licenza. La licenza di NoExcuse-FG vieta di integrarlo in altri programmi: prima di distribuire FEYORA ad altri con questa funzione serve il permesso dell'autore.

## Nexus Launcher e Xodus

FEYORA non include né ridistribuisce [Nexus Launcher](https://github.com/domsvoboda/nexus-launcher) (licenza MIT): lo scarica, su richiesta, dalla pagina ufficiale e ne avvia il motore. [nexus_core.py](nexus_core.py) ne segue il protocollo e [launchers.py](launchers.py) dispone i file come il suo programma di installazione.

## Suoni dell'interfaccia

I file in `static/sounds`, tranne lo stile FEYORA, sono generati da [tools/build_sounds.py](tools/build_sounds.py), che stratifica, accorda e pareggia suoni di due librerie nel pubblico dominio:

- [UI SFX](https://github.com/romainsimon/uisfx) 0.4.0, di Yuki Capital: audio CC0 1.0 (il codice, MIT, non è incluso);
- [Interface Sounds](https://kenney.nl/assets/interface-sounds) 1.0, di Kenney: CC0 1.0.

Lo stile FEYORA (`static/sounds/feyora`) è sintetizzato da zero da [tools/build_feyora_sounds.py](tools/build_feyora_sounds.py) e non contiene audio di terzi.

`static/sounds/zen/dolphin-song.mp3`, da cui nasce il suono di avvio dello stile zen, è stato generato con Suno per FEYORA.

## Musica

`static/music/home-ambience.mp3` è un brano di Dandelion Meditation, indicato nei suoi metadati come «Royalty Free Music, No Copyright».

## Discord Social SDK

- Produttore: Discord Inc.
- Documentazione ufficiale: <https://docs.discord.com/developers/discord-social-sdk/overview>
- Discord Social SDK Terms: <https://support-dev.discord.com/hc/en-us/articles/30225844245271-Discord-Social-SDK-Terms>
- Riferimento API ufficiale: <https://discord.com/developers/docs/social-sdk/index.html>
- Sezione 2(a): licenza limitata per usare e distribuire il Social SDK integrato nell'applicazione per le integrazioni autorizzate dai termini e dalla documentazione.
- Sezione 2(b)(ii): vieta copia o redistribuzione dello SDK come pacchetto separato. I runtime possono essere distribuiti solo come parte dell'applicazione integrata e nel rispetto dei termini applicabili.
- Versione SDK ricevuta localmente: 1.11.24259 (Windows) e 1.11.25943 (Linux), conservate fuori dal repository. Il codice pubblico abilita la lista amici/presenza tramite bridge C++; il bridge e il runtime vengono inclusi nella distribuzione solo nella build opt-in con `FEYORA_DISCORD_SOCIAL_ENABLED=1`.
- Il pacchetto esterno include `License-Notices.txt` con le licenze open source dei componenti inclusi (tra cui function2, jsoncpp, libuv, llhttp, minimp3, uWebSockets, WebRTC e websocketpp). Quel file della specifica release è l'avviso canonico da includere/verificare se il runtime viene distribuito; non è stato copiato nel repository.
- Licenze indicate nel file della release: [function2 — Boost 1.0](https://github.com/Naios/function2), [JsonCpp — MIT](https://github.com/open-source-parsers/jsoncpp), [libuv — MIT](https://github.com/libuv/libuv), [llhttp — MIT](https://github.com/nodejs/llhttp), [minimp3 — CC0 1.0](https://github.com/lieff/minimp3), [uWebSockets](https://github.com/uNetworking/uWebSockets), [WebRTC — BSD con patent grant](https://github.com/GetStream/webrtc) e [WebSocket++](https://github.com/zaphoyd/websocketpp). Per uWebSockets, WebRTC e WebSocket++ usare il testo completo incluso nel `License-Notices.txt` della versione 1.11.24259, che è l'avviso distribuito con il runtime.
- Il processo di build opt-in copia il runtime Windows `discord_partner_sdk.dll` accanto all'eseguibile, o nel Flatpak `libdiscord_partner_sdk.so`, e include `License-Notices.txt`; non redistribuisce l'SDK come pacchetto autonomo, né include header o librerie d'import.
- WinHanced documenta funzioni Discord per amici, messaggi e server condivisi, ma ciò non stabilisce quali API usa né la configurazione valida per FEYORA. Verificare termini e Developer Portal per l'app FEYORA prima di abilitare o distribuire il componente.

## Dipendenze Python

Le dipendenze sono dichiarate in [requirements.txt](requirements.txt). Le licenze possono cambiare con la versione installata; consultare i metadati e i file `LICENSE` del rilascio effettivamente usato prima di ridistribuirlo.

| Dipendenza | Riferimento licenza/metadati |
| --- | --- |
| FastAPI | <https://pypi.org/project/fastapi/> |
| Uvicorn | <https://pypi.org/project/uvicorn/> |
| Requests | <https://pypi.org/project/requests/> |
| psutil | <https://pypi.org/project/psutil/> |
| pywebview | <https://pypi.org/project/pywebview/> |
| WinRT packages | <https://pypi.org/search/?q=winrt-runtime> |
| cloudscraper | <https://pypi.org/project/cloudscraper/> |
| Segno | <https://pypi.org/project/segno/> |
| py7zr | <https://pypi.org/project/py7zr/> |
| Pillow | <https://pypi.org/project/Pillow/> |
| PyInstaller (build) | <https://pyinstaller.org/en/stable/license.html> |

Questi riferimenti non modificano la licenza generale di FEYORA e non concedono diritti sui marchi o sui componenti di terze parti.
