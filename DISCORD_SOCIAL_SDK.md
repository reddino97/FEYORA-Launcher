# Discord Social SDK (dipendenza esterna)

## Stato e compatibilità

> L'attività di gioco e l'apertura di Discord **non** usano questo SDK: passano dal canale locale del programma Discord (`discord_presence.py`) e funzionano in ogni build. Anche i messaggi e le chiamate su Linux passano dal programma Discord, aperto dentro FEYORA (`gamescope_discord.py`). Questo documento riguarda solo l'elenco amici, su Windows e Linux.

FEYORA include un'integrazione opzionale per collegare Discord e mostrare gli amici online e la loro presenza. Discord presenta il Social SDK come strumento per integrazioni di gioco. WinHanced documenta anche messaggi e navigazione di server condivisi, ma il suo prodotto non prova quali API usi né abilita automaticamente FEYORA.

Il Social SDK non è un client Discord generale. Le relazioni e la presenza sono esposte nel contesto dell'integrazione; DM e funzioni di comunicazione dipendono dagli scope e dai limiti applicabili. La guida vocale descrive chiamate in lobby create o raggiunte dall'app, non l'accesso arbitrario ai canali vocali dei server. Non promettiamo quindi chiamate o ingresso in canali vocali Discord.

Il codice d'integrazione sviluppato per FEYORA resta pubblico nel repository; i file originali del pacchetto ufficiale restano esterni. Il bridge usa l'Application ID pubblico fornito e il flusso OAuth PKCE del SDK; non incorpora client secret. Su Linux il token di rinnovo viene salvato in `discord_account.json`, nella cartella dati di FEYORA e leggibile solo dall'utente, così l'account si collega una volta sola; **Scollega** revoca il permesso e cancella il file. Su Windows non viene salvato nulla.

## Ottenere e configurare il pacchetto

1. Creare/configurare un team e un'app nel [Developer Portal](https://discord.com/developers/applications), quindi seguire la [guida C++ ufficiale](https://docs.discord.com/developers/discord-social-sdk/getting-started/using-c++). Abilitare il Social SDK dall'area dedicata e descrivere correttamente FEYORA e le funzioni previste. Nella scheda **OAuth2** servono **Public Client** attivo (FEYORA non ha un server) e il reindirizzamento `http://127.0.0.1/callback`; senza, il collegamento dell'account viene rifiutato. Se il portale non abilita il caso d'uso o i permessi richiesti, chiedere chiarimenti al supporto Discord.
2. Leggere la [Discord Social SDK Terms](https://support-dev.discord.com/hc/en-us/articles/30225844245271-Discord-Social-SDK-Terms) e i requisiti d'integrazione della release. La sezione 2(a) concede una licenza limitata per usare e distribuire lo SDK **integrato nell'applicazione**, mentre la sezione 2(b)(ii) vieta di copiarlo o redistribuirlo come pacchetto SDK autonomo.
3. La release 1.11.24259 fornita è estratta fuori dal checkout in `%LOCALAPPDATA%\FEYORA\dependencies\discord-social-sdk\1.11.24259\discord_social_sdk\`.
4. Impostare `DISCORD_SOCIAL_SDK_ROOT` al percorso assoluto della cartella estratta solo per i processi di sviluppo che ne hanno bisogno:

   ```powershell
   $env:DISCORD_SOCIAL_SDK_ROOT = "$env:LOCALAPPDATA\FEYORA\dependencies\discord-social-sdk\1.11.24259\discord_social_sdk"
   ```

   Su Linux la release usata è la 1.11.25943; basta estrarla in `~/.local/share/discord-social-sdk/1.11.25943/discord_social_sdk/` (servono `include/`, `lib/release/libdiscord_partner_sdk.so` e `License-Notices.txt`).

5. Non copiare sorgenti, header, librerie statiche/import, esempi o documentazione dell'SDK nel repository o nell'installer. Non aggiungere client secret, token o credenziali al codice o alla configurazione committata.

## Build e distribuzione

La build standard di FEYORA non richiede né cerca l'SDK e funziona quando `DISCORD_SOCIAL_SDK_ROOT` non è impostata. L'integrazione opzionale mostra amici Discord e la loro presenza online; si abilita solo impostando `FEYORA_DISCORD_SOCIAL_ENABLED=1` durante la build e fornendo l'SDK con `DISCORD_SOCIAL_SDK_ROOT`. Il compilatore C++20 viene individuato tramite Visual Studio C++ Build Tools. Nelle build senza bridge il collegamento Discord esterno resta disponibile.

Su Linux `scripts/build_discord_bridge.sh` compila il collegamento in `build/discord` per l'avvio dai sorgenti, mentre `./build-flatpak.sh` lo compila dentro il pacchetto se trova l'SDK (`FEYORA_DISCORD_SOCIAL_ENABLED=0` lo esclude). Nel Flatpak finiscono solo il collegamento, il runtime non modificato e `License-Notices.txt`.

La guida ufficiale indica che su Windows il runtime `discord_partner_sdk.dll` va accanto all'eseguibile. La build opt-in lo copia insieme al bridge nativo e a `License-Notices.txt`, come parte dell'applicazione integrata; non distribuisce l'archivio SDK, header o librerie d'import. La build ordinaria non include runtime o bridge. Prima della distribuzione, assicurarsi che l'app sia abilitata per il Social SDK nel Developer Portal e ricontrollare i termini della release.

Attraverso l'SDK non sono implementati DM, chiamate o accesso arbitrario ai canali vocali/server. Le chiamate del Social SDK documentate sono legate alle lobby dell'app. La disponibilità di funzioni simili in un altro prodotto non sostituisce la configurazione dell'app FEYORA o la revisione dei termini.

## Verifica

Prima di un commit, installare l'hook versionato:

```powershell
git config core.hooksPath .githooks
```

Eseguire manualmente lo stesso controllo con `python scripts/check_repo_hygiene.py --all`. La GitHub Action `Repository hygiene` ripete il controllo sul contenuto tracciato. Il controllo segnala percorsi riconoscibili dell'SDK e pattern comuni di credenziali; non sostituisce la verifica della licenza né una scansione completa dei segreti.
